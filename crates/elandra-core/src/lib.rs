//! Browser state and policies that do not depend on CEF.

/// Resolves a command-line input to a navigable URL.
///
/// Inputs with an explicit scheme are preserved. Other inputs are treated as
/// hostnames, not search queries, so the prototype never silently sends input
/// to a search provider.
pub fn initial_url(input: Option<&str>) -> String {
    let Some(input) = input.map(str::trim).filter(|input| !input.is_empty()) else {
        return "https://example.com/".to_owned();
    };

    let opaque_scheme = input
        .split_once(':')
        .map(|(scheme, _)| scheme.to_ascii_lowercase())
        .is_some_and(|scheme| {
            matches!(
                scheme.as_str(),
                "about" | "data" | "file" | "javascript" | "mailto"
            )
        });
    if input.contains("://") || opaque_scheme {
        input.to_owned()
    } else {
        format!("https://{input}")
    }
}

#[cfg(test)]
mod tests {
    use super::initial_url;

    #[test]
    fn defaults_to_example_domain() {
        assert_eq!(initial_url(None), "https://example.com/");
    }

    #[test]
    fn adds_https_to_a_hostname() {
        assert_eq!(initial_url(Some("example.org")), "https://example.org");
    }

    #[test]
    fn preserves_explicit_schemes() {
        assert_eq!(
            initial_url(Some("http://localhost:8080")),
            "http://localhost:8080"
        );
        assert_eq!(initial_url(Some("about:blank")), "about:blank");
        assert!(initial_url(Some("data:text/html,<h1>ok</h1>")).starts_with("data:"));
        assert!(initial_url(Some("DaTa:text/html,test")).starts_with("DaTa:"));
    }
}
