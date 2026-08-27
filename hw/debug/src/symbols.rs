//! Addresses to names and back, from a `.tsym` file.

/// Sorted by address, so a lookup finds the label an address falls inside and
/// reports the offset from it.
#[derive(Debug, Default, Clone)]
pub struct Symbols {
    by_address: Vec<(i64, String)>,
}

impl Symbols {
    pub fn parse(text: &str, origin: &str) -> Result<Self, String> {
        let mut entries = Vec::new();
        for (n, line) in text.lines().enumerate() {
            let line = line.trim();
            if line.is_empty() {
                continue;
            }
            let (address, name) = line
                .split_once(char::is_whitespace)
                .ok_or_else(|| format!("{origin}:{}: expected `address name`", n + 1))?;
            let address = address
                .parse()
                .map_err(|_| format!("{origin}:{}: {address} is not an address", n + 1))?;
            entries.push((address, name.trim().to_string()));
        }
        entries.sort_by_key(|(address, _)| *address);
        Ok(Self {
            by_address: entries,
        })
    }

    pub fn load(path: &str) -> Result<Self, String> {
        let text = std::fs::read_to_string(path).map_err(|e| format!("cannot read {path}: {e}"))?;
        Self::parse(&text, path)
    }

    pub fn is_empty(&self) -> bool {
        self.by_address.is_empty()
    }

    /// The label containing `address`, with an offset if it is not exact.
    pub fn name(&self, address: i64) -> String {
        match self.by_address.partition_point(|(a, _)| *a <= address) {
            0 => String::new(),
            i => {
                let (base, label) = &self.by_address[i - 1];
                match address - base {
                    0 => label.clone(),
                    offset => format!("{label}+{offset}"),
                }
            }
        }
    }

    pub fn address(&self, name: &str) -> Option<i64> {
        self.by_address
            .iter()
            .find(|(_, label)| label == name)
            .map(|(address, _)| *address)
    }

    /// Labels whose name starts with `prefix`, for a listing.
    pub fn matching(&self, prefix: &str) -> Vec<(i64, &str)> {
        self.by_address
            .iter()
            .filter(|(_, name)| name.starts_with(prefix))
            .map(|(address, name)| (*address, name.as_str()))
            .collect()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn sample() -> Symbols {
        Symbols::parse("0 rom._start\n330 putnum\n339 pn_zero\n", "<test>").unwrap()
    }

    #[test]
    fn an_address_inside_a_label_reports_the_offset() {
        let s = sample();
        assert_eq!(s.name(330), "putnum");
        assert_eq!(s.name(336), "putnum+6");
        assert_eq!(s.name(339), "pn_zero");
    }

    #[test]
    fn an_address_before_everything_has_no_name() {
        let s = Symbols::parse("100 later\n", "<test>").unwrap();
        assert_eq!(s.name(50), "");
    }

    #[test]
    fn names_resolve_back_to_addresses() {
        assert_eq!(sample().address("putnum"), Some(330));
        assert_eq!(sample().address("nowhere"), None);
    }

    #[test]
    fn unsorted_input_is_sorted() {
        let s = Symbols::parse("300 b\n100 a\n", "<test>").unwrap();
        assert_eq!(s.name(150), "a+50");
        assert_eq!(s.name(350), "b+50");
    }

    #[test]
    fn a_malformed_line_is_reported_with_its_number() {
        let error = Symbols::parse("0 fine\nnonsense\n", "<test>").unwrap_err();
        assert!(error.contains("<test>:2"), "{error}");
    }
}
