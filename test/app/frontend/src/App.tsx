// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode, type RefObject } from 'react'
import {
  Background, Controls, Handle, MiniMap, Position, ReactFlow,
  useNodesState, useEdgesState, useUpdateNodeInternals, ReactFlowProvider,
  useReactFlow, useViewport,
  type Edge, type Node,
} from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import './styles.css'
import dagre from 'dagre'
import { api, clearAuthToken, istStale, istValidiert, staleGrund, STATUS_FARBE, TYP_HINWEIS, TYP_ICON, authToken, setAuthToken, type AuthUser, type BaumAntwort, type BaumNode, type Objekt, type ProjektChatEintrag, type TemplateAntwort } from './api'
import DetailPanel from './DetailPanel'
import BaumBaum from './BaumBaum'
import LandscapeExplorer from './LandscapeExplorer'
import ProjectDashboard from './ProjectDashboard'
import AiStudioBaum from './AiStudioBaum'
import TopNav, { type TopNavItem } from './TopNav'
import ImportDialog from './ImportDialog'
import KindObjektDialog from './KindObjektDialog'
import LoginDialog from './LoginDialog'
import VerifyView from './VerifyView'
import AcceptInvite from './AcceptInvite'
import TemplateDialog from './TemplateDialog'
import KanbanBoard from './KanbanBoard'
import ProjektChat, { type AktionsStatus, type ToastArt } from './ProjektChat'
import Forum from './Forum'
import More, { MORE_META, MoreNav, type MoreModul } from './More'
import EAAssistant from './EAAssistant'
import EAMContextBar from './EAMContextBar'
import SplitScreenBridge from './SplitScreenBridge'
import Inventory from './Inventory'
import ProjektDemandView from './ProjektDemandView'
import ProcessEditor from './ProcessEditor'
import Reports from './Reports'
import Diagrams from './Diagrams'
import Dashboards from './Dashboards'
import ChatView from './ChatView'
import FullViewPage from './FullViewPage'
import CommandPalette from './CommandPalette'
import ApiKeys from './ApiKeys'
import ComplianceDashboard from './ComplianceDashboard'
// Phase 2 'Secure by Design': Standards-Editor + App-Check + Workspace-Heatmap.
import ComplianceStandardsEditor from './ComplianceStandardsEditor'
import ComplianceCheckApp from './ComplianceCheckApp'
import WorkspaceAudit from './WorkspaceAudit'
import WorkspaceSettings from './WorkspaceSettings'
import WorkspaceMembers from './WorkspaceMembers'  // Phase 3 Feature 5 (Rollen-Delegation)
import BillingPage from './BillingPage'
import { ProfilePage } from './ProfilePage'
import { WorkspaceUserLeiste, aktiveWorkspaceId, WORKSPACE_CHANGED_EVENT } from './UserMenu'
import { CollabClient, collabUserName, setzeAktiveCollab, setzeCollabUserName, type CollabStatus, type PresenceClient } from './collab'

// Ab dieser Breite wird auf das mobile Tab-Layout umgeschaltet (Handy/Tablet hochkant)
// MOBILE_MAX_BREITE und useIsMobile sind nach ./hooks.ts extrahiert (shared util)

// Agentic Actions (§18.5): wie lange ein Highlight im Canvas stehen bleibt.
const HIGHLIGHT_MS = 3000
// Höchstzahl gleichzeitig angezeigter Toasts (ältere fallen raus).
const TOASTS_MAX = 4

// Kartenstapel-Modell (§18.5b): Versatz der Hintergrund-Varianten gegenüber der
// aktiven Variante (Vordergrund) — die Karten liegen wie ein Stapel übereinander.
const VARIANTE_VERSATZ_X = 20
const VARIANTE_VERSATZ_Y = -15

// z-index-Ebenen der Canvas-Karten (React Flow übernimmt node.zIndex als Wrapper-z):
// aktive Varianten und normale Objekte liegen vorne, Hintergrund-Varianten dahinter.
const Z_BASIS = 10
const Z_VARIANTE = 5

/** Rolle einer Karte im Kartenstapel — undefined = kein Varianten-Mitglied. */
type VariantenRolle = 'aktiv' | 'inaktiv'

type MobileTab = 'baum' | 'canvas' | 'detail' | 'kanban'

/** Desktop-View innerhalb eines Projekts (§18.7: Kanban als vierte View). */
type DesktopView = 'split' | 'kanban'

/**
 * Zentrier-Wunsch nach dem nächsten Layout-Update:
 *   art='node' + id → nur diese Karte (Einzel-Toggle ▶/▼ im Canvas)
 *   art='baum'      → ganzer Baum (⊕ Alles / ⊖ Reduzieren)
 * `seq` unterscheidet aufeinanderfolgende Anfragen, damit eine bereits
 * ausgeführte Anfrage bei einem späteren Re-Render nicht erneut feuert.
 */
interface FokusAnfrage {
  art: 'node' | 'baum'
  id?: string
  seq: number
  /**
   * true = die Anfrage darf beim Mount des Canvas feuern. Nötig für Kanban-Objekt-
   * Links: dort wird der Canvas neu gemountet (View-Wechsel), und ohne dieses Flag
   * würde der Mount-Guard die Zentrierung schlucken.
   */
  beimMount?: boolean
}

/** Token-Zahl kompakt formatieren: 850 -> "850", 2500 -> "2.5k", 15400 -> "15k". */
export function formatiereTokens(tokens: number): string {
  if (tokens >= 10000) return `${Math.round(tokens / 1000)}k`
  if (tokens >= 1000) return `${(tokens / 1000).toFixed(1)}k`
  return String(tokens)
}


/**
 * Mobile-Erkennung: beim Mount über window.innerWidth bestimmt und nur noch bei
 * Resize/Rotation aktualisiert — nicht pro Render, damit React Flow beim Wechsel
 * der Panels nicht unnötig neu aufgebaut wird.
 */
import { useIsMobile } from './hooks'
export { useIsMobile }

// Aufgeklappte Zweige (Objekt-IDs) — Struktur-Modell analog VS Code
const ObjektNode = ({ data }: { data: Record<string, unknown> }) => {
  const obj = data.objekt as Objekt
  const farbe = STATUS_FARBE[obj.status] ?? '#888'
  // Varianten-Markierung aus der KI-Verfeinerung (Feature 1)
  const recommended = (obj.data as Record<string, unknown> | undefined)?.recommended
  const begruendung = (obj.data as Record<string, unknown> | undefined)?.begruendung as
    string | undefined
  const istEmpfohlen = recommended === true
  // Kartenstapel (§18.5b): Rolle dieser Karte im Varianten-Stapel —
  // 'aktiv' = Vordergrund, 'inaktiv' = Hintergrund, null = keine Variante.
  const rolle = data.variantenRolle as VariantenRolle | null | undefined
  const istHintergrund = rolle === 'inaktiv'
  const onAddChild = data.onAddChild as ((id: string) => void) | undefined
  const onToggle = data.onToggle as ((id: string) => void) | undefined
  const onDetails = data.onDetails as ((id: string) => void) | undefined
  const istAufgeklappt = data.istAufgeklappt === true
  // Agentic Actions (§18.5): 'highlight' setzt 3 Sekunden lang eine gelbe Border.
  const hervorgehoben = data.hervorgehoben === true
  const hatKinder = (obj.children?.length ?? 0) > 0
  // Token-Schätzung für dieses Objekt + Nachkommen (Backend: GET /api/baum).
  // Der Badge bleibt auf ALLEN Varianten sichtbar (auch im Hintergrund), damit
  // die Vergleichs-Kosten direkt ablesbar sind (§18.5b).
  const tokens = (data.objekt as BaumNode).token_schaetzung ?? 0
  // Kartenstapel (§18.5b): Scale (0.96), grauer 1px-Rahmen, weicher Schatten und
  // der 200ms-Übergang kommen aus .objekt-variante-hintergrund / -vordergrund
  // (styles.css). Inline bleibt nur, was von der Statusfarbe oder dem Zustand
  // abhängt — die aktive Karte trägt weiter den farbigen Status-Rahmen.
  // KEINE Transparenz mehr: alle Karten sind voll deckend.
  // Hervorhebung gewinnt gegen Varianten-Rahmen und Auswahl-Schatten: sie ist
  // eine direkte Antwort der KI und muss sofort erkennbar sein (Inline-Style
  // schlägt die Klassen-Regel, auch auf einer Hintergrund-Karte).
  const rahmen = hervorgehoben
    ? '2px solid #fbbf24'
    : istHintergrund ? undefined : `2px solid ${farbe}`
  const basisSchatten = istHintergrund ? undefined : '0 2px 8px rgba(0,0,0,.4)'
  const klassen = 'objekt-node'
    + (rolle
        ? ` objekt-variante-${rolle === 'aktiv' ? 'vordergrund' : 'hintergrund'}`
        : '')
    + (hervorgehoben ? ' objekt-hervorgehoben' : '')
  return (
    <div
      className={klassen}
      data-hervorgehoben={hervorgehoben ? 'true' : 'false'}
      data-varianten-rolle={rolle ?? 'keine'}
      style={{
        position: 'relative',
        border: rahmen,
        borderRadius: 8,
        background: '#1e2128', color: '#e8eaed',
        padding: '8px 12px', minWidth: 190, maxWidth: 260,
        fontFamily: 'system-ui, sans-serif', cursor: 'pointer',
        // Kartenstapel: volle Deckkraft auf allen Karten (keine Transparenz mehr)
        opacity: 1,
        boxShadow: hervorgehoben
          ? '0 0 0 3px rgba(251,191,36,.35)'
          : data.selected ? '0 0 0 2px #4c8bf5' : basisSchatten,
      }}>
      <Handle type="target" position={Position.Left} style={{ background: farbe, width: 8, height: 8 }} />
      <Handle type="source" position={Position.Right} style={{ background: farbe, width: 8, height: 8 }} />
      <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
        <span>{TYP_ICON[obj.type]}</span>
        <span style={{ fontWeight: 600, fontSize: 13 }}>{obj.title}</span>
      </div>
      <div style={{ display: 'flex', gap: 6, marginTop: 4, alignItems: 'center', flexWrap: 'wrap' }}>
        <span style={{
          fontSize: 10, color: farbe, border: `1px solid ${farbe}`,
          borderRadius: 4, padding: '0 4px',
        }}>{obj.status}</span>
        <span style={{ fontSize: 10, color: '#9aa0a6' }} title={TYP_HINWEIS[obj.type]}>
          {TYP_ICON[obj.type]} {obj.type}
        </span>
        {(obj.children?.length ?? 0) > 0 && (
          <span style={{ fontSize: 10, color: '#9aa0a6' }}>
            ▸ {obj.children.length}
          </span>
        )}
        {/* Token-Badge: geschätzte Verfeinerungs-Kosten für Objekt + Subtree */}
        {tokens > 0 && (
          <span
            className="objekt-token-badge"
            title={`Geschätzt ~${tokens} Tokens für die Verfeinerung dieses Objekts inkl. aller Nachkommen`}
            style={{
              fontSize: 10, color: '#9aa0a6', background: 'rgba(154,160,166,.12)',
              border: '1px solid rgba(154,160,166,.35)', borderRadius: 4,
              padding: '0 4px', whiteSpace: 'nowrap',
            }}
          >🪙 ~{formatiereTokens(tokens)}</span>
        )}
        {istEmpfohlen && (
          <span style={{
            fontSize: 10, color: '#fbbf24', background: 'rgba(251,191,36,.15)',
            border: '1px solid #fbbf24', borderRadius: 4, padding: '0 4px',
          }}>★ Empfohlen</span>
        )}
        {/* Stale-Badge (§18.14.2): abhängige Implementierung veraltet — gleicher
            Look für jeden Grund (ET, Build Standard, Code). */}
        {istStale(obj) && (
          <span
            className="objekt-stale-badge"
            data-testid={`stale-badge-${obj.id}`}
            title={staleGrund(obj) || 'Abhängigkeit geändert — neu generieren'}
            style={{
              fontSize: 10, color: '#fbbf24', background: 'rgba(251,191,36,.15)',
              border: '1px solid #fbbf24', borderRadius: 4, padding: '0 4px',
              whiteSpace: 'nowrap',
            }}
          >⚠️ stale</span>
        )}
        {/* Validation-Loop (§18.14.1): 'validated ✓' auf geprüften Compose-Artefakten. */}
        {istValidiert(obj) && (
          <span
            className="objekt-validated-badge"
            data-testid={`validated-badge-${obj.id}`}
            title="docker-compose.yml syntaktisch validiert (§18.14.1)"
            style={{
              fontSize: 10, color: '#22c55e', background: 'rgba(34,197,94,.15)',
              border: '1px solid #22c55e', borderRadius: 4, padding: '0 4px',
              whiteSpace: 'nowrap',
            }}
          >validated ✓</span>
        )}
      </div>
      {begruendung && (
        <div style={{
          fontSize: 10, color: '#9aa0a6', marginTop: 4, fontStyle: 'italic',
          maxWidth: 230, overflow: 'hidden', textOverflow: 'ellipsis',
          display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical',
        }}>
          {istEmpfohlen ? 'KI-Empfehlung: ' : ''}{begruendung}
        </div>
      )}
      {/* Kartenstapel (§18.5b): auf der AKTIVEN Variante führt ein eigener Button
          direkt in die Details — der erste Klick hat die Karte nur nach vorne
          geholt (Canvas bleibt), dieser zweite Weg öffnet das Detail-Panel.
          Der Look kommt aus .objekt-details-btn (styles.css). */}
      {rolle === 'aktiv' && onDetails && (
        <span
          className="objekt-details-btn"
          title="Details öffnen"
          data-testid={`varianten-details-${obj.id}`}
          onClick={e => { e.stopPropagation(); onDetails(obj.id) }}
        >Details →</span>
      )}
      {/* Aufklapp-/Zuklapp-Button oben rechts — nur bei Objekten mit Kindern */}
      {onToggle && hatKinder && (
        <span
          className="objekt-toggle"
          title={istAufgeklappt ? 'Zuklappen' : 'Aufklappen'}
          data-aufgeklappt={istAufgeklappt ? 'true' : 'false'}
          onClick={e => { e.stopPropagation(); onToggle(obj.id) }}
          style={{
            position: 'absolute', top: -9, right: -9,
            width: 22, height: 22, borderRadius: '50%',
            background: '#2a3b52', border: '1px solid #3d5175', color: '#e8eaed',
            fontSize: 11, display: 'flex', alignItems: 'center',
            justifyContent: 'center', cursor: 'pointer', lineHeight: 1,
          }}
        >{istAufgeklappt ? '▼' : '▶'}</span>
      )}
      {onAddChild && (
        <span
          className="objekt-add-child"
          title="Kind-Objekt hinzufügen"
          onClick={e => { e.stopPropagation(); onAddChild(obj.id) }}
          style={{
            position: 'absolute', bottom: -9, right: -9,
            width: 22, height: 22, borderRadius: '50%',
            background: '#2a3b52', border: '1px solid #3d5175', color: '#e8eaed',
            fontSize: 13, display: 'flex', alignItems: 'center',
            justifyContent: 'center', cursor: 'pointer', lineHeight: 1,
          }}
        >＋</span>
      )}
    </div>
  )
}

const nodeTypes = { objekt: ObjektNode }

/**
 * Kartenstapel-Modell (§18.5b): Variantengruppen bestimmen.
 *
 * Eine Variantengruppe sind Geschwister mit DEMSELBEN Parent, bei denen
 * mindestens eines `data.recommended: false` trägt. Der Schlüssel ist die
 * Eltern-ID — genau die Struktur des `activeVariants`-State.
 *
 * Rückgabe: Map<parentId, BaumNode[]> (nur Gruppen mit ≥ 2 Varianten).
 */
function variantenGruppen(wurzeln: BaumNode[]): Map<string, BaumNode[]> {
  const gruppen = new Map<string, BaumNode[]>()
  const walk = (n: BaumNode) => {
    const kinder = n.children ?? []
    // Varianten = Kinder mit explizitem recommended-Feld; eine Gruppe entsteht
    // nur, wenn mindestens eines davon NICHT empfohlen ist (recommended: false).
    const varianten = kinder.filter(k => {
      const d = (k.data as Record<string, unknown> | undefined)?.recommended
      return d !== undefined
    })
    if (varianten.length >= 2 && varianten.some(k =>
      (k.data as Record<string, unknown>).recommended === false)) {
      gruppen.set(n.id, varianten)
    }
    kinder.forEach(walk)
  }
  wurzeln.forEach(walk)
  return gruppen
}

/**
 * Initiale Belegung des `activeVariants`-State: pro Gruppe die empfohlene
 * Variante, sonst die erste (§18.5b). Bestehende Einträge bleiben erhalten.
 */
function initialeAktiveVarianten(
  wurzeln: BaumNode[], bestehend: Record<string, string>,
): Record<string, string> {
  const next: Record<string, string> = { ...bestehend }
  variantenGruppen(wurzeln).forEach((varianten, parentId) => {
    // Eine bereits gesetzte (und noch existierende) Auswahl nicht überschreiben.
    if (next[parentId] && varianten.some(v => v.id === next[parentId])) return
    const empfohlen = varianten.find(k =>
      (k.data as Record<string, unknown> | undefined)?.recommended === true)
    next[parentId] = (empfohlen ?? varianten[0]).id
  })
  return next
}

/**
 * Kartenstapel-Positionierung (§18.5b): Für jede Variantengruppe liegt die
 * aktive Variante auf der Dagre-Position, alle anderen leicht versetzt
 * (x + 20, y - 15) dahinter. Beim Wechsel tauschen die Karten die Positionen —
 * der Wechsel läuft über den `activeVariants`-State, nicht über den Baum.
 *
 * Liefert je Knoten-ID die Rolle im Stapel ('aktiv' | 'inaktiv'); Knoten ohne
 * Varianten-Rolle tauchen nicht auf.
 */
function variantenRollen(
  gruppen: Map<string, BaumNode[]>,
  aktive: Record<string, string>,
): Map<string, VariantenRolle> {
  const rollen = new Map<string, VariantenRolle>()
  gruppen.forEach((varianten, parentId) => {
    const aktiveId = aktive[parentId]
    const vorne = aktiveId && varianten.some(v => v.id === aktiveId)
      ? aktiveId
      : (varianten.find(k =>
          (k.data as Record<string, unknown> | undefined)?.recommended === true
        ) ?? varianten[0]).id
    varianten.forEach(v => rollen.set(v.id, v.id === vorne ? 'aktiv' : 'inaktiv'))
  })
  return rollen
}

// Dagre-Auto-Layout: Baum-Positionierung ohne manuelle Koordinaten (§9.2).
// Kartenstapel (§18.5b): Hintergrund-Varianten (Rolle 'inaktiv') fließen NICHT
// ins Dagre-Layout ein — sie hängen an der aktiven Variante und werden von dort
// aus um (+20, -15) versetzt. Der Anker bleibt auf der Original-Position.
function layout(
  nodes: Node[], edges: Edge[], rollen: Map<string, VariantenRolle>,
  aktive: Record<string, string>,
): { nodes: Node[]; edges: Edge[] } {
  const g = new dagre.graphlib.Graph()
  g.setGraph({ rankdir: 'LR', nodesep: 40, ranksep: 120 })
  g.setDefaultEdgeLabel(() => ({}))
  const istHintergrund = (id: string) => rollen.get(id) === 'inaktiv'
  nodes.forEach(n => { if (!istHintergrund(n.id)) g.setNode(n.id, { width: 240, height: 70 }) })
  edges.forEach(e => {
    // Kanten zu Hintergrund-Varianten fließen nicht ins Layout ein: sonst
    // bekämen sie eigene Positionen statt am Anker zu hängen.
    if (!istHintergrund(e.target)) g.setEdge(e.source, e.target)
  })
  dagre.layout(g)
  return {
    nodes: nodes.map(n => {
      const pos = g.node(n.id)
      if (pos) return { ...n, position: { x: pos.x - 120, y: pos.y - 35 } }
      // Hintergrund-Variante: Position der AKTIVEN Variante derselben Gruppe
      // (gleicher Parent) plus Versatz — daher "Kartenstapel". Der Anker wird
      // nie ausgefiltert, seine Dagre-Position existiert also immer.
      const parent = (n.data as { objekt?: Objekt }).objekt?.parent ?? null
      const anker = parent ? g.node(aktive[parent] ?? '') : undefined
      return {
        ...n,
        position: anker
          ? { x: anker.x - 120 + VARIANTE_VERSATZ_X, y: anker.y - 35 + VARIANTE_VERSATZ_Y }
          : { x: VARIANTE_VERSATZ_X, y: VARIANTE_VERSATZ_Y },
      }
    }),
    edges,
  }
}

// ------------------------------------------- Freie Positionierung (§Frontend)
/** Layout-Modus des Canvas: 'auto' = Dagre-Layout, 'free' = manuell verschiebbar. */
type LayoutModus = 'auto' | 'free'

/** Gespeicherte Canvas-Position eines Objekts (`data.canvas_pos`). */
type CanvasPos = { x: number; y: number }

// Kartenmaße für die Kollisionsvermeidung — identisch zu den Dagre-Maßen unten.
const KARTE_BREITE = 240
const KARTE_HOEHE = 70
const POS_ABSTAND = 24

/** `data.canvas_pos` eines Objekts lesen (null = nie frei verschoben). */
function canvasPosVon(n: { data?: Record<string, unknown> } | null | undefined): CanvasPos | null {
  const p = n?.data?.canvas_pos
  if (!p || typeof p !== 'object') return null
  const d = p as Record<string, unknown>
  return typeof d.x === 'number' && typeof d.y === 'number' ? { x: d.x, y: d.y } : null
}

/** Trägt irgendein Objekt des Teilbaums eine gespeicherte Canvas-Position? */
function hatCanvasPos(n: BaumNode): boolean {
  if (canvasPosVon(n)) return true
  return (n.children ?? []).some(hatCanvasPos)
}

/**
 * Freie Positionierung (§Frontend): Jede Vordergrund-Karte hängt an ihrer
 * gespeicherten `data.canvas_pos`. Nur Objekte OHNE gespeicherte Position
 * werden automatisch platziert — aus der Dagre-Referenz, aber ohne mit bereits
 * platzierten Karten zu kollidieren (Gitter-Ausweichen). Bestehende, manuell
 * verschobene Karten bleiben dadurch exakt stehen. Hintergrund-Varianten hängen
 * wie im Auto-Modus am Anker ihrer Gruppe (+ Kartenstapel-Versatz).
 */
function layoutFrei(
  nodes: Node[], edges: Edge[], rollen: Map<string, VariantenRolle>,
  aktive: Record<string, string>,
  optimistisch?: Map<string, CanvasPos>,
): { nodes: Node[]; edges: Edge[] } {
  // Dagre-Referenz als Ausgangspunkt für Objekte ohne eigene Position.
  const referenz = layout(nodes, edges, rollen, aktive)
  const refPos = new Map(referenz.nodes.map(n => [n.id, n.position]))

  const positionen = new Map<string, CanvasPos>()
  const belegt: CanvasPos[] = []
  const kollidiert = (p: CanvasPos) =>
    belegt.some(b => Math.abs(b.x - p.x) < KARTE_BREITE + POS_ABSTAND
                  && Math.abs(b.y - p.y) < KARTE_HOEHE + POS_ABSTAND)
  // Gitter-Ausweichen: nach unten/unten-rechts ausweichen, bis ein Platz frei ist.
  const freierPlatz = (start: CanvasPos): CanvasPos => {
    let p = { x: start.x, y: start.y }
    let k = 0
    while (kollidiert(p) && k < 300) {
      k += 1
      const spalte = (k - 1) % 4
      const zeile = Math.floor((k - 1) / 4) + 1
      p = { x: start.x + spalte * (KARTE_BREITE + POS_ABSTAND),
            y: start.y + zeile * (KARTE_HOEHE + POS_ABSTAND) }
    }
    return p
  }
  const istHintergrund = (id: string) => rollen.get(id) === 'inaktiv'
  const objekt = (n: Node) => (n.data as { objekt?: BaumNode }).objekt

  // 1. Vordergrund-Karten: gespeicherte Position gewinnt, sonst Dagre + Ausweichen.
  nodes.forEach(n => {
    if (istHintergrund(n.id)) return
    const gespeichert = optimistisch?.get(n.id) ?? canvasPosVon(objekt(n))
    const p = gespeichert ?? freierPlatz(refPos.get(n.id) ?? { x: 0, y: 0 })
    positionen.set(n.id, p)
    belegt.push(p)
  })
  // 2. Hintergrund-Varianten: am Anker der Gruppe (+ Kartenstapel-Versatz).
  nodes.forEach(n => {
    if (!istHintergrund(n.id)) return
    const parent = objekt(n)?.parent ?? null
    const ankerId = parent ? aktive[parent] : undefined
    const anker = (ankerId ? (positionen.get(ankerId) ?? refPos.get(ankerId)) : undefined)
      ?? refPos.get(n.id) ?? { x: 0, y: 0 }
    positionen.set(n.id, {
      x: anker.x + VARIANTE_VERSATZ_X, y: anker.y + VARIANTE_VERSATZ_Y,
    })
  })
  return {
    nodes: nodes.map(n => ({ ...n, position: positionen.get(n.id) ?? n.position })),
    edges,
  }
}

function flacheNodes(wurzeln: BaumNode[], aufgeklappt: Set<string>): BaumNode[] {
  const out: BaumNode[] = []
  const walk = (n: BaumNode) => {
    out.push(n)
    if (aufgeklappt.has(n.id)) (n.children ?? []).forEach(walk)
  }
  wurzeln.forEach(walk)
  return out
}

/** Rekursiv alle Objekt-IDs des Baums sammeln — Basis für "Alles aufklappen". */
function sammleIds(wurzeln: BaumNode[]): string[] {
  const ids: string[] = []
  const walk = (n: BaumNode) => {
    ids.push(n.id)
    ;(n.children ?? []).forEach(walk)
  }
  wurzeln.forEach(walk)
  return ids
}

/** Alle Objekt-IDs eines Teilbaums (inkl. Wurzel) — Größe eines Projekts. */
function teilbaumIds(wurzel: BaumNode): Set<string> {
  const ids = new Set<string>()
  const walk = (n: BaumNode) => {
    ids.add(n.id)
    ;(n.children ?? []).forEach(walk)
  }
  walk(wurzel)
  return ids
}

/**
 * Pfad von einer Wurzel zu `zielId` (inkl. beider) oder null.
 * Basis für „Objekt aus dem Kanban öffnen": die Vorfahren müssen aufgeklappt
 * werden, sonst ist der Knoten im Canvas unsichtbar (Default: nichts offen).
 */
function pfadIds(wurzeln: BaumNode[], zielId: string): string[] | null {
  const suche = (n: BaumNode, pfad: string[]): string[] | null => {
    const hier = [...pfad, n.id]
    if (n.id === zielId) return hier
    for (const k of n.children ?? []) {
      const treffer = suche(k, hier)
      if (treffer) return treffer
    }
    return null
  }
  for (const w of wurzeln) {
    const treffer = suche(w, [])
    if (treffer) return treffer
  }
  return null
}

type View = 'chat' | 'dashboards' | 'project' | 'forum' | 'bridge' | 'inventory' | 'processes' | 'landscape' | 'reports' | 'diagrams' | 'ipd-projekte' | 'compliance' | 'compliance-standards' | 'compliance-check' | 'workspace-audit' | 'apikeys' | 'workspacesettings' | 'workspacemembers' | 'billing' | 'profile' | 'ai-studio'
  | FullViewRoute | MoreModulView
// Sprint 2.3: Fact Sheet Full View (routePath #/inventory/<type>/<id>)
interface FullViewRoute { art: 'fullview'; nodeId: string }

/**
 * t_b64a9b23: Query-Anteil aus dem Hash extrahieren — Dashboard-Deep-Links
 * wie `#/inventory?type=Application&seal=BROKEN` oder `#/inventory?select=<uuid>`
 * landen als `type=Application&seal=BROKEN` / `select=<uuid>` in Inventory.
 */
function hashQuery(hash: string): string {
  const q = hash.split('?')[1] ?? ''
  return q
}

/** Route-Match: '#/inventory' mit oder ohne Query (keine FullView-Route). */
function istInventoryHash(hash: string): boolean {
  return hash === '#/inventory' || hash.startsWith('#/inventory?')
}

/**
 * Dogfood F1: Herkunft der FullView aus dem Hash VOR dem FullView-Hash
 * ableiten — '#/inventory' → Inventory, '#/landscape' → Landscape, alles
 * andere (z.B. Dashboards) → '' = unklar (Fallback '#/landscape').
 */
function herkunftAusHash(hash: string): 'inventory' | 'landscape' | '' {
  if (istInventoryHash(hash)) return 'inventory'
  if (hash === '#/landscape') return 'landscape'
  return ''
}

/** More-View (Sprint 4.2): das Modul steckt im Hash (#/more/todos). */
interface MoreModulViewTag { art: 'more'; modul: MoreModul }
type MoreModulView = MoreModulViewTag

/** Aktives More-Modul aus dem Hash lesen (null = kein More-Modul aktiv). */
function moreModulAusHash(hash: string): MoreModul | null {
  const m = hash.match(/^#\/more\/([a-z-]+)$/)
  if (!m) return null
  const modul = m[1] as MoreModul
  return Object.prototype.hasOwnProperty.call(MORE_META, modul) ? modul : null
}

// Canvas-Komponente mit eigenem ReactFlow-State. useNodesState/useEdgesState
// sorgen dafür, dass React Flow die Node-Internals (Handle-Bounds) korrekt
// trackt und Kanten rendert. Bei rein useMemo-gebauten nodes/edges-Arrays
// bleiben handleBounds u.U. leer und EdgeWrapper rendert null (keine Kanten).
function Canvas({
  wurzeln, aufgeklappt, auswahl, onNodeClick, onVariantenAktivieren, onAddChild,
  onToggle, fokus, onAllesAufklappen, onAllesReduzieren, hervorgehoben,
  aktiveVarianten, layoutModus, onLayoutModus, onPositionSpeichern,
  optimistischRef, remoteCursors, onCursorMove,
}: {
  wurzeln: BaumNode[]
  aufgeklappt: Set<string>
  auswahl: Objekt | null
  onNodeClick: (id: string) => void
  /** Kartenstapel (§18.5b): Hintergrund-Variante nach vorne holen (Canvas bleibt). */
  onVariantenAktivieren: (parentId: string, objektId: string) => void
  onAddChild: (id: string) => void
  onToggle: (id: string) => void
  /** Zentrier-Wunsch aus App (Einzel-Toggle → Node, Toolbar → ganzer Baum). */
  fokus: FokusAnfrage | null
  onAllesAufklappen: () => void
  onAllesReduzieren: () => void
  /** §18.5 'highlight': diese Objekte bekommen vorübergehend eine gelbe Border. */
  hervorgehoben: Set<string>
  /** Kartenstapel: groupKey (Parent-ID) → objektId der aktiven Variante. */
  aktiveVarianten: Record<string, string>
  /** §Frontend: 'auto' = Dagre, 'free' = manuell verschiebbar (Draggable). */
  layoutModus: LayoutModus
  /** §Frontend: Auto ⇄ Frei umschalten (Toggle in der Canvas-Toolbar). */
  onLayoutModus: (m: LayoutModus) => void
  /** §Frontend: Drag-Ende — Position persistieren (optimistisch + API PUT). */
  onPositionSpeichern: (id: string, pos: CanvasPos) => void
  /** §Frontend: optimistische Positionen, die im geladenen Baum noch fehlen. */
  optimistischRef: { current: Map<string, CanvasPos> }
  /** §19.4: Cursor-Positionen anderer User (user_id → Stand). */
  remoteCursors: Record<string, { name: string; farbe: string; x: number; y: number }>
  /** §19.4: eigene Cursor-Position im Viewport broadcasten (gedrosselt). */
  onCursorMove: (x: number, y: number) => void
}) {
  const [nodes, setNodes, onNodesChange] = useNodesState<Node>([])
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>([])
  const updateNodeInternals = useUpdateNodeInternals()
  const { fitView, screenToFlowPosition } = useReactFlow()
  // §19.4: Viewport für die manuelle Projektion der Remote-Cursor (Flow- →
  // Screen-Koordinaten). useViewport liefert x/y/zoom des inneren Panes und
  // löst bei Pan/Zoom einen Re-Render aus — die Cursor hängen so sauber am
  // Diagramm, ohne dass wir den Transform-String selbst nachbauen müssen.
  const viewport = useViewport()
  // §19.4: Throttle-Timer für Cursor-Updates (max. ~30 msgs/s).
  const cursorLetzterSend = useRef(0)
  // Zuletzt ausgeführte Zentrier-Anfrage: verhindert, dass dieselbe Anfrage bei
  // einem späteren Re-Render (z.B. nur Selektion/Hover geändert) erneut feuert.
  // Beim Mount wird die aktuelle Anfrage als bereits erledigt markiert — sonst
  // würde ein Toggle aus dem (auf Mobile nicht gerenderten) Baum-Tab später
  // nachgeholt und der Canvas beim Öffnen auf einen einzelnen Knoten zoomen.
  // Ausnahme: Anfragen mit beimMount=true (Kanban-Objekt-Link) sollen genau beim
  // Mount feuern — dort ist der Canvas gerade neu aufgebaut worden.
  const verarbeitetRef = useRef<number>(
    (fokus && fokus.beimMount) ? 0 : (fokus?.seq ?? 0))

  useEffect(() => {
    const sichtbar = flacheNodes(wurzeln, aufgeklappt)
    // Kartenstapel (§18.5b): Rollen aus den Variantengruppen + aktivem State.
    // Der State bestimmt Vordergrund/Hintergrund — NICHT das recommended-Feld.
    const gruppen = variantenGruppen(wurzeln)
    const rollen = variantenRollen(gruppen, aktiveVarianten)
    const freshNodes: Node[] = sichtbar.map(n => {
      const rolle = rollen.get(n.id) ?? null
      return {
        id: n.id,
        type: 'objekt',
        position: { x: 0, y: 0 },
        // Kartenstapel: die Hintergrund-Karte liegt hinter der aktiven
        // (niedrigerer z-index). Das Anheben beim Hovern gibt es nicht mehr —
        // ein Klick holt die Karte nach vorne (State-Wechsel).
        // Die Klasse landet am React-Flow-Wrapper.
        zIndex: rolle === 'inaktiv' ? Z_VARIANTE : Z_BASIS,
        className: rolle ? `objekt-variante-wrapper objekt-variante-wrapper-${rolle}` : undefined,
        data: {
          objekt: n,
          selected: auswahl?.id === n.id,
          onAddChild,
          onToggle,
          onDetails: onNodeClick,
          variantenRolle: rolle,
          istAufgeklappt: aufgeklappt.has(n.id),
          hervorgehoben: hervorgehoben.has(n.id),
        },
      }
    })
    const sichtbarIds = new Set(sichtbar.map(n => n.id))
    const freshEdges: Edge[] = []
    sichtbar.forEach(n => {
      (n.children ?? []).forEach(k => {
        // Nur Kanten zu tatsächlich sichtbaren Kindern rendern
        if (!sichtbarIds.has(k.id)) return
        const variante = rollen.get(k.id) === 'inaktiv'
        freshEdges.push({
          id: `baum-${n.id}->${k.id}`, source: n.id, target: k.id,
          type: 'smoothstep',
          animated: k.status === 'entwurf',
          label: variante ? 'Variante' : 'Kind',
          labelStyle: { fill: '#9aa0a6', fontSize: 9, fontWeight: 500 },
          labelBgStyle: { fill: '#1e2128', fillOpacity: 0.8 },
          labelBgPadding: [4, 2] as [number, number],
          labelShowBg: true,
          style: {
            stroke: '#e8eaed',
            strokeWidth: variante ? 2 : 3,
            ...(variante ? { opacity: 0.5 } : {}),
          },
        })
      })
      // Querverweise (Links): gestrichelte graue Kante, nur wenn das Ziel
      // gerade sichtbar ist. Links sind keine Eltern-Kind-Beziehungen.
      // §18.9.3: Links sind Link-Objekte ({ziel_id, typ, beschreibung});
      // Altbestand-Objekte tragen noch reine Ziel-ID-Strings.
      ;(n.links ?? []).forEach(link => {
        const zielId = typeof link === 'string' ? link : link.ziel_id
        if (!zielId || !sichtbarIds.has(zielId) || zielId === n.id) return
        freshEdges.push({
          id: `link-${n.id}->${zielId}`,
          source: n.id, target: zielId,
          type: 'bezier',
          animated: false,
          label: 'Link',
          labelStyle: { fill: '#9aa0a6', fontSize: 9, fontWeight: 500 },
          labelBgStyle: { fill: '#1e2128', fillOpacity: 0.8 },
          labelBgPadding: [4, 2] as [number, number],
          labelShowBg: true,
          style: { stroke: '#6b7280', strokeWidth: 1.5, strokeDasharray: '5 5' },
        })
      })
    })
    // §Frontend: Auto-Modus = Dagre (jeder Render), Frei-Modus = gespeicherte
    // Positionen (nur Neue werden automatisch platziert).
    const laidOut = layoutModus === 'free'
      ? layoutFrei(freshNodes, freshEdges, rollen, aktiveVarianten, optimistischRef.current)
      : layout(freshNodes, freshEdges, rollen, aktiveVarianten)
    setNodes(laidOut.nodes)
    setEdges(laidOut.edges)
    // Einmalig nach dem Re-Rendern die Handle-Bounds messen lassen,
    // damit EdgeWrapper sourceX/targetX berechnen kann.
    const ids = laidOut.nodes.map(n => n.id)
    const raf = requestAnimationFrame(() => {
      ids.forEach(id => updateNodeInternals(id))
    })

    // Zentrieren erst nach dem Layout-Update (50 ms), sonst ist die neue
    // Knoten-Position noch nicht gemessen und fitView rahmt falsch.
    let timer: number | undefined
    const anfrage = fokus && fokus.seq > verarbeitetRef.current ? fokus : null
    if (anfrage) {
      verarbeitetRef.current = anfrage.seq
      timer = window.setTimeout(() => {
        if (anfrage.art === 'node' && anfrage.id
            && freshNodes.some(n => n.id === anfrage.id)) {
          // Einzelner ▶/▼-Toggle: NUR diesen Knoten ins Bild holen
          void fitView({ nodes: [{ id: anfrage.id }], duration: 300, padding: 0.3 })
        } else {
          // ⊕ Alles / ⊖ Reduzieren: ganzer Baum
          void fitView({ duration: 300, padding: 0.2 })
        }
      }, 50)
    }
    return () => {
      cancelAnimationFrame(raf)
      if (timer !== undefined) window.clearTimeout(timer)
    }
  }, [wurzeln, aufgeklappt, auswahl, onAddChild, onToggle, fokus, fitView,
      setNodes, setEdges, updateNodeInternals, hervorgehoben, aktiveVarianten,
      layoutModus])

  // Kartenstapel (§18.5b): Der Klick entscheidet über Vordergrund/Hintergrund.
  // Ein Hovern-Anheben gibt es bewusst nicht — ein setNodes() im Hover-Handler
  // würde die gemessenen Node-Dimensionen verwerfen und eine
  // mouseenter/mouseleave-Schleife auslösen (Z-Index-Flackern). Der Wechsel
  // läuft stattdessen über den `activeVariants`-State und animiert per CSS.
  return (
    <div style={{ position: 'relative', width: '100%', height: '100%' }}>
      {/* Schwebende Toolbar im Canvas: ⊕ Alles / ⊖ Reduzieren */}
      <div style={{
        position: 'absolute', top: 12, left: 12, zIndex: 10,
        display: 'flex', gap: 6,
      }}>
        <button
          type="button"
          className="canvas-toolbar-btn"
          title="Alle Objekte aufklappen"
          onClick={onAllesAufklappen}
          style={BTN_CANVAS_TOOLBAR}
        >⊕ Alles</button>
        <button
          type="button"
          className="canvas-toolbar-btn"
          title="Alles zuklappen — nur die Wurzel sichtbar"
          onClick={onAllesReduzieren}
          style={BTN_CANVAS_TOOLBAR}
        >⊖ Reduzieren</button>
        {/* §Frontend: Auto ⇄ Frei — im Frei-Modus sind die Karten draggable und
            ihre Position wird gespeichert (data.canvas_pos). */}
        <button
          type="button"
          className="canvas-toolbar-btn"
          data-testid="layout-toggle"
          aria-pressed={layoutModus === 'free'}
          title={layoutModus === 'free'
            ? 'Frei: Objekte per Ziehen verschieben (Position wird gespeichert). Klick → Auto-Layout.'
            : 'Auto: automatisches Layout (Dagre). Klick → freies Verschieben.'}
          onClick={() => onLayoutModus(layoutModus === 'free' ? 'auto' : 'free')}
          style={{
            ...BTN_CANVAS_TOOLBAR,
            borderColor: layoutModus === 'free' ? '#4c8bf5' : '#2a2e35',
            color: layoutModus === 'free' ? '#4c8bf5' : '#e8eaed',
            fontWeight: layoutModus === 'free' ? 700 : 400,
          }}
        >🔀 {layoutModus === 'free' ? 'Frei' : 'Auto'}</button>
      </div>
      <ReactFlow
        nodes={nodes}
        edges={edges}
        // §Frontend: React-Flow-Mutations-Handler verdrahten — sonst würde das
        // interne Node-Dragging (Position) verworfen und die Karte spränge
        // zurück. Die Layout-Effekte setzen das Array; hier laufen die Updates.
        onNodesChange={onNodesChange}
        onEdgesChange={onEdgesChange}
        nodeTypes={nodeTypes}
        onNodeClick={(_, node) => {
          const obj = (node.data as { objekt?: Objekt }).objekt
          const rolle = (node.data as { variantenRolle?: VariantenRolle | null })
            .variantenRolle
          // Klick auf die HINTERGRUND-Variante: nach vorne holen, Canvas bleibt
          // (kein Detail-Panel). Klick auf die VORDERGRUND-Variante (oder ein
          // Objekt ohne Varianten-Rolle): Details öffnen.
          if (rolle === 'inaktiv' && obj?.parent) {
            onVariantenAktivieren(obj.parent, node.id)
          } else {
            onNodeClick(node.id)
          }
        }}
        // §19.4: eigene Cursor-Position broadcasten (in Flow-Koordinaten
        // umgerechnet, damit andere Viewports sie korrekt mappen können).
        onPointerMove={e => {
          const jetzt = Date.now()
          if (jetzt - cursorLetzterSend.current < 33) return
          cursorLetzterSend.current = jetzt
          const p = screenToFlowPosition({ x: e.clientX, y: e.clientY })
          onCursorMove(p.x, p.y)
        }}
        fitView
        minZoom={0.2}
        // Touch: Pinch-to-Zoom und Ein-Finger-Pan sind nativ aktiv
        zoomOnPinch
        panOnDrag
        // §Frontend: nur im Frei-Modus verschiebbar. Das Drag-Ende speichert die
        // Position optimistisch im State und persistiert sie per API PUT.
        nodesDraggable={layoutModus === 'free'}
        onNodeDragStop={(_, node) => {
          // nodesDraggable ist nur im Frei-Modus true — hier ist der Modus frei.
          onPositionSpeichern(node.id, { x: node.position.x, y: node.position.y })
        }}
        proOptions={{ hideAttribution: true }}
      >
        <Background color="#2a2e35" gap={18} />
        <Controls />
        <MiniMap
          nodeColor={n => {
            const obj = (n.data as { objekt?: Objekt }).objekt
            return obj ? STATUS_FARBE[obj.status] : '#888'
          }}
          maskColor="rgba(0,0,0,.55)"
        />
        {/* §19.4: Remote-Cursor anderer User — farbiger Punkt mit Name-Label,
            manuell aus Flow-Koordinaten in Screen-Koordinaten projiziert
            (x * zoom + viewport.x). Hängt damit am Diagramm und folgt Pan/Zoom
            exakt, ohne dass wir den Transform-String nachbauen. */}
        {Object.entries(remoteCursors).map(([uid, c]) => {
          const sx = c.x * viewport.zoom + viewport.x
          const sy = c.y * viewport.zoom + viewport.y
          return (
            <div
              key={uid}
              data-testid={`remote-cursor-${uid}`}
              style={{
                position: 'absolute',
                left: sx, top: sy,
                pointerEvents: 'none',
                zIndex: 100,
              }}
            >
              <div
                style={{
                  width: 12, height: 12, borderRadius: '50% 50% 50% 0',
                  background: c.farbe, transform: 'rotate(-45deg)',
                  border: '2px solid rgba(255,255,255,.85)',
                  boxShadow: '0 1px 4px rgba(0,0,0,.4)',
                }}
              />
              <div style={{
                marginTop: 4, marginLeft: 6,
                background: c.farbe, color: '#fff',
                fontSize: 10, fontWeight: 700,
                padding: '1px 6px', borderRadius: 4,
                fontFamily: 'system-ui, sans-serif',
                whiteSpace: 'nowrap',
              }}>{c.name}</div>
            </div>
          )
        })}
      </ReactFlow>
    </div>
  )
}

const BTN_ZURUECK: React.CSSProperties = {
  background: '#23262c', color: '#e8eaed', border: '1px solid #2a2e35',
  borderRadius: 6, padding: '5px 10px', fontSize: 12, cursor: 'pointer',
}

// Schwebende Canvas-Toolbar (über dem React Flow): halbtransparent mit Blur,
// damit sie über Knoten/Kanten liegt, aber nicht vom Diagramm ablenkt.
const BTN_CANVAS_TOOLBAR: React.CSSProperties = {
  background: 'rgba(30,33,40,0.85)', border: '1px solid #2a2e35',
  borderRadius: 6, padding: '6px 10px', fontSize: 12, color: '#e8eaed',
  cursor: 'pointer', backdropFilter: 'blur(4px)',
  fontFamily: 'system-ui, sans-serif',
}

// Baum-Toolbar ("⊕ Alles" / "⊖ Reduzieren") — gleicher Look wie "← Zurück",
// nur flach (transparent) mit Hover-Hintergrund.
const BTN_TOOLBAR: React.CSSProperties = {
  background: 'transparent', border: 'none', color: '#4c8bf5',
  fontSize: 13, padding: '4px 8px', borderRadius: 4, cursor: 'pointer',
  fontFamily: 'system-ui, sans-serif',
}

function ToolbarButton({ onClick, title, children }: {
  onClick: () => void
  title: string
  children: React.ReactNode
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      title={title}
      style={BTN_TOOLBAR}
      onMouseEnter={e => { e.currentTarget.style.background = '#23262c' }}
      onMouseLeave={e => { e.currentTarget.style.background = 'transparent' }}
    >{children}</button>
  )
}

// ----------------------------------------------------- Kollaboration (§ 13)

/** Konsistente Farbe pro User-Name (Hash → HSL). */
function userFarbe(name: string): string {
  let h = 0
  for (let i = 0; i < name.length; i++) h = (h * 31 + name.charCodeAt(i)) >>> 0
  return `hsl(${h % 360}, 65%, 55%)`
}

/** Initialen eines User-Namens (max. 2 Buchstaben). */
function initialen(name: string): string {
  const teile = name.trim().split(/\s+/).filter(Boolean)
  if (teile.length === 0) return '?'
  if (teile.length === 1) return teile[0].slice(0, 2).toUpperCase()
  return (teile[0][0] + teile[teile.length - 1][0]).toUpperCase()
}

/**
 * Präsenz-Badges oben rechts im Header: runde Avatare mit Initialen,
 * Farbe je User (§19.4: vom Server). Bei 0 Clients wird nichts gerendert.
 */
function PresenceBadges({ users, eigener, status }: {
  users: PresenceClient[]
  eigener: string | null
  status: CollabStatus
}) {
  if (status === 'getrennt' && users.length === 0) return null
  const statusLabel =
    status === 'verbunden' ? ''
    : status === 'verbinde' ? ' · verbinde…'
    : status === 'offline' ? ' · offline'
    : ''
  return (
    <span
      className="presence-badges"
      data-testid="presence-badges"
      title={`Kollaboration${statusLabel}`}
      style={{ display: 'inline-flex', alignItems: 'center', gap: 4, marginLeft: 8 }}
    >
      {users.map(u => (
        <span
          key={u.user_id}
          title={u.name === eigener ? `${u.name} (du)` : u.name}
          style={{
            width: 22, height: 22, borderRadius: '50%',
            background: u.farbe, color: '#fff',
            fontSize: 10, fontWeight: 700,
            display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
            border: u.name === eigener ? '2px solid #4c8bf5' : '1px solid rgba(255,255,255,.25)',
            fontFamily: 'system-ui, sans-serif',
          }}
        >{initialen(u.name)}</span>
      ))}
      {statusLabel && (
        <span style={{ fontSize: 10, color: '#9aa0a6', marginLeft: 2 }}>{statusLabel.trim()}</span>
      )}
    </span>
  )
}

/**
 * §19.4 Locking-Anzeige: "Julian bearbeitet K03_S05" — kleiner Badge neben
 * den Presence-Avataren, wenn ein ANDERER User gerade etwas selektiert hat.
 */
function LockingAnzeige({ selection, eigeneId }: {
  selection: Record<string, { name: string; node_id: string | null }>
  eigeneId: string | null
}) {
  const andere = Object.entries(selection)
    .filter(([uid, s]) => uid !== eigeneId && s.node_id)
  if (andere.length === 0) return null
  const [, erste] = andere[0]
  return (
    <span
      data-testid="locking-anzeige"
      title={andere.map(([, s]) => `${s.name} bearbeitet ${s.node_id}`).join('\n')}
      style={{
        fontSize: 10, color: '#fbbf24', background: 'rgba(251,191,36,.12)',
        border: '1px solid #fbbf24', borderRadius: 4, padding: '1px 6px',
        marginLeft: 6, fontFamily: 'system-ui, sans-serif',
        whiteSpace: 'nowrap',
      }}
    >✏️ {erste.name}{andere.length > 1 ? ` +${andere.length - 1}` : ''}: {erste.node_id}</span>
  )
}

/** Mobile Tab-Bar (fixe Leiste unten): Baum / Canvas / Detail / Kanban. */
function MobileTabs({ aktiv, setzen }: {
  aktiv: MobileTab
  setzen: (t: MobileTab) => void
}) {
  const tabs: { id: MobileTab; icon: string; label: string }[] = [
    { id: 'baum', icon: '🌳', label: 'Baum' },
    { id: 'canvas', icon: '🗺️', label: 'Canvas' },
    { id: 'detail', icon: '📄', label: 'Detail' },
    { id: 'kanban', icon: '🗂', label: 'Kanban' },
  ]
  return (
    <nav className="mobile-tabs">
      {tabs.map(t => (
        <button
          key={t.id}
          type="button"
          data-testid={`mobile-tab-${t.id}`}
          onClick={() => setzen(t.id)}
          aria-current={aktiv === t.id}
          className={`mobile-tab-btn${aktiv === t.id ? ' active' : ''}`}
        >
          <span className="icon">{t.icon}</span>
          <span>{t.label}</span>
        </button>
      ))}
    </nav>
  )
}

// ------------------------------------------------ Silent Auth (v010 16.6.2a)
const SILENT_AUTH_TS_KEY = 'aistudio_silent_auth_ts'
const SILENT_AUTH_COOLDOWN_MS = 30_000

/** Startet einmalig die OIDC Silent Authentication (prompt=none) per
 *  Top-Level-Redirect. Liefert true, wenn der Redirect ausgeloest wurde.
 *  Loop-Schutz: (a) Marker `sso=none` im Query (Rueckkehr vom IDM ohne
 *  Session) -> Marker entfernen, KEIN weiterer Redirect; (b) Zeitstempel in
 *  sessionStorage -> innerhalb 30 s kein zweiter Versuch (z. B. wenn Cookies
 *  geblockt sind und der Callback sonst endlos zurueckspringt). */
function silentAuthStarten(): boolean {
  try {
    const url = new URL(window.location.href)
    const pfad = url.pathname
    if (pfad.startsWith('/verify') || pfad.startsWith('/auth/invite')) return false
    if (url.searchParams.get('sso') === 'none') {
      url.searchParams.delete('sso')
      window.history.replaceState({}, '', url.pathname + url.search + url.hash)
      return false
    }
    const letzter = Number(window.sessionStorage.getItem(SILENT_AUTH_TS_KEY) || '0')
    if (letzter && Date.now() - letzter < SILENT_AUTH_COOLDOWN_MS) return false
    window.sessionStorage.setItem(SILENT_AUTH_TS_KEY, String(Date.now()))
    const returnTo = url.pathname + url.search + url.hash
    window.location.replace(
      '/api/auth/login?prompt=none&return_to=' + encodeURIComponent(returnTo))
    return true
  } catch {
    return false // z. B. sessionStorage gesperrt → Formular statt Redirect
  }
}

export default function App() {
  // ---------------------------------------------------------- Auth (§19.2)
  // user === null → nicht eingeloggt → LoginDialog statt Canvas/Dashboard.
  // authChecking === true → initiales /api/auth/me läuft noch (Token vorhanden).
  const [user, setUser] = useState<AuthUser | null>(null)
  // Immer true starten: Boot-Check (BFF → Silent Auth) laeuft vor dem ersten
  // Render des Formulars (kein Login-Flackern, kein Formular vor dem Redirect).
  const [authChecking, setAuthChecking] = useState<boolean>(true)

  // Beim Start: gespeichertes Token prüfen (GET /api/auth/me). Gültig → user
  // setzen, ungültig/fehlend → SSO via julyve_user Cookie versuchen.
  useEffect(() => {
    let aktiv = true
    void (async () => {
      // Konzept v010 16.6.2a (Token-Regel OIDC-Modus): ZUERST die OIDC-BFF-
      // Session pruefen (aistudio_session-Cookie, httpOnly) — im OIDC-Modus
      // gibt es KEIN Bearer-Token mehr an das Frontend, die Session lebt
      // serverseitig und stirbt mit dem IDM-Back-Channel-Logout (lokale
      // Session <= IDM-Session).
      let eingeloggt = false
      try {
        const bff = await api.authBffMe()
        if (bff.user) {
          if (aktiv) setUser(bff.user)
          eingeloggt = true
        }
      } catch { /* keine BFF-Session → Dual-Stack / Silent Auth */ }
      if (!eingeloggt && authToken()) {
        // Legacy-Dual-Stack (Konzept 16.7.3 Schritt 2): Bearer aus localStorage
        // (Direktlogins via /api/auth/login, idm_token-Uebergabe). Ungueltig ->
        // aufraeumen, dann weiter zu Silent Auth.
        try {
          const me = await api.authMe()
          if (aktiv) setUser(me.user)
          eingeloggt = true
        } catch {
          if (aktiv) clearAuthToken()
        }
      }
      if (!eingeloggt) {
        // Kein BFF-Cookie → OIDC Silent Authentication (Konzept v010 16.6.2a):
        // einmaliger Top-Level-Redirect mit prompt=none. Hat der Browser eine
        // IDM-Master-Session (idm_sso), kommt er mit aistudio_session auf den
        // aktuellen Pfad zurueck; sonst mit ?sso=none (-> lokales Formular).
        if (aktiv && silentAuthStarten()) return // Seite wird verlassen
        // Silent Auth nicht (mehr) moeglich → SSO via julyve_user Cookie
        // versuchen (Legacy-Fallback)
        try {
          const sso = await api.authSso()
          if (aktiv && sso.token) {
            setAuthToken(sso.token)
            setUser(sso.user)
          }
        } catch {
          // SSO fehlgeschlagen → LoginDialog wird angezeigt
          if (aktiv) setUser(null)
        }
      }
      if (aktiv) setAuthChecking(false)
    })()
    return () => { aktiv = false }
  }, [])

  // Collab-Modul mit dem eingeloggten Namen füttern (ersetzt den alten
  // localStorage-Prompt in collab.ts).
  useEffect(() => { setzeCollabUserName(user?.name ?? null) }, [user])

  // Workspace-Wechsel (Task 3.4): WorkspaceUserLeiste feuert
  // 'ki-workspace-changed' → vollständiger Kontext-Reload (Konzept §2.4:
  // kein localStorage-Konflikt zwischen Tabs — der Wechsel resetet die
  // geladenen Daten sichtbar statt still im falschen Mandanten zu arbeiten).
  useEffect(() => {
    const onWsChange = () => { window.location.reload() }
    window.addEventListener(WORKSPACE_CHANGED_EVENT, onWsChange)
    return () => window.removeEventListener(WORKSPACE_CHANGED_EVENT, onWsChange)
  }, [])

  // 401-Interceptor in api.ts feuert dieses Event → User rauswerfen.
  useEffect(() => {
    const onUnauthorized = () => setUser(null)
    window.addEventListener('ki-auth-unauthorized', onUnauthorized)
    return () => window.removeEventListener('ki-auth-unauthorized', onUnauthorized)
  }, [])

  const logout = useCallback(() => {
    clearAuthToken()
    setUser(null)
    // Konzept v009 Kapitel 16 (Single Logout): terminiert die Studio-BFF-
    // Session UND leitet zum IDM-End-Session-Endpoint — dort wird die
    // Master-Session beendet und der Back-Channel-Logout an Website/Wiki
    // dispatched. Der Browser landet nach der IDM-Redirect-Kette wieder
    // hier (post_logout_redirect_uri /) und sieht dann den LoginDialog.
    try {
      window.location.href = '/api/auth/logout'
      return
    } catch { /* egal */ }
    try {
      if (/(?:^|;\s*)julyve_user=/.test(document.cookie)) {
        fetch('https://julyve.de/logout', { mode: 'no-cors', credentials: 'include' })
          .catch(() => { /* egal */ })
      }
    } catch { /* egal */ }
  }, [])

  const [baum, setBaum] = useState<BaumAntwort | null>(null)
  const [view, setView] = useState<View>(() => {
    if (typeof window === 'undefined') return 'chat'
    const hash = window.location.hash
    if (hash === '#forum') return 'forum'
    if (istInventoryHash(hash)) return 'inventory'
    if (hash === '#/projekte') return 'ipd-projekte'
    if (hash === '#/chat') return 'chat'
    if (hash === '#/processes') return 'processes'
    if (hash === '#/landscape') return 'landscape'
    if (hash === '#/reports' || /^#\/reports\/[a-z-]+$/.test(hash)) return 'reports'
    if (hash === '#/diagrams') return 'diagrams'
    if (hash === '#/settings/api-keys') return 'apikeys'
    if (hash === '#/settings/profile') return 'profile'
    if (hash === '#/settings/workspace') return 'workspacesettings'
    if (hash === '#/workspace-members') return 'workspacemembers'
    if (hash === '#/settings/billing') return 'billing'
    if (hash === '#/dashboards') return 'dashboards'
    if (hash === '#/compliance') return 'compliance'
    // Phase 2 'Secure by Design': drei neue Compliance-Menuepunkte.
    if (hash === '#/compliance-standards') return 'compliance-standards'
    if (hash === '#/compliance-check') return 'compliance-check'
    if (hash === '#/workspace-audit') return 'workspace-audit'
    if (hash === '' || hash === '#') return 'chat'
    if (hash === '#/ai-studio') {
      // AI Studio: eigenständige View — useEffect öffnet letztes Projekt falls vorhanden
      return 'ai-studio'
    }
    const projectMatch = hash.match(/^#\/project\/([\w-]+)$/)
    if (projectMatch) return 'project'
    const bridgeMatch = hash.match(/^#\/bridge\/(.+)$/)
    if (bridgeMatch) return 'bridge'
    const moreModul = moreModulAusHash(hash)
    if (moreModul) return { art: 'more', modul: moreModul }
    // v008 §2.1: Standard-Startseite ist der Sidecar-Chat (statt Dashboard)
    return 'chat'
  })
  const [projektId, setProjektId] = useState<string | null>(null)
  const [aufgeklappt, setAufgeklappt] = useState<Set<string>>(new Set())
  const [auswahl, setAuswahl] = useState<Objekt | null>(null)
  const [fehler, setFehler] = useState('')
  const [kindDialogParent, setKindDialogParent] = useState<string | null>(null)
  // v010 §2.6: Ansichts-Modus des AI-Studio-Projekt-Einstiegs
  // ('liste' = ProjectDashboard-Kacheln, 'baum' = AiStudioBaum-Explorer).
  const [studioAnsicht, setStudioAnsicht] = useState<'liste' | 'baum'>(() =>
    window.localStorage.getItem('ai-studio-view-mode') === 'baum' ? 'baum' : 'liste')
  // Template-Dialog (§17.5): gesetzt = Dialog offen für dieses Ziel-Objekt.
  const [templateDialogZiel, setTemplateDialogZiel] = useState<string | null>(null)
  const isMobile = useIsMobile()

  // --- Einheitliche Navigation für alle Views (v008: 5 Haupt-Items) ---
  // App-Shell (Scroll-Fix): der Content-Bereich des Shells scrollt statt des
  // Body. Bei jedem Nav-Klick springt der Content zurück nach oben.
  const appShellContentRef = useRef<HTMLDivElement | null>(null)
  const navZu = (item: TopNavItem) => {
    if (item === 'more') window.location.hash = '#/more/todos'
    else if (item === 'ai-studio') {
      // Nav-Klick soll die Projektliste zeigen, nicht das letzte Projekt
      // auto-öffnen (nur beim initialen Page-Load passiert das).
      zurueckZurListe.current = true
      window.location.hash = '#/ai-studio'
    }
    else if (item === 'chat') window.location.hash = '#/chat'
    else if (item === 'ipd-projekte') window.location.hash = '#/projekte'
    else window.location.hash = `#/${item}`
    appShellContentRef.current?.scrollTo({ top: 0 })
  }
  const globalTopNav = (aktiv: TopNavItem, workspaceId?: string) => (
    <div style={{ display: 'flex', alignItems: 'stretch', flexShrink: 0, width: '100%' }}>
      <TopNav aktiv={aktiv} onNavigate={navZu} workspaceId={workspaceId} isMobile={isMobile} />
      <WorkspaceUserLeiste user={user} />
    </div>
  )
  // Scroll-to-Top bei JEDEM View-Wechsel — auch aus der Command-Palette,
  // Deep-Links (#/reports/<id>) oder zurueckZumDashboard.
  useEffect(() => {
    appShellContentRef.current?.scrollTo({ top: 0 })
  }, [view])
  // Mobile: es wird immer nur EIN Panel gerendert — React Flow kann in einem
  // per CSS versteckten Container keine Dimensionen messen (schwarzer Screen).
  const [mobilTab, setMobilTab] = useState<MobileTab>('canvas')
  // Desktop-View im Projekt: 'split' = Baum|Canvas|Detail, 'kanban' = Board + Chat.
  const [desktopView, setDesktopView] = useState<DesktopView>('split')
  // Kanban: Anzahl Tasks (Kontext-Anzeige im Projekt-Chat) und ein Reload-
  // Signal, damit vom Chat angelegte Tasks sofort im Board erscheinen.
  const [anzahlTasks, setAnzahlTasks] = useState(0)
  const [kanbanReload, setKanbanReload] = useState(0)
  // Agentic Actions (§18.5): hervorgehobene Objekte (Highlight läuft ab) und
  // Toast-Meldungen zu ausgeführten Aktionen (leben hier, damit sie einen
  // View-Wechsel wie "navigate → Arbeit" überleben).
  const [hervorgehoben, setHervorgehoben] = useState<Set<string>>(new Set())
  const [toasts, setToasts] = useState<{ id: number; text: string; art: ToastArt }[]>([])
  const toastSeq = useRef(0)
  const highlightTimer = useRef<number | undefined>(undefined)
  // Verhindert, dass der AI-Studio-Auto-Open das letzte Projekt wieder lädt,
  // wenn der User "Zurück" geklickt hat (→ Projektliste zeigen, nicht Projekt).
  const zurueckZurListe = useRef(false)
  // Projekt-Chat-Verlauf + Aktions-Status liegen bewusst HIER: eine
  // 'navigate'-Aktion wechselt die View, der Chat wird dabei neu gemountet und
  // würde seinen Verlauf samt Ausführungs-Badges sonst verlieren (§18.5).
  const [chatVerlauf, setChatVerlauf] = useState<ProjektChatEintrag[]>([])
  // Dogfood F1: Herkunft der FullView (dynamischer Zurück-Link). Der Ref wird
  // im hashchange-Handler / vom Command-Palette-Klick gesetzt, BEVOR die View
  // auf 'fullview' wechselt — das Render liest ihn passend zum Wechsel.
  const fvHerkunftRef = useRef<'inventory' | 'landscape' | 'search' | ''>('landscape')
  // Merker: der letzte Route-Wechsel zur FullView kam aus der Command Palette
  // (Global Search) — dann gewinnt 'search' über die Hash-Ableitung.
  const fvPaletteKlickRef = useRef(false)
  const [chatAktionsStatus, setChatAktionsStatus] =
    useState<Record<string, AktionsStatus>>({})
  // Kartenstapel (§18.5b): pro Variantengruppe (Schlüssel = Parent-ID) die
  // Objekt-ID der AKTIVEN (Vordergrund-)Variante. Initial gefüllt aus dem Baum
  // (recommended → aktiv, sonst erste Variante); die Belegung wird beim
  // Baum-Laden gemerged, damit ein manueller Wechsel erhalten bleibt.
  const [aktiveVarianten, setAktiveVarianten] = useState<Record<string, string>>({})
  // Import-Dialog (§18.9.1): Datei-Upload für Reverse Engineering.
  const [importDialog, setImportDialog] = useState(false)
  // §Frontend: Canvas-Layout-Modus. Default 'auto' (Dagre); trägt das Projekt
  // gespeicherte canvas_pos-Werte, schaltet das Laden automatisch auf 'free'.
  const [layoutModus, setLayoutModus] = useState<LayoutModus>('auto')

  // EA & AI Assistant (Sprint 4.2): globaler Drawer (Alt+A / Header-Icon).
  const [assistantOffen, setAssistantOffen] = useState(false)
  const assistantToggle = useCallback(() => setAssistantOffen(o => !o), [])

  // Kollaboration (§ 13 + §19.4): WS-Client, Status, Presence, Remote-Cursor,
  // Selection (Locking-Anzeige).
  const collabRef = useRef<CollabClient | null>(null)
  const [collabStatus, setCollabStatus] = useState<CollabStatus>('getrennt')
  const [collabUsers, setCollabUsers] = useState<PresenceClient[]>([])
  // §19.4: Remote-Cursor und Selection anderer User. user_id → letzter Stand.
  const [remoteCursors, setRemoteCursors] = useState<
    Record<string, { name: string; farbe: string; x: number; y: number }>>({})
  const [remoteSelection, setRemoteSelection] = useState<
    Record<string, { name: string; farbe: string; node_id: string | null }>>({})

  // Optimistische, noch nicht per API bestätigte Positionen (Drag-Ende). Sie
  // überlagern den geladenen Baum, bis dieser die neuen Werte enthält — sonst
  // würde der nächste laden() die gerade gezogene Karte zurückspringen lassen.
  const positionsRef = useRef<Map<string, CanvasPos>>(new Map())
  // Merker: aktuelle Projekt-ID ohne Effect-Rebind (für Drag-Ende-Persistenz).
  const projektIdRef = useRef<string | null>(null)
  // Zuletzt ausgewertetes Projekt — bestimmt, wann der Modus neu bestimmt wird.
  const letztesLayoutProjektRef = useRef<string | null>(null)

  const laden = useCallback(async () => {
    try {
      const wsId = window.localStorage.getItem('ki-dev-active-workspace') || undefined
      const b = await api.baum(wsId)
      setBaum(b)
      setFehler('')
      // Kartenstapel: Default-Belegung aus dem frischen Baum ergänzen.
      setAktiveVarianten(prev => initialeAktiveVarianten(b.wurzeln, prev))
      return b
    } catch (e) {
      setFehler(`Backend nicht erreichbar: ${e instanceof Error ? e.message : e}`)
      return null
    }
  }, [])
  useEffect(() => { void laden() }, [laden])

  // Baum-Filterung im Frontend: das Backend liefert alle Wurzeln (GET /api/baum),
  // die Project-View zeigt nur die Wurzel des geöffneten Projekts samt Kindern.
  const projektWurzeln = useMemo<BaumNode[]>(() => {
    if (!baum || !projektId) return []
    return baum.wurzeln.filter(w => w.id === projektId)
  }, [baum, projektId])

  const projekt: BaumNode | null = projektWurzeln[0] ?? null

  // §Frontend: Projekt-ID im Ref spiegeln (Effect ohne Rebind-Abhängigkeit).
  useEffect(() => { projektIdRef.current = projektId }, [projektId])

  // Kollaboration (§ 13 + §19.4): beim Projekt-Öffnen CollabClient aufbauen,
  // beim Verlassen/Wechseln trennen. onOp wendet die Server-Op nicht destruktiv
  // selbst an — statt dessen genügt ein Baum-Reload (der Server hat längst
  // persistiert). Das ist additiv, REST bleibt die Quelle der Wahrheit.
  // Eigene Ops kommen vom Server nicht zurück (exclude=ws im Backend).
  useEffect(() => {
    if (!projektId) {
      setzeAktiveCollab(null)
      setCollabUsers([])
      setCollabStatus('getrennt')
      setRemoteCursors({})
      setRemoteSelection({})
      return
    }
    const client = new CollabClient()
    collabRef.current = client
    setzeAktiveCollab(client)

    const unsubStatus = client.onStatus(s => setCollabStatus(s))
    const unsubSync = client.onSync(() => {
      // Initialer Sync: Baum aus dem Server-Stand aufbauen (Late-Joiner).
      void laden()
    })
    const unsubOp = client.onOp(() => {
      // Fremde Op eingegangen (eigene werden serverseitig ausgefiltert):
      // Baum neu laden, dann Rendern + Selektion bleiben konsistent.
      void laden()
    })
    const unsubPresence = client.onPresence(p => {
      setCollabUsers(p.clients)
      // §19.4: User, die gegangen sind, aus Cursor/Selection wegräumen
      if (p.action === 'leave' && p.user_id) {
        setRemoteCursors(prev => {
          if (!prev[p.user_id]) return prev
          const n = { ...prev }
          delete n[p.user_id]
          return n
        })
        setRemoteSelection(prev => {
          if (!prev[p.user_id]) return prev
          const n = { ...prev }
          delete n[p.user_id]
          return n
        })
      }
    })
    const unsubCursor = client.onCursor(c => {
      setRemoteCursors(prev => ({
        ...prev,
        [c.user_id]: { name: c.user, farbe: c.farbe, x: c.x, y: c.y },
      }))
    })
    const unsubSelection = client.onSelection(s => {
      setRemoteSelection(prev => ({
        ...prev,
        [s.user_id]: { name: s.user, farbe: s.farbe, node_id: s.node_id },
      }))
    })

    client.connect(projektId, collabUserName())

    return () => {
      unsubStatus(); unsubSync(); unsubOp(); unsubPresence()
      unsubCursor(); unsubSelection()
      client.disconnect()
      if (collabRef.current === client) collabRef.current = null
      setzeAktiveCollab(null)
      setCollabUsers([])
      setCollabStatus('getrennt')
      setRemoteCursors({})
      setRemoteSelection({})
    }
    // laden ist stabil (useCallback mit []) — kein Rebind nötig.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projektId])

  // §19.4: eigene Selektion an andere Clients broadcasten (Locking-Anzeige).
  useEffect(() => {
    const c = collabRef.current
    if (!c) return
    c.sendSelection(auswahl?.id ?? null)
  }, [auswahl])

  // §Frontend: Beim (Neu-)Laden eines Projekts den Modus automatisch bestimmen:
  // trägt mindestens ein Objekt eine gespeicherte canvas_pos → 'free', sonst
  // 'auto'. Die Bestimmung läuft NUR bei einem Projekt-Wechsel bzw. beim ersten
  // Laden — ein manueller Toggle bleibt dadurch erhalten; ein Re-Load desselben
  // Projekts überschreibt den Modus nicht.
  useEffect(() => {
    if (!projekt) return
    if (letztesLayoutProjektRef.current === projekt.id) return
    letztesLayoutProjektRef.current = projekt.id
    const hatPos = hatCanvasPos(projekt)
    setLayoutModus(hatPos ? 'free' : 'auto')
    if (!hatPos) positionsRef.current.clear()
  }, [projekt])

  // §Frontend: Drag-Ende — Position optimistisch merken und per API persistieren
  // (PUT/PATCH /api/objekte/{id} mit gemergtem data-Block; canvas_pos ist im
  // Backend ein Metadaten-Schlüssel und löst keine Stale-Propagation aus).
  const positionSpeichern = useCallback((id: string, pos: CanvasPos) => {
    // Canvas aktualisiert seine Nodes selbst (React Flow); hier nur die
    // Optimistik-Map für spätere Re-Layouts + die Persistenz.
    positionsRef.current.set(id, pos)
    const pid = projektIdRef.current
    if (!pid) return
    void (async () => {
      try {
        const obj = await api.objekt(id)
        const data = { ...(obj.data ?? {}), canvas_pos: pos }
        await api.update(id, { data })
        // Erfolg: den optimistischen Wert BEWUSST behalten. Der geladene Baum
        // im Speicher trägt noch die alte Position (kein Reload nach dem PUT) —
        // würde der Eintrag entfernt, spränge die Karte beim nächsten Layout
        // (z.B. Modus-Wechsel) auf den veralteten Wert zurück.
      } catch (e) {
        // Fehlgeschlagene Persistenz: Optimistik verwerfen → Karte zeigt wieder
        // die zuletzt bestätigte Position; der Fehler wird sichtbar gemeldet.
        const cur = positionsRef.current.get(id)
        if (cur && cur.x === pos.x && cur.y === pos.y) positionsRef.current.delete(id)
        setFehler(e instanceof Error ? e.message : String(e))
      }
    })()
  }, [])

  // Beim Öffnen eines Projekts wird bewusst NICHTS aufgeklappt: sichtbar ist
  // im Baum und Canvas nur das Wurzel-Objekt (die Idee). Der User klappt per ▶
  // individuell auf oder nutzt "⊕ Alles" in der Baum-Toolbar.

  const toggle = (id: string) => {
    setAufgeklappt(prev => {
      const next = new Set(prev)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }

  // Zentrier-Wunsch für den Canvas. Der Canvas führt ihn erst nach dem
  // Dagre-Layout aus: Einzel-Toggle rahmt nur die geklickte Karte, die
  // Toolbar-Buttons ("⊕ Alles"/"⊖ Reduzieren") immer den gesamten Baum.
  // seq als monotoner Zähler (nicht Date.now()) — zwei Klicks in derselben
  // Millisekunde dürfen nicht verschluckt werden.
  const [canvasFokus, setCanvasFokus] = useState<FokusAnfrage | null>(null)
  const fokusSeq = useRef(0)

  const toggleMitFokus = useCallback((id: string) => {
    fokusSeq.current += 1
    setCanvasFokus({ art: 'node', id, seq: fokusSeq.current })
    toggle(id)
  }, [])

  const allesAufklappen = useCallback(() => {
    fokusSeq.current += 1
    setCanvasFokus({ art: 'baum', seq: fokusSeq.current })
    setAufgeklappt(new Set(sammleIds(projektWurzeln)))
  }, [projektWurzeln])

  const allesReduzieren = useCallback(() => {
    fokusSeq.current += 1
    setCanvasFokus({ art: 'baum', seq: fokusSeq.current })
    setAufgeklappt(new Set())
  }, [])

  const objektWaehlen = useCallback(async (id: string) => {
    try {
      setAuswahl(await api.objekt(id))
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
    }
  }, [])

  // Auswahl aus Baum/Canvas/Linkliste: auf Mobile automatisch in den Detail-Tab
  // (Auto-Switch „Objekt antippen → Detail"); auf Desktop ohne Wirkung.
  const waehlenMitTab = useCallback((id: string) => {
    setMobilTab('detail')
    void objektWaehlen(id)
  }, [objektWaehlen])

  // Kartenstapel (§18.5b): Klick auf eine HINTERGRUND-Variante holt sie nach
  // vorne (Vordergrund/Wurzeln bleiben) — es wird KEIN Detail-Panel geöffnet.
  // Der Wechsel läuft rein über den State; die Positionen tauschen implizit,
  // weil die Hintergrund-Karte immer am aktiven Anker hängt (siehe layout()).
  const variantenAktivieren = useCallback(
    (parentId: string, objektId: string) => {
      setAktiveVarianten(prev =>
        prev[parentId] === objektId ? prev : { ...prev, [parentId]: objektId })
    }, [])

  // Kanban → Canvas (§18.7): Klick auf den Objekt-Link eines Tasks wechselt
  // zurück in die Canvas-View UND selektiert das Objekt. Zusätzlich werden die
  // Vorfahren aufgeklappt und der Canvas auf den Knoten zentriert — sonst bleibt
  // der Knoten unsichtbar, weil beim Projekt-Öffnen standardmäßig nichts
  // aufgeklappt ist.
  const objektAusKanbanOeffnen = useCallback((id: string) => {
    setDesktopView('split')
    // Mobile: NICHT auf 'canvas' schalten — sonst wechselt der Tab weg vom
    // Board, bevor der User den Wechsel sieht. Ausgewählt wird trotzdem, der
    // Detail-Tab zeigt das Objekt dann beim nächsten Antippen.
    const pfad = pfadIds(projektWurzeln, id)
    if (pfad) {
      // Alle Vorfahren öffnen, das Ziel selbst NICHT (sein eigener Zustand bleibt)
      setAufgeklappt(prev => new Set([...prev, ...pfad.slice(0, -1)]))
    }
    fokusSeq.current += 1
    setCanvasFokus({ art: 'node', id, seq: fokusSeq.current, beimMount: true })
    void objektWaehlen(id)
  }, [objektWaehlen, projektWurzeln])

  // Projekt-Chat → Kanban: neuer Task angelegt, Board neu laden.
  const taskAusChatErstellt = useCallback(() => {
    setKanbanReload(n => n + 1)
  }, [])

  // ------------------------------------------------- Agentic Actions (§18.5)
  /** Toast einblenden und nach 4 Sekunden selbst wieder entfernen. */
  const toastZeigen = useCallback((text: string, art: ToastArt = 'info') => {
    toastSeq.current += 1
    const id = toastSeq.current
    setToasts(t => [...t, { id, text, art }].slice(-TOASTS_MAX))
    window.setTimeout(() => setToasts(t => t.filter(x => x.id !== id)), 4000)
  }, [])

  /**
   * 'highlight': gelbe Border für 3 Sekunden. Ein neues Highlight ersetzt das
   * laufende — sonst müssten mehrere Timer verwaltet werden.
   */
  const objekteHervorheben = useCallback((ids: string[]) => {
    if (highlightTimer.current !== undefined) window.clearTimeout(highlightTimer.current)
    setHervorgehoben(new Set(ids))
    highlightTimer.current = window.setTimeout(
      () => setHervorgehoben(new Set()), HIGHLIGHT_MS)
  }, [])

  /**
   * 'navigate': Canvas auf das Objekt zentrieren. Analog zum Kanban-Objekt-Link
   * werden die Vorfahren aufgeklappt (der Knoten ist sonst unsichtbar) und die
   * Arbeit-View aktiviert — ein Klick auf „Ausführen“ muss sichtbar etwas tun.
   */
  const zuObjektNavigieren = useCallback((id: string) => {
    setDesktopView('split')
    setMobilTab('canvas')
    const pfad = pfadIds(projektWurzeln, id)
    if (pfad) setAufgeklappt(prev => new Set([...prev, ...pfad.slice(0, -1)]))
    fokusSeq.current += 1
    setCanvasFokus({ art: 'node', id, seq: fokusSeq.current, beimMount: true })
    void objektWaehlen(id)
  }, [objektWaehlen, projektWurzeln])

  /** 'expand': Objekt und alle Vorfahren aufklappen (sonst bliebe es verborgen). */
  const objektAufklappen = useCallback((id: string) => {
    const pfad = pfadIds(projektWurzeln, id)
    setAufgeklappt(prev => new Set([...prev, ...(pfad ?? [id])]))
  }, [projektWurzeln])

  /** 'collapse': dieses Objekt zuklappen (Zweig darunter verschwindet). */
  const objektZuklappen = useCallback((id: string) => {
    setAufgeklappt(prev => {
      const next = new Set(prev)
      next.delete(id)
      return next
    })
  }, [])

  /**
   * 'create_child': Baum neu laden und das neue Objekt auswählen. Vorher werden
   * die Vorfahren aufgeklappt, damit der Knoten im Canvas auch sichtbar ist.
   */
  const kindAusChatErstellt = useCallback(async (objekt: Objekt) => {
    const pfad = pfadIds(projektWurzeln, objekt.id)
    const b = await laden()
    if (pfad) setAufgeklappt(prev => new Set([...prev, ...pfad.slice(0, -1)]))
    if (b && pfad) {
      fokusSeq.current += 1
      setCanvasFokus({ art: 'node', id: objekt.id, seq: fokusSeq.current })
    }
    await objektWaehlen(objekt.id)
  }, [laden, objektWaehlen, projektWurzeln])

  const projektOeffnen = useCallback(async (id: string) => {
    setAuswahl(null)
    setProjektId(id)
    setView('project')
    setAufgeklappt(new Set())   // Default: nur die Wurzel, nichts aufgeklappt
    setMobilTab('canvas')   // Auto-Switch: Projekt öffnen → Canvas-Tab aktiv
    setDesktopView('split')
    setAnzahlTasks(0)
    // Hash setzen für Browser-Zurück-Navigation
    window.location.hash = `#/project/${id}`
    // Zuletzt aktives Projekt speichern (für AI Studio Button)
    try { localStorage.setItem('ki-dev-last-project', id) } catch { /* ignore */ }
    await objektWaehlen(id)
  }, [objektWaehlen])

  const zurueckZumDashboard = useCallback(() => {
    // Schrittweise Zurück: wenn ein Objekt ausgewählt ist, zuerst nur
    // die Auswahl aufheben (→ Projektbaum bleibt sichtbar). Erst beim
    // zweiten Zurück-Klick geht es zur Projektliste.
    if (auswahl) {
      setAuswahl(null)
      return
    }
    // Kein Objekt ausgewählt → zurück zur Projektliste (ai-studio).
    // Ref wird NACH dem Hash-Wechsel gesetzt (nicht davor), damit er
    // beim hashchange-Event noch true ist. Der setTimeout resettet ihn
    // erst im übernächsten Tick.
    // Ref VOR allem anderen setzen, damit er garantiert true ist,
    // wenn der hashchange-Handler feuert.
    zurueckZurListe.current = true
    setView('ai-studio')
    setProjektId(null)
    setAuswahl(null)
    setDesktopView('split')
    setBridgeEamObjekt(null)
    // Hash setzen (triggert hashchange-Event asynchron)
    if (window.location.hash !== '#/ai-studio') {
      window.location.hash = '#/ai-studio'
    }
    // Ref erst NACH allen Handlern resetten. setTimeout(50) stellt sicher,
    // dass sowohl der hashchange-Event (Macrotask) als auch React's
    // Effect-Re-Registration (die den initial-Load-Handler erneut feuert)
    // abgeschlossen sind, bevor der Ref zurückgesetzt wird.
    setTimeout(() => { zurueckZurListe.current = false }, 50)
  }, [auswahl])

  const zumForum = useCallback(() => {
    setView('forum')
    setProjektId(null)
    setAuswahl(null)
    window.location.hash = '#forum'
  }, [])

  // Hash-Routing: #forum, #/dashboards (Sprint 2.2), #/more/<modul> (Sprint 4.2)
  // + #/inventory (Sprint 2.1) + #/project/<id> (v006: Browser-Zurück im Projekt)
  useEffect(() => {
    const hash = window.location.hash
    if (hash === '#forum') {
      setView('forum')
      setProjektId(null)
      setAuswahl(null)
    } else if (hash === '#/chat') {
      // v008 §2.3: Sidecar-Chat-Hauptansicht
      setView('chat')
      setProjektId(null)
      setAuswahl(null)
    } else if (hash === '#/projekte') {
      // B1-Fix: IPD-Projektdemand — Branch im Initial-Router UND im
      // hashchange-Handler, sonst wechselt der TopNav-Klick die View nicht
      // (nur Deep-Reload heilte die Ansicht).
      setView('ipd-projekte')
      setProjektId(null)
      setAuswahl(null)
    } else if (hash === '#/dashboards') {
      setView('dashboards')
      setProjektId(null)
      setAuswahl(null)
    } else if (hash === '#/compliance') {
      // Phase 1 'Secure by Design': Compliance-Dashboard
      setView('compliance')
      setProjektId(null)
      setAuswahl(null)
    } else if (hash === '#/compliance-standards') {
      // Phase 2: 3-Tier-Editor (Legal Floor / Preset / Bausteine)
      setView('compliance-standards')
      setProjektId(null)
      setAuswahl(null)
    } else if (hash === '#/compliance-check') {
      // Phase 2: Compliance-Check pro App (nicht-blockierend)
      setView('compliance-check')
      setProjektId(null)
      setAuswahl(null)
    } else if (hash === '#/workspace-audit') {
      // Phase 2: Workspace-Audit Heatmap
      setView('workspace-audit')
      setProjektId(null)
      setAuswahl(null)
    } else if (hash === '' || hash === '#') {
      // v008: leerer Hash → Chat (Standard-Startseite)
      setView('chat')
      setProjektId(null)
      setAuswahl(null)
    } else if (istInventoryHash(hash)) {
      setView('inventory')
      setProjektId(null)
      setAuswahl(null)
    } else if (hash === '#/processes') {
      setView('processes')
      setProjektId(null)
      setAuswahl(null)
    } else if (hash === '#/landscape') {
      setView('landscape')
      setProjektId(null)
      setAuswahl(null)
    } else if (hash === '#/reports' || /^#\/reports\/[a-z-]+$/.test(hash)) {
      setView('reports')
      setProjektId(null)
      setAuswahl(null)
    } else if (hash === '#/diagrams') {
      setView('diagrams')
      setProjektId(null)
      setAuswahl(null)
    } else if (hash === '#/settings/api-keys') {
      setView('apikeys')
      setProjektId(null)
      setAuswahl(null)
    } else if (hash === '#/settings/profile') {
      setView('profile')
      setProjektId(null)
      setAuswahl(null)
    } else if (hash === '#/settings/workspace') {
      setView('workspacesettings')
      setProjektId(null)
      setAuswahl(null)
    } else if (hash === '#/workspace-members') {
      // Phase 3 Feature 5: Rollen-Delegation (optional, ab 2 Member)
      setView('workspacemembers')
      setProjektId(null)
      setAuswahl(null)
    } else if (hash === '#/settings/billing') {
      setView('billing')
      setProjektId(null)
      setAuswahl(null)
    } else if (hash === '#/ai-studio') {
      // AI Studio: zuletzt aktives Projekt öffnen, sonst Projekt-Auswahl
      // WICHTIG: zurueckZurListe prüfen — sonst öffnet der initiale Handler
      // (der bei projektId-Dep-Change erneut feuert) das Projekt wieder.
      if (zurueckZurListe.current) {
        // Ref NICHT hier resetten — queueMicrotask macht das nach allen Handlern.
        setView('ai-studio')
        setProjektId(null)
        setAuswahl(null)
      } else {
        try {
          const lastProject = localStorage.getItem('ki-dev-last-project')
          if (lastProject && lastProject !== projektId) {
            void projektOeffnen(lastProject)
          } else {
            // Kein letztes Projekt oder schon in diesem Projekt: Auswahl anzeigen
            // WICHTIG: projektId NICHT auf null setzen wenn lastProject === projektId,
            // sonst re-triggered der useEffect und öffnet das Projekt wieder.
            setView('ai-studio')
            setAuswahl(null)
          }
        } catch { /* ignore */ }
      }
    } else if (/^#\/project\/([\w-]+)$/.test(hash)) {
      // Projekt-View: Projekt-ID aus Hash extrahieren, aber nur wenn wir
      // nicht schon in diesem Projekt sind (vermeidet Reload-Schleife).
      // B7-Fix: [\w-]+ erlaubt auch Legacy-Objekt-IDs wie 'idee-437416',
      // die nicht reine Hex-UUIDs sind (dann landete der Deep-Link im Chat).
      const pid = hash.match(/^#\/project\/([\w-]+)$/)?.[1]
      if (pid && pid !== projektId) {
        void projektOeffnen(pid)
      }
    } else if (/^#\/inventory\/[^/]+\/[0-9a-f-]+$/.test(hash)) {
      const parts = hash.slice(1).split('/')
      setView({ art: 'fullview', nodeId: parts[3] })
      setProjektId(null)
      setAuswahl(null)
    } else {
      const modul = moreModulAusHash(hash)
      if (modul) {
        setView({ art: 'more', modul })
        setProjektId(null)
        setAuswahl(null)
      }
    }
    const onHashChange = (ev: HashChangeEvent) => {
      const h = window.location.hash
      if (h === '#forum') {
        setView('forum')
        setProjektId(null)
        setAuswahl(null)
      } else if (h === '#/chat') {
        setView('chat')
        setProjektId(null)
        setAuswahl(null)
      } else if (h === '#/projekte') {
        // B1-Fix: IPD-Projektdemand per Hash wechseln (TopNav-Klick).
        setView('ipd-projekte')
        setProjektId(null)
        setAuswahl(null)
      } else if (h === '#/dashboards') {
        setView('dashboards')
        setProjektId(null)
        setAuswahl(null)
      } else if (h === '#/compliance') {
        // Phase 1 'Secure by Design': Compliance-Dashboard
        setView('compliance')
        setProjektId(null)
        setAuswahl(null)
      } else if (h === '#/compliance-standards') {
        // Phase 2: 3-Tier-Editor
        setView('compliance-standards')
        setProjektId(null)
        setAuswahl(null)
      } else if (h === '#/compliance-check') {
        // Phase 2: Compliance-Check pro App
        setView('compliance-check')
        setProjektId(null)
        setAuswahl(null)
      } else if (h === '#/workspace-audit') {
        // Phase 2: Workspace-Audit Heatmap
        setView('workspace-audit')
        setProjektId(null)
        setAuswahl(null)
      } else if (h === '' || h === '#') {
        // v008: Startseite ohne Hash → Chat
        setView('chat')
        setProjektId(null)
        setAuswahl(null)
      } else if (istInventoryHash(h)) {
        setView('inventory')
        setProjektId(null)
        setAuswahl(null)
      } else if (h === '#/processes') {
        setView('processes')
        setProjektId(null)
        setAuswahl(null)
      } else if (h === '#/landscape') {
        setView('landscape')
        setProjektId(null)
        setAuswahl(null)
      } else if (h === '#/reports' || /^#\/reports\/[a-z-]+$/.test(h)) {
        setView('reports')
        setProjektId(null)
        setAuswahl(null)
      } else if (h === '#/diagrams') {
        setView('diagrams')
        setProjektId(null)
        setAuswahl(null)
      } else if (h === '#/settings/api-keys') {
        setView('apikeys')
        setProjektId(null)
        setAuswahl(null)
      } else if (h === '#/settings/profile') {
        setView('profile')
        setProjektId(null)
        setAuswahl(null)
      } else if (h === '#/settings/workspace') {
        setView('workspacesettings')
        setProjektId(null)
        setAuswahl(null)
      } else if (h === '#/workspace-members') {
        // Phase 3 Feature 5: Rollen-Delegation (optional, ab 2 Member)
        setView('workspacemembers')
        setProjektId(null)
        setAuswahl(null)
      } else if (h === '#/settings/billing') {
        setView('billing')
        setProjektId(null)
        setAuswahl(null)
      } else if (h === '#/ai-studio') {
        try {
          const lastProject = localStorage.getItem('ki-dev-last-project')
          if (zurueckZurListe.current) {
            // User hat "Zurück" geklickt → Projektliste zeigen, nicht Auto-Open
            // Ref NICHT hier resetten — der initiale Handler (der beim selben
            // Hash-Wechsel durch Effect-Re-Registration feuert) muss ihn auch
            // sehen. Reset erfolgt via queueMicrotask nach allen Handlern.
            setView('ai-studio')
            setProjektId(null)
            setAuswahl(null)
          } else if (lastProject && lastProject !== projektId) {
            void projektOeffnen(lastProject)
          } else {
            // Kein letztes Projekt oder schon in diesem Projekt: Auswahl anzeigen
            // WICHTIG: projektId NICHT auf null setzen wenn lastProject === projektId
            setView('ai-studio')
            setAuswahl(null)
          }
        } catch { /* ignore */ }
      } else if (/^#\/project\/([\w-]+)$/.test(h)) {
        // B7-Fix: [\w-]+ erlaubt auch Legacy-Objekt-IDs wie 'idee-437416'.
        const pid = h.match(/^#\/project\/([\w-]+)$/)?.[1]
        if (pid && pid !== projektId) {
          void projektOeffnen(pid)
        }
      } else if (/^#\/inventory\/[^/]+\/[0-9a-f-]+$/.test(h)) {
        // Dogfood F1: Herkunft für den dynamischen FullView-Zurück-Link.
        // Palette-Klick (Global Search) hat die Herkunft schon gesetzt; sonst
        // wird sie aus dem Hash ZUVOR abgeleitet. FullView→FullView (Wechsel
        // zwischen Fact Sheets) behält die bisherige Herkunft.
        if (fvPaletteKlickRef.current) {
          fvPaletteKlickRef.current = false
        } else {
          const altHash = (() => {
            try { return new URL(ev.oldURL).hash } catch { return '' }
          })()
          if (!/^#\/inventory\/[^/]+\//.test(altHash)) {
            fvHerkunftRef.current = herkunftAusHash(altHash)
          }
        }
        const parts = h.slice(1).split('/')
        setView({ art: 'fullview', nodeId: parts[3] })
        setProjektId(null)
        setAuswahl(null)
      } else {
        const bridgeMatchH = h.match(/^#\/bridge\/(.+)$/)
        if (bridgeMatchH) {
          void zurBridgeOeffnen(bridgeMatchH[1])
        } else {
          const m = moreModulAusHash(h)
          if (m) {
            setView({ art: 'more', modul: m })
            setProjektId(null)
            setAuswahl(null)
          }
        }
      }
    }
    window.addEventListener('hashchange', onHashChange)
    return () => window.removeEventListener('hashchange', onHashChange)
  }, [projektId, projektOeffnen])

  // AI Studio: beim initialen Load mit #/ai-studio-Hash, öffne das zuletzt
  // aktive Projekt. Der hashchange-useEffect oben macht dasselbe bei
  // nachträglichem Hash-Wechsel — aber beim initialen Load feuert hashchange
  // nicht, deshalb dieser separate useEffect.
  // WICHTIG: Keine projektId-Dependency! Sonst feuert dieser Effect neu,
  // wenn zurueckZumDashboard projektId auf null setzt — und dann lädt er
  // (mit bereits zurückgesetztem Ref) das letzte Projekt wieder.
  useEffect(() => {
    if (window.location.hash === '#/ai-studio') {
      // Auto-Open nur, wenn der User NICHT gerade "Zurück" geklickt hat.
      // Das Ref-Flag wird von zurueckZumDashboard gesetzt und nach
      // setTimeout(0) (NACH dem hashchange-Event) resettet.
      if (!zurueckZurListe.current) {
        try {
          const lastProject = localStorage.getItem('ki-dev-last-project')
          if (lastProject) {
            void projektOeffnen(lastProject)
          } else {
            setView('ai-studio')
          }
        } catch { /* ignore */ }
      } else {
        // Zurück-Klick: Projektliste zeigen
        setView('ai-studio')
      }
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // Alt+A (Sprint 4.2): EA & AI Assistant Drawer togglen — global, funktioniert
  // in allen Views (Dashboard, Projekt, Forum, More). Nicht in Textfeldern —
  // Alt+A sonst beim Cursor-Ziehen störend.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!e.altKey || e.ctrlKey || e.metaKey) return
      const key = (e.key || '').toLowerCase()
      if (key !== 'a') return
      const ziel = e.target as HTMLElement | null
      const tag = ziel?.tagName?.toLowerCase() ?? ''
      if (tag === 'input' || tag === 'textarea' || ziel?.isContentEditable) {
        // Alt+A im Projekt-Chat würde einen Buchstaben einfügen — Drawer nur bei
        // nicht-Textkontext togglen.
        return
      }
      e.preventDefault()
      setAssistantOffen(o => !o)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  // Ctrl+Shift+K (Sprint 2.2): Command Palette GLOBAL — funktioniert in allen
  // Views (Dashboards, Inventory, Reports, Diagrams, More, Studio). Die Palette
  // selbst rendert als fixed Overlay über allem.
  const [paletteOffen, setPaletteOffen] = useState(false)
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.ctrlKey && e.shiftKey && !e.altKey && (e.key === 'K' || e.key === 'k')) {
        e.preventDefault()
        setPaletteOffen(o => !o)
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])
  // 'open-command-palette'-Event (z.B. aus Inventory-Header-Button) — Palette oeffnen.
  useEffect(() => {
    const onOpenEvent = () => setPaletteOffen(true)
    window.addEventListener('open-command-palette', onOpenEvent)
    return () => window.removeEventListener('open-command-palette', onOpenEvent)
  }, [])
  // Dogfood F1: 'ki-fullview-herkunft'-Event (GlobalSearchBar) — der nächste
  // FullView-Route-Wechsel kommt aus der Global Search ('← Zurück' + History).
  useEffect(() => {
    const onHerkunft = (e: Event) => {
      const detail = (e as CustomEvent).detail as string | undefined
      if (detail === 'search') {
        fvPaletteKlickRef.current = true
        fvHerkunftRef.current = 'search'
      }
    }
    window.addEventListener('ki-fullview-herkunft', onHerkunft)
    return () => window.removeEventListener('ki-fullview-herkunft', onHerkunft)
  }, [])
  // Nach dem Anlegen: Baum neu laden, dann Projekt öffnen — sonst fehlt der
  // neue Root noch in baum.wurzeln und die Project-View findet keine Wurzel.
  const projektErstellt = useCallback(async (objekt: Objekt) => {
    await laden()
    await projektOeffnen(objekt.id)
  }, [laden, projektOeffnen])

  const afterMutation = useCallback(async (fokus?: string) => {
    const b = await laden()
    if (fokus) {
      // Pfad zum neuen Objekt aufklappen
      setAufgeklappt(prev => new Set([...prev, fokus]))
      setMobilTab('detail')
      await objektWaehlen(fokus)
    }
    // Wurzel des offenen Projekts könnte durch Mutation/Delete weggefallen sein
    if (projektId && b && !b.wurzeln.some(w => w.id === projektId)) {
      zurueckZumDashboard()
    }
  }, [laden, projektId, objektWaehlen, zurueckZumDashboard])

  // "+" auf einem Objekt (Canvas/DetailPanel): Dialog zum Anlegen eines Kindes
  const onAddChild = useCallback((id: string) => {
    setKindDialogParent(id)
  }, [])

  const kindErstellt = useCallback(async (objekt: Objekt) => {
    setKindDialogParent(null)
    await afterMutation(objekt.id)
  }, [afterMutation])

  // Template-Dialog (§17.5): Ziel-Objekt, unter dem der Baum entsteht.
  const onTemplateWaehlen = useCallback((id: string) => {
    setTemplateDialogZiel(id)
  }, [])

  // Template angewendet: Baum neu laden, Vorfahren aufklappen und den neuen
  // Teilbaum sichtbar machen. `afterMutation` klappt nur das Ziel selbst auf —
  // die Template-Objekte sind aber KINDER der Idee, ohne deren Aufklappen
  // bliebe der Canvas unverändert (§17.5).
  const templateAngewendet = useCallback(async (antwort: TemplateAntwort) => {
    setTemplateDialogZiel(null)
    const erstes = antwort.erzeugt[0]
    if (!erstes) {
      toastZeigen(`Template „${antwort.template_name}“ enthält keine Objekte.`, 'info')
      await laden()
      return
    }
    toastZeigen(
      `Template „${antwort.template_name}“ angewendet: ${antwort.anzahl_erzeugt} Objekte erstellt` +
      (antwort.offene_variablen.length
        ? ` (offen: ${antwort.offene_variablen.join(', ')})`
        : ''), 'ok')
    const b = await laden()
    const pfad = b ? pfadIds(b.wurzeln, erstes.id) : null
    if (pfad) {
      // Vorfahren (inkl. der Idee) und das Ziel selbst aufklappen.
      setAufgeklappt(prev => new Set([...prev, ...pfad]))
    }
    fokusSeq.current += 1
    setCanvasFokus({ art: 'node', id: erstes.id, seq: fokusSeq.current })
    await objektWaehlen(erstes.id)
  }, [laden, objektWaehlen, toastZeigen])

  // EAM Bridge Mode: State + Callbacks (Sprint 4.2/3.x). MÜSSEN vor dem
  // `if (!user) return` stehen, sonst bricht die Hook-Reihenfolge beim Login
  // (React error #310 — „Rendered more hooks than during the previous render").
  const [bridgeEamObjekt, setBridgeEamObjekt] = useState<Objekt | null>(null)
  const [bridgeDriftStatus, setBridgeDriftStatus] = useState<'OK' | 'VIOLATION' | 'WARNING'>('OK')

  // Bridge-View öffnen (Top-Down): von einem EAM-Objekt ins KI-Studio.
  // v005-rev2: Primärpfad ist der Inventory-Knoten (properties.linked_idee_oid);
  // Fallback: legacy-Objekt-Storage (data.linked_idee_id).
  const zurBridgeOeffnen = useCallback(async (eamOid: string) => {
    try {
      const WS = '00000000-0000-0000-0000-000000000001'
      let ideeId: string | null = null
      let eamName = ''
      let eamTyp = ''
      try {
        const detail = await api.eamInventoryNode(eamOid, WS)
        const node = detail.node
        eamName = node.name
        eamTyp = node.node_type
        ideeId = ((node.properties?.linked_idee_oid as string) ?? null)
      } catch { /* kein Inventory-Knoten → Legacy-Pfad */ }
      if (!ideeId) {
        const eamObj = await api.objekt(eamOid)
        setBridgeEamObjekt(eamObj)
        ideeId = (eamObj.data?.linked_idee_id ?? null) as string | null
      } else {
        // Leichtgewichtiges Objekt-Stub für die Bridge-UI (EAM-Seite)
        setBridgeEamObjekt({
          id: eamOid, type: eamTyp === 'ITArchitecture' ? 'it_architecture' : 'application',
          title: eamName, status: 'aktiv', parent: null, children: [], links: [],
          created: '', modified: '', beschreibung: '', data: {},
        } as unknown as Objekt)
      }
      if (ideeId) {
        await projektOeffnen(ideeId)
        // Live-Drift-Status für die linke Split-Screen-Seite laden
        try {
          const ds = await api.driftStatus(ideeId)
          setBridgeDriftStatus(ds.drift)
        } catch { /* Drift-Status bleibt auf Default OK */ }
      }
      setView('bridge')
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
    }
  }, [projektOeffnen])

  // Sync to EAM (Bottom-Up): Schema/Interface nach Ebene 1 synchronisieren.
  // v005-rev2: neuer Pfad über bridge/sync-from-idee (DataObject/Interface ins
  // v005-Inventory); Fallback auf den Legacy-Endpoint, wenn der EAM-Knoten
  // kein Inventory-Knoten ist.
  const syncToEam = useCallback(async () => {
    if (!projekt || !bridgeEamObjekt) return
    try {
      toastZeigen('🔄 Sync to EAM: läuft…', 'info')
      const WS = '00000000-0000-0000-0000-000000000001'
      let ok = false
      try {
        const r = await api.bridgeSyncFromIdee({
          workspace_id: WS, eam_node_id: bridgeEamObjekt.id,
          idee_oid: projekt.id,
        })
        ok = true
        const teile: string[] = []
        if (r.erzeugt.length > 0) {
          teile.push(`${r.erzeugt.length} Knoten erzeugt: ${r.erzeugt.map(e => `${e.node_type} „${e.name}“`).join(', ')}`)
        }
        if (r.aktualisiert.length > 0) {
          teile.push(`${r.aktualisiert.length} aktualisiert`)
        }
        if (r.lifecycle_aktiviert) {
          teile.push('.lifecycle: Application → ACTIVE')
        }
        toastZeigen(
          `🔄 Sync abgeschlossen — ${teile.join(' · ') || 'nichts zu synchronisieren'}`,
          r.erzeugt.length || r.aktualisiert.length ? 'ok' : 'info',
        )
      } catch (bridgeErr) {
        // Kein Inventory-Knoten (404/422): Legacy-Pfad probieren
        const msg = bridgeErr instanceof Error ? bridgeErr.message : String(bridgeErr)
        if (/404|422/.test(msg)) {
          const r = await api.syncToEam(bridgeEamObjekt.id)
          const teile: string[] = []
          if (r.erzeugt.length > 0) {
            teile.push(`${r.erzeugt.length} Objekt(e) erzeugt: ${r.erzeugt.map(e => `${e.type} „${e.title}“`).join(', ')}`)
          }
          if (r.aktualisiert.length > 0) {
            teile.push(`${r.aktualisiert.length} Status gesetzt: ${r.aktualisiert.map(a => `${a.type} → ${a.status_neu}`).join(', ')}`)
          }
          toastZeigen(
            teile.length > 0 ? `🔄 Sync abgeschlossen — ${teile.join(' · ')}` : '🔄 Sync abgeschlossen — nichts zu synchronisieren',
            'ok',
          )
        } else {
          throw bridgeErr
        }
      }
      void ok
      await laden()
    } catch (e) {
      toastZeigen(`⚠️ Sync to EAM fehlgeschlagen: ${e instanceof Error ? e.message : String(e)}`, 'fehler')
    }
  }, [projekt, bridgeEamObjekt, toastZeigen, laden])

  // Kontext für den EA & AI Assistant: aktuelle Route/Seite kompakt als String.
  // Wird dem Backend als Hinweis mitgeschickt (z.B. 'more/todos' liest der
  // Assistant als "Nutzer befindet sich gerade in den To-Dos").
  // Hinweis: KEIN Hook — reine Ableitung, darf nach dem Early-Return stehen.
  const assistantKontext = (() => {
    if (typeof view === 'object' && view.art === 'more') return `more/${view.modul}`
    if (typeof view === 'object' && view.art === 'fullview') return `inventory/${view.nodeId}`
    if (view === 'forum') return 'forum'
    if (view === 'chat') return 'chat'
    if (view === 'bridge') return `bridge/${projektId ?? ''}`
    if (view === 'project' && projekt) return `projekt/${projekt.id}`
    if (view === 'dashboards') return 'dashboards'
    if (view === 'compliance') return 'compliance'
    if (view === 'compliance-standards') return 'compliance/standards'
    if (view === 'compliance-check') return 'compliance/check'
    if (view === 'workspace-audit') return 'compliance/audit'
    if (view === 'inventory') return 'inventory'
    if (view === 'ipd-projekte') return 'projekte'
    if (view === 'processes') return 'processes'
    if (view === 'landscape') return 'landscape'
    if (view === 'reports') return 'reports'
    if (view === 'diagrams') return 'diagrams'
    if (view === 'apikeys') return 'settings/api-keys'
    if (view === 'profile') return 'settings/profile'
    if (view === 'workspacesettings') return 'settings/workspace'
    if (view === 'workspacemembers') return 'workspace-members'
    if (view === 'billing') return 'settings/billing'
    return 'dashboards'
  })()

  // -------------------------------------------------------------- Dashboard

  // ------------------------------------------------------------ Auth (§19.2)
  // Token-Check läuft noch → nichts rendern (vermeidet Login-Flackern).
  // /verify-Route: separater Verifizierungs-Flow, App nicht mounten.
  if (window.location.pathname.startsWith('/verify')) {
    return <VerifyView onLogin={() => window.location.reload()} />
  }
  // Konzept v009 Kapitel 15 (Task 3.4): Accept-Invite-Seite vor dem Auth-Gate
  // (Einladungs-Empfaenger sind bewusst NICHT eingeloggt).
  if (window.location.pathname.startsWith('/auth/invite')) {
    return <AcceptInvite />
  }
  // URL-Verankerung /w/{workspace_id}/chat (Konzept 15.4 Auto-Redirect):
  // aktiven Workspace aus dem Pfad uebernehmen + in den Chat-View springen.
  const _wsPfad = window.location.pathname.match(/^\/w\/([0-9a-fA-F-]{8,64})\/?/)
  if (_wsPfad) {
    try {
      window.localStorage.setItem('ki-dev-active-workspace', _wsPfad[1])
    } catch { /* egal */ }
    window.history.replaceState({}, '',
      '/' + window.location.search + (window.location.hash || '#/chat'))
    if (!window.location.hash.includes('/')) window.location.hash = '#/chat'
  }
  if (authChecking) {
    return (
      <div style={{
        display: 'flex', alignItems: 'center', justifyContent: 'center',
        width: '100vw', height: '100vh', background: '#14161a', color: '#9aa0a6',
        fontFamily: 'system-ui, sans-serif', fontSize: 14,
      }}>Lade…</div>
    )
  }
  // Nicht eingeloggt → LoginDialog VOLLBILD, App darunter gar nicht erst mounten.
  if (!user) {
    return <LoginDialog onLogin={() => window.location.reload()} />
  }

  // Gemeinsame Header-Buttons (Sprint 4.2): More-Menü + EA & AI Assistant.
  // Werden in allen drei View-Headern (Forum/Dashboard/Projekt) eingesetzt.
  const moreAssistentButtons = (
    <>
      {/* More-Menü (Governance-Tools) */}
      <button
        type="button"
        onClick={() => { window.location.hash = '#/more/todos' }}
        data-testid="more-menue-btn"
        title="Governance-Tools öffnen (More-Menü, Sprint 4.2)"
        style={{
          background: '#2a3b52', color: '#e8eaed',
          border: '1px solid #3d5175', borderRadius: 6,
          padding: '7px 14px', fontSize: 12.5, cursor: 'pointer',
          fontFamily: 'system-ui, sans-serif', whiteSpace: 'nowrap',
        }}
      >🧭 More</button>
      {/* EA & AI Assistant (Alt+A) */}
      <button
        type="button"
        onClick={assistantToggle}
        data-testid="ea-assistant-btn"
        title="EA & AI Assistant öffnen (Alt+A)"
        style={{
          background: assistantOffen ? '#4c8bf5' : '#2a3b52',
          color: assistantOffen ? '#0e1116' : '#e8eaed',
          border: `1px solid ${assistantOffen ? '#4c8bf5' : '#3d5175'}`,
          borderRadius: 6, padding: '7px 14px', fontSize: 12.5,
          cursor: 'pointer', fontFamily: 'system-ui, sans-serif',
          whiteSpace: 'nowrap', fontWeight: assistantOffen ? 700 : 400,
        }}
      >✨ Assistant</button>
    </>
  )

  // Sprint 2.2: Command Palette GLOBAL — als Overlay über allen Views.
  // `paletteOffen` öffnet per Ctrl+Shift+K (siehe oben); Schließen per ESC/
  // Backdrop. Innerhalb der Palette navigiert onNavigate per Hash (dasselbe
  // Routing wie alle externen Links). KI-Objekt-Treffer navigieren zu
  // #/projekt/<id> — gelesenes Baumbinden: wir benutzen hier bewusst die
  // bestehende projektOeffnen-Logik NICHT, da die Palette auch außerhalb des
  // Projekts läuft (Hash-Wechsel reicht, App re-rendert durchs Routing).
  // Phase 3 (Task 3.4): Command Palette im aktiven Workspace (Switcher-Kontext),
  // Fallback Dev-Workspace.
  const workspaceId = aktiveWorkspaceId() || '00000000-0000-0000-0000-000000000001'
  const globalPalette = paletteOffen ? (
    <CommandPalette
      workspaceId={workspaceId}
      offen={paletteOffen}
      onSchliessen={() => setPaletteOffen(false)}
      onOeffnenNode={(id) => {
        // Sprint 2.3: Klick auf EAM-Treffer → Full View Route (#/inventory/<type>/<id>).
        // node_type wird in der Palette nicht geführt — Hash akzeptiert beliebigen
        // Typ-Segment (Router parst nur die ID).
        // Dogfood F1: dieser Wechsel kommt aus der Global Search → Zurück = '← Zurück'.
        fvPaletteKlickRef.current = true
        fvHerkunftRef.current = 'search'
        setPaletteOffen(false)
        window.location.hash = `#/inventory/none/${id}`
      }}
      onNavigate={(hash) => {
        setPaletteOffen(false)
        if (hash === '#') window.location.hash = ''
        else window.location.hash = hash
      }}
    />
  ) : null

  // ---------------------------------------- Fact Sheet Full View (Sprint 2.3)
  if (typeof view === 'object' && view.art === 'fullview') {
    // Phase 3 (Task 3.4): aktiver Workspace statt Hartkodierung.
    const workspaceId = aktiveWorkspaceId() || '00000000-0000-0000-0000-000000000001'
    return (
      <AppShell contentRef={appShellContentRef}>
        {globalPalette}
        <FullViewPage
          nodeId={view.nodeId}
          workspaceId={workspaceId}
          herkunft={fvHerkunftRef.current}
        />
      </AppShell>
    )
  }

  // -------------------------------------------------------------- More-View (Sprint 4.2)
  if (typeof view === 'object' && view.art === 'more') {
    const modul = view.modul
    const meta = MORE_META[modul]
    const workspaceId = aktiveWorkspaceId() || '00000000-0000-0000-0000-000000000001'
    return (
      <AppShell topNav={globalTopNav("more", workspaceId)} contentRef={appShellContentRef}>
      <div style={{
        display: 'flex', flexDirection: 'column', width: '100%', height: '100%',
        background: '#14161a', color: '#e8eaed',
      }}>
        <div className="app-header" style={{
          padding: '14px 28px', borderBottom: '1px solid #2a2e35',
          fontFamily: 'system-ui, sans-serif',
          display: 'flex', alignItems: 'center', gap: 10,
        }}>
          <span style={{ fontSize: 17, fontWeight: 700 }}>🧭 More</span>
          <span style={{ fontSize: 12, color: '#6b7280' }}>
            Governance · {meta.icon} {meta.label}
          </span>
          <span style={{ marginLeft: 'auto', display: 'flex', alignItems: 'center', gap: 8 }}>
            {moreAssistentButtons}
          </span>
        </div>
        <div style={{ flex: 1, minHeight: 0, display: 'flex' }}>
          <MoreNav aktiv={modul} />
          <More modul={modul} />
        </div>
        {fehler && <FehlerBanner text={fehler} />}
        {globalPalette}<EAAssistant
          offen={assistantOffen}
          onSchliessen={() => setAssistantOffen(false)}
          kontext={assistantKontext}
        />
      </div>
      </AppShell>
    )
  }

  // -------------------------------------------------------------- Bridge-View (§3.6.C)
  if (view === 'bridge') {
    const eamData = bridgeEamObjekt?.data as Record<string, unknown> | undefined
    const eamGuardrails = (eamData?.guardrails ?? null) as Record<string, unknown> | null
    return (
      <AppShell contentRef={appShellContentRef}>
      <div style={{
        display: 'flex', flexDirection: 'column', width: '100%', height: '100%',
        background: '#14161a', color: '#e8eaed',
      }}>
        <div className="app-header" style={{
          display: 'flex', alignItems: 'center', gap: 10, padding: '10px 16px',
          borderBottom: '1px solid #2a2e35', fontFamily: 'system-ui, sans-serif',
        }}>
          <button onClick={zurueckZumDashboard} style={BTN_ZURUECK}>← Zurück</button>
          <span style={{ fontSize: 14, fontWeight: 600 }}>
            {bridgeEamObjekt ? `${TYP_ICON[bridgeEamObjekt.type]} ${bridgeEamObjekt.title}` : 'EAM Bridge'}
          </span>
          <span style={{ marginLeft: 'auto', display: 'flex', alignItems: 'center' }}>
            {moreAssistentButtons}
            <PresenceBadges users={collabUsers} eigener={collabRef.current?.getUser() ?? null} status={collabStatus} />
            <LockingAnzeige selection={remoteSelection} eigeneId={user?.id ?? null} />
            <span style={{
              display: 'inline-flex', alignItems: 'center', gap: 8, marginLeft: 8,
              fontFamily: 'system-ui, sans-serif',
            }}>
              <span
                title={`${user?.email ?? ''} — Rolle: ${user?.rolle ?? ''}`}
                style={{
                  width: 24, height: 24, borderRadius: '50%',
                  background: userFarbe(user?.name ?? ''), color: '#fff',
                  fontSize: 11, fontWeight: 700,
                  display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
                }}
              >{initialen(user?.name ?? '')}</span>
              <span style={{ fontSize: 12, color: '#e8eaed' }}>{user?.name ?? ''}</span>
              <span style={{
                fontSize: 10, color: '#9aa0a6', border: '1px solid #3d5175',
                borderRadius: 4, padding: '0 4px',
              }}>{user?.rolle ?? ''}</span>
              <button
                type="button"
                onClick={logout}
                title="Abmelden"
                data-testid="logout-btn"
                style={{
                  background: 'transparent', color: '#9aa0a6', border: '1px solid #3d4249',
                  borderRadius: 6, padding: '2px 6px', fontSize: 11, cursor: 'pointer',
                }}
              >Abmelden</button>
            </span>
          </span>
        </div>
        {projekt ? (
          <>
            <EAMContextBar
              projektId={projekt.id}
              onSyncToEam={syncToEam}
            />
            <div style={{ flex: 1, minHeight: 0 }}>
              <SplitScreenBridge
                wurzel={projekt}
                eamObjekt={bridgeEamObjekt}
                guardrails={eamGuardrails}
                auswahl={auswahl}
                onObjektWaehlen={waehlenMitTab}
                onOpenInKiStudio={() => setView('project')}
                onSyncToEam={syncToEam}
                driftStatus={bridgeDriftStatus}
              />
            </div>
          </>
        ) : (
          <div style={{ padding: 28, color: '#9aa0a6', fontSize: 14 }}>
            Lade verknüpftes Projekt…
          </div>
        )}
        {globalPalette}<EAAssistant
          offen={assistantOffen}
          onSchliessen={() => setAssistantOffen(false)}
          kontext={assistantKontext}
        />
      </div>
      </AppShell>
    )
  }

  // -------------------------------------------------------------- AI Studio (v006)
  // Ohne zuletzt aktives Projekt: Projekt-Auswahl (Baum mit Wurzeln).
  // Mit zuletzt aktivem Projekt: projektOeffnen wird via useEffect aufgerufen.
  if (view === 'ai-studio') {
    const workspaceId = aktiveWorkspaceId() || '00000000-0000-0000-0000-000000000001'
    return (
      <AppShell topNav={globalTopNav("ai-studio", workspaceId)} contentRef={appShellContentRef}>
      <div style={{
        display: 'flex', flexDirection: 'column', width: '100%', height: '100%',
        background: '#14161a', color: '#e8eaed',
      }}>
        <div className="app-header" style={{
          padding: '14px 28px', borderBottom: '1px solid #2a2e35',
          fontFamily: 'system-ui, sans-serif',
          display: 'flex', alignItems: 'center', gap: 10,
        }}>
          <span style={{ fontSize: 17, fontWeight: 700 }}>⚡ AI Studio</span>
          <span style={{ fontSize: 12, color: '#6b7280' }}>
            Wähle ein Projekt oder importiere Code
          </span>
          {/* v010 §2.6: Toggle Liste ↔ Baum (Arbeits-Sicht). */}
          <button
            type="button"
            data-testid="ai-studio-view-toggle"
            onClick={() => {
              const neu = studioAnsicht === 'liste' ? 'baum' : 'liste'
              setStudioAnsicht(neu)
              window.localStorage.setItem('ai-studio-view-mode', neu)
            }}
            title={studioAnsicht === 'liste' ? 'Zur Baumansicht wechseln' : 'Zur Listenansicht wechseln'}
            style={{
              background: '#2a3b52', color: '#e8eaed', border: '1px solid #3d5175',
              borderRadius: 6, padding: '7px 14px', fontSize: 12.5, cursor: 'pointer',
              fontFamily: 'system-ui, sans-serif', whiteSpace: 'nowrap',
            }}
          >{studioAnsicht === 'liste' ? '🌳 Baum' : '☰ Liste'}</button>
          {/* Import (§18.9.1): Reverse Engineering aus bestehendem Code */}
          <button
            onClick={() => setImportDialog(true)}
            data-testid="import-btn"
            title="Bestehenden Code/Dateien importieren und per KI abstrahieren (§18.9)"
            style={{
              marginLeft: 'auto', background: '#2a3b52', color: '#e8eaed',
              border: '1px solid #3d5175', borderRadius: 6,
              padding: '7px 14px', fontSize: 12.5, cursor: 'pointer',
              fontFamily: 'system-ui, sans-serif', whiteSpace: 'nowrap',
            }}
          >📦 Import</button>
        </div>
        {baum === null ? (
          <div style={{ padding: 40, textAlign: 'center', color: '#6b7280' }}>
            Lade Projekte…
          </div>
        ) : studioAnsicht === 'liste' ? (
          <ProjectDashboard
            projekte={baum.wurzeln}
            oeffnen={id => void projektOeffnen(id)}
            erstellt={o => void projektErstellt(o)}
            user={user}
            onGeloescht={() => void laden()}
          />
        ) : (
          <AiStudioBaum
            projekte={baum.wurzeln}
            oeffnen={id => void projektOeffnen(id)}
            user={user}
            onGeloescht={() => void laden()}
            mobile={isMobile}
          />
        )}
        {importDialog && (
          <ImportDialog
            onAbbruch={() => setImportDialog(false)}
            onErstellt={o => { setImportDialog(false); void projektErstellt(o) }}
          />
        )}
        {globalPalette}
      </div>
      </AppShell>
    )
  }

  // ------------------------------------------------------------ Chat-View (v008 §2.3)
  if (view === 'chat') {
    // Workspace-Kontext: aktiver Workspace, Fallback = Standard-Workspace.
    const workspaceId = aktiveWorkspaceId() || '00000000-0000-0000-0000-000000000001'
    return (
      <AppShell topNav={globalTopNav('chat', workspaceId)} contentRef={appShellContentRef}>
        <ChatView aktiv={view === 'chat'} />
        {globalPalette}
      </AppShell>
    )
  }

  // -------------------------------------------------------------- Dashboards-View (Sprint 2.2)
  if (view === 'dashboards') {
    const workspaceId = aktiveWorkspaceId() || '00000000-0000-0000-0000-000000000001'
    return (
      <AppShell topNav={globalTopNav('dashboards', workspaceId)} contentRef={appShellContentRef}>
        <Dashboards workspaceId={workspaceId} />
        {globalPalette}
      </AppShell>
    )
  }

  // ------------------------------------------------- Compliance-View (Phase 1 'Secure by Design')
  if (view === 'compliance') {
    const workspaceId = aktiveWorkspaceId() || '00000000-0000-0000-0000-000000000001'
    return (
      <AppShell topNav={globalTopNav('compliance', workspaceId)} contentRef={appShellContentRef}>
        <ComplianceDashboard workspaceId={workspaceId} />
        {globalPalette}
      </AppShell>
    )
  }

  // -------------------------- Compliance-Views (Phase 2 'Secure by Design', v1.1 Kapitel 5)
  if (view === 'compliance-standards') {
    const workspaceId = aktiveWorkspaceId() || '00000000-0000-0000-0000-000000000001'
    return (
      <AppShell topNav={globalTopNav('compliance', workspaceId)} contentRef={appShellContentRef}>
        <ComplianceStandardsEditor workspaceId={workspaceId} actorId={user?.id ?? null} />
        {globalPalette}
      </AppShell>
    )
  }

  if (view === 'compliance-check') {
    const workspaceId = aktiveWorkspaceId() || '00000000-0000-0000-0000-000000000001'
    return (
      <AppShell topNav={globalTopNav('compliance', workspaceId)} contentRef={appShellContentRef}>
        <ComplianceCheckApp workspaceId={workspaceId} actorId={user?.id ?? null} />
        {globalPalette}
      </AppShell>
    )
  }

  if (view === 'workspace-audit') {
    const workspaceId = aktiveWorkspaceId() || '00000000-0000-0000-0000-000000000001'
    return (
      <AppShell topNav={globalTopNav('compliance', workspaceId)} contentRef={appShellContentRef}>
        <WorkspaceAudit workspaceId={workspaceId} />
        {globalPalette}
      </AppShell>
    )
  }

  // ------------------------------------------------- API-Keys-View (Phase 2, Task 2.4)
  if (view === 'apikeys') {
    return (
      <AppShell topNav={globalTopNav('more')} contentRef={appShellContentRef}>
        <ApiKeys />
        {globalPalette}
      </AppShell>
    )
  }

  // --------------------------------- Workspace-Verwaltung (Phase 3, Task 3.1)
  if (view === 'workspacesettings') {
    return (
      <AppShell topNav={globalTopNav('more')} contentRef={appShellContentRef}>
        <WorkspaceSettings />
        {globalPalette}
      </AppShell>
    )
  }

  // ----------------------- Rollen-Delegation (Phase 3, Feature 5 — optional)
  if (view === 'workspacemembers') {
    const workspaceId = aktiveWorkspaceId() || '00000000-0000-0000-0000-000000000001'
    return (
      <AppShell topNav={globalTopNav('more')} contentRef={appShellContentRef}>
        <WorkspaceMembers workspaceId={workspaceId} />
        {globalPalette}
      </AppShell>
    )
  }

  // ----------------------------------------------- Billing (Phase 3, Task 3.2)
  if (view === 'billing') {
    return (
      <AppShell topNav={globalTopNav('more')} contentRef={appShellContentRef}>
        <BillingPage />
        {globalPalette}
      </AppShell>
    )
  }

  // --------------------------------------------------------- Profil (Settings)
  if (view === 'profile') {
    return (
      <AppShell topNav={globalTopNav('more')} contentRef={appShellContentRef}>
        {user && <ProfilePage user={user} onUserUpdated={setUser} />}
        {globalPalette}
      </AppShell>
    )
  }

  // -------------------------------------------------------------- Inventory-View (Sprint 2.1)
  if (view === 'inventory') {
    const workspaceId = aktiveWorkspaceId() || '00000000-0000-0000-0000-000000000001'
    return (
      <AppShell topNav={globalTopNav('inventory', workspaceId)} contentRef={appShellContentRef}>
        <Inventory workspaceId={workspaceId} initialHashQuery={hashQuery(window.location.hash)} />
        {globalPalette}
      </AppShell>
    )
  }

  // ------------------------------------------- Prozess-Editor (v007 Phase 1 MVP)
  if (view === 'processes') {
    const workspaceId = aktiveWorkspaceId() || '00000000-0000-0000-0000-000000000001'
    return (
      <AppShell topNav={globalTopNav('processes', workspaceId)} contentRef={appShellContentRef}>
        <ProcessEditor workspaceId={workspaceId} />
        {globalPalette}
      </AppShell>
    )
  }

  // -------------------------------------------------------------- Landscape-View (Explorer)
  if (view === 'landscape') {
    const workspaceId = aktiveWorkspaceId() || '00000000-0000-0000-0000-000000000001'
    return (
      <AppShell topNav={globalTopNav('landscape', workspaceId)} contentRef={appShellContentRef}>
        <LandscapeExplorer
          workspaceId={workspaceId}
          onNodeClick={(nodeId, nodeType) => {
            // Full View öffnen — derselbe Route-Pfad wie beim Command-Palette-
            // Klick (#/inventory/<type>/<id>); Dogfood F3: ECHTER node_type
            // (Doppelklick im Graph/↗), Typ-Segment sonst 'none' (Router
            // parst nur die ID).
            window.location.hash = `#/inventory/${nodeType ? encodeURIComponent(nodeType) : 'none'}/${nodeId}`
          }}
        />
        {globalPalette}
      </AppShell>
    )
  }

  // -------------------------------------------------------------- Reports-View (Sprint 3.1)
  if (view === 'reports') {
    // B2-Fix: BC-Map (und die übrigen 27 Reports) fragten den hartcodierten
    // Platzhalter-Workspace 00000000-…001 ab → data:[] → weißes Canvas. Jetzt
    // kommt der echt aktive Workspace in den Viewer (Muster wie Diagrams-View).
    const workspaceId = aktiveWorkspaceId() || '00000000-0000-0000-0000-000000000001'
    return (
      <AppShell topNav={globalTopNav('reports', workspaceId)} contentRef={appShellContentRef}>
        <Reports workspaceId={workspaceId} />
        {globalPalette}
      </AppShell>
    )
  }

  // -------------------------------------------------------------- IPD-Projekte (0022)
  if (view === 'ipd-projekte') {
    // Aktiven Workspace aus dem Auth-Kontext (localStorage) ableiten.
    const workspaceId = aktiveWorkspaceId() || '00000000-0000-0000-0000-000000000001'
    return (
      <AppShell topNav={globalTopNav('ipd-projekte', workspaceId)} contentRef={appShellContentRef}>
        <ProjektDemandView workspaceId={workspaceId} benutzerId={user?.id ?? ''} />
        {globalPalette}
      </AppShell>
    )
  }

  // -------------------------------------------------------------- Diagrams-View (Sprint 3.2)
  if (view === 'diagrams') {
    // Aktiven Workspace aus dem Auth-Kontext (localStorage) ableiten —
    // vorher war hier der Production-Workspace hartkodiert, wodurch das
    // Data Flow Diagram die falsche workspace_id an /api/eam/* schickte.
    const workspaceId = aktiveWorkspaceId() || '00000000-0000-0000-0000-000000000001'
    return (
      <AppShell topNav={globalTopNav("diagrams", workspaceId)} contentRef={appShellContentRef}>
        <Diagrams workspaceId={workspaceId} />
        {globalPalette}
      </AppShell>
    )
  }

  if (view === 'forum') {
    const workspaceId = aktiveWorkspaceId() || '00000000-0000-0000-0000-000000000001'
    return (
      <AppShell topNav={globalTopNav("more", workspaceId)} contentRef={appShellContentRef}>
      <div style={{
        display: 'flex', flexDirection: 'column', width: '100%', height: '100%',
        background: '#14161a', color: '#e8eaed',
      }}>
        <div className="app-header" style={{
          padding: '14px 28px', borderBottom: '1px solid #2a2e35',
          fontFamily: 'system-ui, sans-serif',
          display: 'flex', alignItems: 'center', gap: 10,
        }}>
          <span style={{ fontSize: 17, fontWeight: 700 }}>💬 Forum</span>
          <span style={{ fontSize: 12, color: '#6b7280' }}>
            Vom Konzept zum Code — objektorientiert
          </span>
          {/* Forum (§20) */}
          <button
            onClick={zumForum}
            style={{
              marginLeft: 'auto', background: '#2a3b52', color: '#e8eaed',
              border: '1px solid #3d5175', borderRadius: 6,
              padding: '7px 14px', fontSize: 12.5, cursor: 'pointer',
              fontFamily: 'system-ui, sans-serif', whiteSpace: 'nowrap',
            }}
          >💬 Forum</button>
          {moreAssistentButtons}
        </div>
        <div style={{ flex: 1, overflow: 'auto' }}>
          <Forum user={user} />
        </div>
        {fehler && <FehlerBanner text={fehler} />}
        {globalPalette}<EAAssistant
          offen={assistantOffen}
          onSchliessen={() => setAssistantOffen(false)}
          kontext={assistantKontext}
        />
      </div>
      </AppShell>
    )
  }

  const userHeader = (
    <WorkspaceUserLeiste user={user} />
  )

  if (!projekt) {
    const wsId = aktiveWorkspaceId() || '00000000-0000-0000-0000-000000000001'
    return (
      <AppShell topNav={globalTopNav('ai-studio', wsId)} contentRef={appShellContentRef}>
      <div style={{
        display: 'flex', flexDirection: 'column', width: '100%', height: '100%',
        background: '#14161a', color: '#e8eaed',
      }}>
        <div className="app-header" style={{
          padding: '14px 28px', borderBottom: '1px solid #2a2e35',
          fontFamily: 'system-ui, sans-serif',
          display: 'flex', alignItems: 'center', gap: 10,
        }}>
          <span style={{ fontSize: 17, fontWeight: 700 }}>🌳 Julyve AI Studio</span>
          <span style={{ fontSize: 12, color: '#6b7280' }}>
            Vom Konzept zum Code — objektorientiert
          </span>
          {/* Import (§18.9.1): Reverse Engineering aus bestehendem Code */}
          <button
            onClick={() => setImportDialog(true)}
            data-testid="import-btn"
            title="Bestehenden Code/Dateien importieren und per KI abstrahieren (§18.9)"
            style={{
              marginLeft: 'auto', background: '#2a3b52', color: '#e8eaed',
              border: '1px solid #3d5175', borderRadius: 6,
              padding: '7px 14px', fontSize: 12.5, cursor: 'pointer',
              fontFamily: 'system-ui, sans-serif', whiteSpace: 'nowrap',
            }}
          >📦 Import</button>
          {/* Forum (§20) */}
          <button
            onClick={zumForum}
            style={{
              background: '#2a3b52', color: '#e8eaed',
              border: '1px solid #3d5175', borderRadius: 6,
              padding: '7px 14px', fontSize: 12.5, cursor: 'pointer',
              fontFamily: 'system-ui, sans-serif', whiteSpace: 'nowrap',
            }}
          >💬 Forum</button>
          {moreAssistentButtons}
          {userHeader}
        </div>
        {baum === null ? (
          <div style={{ padding: 28, color: '#9aa0a6', fontSize: 14 }}>Lade Projekte…</div>
        ) : (
          <ProjectDashboard
            projekte={baum.wurzeln}
            oeffnen={id => void projektOeffnen(id)}
            erstellt={o => void projektErstellt(o)}
            user={user}
            onGeloescht={() => void laden()}
          />
        )}
        {importDialog && (
          <ImportDialog
            onAbbruch={() => setImportDialog(false)}
            onErstellt={o => { setImportDialog(false); void projektErstellt(o) }}
          />
        )}
        {fehler && <FehlerBanner text={fehler} />}
        {globalPalette}<EAAssistant
          offen={assistantOffen}
          onSchliessen={() => setAssistantOffen(false)}
          kontext={assistantKontext}
        />
      </div>
      </AppShell>
    )
  }

  // -------------------------------------------------------------- Projekt-View
  const baumPanel = (
    <>
      <h1 style={{
        fontSize: 14, margin: '0 4px 2px', display: 'flex', gap: 6,
        alignItems: 'center', wordBreak: 'break-word',
      }}>
        <span>{TYP_ICON[projekt.type]}</span>
        <span>{projekt.title}</span>
      </h1>
      <div style={{ fontSize: 10, color: '#6b7280', margin: '0 4px 10px' }}>
        Projekt · {teilbaumIds(projekt).size} Objekte
      </div>
      {/* Baum-Toolbar: alles auf-/zuklappen (Default ist zugeklappt) */}
      <div
        className="baum-toolbar"
        style={{ display: 'flex', gap: 2, margin: '0 0 6px' }}
      >
        <ToolbarButton
          onClick={allesAufklappen}
          title="Alle Objekte aufklappen"
        >⊕ Alles</ToolbarButton>
        <ToolbarButton
          onClick={allesReduzieren}
          title="Alles zuklappen — nur die Wurzel sichtbar"
        >⊖ Reduzieren</ToolbarButton>
      </div>
      <BaumBaum
        wurzeln={projektWurzeln}
        aufgeklappt={aufgeklappt}
        toggle={toggleMitFokus}
        auswahl={auswahl?.id ?? null}
        waehlen={waehlenMitTab}
        mutiert={() => void afterMutation()}
        onKind={(parentId) => setKindDialogParent(parentId)}
        mobile={isMobile}
      />
    </>
  )

  const canvasPanel = (
    <ReactFlowProvider>
      <Canvas
        wurzeln={projektWurzeln}
        aufgeklappt={aufgeklappt}
        auswahl={auswahl}
        onNodeClick={waehlenMitTab}
        onVariantenAktivieren={variantenAktivieren}
        onAddChild={onAddChild}
        onToggle={toggleMitFokus}
        fokus={canvasFokus}
        onAllesAufklappen={allesAufklappen}
        onAllesReduzieren={allesReduzieren}
        hervorgehoben={hervorgehoben}
        aktiveVarianten={aktiveVarianten}
        layoutModus={layoutModus}
        onLayoutModus={setLayoutModus}
        onPositionSpeichern={positionSpeichern}
        optimistischRef={positionsRef}
        remoteCursors={remoteCursors}
        onCursorMove={(x, y) => { collabRef.current?.sendCursor(x, y) }}
      />
    </ReactFlowProvider>
  )

  const detailPanel = (
    <DetailPanel
      objekt={auswahl}
      aktualisiert={() => void afterMutation(auswahl?.id)}
      onAddChild={onAddChild}
      onTemplateWaehlen={onTemplateWaehlen}
      alleObjekte={projekt ? [projekt] : []}
      onObjektWaehlen={waehlenMitTab}
      onBridgeOeffnen={zurBridgeOeffnen}
      // Toasts (§18.9.5b): die vollständige Abstraktion dauert 30-60 s und
      // meldet ihr Ergebnis als Toast — der Stack lebt in App und übersteht
      // damit auch einen Panel-Wechsel.
      onToast={toastZeigen}
      mobile={isMobile}
    />
  )

  // Kanban-Board + Projekt-Chat (§18.7). Das Board lädt über reloadSignal neu,
  // wenn der Chat einen Task-Vorschlag übernommen hat.
  const kanbanPanel = (
    <KanbanBoard
      projektId={projekt.id}
      projekt={projekt}
      onObjektOeffnen={objektAusKanbanOeffnen}
      onTasksGeaendert={setAnzahlTasks}
      reloadSignal={kanbanReload}
      mobile={isMobile}
    />
  )

  const projektChatPanel = (
    <ProjektChat
      projektId={projekt.id}
      projekt={projekt}
      anzahlTasks={anzahlTasks}
      onTaskErstellt={taskAusChatErstellt}
      mobile={isMobile}
      verlauf={chatVerlauf}
      setVerlauf={setChatVerlauf}
      aktionsStatus={chatAktionsStatus}
      setAktionsStatus={setChatAktionsStatus}
      // Agentic Actions (§18.5): der Chat steuert Canvas und Daten.
      onNavigate={zuObjektNavigieren}
      onExpand={objektAufklappen}
      onCollapse={objektZuklappen}
      onChildCreated={o => void kindAusChatErstellt(o)}
      onTaskCreated={() => setKanbanReload(n => n + 1)}
      onHighlight={objekteHervorheben}
      onToast={toastZeigen}
    />
  )

  // Toast-Stack (§18.5): Bestätigungen ausgeführter Aktionen. Lebt außerhalb
  // der Panels, damit ein View-Wechsel die Meldung nicht verschluckt.
  const toastStack = toasts.length > 0 && (
    <div className="toast-stack" data-testid="toast-stack">
      {toasts.map(t => (
        <div
          key={t.id}
          data-testid={`toast-${t.art}`}
          className={`toast toast-${t.art}`}
          style={{
            background: t.art === 'fehler' ? '#5f1d1d'
              : t.art === 'ok' ? '#1c3a24' : '#20242b',
            borderColor: t.art === 'fehler' ? '#a33'
              : t.art === 'ok' ? '#22c55e' : '#343941',
            color: t.art === 'fehler' ? '#fff'
              : t.art === 'ok' ? '#a9e6b6' : '#e8eaed',
          }}
        >{t.text}</div>
      ))}
    </div>
  )

  // Desktop-Umschalter: Split-Ansicht (Baum|Canvas|Detail) vs. Kanban-Board.
  const desktopTabs = (
    <div className="desktop-views" style={{ display: 'flex', gap: 2, padding: '6px 8px 0' }}>
      {([
        { id: 'split' as DesktopView, icon: '🗺️', label: 'Arbeit' },
        { id: 'kanban' as DesktopView, icon: '🗂', label: 'Kanban' },
      ]).map(t => (
        <button
          key={t.id}
          type="button"
          data-testid={`desktop-view-${t.id}`}
          onClick={() => setDesktopView(t.id)}
          className={`desktop-view-btn${desktopView === t.id ? ' active' : ''}`}
          style={{
            background: desktopView === t.id ? '#23262c' : 'transparent',
            border: 'none', color: desktopView === t.id ? '#4c8bf5' : '#9aa0a6',
            fontSize: 12, padding: '5px 10px', borderRadius: 5, cursor: 'pointer',
            fontFamily: 'system-ui, sans-serif',
            fontWeight: desktopView === t.id ? 700 : 400,
          }}
        >{t.icon} {t.label}</button>
      ))}
    </div>
  )

  const dialoge = (
    <>
      {kindDialogParent && (
        <KindObjektDialog
          parentId={kindDialogParent}
          onErstellt={o => void kindErstellt(o)}
          onAbbruch={() => setKindDialogParent(null)}
        />
      )}
      {templateDialogZiel && (
        <TemplateDialog
          zielId={templateDialogZiel}
          onAngewendet={a => void templateAngewendet(a)}
          onAbbruch={() => setTemplateDialogZiel(null)}
        />
      )}
      {fehler && <FehlerBanner text={fehler} />}
      {toastStack}
    </>
  )

  // Mobile (≤ 900px): Tab-Layout, immer nur das aktive Panel gerendert.
  if (isMobile) {
    return (
      <AppShell topNav={globalTopNav('ai-studio', aktiveWorkspaceId() || '00000000-0000-0000-0000-000000000001')} contentRef={appShellContentRef}>
      <div className="mobile-root" style={{ background: '#14161a', color: '#e8eaed', width: '100%', height: '100%' }}>
        <header className="mobile-header" style={{ padding: '6px 10px' }}>
          <button
            onClick={zurueckZumDashboard}
            className="mobile-back"
            style={BTN_ZURUECK}
          >←</button>
          <span style={{
            flex: 1, fontSize: 13, fontWeight: 600, overflow: 'hidden',
            textOverflow: 'ellipsis', whiteSpace: 'nowrap',
          }}>
            {TYP_ICON[projekt.type]} {projekt.title}
          </span>
          <PresenceBadges users={collabUsers} eigener={collabRef.current?.getUser() ?? null} status={collabStatus} />
          <span style={{ fontSize: 10, color: '#6b7280', whiteSpace: 'nowrap' }}>
            {teilbaumIds(projekt).size} Obj.
          </span>
        </header>

        <div className="mobile-panel">
          {mobilTab === 'baum' && (
            <div style={{
              width: '100%', height: '100%', overflow: 'auto', padding: 8,
              fontFamily: 'system-ui, sans-serif',
            }}>
              {baumPanel}
            </div>
          )}
          {mobilTab === 'canvas' && (
            <div style={{ width: '100%', height: '100%' }}>{canvasPanel}</div>
          )}
          {mobilTab === 'detail' && (
            <div style={{ width: '100%', height: '100%' }}>{detailPanel}</div>
          )}
          {mobilTab === 'kanban' && (
            // Mobile: Board und Chat untereinander — der Chat sitzt unter dem
            // Board, damit die Objekt-Links im Board erreichbar bleiben.
            //
            // Höhen-Strategie (§18.7 Mobile-Fix, Bug 1 + Bug 2):
            // * KEIN `vh` mehr für die Chat-Höhe: mobile Browser (v.a. iOS
            //   Safari) rechnen `vh` gegen die große Fläche ohne URL-Bar. Mit
            //   `height: 48vh` rutschte die Chat-Textarea unter den sichtbaren
            //   Bereich und war nicht antippbar (Bug 1).
            // * Board: `flex: 1 1 0` + `minHeight: 200` — Basis 0 macht den Split
            //   inhaltsunabhängig (weder Task-Anzahl noch Chat-Länge verschieben
            //   die Aufteilung). Es darf bis 200px schrumpfen und scrollt dann
            //   intern (die Kartenspalten sind ein eigener Scroll-Bereich mit
            //   fixem Kopf). Vorher zwang `minHeight: 62%` das Board auf einen
            //   Mindestanteil und drückte den Chat aus dem sichtbaren Bereich
            //   (Bug 2).
            // * Chat: `flex: 1 1 0` + `minHeight: 300` — gleicher Anteil wie das
            //   Board, mindestens 300px, eigener Verlauf-Scroll. Die Länge des
            //   Verlaufs ändert die Kastenhöhe NICHT, deshalb bleibt die Eingabe
            //   bei jedem Verlauf an derselben Stelle.
            // * Der äußere Container scrollt nur als Sicherheitsnetz, wenn auf
            //   sehr kleinen Displays selbst 200px + 300px nicht passen
            //   (`WebkitOverflowScrolling: touch` = iOS-Momentum-Scroll).
            <div style={{
              width: '100%', height: '100%', display: 'flex',
              flexDirection: 'column', overflowY: 'auto',
              WebkitOverflowScrolling: 'touch',
            }}>
              <div style={{ flex: '1 1 0', minHeight: 200 }}>{kanbanPanel}</div>
              <div style={{
                flex: '1 1 0', minHeight: 300,
                display: 'flex', flexDirection: 'column',
              }}>{projektChatPanel}</div>
            </div>
          )}
        </div>

        <MobileTabs aktiv={mobilTab} setzen={setMobilTab} />
        {dialoge}
        {globalPalette}<EAAssistant
          offen={assistantOffen}
          onSchliessen={() => setAssistantOffen(false)}
          kontext={assistantKontext}
        />
      </div>
      </AppShell>
    )
  }

  // Desktop (> 900px): Split-Ansicht (drei Panels) ODER Kanban-Board + Chat.
  if (desktopView === 'kanban') {
    const wsId = aktiveWorkspaceId() || '00000000-0000-0000-0000-000000000001'
    return (
      <AppShell topNav={globalTopNav('ai-studio', wsId)} contentRef={appShellContentRef}>
      <div style={{
        display: 'flex', flexDirection: 'column', width: '100%', height: '100%',
        background: '#14161a', color: '#e8eaed',
      }}>
        <div className="app-header" style={{
          display: 'flex', alignItems: 'center', gap: 10, padding: '10px 16px',
          borderBottom: '1px solid #2a2e35', fontFamily: 'system-ui, sans-serif',
        }}>
          <button onClick={zurueckZumDashboard} style={BTN_ZURUECK}>← Zurück</button>
          <span style={{ fontSize: 14, fontWeight: 600 }}>
            {TYP_ICON[projekt.type]} {projekt.title}
          </span>
          <span style={{ marginLeft: 'auto', display: 'flex', alignItems: 'center' }}>
            {desktopTabs}
            <PresenceBadges users={collabUsers} eigener={collabRef.current?.getUser() ?? null} status={collabStatus} />
          <LockingAnzeige selection={remoteSelection} eigeneId={user?.id ?? null} />
            {moreAssistentButtons}
            {userHeader}
          </span>
        </div>
        <div style={{ flex: 1, minHeight: 0, display: 'flex' }}>
          <div style={{ flex: 1, minWidth: 0 }}>{kanbanPanel}</div>
          <div style={{ width: 360, minWidth: 320, maxWidth: 420 }}>
            {projektChatPanel}
          </div>
        </div>
        {dialoge}
        {globalPalette}<EAAssistant
          offen={assistantOffen}
          onSchliessen={() => setAssistantOffen(false)}
          kontext={assistantKontext}
        />
      </div>
      </AppShell>
    )
  }

  const wsId = aktiveWorkspaceId() || '00000000-0000-0000-0000-000000000001'
  return (
    <AppShell topNav={globalTopNav('ai-studio', wsId)} contentRef={appShellContentRef}>
    <div style={{ display: 'flex', flexDirection: 'column', width: '100%', height: '100%', background: '#14161a', color: '#e8eaed' }}>
      {/* Desktop-Header (Split-Ansicht): Zurück + Präsenz */}
      <div style={{
        display: 'flex', alignItems: 'center', gap: 10, padding: '10px 16px',
        borderBottom: '1px solid #2a2e35', fontFamily: 'system-ui, sans-serif',
      }}>
        <button onClick={zurueckZumDashboard} style={BTN_ZURUECK}>← Zurück</button>
        <span style={{ fontSize: 14, fontWeight: 600 }}>
          {TYP_ICON[projekt.type]} {projekt.title}
        </span>
        <span style={{ marginLeft: 'auto', display: 'flex', alignItems: 'center' }}>
          {desktopTabs}
          <PresenceBadges users={collabUsers} eigener={collabRef.current?.getUser() ?? null} status={collabStatus} />
          <LockingAnzeige selection={remoteSelection} eigeneId={user?.id ?? null} />
          {moreAssistentButtons}
          {userHeader}
        </span>
      </div>
      <div style={{ display: 'flex', flex: 1, minHeight: 0 }}>
      {/* Linker Baum (Konzept §12.1: Hybrid-Modell) */}
      <div style={{
        width: 290, minWidth: 290, borderRight: '1px solid #2a2e35',
        overflow: 'auto', padding: 8, fontFamily: 'system-ui, sans-serif',
      }}>
        {baumPanel}
      </div>

      {/* Canvas (Mitte) */}
      <div style={{ flex: 1, minWidth: 0 }}>{canvasPanel}</div>

      {/* Detail-Panel rechts (Konzept §12.3) */}
      {detailPanel}
      </div>

      {dialoge}
      {globalPalette}<EAAssistant
        offen={assistantOffen}
        onSchliessen={() => setAssistantOffen(false)}
        kontext={assistantKontext}
      />
    </div>
    </AppShell>
  )
}

// --------------------------------------------------------- Einheitliches App-Shell
// (Scroll-Fix) Alle Views laufen in diesem Shell: TopNav oben (fixed-Layout,
// scrollt nie weg), darunter ein flexibler Content-Bereich (flex: 1,
// overflow: auto), der INTERN scrollt. html/body/#root scrollen nicht mehr —
// deshalb bleibt die Navigation Chat/AI-Studio/Inventory/Reports/Diagrams
// bei jedem View immer sichtbar. Fragment-Views rendern ihr View-Component
// direkt als Shell-Content; Views mit eigenem Fullscreen-Root arbeiten mit
// height: 100% statt 100vh (füllt den Content-Bereich exakt aus).
function AppShell({ topNav, contentRef, children }: {
  topNav?: ReactNode
  contentRef?: RefObject<HTMLDivElement>
  children: ReactNode
}) {
  return (
    <div style={{
      display: 'flex', flexDirection: 'column', width: '100%', height: '100%',
      overflow: 'hidden', background: '#14161a', color: '#e8eaed',
    }}>
      {topNav}
      <div
        ref={contentRef}
        data-testid="app-shell-content"
        style={{ flex: 1, minHeight: 0, overflow: 'auto' }}
      >
        {children}
      </div>
    </div>
  )
}

function FehlerBanner({ text }: { text: string }) {
  return (
    <div className="fehler-banner" style={{
      position: 'fixed', bottom: 12, left: 12, background: '#5f1d1d',
      color: '#fff', padding: '8px 14px', borderRadius: 6, fontSize: 13,
      fontFamily: 'system-ui, sans-serif',
    }}>{text}</div>
  )
}