//! julyve_pii — PyO3-Bindings fuer den Rust-PII-Vault (backend/user_pii.py).
//!
//! API (identisch semantisch zur Python-Implementierung):
//! - encrypt_pii(value: str, kek: bytes) -> (bytes, bytes)
//!     (sealed_blob = nonce(12)||ct||tag, blind_index = 32 Raw-Bytes)
//! - decrypt_pii(encrypted: bytes, kek: bytes, nonce: bytes) -> str
//!     (nonce leer -> Nonce ist im Blob eingebettet)
//! - blind_index(value: str, salt: bytes) -> bytes (32 Raw-Bytes)
//!
//! ASCII-only Modul (Projekt-Konvention), Kommentare Deutsch.

use pyo3::prelude::*;
use pyo3::types::PyModule;
use pyo3::wrap_pyfunction;

mod pii_vault;

/// AES-256-GCM-Versiegelung + Blind-Index (32 Raw-Bytes).
///
/// Sealed-Blob-Layout: `nonce(12) || ciphertext || gcm-tag(16)` —
/// identisch zum Inhalt des Python-Envelopes 'v<n>:<base64(...)>',
/// die Python-Seite base64-encodiert diesen Blob 1:1.
#[pyfunction]
fn encrypt_pii(value: String, kek: Vec<u8>) -> PyResult<(Vec<u8>, Vec<u8>)> {
    let (sealed_blob, blind_index) = pii_vault::encrypt_pii(&value, &kek)?;
    Ok((sealed_blob, blind_index.to_vec()))
}

/// AES-256-GCM-oeffnen -> Klartext-String.
///
/// `encrypted` ohne eingebettete Nonce = ciphertext||tag und `nonce`
/// explizit (12 Bytes); mit leerem `nonce` wird die eingebettete
/// Nonce aus dem Blob gelesen (Standalone-Konvention).
#[pyfunction]
fn decrypt_pii(encrypted: Vec<u8>, kek: Vec<u8>, nonce: Vec<u8>) -> PyResult<String> {
    Ok(pii_vault::decrypt_pii(&encrypted, &kek, &nonce)?)
}

/// HMAC-SHA256-Blind-Index (32 Raw-Bytes; hex-encodierung macht die
/// Python-Seite identisch zu kms.hmac_blind_index).
#[pyfunction]
fn blind_index(value: String, salt: Vec<u8>) -> PyResult<Vec<u8>> {
    Ok(pii_vault::blind_index(&value, &salt)?.to_vec())
}

/// Diagnose-Infos der nativen Extension (fuer Health-/Debug-Endpoints).
/// Rueckgabe: (implementation, kek_bytes, nonce_bytes, blind_index_bytes).
#[pyfunction]
fn vault_info() -> (&'static str, usize, usize, usize) {
    (
        "rust-pyo3",
        pii_vault::KEK_BYTES,
        pii_vault::NONCE_BYTES,
        pii_vault::BIDX_BYTES,
    )
}

/// Modul-Definition (maturin/PyO3).
#[pymodule]
fn julyve_pii(_py: Python<'_>, m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(encrypt_pii, m)?)?;
    m.add_function(wrap_pyfunction!(decrypt_pii, m)?)?;
    m.add_function(wrap_pyfunction!(blind_index, m)?)?;
    m.add_function(wrap_pyfunction!(vault_info, m)?)?;
    m.add("__version__", env!("CARGO_PKG_VERSION"))?;
    Ok(())
}
