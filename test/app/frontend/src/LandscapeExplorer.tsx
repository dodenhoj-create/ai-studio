// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

/**
 * Landscape Explorer (unified Baum) — EAM-Landschaft UND KI-Entwicklungsideen
 * in EINEM ReactFlow-Graph (@xyflow/react, analog AI-Studio-Canvas):
 *
 *   🌳 Workspace
 *     💼 BusinessCapability → 🟦 Application → 🧩 ITC / 🟧 Interface / 🏢 Provider
 *     💼 Unassigned (Apps ohne BC-Kante)
 *     💡 Entwicklungsideen → idee-Baum aus objekte_index
 *
 * Dagre-Auto-Layout (rankdir LR, nodesep 40, ranksep 120) → ReactFlow-Nodes/-
 * Edges. Zoom (Mausrad/Controls/Touch), Pan (Canvas-Drag), MiniMap + Punkteraster
 * wie im AI-Studio-View. Auf-/Zuklappen per Klick (Node oder Chevron), Such-
 * filter (dimmt Nicht-Treffer), Status-Farben, FullView-Öffnung für EAM-Knoten
 * (↗-Button bzw. Doppelklick, analog Inventory-Zeilenklick).
 */
import dagre from 'dagre'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  Background, Controls, Handle, MiniMap, Position, ReactFlow, ReactFlowProvider,
  useEdgesState, useNodesState, useReactFlow, useUpdateNodeInternals,
  type Edge, type Node, type NodeProps,
} from '@xyflow/react'
import type { MouseEvent as ReactMouseEvent } from 'react'
import '@xyflow/react/dist/style.css'
import { api, type LandscapeAntwort, type LandscapeKnoten } from './api'

interface Props {
  workspaceId: string
  /** EAM-Knoten → Full View öffnen (analog Inventory-Zeilenklick). */
  onNodeClick?: (nodeId: string) => void
}

const KNOTEN_HOEHE = 34

/** Knotenbreite abhängig vom Namen (Dagre braucht eine feste Box). */
function knotenBreite(name: string): number {
  return Math.min(320, Math.max(150, 44 + name.length * 7.2))
}

/** Icon je node_type (Anforderung: 🟦 App, 🧩 ITC, 🟧 IF, 🏢 Provider, 💼 BC, 💡 idee). */
const ICON: Record<string, string> = {
  workspace: '🌳',
  BusinessCapability: '💼',
  Application: '🟦',
  ITComponent: '🧩',
  Interface: '🟧',
  Provider: '🏢',
  Process: '🔄',
  'process-root': '🔄',
  'idee-root': '💡',
}
const IDEE_ICON: Record<string, string> = {
  idee: '💡', attribut: '🏷️', konzept: '📝', design: '📐', prozess: '⚙️',
  entscheidungstabelle: '📋', datenmodell: '🗄️', modul: '🧩', code: '📜',
  test: '🧪',
}
function knotenIcon(nodeType: string, ideenPfad: boolean): string {
  const direkt = ICON[nodeType]
  if (direkt) return direkt
  if (ideenPfad) return IDEE_ICON[nodeType] ?? '💡'
  return '❔'
}

/** Status → Farbe: active=grün, plan=blau, phase-out=orange, broken=rot, … */
const STATUS_EAM: Record<string, string> = {
  active: '#22c55e',
  plan: '#3b82f6',
  planned: '#3b82f6',
  phase_out: '#f59e0b',
  end_of_life: '#ef4444',
  broken: '#ef4444',
  inactive: '#6b7280',
  retired: '#6b7280',
}
const STATUS_IDEE: Record<string, string> = {
  entwurf: '#8a8f98',
  verfeinert: '#3b82f6',
  generiert: '#a855f7',
  verifiziert: '#22c55e',
}
function statusFarbe(status: string | null, ideenPfad: boolean): string {
  if (!status) return '#6b7280'
  const s = status.toLowerCase()
  if (ideenPfad && STATUS_IDEE[s]) return STATUS_IDEE[s]
  if (STATUS_EAM[s]) return STATUS_EAM[s]
  // Fallback-Treffer (z.B. 'ACTIVE_IN_PRODUCTION', 'PLANNED')
  if (s.includes('active')) return '#22c55e'
  if (s.includes('plan')) return '#3b82f6'
  if (s.includes('break') || s.includes('retire')) return '#ef4444'
  return '#6b7280'
}

/** EAM-Knotentypen (= FullView-öffnbar).
 *  'Process' bewusst NICHT: PATCH /nodes ersetzt properties KOMPLETT und
 *  würde das properties.process_graph des Editors stumm löschen (Konzept-
 *  Risiko R1) — Process-Knoten deshalb im Landscape read-only. */
const EAM_NODE_TYPES = new Set([
  'BusinessCapability', 'Application', 'ITComponent', 'Interface', 'Provider',
])

const LEGENDE: { icon: string; label: string }[] = [
  { icon: '💼', label: 'Business Capability' },
  { icon: '🟦', label: 'Application' },
  { icon: '🧩', label: 'IT Component' },
  { icon: '🟧', label: 'Interface' },
  { icon: '🏢', label: 'Provider' },
  { icon: '🔄', label: 'Prozess' },
  { icon: '💡', label: 'KI-Entwicklung' },
]

// ------------------------------------------------- ReactFlow-Baum-Knoten

/** Data eines ReactFlow-Baum-Knotens (Daten + Darstellung + Aktionen). */
interface LandschaftNodeData extends Record<string, unknown> {
  knoten: LandscapeKnoten
  /** Im Entwicklungsideen-Branch (💡-Icons / Ideen-Statusfarben). */
  ideenPfad: boolean
  /** Kinder gerade sichtbar → ▼, sonst ▶. */
  offen: boolean
  /** Suchfilter-Nichttreffer → gedimmt. */
  gedimmt: boolean
  /** Drill-down: Kinder auf-/zuklappen. */
  toggle: (id: string) => void
  /** Full View öffnen (nur EAM-Knoten, wenn onNodeClick übergeben wurde). */
  oeffnen: ((nodeId: string) => void) | null
}

type LandFlowNode = Node<LandschaftNodeData, 'baum'>

/**
 * Custom-Node: Statusbalken links, Chevron (Klick = auf-/zuklappen, stoppt
 * Propagation — ReactFlow-onNodeClick feuert NICHT zusätzlich), Icon, Name,
 * Kinder-Anzahl, ↗-Button (FullView, nur EAM-Knoten). Handles links/rechts
 * in Statusfarbe, damit die Dagre-Kanten sauber ein-/auslaufen.
 */
function BaumNode({ data, selected }: NodeProps<LandFlowNode>) {
  const k = data.knoten
  const farbe = statusFarbe(k.status, data.ideenPfad)
  return (
    <div
      data-testid={`landscape-node-${k.id}`}
      data-knoten-typ={k.node_type}
      title={`${k.node_type}: ${k.name} — Klick: ${k.has_children ? 'auf-/zuklappen' : 'keine Kinder'}`}
      style={{
        width: knotenBreite(k.name), height: KNOTEN_HOEHE, boxSizing: 'border-box',
        display: 'flex', alignItems: 'center', gap: 5, padding: '0 8px',
        background: '#1b1e25',
        border: `1px solid ${selected ? '#4c8bf5' : '#2a2e35'}`,
        borderLeft: `4px solid ${farbe}`, borderRadius: 6, fontSize: 12,
        cursor: k.has_children ? 'pointer' : 'default',
        opacity: data.gedimmt ? 0.25 : 1,
        userSelect: 'none', whiteSpace: 'nowrap',
      }}
    >
      <Handle
        type="target" position={Position.Left}
        style={{ background: farbe, width: 7, height: 7 }}
      />
      <Handle
        type="source" position={Position.Right}
        style={{ background: farbe, width: 7, height: 7 }}
      />
      <span
        data-testid={`landscape-chevron-${k.id}`}
        onClick={e => { e.stopPropagation(); if (k.has_children) data.toggle(k.id) }}
        style={{
          width: 12, textAlign: 'center', flexShrink: 0, color: '#9aa0a6',
          cursor: k.has_children ? 'pointer' : 'default',
          opacity: k.has_children ? 1 : 0.25,
        }}
      >
        {k.has_children ? (data.offen ? '▼' : '▶') : '·'}
      </span>
      <span style={{ flexShrink: 0 }}>{knotenIcon(k.node_type, data.ideenPfad)}</span>
      <span
        style={{
          flex: 1, overflow: 'hidden', textOverflow: 'ellipsis',
          whiteSpace: 'nowrap',
        }}
      >{k.name}</span>
      {k.has_children && (
        <span style={{ color: '#6b7280', fontSize: 10, flexShrink: 0 }}>
          {k.children.length}
        </span>
      )}
      {data.oeffnen && (
        <button
          type="button"
          data-testid={`landscape-open-${k.id}`}
          title="Full View öffnen (wie Inventory-Zeilenklick)"
          onClick={e => { e.stopPropagation(); data.oeffnen?.(k.id) }}
          style={{
            border: 'none', background: 'transparent', color: '#4c8bf5',
            cursor: 'pointer', fontSize: 13, padding: '2px 4px',
            flexShrink: 0, lineHeight: 1,
          }}
        >↗</button>
      )}
    </div>
  )
}

/** nodeTypes MUSS außerhalb der Komponente stehen (ReactFlow-Warnung sonst). */
const nodeTypes = { baum: BaumNode }

// --------------------------------------------- Flow (innerhalb Provider)

/**
 * Canvas-Komponente mit eigenem ReactFlow-State. useNodesState/useEdgesState
 * sorgen dafür, dass React Flow die Node-Internals (Handle-Bounds) korrekt
 * trackt und Kanten rendert — bei rein useMemo-gebauten Arrays bleiben
 * handleBounds u.U. leer und Kanten erscheinen nicht.
 */
function LandscapeFlow({ workspaceId, onNodeClick }: Props) {
  const [daten, setDaten] = useState<LandscapeAntwort | null>(null)
  const [lade, setLade] = useState(true)
  const [fehler, setFehler] = useState('')
  // Aufgeklappte Knoten-IDs (Kind-Knoten sichtbar).
  const [auf, setAuf] = useState<Set<string>>(new Set())
  const [such, setSuch] = useState('')
  /** MiniMap ein-/ausgeblendet (🗺-Button im Header). */
  const [minimap, setMiniMap] = useState(true)

  const [nodes, setNodes, onNodesChange] = useNodesState<LandFlowNode>([])
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>([])
  const updateNodeInternals = useUpdateNodeInternals()
  const { fitView } = useReactFlow()

  // fitView-Wünsche als Zähler: Initial (1) und nach "Alles zuklappen".
  // Der Layout-Effekt konsumiert den Stand — so wird nie doppelt gefittet.
  const fitWunschRef = useRef(1)
  const fitErledigtRef = useRef(0)
  // Einzelklick aufs Node togglet KINDER erst nach kurzer Verzögerung; ein
  // Doppelklick (< 240 ms) cancelt das — sonst würde ein Doppelklick auf einen
  // EAM-Knoten den Baum gleichzeitig auf-/zuklappen UND die FullView öffnen.
  const klickTimer = useRef<number | undefined>(undefined)

  useEffect(() => {
    let ok = true
    setLade(true)
    setDaten(null)
    setFehler('')
    api.landscape(workspaceId)
      .then(d => {
        if (!ok) return
        setDaten(d)
        // Startzustand: Wurzel + ALLE Business Capabilities aufgeklappt
        // (Applications sichtbar, aber selbst zugeklappt); '💡
        // Entwicklungsideen' und '🔄 Prozesse' starten zugeklappt (große Bäume).
        const init = new Set<string>([d.wurzel.id])
        d.wurzel.children.forEach(k1 => {
          if (k1.node_type === 'idee-root' || k1.node_type === 'process-root') return
          if (k1.has_children) init.add(k1.id)
        })
        setAuf(init)
      })
      .catch(e => {
        if (ok) setFehler(`Landscape nicht erreichbar: ${e instanceof Error ? e.message : String(e)}`)
      })
      .finally(() => { if (ok) setLade(false) })
    return () => { ok = false }
  }, [workspaceId])

  // Timer bei Unmount aufräumen.
  useEffect(() => () => {
    if (klickTimer.current !== undefined) window.clearTimeout(klickTimer.current)
  }, [])

  // Alle IDs der Entwicklungsideen-Branch (Icon-/Status-Färbung idee).
  const ideenIds = useMemo(() => {
    const s = new Set<string>()
    if (!daten) return s
    const ideen = daten.wurzel.children.find(c => c.node_type === 'idee-root')
    if (!ideen) return s
    const walk = (k: LandscapeKnoten) => {
      s.add(k.id)
      k.children.forEach(walk)
    }
    walk(ideen)
    return s
  }, [daten])

  // Suchfilter: Node-Namen matchen + Pfade zu den Treffern aufklappen.
  const suchFilter = useMemo(() => {
    const q = such.trim().toLowerCase()
    if (!q || !daten) return { matches: null as Set<string> | null, ancestors: new Set<string>() }
    const matches = new Set<string>()
    const ancestors = new Set<string>()
    const walk = (k: LandscapeKnoten, pfad: string[]): boolean => {
      const selbst = k.name.toLowerCase().includes(q)
      let kindTreffer = false
      for (const c of k.children) {
        if (walk(c, [...pfad, k.id])) kindTreffer = true
      }
      if (selbst || kindTreffer) {
        matches.add(k.id)
        pfad.forEach(id => ancestors.add(id))
        return true
      }
      return false
    }
    walk(daten.wurzel, [])
    return { matches, ancestors }
  }, [such, daten])

  // Effektiv aufgeklappt: Suchtreffer erzwingen das Aufklappen ihrer Pfade.
  const effAuf = useMemo(() => {
    if (!suchFilter.matches) return auf
    const kombiniert = new Set(auf)
    suchFilter.ancestors.forEach(id => kombiniert.add(id))
    return kombiniert
  }, [auf, suchFilter])

  // Drill-down (Identität stabil via useCallback — re-layoutet nicht jeden Render).
  const toggle = useCallback((id: string) => {
    setAuf(prev => {
      const neu = new Set(prev)
      if (neu.has(id)) neu.delete(id)
      else neu.add(id)
      return neu
    })
  }, [])

  // Dagre-Layout über die sichtbaren Knoten → ReactFlow-Nodes/-Edges.
  const layout = useMemo(() => {
    if (!daten) return null
    const knoten: LandscapeKnoten[] = []
    const kanten: [string, string][] = []
    const walk = (k: LandscapeKnoten, parent: string | null) => {
      knoten.push(k)
      if (parent) kanten.push([parent, k.id])
      if (k.has_children && effAuf.has(k.id)) {
        k.children.forEach(c => walk(c, k.id))
      }
    }
    walk(daten.wurzel, null)
    if (knoten.length === 0) return null

    // Phase 2: Prozess↔App/ITC-Verbindungen (relProcessTo*) als QUERkanten
    // zwischen den sichtbaren Baum-Knoten rendern — NICHT als Baum-Kinder
    // (würde Doppel-IDs erzeugen). Beide Enden müssen sichtbar sein.
    const sichtbar = new Set(knoten.map(k => k.id))
    const querDedupe = new Set<string>()
    const querKanten: { source: string; target: string }[] = []
    for (const v of daten.verbindungen ?? []) {
      const k = `${v.source}|${v.target}`
      if (querDedupe.has(k)) continue
      if (!sichtbar.has(v.source) || !sichtbar.has(v.target)) continue
      querDedupe.add(k)
      querKanten.push({ source: v.source, target: v.target })
    }

    const g = new dagre.graphlib.Graph()
    // rankdir LR + nodesep/ranksep wie AI-Studio-Canvas; align 'UL' = Ränge
    // oben-links ausrichten, damit die Wurzel oben links sitzt.
    g.setGraph({ rankdir: 'LR', nodesep: 40, ranksep: 120, align: 'UL', marginx: 12, marginy: 12 })
    g.setDefaultEdgeLabel(() => ({}))
    knoten.forEach(k => {
      g.setNode(k.id, { width: knotenBreite(k.name), height: KNOTEN_HOEHE })
    })
    kanten.forEach(([s, t]) => g.setEdge(s, t))
    // Querkanten in das Layout einbeziehen (dagre klemmt Process & App auf
    // benachbarte Ränge, damit die Verbindung kurz bleibt).
    querKanten.forEach(v => {
      try { g.setEdge(v.source, v.target) } catch { /* keine Zyklen im Baum */ }
    })
    dagre.layout(g)

    const rfNodes: LandFlowNode[] = knoten.map(k => {
      const p = g.node(k.id)
      const gedimmt = suchFilter.matches !== null && !suchFilter.matches.has(k.id)
      return {
        id: k.id,
        type: 'baum',
        position: {
          x: p.x - knotenBreite(k.name) / 2,
          y: p.y - KNOTEN_HOEHE / 2,
        },
        data: {
          knoten: k,
          ideenPfad: ideenIds.has(k.id),
          offen: effAuf.has(k.id),
          gedimmt,
          toggle,
          oeffnen: EAM_NODE_TYPES.has(k.node_type) ? onNodeClick ?? null : null,
        },
      }
    })
    const rfEdges: Edge[] = kanten.map(([s, t]) => ({
      id: `${s}->${t}`,
      source: s,
      target: t,
      style: { stroke: '#3d5175', strokeWidth: 1.5 },
    }))
    // Querkanten (Prozess→App/ITC) gestylt abgesetzt vom Baum — gestrichelt violett.
    querKanten.forEach(v => {
      rfEdges.push({
        id: `prozess-link-${v.source}-${v.target}`,
        source: v.source,
        target: v.target,
        style: { stroke: '#8b5cf6', strokeWidth: 1.5, strokeDasharray: '5 3' },
      })
    })
    return { rfNodes, rfEdges }
    // onNodeClick bewusst NICHT in den Deps: Prop wird von App inline neu
    // erzeugt und würde sonst bei jedem App-Render das Dagre-Layout neu rechnen.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [daten, effAuf, ideenIds, suchFilter, toggle])

  // Layout → ReactFlow-State; Handle-Bounds nach dem Render messen lassen,
  // damit Kanten (sourceX/targetX) berechnet werden können.
  useEffect(() => {
    if (!layout) return
    setNodes(layout.rfNodes)
    setEdges(layout.rfEdges)
    const raf = requestAnimationFrame(() => {
      layout.rfNodes.forEach(n => updateNodeInternals(n.id))
    })
    // fitView: Initial nach dem ersten Layout + nach "Alles zuklappen".
    if (fitWunschRef.current > fitErledigtRef.current) {
      fitErledigtRef.current = fitWunschRef.current
      const timer = window.setTimeout(() => {
        void fitView({ padding: 0.2, duration: 300, maxZoom: 1.2 })
      }, 60)
      return () => {
        cancelAnimationFrame(raf)
        window.clearTimeout(timer)
      }
    }
    return () => cancelAnimationFrame(raf)
  }, [layout, setNodes, setEdges, updateNodeInternals, fitView])

  const allesAufklappen = () => {
    if (!daten) return
    const neu = new Set<string>()
    const walk = (k: LandscapeKnoten) => {
      if (k.has_children) {
        neu.add(k.id)
        k.children.forEach(walk)
      }
    }
    daten.wurzel.children.forEach(walk)
    neu.add(daten.wurzel.id)
    neu.add('entwicklungsideen')
    setAuf(neu)
  }

  const allesReduzieren = () => {
    if (!daten) return
    setAuf(new Set<string>([daten.wurzel.id]))
    // Nach dem Zuklappen den (jetzt winzigen) Baum wieder einrahmen.
    fitWunschRef.current++
  }

  // Node-Klick: ZUKlappen/AUFklappen wenn Kind-Knoten existieren — das ist
  // die Drill-down-Bedienung aus der Anforderung. FullView läuft explizit über
  // ↗ / Doppelklick (kein Konflikt): Einzelklick togglet erst nach 240 ms,
  // ein Doppelklick cancelt den Toggle und öffnet die FullView.
  const onNodeKlick = useCallback((_: ReactMouseEvent, node: LandFlowNode) => {
    const k = node.data.knoten
    if (!k.has_children) return
    if (klickTimer.current !== undefined) window.clearTimeout(klickTimer.current)
    klickTimer.current = window.setTimeout(() => {
      klickTimer.current = undefined
      toggle(k.id)
    }, 240)
  }, [toggle])

  const onNodeDoppelKlick = useCallback((_: ReactMouseEvent, node: LandFlowNode) => {
    if (klickTimer.current !== undefined) {
      window.clearTimeout(klickTimer.current)
      klickTimer.current = undefined
    }
    const k = node.data.knoten
    if (onNodeClick && EAM_NODE_TYPES.has(k.node_type)) onNodeClick(k.id)
  }, [onNodeClick])

  return (
    <div
      data-testid="landscape-view"
      style={{
        display: 'flex', flexDirection: 'column', width: '100%',
        // AppShell-Layout: der Shell-Content-Bereich ist bereits 100vh minus
        // TopNav hoch — die View füllt ihn einfach komplett aus.
        height: '100%',
        background: '#14161a', color: '#e8eaed',
        fontFamily: 'system-ui, sans-serif',
      }}
    >
      {/* Header: Titel + Stats + Suche + Expand/Collapse */}
      <div
        className="app-header"
        style={{
          display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap',
          padding: '10px 16px', borderBottom: '1px solid #2a2e35',
        }}
      >
        <span style={{ fontSize: 17, fontWeight: 700 }}>🌳 Landscape</span>
        <span data-testid="landscape-kopf" style={{ fontSize: 12, color: '#6b7280' }}>
          {daten
            ? `${daten.name} · ${daten.stats.business_capabilities} BCs · ` +
              `${daten.stats.applications} Apps · ${daten.stats.it_components} ITC · ` +
              `${daten.stats.interfaces} Interfaces · ${daten.stats.providers} Provider · ` +
              `${daten.stats.processes ?? 0} Prozesse · ` +
              `${daten.stats.ideas} Ideen`
            : 'Lade Baum…'}
        </span>
        <input
          data-testid="landscape-suche"
          type="search"
          placeholder="🔍 Suchen…"
          value={such}
          onChange={e => setSuch(e.target.value)}
          style={{
            background: '#1b1e25', color: '#e8eaed', border: '1px solid #3d5175',
            borderRadius: 6, padding: '6px 10px', fontSize: 12.5,
            minWidth: 180, outline: 'none',
          }}
        />
        <button
          type="button"
          data-testid="landscape-alles-aufklappen"
          onClick={allesAufklappen}
          title="Alle Knoten aufklappen"
          style={{
            background: '#2a3b52', color: '#e8eaed', border: '1px solid #3d5175',
            borderRadius: 6, padding: '6px 10px', fontSize: 12, cursor: 'pointer',
            whiteSpace: 'nowrap',
          }}
        >✚ Alles aufklappen</button>
        <button
          type="button"
          data-testid="landscape-alles-zuklappen"
          onClick={allesReduzieren}
          title="Alles zuklappen"
          style={{
            background: '#2a3b52', color: '#e8eaed', border: '1px solid #3d5175',
            borderRadius: 6, padding: '6px 10px', fontSize: 12, cursor: 'pointer',
            whiteSpace: 'nowrap',
          }}
        >－ Zuklappen</button>
        <button
          type="button"
          data-testid="landscape-minimap-toggle"
          aria-pressed={minimap}
          onClick={() => setMiniMap(v => !v)}
          title="Minimap ein-/ausblenden"
          style={{
            background: minimap ? '#2a3b52' : 'transparent',
            color: '#e8eaed', border: '1px solid #3d5175',
            borderRadius: 6, padding: '6px 10px', fontSize: 12, cursor: 'pointer',
            whiteSpace: 'nowrap',
          }}
        >🗺</button>
      </div>

      {/* Legende */}
      <div style={{
        display: 'flex', gap: 12, flexWrap: 'wrap', alignItems: 'center',
        padding: '6px 18px', fontSize: 11, color: '#9aa0a6',
        borderBottom: '1px solid #2a2e35',
      }}>
        {LEGENDE.map(l => (
          <span key={l.label} style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}>
            <span>{l.icon}</span>
            <span>{l.label}</span>
          </span>
        ))}
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}>
          <span style={{ width: 10, height: 10, borderRadius: 2, background: '#22c55e', display: 'inline-block' }} />
          active · <span style={{ width: 10, height: 10, borderRadius: 2, background: '#3b82f6', display: 'inline-block' }} /> plan
        </span>
      </div>

      {lade && (
        <div style={{ padding: 40, textAlign: 'center', color: '#6b7280', fontSize: 14 }}>
          Lade Landscape…
        </div>
      )}
      {fehler && (
        <div data-testid="landscape-fehler" style={{ padding: 20, color: '#ef4444', fontSize: 13 }}>
          {fehler}
        </div>
      )}

      {/* Baumanzeige: ReactFlow-Canvas — Zoom, Pan, MiniMap, Punkteraster */}
      {!lade && !fehler && layout && (
        <div
          data-testid="landscape-canvas"
          style={{ flex: 1, minHeight: 0, position: 'relative', background: '#14161a' }}
        >
          <ReactFlow<LandFlowNode>
            nodes={nodes}
            edges={edges}
            onNodesChange={onNodesChange}
            onEdgesChange={onEdgesChange}
            nodeTypes={nodeTypes}
            onNodeClick={onNodeKlick}
            onNodeDoubleClick={onNodeDoppelKlick}
            // Auto-Layout: Nodes nicht verschiebbar/verbindbar (Dagre-Positionen).
            // Pan+Zoom (Drag auf Pane, Mausrad/Touch) bleiben an — vgl. AI-Studio.
            nodesDraggable={false}
            nodesConnectable={false}
            // WICHTIG: zoomOnDoubleClick=false — d3-zooms dblclick.zoom-Handler
            // ruft noevent() (stopImmediatePropagation) und würde damit JEGLICHEN
            // dblclick schlucken, bevor Reacts onNodeDoubleClick feuert. In diesem
            // View gehört der Doppelklick den EAM-Knoten (FullView).
            zoomOnDoubleClick={false}
            minZoom={0.05}
            maxZoom={2}
            proOptions={{ hideAttribution: true }}
          >
            <Background color="#2a2e35" gap={18} />
            <Controls />
            {minimap && (
              <MiniMap
                pannable
                zoomable
                maskColor="rgba(0,0,0,.55)"
                nodeColor={n => {
                  const d = n.data as LandschaftNodeData | undefined
                  return d ? statusFarbe(d.knoten.status, d.ideenPfad) : '#6b7280'
                }}
                style={{ background: '#1b1e25', border: '1px solid #2a2e35' }}
              />
            )}
          </ReactFlow>
        </div>
      )}
      {!lade && !fehler && !layout && (
        <div style={{ padding: 40, textAlign: 'center', color: '#6b7280', fontSize: 14 }}>
          Keine Daten.
        </div>
      )}
    </div>
  )
}

/** ReactFlowProvider ist Pflicht für useReactFlow (fitView) im Inneren. */
export default function LandscapeExplorer(props: Props) {
  return (
    <ReactFlowProvider>
      <LandscapeFlow {...props} />
    </ReactFlowProvider>
  )
}
