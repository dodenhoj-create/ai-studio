//! PyO3-Bindings: Python-Modul `julyve_pii`.
//!
//! API (Task-Body-Spec):
//! - #[pyfunction] scrub(text, pii_map) -> scrubbed_text
//! - #[pyfunction] rehydrate(text, pii_map) -> original_text
//! - Klasse PiiMap (intern PyPiiMap): PiiMap(known_names=None), scrub,
//!   rehydrate, len, is_empty, as_dict, from_dict (Klassenmethode).
//!   Das Python-Objekt trägt die pro-Request-Map (RAM-only).
//!
//! Message-Listen (OpenAI-Format) behandelt die Python-Dispatcher-Schicht
//! (pii_tokenizer.py): sie loopt über messages/content-parts und ruft je
//! Textstück PiiMap.scrub/rehydrate — orjson-seitig, kein JSON-Marshalling
//! über die FFI-Grenze.

use pyo3::prelude::*;
use pyo3::types::PyDict;
use pyo3::{PyRef, PyRefMut};

use crate::{PiiMap, version};

/// PyO3-Wrapper um die Core-Map (Rust, Pro-Request-Lebensdauer im RAM).
#[pyclass(name = "PiiMap")]
struct PyPiiMap {
    inner: PiiMap,
}

#[pymethods]
impl PyPiiMap {
    /// PiiMap(known_names=None) — bekannte Personennamen (z.B. users.name
    /// der Workspace-Owner) optional case-insensitive matchen.
    #[new]
    #[pyo3(signature = (known_names=None))]
    fn new(known_names: Option<Vec<String>>) -> PyResult<Self> {
        let inner = match known_names {
            Some(names) => PiiMap::with_names(&names),
            None => PiiMap::new(),
        };
        Ok(PyPiiMap { inner })
    }

    /// Klassenmethode: Map aus Token→Wert-Dict (stateless Rehydrate).
    #[staticmethod]
    fn from_dict(tokens: &Bound<'_, PyDict>) -> PyResult<PyPiiMap> {
        let map: std::collections::HashMap<String, String> = tokens.extract()?;
        Ok(PyPiiMap { inner: PiiMap::from_tokens(map) })
    }

    /// scrub(text) -> scrubbed_text (Map wird in-place gefüllt).
    fn scrub(&mut self, text: &str) -> String {
        self.inner.scrub(text)
    }

    /// rehydrate(text) -> original_text (unbekannte Tokens bleiben).
    fn rehydrate(&self, text: &str) -> String {
        self.inner.rehydrate(text)
    }

    /// Anzahl gemappter Werte.
    fn len(&self) -> usize {
        self.inner.len()
    }

    fn is_empty(&self) -> bool {
        self.inner.is_empty()
    }

    /// Python-Protokoll: len(map) / if map:
    fn __len__(&self) -> usize {
        self.inner.len()
    }

    fn __bool__(&self) -> bool {
        !self.inner.is_empty()
    }

    /// Dict Token → Originalwert (Request-Lebensdauer; kein Persistenz-
    /// Contract — die Map lebt nur im RAM des Requests).
    fn as_dict<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyDict>> {
        let d = PyDict::new(py);
        for (token, wert) in self.inner.tokens_map() {
            d.set_item(token, wert)?;
        }
        Ok(d)
    }
}

/// Task-Spez-Form: scrub(text, pii_map) -> str.
#[pyfunction]
fn scrub(text: &str, mut pii_map: PyRefMut<'_, PyPiiMap>) -> String {
    pii_map.inner.scrub(text)
}

/// Task-Spez-Form: rehydrate(text, pii_map) -> str.
#[pyfunction]
fn rehydrate(text: &str, pii_map: PyRef<'_, PyPiiMap>) -> String {
    pii_map.inner.rehydrate(text)
}

#[pymodule]
fn julyve_pii(_py: Python<'_>, m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(scrub, m)?)?;
    m.add_function(wrap_pyfunction!(rehydrate, m)?)?;
    m.add_class::<PyPiiMap>()?;
    m.add("__version__", version())?;
    Ok(())
}
