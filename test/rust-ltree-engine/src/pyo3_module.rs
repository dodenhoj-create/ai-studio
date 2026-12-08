//! PyO3-Bindings: Python-Modul `julyve_ltree`.
//!
//! Einstiegspunkte (stateless, Store je Aufruf):
//! - `subtree(paths, root)` → dict / `subtree_json(paths, root)` → JSON-String
//!   {indices, rel_depths, count}
//! - `ancestors(paths, node)` → dict / `ancestors_json(paths, node)` → JSON
//!   {texts, indices}
//! - `depth_sort(paths)` → dict / `depth_sort_json(paths)` → JSON
//!   {items, depths, orig_indices}
//! - `nlevel(path)` → int
//! - `lca(a, b)` → str
//! - `is_descendant(path, ancestor)` → bool
//! Gecachter Store (Adjazenz einmal bauen, viele Abfragen):
//! - `LtreeStore(paths)` + .subtree / .subtree_json / .children_of /
//!   .ancestors_of / .stats
//!
//! JSON-Pfad = Produktivpfad (ein String über die FFI-Grenze, Python
//! parst mit orjson); dict-Pfad bleibt Kompatibilitäts-API.

use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList};

use crate::{AncestorsResult, DepthSortResult, SubtreeResult};

// ---------------------------------------------------------------------------
// JSON-Serialisierung
// ---------------------------------------------------------------------------

fn subtree_to_json(r: &SubtreeResult) -> String {
    serde_json::json!({
        "indices": r.indices,
        "rel_depths": r.rel_depths,
        "count": r.indices.len(),
        "engine": "rust",
        "engine_version": crate::version(),
    })
    .to_string()
}

fn ancestors_to_json(r: &AncestorsResult) -> String {
    serde_json::json!({
        "texts": r.texts,
        "indices": r.indices,
        "engine": "rust",
        "engine_version": crate::version(),
    })
    .to_string()
}

fn depth_sort_to_json(r: &DepthSortResult) -> String {
    serde_json::json!({
        "items": r.items,
        "depths": r.depths,
        "orig_indices": r.orig_indices,
        "engine": "rust",
        "engine_version": crate::version(),
    })
    .to_string()
}

// ---------------------------------------------------------------------------
// dict-API (Kompatibilität)
// ---------------------------------------------------------------------------

fn subtree_to_py<'py>(py: Python<'py>, r: &SubtreeResult) -> PyResult<Bound<'py, PyDict>> {
    let d = PyDict::new(py);
    d.set_item("indices", r.indices.clone())?;
    d.set_item("rel_depths", r.rel_depths.clone())?;
    d.set_item("count", r.indices.len())?;
    d.set_item("engine", "rust")?;
    d.set_item("engine_version", crate::version())?;
    Ok(d)
}

fn ancestors_to_py<'py>(py: Python<'py>, r: &AncestorsResult) -> PyResult<Bound<'py, PyDict>> {
    let d = PyDict::new(py);
    d.set_item("texts", r.texts.clone())?;
    let idx = PyList::empty(py);
    for hits in &r.indices {
        idx.append(hits)?;
    }
    d.set_item("indices", idx)?;
    d.set_item("engine", "rust")?;
    d.set_item("engine_version", crate::version())?;
    Ok(d)
}

fn depth_sort_to_py<'py>(py: Python<'py>, r: &DepthSortResult) -> PyResult<Bound<'py, PyDict>> {
    let d = PyDict::new(py);
    d.set_item("items", r.items.clone())?;
    d.set_item("depths", r.depths.clone())?;
    d.set_item("orig_indices", r.orig_indices.clone())?;
    d.set_item("engine", "rust")?;
    d.set_item("engine_version", crate::version())?;
    Ok(d)
}

// ---------------------------------------------------------------------------
// Stateless pyfunctions
// ---------------------------------------------------------------------------

fn refs_of(paths: &[String]) -> Vec<&str> {
    paths.iter().map(|s| s.as_str()).collect()
}

/// Subtree (`<@`-Semantik, Root inklusive) als Level-Order-Indices.
#[pyfunction]
#[pyo3(name = "subtree", signature = (paths, root))]
fn pyo3_subtree<'py>(
    py: Python<'py>,
    paths: Vec<String>,
    root: &str,
) -> PyResult<Bound<'py, PyDict>> {
    let refs = refs_of(&paths);
    let r = py.detach(|| crate::subtree(&refs, root));
    subtree_to_py(py, &r)
}

/// Subtree als JSON-String (schneller FFI-Pfad, orjson-seitig parsen).
#[pyfunction]
#[pyo3(name = "subtree_json", signature = (paths, root))]
fn pyo3_subtree_json<'py>(
    py: Python<'py>,
    paths: Vec<String>,
    root: &str,
) -> PyResult<Bound<'py, PyAny>> {
    let refs = refs_of(&paths);
    let r = py.detach(|| crate::subtree(&refs, root));
    Ok(pyo3::types::PyString::new(py, &subtree_to_json(&r)).into_any())
}

/// Vorfahren (echte Präfixe, kürzester zuerst) + Eingabe-Indices.
#[pyfunction]
#[pyo3(name = "ancestors", signature = (paths, node))]
fn pyo3_ancestors<'py>(
    py: Python<'py>,
    paths: Vec<String>,
    node: &str,
) -> PyResult<Bound<'py, PyDict>> {
    let refs = refs_of(&paths);
    let r = py.detach(|| crate::ancestors(&refs, node));
    ancestors_to_py(py, &r)
}

/// Vorfahren als JSON-String (schneller FFI-Pfad).
#[pyfunction]
#[pyo3(name = "ancestors_json", signature = (paths, node))]
fn pyo3_ancestors_json<'py>(
    py: Python<'py>,
    paths: Vec<String>,
    node: &str,
) -> PyResult<Bound<'py, PyAny>> {
    let refs = refs_of(&paths);
    let r = py.detach(|| crate::ancestors(&refs, node));
    Ok(pyo3::types::PyString::new(py, &ancestors_to_json(&r)).into_any())
}

/// Nach (nlevel, ltree-Ordnung) sortierte Pfade.
#[pyfunction]
#[pyo3(name = "depth_sort", signature = (paths))]
fn pyo3_depth_sort<'py>(py: Python<'py>, paths: Vec<String>) -> PyResult<Bound<'py, PyDict>> {
    let refs = refs_of(&paths);
    let r = py.detach(|| crate::depth_sort(&refs));
    depth_sort_to_py(py, &r)
}

/// depth_sort als JSON-String (schneller FFI-Pfad).
#[pyfunction]
#[pyo3(name = "depth_sort_json", signature = (paths))]
fn pyo3_depth_sort_json<'py>(py: Python<'py>, paths: Vec<String>) -> PyResult<Bound<'py, PyAny>> {
    let refs = refs_of(&paths);
    let r = py.detach(|| crate::depth_sort(&refs));
    Ok(pyo3::types::PyString::new(py, &depth_sort_to_json(&r)).into_any())
}

/// nlevel()-Äquivalent: Label-Anzahl (0 bei ungültigem/leerem Pfad).
#[pyfunction]
#[pyo3(name = "nlevel", signature = (path))]
fn pyo3_nlevel(path: &str) -> usize {
    crate::nlevel(path)
}

/// LCA zweier Pfade (SQL lca()-Äquivalent); '' ohne gemeinsames Label.
#[pyfunction]
#[pyo3(name = "lca", signature = (a, b))]
fn pyo3_lca(a: &str, b: &str) -> String {
    crate::lca(a, b)
}

/// `path <@ ancestor`-Äquivalent (Ancestor selbst zählt mit).
#[pyfunction]
#[pyo3(name = "is_descendant", signature = (path, ancestor))]
fn pyo3_is_descendant(path: &str, ancestor: &str) -> bool {
    crate::is_descendant(path, ancestor)
}

/// Pfad-Validierung im Backend-Format ([]-Labels, max. 31 Ebenen).
#[pyfunction]
#[pyo3(name = "is_valid_ltree", signature = (path))]
fn pyo3_is_valid_ltree(path: &str) -> bool {
    !crate::parse_ltree(path).is_empty() || path.is_empty()
}

// ---------------------------------------------------------------------------
// Gecachter Store
// ---------------------------------------------------------------------------

/// Gecachter Hierarchie-Store: einmal bauen (O(V·L)), jede subtree()-Abfrage
/// danach ohne String-Hash im Hot-Loop.
#[pyclass(name = "LtreeStore")]
struct PyLtreeStore {
    inner: crate::LtreeStore,
}

#[pymethods]
impl PyLtreeStore {
    #[new]
    #[pyo3(signature = (paths))]
    fn new(paths: Vec<String>) -> PyResult<Self> {
        Ok(PyLtreeStore {
            inner: crate::LtreeStore::new(&paths),
        })
    }

    fn subtree<'py>(&self, py: Python<'py>, root: &str) -> PyResult<Bound<'py, PyDict>> {
        let r = py.detach(|| self.inner.subtree(root));
        subtree_to_py(py, &r)
    }

    /// subtree als JSON-String (schneller FFI-Pfad).
    fn subtree_json<'py>(&self, py: Python<'py>, root: &str) -> PyResult<Bound<'py, PyAny>> {
        let r = py.detach(|| self.inner.subtree(root));
        Ok(pyo3::types::PyString::new(py, &subtree_to_json(&r)).into_any())
    }

    /// Direkte Kinder: Liste (kind_pfad_text, eingabe_indices-Liste).
    fn children_of<'py>(&self, py: Python<'py>, path: &str) -> PyResult<Bound<'py, PyList>> {
        let kinder = py.detach(|| self.inner.children_of(path));
        let l = PyList::empty(py);
        for (text, origs) in kinder {
            l.append((text, origs))?;
        }
        Ok(l)
    }

    /// Vorfahren eines Pfads: dict {texts, indices}.
    fn ancestors_of<'py>(&self, py: Python<'py>, path: &str) -> PyResult<Bound<'py, PyDict>> {
        let r = py.detach(|| self.inner.ancestors_of(path));
        ancestors_to_py(py, &r)
    }

    /// Diagnostik: (Pfad-Anzahl, Label-Anzahl, Group-Anzahl, Node-Anzahl,
    /// Entry-Anzahl).
    fn stats(&self) -> (usize, usize, usize, usize, usize) {
        self.inner.stats()
    }
}

// ---------------------------------------------------------------------------
// Modul
// ---------------------------------------------------------------------------

/// Engine-Version (Diagnostik im Backend).
#[pyfunction]
fn engine_version() -> &'static str {
    crate::version()
}

#[pymodule]
fn julyve_ltree(_py: Python<'_>, m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(pyo3_subtree, m)?)?;
    m.add_function(wrap_pyfunction!(pyo3_subtree_json, m)?)?;
    m.add_function(wrap_pyfunction!(pyo3_ancestors, m)?)?;
    m.add_function(wrap_pyfunction!(pyo3_ancestors_json, m)?)?;
    m.add_function(wrap_pyfunction!(pyo3_depth_sort, m)?)?;
    m.add_function(wrap_pyfunction!(pyo3_depth_sort_json, m)?)?;
    m.add_function(wrap_pyfunction!(pyo3_nlevel, m)?)?;
    m.add_function(wrap_pyfunction!(pyo3_lca, m)?)?;
    m.add_function(wrap_pyfunction!(pyo3_is_descendant, m)?)?;
    m.add_function(wrap_pyfunction!(pyo3_is_valid_ltree, m)?)?;
    m.add_function(wrap_pyfunction!(engine_version, m)?)?;
    m.add_class::<PyLtreeStore>()?;
    m.add("__version__", crate::version())?;
    Ok(())
}
