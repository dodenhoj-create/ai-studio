//! PyO3-Bindings: Python-Modul `julyve_graph`.
//!
//! Zwei Einstiegspunkte:
//! - `blast_radius(edges, start_node, max_depth, edge_types=None)` — stateless
//! - `GraphStore(edges, edge_types=None)` + `.blast_radius(start, depth)` —
//!   gecachter Store (Adjazenzliste einmal bauen, viele Abfragen)
//!
//! Rückgabe immer ein dict:
//! {affected_count, items: [{id, depth, via}], by_depth: {"1": [ids], ...},
//!  edge_count, max_depth_reached, engine: "rust", engine_version}

use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList, PyString};

fn result_to_json(r: &crate::BlastRadiusResult) -> String {
    // by_depth deterministisch (Tiefe numerisch sortiert).
    let mut keys: Vec<(usize, &Vec<String>)> = r
        .by_depth
        .iter()
        .map(|(k, v)| (k.parse::<usize>().unwrap_or(0), v))
        .collect();
    keys.sort_by_key(|(d, _)| *d);
    let by_depth: serde_json::Map<String, serde_json::Value> = keys
        .iter()
        .map(|(d, ids)| {
            (
                d.to_string(),
                serde_json::Value::Array(
                    ids.iter()
                        .map(|s| serde_json::Value::String(s.clone()))
                        .collect(),
                ),
            )
        })
        .collect();
    let items: Vec<serde_json::Value> = r
        .items
        .iter()
        .map(|it| {
            serde_json::json!({
                "id": it.id,
                "depth": it.depth,
                "via": it.via,
            })
        })
        .collect();
    let obj = serde_json::json!({
        "affected_count": r.affected_count,
        "items": items,
        "by_depth": by_depth,
        "edge_count": r.edge_count,
        "max_depth_reached": r.max_depth_reached,
        "engine": "rust",
        "engine_version": crate::version(),
    });
    obj.to_string()
}

fn erg_to_py<'py>(py: Python<'py>, r: &crate::BlastRadiusResult) -> PyResult<Bound<'py, PyDict>> {
    let d = PyDict::new(py);
    let items = PyList::empty(py);
    for it in &r.items {
        let item = PyDict::new(py);
        item.set_item("id", &it.id)?;
        item.set_item("depth", it.depth)?;
        item.set_item("via", it.via.clone())?;
        items.append(item)?;
    }
    // by_depth deterministisch ausgeben (Tiefe numerisch sortiert).
    let mut keys: Vec<(usize, &Vec<String>)> = r
        .by_depth
        .iter()
        .map(|(k, v)| (k.parse::<usize>().unwrap_or(0), v))
        .collect();
    keys.sort_by_key(|(d, _)| *d);
    let bd = PyDict::new(py);
    for (depth, ids) in keys {
        bd.set_item(depth.to_string(), ids)?;
    }
    d.set_item("affected_count", r.affected_count)?;
    d.set_item("items", items)?;
    d.set_item("by_depth", bd)?;
    d.set_item("edge_count", r.edge_count)?;
    d.set_item("max_depth_reached", r.max_depth_reached)?;
    d.set_item("engine", "rust")?;
    d.set_item("engine_version", crate::version())?;
    Ok(d)
}

/// Stateless Blast-Radius-BFS als JSON-String (schneller Pfad: ein Objekt
/// ueber die FFI-Grenze statt N dicts; Backend parst mit orjson).
#[pyfunction]
#[pyo3(name = "blast_radius_json", signature = (edges, start_node, max_depth, edge_types=None))]
fn pyo3_blast_radius_json<'py>(
    py: Python<'py>,
    edges: Vec<(String, String)>,
    start_node: &str,
    max_depth: usize,
    edge_types: Option<Vec<String>>,
) -> PyResult<Bound<'py, PyAny>> {
    let r = py.detach(|| crate::blast_radius(edges, edge_types, start_node, max_depth));
    let json = result_to_json(&r);
    Ok(PyString::new(py, &json).into_any())
}

/// Stateless Blast-Radius-BFS (Store-Bau + Traversierung in einem Aufruf).
#[pyfunction]
#[pyo3(name = "blast_radius", signature = (edges, start_node, max_depth, edge_types=None))]
fn pyo3_blast_radius<'py>(
    py: Python<'py>,
    edges: Vec<(String, String)>,
    start_node: &str,
    max_depth: usize,
    edge_types: Option<Vec<String>>,
) -> PyResult<Bound<'py, PyDict>> {
    // GIL freigeben während Rust rechnet (wichtig bei großen Graphen und
    // parallelen FastAPI-Requests).
    let r = py.detach(|| crate::blast_radius(edges, edge_types, start_node, max_depth));
    erg_to_py(py, &r)
}

/// Gecachter Graph-Store: Adjazenzliste einmal bauen (O(E)), jede
/// blast_radius()-Abfrage läuft danach in O(V+E).
#[pyclass(name = "GraphStore")]
struct PyGraphStore {
    inner: crate::GraphStore,
}

#[pymethods]
impl PyGraphStore {
    #[new]
    #[pyo3(signature = (edges, edge_types=None))]
    fn new(edges: Vec<(String, String)>, edge_types: Option<Vec<String>>) -> PyResult<Self> {
        Ok(PyGraphStore {
            inner: crate::GraphStore::with_edges(edges, edge_types),
        })
    }

    fn blast_radius<'py>(
        &self,
        py: Python<'py>,
        start_node: &str,
        max_depth: usize,
    ) -> PyResult<Bound<'py, PyDict>> {
        // detach verlangt eine Send-Borrow — GraphStore hält nur
        // Plain-Data (HashMap/String/usize), das ist Sync.
        let r = py.detach(|| self.inner.blast_radius(start_node, max_depth));
        erg_to_py(py, &r)
    }

    /// blast_radius als JSON-String (schneller Pfad, orjson-seitig parsen).
    fn blast_radius_json<'py>(
        &self,
        py: Python<'py>,
        start_node: &str,
        max_depth: usize,
    ) -> PyResult<Bound<'py, PyAny>> {
        let r = py.detach(|| self.inner.blast_radius(start_node, max_depth));
        let json = result_to_json(&r);
        Ok(PyString::new(py, &json).into_any())
    }

    /// Kanten/Knoten-Diagnostik: (Knoten mit Out-Degree > 0, Kantenzahl).
    fn stats(&self) -> (usize, usize) {
        self.inner.stats()
    }
}

/// Engine-Version (Diagnostik im Backend).
#[pyfunction]
fn engine_version() -> &'static str {
    crate::version()
}

#[pymodule]
fn julyve_graph(_py: Python<'_>, m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(pyo3_blast_radius, m)?)?;
    m.add_function(wrap_pyfunction!(engine_version, m)?)?;
    m.add_class::<PyGraphStore>()?;
    m.add("__version__", crate::version())?;
    Ok(())
}
