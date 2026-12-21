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
import {
  useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore,
} from 'react'
import {
  Background, Controls, Handle, MiniMap, Position, ReactFlow, ReactFlowProvider,
  useEdgesState, useNodesState, useReactFlow, useUpdateNodeInternals,
  type Edge, type Node, type NodeProps,
} from '@xyflow/react'
import type { MouseEvent as ReactMouseEvent } from 'react'
import '@xyflow/react/dist/style.css'
import {
  api, type EamHealthAntwort, type EamHealthEintrag, type EamHealthStatus,
  type LandscapeAntwort, type LandscapeKnoten,
} from './api'

interface Props {
  workspaceId: string
  /** EAM-Knoten → Full View öffnen (analog Inventory-Zeilenklick). */
  onNodeClick?: (nodeId: string, nodeType?: string) => void
}

/** Dogfood F4: max Anzahl sichtbarer Kinder pro aufgeklapptem Node (Lazy-Laden). */
const KINDER_SICHTBAR_MAX = 50
/** Dogfood F4: harte Begrenzung der gerenderten Knoten — Canvas bleibt interaktiv. */
const MAX_SICHTBAR = 1200

const KNOTEN_HOEHE = 34

/** Knotenbreite abhängig vom Namen (Dagre braucht eine feste Box).
 *  Basis-Offset 70 für Chevron + Icon + Handles + Padding; 7.5 px/Zeichen;
 *  min 180 (kurze Namen), max 420 (sehr lange Namen — Rest via Tooltip). */
function knotenBreite(name: string): number {
  return Math.min(420, Math.max(180, 70 + name.length * 7.5))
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

// ------------------------------------------------------- EAM Health-Status

/** UI-Health-Status = Backend-Status + 'loading' (erster Load, grau). */
type HealthUIStatus = EamHealthStatus | 'loading'
interface HealthUIView {
  status: HealthUIStatus
  latency_ms: number
  last_check: string
}

/** Health-Status → Rahmenfarbe (Applications, 60s-Poll GET /api/eam/health). */
const HEALTH_FARBE: Record<HealthUIStatus, string> = {
  healthy: '#22c55e',
  degraded: '#eab308',
  down: '#ef4444',
  unknown: '#2a2e35',   // neutral — KEIN Rahmen-Change (Anforderung: grau)
  loading: '#4b5058',   // erster Load — grau/hell
}
const HEALTH_BADGE: Record<HealthUIStatus, string> = {
  healthy: '✓',
  degraded: '⚠',
  down: '✕',
  unknown: '',
  loading: '…',
}
const HEALTH_TITEL: Record<HealthUIStatus, string> = {
  healthy: 'Erreichbar',
  degraded: 'Eingeschränkt',
  down: 'Nicht erreichbar',
  unknown: 'Kein Health-Check konfiguriert',
  loading: 'Health-Check läuft…',
}
/** Bis das erste Backend-Ergebnis da ist: Apps laufen grau/hell. */
const HEALTH_LAEDT: HealthUIView = { status: 'loading', latency_ms: 0, last_check: '' }
/** Application ohne health_check_url → neutral (kein Rahmen-/Badge-Change). */
const HEALTH_OFFEN: HealthUIView = { status: 'unknown', latency_ms: 0, last_check: '' }

/**
 * Externer Health-Speicher: BaumNodes abonnieren über useSyncExternalStore
 * NUR DEN EIGENEN Eintrag — der 60s-Refresh rendert also exakt die
 * Application-Knoten neu, deren Eintrag sich geändert hat. Das Dagre-Layout,
 * die Kanten und der ReactFlow-State werden NICHT neu gebaut.
 */
class GesundheitsSpeicher {
  private map = new Map<string, EamHealthEintrag>()
  private erster = true
  private abo = new Set<() => void>()

  /** subscribe-Fn (stabil, gebunden) für useSyncExternalStore. */
  abonnieren = (f: () => void): (() => void) => {
    this.abo.add(f)
    return () => { this.abo.delete(f) }
  }

  /** getSnapshot je Node — stabile Objekt-Identität (sonst Endlos-Render). */
  eintrag = (id: string): HealthUIView => {
    if (this.erster) return HEALTH_LAEDT
    return this.map.get(id) ?? HEALTH_OFFEN
  }

  /** Neues Backend-Ergebnis: nur geänderte Einträge ersetzen + abonnenten
   *  informieren. Werte-identische Einträge behalten ihre Identität — die
   *  Node rendert dann gar nicht neu. */
  setzen(daten: EamHealthAntwort): void {
    let geaendert = false
    for (const [id, neu] of Object.entries(daten)) {
      const alt = this.map.get(id)
      if (!alt || alt.status !== neu.status ||
        alt.latency_ms !== neu.latency_ms || alt.last_check !== neu.last_check) {
        this.map.set(id, neu)
        geaendert = true
      }
    }
    // Apps, die es nicht mehr gibt (gelöscht), aus dem Speicher nehmen.
    if (this.map.size > Object.keys(daten).length) {
      for (const id of [...this.map.keys()]) {
        if (daten[id] === undefined) { this.map.delete(id); geaendert = true }
      }
    }
    if (this.erster) { this.erster = false; geaendert = true }
    if (geaendert) [...this.abo].forEach(f => f())
  }

  /** Fetch-Fehler: Ladephase beenden — Apps laufen neutral (grau/kein Badge). */
  fehlgeschlagen(): void {
    if (this.erster) { this.erster = false; this.abo.forEach(f => f()) }
  }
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
  oeffnen: ((nodeId: string, nodeType: string) => void) | null
  /** Health-Speicher — nur Applications bekommen Rahmen/Badge (60s-Poll). */
  health: GesundheitsSpeicher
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
  // Health: NUR Applications färben Rahmen + Badge; jeder Baum-Knoten
  // abonniert allein DEN eigenen Eintrag (useSyncExternalStore) — der
  // 60s-Refresh rendert nur betroffene Apps neu, nie den ganzen Baum.
  const health = useSyncExternalStore(
    data.health.abonnieren, () => data.health.eintrag(k.id))
  const hStatus: HealthUIStatus = k.node_type === 'Application'
    ? health.status : 'unknown'
  const healthAnzeige = hStatus !== 'unknown'
  const healthFarbe = HEALTH_FARBE[hStatus]
  const healthTitel = hStatus === 'loading'
    ? HEALTH_TITEL.loading
    : `${HEALTH_TITEL[hStatus]} · ${health.latency_ms} ms`
  return (
    <div
      data-testid={`landscape-node-${k.id}`}
      data-knoten-typ={k.node_type}
      className={healthAnzeige ? `landscape-health-${hStatus}` : undefined}
      title={`${k.node_type}: ${k.name} — Klick: ${k.has_children ? 'auf-/zuklappen' : 'keine Kinder'}`}
      style={{
        width: knotenBreite(k.name), height: KNOTEN_HOEHE, boxSizing: 'border-box',
        display: 'flex', alignItems: 'center', gap: 5, padding: '0 8px',
        background: '#1b1e25',
        border: `1px solid ${healthAnzeige ? healthFarbe : (selected ? '#4c8bf5' : '#2a2e35')}`,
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
        title={k.name}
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
      {healthAnzeige && (
        <span
          data-testid={`landscape-health-${k.id}`}
          title={healthTitel}
          style={{
            color: healthFarbe, fontSize: 11, fontWeight: 700,
            flexShrink: 0, lineHeight: 1,
          }}
        >{HEALTH_BADGE[hStatus]}</span>
      )}
      {data.oeffnen && (
        <button
          type="button"
          data-testid={`landscape-open-${k.id}`}
          title="Full View öffnen (wie Inventory-Zeilenklick)"
          onClick={e => { e.stopPropagation(); data.oeffnen?.(k.id, k.node_type) }}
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
        // Startzustand: Wurzel + ALLE direkten Kinder aufgeklappt (BCs,
        // 💡 Entwicklungsideen, 🔄 Prozesse) — Enkel bleiben zugeklappt.
        // Vorher wurden idee-root/process-root übersprungen, was bei
        // Workspace mit hauptsächlich Ideen nur 2 sichtbare Knoten ergab.
        const init = new Set<string>([d.wurzel.id])
        d.wurzel.children.forEach(k1 => {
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

  /** Health-Speicher: BaumNodes abonnieren via useSyncExternalStore. */
  const healthSpeicher = useMemo(() => new GesundheitsSpeicher(), [])

  // ---- EAM Health-Status: initial + alle 60s — NUR solange die Landscape- ---
  // ---- Ansicht gemountet ist (cleanup = clearInterval beim Unmount). -------
  useEffect(() => {
    if (!workspaceId) return
    let lebendig = true
    const holen = () => {
      api.eamHealth(workspaceId)
        .then(d => { if (lebendig) healthSpeicher.setzen(d) })
        .catch(() => { if (lebendig) healthSpeicher.fehlgeschlagen() })
    }
    holen()
    const timer = window.setInterval(holen, 60_000)
    return () => { lebendig = false; window.clearInterval(timer) }
  }, [workspaceId, healthSpeicher])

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
  // Dogfood F4: KINDER_SICHTBAR_MAX (Lazy-Laden pro Node) + MAX_SICHTBAR
  // (harte Gesamtgrenze) — 3103+ Knoten fror den Canvas früher ein.
  const layout = useMemo(() => {
    if (!daten) return null
    const knoten: LandscapeKnoten[] = []
    const kanten: [string, string][] = []
    // Gesamtzahl aller Knoten im Baum (für den Kürzungs-Hinweis im Header).
    let gesamt = 0
    const zaehle = (k: LandscapeKnoten) => {
      gesamt += 1
      k.children.forEach(zaehle)
    }
    zaehle(daten.wurzel)
    const walk = (k: LandscapeKnoten, parent: string | null) => {
      if (knoten.length >= MAX_SICHTBAR) return
      knoten.push(k)
      if (parent) kanten.push([parent, k.id])
      if (k.has_children && effAuf.has(k.id)) {
        // F4: ohne aktiven Suchfilter max. KINDER_SICHTBAR_MAX Kinder pro
        // Node; mit Suchfilter die Treffer-Pfade ungekürzt zeigen.
        const kinder = suchFilter.matches
          ? k.children
          : k.children.slice(0, KINDER_SICHTBAR_MAX)
        kinder.forEach(c => walk(c, k.id))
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
          health: healthSpeicher,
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
    return { rfNodes, rfEdges, sichtbar: knoten.length, gesamt }
    // onNodeClick bewusst NICHT in den Deps: Prop wird von App inline neu
    // erzeugt und würde sonst bei jedem App-Render das Dagre-Layout neu rechnen.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [daten, effAuf, ideenIds, suchFilter, toggle, healthSpeicher])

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
        void fitView({ padding: 0.2, duration: 300, maxZoom: 1.2, minZoom: 0.3 })
      }, 100)
      return () => {
        cancelAnimationFrame(raf)
        window.clearTimeout(timer)
      }
    }
    return () => cancelAnimationFrame(raf)
  }, [layout, setNodes, setEdges, updateNodeInternals, fitView])

  // Dogfood F4: 'Alles aufklappen' expandt nur die Ebene-1-Zweige (Wurzel +
  // direkte Kinder: BCs, Prozesse etc.) — NICHT die ganzen Ebene-2-Bäume
  // (Development-Trees, 346 Ideen …). Darunter bleibt der normale Drill-down
  // per ▶/Klick; zusammen mit KINDER_SICHTBAR_MAX/MAX_SICHTBAR im Layout
  // friert der Canvas dann beim Aufklappen nicht mehr ein.
  const allesAufklappen = () => {
    if (!daten) return
    const neu = new Set<string>([daten.wurzel.id])
    daten.wurzel.children.forEach(k1 => {
      if (k1.has_children) neu.add(k1.id)
    })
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
    // Dogfood F3: Doppelklick öffnet die Full View (#/inventory/<type>/<id>),
    // Einfachklick wählt aus (Selektion) und togglet nach 240 ms die Kinder.
    const k = node.data.knoten
    if (EAM_NODE_TYPES.has(k.node_type)) (onNodeClick ?? null)?.(k.id, k.node_type)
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
        <span style={{ fontSize: 17, fontWeight: 700 }}>🌳 Landschaft</span>
        <span data-testid="landscape-kopf" style={{ fontSize: 12, color: '#6b7280' }}>
          {daten
            ? `${daten.name} · ${daten.stats.business_capabilities} BCs · ` +
              `${daten.stats.applications} Apps · ${daten.stats.it_components} ITC · ` +
              `${daten.stats.interfaces} Interfaces · ${daten.stats.providers} Provider · ` +
              `${daten.stats.processes ?? 0} Prozesse · ` +
              `${daten.stats.ideas} Ideen · ∑ ${daten.anzahl} Objekte`
            : 'Lade Baum…'}
          {/* Dogfood F4: Kürzungs-Hinweis, wenn das Layout gecappt ist. */}
          {layout && layout.sichtbar < layout.gesamt && (
            <span
              data-testid="landscape-gekuerzt"
              title={`Baum gekürzt für Performance: max. ${KINDER_SICHTBAR_MAX} Kinder pro Node, max. ${MAX_SICHTBAR} sichtbare Knoten. Suche/Drill-down zeigt gezielt Treffer.\n\n${layout.gesamt} Knoten gesamt = ${daten?.anzahl ?? '?'} Objekte + Workspace-Root und Kategorieknoten (💡 Entwicklungsideen, 🔄 Prozesse).`}
              style={{
                color: '#f59e0b', fontSize: 11, marginLeft: 8,
                border: '1px solid #f59e0b', borderRadius: 4, padding: '1px 6px',
              }}
            >⚡ {layout.sichtbar}/{layout.gesamt} Knoten angezeigt (gekürzt)</span>
          )}
        </span>
        <input
          data-testid="landscape-suche"
          type="search"
          placeholder="🔍 Baum filtern (lokal)"
          title="Lokales Filter: highlightet Treffer im Baum — Global Search in der Topnav ist die generelle Suche"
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
          aktiv · <span style={{ width: 10, height: 10, borderRadius: 2, background: '#3b82f6', display: 'inline-block' }} /> Planung
        </span>
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }} title="Health-Status (60s-Refresh, Applications mit health_check_url)">
          <span style={{ fontSize: 9 }}>Health:</span>
          <span style={{ color: '#22c55e', fontWeight: 700 }}>✓</span> gesund
          <span style={{ color: '#eab308', fontWeight: 700 }}>⚠</span> eingeschränkt
          <span style={{ color: '#ef4444', fontWeight: 700 }}>✕</span> offline
        </span>
      </div>

      {lade && (
        <div style={{ padding: 40, textAlign: 'center', color: '#6b7280', fontSize: 14 }}>
          Lade Landschaft…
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
            {minimap && layout && layout.sichtbar >= 10 && (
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
