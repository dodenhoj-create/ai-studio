// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

// Multi-User-Kollaboration via WebSocket (Konzept §13 + §19.4).
//
// Eigener Client für das JSON-Protokoll des Backends (app/backend/collab.py):
//   Client → Server: {type:'op', op:'create'|'update'|'delete'|'move', ...}
//                    {type:'cursor', x, y}            (§19.4)
//                    {type:'selection', node_id|null} (§19.4)
//                    {type:'ping'}
//   Server → Client: {type:'sync', wurzeln, anzahl}
//                    {type:'op', op, objekt, user}
//                    {type:'presence', action:'join'|'leave', user, user_id,
//                                     farbe, clients:[{user_id,name,farbe}]}
//                    {type:'cursor', user, user_id, farbe, x, y}     (§19.4)
//                    {type:'selection', user, user_id, farbe, node_id} (§19.4)
//                    {type:'pong', ts}
//                    {type:'error', nachricht}
//
// Reconnect mit exponentiellem Backoff (1s, 2s, 4s … max 30s, max 10 Versuche),
// danach status='offline'. Server schickt beim Connect automatisch einen
// Full-Sync — der Client muss das nur in onSync ausliefern.
//
// Proaktives ping alle 30 s; wenn > 60 s kein pong kam, wird die Verbindung
// einmal hart geschlossen — der Reconnect-Loop baut sie neu auf.
//
// §19.4: JWT kommt als ?token= Query-Param mit (wsUrl), der User-Name aus dem
// Auth-Context wird nur noch für den Dev-Modus-Fallback ohne User gebraucht.

import type { BaumNode, Objekt } from './api'
import { authToken } from './api'

/** Verbindungs-Status des Clients. */
export type CollabStatus =
  | 'getrennt'      // nie verbunden / disconnect() aufgerufen
  | 'verbinde'      // Verbindungsaufbau oder Reconnect läuft
  | 'verbunden'
  | 'offline'       // Reconnect-Versuche ausgeschöpft

/** Eine eingehende Op vom Server (Broadcast eines anderen Users). */
export interface CollabOpNachricht {
  op: 'create' | 'update' | 'delete' | 'move'
  /** Verschachteltes Op-Objekt vom Server. */
  op_payload: Record<string, unknown>
  /** Serverseitig angewandtes Objekt (bei delete nur {id}). */
  objekt: Objekt | { id: string } | BaumNode | Record<string, unknown>
  /** User, der die Op ausgelöst hat. */
  user: string
}

export interface CollabSyncNachricht {
  wurzeln: BaumNode[]
  anzahl: number
}

/** §19.4: ein verbundener Client mit echten User-Daten aus dem JWT. */
export interface PresenceClient {
  user_id: string
  name: string
  farbe: string
}

export interface CollabPresenceNachricht {
  action: 'join' | 'leave'
  /** Name des Users, der gejoined/gelasst hat. */
  user: string
  user_id: string
  farbe: string
  /** Alle aktuell verbundenen Clients (§19.4: mit User-ID + Farbe). */
  clients: PresenceClient[]
}

/** §19.4: Remote-Cursor-Position eines anderen Users. */
export interface CursorNachricht {
  user: string
  user_id: string
  farbe: string
  x: number
  y: number
}

/** §19.4: Welcher User hat welches Objekt selektiert (Locking-Anzeige). */
export interface SelectionNachricht {
  user: string
  user_id: string
  farbe: string
  node_id: string | null
}

type OpCallback = (op: CollabOpNachricht) => void
type SyncCallback = (s: CollabSyncNachricht) => void
type PresenceCallback = (p: CollabPresenceNachricht) => void
type CursorCallback = (c: CursorNachricht) => void
type SelectionCallback = (s: SelectionNachricht) => void
type StatusCallback = (s: CollabStatus) => void

const PING_INTERVALL_MS = 30_000
const PONG_TIMEOUT_MS = 60_000
const RECONNECT_MAX_VERSUCHE = 10
const BACKOFF_BASIS_MS = 1_000
const BACKOFF_MAX_MS = 30_000

/** User-Name der Kollaboration: eingeloggter Auth-User hat Vorrang. */
let authUserName: string | null = null

/** Vom Auth-Context (App.tsx) gesetzt — ersetzt den alten localStorage-Prompt. */
export function setzeCollabUserName(name: string | null): void {
  authUserName = name
}

/** User-Name lesen: Auth-Context → localStorage-Bestand → Anonymous-Fallback.
 *
 * Das alte window.prompt() wurde entfernt — der Name kommt aus dem Login
 * (LoginDialog setzt setzeCollabUserName + localStorage). Falls der Name
 * noch nicht verfügbar ist (Race Condition beim Reload), wird anonym
 * vergeben ohne Popup. */
export function collabUserName(): string {
  if (authUserName) return authUserName
  try {
    const gespeichert = window.localStorage.getItem('ki-dev-user')
    if (gespeichert && gespeichert.trim()) return gespeichert.trim()
  } catch { /* localStorage deaktiviert */ }
  // Stiller Fallback statt window.prompt() — der Name wird beim nächsten
  // Login/Reload aus GET /api/auth/me nachgeladen.
  const name = `anonym-${Math.random().toString(36).slice(2, 6)}`
  try { window.localStorage.setItem('ki-dev-user', name) } catch { /* egal */ }
  return name
}

export class CollabClient {
  private ws: WebSocket | null = null
  private projektId: string | null = null
  private user: string | null = null
  private status: CollabStatus = 'getrennt'

  private opCallbacks: OpCallback[] = []
  private syncCallbacks: SyncCallback[] = []
  private presenceCallbacks: PresenceCallback[] = []
  private cursorCallbacks: CursorCallback[] = []
  private selectionCallbacks: SelectionCallback[] = []
  private statusCallbacks: StatusCallback[] = []

  private reconnectVersuche = 0
  private reconnectTimer: number | undefined = undefined
  private pingTimer: number | undefined = undefined
  private letzterPong = 0
  /** true, solange disconnect() NICHT explizit aufgerufen wurde. */
  private sollVerbundenSein = false

  // -------------------------------------------------------------- Callbacks
  onOp(cb: OpCallback): () => void { this.opCallbacks.push(cb); return () => this.entfernen(this.opCallbacks, cb) }
  onSync(cb: SyncCallback): () => void { this.syncCallbacks.push(cb); return () => this.entfernen(this.syncCallbacks, cb) }
  onPresence(cb: PresenceCallback): () => void { this.presenceCallbacks.push(cb); return () => this.entfernen(this.presenceCallbacks, cb) }
  onCursor(cb: CursorCallback): () => void { this.cursorCallbacks.push(cb); return () => this.entfernen(this.cursorCallbacks, cb) }
  onSelection(cb: SelectionCallback): () => void { this.selectionCallbacks.push(cb); return () => this.entfernen(this.selectionCallbacks, cb) }
  onStatus(cb: StatusCallback): () => void { this.statusCallbacks.push(cb); return () => this.entfernen(this.statusCallbacks, cb) }

  private entfernen<T>(liste: T[], item: T) {
    const i = liste.indexOf(item)
    if (i >= 0) liste.splice(i, 1)
  }

  getStatus(): CollabStatus { return this.status }
  getUser(): string | null { return this.user }

  private setStatus(s: CollabStatus) {
    if (this.status === s) return
    this.status = s
    this.statusCallbacks.forEach(cb => { try { cb(s) } catch { /* Callback-Fehler ignorieren */ } })
  }

  // ------------------------------------------------------------- Verbindung
  connect(projektId: string, user: string) {
    // Neuer Kontext: alte Verbindung sauber schließen.
    this.disconnect()
    this.projektId = projektId
    this.user = user
    this.sollVerbundenSein = true
    this.reconnectVersuche = 0
    this.oeffneSocket()
  }

  disconnect() {
    this.sollVerbundenSein = false
    this.reconnectVersuche = 0
    if (this.reconnectTimer !== undefined) { window.clearTimeout(this.reconnectTimer); this.reconnectTimer = undefined }
    if (this.pingTimer !== undefined) { window.clearInterval(this.pingTimer); this.pingTimer = undefined }
    if (this.ws) {
      try { this.ws.onclose = null; this.ws.close() } catch { /* egal */ }
      this.ws = null
    }
    this.setStatus('getrennt')
  }

  private wsUrl(projektId: string, user: string): string {
    const schema = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
    const basis = `${schema}//${window.location.host}/ws/collab/${encodeURIComponent(projektId)}`
    // §19.4: JWT hat Vorrang; ohne Token (Dev-Modus) geht ?user= weiter.
    const token = authToken()
    if (token) return `${basis}?token=${encodeURIComponent(token)}`
    return `${basis}?user=${encodeURIComponent(user)}`
  }

  private oeffneSocket() {
    if (!this.projektId || !this.user) return
    this.setStatus('verbinde')
    let ws: WebSocket
    try {
      ws = new WebSocket(this.wsUrl(this.projektId, this.user))
    } catch {
      this.planeReconnect()
      return
    }
    this.ws = ws

    ws.onopen = () => {
      this.reconnectVersuche = 0
      this.letzterPong = Date.now()
      this.setStatus('verbunden')
      // Proaktives ping alle 30 s; Pong-Watchdog schließt die Verbindung hart,
      // wenn > 60 s nichts zurückkam — Browser melden tote sonst zu spät.
      if (this.pingTimer !== undefined) window.clearInterval(this.pingTimer)
      this.pingTimer = window.setInterval(() => {
        if (ws.readyState !== WebSocket.OPEN) return
        if (Date.now() - this.letzterPong > PONG_TIMEOUT_MS) {
          try { ws.close() } catch { /* egal */ }
          return
        }
        try { ws.send(JSON.stringify({ type: 'ping' })) } catch { /* egal */ }
      }, PING_INTERVALL_MS)
    }

    ws.onmessage = ev => {
      let msg: Record<string, unknown>
      try { msg = JSON.parse(String(ev.data)) as Record<string, unknown> }
      catch { return }
      const typ = msg.type as string | undefined
      if (typ === 'pong') { this.letzterPong = Date.now(); return }
      if (typ === 'sync') {
        const s: CollabSyncNachricht = {
          wurzeln: (msg.wurzeln as BaumNode[]) ?? [],
          anzahl: (msg.anzahl as number) ?? 0,
        }
        this.syncCallbacks.forEach(cb => { try { cb(s) } catch { /* egal */ } })
        return
      }
      if (typ === 'presence') {
        const rawClients = (msg.clients as unknown[]) ?? []
        const p: CollabPresenceNachricht = {
          action: (msg.action as 'join' | 'leave') ?? 'join',
          user: (msg.user as string) ?? '',
          user_id: (msg.user_id as string) ?? '',
          farbe: (msg.farbe as string) ?? 'hsl(0, 65%, 55%)',
          // §19.4: neue Server liefern {user_id,name,farbe}; alter Dev-Stand
          // lieferte reine Strings — das hier normalisiert beides.
          clients: rawClients.map(c => {
            if (typeof c === 'string') {
              return { user_id: `dev-${c}`, name: c, farbe: 'hsl(0, 65%, 55%)' }
            }
            const o = (c ?? {}) as Record<string, unknown>
            return {
              user_id: (o.user_id as string) ?? '',
              name: (o.name as string) ?? '?',
              farbe: (o.farbe as string) ?? 'hsl(0, 65%, 55%)',
            }
          }),
        }
        this.presenceCallbacks.forEach(cb => { try { cb(p) } catch { /* egal */ } })
        return
      }
      if (typ === 'cursor') {
        const c: CursorNachricht = {
          user: (msg.user as string) ?? '',
          user_id: (msg.user_id as string) ?? '',
          farbe: (msg.farbe as string) ?? 'hsl(0, 65%, 55%)',
          x: (msg.x as number) ?? 0,
          y: (msg.y as number) ?? 0,
        }
        this.cursorCallbacks.forEach(cb => { try { cb(c) } catch { /* egal */ } })
        return
      }
      if (typ === 'selection') {
        const s: SelectionNachricht = {
          user: (msg.user as string) ?? '',
          user_id: (msg.user_id as string) ?? '',
          farbe: (msg.farbe as string) ?? 'hsl(0, 65%, 55%)',
          node_id: (msg.node_id as string | null) ?? null,
        }
        this.selectionCallbacks.forEach(cb => { try { cb(s) } catch { /* egal */ } })
        return
      }
      if (typ === 'op') {
        const innerhalb = (msg.op as Record<string, unknown>) ?? {}
        const o: CollabOpNachricht = {
          op: (innerhalb.op as CollabOpNachricht['op']) ?? (msg.op as 'update'),
          op_payload: innerhalb,
          objekt: (msg.objekt as CollabOpNachricht['objekt']) ?? innerhalb,
          user: (msg.user as string) ?? (innerhalb.user as string) ?? '',
        }
        this.opCallbacks.forEach(cb => { try { cb(o) } catch { /* egal */ } })
        return
      }
      // 'error' oder Unbekanntes: bewusst nicht behandelt — Backend-Fehler
      // werden bereits als alert/log an der REST-Stelle sichtbar.
    }

    ws.onclose = () => {
      if (this.pingTimer !== undefined) { window.clearInterval(this.pingTimer); this.pingTimer = undefined }
      if (!this.sollVerbundenSein) return
      this.planeReconnect()
    }

    ws.onerror = () => {
      // onclose folgt immer — dort erfolgt der Reconnect. Nichts zu tun.
    }
  }

  private planeReconnect() {
    if (!this.sollVerbundenSein) return
    if (this.reconnectVersuche >= RECONNECT_MAX_VERSUCHE) {
      this.setStatus('offline')
      return
    }
    this.reconnectVersuche += 1
    // Exponentieller Backoff: 1s, 2s, 4s, 8s, 16s, dann gekappt auf 30s.
    const delay = Math.min(
      BACKOFF_MAX_MS,
      BACKOFF_BASIS_MS * Math.pow(2, this.reconnectVersuche - 1),
    )
    this.setStatus('verbinde')
    this.reconnectTimer = window.setTimeout(() => this.oeffneSocket(), delay)
  }

  // -------------------------------------------------------- Ops verschicken
  /** Op an den Server. Kein Wurf bei geschlossener Verbindung — REST bleibt führend. */
  sendOp(op: Record<string, unknown>) {
    if (!this.ws || this.ws.readyState !== WebSocket.OPEN) return
    if (!this.user) return
    try {
      this.ws.send(JSON.stringify({ type: 'op', ...op, user: this.user }))
    } catch { /* egal — REST ist die Quelle der Wahrheit */ }
  }

  /** §19.4: eigene Cursor-Position broadcasten (ephemer, kein Op-Log). */
  sendCursor(x: number, y: number) {
    if (!this.ws || this.ws.readyState !== WebSocket.OPEN) return
    try {
      this.ws.send(JSON.stringify({ type: 'cursor', x, y }))
    } catch { /* egal */ }
  }

  /** §19.4: eigene Selektion broadcasten (node_id oder null). */
  sendSelection(nodeId: string | null) {
    if (!this.ws || this.ws.readyState !== WebSocket.OPEN) return
    try {
      this.ws.send(JSON.stringify({ type: 'selection', node_id: nodeId }))
    } catch { /* egal */ }
  }
}

// ------------------------------------------------------------- Singleton-API
//
// api.ts (neu/update/loeschen) darf nicht von App-State abhängen. Deshalb
// ein Modul-Singleton: App.tsx setzt den aktiven Client beim Projekt-Öffnen,
// api.ts ruft bei jeder Mutation sendOp() auf dem Singleton auf. WS ist
// dabei strikt ADDITIV — REST bleibt die Quelle der Wahrheit.

let aktiv: CollabClient | null = null

/** Vom App-Code beim Projekt-Öffnen gesetzt (null beim Verlassen). */
export function setzeAktiveCollab(client: CollabClient | null) { aktiv = client }

/** Aktiven Client lesen (für Header-Badges). */
export function aktiveCollab(): CollabClient | null { return aktiv }
