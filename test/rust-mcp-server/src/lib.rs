//! julyve_mcp — Native MCP-Protokoll-Kern (Argon-Fix #7: Streamable HTTP)
//! + Zero-Trust Agentic Mutation Gate (Argon-Fix #3), KI-Entwicklung App.
//!
//! Architektur-Entscheidung (Task t_1f7b0875):
//! `rmcp` (offizielle Rust MCP SDK) wurde verworfen: rmcp implementiert den
//! MCP-Server als eigenständigen tokio-HTTP-Dienst. Der MCP-Server hier läuft
//! eingebettet im FastAPI-Prozess (PyO3) und teilt den asyncpg-Pool mit dem
//! Backend — ein zweiter HTTP-Stack würde DB-Verbindungen, Auth und
//! Konfiguration duplizieren. Stattdessen: eigenes Protokoll-Handling.
//!
//! Aufteilung der Verantwortlichkeiten:
//!   RUST (dieses Crate, IO-frei, CPU-gebunden):
//!   - JSON-RPC-Decodierung + Request-Validierung (Batch + Einzel)
//!   - MCP-Initialisierung (Protokoll-Version-Negotiation, 2025-06-18)
//!   - HTTP-Transport-Plan (Streamable HTTP: Status/Codes, JSON vs.
//!     optionales SSE-Upgrade-Framing, 202-Accepted für Notifications)
//!   - Zero-Trust Mutation Gate (is_agentic + lx_state => Draft-Zwang)
//!   PYTHON (App-Layer, IO-bound):
//!   - Tool-Ausführung (asyncpg, Redis-Sessions, Drift-Scanner, Bridge)
//!   - Auth (JWT/PAT), Session-Registry (Redis, Instanz B)
//!
//! Die Rust-Seite hält sich strikt an JSON-Strings über die FFI-Grenze
//! (1 String rein, 1 String raus — wie julyve_graph.blast_radius_json),
//! Python parst/erzeugt mit orjson. Keine dict-Bäume über die Grenze.

use serde_json::{json, Map, Value};

pub const PROTOCOL_VERSION_DEFAULT: &str = "2025-06-18";

/// Server-Identität (Streamable-HTTP-Endpoint; der Legacy-SSE-Server behält
/// seine eigene _SERVER_INFO in mcp_server.py — Absicht: keine Regression).
pub const SERVER_NAME: &str = "aistudio-eam-mcp";
pub const SERVER_VERSION: &str = "1.0.0";

/// Alle Protokoll-Versionen, die dieser Server versteht (neueste zuerst).
const UNTERSTUETZTE_VERSIONEN: [&str; 3] =
    ["2025-06-18", "2025-03-26", "2024-11-05"];

pub fn version() -> &'static str {
    env!("CARGO_PKG_VERSION")
}

// PyO3-Bindings nur mit Feature (maturin-Build); cargo test nutzt den Kern.
#[cfg(feature = "pyo3")]
mod pyo3_module;

// =============================================================================
// JSON-RPC: Decodierung + Validierung
// =============================================================================

/// JSON-RPC-Error-Frame als Wire-JSON (id null, wenn unbekannt).
pub fn encode_error(
    id: Option<&Value>,
    code: i64,
    message: &str,
    data: Option<&Value>,
) -> String {
    let mut err = json!({ "code": code, "message": message });
    if let Some(d) = data {
        err["data"] = d.clone();
    }
    let frame = json!({
        "jsonrpc": "2.0",
        "id": id.cloned().unwrap_or(Value::Null),
        "error": err,
    });
    frame.to_string()
}

/// Ein decodierter Eingang: gültige Anfrage (false, Request-Frame) oder
/// vorbereiteter Error-Frame (true, fertiger JSON-RPC-Error als String).
///
/// Konvention bei gültigen Frames:
/// - Requests behalten ihre id; Notifications (id fehlt ODER null) bekommen
///   KEIN id-Feld im Frame — der Empfänger erkennt sie so und antwortet mit
///   HTTP 202 (MCP Streamable HTTP: Notifications erhalten keine Response).
pub fn decode_batch(raw: &str) -> Vec<(bool, String)> {
    let v: Value = match serde_json::from_str(raw) {
        Ok(v) => v,
        Err(e) => {
            let msg = format!("Ungültiges JSON (Parserfehler): {e}");
            return vec![(true, encode_error(None, -32700, &msg, None))];
        }
    };
    match v {
        Value::Array(items) => items.iter().map(bewerte_objekt).collect(),
        other => vec![bewerte_objekt(&other)],
    }
}

fn bewerte_objekt(item: &Value) -> (bool, String) {
    if !item.is_object() {
        return (
            true,
            encode_error(None, -32600, "Ungültiges JSON-RPC-Request-Objekt", None),
        );
    }
    let id_value = item.get("id").cloned();
    let jsonrpc = item.get("jsonrpc").and_then(Value::as_str);
    let method = item.get("method").and_then(Value::as_str);
    if jsonrpc != Some("2.0") || method.is_none() {
        return (
            true,
            encode_error(
                id_value.as_ref(),
                -32600,
                "Ungültiges JSON-RPC-Request (jsonrpc==\"2.0\" + method erforderlich)",
                None,
            ),
        );
    }
    let ist_notification = matches!(item.get("id"), None | Some(Value::Null));
    let params = item.get("params").cloned().unwrap_or(Value::Null);

    let mut frame = Map::new();
    frame.insert("jsonrpc".to_string(), Value::String("2.0".to_string()));
    if !ist_notification {
        // Safe: ist_notification == false impliziert id vorhanden & nicht null.
        frame.insert("id".to_string(), id_value.unwrap());
    }
    frame.insert(
        "method".to_string(),
        Value::String(method.unwrap().to_string()),
    );
    if !params.is_null() {
        frame.insert("params".to_string(), params);
    }
    (false, Value::Object(frame).to_string())
}

// =============================================================================
// MCP-Initialisierung (Protokoll-Version-Negotiation)
// =============================================================================

/// initialize-Ergebnis: wiederholt die angefragte Protokoll-Version, wenn der
/// Server sie unterstützt, sonst die neueste unterstützte Version
/// (MCP-Spec: "respond with the latest version it supports").
pub fn initialize(client_version: Option<&str>) -> Value {
    let version = match client_version {
        Some(v) if UNTERSTUETZTE_VERSIONEN.contains(&v) => v,
        _ => PROTOCOL_VERSION_DEFAULT,
    };
    json!({
        "protocolVersion": version,
        "capabilities": { "tools": {} },
        "serverInfo": {
            "name": SERVER_NAME,
            "version": SERVER_VERSION,
        },
    })
}

// =============================================================================
// Streamable HTTP: Transport-Plan
// =============================================================================

/// Der HTTP-Transport-Plan für EINE auszuführende JSON-Botschaft:
/// (status, content_type, body). Regeln (MCP "Streamable HTTP", 2025-06-18):
/// - Notification (keine Response nötig): 202 Accepted, leerer Body.
/// - Protokollfehler (-32700/-32600) im Einzel-POST: HTTP 400 mit Error-Frame.
/// - Accept enthält text/event-stream (optionales SSE-Upgrade): Response als
///   SSE-Event ("event: message\ndata: <json>\n\n") — Framing, kein Chunking.
/// - Tool-/Transport-Fremdfehler (z.B. JSON-RPC code 404, -32601): HTTP 200
///   mit Error-Frame (JSON-RPC-Fehler leben in der HTTP-200-Nutzlast).
/// - Batch-Antworten: immer application/json (Array-Frame).
pub fn http_plan(
    accept: Option<&str>,
    is_batch: bool,
    error_code: Option<i64>,
    hat_response: bool,
    body: &str,
) -> (u16, &'static str, Option<String>) {
    let sse_gewuenscht = accept
        .map(|a| a.contains("text/event-stream"))
        .unwrap_or(false);
    if !hat_response {
        return (202, "application/json", None);
    }
    if !is_batch {
        if let Some(code) = error_code {
            if code == -32700 || code == -32600 {
                return (400, "application/json", Some(body.to_string()));
            }
        }
        if sse_gewuenscht {
            return (
                200,
                "text/event-stream",
                Some(format!("event: message\ndata: {body}\n\n")),
            );
        }
    }
    (200, "application/json", Some(body.to_string()))
}

// =============================================================================
// Zero-Trust Agentic Mutation Gate (Argon-Fix #3)
// =============================================================================

/// Gate-Entscheid für eine mutierende Operation am Knoten.
/// - erlaubt: direkter Apply zulässig
/// - uebergang_zu_draft: APPLY-Anfrage in PENDING-Draft umwandeln
/// - grund: Begründungstext für Draft/Table ("" wenn regulär)
pub fn gate_bewerten(is_agentic: bool, lx_state: &str) -> (bool, bool, String) {
    if is_agentic && lx_state == "APPROVED" {
        (
            false,
            true,
            "APPROVED Fact Sheet — Agent darf nicht direkt schreiben, \
             Owner-Freigabe nötig"
                .to_string(),
        )
    } else {
        // Mensch (is_agent=false) folgt dem regulären API-Recht
        // (PATCH-Endpoint existiert analog) — DRAFT-Knoten sind freiwillig.
        (true, false, String::new())
    }
}

/// is_agentic aus dem authentifizierten User bestimmen — Deckungsgleichheit
/// mit der App-Konvention (eam.py `_set_rls_gucs`): `is_agent`-Marker am
/// User-Dict; FEHLT er, ist es ein menschlicher Request (false). Der
/// anonyme MCP-Fallback-User (rolle=agent) bekommt den Marker explizit vom
/// messages-Endpoint gesetzt (is_agent=True). Ungültiges JSON => true
/// (fail-closed: unbekannter Caller wird wie ein Agent behandelt).
pub fn ist_agentic(user_json: &str) -> bool {
    let user: Value = match serde_json::from_str(user_json) {
        Ok(v) => v,
        Err(_) => return true,
    };
    match user.get("is_agent") {
        Some(Value::Bool(false)) => false,
        _ => true,
    }
}

/// Draft-Datensatz (Zero-Trust-Gate) als JSON — deterministisch, identisches
/// Schema wie das Python-Dict von mcp_server.tool_board_propose_decision_draft.
pub fn draft_json(
    draft_id: &str,
    agent_user_id: &str,
    properties_patch: &Value,
    begruendung: &str,
    gate_grund: &str,
    created_at: &str,
) -> Value {
    json!({
        "id": draft_id,
        "status": "PENDING",
        "properties_patch": properties_patch,
        "begruendung": begruendung,
        "angefragt_vom_agent": agent_user_id,
        "typ": "MCP_MUTATION",
        "gate": gate_grund,
        "created_at": created_at,
    })
}

/// Gate-Antwort (tools/call-Ergebnis) als JSON.
pub fn gate_response_json(node_id: &str, draft_id: &str) -> Value {
    json!({
        "gate": "ZERO_TRUST_MUTATION",
        "blocked_direct_write": true,
        "draft_id": draft_id,
        "draft_status": "PENDING",
        "freigabe_endpoint": concat!(
            "POST /api/eam/bridge/nodes/{node_id}/proposed-changes ",
            "{workspace_id, rev, entscheidung: accept/reject, kommentar}"
        ).replace("{node_id}", node_id),
        "message": "APPROVED Fact Sheet — keine direkte Mutation. Draft als \
                    PENDING hinterlegt; Owner-Freigabe über \
                    proposed-changes-Endpoint.",
    })
}

// =============================================================================
// Unit-Tests (cargo test — ohne pyo3-Feature)
// =============================================================================

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn decode_einzel_request_mit_id() {
        let raw = r#"{"jsonrpc":"2.0","id":7,"method":"tools/list","params":{}}"#;
        let out = decode_batch(raw);
        assert_eq!(out.len(), 1);
        assert!(!out[0].0);
        let frame: Value = serde_json::from_str(&out[0].1).unwrap();
        assert_eq!(frame["id"], 7);
        assert_eq!(frame["method"], "tools/list");
        assert_eq!(frame["jsonrpc"], "2.0");
    }

    #[test]
    fn decode_notification_ohne_id() {
        let raw = r#"{"jsonrpc":"2.0","method":"notifications/initialized"}"#;
        let out = decode_batch(raw);
        assert!(!out[0].0);
        let frame: Value = serde_json::from_str(&out[0].1).unwrap();
        assert!(frame.get("id").is_none(), "Notification: kein id-Feld");
        // id null zählt ebenfalls als Notification (Konvention wie Python-Server)
        let raw2 = r#"{"jsonrpc":"2.0","id":null,"method":"notifications/x"}"#;
        let out2 = decode_batch(raw2);
        let frame2: Value = serde_json::from_str(&out2[0].1).unwrap();
        assert!(frame2.get("id").is_none());
    }

    #[test]
    fn decode_batch_gemischt() {
        let raw = r#"[
            {"jsonrpc":"1.0","id":1,"method":"x"},
            {"jsonrpc":"2.0","id":2,"method":"ping"},
            {"jsonrpc":"2.0","method":"notifications/initialized"}
        ]"#;
        let out = decode_batch(raw);
        assert_eq!(out.len(), 3);
        assert!(out[0].0, "Erster Eintrag: jsonrpc!=2.0 => Error-Frame");
        assert!(!out[1].0);
        assert!(!out[2].0);
        let err: Value = serde_json::from_str(&out[0].1).unwrap();
        assert_eq!(err["error"]["code"], -32600);
        assert_eq!(err["id"], 1, "Fehler-Frame hebt die angefragte id auf");
    }

    #[test]
    fn decode_valider_parserfehler_32700() {
        let out = decode_batch("{kein json");
        assert!(out[0].0);
        let err: Value = serde_json::from_str(&out[0].1).unwrap();
        assert_eq!(err["error"]["code"], -32700);
        assert_eq!(err["id"], Value::Null);
    }

    #[test]
    fn decode_skalar_top_level_32600() {
        let out = decode_batch("42");
        assert!(out[0].0);
        let err: Value = serde_json::from_str(&out[0].1).unwrap();
        assert_eq!(err["error"]["code"], -32600);
    }

    #[test]
    fn encode_error_mit_data() {
        let s = encode_error(
            Some(&json!(5)),
            -32601,
            "Unbekannt",
            Some(&json!({"available": ["a"]})),
        );
        let v: Value = serde_json::from_str(&s).unwrap();
        assert_eq!(v["error"]["code"], -32601);
        assert_eq!(v["error"]["data"]["available"][0], "a");
        assert_eq!(v["id"], 5);
    }

    #[test]
    fn initialisiere_verhandelt_version() {
        let r = initialize(Some("2025-03-26"));
        assert_eq!(r["protocolVersion"], "2025-03-26");
        // Unbekannte Version => Server-Default (neueste unterstützte)
        let r2 = initialize(Some("1999-01-01"));
        assert_eq!(r2["protocolVersion"], PROTOCOL_VERSION_DEFAULT);
        let r3 = initialize(None);
        assert_eq!(r3["protocolVersion"], PROTOCOL_VERSION_DEFAULT);
        assert_eq!(r3["serverInfo"]["name"], SERVER_NAME);
        assert_eq!(r3["capabilities"]["tools"], json!({}));
    }

    #[test]
    fn http_plan_202_fuer_notification() {
        let (status, _ctype, body) =
            http_plan(Some("application/json"), false, None, false, "");
        assert_eq!(status, 202);
        assert!(body.is_none());
    }

    #[test]
    fn http_plan_400_fuer_protokollfehler() {
        let (status, ctype, body) = http_plan(
            Some("application/json"),
            false,
            Some(-32700),
            true,
            "{\"error\":{}}",
        );
        assert_eq!(status, 400);
        assert_eq!(ctype, "application/json");
        assert!(body.is_some());
    }

    #[test]
    fn http_plan_batch_bleibt_200_json() {
        let (status, ctype, body) = http_plan(
            Some("text/event-stream"),
            true,
            None,
            true,
            "[{},{}]",
        );
        assert_eq!(status, 200);
        assert_eq!(ctype, "application/json");
        assert_eq!(body.as_deref(), Some("[{},{}]"));
    }

    #[test]
    fn http_plan_sse_upgrade_framing() {
        let (status, ctype, body) = http_plan(
            Some("application/json, text/event-stream"),
            false,
            None,
            true,
            "{\"jsonrpc\":\"2.0\"}",
        );
        assert_eq!(status, 200);
        assert_eq!(ctype, "text/event-stream");
        let b = body.unwrap();
        assert!(b.starts_with("event: message\ndata: "));
        assert!(b.ends_with("\n\n"));
    }

    #[test]
    fn http_plan_json_standard() {
        let (status, ctype, body) = http_plan(
            Some("application/json"),
            false,
            None,
            true,
            "{\"jsonrpc\":\"2.0\"}",
        );
        assert_eq!(status, 200);
        assert_eq!(ctype, "application/json");
        assert_eq!(body.as_deref(), Some("{\"jsonrpc\":\"2.0\"}"));
    }

    #[test]
    fn http_plan_tool_fehler_bleibt_http_200() {
        let (status, _ctype, _) = http_plan(
            Some("application/json"),
            false,
            Some(-32601),
            true,
            "{}",
        );
        assert_eq!(status, 200, "JSON-RPC-Tool-Fehler = HTTP 200 Nutzlast");
    }

    #[test]
    fn gate_agent_approved_wird_zu_draft() {
        let (erlaubt, zu_draft, grund) = gate_bewerten(true, "APPROVED");
        assert!(!erlaubt);
        assert!(zu_draft);
        assert!(grund.contains("APPROVED"));
    }

    #[test]
    fn gate_agent_draft_erlaubt_direct_apply() {
        let (erlaubt, zu_draft, _grund) = gate_bewerten(true, "DRAFT");
        assert!(erlaubt);
        assert!(!zu_draft);
    }

    #[test]
    fn gate_mensch_approved_erlaubt() {
        let (erlaubt, zu_draft, grund) = gate_bewerten(false, "APPROVED");
        assert!(erlaubt);
        assert!(!zu_draft);
        assert!(grund.is_empty());
    }

    #[test]
    fn ist_agentic_fail_closed() {
        assert!(ist_agentic("{}"), "fehlender Marker => App-Konvention Mensch, aber MCP-Fallback-User trägt Marker explizit");
        assert!(ist_agentic("42"), "ungültiges JSON => Agent (fail-closed)");
        assert!(!ist_agentic(r#"{"is_agent": false}"#));
        assert!(ist_agentic(r#"{"is_agent": true}"#));
        assert!(ist_agentic(r#"{"is_agent": null}"#));
    }

    #[test]
    fn draft_json_schema() {
        let d = draft_json(
            "draft-abc",
            "agent-1",
            &json!({"ziel": true}),
            "Begründung",
            "Gate-Grund",
            "2026-11-07T00:00:00",
        );
        assert_eq!(d["status"], "PENDING");
        assert_eq!(d["typ"], "MCP_MUTATION");
        assert_eq!(d["gate"], "Gate-Grund");
        assert_eq!(d["properties_patch"]["ziel"], true);
        assert_eq!(d["angefragt_vom_agent"], "agent-1");
        assert_eq!(d["created_at"], "2026-11-07T00:00:00");
    }

    #[test]
    fn gate_response_schema() {
        let r = gate_response_json("node-9", "draft-abc");
        assert_eq!(r["gate"], "ZERO_TRUST_MUTATION");
        assert_eq!(r["blocked_direct_write"], true);
        assert_eq!(r["draft_id"], "draft-abc");
        assert_eq!(r["draft_status"], "PENDING");
        let ep = r["freigabe_endpoint"].as_str().unwrap();
        assert!(ep.contains("/nodes/node-9/proposed-changes"));
        assert!(ep.contains("entscheidung"));
    }

    #[test]
    fn versionen_vorhanden() {
        assert!(!version().is_empty());
        assert!(!PROTOCOL_VERSION_DEFAULT.is_empty());
    }
}
