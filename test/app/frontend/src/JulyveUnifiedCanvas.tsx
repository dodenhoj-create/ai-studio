// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

/**
 * JulyveUnifiedCanvas (Sprint 3.2) — hybride Canvas-Architektur.
 *
 * Zwei Modi:
 * - 'interactive-dom'  : React Flow v12 für <300 Knoten (Free Draw, HLD)
 * - 'high-scale-webgl' : AntV G6 v5 (WebGL) für 10.000+ Knoten (Blast Radius, EAM Explorer)
 *
 * Die Komponente wählt den Renderer anhand der Knotenzahl automatisch,
 * kann aber über `mode` explizit gesteuert werden.
 */
import { useEffect, useRef, useState } from 'react'
import {
  Background, Controls, MiniMap, ReactFlow, ReactFlowProvider,
  useNodesState, useEdgesState,
  type Edge, type Node,
} from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import dagre from 'dagre'
import type { EamGraphKnoten, EamGraphKante } from './api'

// ---------------------------------------------------------------------------
// Typen
// ---------------------------------------------------------------------------

export type CanvasModus = 'interactive-dom' | 'high-scale-webgl'

export interface UnifiedNodeDaten {
  label: string
  nodeType: string
  layer?: string
  status?: string
  depth?: number
  /** Farbe für den Knoten-Rahmen (Hex). */
  farbe?: string
}

export interface UnifiedCanvasProps {
  /** Expliziter Modus — ohne Angabe wird nach Knotenzahl entschieden. */
  mode?: CanvasModus
  /** Daten (bereits geladen). */
  nodes: EamGraphKnoten[]
  edges: EamGraphKante[]
  /** Root-Knoten-ID (für Blast-Radius-Hervorhebung). */
  rootId?: string
  /** Layout-Richtung für Dagre (Default: LR). */
  rankdir?: 'LR' | 'TB'
  /** Callback bei Klick auf einen Knoten. */
  onNodeClick?: (nodeId: string) => void
  /** Max. Knoten für React Flow (Default 300). */
  domLimit?: number
  /** Höhe des Canvas (Default: 100%). */
  height?: number | string
}

// ---------------------------------------------------------------------------
// Dagre-Layout (geteilt zwischen beiden Renderern)
// ---------------------------------------------------------------------------

function dagreLayout(
  nodes: EamGraphKnoten[],
  edges: EamGraphKante[],
  rankdir: 'LR' | 'TB',
): Map<string, { x: number; y: number }> {
  const g = new dagre.graphlib.Graph()
  g.setGraph({ rankdir, nodesep: 60, ranksep: 100 })
  g.setDefaultEdgeLabel(() => ({}))
  nodes.forEach(n => g.setNode(n.id, { width: 180, height: 50 }))
  edges.forEach(e => g.setEdge(e.source, e.target))
  dagre.layout(g)
  const pos = new Map<string, { x: number; y: number }>()
  nodes.forEach(n => {
    const p = g.node(n.id)
    pos.set(n.id, { x: p.x - 90, y: p.y - 25 })
  })
  return pos
}

// ---------------------------------------------------------------------------
// React Flow Renderer (interactive-dom, <300 Knoten)
// ---------------------------------------------------------------------------

function ReactFlowCanvas({
  nodes, edges, rootId, rankdir, onNodeClick, height,
}: Omit<UnifiedCanvasProps, 'mode' | 'domLimit'>) {
  const [rfNodes, setRfNodes, onNodesChange] = useNodesState<Node>([])
  const [rfEdges, setRfEdges, onEdgesChange] = useEdgesState<Edge>([])

  useEffect(() => {
    const positions = dagreLayout(nodes, edges, rankdir ?? 'LR')
    const STATUS_FARBE: Record<string, string> = {
      entwurf: '#8a8f98', verfeinert: '#3b82f6', generiert: '#a855f7', verifiziert: '#22c55e',
    }
    const NODE_FARBE: Record<string, string> = {
      Application: '#3b82f6', Interface: '#f59e0b', DataObject: '#22c55e',
      ITComponent: '#a855f7', ITArchitecture: '#ec4899', RunEnvironment: '#06b6d4',
    }

    const freshNodes: Node[] = nodes.map(n => {
      const pos = positions.get(n.id) ?? { x: 0, y: 0 }
      const istRoot = n.id === rootId
      const farbe = NODE_FARBE[n.node_type] ?? STATUS_FARBE[n.status] ?? '#888'
      return {
        id: n.id,
        position: pos,
        data: {
          label: n.name,
          nodeType: n.node_type,
        },
        style: {
          background: istRoot ? '#2a3b52' : '#1e2128',
          border: `2px solid ${farbe}`,
          borderRadius: 8,
          color: '#e8eaed',
          padding: '6px 12px',
          fontSize: 12,
          fontWeight: istRoot ? 700 : 400,
          minWidth: 140,
          boxShadow: istRoot ? '0 0 0 3px rgba(76,139,245,.4)' : '0 2px 8px rgba(0,0,0,.4)',
        },
      }
    })

    const freshEdges: Edge[] = edges.map(e => ({
      id: e.id,
      source: e.source,
      target: e.target,
      type: 'smoothstep',
      label: e.edge_type.replace(/^rel/, ''),
      labelStyle: { fill: '#9aa0a6', fontSize: 9, fontWeight: 500 },
      labelBgStyle: { fill: '#1e2128', fillOpacity: 0.8 },
      labelBgPadding: [4, 2] as [number, number],
      labelShowBg: true,
      style: { stroke: '#6b7280', strokeWidth: 1.5 },
    }))

    setRfNodes(freshNodes)
    setRfEdges(freshEdges)
  }, [nodes, edges, rootId, rankdir, setRfNodes, setRfEdges])

  return (
    <div style={{ width: '100%', height: height ?? '100%' }}>
      <ReactFlow
        nodes={rfNodes}
        edges={rfEdges}
        onNodesChange={onNodesChange}
        onEdgesChange={onEdgesChange}
        onNodeClick={(_, node) => onNodeClick?.(node.id)}
        fitView
        minZoom={0.1}
        maxZoom={2}
        proOptions={{ hideAttribution: true }}
      >
        <Background color="#2a2e35" gap={18} />
        <Controls />
        <MiniMap
          nodeColor={n => {
            const d = n.data as { nodeType?: string }
            const farben: Record<string, string> = {
              Application: '#3b82f6', Interface: '#f59e0b', DataObject: '#22c55e',
              ITComponent: '#a855f7', ITArchitecture: '#ec4899', RunEnvironment: '#06b6d4',
            }
            return farben[d?.nodeType ?? ''] ?? '#888'
          }}
          maskColor="rgba(0,0,0,.55)"
        />
      </ReactFlow>
    </div>
  )
}

// ---------------------------------------------------------------------------
// AntV G6 Renderer (high-scale-webgl, 10.000+ Knoten)
// ---------------------------------------------------------------------------

function G6Canvas({
  nodes, edges, rootId, onNodeClick, height,
}: Omit<UnifiedCanvasProps, 'mode' | 'domLimit' | 'rankdir'>) {
  const containerRef = useRef<HTMLDivElement>(null)
  const graphRef = useRef<unknown>(null)
  const [g6Loaded, setG6Loaded] = useState(false)
  const [g6Error, setG6Error] = useState<string | null>(null)

  // Dynamischer Import von @antv/g6 (Bundle-Größe)
  useEffect(() => {
    let mounted = true
    void (async () => {
      try {
        const { Graph } = await import('@antv/g6')
        if (!mounted || !containerRef.current) return

        const NODE_FARBE: Record<string, string> = {
          Application: '#3b82f6', Interface: '#f59e0b', DataObject: '#22c55e',
          ITComponent: '#a855f7', ITArchitecture: '#ec4899', RunEnvironment: '#06b6d4',
        }

        // Dedupe: Der Graph-Endpoint kann denselben Knoten mehrfach liefern
        // (z. B. Root über depth=0 + depth>0); G6 bricht sonst mit
        // „Node already exists" ab.
        const seenNodes = new Set<string>()
        const uniqueNodes = nodes.filter(n => {
          if (seenNodes.has(n.id)) return false
          seenNodes.add(n.id)
          return true
        })
        const seenEdges = new Set<string>()
        const uniqueEdges = edges.filter(e => {
          if (seenEdges.has(e.id)) return false
          seenEdges.add(e.id)
          return true
        })

        const graph = new Graph({
          container: containerRef.current,
          width: containerRef.current.clientWidth,
          height: typeof height === 'number' ? height : containerRef.current.clientHeight || 600,
          data: {
            nodes: uniqueNodes.map(n => ({
              id: n.id,
              data: {
                label: n.name,
                nodeType: n.node_type,
                depth: n.depth,
                istRoot: n.id === rootId,
              },
              style: {
                fill: n.id === rootId ? '#2a3b52' : '#1e2128',
                stroke: NODE_FARBE[n.node_type] ?? '#888',
                lineWidth: n.id === rootId ? 3 : 2,
                labelText: n.name,
                labelFill: '#e8eaed',
                labelFontSize: 10,
                labelMaxWidth: 120,
              },
            })),
            edges: uniqueEdges.map(e => ({
              id: e.id,
              source: e.source,
              target: e.target,
              data: { edgeType: e.edge_type },
              style: {
                stroke: '#6b7280',
                lineWidth: 1,
                labelText: e.edge_type.replace(/^rel/, ''),
                labelFill: '#9aa0a6',
                labelFontSize: 8,
              },
            })),
          },
          layout: {
            type: 'force',
            linkDistance: 120,
            nodeStrength: -300,
            preventOverlap: true,
          },
          behaviors: ['drag-canvas', 'zoom-canvas', 'drag-element'],
          autoFit: 'view',
        })

        graph.render()
        graphRef.current = graph
        setG6Loaded(true)

        // Node-Click-Handler (G6 v5: IEvent mit target als ID-String)
        graph.on('node:click', (evt: unknown) => {
          const e = evt as { target?: { id?: string } | string; targetId?: string }
          const id = typeof e.target === 'string'
            ? e.target
            : (e.target?.id ?? e.targetId)
          if (id) onNodeClick?.(id)
        })
      } catch (err) {
        console.error('[G6] Ladefehler:', err)
        if (mounted) setG6Error(err instanceof Error ? err.message : String(err))
      }
    })()
    return () => {
      mounted = false
      const g = graphRef.current as { destroy?: () => void } | null
      g?.destroy?.()
      graphRef.current = null
    }
  }, [nodes, edges, rootId, onNodeClick, height])

  if (g6Error) {
    return (
      <div style={{
        padding: 24, color: '#f87171', fontSize: 13,
        fontFamily: 'system-ui, sans-serif',
      }}>
        G6-Renderer konnte nicht geladen werden: {g6Error}
        <br />
        <span style={{ color: '#9aa0a6', fontSize: 12 }}>
          Stelle sicher, dass @antv/g6 installiert ist (npm install @antv/g6).
        </span>
      </div>
    )
  }

  return (
    <div style={{ width: '100%', height: height ?? '100%', position: 'relative' }}>
      {!g6Loaded && (
        <div style={{
          position: 'absolute', inset: 0, display: 'flex',
          alignItems: 'center', justifyContent: 'center',
          color: '#9aa0a6', fontSize: 13, zIndex: 5,
          background: '#14161a',
        }}>
          Lade G6 WebGL-Renderer…
        </div>
      )}
      <div ref={containerRef} style={{ width: '100%', height: '100%' }} />
    </div>
  )
}

// ---------------------------------------------------------------------------
// Hauptkomponente: Unified Canvas
// ---------------------------------------------------------------------------

export default function JulyveUnifiedCanvas({
  mode, nodes, edges, rootId, rankdir, onNodeClick, domLimit = 300, height,
}: UnifiedCanvasProps) {
  // Automatische Moduswahl: <= domLimit Knoten → React Flow, sonst G6
  const autoModus: CanvasModus = nodes.length <= domLimit ? 'interactive-dom' : 'high-scale-webgl'
  const effektiverModus = mode ?? autoModus

  // Bei leeren Daten nichts rendern
  if (nodes.length === 0) {
    return (
      <div style={{
        display: 'flex', alignItems: 'center', justifyContent: 'center',
        width: '100%', height: height ?? 300,
        color: '#9aa0a6', fontSize: 13, fontFamily: 'system-ui, sans-serif',
        background: '#14161a',
      }}>
        Keine Graph-Daten vorhanden.
      </div>
    )
  }

  return (
    <div style={{ width: '100%', height: height ?? '100%', position: 'relative' }}>
      {/* Modus-Badge */}
      <div style={{
        position: 'absolute', top: 8, right: 8, zIndex: 20,
        background: 'rgba(30,33,40,.85)', border: '1px solid #2a2e35',
        borderRadius: 6, padding: '3px 8px', fontSize: 10, color: '#9aa0a6',
        fontFamily: 'system-ui, sans-serif', backdropFilter: 'blur(4px)',
      }}>
        {effektiverModus === 'interactive-dom' ? '⚛️ React Flow' : '🌐 G6 WebGL'}
        {' · '}{nodes.length} Knoten · {edges.length} Kanten
      </div>

      {effektiverModus === 'interactive-dom' ? (
        <ReactFlowProvider>
          <ReactFlowCanvas
            nodes={nodes}
            edges={edges}
            rootId={rootId}
            rankdir={rankdir}
            onNodeClick={onNodeClick}
            height={height}
          />
        </ReactFlowProvider>
      ) : (
        <G6Canvas
          nodes={nodes}
          edges={edges}
          rootId={rootId}
          onNodeClick={onNodeClick}
          height={height}
        />
      )}
    </div>
  )
}
