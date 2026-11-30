//! PII-Vault-Kern in Rust (Port von backend/user_pii.py + kms.py).
//!
//! Kryptographie:
//! - AES-256-GCM (aes-gcm crate), Nonce 12 Bytes zufaellig,
//!   Sealed = ciphertext || GCM-Tag (identisch zur Python `AESGCM.encrypt`).
//! - HMAC-SHA256-Blind-Index (hmac + sha2 crates), Rueckgabe 32 Raw-Bytes
//!   (Python-Seite hex-encodiert identisch zu kms.hmac_blind_index).
//!
//! KANONISIERUNG (NFC + strip + lower) passiert in Python (Single Source
//! of Truth in kms._kanonischer_bidx_wert) — der Blind-Index hier wird
//! ueber den uebergebenen Wert berechnet, die Python-Seite reicht den
//! kanonisierten Wert ein. Dadurch ergeben Python- und Rust-Pfad
//! bitidentische Indizes und kompatible Envelopes.
//!
//! ASCII-only Modul (Projekt-Konvention), Kommentare Deutsch.

use aes_gcm::aead::{Aead, AeadCore, KeyInit, OsRng};
use aes_gcm::{Aes256Gcm, Nonce};
use hmac::{Hmac, Mac};
use sha2::Sha256;

/// GCM-Standard-Nonce-Lange (identisch zu kms.NONCE_BYTES).
pub const NONCE_BYTES: usize = 12;
/// AES-256 -> KEK = 32 Bytes (identisch zu kms.KEK_BYTES).
pub const KEK_BYTES: usize = 32;
/// SHA-256 = 32 Bytes Blind-Index.
pub const BIDX_BYTES: usize = 32;
/// GCM-Tag-Laenge (128 Bit Standard).
const TAG_BYTES: usize = 16;

type HmacSha256 = Hmac<Sha256>;

/// Fehler des PII-Vaults (landen in Python als ValueError/RuntimeError).
#[derive(Debug)]
pub enum PiiVaultError {
    /// KEK falsche Laenge (aktuelle Laenge).
    KekLaenge(usize),
    /// Entschluesselung fehlgeschlagen (GCM-Tag ungueltig, falscher KEK).
    Oeffnen(aes_gcm::Error),
    /// Salt ist leer (HMAC ohne Key macht keinen Sinn).
    SaltLeer,
    /// Plaintext nach Entschluesselung ist kein gueltiges UTF-8.
    KeinUtf8(std::string::FromUtf8Error),
}

impl std::fmt::Display for PiiVaultError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            PiiVaultError::KekLaenge(n) => {
                write!(f, "KEK falsche Laenge: {} != {} Bytes", n, KEK_BYTES)
            }
            PiiVaultError::Oeffnen(err) => {
                write!(f, "AES-GCM-Entschluesselung fehlgeschlagen: {}", err)
            }
            PiiVaultError::SaltLeer => {
                write!(f, "Blind-Index-Salt darf nicht leer sein")
            }
            PiiVaultError::KeinUtf8(err) => {
                write!(f, "PII-Plaintext ist kein gueltiges UTF-8: {}", err)
            }
        }
    }
}

impl std::error::Error for PiiVaultError {}

// `?`-Konvertierung fuer AES-GCM-Fehler (Versiegeln/Oeffnen).
impl From<aes_gcm::Error> for PiiVaultError {
    fn from(err: aes_gcm::Error) -> Self {
        PiiVaultError::Oeffnen(err)
    }
}

impl From<PiiVaultError> for pyo3::PyErr {
    fn from(err: PiiVaultError) -> Self {
        use pyo3::exceptions::{PyRuntimeError, PyValueError};
        match err {
            // Ungueltige Eingaben -> ValueError
            PiiVaultError::KekLaenge(_)
            | PiiVaultError::SaltLeer
            | PiiVaultError::KeinUtf8(_) => {
                PyValueError::new_err(err.to_string())
            }
            // Krypto-Fehler (Tag/Key falsch) -> RuntimeError (wie KmsError-Familie)
            PiiVaultError::Oeffnen(_) => PyRuntimeError::new_err(err.to_string()),
        }
    }
}

/// HMAC-SHA256-Blind-Index eines (bereits kanonisierten) Klartextes.
pub fn blind_index(value: &str, salt: &[u8]) -> Result<[u8; BIDX_BYTES], PiiVaultError> {
    if salt.is_empty() {
        return Err(PiiVaultError::SaltLeer);
    }
    let mut mac: HmacSha256 =
        hmac::Mac::new_from_slice(salt).map_err(|_e| PiiVaultError::SaltLeer)?;
    mac.update(value.as_bytes());
    let tag = mac.finalize().into_bytes();
    let mut out = [0u8; BIDX_BYTES];
    out.copy_from_slice(tag.as_slice());
    Ok(out)
}

/// AES-256-GCM-Versiegelung.
///
/// Rueckgabe:
/// 1. Sealed-Blob `nonce(12) || ciphertext || tag(16)` (identisches Layout
///    zum Python-Envelope-Inhalt, nur nativ)
/// 2. Blind-Index (32 Raw-Bytes) ueber den uebergebenen Wert.
///    Der Aufrufer ist fuer die Kanonisierung verantwortlich (Python-Seite).
pub fn encrypt_pii(
    value: &str,
    kek: &[u8],
) -> Result<(Vec<u8>, [u8; BIDX_BYTES]), PiiVaultError> {
    if kek.len() != KEK_BYTES {
        return Err(PiiVaultError::KekLaenge(kek.len()));
    }
    let cipher = Aes256Gcm::new_from_slice(kek)
        .expect("KEK-Laenge wurde vorher geprueft");
    let nonce = Aes256Gcm::generate_nonce(&mut OsRng); // 12 zufaellige Bytes
    let sealed = cipher.encrypt(&nonce, value.as_bytes())?; // ct || tag
    let mut blob = Vec::with_capacity(NONCE_BYTES + sealed.len());
    blob.extend_from_slice(nonce.as_slice());
    blob.extend_from_slice(&sealed);
    Ok((blob, blind_index(value, kek)?))
}

/// AES-256-GCM-oeffnen.
///
/// Call-Konventionen (beide unterstuetzt):
/// - `encrypted` = ciphertext||tag, `nonce` = genau 12 Bytes (wie die
///   Python-Wrapper-Seite sie nach dem Envelope-Parsen ueberreicht)
/// - ODER `nonce` leer und `encrypted` = nonce(12)||ct||tag (Sealed-Blob
///   aus encrypt_pii, fuer Standalone-Nutzung der Extension).
pub fn decrypt_pii(
    encrypted: &[u8],
    kek: &[u8],
    nonce: &[u8],
) -> Result<String, PiiVaultError> {
    if kek.len() != KEK_BYTES {
        return Err(PiiVaultError::KekLaenge(kek.len()));
    }
    let (nonce_bytes, ct): (&[u8], &[u8]) = if nonce.len() == NONCE_BYTES {
        (nonce, encrypted)
    } else if encrypted.len() > NONCE_BYTES + TAG_BYTES {
        // Fallback: Nonce ist im Blob eingebettet.
        (&encrypted[..NONCE_BYTES], &encrypted[NONCE_BYTES..])
    } else {
        return Err(PiiVaultError::Oeffnen(aes_gcm::Error));
    };
    let cipher = Aes256Gcm::new_from_slice(kek)
        .expect("KEK-Laenge wurde vorher geprueft");
    let plaintext = cipher
        .decrypt(Nonce::from_slice(nonce_bytes), ct)
        .map_err(PiiVaultError::Oeffnen)?;
    String::from_utf8(plaintext).map_err(PiiVaultError::KeinUtf8)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn runde_trip_kompatibel() {
        let kek = [7u8; KEK_BYTES];
        let (blob, _bidx) = encrypt_pii("test@test.de", &kek).unwrap();
        let out = decrypt_pii(&blob, &kek, &[]).unwrap();
        assert_eq!(out, "test@test.de");
        // Explizite Nonce-Konvention
        let (nonce, ct) = blob.split_at(NONCE_BYTES);
        assert_eq!(
            decrypt_pii(ct, &kek, nonce).unwrap(),
            "test@test.de"
        );
    }

    #[test]
    fn falscher_kek_scheitert() {
        let (blob, _) = encrypt_pii("x", &[1u8; KEK_BYTES]).unwrap();
        assert!(decrypt_pii(&blob, &[2u8; KEK_BYTES], &[]).is_err());
    }

    #[test]
    fn falsche_kek_laenge() {
        assert!(matches!(
            encrypt_pii("x", &[1u8; 16]),
            Err(PiiVaultError::KekLaenge(16))
        ));
    }

    #[test]
    fn bidx_deterministisch() {
        let a = blind_index("test", &[3u8; 32]).unwrap();
        let b = blind_index("test", &[3u8; 32]).unwrap();
        assert_eq!(a, b);
        assert_ne!(a, blind_index("Test", &[3u8; 32]).unwrap());
    }

    #[test]
    fn utf8_roundtrip() {
        let kek = [9u8; KEK_BYTES];
        let wert = "Tëst Ünicode ✓";
        let (blob, _) = encrypt_pii(wert, &kek).unwrap();
        assert_eq!(decrypt_pii(&blob, &kek, &[]).unwrap(), wert);
    }
}
