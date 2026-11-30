// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

/**
 * Diagrams (Sprint 3.2) — Diagramm-Katalog und Container für alle Diagramm-Modi.
 *
 * Route: #/diagrams
 * Modi:  Data Flow | Free Draw | Lucidchart Import | HLD | HLD Phoenix
 * Zusätzlich: Blast-Radius-Ansicht (für Rechtsklick im Inventory).
 */
import { useCallback, useEffect, useState } from 'react'
import JulyveUnifiedCanvas from './JulyveUnifiedCanvas'
import DataFlowDiagram from './DataFlowDiagram'
import FreeDrawCanvas from './FreeDrawCanvas'
import HLDDiagram from './HLDDiagram'
import { api, type EamGraphAntwort, type EamSearchItem } from './api'

// ---------------------------------------------------------------------------
// Typen
// ---------------------------------------------------------------------------

type DiagrammModus = 'katalog' | 'dataflow' | 'freedraw' | 'lucidchart' | 'hld' | 'phoenix'

interface DiagrammKarte {
  id: string
  modus: DiagrammModus
  icon: string
  titel: string
  beschreibung: string
  engine: 'React Flow' | 'G6 WebGL' | 'Hybrid'
  verfuegbar: boolean
}

const DIAGRAM_META: DiagrammKarte[] = [
  {
    id: 'dataflow', modus: 'dataflow', icon: '📊',
    titel: 'Data Flow Diagram',
    beschreibung: 'Automatischer Schnittstellen-Datenfluss: Application → Interface → Data Object. Knoten sind EAM-Objekte, Kanten sind Protokolle.',
    engine: 'Hybrid', verfuegbar: true,
  },
  {
    id: 'freedraw', modus: 'freedraw', icon: '✏️',
    titel: 'Free Draw',
    beschreibung: 'Freies Zeichnen mit Live-Fact-Sheet-Bindung. Knoten sind beliebig platzierbar und können mit EAM-Objekten verknüpft werden.',
    engine: 'React Flow', verfuegbar: true,
  },
  {
    id: 'lucidchart', modus: 'lucidchart', icon: '📥',
    titel: 'Lucidchart Import',
    beschreibung: 'Import von .vsdx- oder Lucidchart-Diagrammen (Katalog der AHD/GEHE-Bestandsdiagramme).',
    engine: 'React Flow', verfuegbar: true,
  },
  {
    id: 'hld', modus: 'hld', icon: '🏛️',
    titel: 'HLD Blueprint',
    beschreibung: 'High-Level Design als Schichten-Diagramm: Ebene 1 (EAM) → Ebene 2 (KI-Entwicklung) → Ebene 0 (Run Environment).',
    engine: 'React Flow', verfuegbar: true,
  },
  {
    id: 'phoenix', modus: 'phoenix', icon: '🔥',
    titel: 'HLD Phoenix',
    beschreibung: 'As-Is vs. To-Be Vergleich: Bestands-Architektur neben Ziel-Architektur (Split-View oder Overlay).',
    engine: 'React Flow', verfuegbar: true,
  },
]

// ---------------------------------------------------------------------------
// Blast Radius (rechter Klick im Inventory)
// ---------------------------------------------------------------------------

export function BlastRadius({ nodeId, workspaceId, onClose }: {
  nodeId: string
  workspaceId: string
  onClose: () => void
}) {
  const [graph, setGraph] = useState<EamGraphAntwort | null>(null)
  const [depth, setDepth] = useState(2)
  const [fehler, setFehler] = useState<string | null>(null)
  const [laden, setLaden] = useState(false)

  const ladenGraph = useCallback(async (d: number) => {
    setLaden(true)
    try {
      const g = await api.eamGraph(nodeId, workspaceId, { depth: d, limit: 1000 })
      setGraph(g)
      setFehler(null)
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
    } finally {
      setLaden(false)
    }
  }, [nodeId, workspaceId])

  useEffect(() => { void ladenGraph(depth) }, [depth, ladenGraph])

  const rootName = graph?.nodes.find(n => n.id === nodeId)?.name ?? '—'

  return (
    <div style={{
      position: 'fixed', inset: 0, background: 'rgba(0,0,0,.85)',
      display: 'flex', flexDirection: 'column', zIndex: 2000,
      fontFamily: 'system-ui, sans-serif',
    }}>
      {/* Header */}
      <div style={{
        display: 'flex', alignItems: 'center', gap: 12,
        padding: '10px 16px', background: '#14161a',
        borderBottom: '1px solid #2a2e35',
      }}>
        <span style={{ fontSize: 15, fontWeight: 700, color: '#e8eaed' }}>
          💥 Blast Radius — {rootName}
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
            {[1, 2, 3, 4].map(d => <option key={d} value={d}>{d}</option>)}
          </select>
        </label>
        {laden && <span style={{ fontSize: 12, color: '#9aa0a6' }}>Lade…</span>}
        {fehler && <span style={{ fontSize: 12, color: '#f87171' }}>{fehler}</span>}
        {graph && (
          <span style={{ marginLeft: 'auto', fontSize: 12, color: '#6b7280' }}>
            {graph.node_count} Knoten · {graph.edge_count} Kanten
            {graph.truncated && ' (gekürzt)'}
          </span>
        )}
        <button
          type="button"
          onClick={onClose}
          style={{
            background: '#23262c', color: '#e8eaed', border: '1px solid #2a2e35',
            borderRadius: 6, padding: '4px 12px', fontSize: 12, cursor: 'pointer',
          }}
        >✕ Schließen</button>
      </div>

      {/* Canvas */}
      <div style={{ flex: 1, minHeight: 0 }}>
        {graph && graph.node_count > 0 ? (
          <JulyveUnifiedCanvas
            nodes={graph.nodes}
            edges={graph.edges}
            rootId={graph.root_id}
            rankdir="LR"
            height="100%"
          />
        ) : !laden && !fehler ? (
          <div style={{
            display: 'flex', alignItems: 'center', justifyContent: 'center',
            height: '100%', color: '#6b7280', fontSize: 13,
          }}>
            Keine Beziehungen gefunden — der Knoten hat keine eingehenden/ausgehenden Kanten.
          </div>
        ) : null}
      </div>
    </div>
  )
}

// ---------------------------------------------------------------------------
// Haupt-View: Diagramm-Katalog
// ---------------------------------------------------------------------------

export default function Diagrams({ workspaceId }: { workspaceId: string }) {
  const [modus, setModus] = useState<DiagrammModus>('katalog')
  const [blastRadiusNode, setBlastRadiusNode] = useState<string | null>(null)

  // "Open Blast Radius" aus dem Inventory aufrufen: Custom Event hören
  useEffect(() => {
    const handler = (e: Event) => {
      const detail = (e as CustomEvent).detail as { node_id?: string } | undefined
      if (detail?.node_id) setBlastRadiusNode(detail.node_id)
    }
    window.addEventListener('open-blast-radius', handler)
    return () => window.removeEventListener('open-blast-radius', handler)
  }, [])

  // Unter-Views rendern
  if (modus === 'dataflow') {
    return (
      <div style={{ display: 'flex', flexDirection: 'column', width: '100%', height: '100%' }}>
        <div style={{
          display: 'flex', alignItems: 'center', gap: 12,
          padding: '10px 16px', borderBottom: '1px solid #2a2e35',
          background: '#14161a',
        }}>
          <span style={{ fontSize: 17, fontWeight: 700 }}>📈 Diagrams</span>
          <button
            type="button"
            onClick={() => setModus('katalog')}
            style={{
              background: '#23262c', color: '#e8eaed', border: '1px solid #2a2e35',
              borderRadius: 6, padding: '5px 10px', fontSize: 12, cursor: 'pointer',
            }}
          >← Katalog</button>
        </div>
        <div style={{ flex: 1, minHeight: 0 }}>
          <DataFlowDiagram workspaceId={workspaceId} />
        </div>
      </div>
    )
  }

  if (modus === 'freedraw') {
    return (
      <div style={{ display: 'flex', flexDirection: 'column', width: '100%', height: '100%' }}>
        <div style={{
          display: 'flex', alignItems: 'center', gap: 12,
          padding: '10px 16px', borderBottom: '1px solid #2a2e35',
          background: '#14161a',
        }}>
          <span style={{ fontSize: 17, fontWeight: 700 }}>📈 Diagrams</span>
          <button
            type="button"
            onClick={() => setModus('katalog')}
            style={{
              background: '#23262c', color: '#e8eaed', border: '1px solid #2a2e35',
              borderRadius: 6, padding: '5px 10px', fontSize: 12, cursor: 'pointer',
            }}
          >← Katalog</button>
        </div>
        <div style={{ flex: 1, minHeight: 0 }}>
          <FreeDrawCanvas workspaceId={workspaceId} />
        </div>
      </div>
    )
  }

  if (modus === 'hld') {
    return (
      <div style={{ display: 'flex', flexDirection: 'column', width: '100%', height: '100%' }}>
        <div style={{
          display: 'flex', alignItems: 'center', gap: 12,
          padding: '10px 16px', borderBottom: '1px solid #2a2e35',
          background: '#14161a',
        }}>
          <span style={{ fontSize: 17, fontWeight: 700 }}>📈 Diagrams</span>
          <button
            type="button"
            onClick={() => setModus('katalog')}
            style={{
              background: '#23262c', color: '#e8eaed', border: '1px solid #2a2e35',
              borderRadius: 6, padding: '5px 10px', fontSize: 12, cursor: 'pointer',
            }}
          >← Katalog</button>
        </div>
        <div style={{ flex: 1, minHeight: 0 }}>
          <HLDDiagram workspaceId={workspaceId} />
        </div>
      </div>
    )
  }

  if (modus === 'lucidchart') {
    return (
      <LucidchartKatalog
        workspaceId={workspaceId}
        onZurueck={() => setModus('katalog')}
        onBlastRadius={(id) => setBlastRadiusNode(id)}
      />
    )
  }

  if (modus === 'phoenix') {
    return (
      <div style={{ display: 'flex', flexDirection: 'column', width: '100%', height: '100%' }}>
        <div style={{
          display: 'flex', alignItems: 'center', gap: 12,
          padding: '10px 16px', borderBottom: '1px solid #2a2e35',
          background: '#14161a',
        }}>
          <span style={{ fontSize: 17, fontWeight: 700 }}>📈 Diagrams</span>
          <button
            type="button"
            onClick={() => setModus('katalog')}
            style={{
              background: '#23262c', color: '#e8eaed', border: '1px solid #2a2e35',
              borderRadius: 6, padding: '5px 10px', fontSize: 12, cursor: 'pointer',
            }}
          >← Katalog</button>
        </div>
        <PhoenixView workspaceId={workspaceId} />
      </div>
    )
  }

  // ------------------------------------------------------------- Katalog
  return (
    <div style={{
      display: 'flex', flexDirection: 'column', width: '100%', height: '100%',
      background: '#14161a', color: '#e8eaed',
      fontFamily: 'system-ui, sans-serif',
    }}>
      {/* Header */}
      <div style={{
        display: 'flex', alignItems: 'center', gap: 12,
        padding: '14px 28px', borderBottom: '1px solid #2a2e35',
      }}>
        <span style={{ fontSize: 17, fontWeight: 700 }}>📈 Diagrams</span>
        <span style={{ fontSize: 12, color: '#6b7280' }}>
          Sprint 3.2 — Hybride Canvas-Architektur (React Flow + AntV G6 WebGL)
        </span>
      </div>

      {/* Persönliche Bereiche */}
      <div style={{
        display: 'flex', gap: 12, padding: '12px 28px 0',
        fontSize: 12, color: '#9aa0a6',
      }}>
        {['📁 My Diagrams', '🔗 Shared with Me', '🕐 Recently Used', '⭐ Favorites'].map(label => (
          <button
            key={label}
            type="button"
            style={{
              background: 'none', border: 'none', color: '#9aa0a6',
              cursor: 'pointer', fontSize: 12, padding: '4px 8px',
              fontFamily: 'system-ui, sans-serif',
            }}
          >
            {label}
          </button>
        ))}
      </div>

      {/* Karten-Grid */}
      <div style={{
        flex: 1, overflow: 'auto', padding: '16px 28px',
        display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(300px, 1fr))',
        gap: 16,
      }}>
        {DIAGRAM_META.map(d => (
          <button
            key={d.id}
            type="button"
            data-testid={`diagram-card-${d.id}`}
            onClick={() => setModus(d.modus)}
            style={{
              background: '#1e2128', border: '1px solid #2a2e35', borderRadius: 12,
              padding: 20, cursor: 'pointer', textAlign: 'left',
              display: 'flex', flexDirection: 'column', gap: 10,
              transition: 'border-color .15s',
              fontFamily: 'system-ui, sans-serif',
            }}
            onMouseEnter={e => { e.currentTarget.style.borderColor = '#4c8bf5' }}
            onMouseLeave={e => { e.currentTarget.style.borderColor = '#2a2e35' }}
          >
            <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
              <span style={{ fontSize: 28 }}>{d.icon}</span>
              <div>
                <div style={{ fontSize: 14, fontWeight: 700, color: '#e8eaed' }}>{d.titel}</div>
                <div style={{
                  fontSize: 10, color: '#4c8bf5', background: 'rgba(76,139,245,.12)',
                  borderRadius: 4, padding: '0 4px', display: 'inline-block', marginTop: 2,
                }}>{d.engine}</div>
              </div>
            </div>
            <p style={{ fontSize: 12, color: '#9aa0a6', margin: 0, lineHeight: 1.5 }}>
              {d.beschreibung}
            </p>
            <div style={{
              marginTop: 'auto', display: 'flex', alignItems: 'center', gap: 6,
              fontSize: 11, color: '#4c8bf5',
            }}>
              {d.verfuegbar ? 'Öffnen →' : 'Demnächst'}
            </div>
          </button>
        ))}

        {/* Blast-Radius Quick-Access Karte */}
        <div style={{
          background: '#1a1518', border: '1px solid #7f1d1d', borderRadius: 12,
          padding: 20, display: 'flex', flexDirection: 'column', gap: 10,
          fontFamily: 'system-ui, sans-serif',
        }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <span style={{ fontSize: 28 }}>💥</span>
            <div>
              <div style={{ fontSize: 14, fontWeight: 700, color: '#e8eaed' }}>Blast Radius</div>
              <div style={{
                fontSize: 10, color: '#f87171', background: 'rgba(248,113,113,.12)',
                borderRadius: 4, padding: '0 4px', display: 'inline-block', marginTop: 2,
              }}>G6 WebGL</div>
            </div>
          </div>
          <p style={{ fontSize: 12, color: '#9aa0a6', margin: 0, lineHeight: 1.5 }}>
            Impact-Analyse: Was passiert, wenn diese Application ausfällt?
            BFS-Traversierung aller Abhängigkeiten (Interfaces, Data Objects, IT Components).
          </p>
          <p style={{ fontSize: 11, color: '#6b7280', margin: 0 }}>
            Im Inventory: Rechtsklick auf Application → "Open Blast Radius"
          </p>
        </div>
      </div>

      {/* Blast-Radius Overlay */}
      {blastRadiusNode && (
        <BlastRadius
          nodeId={blastRadiusNode}
          workspaceId={workspaceId}
          onClose={() => setBlastRadiusNode(null)}
        />
      )}
    </div>
  )
}

// ---------------------------------------------------------------------------
// Lucidchart Import-Katalog
// ---------------------------------------------------------------------------

function LucidchartKatalog({ workspaceId, onZurueck, onBlastRadius }: {
  workspaceId: string
  onZurueck: () => void
  onBlastRadius: (nodeId: string) => void
}) {
  // AHD/GEHE-Diagramme: als EAM-Nodes vom Typ "diagram" importiert (Sprint 1.x)
  const [diagramme, setDiagramme] = useState<EamSearchItem[]>([])
  const [laden, setLaden] = useState(true)
  const [fehler, setFehler] = useState<string | null>(null)

  useEffect(() => {
    void (async () => {
      try {
        // Suche nach "diagram" im Namen — importierte Diagramme sind als Application o.ä. getaggt
        const res = await api.eamSearch(workspaceId, 'diagram', 50)
        setDiagramme(res.items)
      } catch (e) {
        setFehler(e instanceof Error ? e.message : String(e))
      } finally {
        setLaden(false)
      }
    })()
  }, [workspaceId])

  return (
    <div style={{
      display: 'flex', flexDirection: 'column', width: '100%', height: '100%',
      background: '#14161a', color: '#e8eaed',
      fontFamily: 'system-ui, sans-serif',
    }}>
      <div style={{
        display: 'flex', alignItems: 'center', gap: 12,
        padding: '10px 16px', borderBottom: '1px solid #2a2e35',
      }}>
        <span style={{ fontSize: 17, fontWeight: 700 }}>📈 Diagrams</span>
        <button type="button" onClick={onZurueck} style={{
          background: '#23262c', color: '#e8eaed', border: '1px solid #2a2e35',
          borderRadius: 6, padding: '5px 10px', fontSize: 12, cursor: 'pointer',
        }}>← Katalog</button>
        <span style={{ fontSize: 14, fontWeight: 600 }}>📥 Lucidchart Import</span>
      </div>

      <div style={{ flex: 1, overflow: 'auto', padding: 24 }}>
        <p style={{ fontSize: 13, color: '#9aa0a6', marginBottom: 16 }}>
          Importierte AHD/GEHE-Diagramme (.vsdx / Lucidchart API). Die Import-Pipeline
          konvertiert sie automatisch in React-Flow-Knoten.
        </p>

        {laden && <div style={{ color: '#9aa0a6', fontSize: 13 }}>Lade Diagramm-Katalog…</div>}
        {fehler && <div style={{ color: '#f87171', fontSize: 13 }}>{fehler}</div>}

        {diagramme.length > 0 ? (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
            {diagramme.map(d => (
              <div key={d.id} style={{
                display: 'flex', alignItems: 'center', gap: 10,
                background: '#1e2128', border: '1px solid #2a2e35', borderRadius: 8,
                padding: '10px 14px',
              }}>
                <span>📄</span>
                <span style={{ fontSize: 13 }}>{d.name}</span>
                <span style={{ fontSize: 11, color: '#6b7280', marginLeft: 'auto' }}>
                  {d.node_type} · {d.status}
                </span>
                <button
                  type="button"
                  onClick={() => onBlastRadius(d.id)}
                  style={{
                    background: '#2a3b52', color: '#e8eaed', border: '1px solid #3d5175',
                    borderRadius: 6, padding: '4px 10px', fontSize: 11, cursor: 'pointer',
                  }}
                >💥 Blast Radius</button>
              </div>
            ))}
          </div>
        ) : !laden && !fehler ? (
          <div style={{
            color: '#6b7280', fontSize: 13, padding: 24, textAlign: 'center',
            border: '1px dashed #2a2e35', borderRadius: 8,
          }}>
            Noch keine Diagramme importiert.
            <br />
            <span style={{ fontSize: 11 }}>
              Nutze Import → Datei hochladen, um .vsdx-Dateien einzulesen.
            </span>
          </div>
        ) : null}
      </div>
    </div>
  )
}

// ---------------------------------------------------------------------------
// HLD Phoenix — As-Is vs. To-Be
// ---------------------------------------------------------------------------

function PhoenixView({ workspaceId }: { workspaceId: string }) {
  const [teil, setTeil] = useState<'as-is' | 'to-be'>('as-is')

  return (
    <div style={{ flex: 1, display: 'flex', flexDirection: 'column', minHeight: 0 }}>
      <div style={{
        display: 'flex', gap: 0, padding: '0 16px',
        borderBottom: '1px solid #2a2e35', background: '#14161a',
      }}>
        {(['as-is', 'to-be'] as const).map(t => (
          <button
            key={t}
            type="button"
            onClick={() => setTeil(t)}
            style={{
              background: teil === t ? '#23262c' : 'transparent',
              border: 'none',
              borderBottom: teil === t ? '2px solid #4c8bf5' : '2px solid transparent',
              color: teil === t ? '#4c8bf5' : '#9aa0a6',
              fontSize: 13, padding: '10px 20px 8px', cursor: 'pointer',
              fontFamily: 'system-ui, sans-serif',
              fontWeight: teil === t ? 700 : 400,
            }}
          >
            {t === 'as-is' ? '📋 As-Is (Bestand)' : '🎯 To-Be (Ziel)'}
          </button>
        ))}
      </div>
      <div style={{ flex: 1, minHeight: 0 }}>
        {teil === 'as-is' ? (
          <DataFlowDiagram workspaceId={workspaceId} />
        ) : (
          <FreeDrawCanvas workspaceId={workspaceId} titel="To-Be Architektur" />
        )}
      </div>
    </div>
  )
}
