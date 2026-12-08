// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

import { useCallback, useEffect } from 'react'
import {
  Background, Controls, Handle, MiniMap, Position, ReactFlow,
  useNodesState, useEdgesState, ReactFlowProvider,
  type Edge, type Node,
} from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import dagre from 'dagre'
import { STATUS_FARBE, TYP_ICON, type BaumNode, type Objekt } from './api'

// Layout-Parameter für den TOGAF-Baum (rechte Seite)
const NODE_BREITE = 220
const NODE_HOEHE = 80

interface Props {
  /** Wurzel-Objekt des KI-Entwicklungsbaums (idee) */
  wurzel: BaumNode
  /** Verknüpftes EAM-Objekt (application oder it_architecture) */
  eamObjekt: Objekt | null
  /** Guardrails des EAM-Objekts */
  guardrails: Record<string, unknown> | null
  /** Aktuell ausgewähltes Objekt im Baum */
  auswahl: Objekt | null
  /** Callback bei Objekt-Auswahl */
  onObjektWaehlen: (id: string) => void
  /** Callback für "In KI-Entwicklung öffnen" (Top-Down) */
  onOpenInKiStudio?: () => void
  /** Callback für "Sync to EAM" (Bottom-Up) */
  onSyncToEam?: () => void
  /** Drift-Status (wird von EAMContextBar geladen) */
  driftStatus?: 'OK' | 'VIOLATION' | 'WARNING'
}

/** Split-Screen Bridge Mode (konzept_julyve_005 §3.6.C).
 *
 * Links: EAM Context (Application, Board Decision, Guardrails)
 * Rechts: KI-Studio Canvas (React Flow TOGAF-Baum)
 */
export default function SplitScreenBridge({
  wurzel, eamObjekt, auswahl, onObjektWaehlen,
  onOpenInKiStudio, onSyncToEam, driftStatus,
}: Props) {
  const [nodes, setNodes, onNodesChange] = useNodesState<Node>([])
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>([])

  // TOGAF-Baum in React Flow Nodes/Edges umwandeln
  useEffect(() => {
    const g = new dagre.graphlib.Graph()
    g.setGraph({ rankdir: 'TB', nodesep: 80, ranksep: 120 })
    g.setDefaultEdgeLabel(() => ({}))

    const neueNodes: Node[] = []
    const neueEdges: Edge[] = []

    function walk(node: BaumNode, tiefe: number, parentId?: string) {
      const id = node.id
      const istAusgewaehlt = auswahl?.id === id
      const farbe = STATUS_FARBE[node.status] ?? '#888'

      neueNodes.push({
        id,
        position: { x: 0, y: 0 },
        data: {
          label: (
            <div style={{
              padding: '8px 12px', minWidth: NODE_BREITE, maxWidth: NODE_BREITE + 40,
              border: `2px solid ${istAusgewaehlt ? '#4c8bf5' : farbe}`,
              borderRadius: 8,
              background: istAusgewaehlt ? '#2a3b52' : '#1e2128',
              color: '#e8eaed', fontFamily: 'system-ui, sans-serif',
              cursor: 'pointer',
            }}>
              <Handle type="target" position={Position.Top} style={{ background: farbe }} />
              <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
                <span>{TYP_ICON[node.type]}</span>
                <span style={{ fontWeight: 600, fontSize: 13 }}>{node.title}</span>
              </div>
              <div style={{ display: 'flex', gap: 6, marginTop: 4, alignItems: 'center', flexWrap: 'wrap' }}>
                <span style={{
                  fontSize: 10, color: farbe, border: `1px solid ${farbe}`,
                  borderRadius: 4, padding: '0 4px',
                }}>{node.status}</span>
                <span style={{ fontSize: 10, color: '#9aa0a6' }}>{node.type}</span>
              </div>
              <Handle type="source" position={Position.Bottom} style={{ background: farbe }} />
            </div>
          ),
        },
        type: 'default',
      })

      if (parentId) {
        neueEdges.push({
          id: `${parentId}-${id}`,
          source: parentId,
          target: id,
          animated: false,
          style: { stroke: '#3d5175' },
        })
      }

      g.setNode(id, { width: NODE_BREITE, height: NODE_HOEHE })
      if (parentId) g.setEdge(parentId, id)

      for (const kind of node.children ?? []) {
        walk(kind, tiefe + 1, id)
      }
    }

    walk(wurzel, 0)
    dagre.layout(g)

    // Positionen aus Dagre-Layout übernehmen
    const layoutedNodes = neueNodes.map(n => {
      const pos = g.node(n.id)
      return { ...n, position: { x: pos.x, y: pos.y } }
    })

    setNodes(layoutedNodes)
    setEdges(neueEdges)
  }, [wurzel, auswahl, setNodes, setEdges])

  const onNodeClick = useCallback((_: unknown, node: Node) => {
    onObjektWaehlen(node.id)
  }, [onObjektWaehlen])

  // EAM-Context für die linke Seite
  const eamData = eamObjekt?.data as Record<string, unknown> | undefined
  const eamGuardrails = (eamData?.guardrails ?? {}) as Record<string, unknown>
  const stackAdopt = (eamGuardrails.stack_adopt ?? []) as string[]
  const stackHold = (eamGuardrails.stack_hold ?? []) as string[]
  const runEnv = (eamGuardrails.run_env ?? '') as string
  const interfaces = (eamGuardrails.interfaces ?? []) as { name: string; protocol: string; endpoint: string }[]
  const owners = (eamGuardrails.owners ?? {}) as Record<string, string>
  const eamTitle = String(eamObjekt?.title ?? '')
  const boardDecision = String(eamData?.board_decision ?? '')
  const lifecycle = String(eamData?.lifecycle ?? '')

  return (
    <div style={{
      display: 'flex', width: '100%', height: '100%',
      background: '#14161a', color: '#e8eaed',
      fontFamily: 'system-ui, sans-serif',
    }}>
      {/* Linke Seite: EAM Context & Guardrails */}
      <div style={{
        width: 340, minWidth: 320, borderRight: '1px solid #2a2e35',
        overflow: 'auto', padding: 16,
        display: 'flex', flexDirection: 'column', gap: 16,
      }}>
        {/* Header */}
        <div>
          <div style={{ fontSize: 11, color: '#6b7280', textTransform: 'uppercase', letterSpacing: 1 }}>
            EAM Context (Ebene 1)
          </div>
          <div style={{ fontSize: 18, fontWeight: 700, marginTop: 4 }}>
            {eamObjekt ? `${TYP_ICON[eamObjekt.type as keyof typeof TYP_ICON] ?? '📦'} ${eamTitle}` : 'Keine Verknüpfung'}
          </div>
          {eamObjekt && (
            <div style={{ fontSize: 11, color: '#6b7280', marginTop: 2 }}>
              {eamObjekt.type} · {eamObjekt.status}
            </div>
          )}
        </div>

        {/* Board Decision / Lifecycle */}
        {boardDecision && (
          <div style={{ background: '#1e2128', borderRadius: 8, padding: 12, border: '1px solid #2a2e35' }}>
            <div style={{ fontSize: 10, color: '#6b7280', marginBottom: 4 }}>Board Decision</div>
            <div style={{ fontSize: 13, fontWeight: 600 }}>{boardDecision}</div>
            {lifecycle && (
              <div style={{ fontSize: 11, color: '#3b82f6', marginTop: 2 }}>{lifecycle}</div>
            )}
          </div>
        )}

        {/* RunEnvironment */}
        {runEnv && (
          <div style={{ background: '#1e2128', borderRadius: 8, padding: 12, border: '1px solid #2a2e35' }}>
            <div style={{ fontSize: 10, color: '#6b7280', marginBottom: 4 }}>Ziel-RunEnv</div>
            <div style={{ fontSize: 13, fontWeight: 600 }}>🖥️ {runEnv}</div>
          </div>
        )}

        {/* Erlaubter Stack (Adopt) */}
        {stackAdopt.length > 0 && (
          <div style={{ background: '#1e2128', borderRadius: 8, padding: 12, border: '1px solid #2a2e35' }}>
            <div style={{ fontSize: 10, color: '#6b7280', marginBottom: 6 }}>Erlaubter Stack (Adopt)</div>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4 }}>
              {stackAdopt.map((tech) => (
                <span key={tech} style={{
                  background: '#1c3a24', color: '#4ade80', borderRadius: 4,
                  padding: '2px 8px', fontSize: 11, border: '1px solid #22c55e',
                }}>
                  ✅ {tech}
                </span>
              ))}
            </div>
          </div>
        )}

        {/* Verbotener Stack (Hold) */}
        {stackHold.length > 0 && (
          <div style={{ background: '#1e2128', borderRadius: 8, padding: 12, border: '1px solid #2a2e35' }}>
            <div style={{ fontSize: 10, color: '#6b7280', marginBottom: 6 }}>Verboten (Hold)</div>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4 }}>
              {stackHold.map((tech) => (
                <span key={tech} style={{
                  background: '#3f1d1d', color: '#f87171', borderRadius: 4,
                  padding: '2px 8px', fontSize: 11, border: '1px solid #ef4444',
                }}>
                  🚫 {tech}
                </span>
              ))}
            </div>
          </div>
        )}

        {/* Interfaces */}
        {interfaces.length > 0 && (
          <div style={{ background: '#1e2128', borderRadius: 8, padding: 12, border: '1px solid #2a2e35' }}>
            <div style={{ fontSize: 10, color: '#6b7280', marginBottom: 6 }}>Schnittstellen-Verträge</div>
            {interfaces.map((iface) => (
              <div key={iface.name} style={{
                display: 'flex', alignItems: 'center', gap: 6,
                padding: '6px 8px', background: '#23262c', borderRadius: 6,
                marginTop: 4, fontSize: 12,
              }}>
                <span style={{ color: '#f59e0b' }}>🟧</span>
                <span style={{ fontWeight: 600 }}>{iface.name}</span>
                <span style={{ color: '#6b7280', fontSize: 10 }}>{iface.protocol}</span>
              </div>
            ))}
          </div>
        )}

        {/* Owner */}
        <div style={{ background: '#1e2128', borderRadius: 8, padding: 12, border: '1px solid #2a2e35' }}>
          <div style={{ fontSize: 10, color: '#6b7280', marginBottom: 6 }}>4 Owner</div>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 6 }}>
            {(['business', 'data', 'it', 'ai'] as const).map((rolle) => {
              const name = owners[rolle]
              const icon = { business: '👑', data: '🛡️', it: '⚙️', ai: '🤖' }[rolle]
              const label = { business: 'Business', data: 'Data', it: 'IT', ai: 'AI' }[rolle]
              return (
                <div key={rolle} style={{ fontSize: 11 }}>
                  <span style={{ color: '#6b7280' }}>{icon} {label}:</span>
                  <div style={{ color: name ? '#e8eaed' : '#4b5563', fontWeight: name ? 600 : 400 }}>
                    {name ?? '—'}
                  </div>
                </div>
              )
            })}
          </div>
        </div>

        {/* Drift Status */}
        <div style={{
          background: driftStatus === 'VIOLATION' ? '#3f1d1d' : driftStatus === 'WARNING' ? '#3f3a1d' : '#1c3a24',
          borderRadius: 8, padding: 12,
          border: `1px solid ${driftStatus === 'VIOLATION' ? '#ef4444' : driftStatus === 'WARNING' ? '#f59e0b' : '#22c55e'}`,
        }}>
          <div style={{ fontSize: 10, color: '#6b7280', marginBottom: 4 }}>Architecture Drift</div>
          <div style={{
            fontSize: 14, fontWeight: 700,
            color: driftStatus === 'VIOLATION' ? '#f87171' : driftStatus === 'WARNING' ? '#fbbf24' : '#4ade80',
          }}>
            {driftStatus === 'VIOLATION' ? '🛡️ VIOLATION' : driftStatus === 'WARNING' ? '🛡️ WARNING' : '🛡️ PASSED'}
          </div>
        </div>

        {/* Action Buttons */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: 8, marginTop: 'auto' }}>
          {onOpenInKiStudio && (
            <button
              onClick={onOpenInKiStudio}
              style={{
                background: '#2a3b52', color: '#e8eaed', border: '1px solid #3d5175',
                borderRadius: 6, padding: '10px 14px', fontSize: 13, cursor: 'pointer',
                fontWeight: 600, fontFamily: 'system-ui, sans-serif',
              }}
            >
              🚀 In KI-Entwicklung öffnen
            </button>
          )}
          {onSyncToEam && (
            <button
              onClick={onSyncToEam}
              style={{
                background: '#1c3a24', color: '#4ade80', border: '1px solid #22c55e',
                borderRadius: 6, padding: '10px 14px', fontSize: 13, cursor: 'pointer',
                fontWeight: 600, fontFamily: 'system-ui, sans-serif',
              }}
            >
              🔄 Sync Schema → DataObject
            </button>
          )}
        </div>
      </div>

      {/* Rechte Seite: KI-Studio Canvas (React Flow TOGAF-Baum) */}
      <div style={{ flex: 1, minWidth: 0 }}>
        <ReactFlowProvider>
          <ReactFlow
            nodes={nodes}
            edges={edges}
            onNodesChange={onNodesChange}
            onEdgesChange={onEdgesChange}
            onNodeClick={onNodeClick}
            fitView
            proOptions={{ hideAttribution: true }}
            style={{ background: '#14161a' }}
          >
            <Background color="#2a2e35" gap={20} />
            <Controls style={{ background: '#1e2128', border: '1px solid #2a2e35' }} />
            <MiniMap
              style={{ background: '#1e2128', border: '1px solid #2a2e35' }}
              nodeColor="#4c8bf5"
              maskColor="rgba(20,22,26,0.7)"
            />
          </ReactFlow>
        </ReactFlowProvider>
      </div>
    </div>
  )
}
