//! PyO3-Bindings: Python-Modul `julyve_mcp`.
//!
//! JSON-in / JSON-out über die FFI-Grenze (wie julyve_graph.blast_radius_json):
//! Python parst/erzeugt mit orjson, Rust decode/encodiert mit serde_json.
//! Alle Funktionen erlauben allow_threads (kein Python-Objekt im Kern).

use pyo3::prelude::*;

/// Ein Request-Objekt (JSON-RPC) decodieren: gibt (ist_error, frame_json)
/// als 2er-Tuple aus Strings zurück. ist_error=1 => frame_json ist ein
/// fertiger JSON-RPC-Error-Frame (mit id oder id=null); ist_error=0 =>
/// frame_json ist ein validiertes {jsonrpc, id?, method, params?}-Objekt.
#[pyfunction]
#[pyo3(name = "decode_request")]
fn py_decode_request<'py>(
    py: Python<'py>,
    raw: &str,
) -> PyResult<(u8, String)> {
    let mut out = py
        .allow_threads(|| crate::decode_batch(raw))
        .into_iter();
    let (ist_error, frame) = out
        .next()
        .ok_or_else(|| pyo3::exceptions::PyValueError::new_err("leerer Batch"))?;
    Ok((ist_error as u8, frame))
}

/// Batch (JSON-Array) decodieren: Liste (ist_error, frame_json).
#[pyfunction]
#[pyo3(name = "decode_requests")]
fn py_decode_requests<'py>(
    py: Python<'py>,
    raw: &str,
) -> PyResult<Vec<(u8, String)>> {
    Ok(py
        .allow_threads(|| crate::decode_batch(raw))
        .into_iter()
        .map(|(e, f)| (e as u8, f))
        .collect())
}

/// initialize-Ergebnis als JSON-String.
/// client_proto_version: Client-Wunsch aus params.protocolVersion (Optional).
#[pyfunction]
#[pyo3(name = "initialize", signature = (client_proto_version=None))]
fn py_initialize<'py>(
    py: Python<'py>,
    client_proto_version: Option<String>,
) -> PyResult<String> {
    let r = py.allow_threads(|| crate::initialize(
        client_proto_version.as_deref(),
    ));
    Ok(r.to_string())
}

/// HTTP-Transport-Plan (Streamable HTTP): (status, content_type, body_mit_sse).
/// body: Response-Frame oder -Batch als JSON-String; None => leer (202).
///
/// (status, ctype, body|None) — Python mappt None->"": 202 ohne Body.
#[allow(clippy::type_complexity)]
#[pyfunction]
#[pyo3(name = "http_plan", signature = (accept=None, is_batch=true, error_code=None, hat_response=true, body=""))]
fn py_http_plan<'py>(
    py: Python<'py>,
    accept: Option<String>,
    is_batch: bool,
    error_code: Option<i64>,
    hat_response: bool,
    body: &str,
) -> PyResult<(u16, &'static str, Option<String>)> {
    let (status, ctype, o) = py.allow_threads(|| {
        crate::http_plan(
            accept.as_deref(),
            is_batch,
            error_code,
            hat_response,
            body,
        )
    });
    Ok((status, ctype, o))
}

/// Zero-Trust Gate bewerten: (erlaubt, uebergang_zu_draft, grund).
#[pyfunction]
#[pyo3(name = "gate_evaluate")]
fn py_gate_evaluate(
    is_agentic: bool,
    lx_state: &str,
) -> (bool, bool, String) {
    crate::gate_bewerten(is_agentic, lx_state)
}

/// is_agentic aus User-JSON bestimmen (fail-closed: fehlt/ungültig => Agent).
#[pyfunction]
#[pyo3(name = "is_agentic_from_user")]
fn py_is_agentic_from_user(user_json: &str) -> bool {
    crate::ist_agentic(user_json)
}

/// Draft-Datensatz als JSON-String (identisches Schema wie Python-Gate-Dict).
/// Reihenfolge wie der Python-Aufruf: draft_id zuerst, patch als letzten
/// Param (JSON-String), damit kwargs/kleiner Aufruf unmissverständlich sind.
#[pyfunction]
#[pyo3(name = "draft_json")]
fn py_draft_json(
    draft_id: &str,
    agent_user_id: &str,
    begruendung: &str,
    gate_grund: &str,
    properties_patch: &str,
    created_at: &str,
) -> PyResult<String> {
    let patch: serde_json::Value = serde_json::from_str(properties_patch)
        .map_err(|e| {
            pyo3::exceptions::PyValueError::new_err(format!(
                "properties_patch ist kein gültiges JSON-Objekt: {e}"
            ))
        })?;
    Ok(crate::draft_json(
        draft_id,
        agent_user_id,
        &patch,
        begruendung,
        gate_grund,
        created_at,
    )
    .to_string())
}

/// Gate-Antwort (tools/call-Ergebnis) als JSON-String.
#[pyfunction]
#[pyo3(name = "gate_response_json")]
fn py_gate_response_json(node_id: &str, draft_id: &str) -> String {
    crate::gate_response_json(node_id, draft_id).to_string()
}

/// Server-Info (Name/Version des Streamable-HTTP-Servers).
#[pyfunction]
#[pyo3(name = "server_info")]
fn py_server_info<'py>(py: Python<'py>) -> PyResult<String> {
    let info = py.allow_threads(|| {
        serde_json::json!({
            "name": crate::SERVER_NAME,
            "version": crate::SERVER_VERSION,
        })
    });
    Ok(info.to_string())
}

/// Engine-Version (Diagnostik, wie julyve_graph.engine_version).
#[pyfunction]
fn engine_version() -> &'static str {
    crate::version()
}

#[pymodule]
fn julyve_mcp(_py: Python<'_>, m: &PyModule) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(py_decode_request, m)?)?;
    m.add_function(wrap_pyfunction!(py_decode_requests, m)?)?;
    m.add_function(wrap_pyfunction!(py_initialize, m)?)?;
    m.add_function(wrap_pyfunction!(py_http_plan, m)?);
    m.add_function(wrap_pyfunction!(py_gate_evaluate, m)?)?;
    m.add_function(wrap_pyfunction!(py_is_agentic_from_user, m)?)?;
    m.add_function(wrap_pyfunction!(py_draft_json, m)?)?;
    m.add_function(wrap_pyfunction!(py_gate_response_json, m)?)?;
    m.add_function(wrap_pyfunction!(py_server_info, m)?)?;
    m.add_function(wrap_pyfunction!(engine_version, m)?)?;
    m.add("__version__", crate::version())?;
    Ok(())
}
