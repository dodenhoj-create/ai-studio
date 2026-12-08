// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

/**
 * FreeDrawCanvas (Sprint 3.2) — freies Zeichnen mit Live-Fact-Sheet-Bindung.
 *
 * React Flow v12 mit leeren Knoten, die manuell platziert/verbunden werden.
 * Jeder Knoten kann mit einem EAM-Fact-Sheet (Application, Interface, ...)
 * verknüpft werden — das Label und die Farbe folgen dann dem EAM-Typ.
 *
 * Speicherung: `data.canvas_pos` auf dem Objekt (gleiche Strategie wie §Frontend).
 */
import { useCallback, useEffect, useState } from 'react'
import {
  Background, Controls, MiniMap, ReactFlow, ReactFlowProvider,
  addEdge, useNodesState, useEdgesState,
  type Connection, type Edge, type Node,
} from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import { api, type EamNode, type EamSearchItem } from './api'

interface FreeDrawCanvasProps {
  workspaceId: string
  /** Optional: Name des Diagramms. */
  titel?: string
}

const EAM_FARBEN: Record<string, string> = {
  Application: '#3b82f6', Interface: '#f59e0b', DataObject: '#22c55e',
  ITComponent: '#a855f7', ITArchitecture: '#ec4899', RunEnvironment: '#06b6d4',
}

let nodeSeq = 0

export default function FreeDrawCanvas({ workspaceId, titel }: FreeDrawCanvasProps) {
  const [nodes, setNodes, onNodesChange] = useNodesState<Node>([])
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>([])
  const [searchQuery, setSearchQuery] = useState('')
  const [searchResults, setSearchResults] = useState<EamSearchItem[]>([])
  const [searching, setSearching] = useState(false)
  const [bindDialogNode, setBindDialogNode] = useState<string | null>(null)

  // Suche nach EAM-Objekten (für Fact-Sheet-Bindung)
  const suchen = useCallback(async (q: string) => {
    if (q.length < 2) { setSearchResults([]); return }
    setSearching(true)
    try {
      const res = await api.eamSearch(workspaceId, q, 10)
      setSearchResults(res.items)
    } catch {
      setSearchResults([])
    } finally {
      setSearching(false)
    }
  }, [workspaceId])

  useEffect(() => {
    const t = setTimeout(() => void suchen(searchQuery), 300)
    return () => clearTimeout(t)
  }, [searchQuery, suchen])

  // Neuen Knoten hinzufügen (frei positioniert)
  const knotenHinzufuegen = useCallback(() => {
    nodeSeq += 1
    const id = `free-${Date.now()}-${nodeSeq}`
    setNodes(prev => [
      ...prev,
      {
        id,
        position: { x: 100 + Math.random() * 200, y: 100 + Math.random() * 200 },
        data: { label: `Knoten ${nodeSeq}`, nodeType: 'custom', eamId: null },
        style: {
          background: '#1e2128', border: '2px solid #666', borderRadius: 8,
          color: '#e8eaed', padding: '8px 12px', fontSize: 12, minWidth: 120,
        },
      },
    ])
  }, [setNodes])

  // Kanten verbinden
  const onConnect = useCallback((conn: Connection) => {
    setEdges(prev => addEdge({
      ...conn,
      type: 'smoothstep',
      style: { stroke: '#6b7280', strokeWidth: 1.5 },
    }, prev))
  }, [setEdges])

  // Fact-Sheet an Knoten binden
  const binden = useCallback((nodeId: string, eamNode: Pick<EamNode, 'id' | 'name' | 'node_type'>) => {
    setNodes(prev => prev.map(n => {
      if (n.id !== nodeId) return n
      const farbe = EAM_FARBEN[eamNode.node_type] ?? '#888'
      return {
        ...n,
        data: { ...n.data, label: eamNode.name, nodeType: eamNode.node_type, eamId: eamNode.id },
        style: {
          ...n.style,
          border: `2px solid ${farbe}`,
          background: '#1e2128',
        },
      }
    }))
    setBindDialogNode(null)
    setSearchQuery('')
    setSearchResults([])
  }, [setNodes])

  // Bindung lösen
  const bindungLoesen = useCallback((nodeId: string) => {
    setNodes(prev => prev.map(n => {
      if (n.id !== nodeId) return n
      return {
        ...n,
        data: { ...n.data, label: 'Knoten', nodeType: 'custom', eamId: null },
        style: {
          ...n.style,
          border: '2px solid #666',
        },
      }
    }))
    setBindDialogNode(null)
  }, [setNodes])

  return (
    <div style={{ display: 'flex', flexDirection: 'column', width: '100%', height: '100%' }}>
      {/* Toolbar */}
      <div style={{
        display: 'flex', alignItems: 'center', gap: 12,
        padding: '10px 16px', borderBottom: '1px solid #2a2e35',
        background: '#14161a', fontFamily: 'system-ui, sans-serif',
      }}>
        <span style={{ fontSize: 14, fontWeight: 600, color: '#e8eaed' }}>
          ✏️ Free Draw{titel ? ` — ${titel}` : ''}
        </span>
        <button
          type="button"
          onClick={knotenHinzufuegen}
          style={{
            background: '#2a3b52', color: '#e8eaed', border: '1px solid #3d5175',
            borderRadius: 6, padding: '5px 10px', fontSize: 12, cursor: 'pointer',
          }}
        >
          ＋ Knoten
        </button>
        <span style={{ fontSize: 11, color: '#6b7280' }}>
          Klick auf Knoten → Fact-Sheet binden
        </span>
        <span style={{ marginLeft: 'auto', fontSize: 12, color: '#6b7280' }}>
          {nodes.length} Knoten · {edges.length} Kanten
        </span>
      </div>

      {/* React Flow Canvas */}
      <div style={{ flex: 1, minHeight: 0 }}>
        <ReactFlowProvider>
          <ReactFlow
            nodes={nodes}
            edges={edges}
            onNodesChange={onNodesChange}
            onEdgesChange={onEdgesChange}
            onConnect={onConnect}
            onNodeClick={(_, node) => setBindDialogNode(node.id)}
            fitView
            minZoom={0.1}
            maxZoom={2}
            nodesDraggable
            proOptions={{ hideAttribution: true }}
          >
            <Background color="#2a2e35" gap={18} />
            <Controls />
            <MiniMap
              nodeColor={n => {
                const d = n.data as { nodeType?: string }
                return EAM_FARBEN[d?.nodeType ?? ''] ?? '#666'
              }}
              maskColor="rgba(0,0,0,.55)"
            />
            </ReactFlow>
        </ReactFlowProvider>
      </div>

      {/* Fact-Sheet-Bindungs-Dialog */}
      {bindDialogNode && (
        <div style={{
          position: 'fixed', inset: 0, background: 'rgba(0,0,0,.6)',
          display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 1000,
        }}>
          <div style={{
            background: '#1e2128', border: '1px solid #2a2e35', borderRadius: 12,
            padding: 24, width: 420, maxHeight: '70vh', overflow: 'auto',
            fontFamily: 'system-ui, sans-serif',
          }}>
            <h3 style={{ fontSize: 15, fontWeight: 600, color: '#e8eaed', marginBottom: 12 }}>
              Fact-Sheet binden
            </h3>
            <input
              type="text"
              placeholder="EAM-Objekt suchen…"
              value={searchQuery}
              onChange={e => setSearchQuery(e.target.value)}
              style={{
                width: '100%', background: '#14161a', color: '#e8eaed',
                border: '1px solid #2a2e35', borderRadius: 6,
                padding: '8px 12px', fontSize: 13, marginBottom: 12,
              }}
            />
            {searching && <div style={{ color: '#9aa0a6', fontSize: 12 }}>Suche…</div>}
            {searchResults.map(item => (
              <button
                key={item.id}
                type="button"
                onClick={() => binden(bindDialogNode, item)}
                style={{
                  display: 'flex', alignItems: 'center', gap: 8,
                  width: '100%', background: 'transparent', border: 'none',
                  padding: '6px 8px', borderRadius: 6, cursor: 'pointer',
                  color: '#e8eaed', fontSize: 13, textAlign: 'left',
                }}
              >
                <span>{EAM_FARBEN[item.node_type] ? '●' : '○'}</span>
                <span>{item.name}</span>
                <span style={{ marginLeft: 'auto', fontSize: 11, color: '#6b7280' }}>
                  {item.node_type}
                </span>
              </button>
            ))}
            <div style={{ display: 'flex', gap: 8, marginTop: 16, justifyContent: 'flex-end' }}>
              <button
                type="button"
                onClick={() => bindungLoesen(bindDialogNode)}
                style={{
                  background: 'transparent', color: '#f87171', border: '1px solid #f87171',
                  borderRadius: 6, padding: '6px 14px', fontSize: 12, cursor: 'pointer',
                }}
              >
                Bindung lösen
              </button>
              <button
                type="button"
                onClick={() => { setBindDialogNode(null); setSearchQuery(''); setSearchResults([]) }}
                style={{
                  background: '#23262c', color: '#e8eaed', border: '1px solid #2a2e35',
                  borderRadius: 6, padding: '6px 14px', fontSize: 12, cursor: 'pointer',
                }}
              >
                Schließen
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
