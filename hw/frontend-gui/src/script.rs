//! Modified keys for deterministic device-input tests. CSI-u carries a Unicode
//! scalar (or a negative guest key code) and 1 + Shift/Alt/Control bit flags.
pub fn modified_key(text: &str) -> Option<(i64, u8, usize)> {
    let body = text.strip_prefix("\x1b[")?;
    let end = body.find('u')?;
    let (key, modifiers) = body[..end].split_once(';')?;
    let key: i64 = key.parse().ok()?;
    let modifiers: u8 = modifiers.parse().ok()?;
    if !(1..=8).contains(&modifiers) {
        return None;
    }
    Some((key, modifiers - 1, end + 3))
}

#[cfg(test)]
mod tests {
    use super::modified_key;
    #[test]
    fn modifiers_and_consumption_are_preserved() {
        assert_eq!(modified_key("\x1b[116;7uafter"), Some((116, 6, 8)));
        assert_eq!(modified_key("\x1b[9;4u"), Some((9, 3, 6)));
        let key = t27_core::isa::key::F10;
        let input = format!("\x1b[{key};3u");
        assert_eq!(modified_key(&input), Some((key, 2, input.len())));
        assert_eq!(modified_key("\x1b[9;0u"), None);
        assert_eq!(modified_key("\x1b[A"), None);
    }
}
