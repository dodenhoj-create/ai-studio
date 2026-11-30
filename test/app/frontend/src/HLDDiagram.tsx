// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

/**
 * HLDDiagram (Sprint 3.2) — High-Level Design Blueprint (Schichten-Diagramm).
 *
 * Darstellung als Schichten:
 *   LAYER_1_EAM    (Application, DataObject, ITArchitecture)
 *   LAYER_1_5      (Technical Stack / Standards)
 *   LAYER_2        (KI-Entwicklungs-Objekte)
 *   LAYER_0        (Run Environment, Docker)
 *
 * React Flow mit Dagre-Layout (rankdir TB), Kanten zeigen Abhängigkeiten.
 */
import { useEffect, useState } from 'react'
import JulyveUnifiedCanvas from './JulyveUnifiedCanvas'
import { api, type EamGraphAntwort, type EamNode } from './api'

interface HLDDiagramProps {
  workspaceId: string
  /** Optional: Application-ID für den Blueprint. */
  applicationId?: string | null
}

/** Schicht-Mapping für die visuelle Gruppierung. */
const LAYER_LABEL: Record<string, string> = {
  LAYER_1_EAM: 'Ebene 1 — EAM',
  LAYER_1_5: 'Ebene 1.5 — Standards',
  LAYER_2: 'Ebene 2 — KI-Entwicklung',
  LAYER_0: 'Ebene 0 — Laufzeit',
}

export default function HLDDiagram({ workspaceId, applicationId }: HLDDiagramProps) {
  const [applicationen, setApplicationen] = useState<EamNode[]>([])
  const [selectedApp, setSelectedApp] = useState<string | null>(applicationId ?? null)
  const [graph, setGraph] = useState<EamGraphAntwort | null>(null)
  const [ladezustand, setLadezustand] = useState<'idle' | 'lade-apps' | 'lade-graph'>('idle')
  const [fehler, setFehler] = useState<string | null>(null)

  // Applicationen laden
  useEffect(() => {
    if (applicationId) return
    setLadezustand('lade-apps')
    void (async () => {
      try {
        const res = await api.eamInventory(workspaceId, { type: 'Application', limit: 200 })
        setApplicationen(res.items)
      } catch (e) {
        setFehler(e instanceof Error ? e.message : String(e))
      } finally {
        setLadezustand('idle')
      }
    })()
  }, [workspaceId, applicationId])

  // Graph laden
  useEffect(() => {
    if (!selectedApp) return
    setLadezustand('lade-graph')
    void (async () => {
      try {
        // HLD holt den Blast Radius aus Sicht der Application (depth 3)
        const g = await api.eamGraph(selectedApp, workspaceId, { depth: 3, limit: 500 })
        setGraph(g)
        setFehler(null)
      } catch (e) {
        setFehler(e instanceof Error ? e.message : String(e))
      } finally {
        setLadezustand('idle')
      }
    })()
  }, [selectedApp, workspaceId])

  const appName = graph?.nodes.find(n => n.id === selectedApp)?.name ?? '—'

  // Auswahl-Dialog
  if (!graph && ladezustand !== 'lade-graph') {
    return (
      <div style={{ padding: 28, fontFamily: 'system-ui, sans-serif' }}>
        <h2 style={{ fontSize: 16, fontWeight: 600, color: '#e8eaed', marginBottom: 16 }}>
          🏛️ HLD Blueprint
        </h2>
        <p style={{ fontSize: 13, color: '#9aa0a6', marginBottom: 20 }}>
          Wähle eine Application für das High-Level Design (Schichten-Diagramm).
        </p>
        {ladezustand === 'lade-apps' && (
          <div style={{ color: '#9aa0a6', fontSize: 13 }}>Lade Applicationen…</div>
        )}
        {fehler && <div style={{ color: '#f87171', fontSize: 13, marginBottom: 12 }}>{fehler}</div>}
        <div style={{ display: 'flex', flexDirection: 'column', gap: 8, maxWidth: 480 }}>
          {applicationen.map(app => (
            <button
              key={app.id}
              type="button"
              onClick={() => setSelectedApp(app.id)}
              style={{
                background: '#1e2128', color: '#e8eaed', border: '1px solid #2a2e35',
                borderRadius: 8, padding: '10px 14px', fontSize: 13,
                cursor: 'pointer', textAlign: 'left',
                display: 'flex', alignItems: 'center', gap: 8,
              }}
            >
              <span>🟦</span>
              <span>{app.name}</span>
              <span style={{ marginLeft: 'auto', fontSize: 11, color: '#6b7280' }}>
                {app.layer}
              </span>
            </button>
          ))}
          {applicationen.length === 0 && ladezustand === 'idle' && (
            <div style={{ color: '#6b7280', fontSize: 13, padding: 12 }}>
              Keine Applicationen gefunden.
            </div>
          )}
        </div>
      </div>
    )
  }

  // Diagramm-Ansicht
  return (
    <div style={{ display: 'flex', flexDirection: 'column', width: '100%', height: '100%' }}>
      <div style={{
        display: 'flex', alignItems: 'center', gap: 12,
        padding: '10px 16px', borderBottom: '1px solid #2a2e35',
        background: '#14161a', fontFamily: 'system-ui, sans-serif',
      }}>
        <button
          type="button"
          onClick={() => { setGraph(null); setSelectedApp(null) }}
          style={{
            background: '#23262c', color: '#e8eaed', border: '1px solid #2a2e35',
            borderRadius: 6, padding: '5px 10px', fontSize: 12, cursor: 'pointer',
          }}
        >
          ← Zurück
        </button>
        <span style={{ fontSize: 14, fontWeight: 600, color: '#e8eaed' }}>
          🏛️ HLD Blueprint — {appName}
        </span>
        {ladezustand === 'lade-graph' && (
          <span style={{ fontSize: 12, color: '#9aa0a6' }}>Lade Graph…</span>
        )}
        {fehler && (
          <span style={{ fontSize: 12, color: '#f87171' }}>{fehler}</span>
        )}
        {graph && (
          <span style={{ marginLeft: 'auto', fontSize: 12, color: '#6b7280' }}>
            {graph.node_count} Knoten · {graph.edge_count} Kanten
          </span>
        )}
      </div>

      {/* Schichten-Legende */}
      <div style={{
        display: 'flex', gap: 16, padding: '8px 16px',
        background: '#14161a', borderBottom: '1px solid #1e2128',
        fontFamily: 'system-ui, sans-serif', fontSize: 11, color: '#9aa0a6',
      }}>
        {Object.entries(LAYER_LABEL).map(([key, label]) => (
          <span key={key} style={{ display: 'flex', alignItems: 'center', gap: 4 }}>
            <span style={{
              width: 8, height: 8, borderRadius: 2,
              background: key === 'LAYER_1_EAM' ? '#3b82f6' :
                          key === 'LAYER_1_5' ? '#f59e0b' :
                          key === 'LAYER_2' ? '#22c55e' : '#06b6d4',
            }} />
            {label}
          </span>
        ))}
      </div>

      <div style={{ flex: 1, minHeight: 0 }}>
        {graph && (
          <JulyveUnifiedCanvas
            nodes={graph.nodes}
            edges={graph.edges}
            rootId={graph.root_id}
            rankdir="TB"
            height="100%"
          />
        )}
      </div>
    </div>
  )
}
