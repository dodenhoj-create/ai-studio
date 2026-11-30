//! Core-Engine: Reversibler PII-Pseudonymisierer (julyve_pii).
//!
//! Argon-Fix #4 (Task t_b7e7542c): Vor dem LLM-Call werden PII und bekannte
//! Personennamen pseudonymisiert (reversible Tokens), Secrets bleiben
//! irreversibel maskiert; die LLM-Antwort wird mit derselben pro-Request-Map
//! rehydriert. Die Map lebt nur im RAM eines Requests — Persistierung verboten.
//!
//! Semantik identisch zur Python-Referenz: ein kombinierter Regex in EXAKT
//! der Priorität der Pipeline-Liste mit benannten Gruppen (Alternation trifft
//! links zuerst):
//! - Secrets (Bearer/sk-/pk-/rk-/gh[oarp]_/AKIA/JWT/DB-URLs/kv-Zuweisungen/PEM)
//!   irreversibel:  `[<TYP>-redacted]` (byte-identisch zu Legacy pii_scrubber + Python-Mirror,
//!   Review-Fix #3: Format angeglichen).
//! - PII (IBAN/BIC/Steuer-ID/SV-Nummer/E-Mail/Telefone) reversibel als
//!   `<TYP_NN>`; gleiches Vorkommen → gleiches Token (dedupliziert pro Wert).
//! - PHONE nur ab 7 Ziffern gesamt — Vorwahl/+-Präfix im Token;
//!   Jahreszahlen/Ports/Scores bleiben (Review-Fix #1: \(? optional,
//!   byte-identisch zu Legacy/Mirror).
//!   Jahreszahlen/Ports/Scores bleiben — Review Runde 1, Fix #1: \(? optional
//!   wiederhergestellt, byte-identisch zu Legacy/Mirror).
//! - IBAN-Grenz-Lookahead: Rust-regex kennt keine Lookaheads — konsumierte
//!   Grenzgruppe `(?:[\s.,;:)]|$)` mit Re-Emit des Grenzzeichens.
//! - Rehydrate: Tokens absteigend nach Länge ersetzen; unbekannte Tokens
//!   (kein Map-Eintrag) bleiben unverändert.

 #[cfg(feature = "pyo3")]
mod pyo3_module;

use std::collections::HashMap;
use std::sync::{Arc, OnceLock};

pub(crate) fn version() -> &'static str {
    env!("CARGO_PKG_VERSION")
}

/// Kombiniertes Pattern: Alternation in EXAKT der Priorität der Python-
/// Pipeline (pii_scrubber._SECRET_PATTERNS + _PII_PATTERNS). (?i:) nur wo
/// Python re.IGNORECASE gesetzt hat (inkl. bearer + jve_pat — Review Runde 1:
/// Fix #2 case-insensitive symmetrisch). g_db_url2: Rust-Form des Python-Redis-
/// Patterns — die historische Python-Quirk-Gruppe (`***@]+@` als Literal)
/// ist durch das trailing [^\s]+ wirkungslos; die bereinigte Form ist
/// match-identisch für jede Input-Form.
pub(crate) const COMBINED_PATTERN: &str = concat!(
    r#"(?i:\b(?P<g_bearer>Bearer\s+[A-Za-z0-9\-_\.=/+]{20,})\b)"#,
    r#"|\b(?P<g_secret_sk>(?:sk|pk|rk)-[A-Za-z0-9]{16,})\b"#,
    r#"|\b(?P<g_secret_gh>gh[pouser]_[A-Za-z0-9]{30,})\b"#,
    r#"|\b(?P<g_aws>AKIA[A-Z0-9]{16})\b"#,
    r#"|\b(?P<g_jwt>eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,})\b"#,
    r#"|(?i:\b(?P<g_db_url>postgres(?:ql)?://[^\s:]+:[^\s@]+@[^\s]+))"#,
    r#"|(?i:\b(?P<g_db_url2>redis://(?:[^@]+@)?[^\s]+))"#,
    r#"|(?i:\b(?P<g_kv_secret>(?:api[_-]?key|token|secret|passwo?rt|password|passwd|authorization)['\"]?\s*[:=]\s*['\"]?[^\s'\"]{8,}))"#,
    r#"|(?i:\b(?P<g_jve>jve_pat_[A-Za-z0-9_\-]{8,})\b)"#,
    r#"|(?P<g_pem>-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----)"#,
    r#"|\b(?P<g_iban>[A-Z]{2}\d{2}(?:[ ]?[A-Z0-9]{4}){1,7}(?:[ ]?[A-Z0-9]{1,4})?)(?:[\s.,;:)]|$)"#,
    r#"|\b(?P<g_bic>[A-Z]{6}[A-Z0-9]{2}(?:[A-Z0-9]{3})?)\b"#,
    r#"|\b(?P<g_steuer>\d{2}\d? [0-9]{8})\b"#,
    r#"|\b(?P<g_svn>\d{2}\s?\d{6}\s?[A-Z]\s?\d{3})\b"#,
    r#"|\b(?P<g_email>[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})\b"#,
    r#"|(?P<g_phone>(?:\+\d{1,3}[\s/-]?)?(?:\(?\d{2,5}\)?[\s/-]?)?\d{4,14})"#,
);

static COMBINED: OnceLock<regex::Regex> = OnceLock::new();

fn combined() -> &'static regex::Regex {
    COMBINED.get_or_init(|| {
        regex::Regex::new(COMBINED_PATTERN)
            .expect("COMBINED-Pattern muss kompilieren")
    })
}

/// Pro-Request-Map: Originalwert → Token. Tokens pro Typ fortlaufend
/// nummeriert (<EMAIL_01>, <PERSON_02>, ...), dedupliziert per Originalwert.
pub struct PiiMap {
    /// Originalwert → Token.
    tokens: HashMap<String, String>,
    /// Typ → nächste Nummer.
    counters: HashMap<String, u32>,
    /// Case-insensitive Namen-Regex (\b-umrandete Alternation, längste
    /// Namen zuerst). Arc: Regex + &mut self im Closure — Ownership trennen.
    name_res: Option<Arc<regex::Regex>>,
    /// kleingeschriebener Match-Text → kanonischer Name (Rehydrate-Wert).
    name_canon: HashMap<String, String>,
}

impl Default for PiiMap {
    fn default() -> Self {
        PiiMap {
            tokens: HashMap::new(),
            counters: HashMap::new(),
            name_res: None,
            name_canon: HashMap::new(),
        }
    }
}

impl PiiMap {
    pub fn new() -> Self {
        Self::default()
    }

    /// Map mit bekannten Personennamen bauen (z.B. users.name der Workspace-
    /// Owner). Namen < 3 chars → verworfen (False-Positive-Schutz).
    pub fn with_names(known_names: &[String]) -> PiiMap {
        let mut canon: HashMap<String, String> = HashMap::new();
        for n in known_names {
            let t = n.trim();
            if t.chars().count() < 3 {
                continue;
            }
            canon.entry(t.to_lowercase()).or_insert_with(|| t.to_string());
        }
        if canon.is_empty() {
            return PiiMap::new();
        }
        // Längste Namen zuerst ("Ann" soll nicht "Anna Schmidt" blockieren).
        let mut parts: Vec<String> = canon
            .values()
            .map(|v| format!("\\b{}\\b", regex::escape(v)))
            .collect();
        parts.sort_by_key(|p| std::cmp::Reverse(p.len()));
        let name_res = regex::Regex::new(&format!("(?i)(?:{})", parts.join("|")))
            .ok()
            .map(Arc::new);
        PiiMap {
            tokens: HashMap::new(),
            counters: HashMap::new(),
            name_res,
            name_canon: canon,
        }
    }

    /// Map aus Token-Dict (Token → Originalwert) für stateless Rehydrate.
    pub fn from_tokens(tokens: HashMap<String, String>) -> PiiMap {
        let inverted: HashMap<String, String> =
            tokens.into_iter().map(|(t, w)| (w, t)).collect();
        PiiMap { tokens: inverted, ..PiiMap::default() }
    }

    pub fn len(&self) -> usize {
        self.tokens.len()
    }

    pub fn is_empty(&self) -> bool {
        self.tokens.is_empty()
    }

    /// Token-Dict in Rehydrate-Richtung (Token → Originalwert).
    pub fn tokens_map(&self) -> HashMap<String, String> {
        self.tokens
            .iter()
            .map(|(w, t)| (t.clone(), w.clone()))
            .collect()
    }

    fn token_fuer(&mut self, wert: &str, typ: &str) -> String {
        if let Some(t) = self.tokens.get(wert) {
            return t.clone();
        }
        let c = self.counters.entry(typ.to_string()).or_insert(0);
        *c += 1;
        let token = format!("<{}_{:02}>", typ, c);
        self.tokens.insert(wert.to_string(), token.clone());
        token
    }

    /// Scrub: Secrets maskiert `[<TYP>-redacted]`, PII + Namen tokenisiert.
    pub fn scrub(&mut self, text: &str) -> String {
        let erst: String = combined()
            .replace_all(text, |caps: &regex::Captures| self.ersatz(caps))
            .into_owned();
        // Namen-Pass NACH PII/Secrets: konkret erkannte Muster (E-Mail etc.)
        // haben Vorrang vor der Namensheuristik.
        let nrx = self.name_res.clone();
        match nrx {
            Some(rx) => rx
                .replace_all(&erst, |caps: &regex::Captures| {
                    let m = caps.get(0).unwrap().as_str();
                    let kanon = self
                        .name_canon
                        .get(&m.to_lowercase())
                        .cloned()
                        .unwrap_or_else(|| m.to_string());
                    self.token_fuer(&kanon, "PERSON")
                })
                .into_owned(),
            None => erst,
        }
    }

    /// Klassifikation + Ersatz eines kombinierten Matches (Priorität = die
    /// benannte Gruppe, die gesetzt ist, weil sie zuerst in der Alternation
    /// liegt).
    fn ersatz(&mut self, caps: &regex::Captures) -> String {
        let s = caps.get(0).unwrap().as_str();
        // Secrets irreversibel (Python-Maskenformat [<{TYP}>-redacted]).
        if caps.name("g_bearer").is_some() {
            return "[<BEARER>-redacted]".to_string();
        }
        if caps.name("g_secret_sk").is_some() || caps.name("g_secret_gh").is_some() {
            return "[<SECRET>-redacted]".to_string();
        }
        if caps.name("g_aws").is_some() {
            return "[<AWS_KEY>-redacted]".to_string();
        }
        if caps.name("g_jwt").is_some() {
            return "[<JWT>-redacted]".to_string();
        }
        if caps.name("g_db_url").is_some() || caps.name("g_db_url2").is_some() {
            return "[<DB_URL>-redacted]".to_string();
        }
        if caps.name("g_kv_secret").is_some() || caps.name("g_jve").is_some() {
            return "[<SECRET>-redacted]".to_string();
        }
        if caps.name("g_pem").is_some() {
            return "[<PEM>-redacted]".to_string();
        }
        // IBAN mit konsumierter Grenze: Grenzzeichen wieder anhängen —
        // textidentisch zum Python-Lookahead.
        if let Some(m) = caps.name("g_iban") {
            let body = m.as_str();
            let suffix = &s[body.len()..];
            let token = self.token_fuer(body, "IBAN");
            return format!("{}{}", token, suffix);
        }
        if caps.name("g_bic").is_some() {
            return self.token_fuer(s, "BIC");
        }
        if caps.name("g_steuer").is_some() {
            return self.token_fuer(s, "STEUER_ID");
        }
        if caps.name("g_svn").is_some() {
            return self.token_fuer(s, "SV_NUMMER");
        }
        if caps.name("g_email").is_some() {
            return self.token_fuer(s, "EMAIL");
        }
        if caps.name("g_phone").is_some() {
            // Nur ab 7 Ziffern (False-Positive-Schutz wie Python:
            // Jahreszahlen/Ports/Scores bleiben).
            let digits = s.chars().filter(|c| c.is_ascii_digit()).count();
            if digits >= 7 {
                return self.token_fuer(s, "PHONE");
            }
            return s.to_string();
        }
        s.to_string()
    }

    /// Rehydrate: Tokens → Originalwerte zurück (längste Tokens zuerst, damit
    /// '<PERSON_10>' nie als Präfix von '<PERSON_1…>' vorzeitig trifft);
    /// unbekannte Tokens bleiben unverändert.
    pub fn rehydrate(&self, text: &str) -> String {
        if self.tokens.is_empty() {
            return text.to_string();
        }
        let mut pairs: Vec<(&String, &String)> = self.tokens.iter().collect();
        // pairs: (Wert, Token) — Sortierung nach Token-Länge absteigend.
        pairs.sort_by(|a, b| b.1.len().cmp(&a.1.len()).then_with(|| a.1.cmp(b.1)));
        let mut out = text.to_string();
        for (wert, token) in pairs {
            if out.contains(token.as_str()) {
                out = out.replace(token.as_str(), wert.as_str());
            }
        }
        out
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn email_roundtrip() {
        let mut m = PiiMap::new();
        let out = m.scrub("Mail an julian@test.de senden");
        assert!(!out.contains("julian@test.de"), "{}", out);
        assert!(out.contains("<EMAIL_"), "{}", out);
        assert_eq!(m.rehydrate(&out), "Mail an julian@test.de senden");
    }

    #[test]
    fn name_roundtrip_case_insensitive() {
        let mut m = PiiMap::with_names(&["Max Müller".to_string()]);
        let out = m.scrub("Max Müller arbeitet bei AHD. Fragen Sie max müller!");
        assert!(!out.contains("üller"), "{}", out);
        assert!(out.contains("<PERSON_01>"), "{}", out);
        assert_eq!(out.matches("<PERSON_01>").count(), 2, "{}", out);
        // Rehydrate liefert die kanonische Form "Max Müller" zurück.
        assert_eq!(
            m.rehydrate(&out),
            "Max Müller arbeitet bei AHD. Fragen Sie Max Müller!"
        );
    }

    #[test]
    fn phone_threshold() {
        let mut m = PiiMap::new();
        let out = m.scrub("Ruf +49 170 1234567 an, seit 2023 aktiv");
        assert!(!out.contains("1234567"), "{}", out);
        assert!(out.contains("<PHONE_"), "{}", out);
        assert!(out.contains("2023"), "{}", out);
        assert_eq!(
            m.rehydrate(&out),
            "Ruf +49 170 1234567 an, seit 2023 aktiv"
        );
    }

    #[test]
    fn iban_bic_ids() {
        let mut m = PiiMap::new();
        let text = "IBAN DE89 3704 0044 0532 0130 00. BIC COBADEFFXXX. Steuer-ID 12 34567890. SV 12 345678 A 901.";
        let out = m.scrub(text);
        assert!(!out.contains("3704"), "{}", out);
        assert!(out.contains("<IBAN_01>"), "{}", out);
        assert!(out.contains("<BIC_"), "{}", out);
        assert!(out.contains("<STEUER_ID_"), "{}", out);
        assert!(out.contains("<SV_NUMMER_"), "{}", out);
        assert!(out.contains(". BIC"), "{}", out); // Punkt erhalten (Boundary-Re-Emit)
        assert_eq!(m.rehydrate(&out), text);
    }

    #[test]
    fn secrets_maskiert_irreversibel() {
        let mut m = PiiMap::new();
        let out = m.scrub(
            "Key sk-abcdEFGH12345678 und AKIAIOSFODNN7EXAMPLE, Token: geheim12345, \
             connect postgresql://admin:pw@db.internal:5432/proddb, \
             Bearer abcdefghijklmnopqrstuvwx",
        );
        assert!(!out.contains("sk-abcd"), "{}", out);
        assert!(!out.contains("AKIAIOSFODNN7EXAMPLE"), "{}", out);
        assert!(!out.contains("geheim12345"), "{}", out);
        assert!(!out.contains("admin:pw"), "{}", out);
        assert!(!out.contains("abcdefghijklmnopqrstuvwx"), "{}", out);
        assert!(out.contains("[<SECRET>-redacted]"), "{}", out);
        assert!(out.contains("[<AWS_KEY>-redacted]"), "{}", out);
        assert!(out.contains("[<DB_URL>-redacted]"), "{}", out);
        assert!(out.contains("[<BEARER>-redacted]"), "{}", out);
        // Kein Rehydrate-Effekt: Secrets kommen nicht zurück.
        assert_eq!(m.rehydrate(&out), out);
    }

    #[test]
    fn api_key_kv_pattern_erfasst_werte() {
        let mut m = PiiMap::new();
        let out = m.scrub("api_key = abcdef12345 und Token: geheimwert99x");
        assert!(!out.contains("abcdef12345"), "{}", out);
        assert!(!out.contains("geheimwert99x"), "{}", out);
    }

    #[test]
    fn dedupe_gleicher_wert_gleiches_token() {
        let mut m = PiiMap::new();
        let out = m.scrub("Mail an a@b.de und nochmal a@b.de sowie c@d.de");
        assert_eq!(out.matches("<EMAIL_01>").count(), 2, "{}", out);
        assert!(out.contains("<EMAIL_02>"), "{}", out);
    }

    #[test]
    fn rehydrate_unbekanntes_token_ungleich() {
        let m = PiiMap::new();
        assert_eq!(
            m.rehydrate("Bericht von <PERSON_05> und <EMAIL_02>"),
            "Bericht von <PERSON_05> und <EMAIL_02>"
        );
    }

    #[test]
    fn rehydrate_laengste_tokens_zuerst() {
        let m = PiiMap::from_tokens(HashMap::from([
            ("<X_10x>".to_string(), "DREI".to_string()),
            ("<X_10>".to_string(), "ZWANZIG".to_string()),
            ("<X_1>".to_string(), "EINS".to_string()),
        ]));
        let out = m.rehydrate("<X_10x> <X_10> <X_1>");
        assert_eq!(out, "DREI ZWANZIG EINS");
    }

    #[test]
    fn clean_text_unveraendert() {
        let mut m = PiiMap::new();
        let text =
            "Der Application Server laeuft seit 2023 mit Version 4 und 12 Modulen.";
        assert_eq!(m.scrub(text), text);
        assert!(m.is_empty());
    }

    #[test]
    fn scrub_idempotent_ohne_namen() {
        let mut m = PiiMap::new();
        let einmal = m.scrub("Mail an a@b.de mit Token: sk-lauf1x2345678901x");
        let zweimal = m.scrub(&einmal);
        assert_eq!(einmal, zweimal);
    }

    #[test]
    fn email_hat_vorrang_vor_name() {
        // Bekannter Name als E-Mail-Lokalteil: E-Mail-Muster gewinnt.
        let mut m = PiiMap::with_names(&["Julian".to_string()]);
        let out = m.scrub("Schreib an julian@test.de");
        assert!(out.contains("<EMAIL_"), "{}", out);
        assert!(!out.contains("<PERSON_"), "{}", out);
    }

    #[test]
    fn kurze_namen_verworfen() {
        let mut m =
            PiiMap::with_names(&["Li".to_string(), "Max Müller".to_string()]);
        let out = m.scrub("Li und Max Müller sprechen.");
        assert!(out.contains("Li "), "{}", out); // "Li" bleibt (zu kurz)
        assert!(out.contains("<PERSON_01>"), "{}", out);
    }

    #[test]
    fn multi_message_konsistenz() {
        // Ein Mapper über mehrere Nachrichten: gleicher Wert → gleiches Token.
        let mut m = PiiMap::with_names(&["Anna Schmidt".to_string()]);
        let a = m.scrub("Anna Schmidt ist BA-Owner von CRM.");
        let b = m.scrub("Kontaktieren Sie anna.schmidt@firma.de für CRM.");
        assert!(a.contains("<PERSON_"), "{}", a);
        assert!(b.contains("<EMAIL_"), "{}", b);
        let both = m.rehydrate(&format!("{} ||| {}", a, b));
        assert!(both.contains("Anna Schmidt"), "{}", both);
        assert!(both.contains("anna.schmidt@firma.de"), "{}", both);
    }

    #[test]
    fn jve_pat_api_key_wird_erkannt() {
        let mut m = PiiMap::new();
        let out = m.scrub("mein key=jve_pat_a1b2c3d4e5f6g7h8i9j0");
        assert!(!out.contains("jve_pat_a1b2c3d4e5f6g7h8i9j0"), "{}", out);
    }

    // Review Runde 1, Fix #2: case-insensitiv symmetrisch zum Mirror —
    // Grossschreibung ohne key=-Praefix war im Rust-Pfad unmaskiert (Leak).
    #[test]
    fn jve_pat_grossschreibung_maskiert() {
        let mut m = PiiMap::new();
        let out = m.scrub("JVE_PAT_ABCDEFGH12 und key JVE_PAT_a1b2c3d4");
        assert!(!out.contains("JVE_PAT"), "{}", out);
        assert_eq!(m.rehydrate(&out), out, "{}", out); // irreversibel
    }

    // Review Runde 1, Fix #1: Vorwahl muss IM Token landen (\(? optional) —
    // live-gezeigter Leak war "0170 <PHONE_01>" (Vorwahl im Klartext).
    #[test]
    fn phone_vorwahl_im_token() {
        let mut m = PiiMap::new();
        for probe in ["Ruf 0170 1234567 an", "Tel +49 170 1234567"] {
            let out = m.scrub(probe);
            assert!(out.contains("<PHONE_"), "{}", out);
            assert!(!out.contains("0170"), "Vorwahl geleaked: {}", out);
            assert!(!out.contains("+49"), "Vorwahl geleaked: {}", out);
            assert_eq!(m.rehydrate(&out), probe, "{}", out);
        }
    }
}
