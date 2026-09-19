//! Modified keys for deterministic device-input tests. CSI-u carries a Unicode
//! scalar (or a negative guest key code) and 1 + Shift/Alt/Control bit flags.
pub fn modified_key(text: &str) -> Option<(i64, u8, usize)> {
    let body = text.strip_prefix("\x1b[")?;
    let end = body.find('u')?;
    let (key, modifiers) = body[..end].split_once(';')?;
    let key: i64 = key.parse().ok()?;
    // Optional third field is the device action, for deterministic repeat tests.
    let (modifiers, action) = modifiers.split_once(';').unwrap_or((modifiers, "0"));
    let action: i8 = action.parse().ok()?;
    let modifiers: u8 = modifiers.parse().ok()?;
    if !(-1..=1).contains(&action) { return None; }
    if !(1..=8).contains(&modifiers) {
        return None;
    }
    Some((key, modifiers - 1 | if action == 1 { 8 } else if action == -1 { 16 } else { 0 }, end + 3))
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
        assert_eq!(modified_key("\x1b[10;1;1u"), Some((10, 8, 9)));
        assert_eq!(modified_key("\x1b[10;1;-1u"), Some((10, 16, 10)));
        assert_eq!(modified_key("\x1b[10;1;2u"), None);
    }
}
