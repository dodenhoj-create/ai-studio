// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

/**
 * DataFlowDiagram (Sprint 3.2) — automatischer Schnittstellen-Datenfluss.
 *
 * Lädt den Graph einer Application (Application als Wurzel, Interfaces als
 * Kinder, DataObjects dahinter) und rendert ihn mit dem UnifiedCanvas.
 * "New Data Flow Diagram" → Application wählen → Auto-Layout.
 */
import { useCallback, useEffect, useState } from 'react'
import JulyveUnifiedCanvas from './JulyveUnifiedCanvas'
import { api, type EamGraphAntwort, type EamNode } from './api'

interface DataFlowDiagramProps {
  workspaceId: string
  /** Vorausgewählte Application-ID (optional). */
  applicationId?: string | null
}

export default function DataFlowDiagram({ workspaceId, applicationId }: DataFlowDiagramProps) {
  const [applicationen, setApplicationen] = useState<EamNode[]>([])
  const [selectedApp, setSelectedApp] = useState<string | null>(applicationId ?? null)
  const [graph, setGraph] = useState<EamGraphAntwort | null>(null)
  const [ladezustand, setLadezustand] = useState<'idle' | 'lade-apps' | 'lade-graph'>('idle')
  const [fehler, setFehler] = useState<string | null>(null)
  const [depth, setDepth] = useState(2)

  // Applicationen laden (für den Auswahl-Dialog)
  useEffect(() => {
    if (applicationId) return // schon vorausgewählt
    setLadezustand('lade-apps')
    void (async () => {
      try {
        const res = await api.eamInventory(workspaceId, { type: 'Application', limit: 200 })
        setApplicationen(res.items)
        setFehler(null)
      } catch (e) {
        setFehler(e instanceof Error ? e.message : String(e))
      } finally {
        setLadezustand('idle')
      }
    })()
  }, [workspaceId, applicationId])

  // Graph laden, wenn eine Application gewählt wurde
  const graphLaden = useCallback(async (appId: string, d: number) => {
    setLadezustand('lade-graph')
    try {
      const g = await api.eamGraph(appId, workspaceId, { depth: d, direction: 'both', limit: 500 })
      setGraph(g)
      setFehler(null)
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
      setGraph(null)
    } finally {
      setLadezustand('idle')
    }
  }, [workspaceId])

  useEffect(() => {
    if (selectedApp) void graphLaden(selectedApp, depth)
  }, [selectedApp, depth, graphLaden])

  // Kein Graph geladen → Application-Auswahl anzeigen
  if (!graph && ladezustand !== 'lade-graph') {
    return (
      <div style={{ padding: 28, fontFamily: 'system-ui, sans-serif' }}>
        <h2 style={{ fontSize: 16, fontWeight: 600, color: '#e8eaed', marginBottom: 16 }}>
          📊 Data Flow Diagram
        </h2>
        <p style={{ fontSize: 13, color: '#9aa0a6', marginBottom: 20 }}>
          Wähle eine Application, um deren Schnittstellen-Datenfluss automatisch zu visualisieren.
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
                {app.status}
              </span>
            </button>
          ))}
          {applicationen.length === 0 && ladezustand === 'idle' && (
            <div style={{ color: '#6b7280', fontSize: 13, padding: 12 }}>
              Keine Applicationen im Inventory gefunden.
            </div>
          )}
        </div>
      </div>
    )
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', width: '100%', height: '100%' }}>
      {/* Toolbar */}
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
          📊 Data Flow
        </span>
        <label style={{ fontSize: 12, color: '#9aa0a6', display: 'flex', alignItems: 'center', gap: 6 }}>
          Tiefe:
          <select
            value={depth}
            onChange={e => setDepth(Number(e.target.value))}
            style={{
              background: '#1e2128', color: '#e8eaed', border: '1px solid #2a2e35',
              borderRadius: 4, padding: '3px 6px', fontSize: 12,
            }}
          >
            <option value={1}>1 (direkt)</option>
            <option value={2}>2</option>
            <option value={3}>3</option>
          </select>
        </label>
        {ladezustand === 'lade-graph' && (
          <span style={{ fontSize: 12, color: '#9aa0a6' }}>Lade Graph…</span>
        )}
        {fehler && (
          <span style={{ fontSize: 12, color: '#f87171' }}>{fehler}</span>
        )}
        {graph && (
          <span style={{ marginLeft: 'auto', fontSize: 12, color: '#6b7280' }}>
            {graph.node_count} Knoten · {graph.edge_count} Kanten
            {graph.truncated && ' (gekürzt)'}
          </span>
        )}
      </div>

      {/* Canvas */}
      <div style={{ flex: 1, minHeight: 0 }}>
        {graph && (
          <JulyveUnifiedCanvas
            nodes={graph.nodes}
            edges={graph.edges}
            rootId={graph.root_id}
            rankdir="LR"
            height="100%"
          />
        )}
      </div>
    </div>
  )
}
