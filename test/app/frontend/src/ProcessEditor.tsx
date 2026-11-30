// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

/**
 * ProcessEditor (v007 Phase 1 MVP, Konzept §4.1) — grafischer Prozess-Editor
 * mit React Flow (@xyflow/react v12, gleiche Stack-Basis wie Canvas/Landscape):
 *
 *   ┌──────────┬───────────────────────────┬─────────────────┐
 *   │ Liste +  │   ReactFlow-Canvas        │ Properties-Panel│
 *   │ Palette  │   6 Custom-Node-Types     │ (rechts)        │
 *   └──────────┴───────────────────────────┴─────────────────┘
 *
 * Speicher: process_graph als JSONB in properties.process_graph — rev-basiert
 * (409-Konflikt-Dialog „Neu laden / Überschreiben“), Autosave aus (Konzept §4.1).
 */
import {
  Background, Controls, Handle, MiniMap, MarkerType, Position, ReactFlow,
  ReactFlowProvider, useEdgesState, useNodesState, useReactFlow,
  type Connection, type Edge, type Node,
} from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react'
import {
  api, type EamNode, type ProcessDetail, type ProcessGraph, type ProcessGraphEdge,
  type ProcessGraphNode, type ProcessListItem, type ProcessListAntwort,
  type ProcessNodeType, type WorkspaceMember,
} from './api'
import ProcessPalette, { PROCESS_NODE_DND_MIME } from './ProcessPalette'
import ProcessProperties, { type ProzessSelection } from './ProcessProperties'

/** Farbwelt der 6 Knotentypen (Konzept-Icons: ○ ⬤ ▭ ⚙ ◇ ✛). */
const NODE_META: Record<ProcessNodeType, { icon: string; label: string; farbe: string }> = {
  startEvent: { icon: '○', label: 'Start-Event', farbe: '#22c55e' },
  endEvent: { icon: '⬤', label: 'End-Event', farbe: '#ef4444' },
  userTask: { icon: '▭', label: 'User-Task', farbe: '#3b82f6' },
  serviceTask: { icon: '⚙', label: 'Service-Task', farbe: '#a855f7' },
  exclusiveGateway: { icon: '◇', label: 'XOR-Gateway', farbe: '#f59e0b' },
  parallelGateway: { icon: '✛', label: 'AND-Gateway', farbe: '#06b6d4' },
}

/** Kurz-ID-Prefix je Typ (Konzept-Konvention: start_1, task_1, gw_1, end_1). */
const ID_PREFIX: Record<ProcessNodeType, string> = {
  startEvent: 'start',
  endEvent: 'end',
  userTask: 'task',
  serviceTask: 'svctask',
  exclusiveGateway: 'gw',
  parallelGateway: 'gwand',
}

function naechsteId(typ: ProcessNodeType, nodes: Node[], edges: Edge[]): string {
  const belegt = new Set<string>([...nodes.map(n => n.id), ...edges.map(e => e.id)])
  let nr = 1
  while (belegt.has(`${ID_PREFIX[typ]}_${nr}`)) nr += 1
  return `${ID_PREFIX[typ]}_${nr}`
}

const EDGE_STYLE = { stroke: '#9aa0a6', strokeWidth: 2 }
const EDGE_MARKER = { type: MarkerType.ArrowClosed as const, color: '#9aa0a6' }

// ---------------------------------------------------------------------------
// Custom Node-Karten: Icon + Label, Handles links (target) / rechts (source).
// Props-Typing wie App.tsx (Canvas): nur data statt voller NodeProps-Gernerik.
// ---------------------------------------------------------------------------
type ProzessNodeData = {
  label?: string
  beschreibung?: string
  /** Graph-Node-Data (data.linked_application u. ä. leben hier). */
  meta?: Record<string, unknown>
}

/**
 * Phase 2: UUID→Name-Karte für die 🔗-Badges (data.linked_* bleibt als reine
 * UUID im JSONB — Namen werden nur GUI-seitig aufgelöst; Kontext statt
 * GUI-Keys im data-Block, damit der Graph sauber serialisierbar bleibt).
 */
const LinkNamenKontext = createContext<Record<string, string>>({})

function erzeugeNodeKarte(typ: ProcessNodeType) {
  const meta = NODE_META[typ]
  return function Karte({ data }: { data: Record<string, unknown> }) {
    const d = data as ProzessNodeData
    const namen = useContext(LinkNamenKontext)
    const appRef = typeof d.meta?.linked_application === 'string'
      ? d.meta.linked_application : null
    const itcRef = typeof d.meta?.linked_it_component === 'string'
      ? d.meta.linked_it_component : null
    return (
      <div
        style={{
          border: `2px solid ${meta.farbe}`,
          borderRadius: typ === 'startEvent' || typ === 'endEvent' ? 22 : 8,
          background: '#1e2128', color: '#e8eaed',
          padding: typ === 'startEvent' || typ === 'endEvent' ? '4px 10px' : '8px 12px',
          minWidth: typ === 'startEvent' || typ === 'endEvent' ? 90 : 150,
          fontFamily: 'system-ui, sans-serif', cursor: 'pointer',
          boxShadow: '0 2px 8px rgba(0,0,0,.35)',
        }}
      >
        <Handle
          type="target" position={Position.Left} id="left"
          style={{ background: meta.farbe, width: 8, height: 8 }}
        />
        <Handle
          type="source" position={Position.Right} id="right"
          style={{ background: meta.farbe, width: 8, height: 8 }}
        />
        <div style={{ display: 'flex', gap: 6, alignItems: 'center', maxWidth: 220 }}>
          <span style={{ color: meta.farbe, fontWeight: 700, fontSize: 13 }}>{meta.icon}</span>
          <span style={{
            fontSize: 12, fontWeight: 600,
            overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
          }}>{d.label || meta.label}</span>
        </div>
        {typ === 'startEvent' || typ === 'endEvent' ? null : (
          <>
            <div style={{
              fontSize: 10, color: '#9aa0a6', marginTop: 2, overflow: 'hidden',
              textOverflow: 'ellipsis', whiteSpace: 'nowrap', maxWidth: 210,
            }}>{typ}</div>
            {appRef !== null && (
              <div data-testid="prozess-node-badge-app" style={{
                fontSize: 10, fontWeight: 600, color: '#7cc4ff', marginTop: 2,
                overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
                maxWidth: 210, background: 'rgba(59,130,246,.12)',
                borderRadius: 4, padding: '1px 6px',
              }}>
                🟦 App: {namen[appRef] ?? `${appRef.slice(0, 8)}…`}
              </div>
            )}
            {itcRef !== null && (
              <div data-testid="prozess-node-badge-itc" style={{
                fontSize: 10, fontWeight: 600, color: '#d8b4fe', marginTop: 2,
                overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
                maxWidth: 210, background: 'rgba(168,85,247,.12)',
                borderRadius: 4, padding: '1px 6px',
              }}>
                🧩 ITC: {namen[itcRef] ?? `${itcRef.slice(0, 8)}…`}
              </div>
            )}
          </>
        )}
      </div>
    )
  }
}

const nodeTypes = {
  startEvent: erzeugeNodeKarte('startEvent'),
  endEvent: erzeugeNodeKarte('endEvent'),
  userTask: erzeugeNodeKarte('userTask'),
  serviceTask: erzeugeNodeKarte('serviceTask'),
  exclusiveGateway: erzeugeNodeKarte('exclusiveGateway'),
  parallelGateway: erzeugeNodeKarte('parallelGateway'),
}

// ---------------------------------------------------------------------------
// Graph (JSONB) ⇄ React-Flow-State
// ---------------------------------------------------------------------------
function graphZuFlow(graph: ProcessGraph): { nodes: Node[]; edges: Edge[] } {
  const nodes: Node[] = graph.nodes.map((n: ProcessGraphNode) => ({
    id: n.id,
    type: n.type,
    position: { x: n.position.x, y: n.position.y },
    data: {
      label: n.label ?? '',
      beschreibung: (n.data?.beschreibung as string) ?? '',
      meta: n.data ?? {},
    },
  }))
  const edges: Edge[] = graph.edges.map((e: ProcessGraphEdge) => ({
    id: e.id,
    source: e.source,
    target: e.target,
    type: 'smoothstep',
    ...(e.label ? { label: e.label } : {}),
    labelStyle: { fill: '#9aa0a6', fontSize: 10, fontWeight: 600 },
    labelBgStyle: { fill: '#1e2128', fillOpacity: 0.85 },
    labelBgPadding: [4, 2] as [number, number],
    labelShowBg: true,
    style: EDGE_STYLE,
    markerEnd: EDGE_MARKER,
  }))
  return { nodes, edges }
}

function flowZuGraph(nodes: Node[], edges: Edge[]): ProcessGraph {
  return {
    schema_version: 1,
    nodes: nodes.map(n => {
      const d = (n.data ?? {}) as ProzessNodeData
      const meta: Record<string, unknown> = { ...(d.meta ?? {}) }
      if (d.beschreibung) meta.beschreibung = d.beschreibung
      return {
        id: n.id,
        type: n.type as ProcessNodeType,
        label: d.label ?? '',
        position: { x: Math.round(n.position.x), y: Math.round(n.position.y) },
        ...(Object.keys(meta).length > 0 ? { data: meta } : {}),
      }
    }),
    edges: edges.map(e => {
      const kante: ProcessGraphEdge = {
        id: e.id, source: e.source, target: e.target, type: 'sequenceFlow',
      }
      if (e.label) kante.label = String(e.label)
      return kante
    }),
  }
}

interface Props {
  workspaceId: string
}

type ToastNachricht = { art: 'ok' | 'info' | 'fehler'; text: string }

/** Externe Prozess-Kante (aus GET /inventory/{id}, nur relProcessTo*). */
type ProzessKante = { id: string; target_id: string; edge_type: string }

function ProcessEditorInner({ workspaceId }: Props) {
  const [liste, setListe] = useState<ProcessListItem[]>([])
  const [listeLade, setListeLade] = useState(true)
  const [detail, setDetail] = useState<ProcessDetail | null>(null)
  const [nodes, setNodes, onNodesChange] = useNodesState<Node>([])
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>([])
  const [selektiert, setSelektiert] = useState<ProzessSelection>(null)
  const [busy, setBusy] = useState(false)
  const [busyText, setBusyText] = useState('')
  const [fehler, setFehler] = useState('')
  const [toast, setToast] = useState<ToastNachricht | null>(null)
  const [konflikt, setKonflikt] = useState<string | null>(null)
  const [dialogOffen, setDialogOffen] = useState(false)
  const [dialogName, setDialogName] = useState('')
  const [dialogBeschreibung, setDialogBeschreibung] = useState('')
  const [dirty, setDirty] = useState(false)
  // ---- Phase 2: EAM-Verknüpfungen + Owner ----
  const [apps, setApps] = useState<EamNode[]>([])
  const [itcs, setItcs] = useState<EamNode[]>([])
  /** owner_user_id des BUSINESS_OWNER-Assignments (Ownerships-Endpoint). */
  const [ownerId, setOwnerId] = useState<string | null>(null)
  /** [] = Members-API fehlgeschlagen → Freitext-Fallback im Panel. */
  const [ownerOptionen, setOwnerOptionen] = useState<WorkspaceMember[]>([])
  /** Existierende echte Prozess-Kanten (Kantensync beim Speichern). */
  const [prozessKanten, setProzessKanten] = useState<ProzessKante[]>([])
  const toastTimer = useRef<number | undefined>(undefined)
  const { screenToFlowPosition, fitView } = useReactFlow()

  const nachricht = useCallback((art: ToastNachricht['art'], text: string) => {
    if (toastTimer.current !== undefined) window.clearTimeout(toastTimer.current)
    setToast({ art, text })
    toastTimer.current = window.setTimeout(() => setToast(null), 4000)
  }, [])

  // ---------------------------------------------------------- Laden
  const ladeListe = useCallback(async () => {
    setListeLade(true)
    try {
      const r: ProcessListAntwort = await api.processList(workspaceId)
      setListe(r.items)
      setFehler('')
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
    } finally {
      setListeLade(false)
    }
  }, [workspaceId])

  const oeffneProzess = useCallback(async (id: string) => {
    setBusy(true)
    setBusyText('Lade Prozess…')
    try {
      const d = await api.processGet(id, workspaceId)
      setDetail(d)
      const flow = graphZuFlow(d.process_graph)
      setNodes(flow.nodes)
      setEdges(flow.edges)
      setSelektiert(null)
      setDirty(false)
      setFehler('')
      // fitView nach dem nächsten Frame (Node-Dimensionen müssen messbar sein).
      window.setTimeout(() => { void fitView({ duration: 200, padding: 0.2 }) }, 60)
      // Phase 2: echte Prozess-Kanten laden (markiere verknüpfte Nodes —
      // die Badges leiten sich aus data.linked_* + Namensliste ab; die
      // Kanten liegen dem Kantensync bei der nächsten Speicherung zugrunde).
      try {
        const det = await api.eamInventoryNode(id, workspaceId)
        const prozessKanten = det.edges.filter(e =>
          e.source_id === id
          && (e.edge_type === 'relProcessToApplication'
              || e.edge_type === 'relProcessToITComponent'))
        setProzessKanten(prozessKanten.map(e => ({
          id: e.id, target_id: e.target_id, edge_type: e.edge_type,
        })))
      } catch (e) {
        // Non-fatal: Sync holt die Kanten beim nächsten Speichern selbst.
        console.warn('Prozess-Kanten konnten nicht geladen werden', e)
      }
      // Phase 2: Owner-Assignment lesen (read-only Fehlversuch = kein Owner).
      try {
        const o = await api.eamOwnerships(id, workspaceId)
        setOwnerId(o.assignments.find(a => a.pillar === 'BUSINESS_OWNER')?.owner_user_id ?? null)
      } catch {
        setOwnerId(null)
      }
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
      setBusyText('')
    }
  }, [workspaceId, setNodes, setEdges, fitView])

  useEffect(() => { void ladeListe() }, [ladeListe])

  // ---- Phase 2: Applications + IT Components laden (Link-Dropdowns/Names) ----
  useEffect(() => {
    let ok = true
    Promise.all([
      api.eamInventory(workspaceId, { type: 'Application', limit: 200 }),
      api.eamInventory(workspaceId, { type: 'ITComponent', limit: 200 }),
    ]).then(([a, i]) => {
      if (!ok) return
      setApps(a.items)
      setItcs(i.items)
    }).catch(e => {
      // Dropdowns bleiben leer — Badges zeigen ID-Kürzel (nicht fatal).
      console.warn('EAM-Listen für Prozess-Verknüpfungen unvollständig', e)
    })
    return () => { ok = false }
  }, [workspaceId])

  // ---- Phase 2: Workspace-Mitglieder (Owner-Dropdown, nur Admin) ----
  useEffect(() => {
    let ok = true
    api.workspaceMembers(workspaceId)
      .then(r => { if (ok) setOwnerOptionen(r.members) }) // auch 'eingeladen' zeigen
      .catch(() => { if (ok) setOwnerOptionen([]) }) // Fallback: Freitext-Owner
    return () => { ok = false }
  }, [workspaceId])

  /** UUID→Name Karte für die Node-Badges (Apps + ITCs in einer Liste). */
  const linkNamen = useMemo(() => {
    const m: Record<string, string> = {}
    for (const a of apps) m[a.id] = a.name
    for (const i of itcs) m[i.id] = i.name
    return m
  }, [apps, itcs])

  // ---------------------------------------------------------- Erzeugen
  const prozessAnlegen = async () => {
    const name = dialogName.trim()
    if (!name || busy) return
    setBusy(true)
    setBusyText('Lege Prozess an…')
    try {
      const d = await api.processCreate({
        workspace_id: workspaceId,
        name,
        description: dialogBeschreibung.trim() || undefined,
      })
      setDialogOffen(false)
      setDialogName('')
      setDialogBeschreibung('')
      await ladeListe()
      nachricht('ok', `Prozess „${name}“ angelegt`)
      await oeffneProzess(d.node.id)
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
    } finally {
      // finally { setBusy(false) } — Pflicht-Muster der Form-Saves
      setBusy(false)
      setBusyText('')
    }
  }

  // ---------------------------------------------------------- Speichern
  /**
   * Phase 2: echtes Edge-Sync — aus data.linked_* des Graphs entstehen
   * architecture_edges (relProcessToApplication|relProcessToITComponent),
   * fehlender Referenzen werden gelöscht. 409 beim Anlegen = existiert
   * bereits (idempotent ok, gleiche Quelle/Ziel/Typ).
   */
  const syncKanten = useCallback(async (
    prozessId: string,
    graf: ProcessGraph,
  ): Promise<{ erstellt: number; geloescht: number }> => {
    const det = await api.eamInventoryNode(prozessId, workspaceId)
    const vorhanden = new Map<string, { id: string; typ: string }>()
    for (const e of det.edges) {
      if (e.source_id !== prozessId) continue
      if (e.edge_type !== 'relProcessToApplication'
          && e.edge_type !== 'relProcessToITComponent') continue
      vorhanden.set(e.target_id, { id: e.id, typ: e.edge_type })
    }
    const gewuenscht = new Map<string, string>()
    for (const n of graf.nodes) {
      const la = n.data?.linked_application
      const li = n.data?.linked_it_component
      if (typeof la === 'string' && la) gewuenscht.set(la, 'relProcessToApplication')
      if (typeof li === 'string' && li) gewuenscht.set(li, 'relProcessToITComponent')
    }
    let erstellt = 0
    let geloescht = 0
    for (const [ziel, typ] of gewuenscht) {
      if (vorhanden.has(ziel)) continue
      try {
        await api.eamEdgeNeu({
          workspace_id: workspaceId,
          source_id: prozessId,
          target_id: ziel,
          edge_type: typ,
        })
        erstellt += 1
      } catch (e) {
        const msg = e instanceof Error ? e.message : String(e)
        if (!/\b409\b/.test(msg)) throw e // 409 = existiert bereits → ok
      }
    }
    for (const [ziel, k] of vorhanden) {
      if (!gewuenscht.has(ziel)) {
        await api.eamEdgeLoeschen(k.id, workspaceId)
        geloescht += 1
      }
    }
    return { erstellt, geloescht }
  }, [workspaceId])

  /** Nach Kantensync frische Node-Werte (rev kann sich ändern) holen. */
  const detailAuffrischen = useCallback(async (prozessId: string) => {
    const frisch = await api.processGet(prozessId, workspaceId)
    setDetail(frisch)
  }, [workspaceId])

  const speichern = useCallback(async (overrideRev?: number) => {
    if (!detail || busy) return
    setBusy(true)
    setBusyText('Speichere…')
    try {
      const graf = flowZuGraph(nodes, edges)
      const rev = overrideRev ?? detail.node.rev
      const r = await api.processUpdateGraph(detail.node.id, workspaceId, rev, graf)
      setDetail(r)
      setKonflikt(null)
      setDirty(false)
      nachricht('ok', 'Prozess gespeichert')
      // Phase 2: echte EAM-Kanten mit data.linked_* synchronisieren.
      try {
        const sync = await syncKanten(r.node.id, graf)
        if (sync.erstellt || sync.geloescht) {
          nachricht('info', `EAM-Kanten synchronisiert (+${sync.erstellt} / −${sync.geloescht})`)
          // rev könnte sich durch Edge-Trigger geändert haben → auffrischen.
          await detailAuffrischen(r.node.id)
        }
      } catch (e) {
        setFehler('EAM-Kanten-Sync fehlgeschlagen: '
          + (e instanceof Error ? e.message : String(e)))
      }
      void ladeListe()
    } catch (e) {
      const msg = e instanceof Error ? e.message : String(e)
      if (/\b409\b/.test(msg)) {
        // Optimistic-Concurrency-Konflikt (Konzept §4.1): Neu laden / Überschreiben
        setKonflikt(msg)
      } else {
        setFehler(msg)
        nachricht('fehler', 'Speichern fehlgeschlagen')
      }
    } finally {
      setBusy(false)
      setBusyText('')
    }
  }, [detail, busy, nodes, edges, workspaceId, nachricht, ladeListe,
      syncKanten, detailAuffrischen])

  // ---------------------------------------------------------- Verknüpfungen
  /**
   * Phase 2: Link im Properties-Panel geändert → data.linked_* setzen/
   * entfernen, Graph SOFORT speichern (Konzept: Auswahl = Speichern) und die
   * echten EAM-Kanten synchronisieren (Anlegen beim Verknüpfen, DELETE beim
   * Entlinken — DELETE /api/eam/edges/{id}).
   */
  const linkedAendern = useCallback(async (
    id: string,
    felder: { linked_application?: string | null; linked_it_component?: string | null },
  ) => {
    if (!detail || busy) return
    const nextNodes = nodes.map(n => {
      if (n.id !== id) return n
      const alt = (n.data ?? {}) as ProzessNodeData
      const m: Record<string, unknown> = { ...(alt.meta ?? {}) }
      for (const [feld, wert] of Object.entries(felder) as [string, string | null | undefined][]) {
        if (wert === null || wert === '') delete m[feld]
        else if (wert !== undefined) m[feld] = wert
      }
      return { ...n, data: { ...alt, meta: m } } as Node
    })
    setNodes(nextNodes)
    setDirty(true)
    const graf = flowZuGraph(nextNodes, edges)
    setBusy(true)
    setBusyText('Speichere Verknüpfung…')
    try {
      const r = await api.processUpdateGraph(detail.node.id, workspaceId, detail.node.rev, graf)
      setDetail(r)
      setDirty(false)
      setKonflikt(null)
      const sync = await syncKanten(r.node.id, graf)
      nachricht(sync.erstellt || sync.geloescht ? 'info' : 'ok',
        sync.erstellt || sync.geloescht
          ? `Verknüpfung gespeichert — EAM-Kanten synchronisiert (+${sync.erstellt} / −${sync.geloescht})`
          : 'Verknüpfung gespeichert')
      if (sync.erstellt || sync.geloescht) await detailAuffrischen(r.node.id)
    } catch (e) {
      const msg = e instanceof Error ? e.message : String(e)
      if (/\b409\b/.test(msg)) setKonflikt(msg)
      else {
        setFehler(msg)
        nachricht('fehler', 'Verknüpfung konnte nicht gespeichert werden')
      }
    } finally {
      setBusy(false)
      setBusyText('')
    }
  }, [detail, busy, nodes, edges, workspaceId, syncKanten, detailAuffrischen, nachricht])

  // ---------------------------------------------------------- Owner
  /** Owner-Dropdown (Members-API): BUSINESS_OWNER via Pillar-POST setzen. */
  const ownerSetzen = useCallback(async (userId: string) => {
    if (!detail || !userId || busy) return
    setBusy(true)
    try {
      await api.eamNodeOwnerSetzen(detail.node.id, workspaceId, userId, 'BUSINESS_OWNER')
      // RACI-Sync-Trigger kann rev/updated_at bewegen → auffrischen.
      await detailAuffrischen(detail.node.id)
      const o = await api.eamOwnerships(detail.node.id, workspaceId)
      setOwnerId(o.assignments.find(a => a.pillar === 'BUSINESS_OWNER')?.owner_user_id ?? null)
      nachricht('ok', 'Owner gespeichert')
    } catch (e) {
      const msg = e instanceof Error ? e.message : String(e)
      if (/\b409\b/.test(msg)) {
        nachricht('fehler', 'Owner bereits zugewiesen — Wechsel im Full View (Phase 3)')
      } else {
        setFehler(msg)
      }
    } finally {
      setBusy(false)
    }
  }, [detail, busy, workspaceId, detailAuffrischen, nachricht])

  /** Freitext-Owner (Fallback ohne Members-API) → process_graph.meta.owner. */
  const ownerTextSpeichern = useCallback(async (name: string) => {
    if (!detail || busy) return
    const graf = flowZuGraph(nodes, edges)
    const nameSauber = name.trim().slice(0, 200)
    const zielGraf: ProcessGraph = { ...graf }
    if (nameSauber) zielGraf.meta = { owner: nameSauber }
    setBusy(true)
    try {
      const r = await api.processUpdateGraph(detail.node.id, workspaceId, detail.node.rev, zielGraf)
      setDetail(r)
      setDirty(false)
      setKonflikt(null)
      nachricht('ok', nameSauber ? 'Owner gespeichert' : 'Owner entfernt')
    } catch (e) {
      const msg = e instanceof Error ? e.message : String(e)
      if (/\b409\b/.test(msg)) setKonflikt(msg)
      else setFehler(msg)
    } finally {
      setBusy(false)
    }
  }, [detail, busy, nodes, edges, workspaceId, nachricht])

  const konfliktNeuLaden = useCallback(async () => {
    if (!detail) return
    setKonflikt(null)
    await oeffneProzess(detail.node.id)
    nachricht('info', 'Prozess neu geladen — lokale Änderungen verworfen')
  }, [detail, oeffneProzess, nachricht])

  const konfliktUeberschreiben = useCallback(async () => {
    if (!detail) return
    try {
      const frisch = await api.processGet(detail.node.id, workspaceId)
      await speichern(frisch.node.rev)
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
      setKonflikt(null)
    }
  }, [detail, workspaceId, speichern])

  // ---------------------------------------------------------- Meta / Delete
  const metaSpeichern = async (felder: {
    name?: string; description?: string; status?: string
  }) => {
    if (!detail || busy) return
    setBusy(true)
    try {
      const node: EamNode = await api.eamNodeUpdate(detail.node.id, workspaceId, {
        rev: detail.node.rev, ...felder,
      })
      setDetail(d => (d ? { ...d, node: { ...d.node, ...node } } : d))
      nachricht('ok', 'Metadaten gespeichert')
      void ladeListe()
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }

  const prozessLoeschen = async (id: string) => {
    if (busy) return
    setBusy(true)
    try {
      await api.processDelete(id, workspaceId)
      setDetail(null)
      setNodes([])
      setEdges([])
      setSelektiert(null)
      nachricht('ok', 'Prozess gelöscht')
      await ladeListe()
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }

  // ---------------------------------------------------------- Canvas-Mutationen
  const onDrop = useCallback((event: React.DragEvent<HTMLDivElement>) => {
    event.preventDefault()
    let typ = event.dataTransfer.getData(PROCESS_NODE_DND_MIME) as ProcessNodeType
    if (!typ) typ = event.dataTransfer.getData('text/plain') as ProcessNodeType
    if (!(typ in NODE_META)) return
    const pos = screenToFlowPosition({ x: event.clientX, y: event.clientY })
    // ID einmalig berechnen — dieselbe in Node + Selektion (Properties-Panel).
    const id = naechsteId(typ, nodes, edges)
    setNodes(ns => [...ns, {
      id,
      type: typ,
      position: { x: Math.round(pos.x - 70), y: Math.round(pos.y - 20) },
      data: { label: '', beschreibung: '', meta: {} },
      // Neuer Node sofort selektiert → Properties-Panel zeigt ihn direkt.
      selected: true,
    }] as Node[])
    setSelektiert({ art: 'node', id })
    setDirty(true)
  }, [screenToFlowPosition, setNodes, edges, nodes])

  const onConnect = useCallback((c: Connection) => {
    if (!c.source || !c.target) return
    const id = `e_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 6)}`
    setEdges(es => [...es, {
      id,
      source: c.source!,
      target: c.target!,
      type: 'smoothstep',
      style: EDGE_STYLE,
      markerEnd: EDGE_MARKER,
      labelStyle: { fill: '#9aa0a6', fontSize: 10, fontWeight: 600 },
      labelBgStyle: { fill: '#1e2128', fillOpacity: 0.85 },
      labelBgPadding: [4, 2] as [number, number],
      labelShowBg: true,
    } satisfies Edge])
    setDirty(true)
  }, [setEdges])

  const onSelectionChange = useCallback(
    (p: { nodes: Node[]; edges: Edge[] }) => {
      if (p.nodes.length > 0) setSelektiert({ art: 'node', id: p.nodes[0]!.id })
      else if (p.edges.length > 0) setSelektiert({ art: 'edge', id: p.edges[0]!.id })
      else setSelektiert(null)
    },
    [],
  )

  // Keyboard-Delete am Node: verbundene Kanten mitchen (keine verwaisten Flows).
  const onNodesDeleteHandler = useCallback((geloeschte: Node[]) => {
    const ids = new Set(geloeschte.map(n => n.id))
    setEdges(es => es.filter(e => !ids.has(e.source) && !ids.has(e.target)))
    setDirty(true)
  }, [setEdges])

  const nodeAendern = useCallback((id: string, felder: {
    label?: string; type?: ProcessNodeType; beschreibung?: string
  }) => {
    setNodes(ns => ns.map(n => {
      if (n.id !== id) return n
      const alt = (n.data ?? {}) as ProzessNodeData
      return {
        ...n,
        ...(felder.type ? { type: felder.type } : {}),
        data: {
          ...alt,
          ...(felder.label !== undefined ? { label: felder.label } : {}),
          ...(felder.beschreibung !== undefined ? { beschreibung: felder.beschreibung } : {}),
        },
      } as Node
    }))
    if (felder.type) {
      setEdges(es => es.map(e => ({ ...e })))  // Kanten neu rendern (Handle-Layout)
    }
    setDirty(true)
  }, [setNodes, setEdges])

  const nodeLoeschen = useCallback((id: string) => {
    setNodes(ns => ns.filter(n => n.id !== id))
    setEdges(es => es.filter(e => e.source !== id && e.target !== id))
    setSelektiert(null)
    setDirty(true)
  }, [setNodes, setEdges])

  const edgeAendern = useCallback((id: string, felder: { label?: string }) => {
    setEdges(es => es.map(e => {
      if (e.id !== id) return e
      const next: Edge = { ...e }
      if (felder.label) next.label = felder.label
      else delete next.label
      return next
    }))
    setDirty(true)
  }, [setEdges])

  const edgeLoeschen = useCallback((id: string) => {
    setEdges(es => es.filter(e => e.id !== id))
    setSelektiert(null)
    setDirty(true)
  }, [setEdges])

  // ---------------------------------------------------------- Panel-Daten
  const selNode = selektiert?.art === 'node'
    ? nodes.find(n => n.id === selektiert.id) : undefined
  const selEdge = selektiert?.art === 'edge'
    ? edges.find(e => e.id === selektiert.id) : undefined
  const selMeta = (selNode ? ((selNode.data as ProzessNodeData).meta ?? {}) : {}) as Record<string, unknown>
  const selLinkedApplication = typeof selMeta.linked_application === 'string'
    ? selMeta.linked_application : null
  const selLinkedItComponent = typeof selMeta.linked_it_component === 'string'
    ? selMeta.linked_it_component : null

  const BTN_TOOLBAR = {
    background: 'rgba(30,33,40,0.9)', border: '1px solid #2a2e35',
    borderRadius: 6, padding: '6px 12px', fontSize: 12, color: '#e8eaed',
    cursor: 'pointer', fontFamily: 'system-ui, sans-serif',
  } as const

  // ---------------------------------------------------------- Render
  return (
    <LinkNamenKontext.Provider value={linkNamen}>
    <div
      data-testid="process-editor"
      style={{
        display: 'flex', flexDirection: 'column', width: '100%',
        // AppShell-Layout: der Shell-Content-Bereich liefert bereits
        // "100vh minus TopNav" — die View füllt ihn komplett aus.
        height: '100%',
        background: '#14161a', color: '#e8eaed',
        fontFamily: 'system-ui, sans-serif',
      }}
    >
      {/* Header-Leiste */}
      <div style={{
        display: 'flex', alignItems: 'center', gap: 10, padding: '10px 18px',
        borderBottom: '1px solid #2a2e35', flexShrink: 0,
      }}>
        <span style={{ fontSize: 16, fontWeight: 700 }}>🔄 Prozesse</span>
        {detail && (
          <span style={{ fontSize: 13, color: '#9aa0a6' }}>
            {detail.node.name} · rev {detail.node.rev} · {nodes.length} Elemente · {edges.length} Flows
            {prozessKanten.length > 0 && ` · 🔗 ${prozessKanten.length} EAM-Kante${prozessKanten.length === 1 ? '' : 'n'}`}
          </span>
        )}
        <span style={{ marginLeft: 'auto', display: 'flex', gap: 6, alignItems: 'center' }}>
          {dirty && <span style={{ fontSize: 11, color: '#fbbf24' }}>● ungespeicherte Änderungen</span>}
          <button
            type="button" data-testid="prozess-speichern" style={{
              ...BTN_TOOLBAR,
              ...(detail ? {} : { opacity: 0.5, cursor: 'not-allowed' }),
            }}
            disabled={!detail || busy}
            onClick={() => { void speichern() }}
          >💾 Speichern</button>
        </span>
      </div>

      <div style={{ display: 'flex', flex: 1, minHeight: 0 }}>
        {/* Prozess-Liste + Palette links */}
        <div style={{
          width: 224, minWidth: 224, borderRight: '1px solid #2a2e35',
          display: 'flex', flexDirection: 'column', overflowY: 'auto',
        }}>
          <div style={{ padding: '10px 10px 6px' }}>
            <button type="button" data-testid="prozess-neu"
              style={{
                width: '100%', background: '#2a3b52', color: '#e8eaed',
                border: '1px solid #3d5175', borderRadius: 6, padding: '8px 10px',
                fontSize: 12.5, cursor: 'pointer', fontFamily: 'system-ui, sans-serif',
              }}
              onClick={() => setDialogOffen(true)}
            >＋ Neuer Prozess</button>
          </div>
          <div style={{ padding: '2px 10px 6px', fontSize: 10, color: '#6b7280', textTransform: 'uppercase', letterSpacing: 0.5 }}>
            Prozesse ({liste.length})
          </div>
          {listeLade && <div style={{ padding: '0 10px', fontSize: 12, color: '#6b7280' }}>Lade…</div>}
          {!listeLade && liste.length === 0 && (
            <div style={{ padding: '0 10px 8px', fontSize: 12, color: '#6b7280' }}>
              Noch keine Prozesse im Workspace.
            </div>
          )}
          {liste.map(p => (
            <div key={p.id} data-testid={`prozess-liste-${p.id}`}
              onClick={() => { if (!busy) void oeffneProzess(p.id) }}
              style={{
                display: 'flex', alignItems: 'center', gap: 6, cursor: 'pointer',
                padding: '7px 10px', fontSize: 12,
                background: detail?.node.id === p.id ? '#23262c' : 'transparent',
                borderLeft: detail?.node.id === p.id ? '2px solid #4c8bf5' : '2px solid transparent',
                color: '#e8eaed',
              }}>
              <span style={{ flex: 1, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                {p.name}
              </span>
              <span style={{ fontSize: 10, color: '#6b7280' }}>
                {p.node_count}◆/{p.edge_count}→
              </span>
            </div>
          ))}
          <ProcessPalette />
        </div>

        {/* Canvas */}
        <div
          data-testid="process-canvas"
          style={{
            flex: 1, minWidth: 0, position: 'relative', background: '#14161a',
          }}
          onDrop={onDrop}
          onDragOver={e => {
            e.preventDefault()
            e.dataTransfer.dropEffect = 'copy'
          }}
        >
          <ReactFlow
            nodes={nodes}
            edges={edges}
            onNodesChange={onNodesChange}
            onEdgesChange={onEdgesChange}
            onNodesDelete={onNodesDeleteHandler}
            nodeTypes={nodeTypes}
            onConnect={onConnect}
            onSelectionChange={onSelectionChange}
            onNodeDragStop={() => setDirty(true)}
            nodesConnectable
            fitView
            minZoom={0.1}
            maxZoom={2.5}
            proOptions={{ hideAttribution: true }}
          >
            <Background color="#2a2e35" gap={18} />
            <Controls />
            <MiniMap
              pannable zoomable
              maskColor="rgba(0,0,0,.55)"
              style={{ background: '#1b1e25', border: '1px solid #2a2e35' }}
              nodeColor={n => {
                const t = n.type as ProcessNodeType | undefined
                return t && NODE_META[t] ? NODE_META[t].farbe : '#6b7280'
              }}
            />
          </ReactFlow>

          {/* Empty-State: leeres Canvas-Hinweis */}
          {detail && nodes.length === 0 && !dialogOffen && (
            <div style={{
              position: 'absolute', top: '50%', left: '50%',
              transform: 'translate(-50%, -50%)', pointerEvents: 'none',
              color: '#6b7280', fontSize: 13, textAlign: 'center',
            }}>
              Leerer Prozess — Elemente aus der Palette links hierher ziehen.
            </div>
          )}
        </div>

        {/* Properties rechts */}
        <div style={{
          width: 300, minWidth: 300, borderLeft: '1px solid #2a2e35', overflowY: 'auto',
        }}>
          <ProcessProperties
            prozess={detail?.node ?? null}
            selektiert={selektiert}
            nodeLabel={selNode ? (String((selNode.data as ProzessNodeData).label ?? '')) : undefined}
            nodeTyp={selNode ? (selNode.type as ProcessNodeType) : undefined}
            nodeBeschreibung={selNode ? (String((selNode.data as ProzessNodeData).beschreibung ?? '')) : undefined}
            edgeLabel={selEdge ? (selEdge.label ? String(selEdge.label) : '') : undefined}
            busy={busy}
            onNodeAendern={nodeAendern}
            onNodeLoeschen={nodeLoeschen}
            onEdgeAendern={edgeAendern}
            onEdgeLoeschen={edgeLoeschen}
            onMetaSpeichern={f => { void metaSpeichern(f) }}
            onProzessLoeschen={id => { void prozessLoeschen(id) }}
            apps={apps}
            itcs={itcs}
            linkedApplication={selLinkedApplication}
            linkedItComponent={selLinkedItComponent}
            onLinkedAendern={(id, felder) => { void linkedAendern(id, felder) }}
            ownerOptionen={ownerOptionen}
            aktuellerOwnerId={ownerId}
            onOwnerSetzen={userId => { void ownerSetzen(userId) }}
            metaOwnerText={detail?.process_graph.meta?.owner ?? ''}
            onMetaOwnerTextSpeichern={name => { void ownerTextSpeichern(name) }}
          />
          </div>
          </div>

      {/* Neuer-Prozess-Dialog */}
      {dialogOffen && (
        <div style={{
          position: 'fixed', inset: 0, zIndex: 1400, background: 'rgba(0,0,0,.55)',
          display: 'flex', alignItems: 'center', justifyContent: 'center',
        }} onClick={() => { if (!busy) setDialogOffen(false) }}>
          <div data-testid="prozess-dialog" style={{
            width: 380, background: '#1b1e25', border: '1px solid #2a2e35',
            borderRadius: 10, padding: 18, boxShadow: '0 12px 40px rgba(0,0,0,.6)',
          }} onClick={e => e.stopPropagation()}>
            <div style={{ fontSize: 14, fontWeight: 700, marginBottom: 12 }}>Neuer Prozess</div>
            <label style={{
              display: 'block', fontSize: 10, color: '#6b7280',
              textTransform: 'uppercase', letterSpacing: 0.5, marginBottom: 4,
            }}>Name</label>
            <input
              autoFocus data-testid="prozess-neu-name" value={dialogName}
              onChange={e => setDialogName(e.target.value)}
              onKeyDown={e => { if (e.key === 'Enter') { void prozessAnlegen() } }}
              style={{
                width: '100%', boxSizing: 'border-box', background: '#14161a',
                color: '#e8eaed', border: '1px solid #2a2e35', borderRadius: 6,
                padding: '8px 10px', fontSize: 13,
              }}
            />
            <label style={{
              display: 'block', fontSize: 10, color: '#6b7280',
              textTransform: 'uppercase', letterSpacing: 0.5, margin: '10px 0 4px',
            }}>Beschreibung (optional)</label>
            <textarea
              data-testid="prozess-neu-beschreibung" value={dialogBeschreibung}
              onChange={e => setDialogBeschreibung(e.target.value)}
              style={{
                width: '100%', boxSizing: 'border-box', minHeight: 64,
                background: '#14161a', color: '#e8eaed', border: '1px solid #2a2e35',
                borderRadius: 6, padding: '8px 10px', fontSize: 12.5,
              }}
            />
            <div style={{ display: 'flex', gap: 8, marginTop: 14, justifyContent: 'flex-end' }}>
              <button type="button" onClick={() => { if (!busy) setDialogOffen(false) }}
                style={BTN_TOOLBAR}>Abbrechen</button>
              <button type="button" data-testid="prozess-neu-erstellen"
                style={{ ...BTN_TOOLBAR, background: '#4c8bf5', color: '#fff', borderColor: '#4c8bf5' }}
                disabled={busy || !dialogName.trim()}
                onClick={() => { void prozessAnlegen() }}
              >Anlegen</button>
            </div>
          </div>
        </div>
      )}

      {/* 409-Konflikt-Dialog (Konzept §4.1) */}
      {konflikt && (
        <div style={{
          position: 'fixed', inset: 0, zIndex: 1450, background: 'rgba(0,0,0,.6)',
          display: 'flex', alignItems: 'center', justifyContent: 'center',
        }}>
          <div data-testid="konflikt-dialog" style={{
            width: 420, background: '#1b1e25', border: '1px solid #5f4433',
            borderRadius: 10, padding: 18,
          }}>
            <div style={{ fontSize: 14, fontWeight: 700, marginBottom: 8 }}>⚠️ Konflikt beim Speichern</div>
            <div style={{ fontSize: 12, color: '#9aa0a6', marginBottom: 14 }}>{konflikt}</div>
            <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end' }}>
              <button type="button" data-testid="konflikt-neu-laden" style={BTN_TOOLBAR}
                onClick={() => { void konfliktNeuLaden() }}>Neu laden</button>
              <button type="button" data-testid="konflikt-ueberschreiben"
                style={{ ...BTN_TOOLBAR, background: '#ef4444', color: '#fff', borderColor: '#ef4444' }}
                onClick={() => { void konfliktUeberschreiben() }}>Überschreiben</button>
            </div>
          </div>
        </div>
      )}

      {/* Toast */}
      {toast && (
        <div data-testid={`toast-${toast.art}`} style={{
          position: 'fixed', bottom: 14, right: 14, zIndex: 1500,
          background: toast.art === 'fehler' ? '#5f1d1d'
            : toast.art === 'ok' ? '#1c3a24' : '#20242b',
          border: `1px solid ${toast.art === 'fehler' ? '#a33'
            : toast.art === 'ok' ? '#22c55e' : '#343941'}`,
          color: '#e8eaed', padding: '8px 14px', borderRadius: 6, fontSize: 12.5,
        }}>{toast.text}</div>
      )}

      {/* Fehler-Banner + Busy-Overlay */}
      {fehler && (
        <div style={{
          position: 'fixed', bottom: 14, left: 14, zIndex: 1500,
          background: '#5f1d1d', color: '#fff', padding: '8px 14px',
          borderRadius: 6, fontSize: 12.5, maxWidth: 480,
        }}>{fehler}</div>
      )}
      {busy && busyText && (
        <div style={{
          position: 'fixed', top: 52, left: '50%', transform: 'translateX(-50%)',
          zIndex: 1500, background: '#20242b', border: '1px solid #343941',
          color: '#e8eaed', padding: '6px 14px', borderRadius: 6, fontSize: 12,
        }}>{busyText}</div>
      )}
    </div>
    </LinkNamenKontext.Provider>
  )
}

/** ReactFlowProvider ist Pflicht für useReactFlow (screenToFlowPosition). */
export default function ProcessEditor(props: Props) {
  return (
    <ReactFlowProvider>
      <ProcessEditorInner {...props} />
    </ReactFlowProvider>
  )
}
