// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

// Gemeinsame Typen und API-Client für das Frontend.

export type ObjektTyp =
  | 'idee' | 'attribut' | 'konzept' | 'design' | 'prozess' | 'entscheidungstabelle'
  | 'datenmodell' | 'modul' | 'code' | 'test'
  | 'application' | 'it_architecture' | 'run_environment'
  | 'data_object' | 'interface' | 'technical_stack'

/** EAM-Typen (konzept_julyve_005 §3.6) — Ebene 1/0. */
export const EAM_TYPEN: ObjektTyp[] = [
  'application', 'it_architecture', 'run_environment',
  'data_object', 'interface', 'technical_stack',
]

/** Ist ein Typ ein EAM-Typ (Ebene 1/0)? */
export function istEamTyp(typ: ObjektTyp): boolean {
  return EAM_TYPEN.includes(typ)
}

export type Status = 'entwurf' | 'verfeinert' | 'generiert' | 'verifiziert'

// ----------------------------------------------------------- Templates (§17)

/** Kurzfassung eines Templates (GET /api/templates). */
export interface TemplateInfo {
  id: string
  name: string
  version: number
  beschreibung: string
  /** Ideen-Typen, für die das Template passt. */
  typen: ObjektTyp[]
  /** Anzahl der Objekt-Vorlagen im Baum (inkl. Kinder). */
  anzahl_objekte: number
}

/** Antwort von POST /api/templates/apply/{id} (Konzept §17.5). */
export interface TemplateAntwort {
  template: string
  template_name: string
  version: number
  /** Ziel-Objekt, unter dem der Baum erzeugt wurde (typisch die Idee). */
  objekt: string
  /** Alle neu erzeugten Objekte (oberste Ebene zuerst). */
  erzeugt: Objekt[]
  anzahl_erzeugt: number
  /** DetailPanel-Backwards-Kompat: das Panel zeigt `r.anzahl`. */
  anzahl?: number
  /** Platzhalter, die weder Default noch Override hatten (§17.6). */
  offene_variablen: string[]
  modell: string | null
}

export interface Objekt {
  id: string
  type: ObjektTyp
  title: string
  status: Status
  parent: string | null
  children: string[]
  /** Querverweise — Konzept §12: Strings (Altbestand) oder Link-Objekte. */
  links: Link[]
  created: string
  modified: string
  beschreibung: string
  data: Record<string, unknown>
}

/** Querverweis-Typ (Konzept §18.9.3): 'ersetzt' = Traceability. */
export type LinkTyp = 'verweis' | 'ersetzt'

export interface Link {
  ziel_id: string
  typ: LinkTyp
  beschreibung: string
  /** Vom Backend aufgelöstes Ziel-Objekt (null, wenn gelöscht). */
  ziel?: Objekt | null
}

/** Antwort von POST /api/import (Konzept §18.9.1). */
export interface ImportAntwort {
  wurzel_id: string
  status: string
  pfad: string
}

/** Antwort von GET /api/import/{wurzel_id}/status (Sidecar-Fortschritt). */
export interface ImportStatus {
  wurzel_id: string
  status: string
  import_pfad?: string
  import_quelle?: string
  import_fehler?: string
  kinder_anzahl: number
}

/** Antwort von POST /api/objekte/{id}/abstrahieren (Konzept §18.9.2). */
export interface AbstraktionAntwort {
  objekt: string
  erzeugt: Objekt[] | null
  abstraktion_typ?: string
  modell?: string
  fehler?: string
}

/** Eine Stufe der vollständigen Abstraktion (§18.9.5b). */
export interface AbstraktionSchritt {
  schritt: number
  abstraktion_typ: string
  /** Quell-Objekte, die diese Ebene zusammengefasst hat. */
  quellen: string[]
  erzeugt: Objekt[] | null
  modell?: string | null
  fehler?: string | null
  info?: string
}

/** Antwort von POST /api/objekte/{id}/abstrahieren_vollstaendig (Konzept §18.9.5b). */
export interface VollstaendigAntwort {
  objekt: string
  /** Die idee-Wurzel der fertigen Hierarchie (bestehend oder neu erzeugt). */
  wurzel_id: string | null
  wurzel_typ?: string
  hierarchie: string
  schritte: AbstraktionSchritt[]
  /** Die aufgebauten Ebenen in Reihenfolge (code → … → idee). */
  erzeugte_typen: string[]
  /** Objekt-IDs je Ebene im fertigen Baum. */
  ebenen: Record<string, string[]>
  /** true = die Ergebnis-Garantie aus §18.9.5b ist erfüllt. */
  garantie: boolean
  fehlende_ebenen: string[]
  warnungen: string[]
  /** Ebenen, die bereits vorhanden waren und wiederverwendet wurden. */
  uebernommen: { ebene: string; objekt: string; grund: string }[]
}

/** Antwort von POST /api/objekte/{id}/transformieren (Konzept §18.22 Phase 7). */
export interface TransformierungsAntwort {
  objekt: string
  /** Drei Technologie-Varianten (★ empfohlen + 2 Alternativen). */
  varianten: Objekt[]
  /** "statisch" — Stacks kommen aus TRANSFORMATION_STACKS, kein LLM. */
  modell: string
}

export interface BaumNode extends Omit<Objekt, 'children'> {
  children: BaumNode[]
  /** Geschätzte Verfeinerungs-Tokens für dieses Objekt + alle Nachkommen. */
  token_schaetzung?: number
  /** §18.13: Prozess-Stufe (1–max); nur auf 'prozess'-Knoten gesetzt. */
  prozess_ebene?: number
  /** §18.13: Maximal erlaubte Prozess-Tiefe (Wurzel-Override oder Default 4). */
  max_prozess_ebene?: number
}

/** Antwort der Validation-Loop (§18.14.1): POST .../validieren und /generieren. */
export interface ValidierungAntwort {
  valid: boolean
  /** Fehlertext (YAML-Fehler, `docker compose config` oder Hermes-Meldung). */
  fehler: string
  /** 'lokal' = YAML/Struktur-Check, 'docker' = `docker compose config`,
   *  'hermes-a2a' = Hermes-Desktop-Execution-Agent (§18.15). */
  quelle: string
  warnings?: string[]
  objekt?: string
}

/** Antwort der ET-Validierung (Konzept §10.3): POST .../validieren_et. */
export interface ETValidierungAntwort {
  oid: string
  valid: boolean
  vollstaendig: boolean
  konsistent: boolean
  redundanzfrei: boolean
  hat_else: boolean
  fehlende_kombinationen: Record<string, string>[]
  widersprueche: { regel_a: string; regel_b: string;
                   aktionen_a: Record<string, string>;
                   aktionen_b: Record<string, string> }[]
  redundante_regeln: { regel: string; abgedeckt_von: string }[]
  fehler: string[]
  warnings: string[]
}

/** Antwort von POST /api/objekte/{id}/deploy (§18.15 Flow 2). */
export interface DeployAntwort {
  deployed: boolean
  /** entwurf | generated | validated | deployed | failed | abgelehnt */
  status: string
  container_id?: string
  port?: number | null
  health?: string
  fehler?: string
  a2a?: Record<string, unknown>
}

/** Ergebnis eines Testlaufs (§18.15 Flow 3), in `data.results` des test-Objekts. */
export interface TestErgebnis {
  ausgefuehrt: boolean
  passed?: number
  failed?: number
  output?: string
  language?: string
  ts?: number
  fehler?: string
}

/** Antwort von GET /api/a2a/execution/status (§18.15). */
export interface ExecutionStatus {
  aktiv: boolean
  url: string
  source: string
  bereich: string
  timeout: number
  agent: string | null
  erreichbar: boolean
  fehler: string | null
}

/**
 * Stale-Zustand eines Objekts lesen (Konzept §18.14.2).
 * `data.stale === true` bedeutet: die abhängige Implementierung ist veraltet,
 * weil sich eine Governance-ET, der Build Standard oder der Code geändert hat.
 *
 * Bewusst auf `{ data }` typisiert (nicht `Objekt`): der Baum-Knoten `BaumNode`
 * hat `children: BaumNode[]` und ist daher kein `Objekt`.
 */
export function istStale(obj: { data: Record<string, unknown> }): boolean {
  return obj.data?.stale === true
}

/** Grund des Stale-Zustands (`data.stale_reason`) oder ''. */
export function staleGrund(obj: { data: Record<string, unknown> }): string {
  const r = obj.data?.stale_reason
  return typeof r === 'string' ? r : ''
}

/** Ist ein code-Objekt validiert? (`data.validated === true`, §18.14.1) */
export function istValidiert(obj: { data: Record<string, unknown> }): boolean {
  return obj.data?.validated === true
}

/** Validierungs-Fehlertext (`data.validation_error`) oder ''. */
export function validierungsFehler(obj: { data: Record<string, unknown> }): string {
  const f = obj.data?.validation_error
  return typeof f === 'string' ? f : ''
}
/** Ist ein code-Objekt deployt? (`data.status === 'deployed'`, §18.15) */
export function istDeployt(obj: { data: Record<string, unknown> }): boolean {
  return obj.data?.status === 'deployed'
}

/** Host-Port des deployten Containers (`data.port`) oder null (§18.15). */
export function deployPort(obj: { data: Record<string, unknown> }): number | null {
  const p = obj.data?.port
  return typeof p === 'number' ? p : null
}

/** Ist ein Projekt veröffentlicht? (`data.status === 'published'`, §18.15 Flow 4). */
export function istPubliziert(obj: { data?: Record<string, unknown> }): boolean {
  return obj.data?.status === 'published'
}
/** DockerHub-Image des veröffentlichten Projekts (`data.image`) oder '' (§18.15). */
export function publishImage(obj: { data: Record<string, unknown> }): string {
  return String(obj.data?.image ?? '')
}
/** Healthcheck-Status des deployten Containers (`data.health`) oder '' (§18.15). */
export function deployHealth(obj: { data: Record<string, unknown> }): string {
  const h = obj.data?.health
  return typeof h === 'string' ? h : ''
}

/** Ist ein Objekt ein docker-compose-Artefakt (Titel oder sprache yaml)? */
export function istComposeCode(obj: { type: ObjektTyp; title: string; data: Record<string, unknown> }): boolean {
  return obj.type === 'code' &&
    (obj.data?.sprache === 'yaml' || obj.title === 'docker-compose.yml' ||
     obj.title === 'docker-compose.yaml' || (obj.title.endsWith('.yml') && obj.title.includes('compose')))
}

/** Ergebnis eines Testlaufs am test-Objekt (`data.results`) oder null (§18.15). */
export function testErgebnis(obj: { data: Record<string, unknown> }): TestErgebnis | null {
  const r = obj.data?.results
  return r && typeof r === 'object' ? (r as TestErgebnis) : null
}

/**
 * §18.13: Prozess-Ebene eines Objekts lesen. Baum-Knoten (GET /api/baum)
 * tragen sie top-level, frisch geladene Objekte (GET /api/objekte/{id}) im
 * data-Feld — dieses Helferlein liest beide Formen. Null außerhalb von
 * 'prozess' bzw. ohne Stempel (Altbestand vor der ersten Verfeinerung).
 */
export function prozessEbeneVon(
  obj: Objekt | BaumNode,
): { ebene: number; max: number } | null {
  const roh = obj as unknown as Record<string, unknown>
  const data = (obj.data ?? {}) as Record<string, unknown>
  const rohEbene = (roh.prozess_ebene ?? data.prozess_ebene)
  const rohMax = roh.max_prozess_ebene
  if (typeof rohEbene !== 'number' || rohEbene < 1) return null
  return {
    ebene: rohEbene,
    max: typeof rohMax === 'number' && rohMax >= 1 ? rohMax : 4,
  }
}

/** Eine Stufe der vollständigen Verfeinerung (§10.1a). */
export interface VerfeinerungSchritt {
  schritt: number
  /** Ebene in der Hierarchie (0 = Wurzel). */
  ebene: number
  /** Das zerlegte Objekt. */
  objekt: string
  /** Typ des zerlegten Objekts (bestimmt das Modell-Routing). */
  objekt_typ: string
  /** IDs der neu erzeugten Kinder. */
  erzeugt: string[]
  /** Typen der neu erzeugten Kinder. */
  typen: string[]
  erzeugt_details: { id: string; type: string; title: string }[]
  modell?: string | null
  fehler?: string | null
}

/** Antwort von POST /api/objekte/{id}/verfeinern_vollstaendig (Konzept §10.1a). */
export interface VerfeinerungVollstaendigAntwort {
  objekt: string
  wurzel_id: string
  hierarchie: string
  /** 'varianten' = die KI erzeugt Varianten, nur die empfohlene wird weiterverfeinert. */
  modus: string
  /** Default Blueprint (§18.12): volltreffer | teiltreffer | novel (null = nicht geprüft). */
  blueprint_match?: string | null
  /** OSS-Lösung bei Volltreffer/Teiltreffer. */
  loesung?: string | null
  /** Docker Build Standard des Projekts (§18.12.2). */
  build_standard?: Record<string, string> | null
  schritte: VerfeinerungSchritt[]
  /** Alle im Lauf erzeugten Kind-Typen, in Reihenfolge. */
  erzeugte_typen: string[]
  anzahl_erzeugt: number
  anzahl_objekte: number
  /** Objekt-IDs je Typ im fertigen Baum. */
  ebenen: Record<string, string[]>
  /** true = alle drei Prüf-Ebenen (konzept/design, mitte, code) sind vorhanden. */
  garantie: boolean
  fehlende_ebenen: string[]
  /** Blätter (code/test/attribut) des Baums. */
  blaetter: string[]
  kanten: { parent: string; kind: string; kind_typ: string }[]
  max_tiefe: number
  /** Nicht-empfohlene Varianten: bleiben als Geschwister stehen (Kartenstapel). */
  varianten: { objekt: string; type: string; title: string; parent: string
               ebene: number; begruendung: string }[]
  /** true = die Rekursion endete, weil die KI keine Kinder mehr liefert. */
  organisch_beendet: boolean
  /** true = Notfall-Stopp bei 20 Ebenen (sollte nie auftreten). */
  notfall_stopp: boolean
  /** Knoten, die nicht zerlegt wurden (bereits verfeinert, Variante, Notfall). */
  uebersprungen: { objekt: string; ebene: number; grund: string }[]
  warnungen: string[]
}

/** Antwort von GET /api/objekte/{id}/tokens */
export interface TokenSchaetzung {
  tokens: number
  subtree: number
  objekt: string
}

// ------------------------------------------- Versionen (§14)
/** Metadaten eines Snapshots — der Objekt-Blob wird separat geladen. */
export interface VersionMeta {
  id: string
  aktion: 'verfeinern' | 'verfeinern_vollstaendig' | 'generieren'
        | 'neu_generieren' | 'rollback_pre' | 'rollback'
  ausloeser_oid: string | null
  notiz: string
  timestamp: string
  anzahl_objekte: number
}

// ------------------------------------------- Objekt-Snapshots (Phase 6, Undo)
/** Metadaten eines Objekt-Snapshots (ohne data_vorher-Blob). */
export interface SnapshotMeta {
  id: string
  objekt_id: string
  user: string
  action: 'verfeinern' | 'codegen' | 'manual_edit' | 'import'
        | 'neu_generieren' | 'restore'
  timestamp: string
  notiz?: string
}

/** Antwort der Snapshot-Liste. */
export interface SnapshotsAntwort {
  objekt_id: string
  snapshots: SnapshotMeta[]
}

/** Antwort des Snapshot-Restore. */
export interface SnapshotRestoreAntwort {
  objekt_id: string
  snapshot: string
  safety_snapshot: string | null
  aktion: string
  snapshot_zeit: string
  wiederhergestellt: boolean
}

/** Antwort von POST /api/objekte/{oid}/versionen/{vid}/rollback. */
export interface RollbackAntwort {
  wurzel_id: string
  version: string
  wiederhergestellt: number
  stale_markiert: string[]
  snapshot_pre: string
  aktion: string
  zeitstempel: string
}

export interface BaumAntwort {
  wurzeln: BaumNode[]
  anzahl: number
}

export interface ChatNachricht {
  ts: number
  role: 'user' | 'assistant'
  text: string
}

// ---------------------------------------------------------------- Queue (§19.9, Phase 3.2)

/** Antwort eines Batch-Endpoints, wenn REDIS_URL aktiv ist (Queue-Modus). */
export interface QueueAntwort {
  queued: true
  job: { queued: boolean; job_id: string | null; prioritaet: string }
}

/** Antwort von GET /api/queue/jobs/{job_id}. */
export interface QueueJobStatus {
  job_id: string
  status: 'wartet' | 'laufend' | 'fertig' | 'fehlgeschlagen' | 'unbekannt'
  function?: string
  enqueue_time?: string
  finish_time?: string
  ergebnis?: string
  fehler?: string
  enabled?: boolean
}

/** Vereinheitlichte Antwort: Direkt-Modus (Queue aus) ODER fertiger Job. */
export function istQueued(r: unknown): r is QueueAntwort {
  return !!r && typeof r === 'object' && (r as { queued?: unknown }).queued === true
}

// ---------------------------------------------------------------- Kanban (§18.7)

export type KanbanStatus = 'todo' | 'ready' | 'running' | 'done'

export interface KanbanTask {
  id: string
  projekt_id: string
  /** Verlinktes Objekt (muss im selben Projekt liegen) oder null. */
  objekt_id: string | null
  titel: string
  beschreibung: string
  status: KanbanStatus
  /** Summary, wenn der Task in 'done' steht. */
  ergebnis: string | null
  created_at: string
  updated_at: string
}

export const KANBAN_SPALTEN: { id: KanbanStatus; label: string; icon: string; farbe: string }[] = [
  { id: 'todo', label: 'Todo', icon: '📥', farbe: '#8a8f98' },
  { id: 'ready', label: 'Ready', icon: '🎯', farbe: '#3b82f6' },
  { id: 'running', label: 'Running', icon: '⚙️', farbe: '#fbbf24' },
  { id: 'done', label: 'Done', icon: '✅', farbe: '#22c55e' },
]

// ------------------------------------------------------------ IPD-Projektdemand (0022)

/** IPD-Projekt-Status: geplant/in_bearbeitung/umgesetzt = compute (read-only),
 *  pausiert/canceled = Override (nur Projektleiter). */
export type ProjektStatus =
  | 'geplant' | 'in_bearbeitung' | 'umgesetzt' | 'pausiert' | 'canceled'

export const PROJEKT_STATUS_META: Record<ProjektStatus, { label: string; farbe: string; icon: string }> = {
  geplant: { label: 'Geplant', farbe: '#8a8f98', icon: '📅' },
  in_bearbeitung: { label: 'In Bearbeitung', farbe: '#fbbf24', icon: '⚙️' },
  umgesetzt: { label: 'Umgesetzt', farbe: '#22c55e', icon: '✅' },
  pausiert: { label: 'Pausiert', farbe: '#f97316', icon: '⏸️' },
  canceled: { label: 'Canceled', farbe: '#ef4444', icon: '🚫' },
}

/** Priorität des Projektdemands (hoch/medium/niedrig). */
export const PROJEKT_PRIO_META: Record<string, { label: string; farbe: string }> = {
  hoch: { label: 'Hoch', farbe: '#ef4444' },
  medium: { label: 'Medium', farbe: '#fbbf24' },
  niedrig: { label: 'Niedrig', farbe: '#3b82f6' },
}

/** Ein IPD-Projekt (EAM-Knoten 'Projekt', properties.ipd_*). */
export interface Projekt {
  id: string
  workspace_id: string
  ipd_id: string | null
  titel: string | null
  beschreibung: string | null
  status: ProjektStatus
  status_mode: 'computed' | 'overridden'
  author: string | null
  projektleiter: string | null
  datum_einrichtung: string | null
  wunschdatum_umsetzung: string | null
  prioritaet: string
  kanban_task_id: string | null
  dsgvo_relevant: boolean
  ai_relevant: boolean
  ai_act_risikoklasse: string | null
  impact_anwendungen: string[]
  neue_anwendung: boolean
  zielarchitektur: string[]
  hld_referenz: string | null
  adr_referenz: string | null
  fortschritt: number
  datum_umsetzung: string | null
  kostenschaetzung: string | null
  ressourcen: Record<string, unknown> | null
  notizen: string | null
  lifecycle_status: string | null
  rev: number
  erstellungszeit: string | null
  aenderungszeit: string | null
}

/** Kanban-Kind-Task des Projekt-Root-Tasks (Governance oder Pipeline). */
export interface ProjektKind {
  id: string
  titel: string
  /** Kanban-Status des Tasks (BACKLOG/READY/IN_PROGRESS/…/CANCELLED). */
  status: string
  /** Abgeleiteter IPD-Status (null = eingefroren / aus Compute ignoriert). */
  abgeleitet: string | null
  kategorie: 'governance' | 'pipeline'
  schluessel: string | null
  eingefroren: string | null
  prior_status: string | null
  beschreibung: string | null
  assignee_id: string | null
  parent_task_id: string | null
  erstellungszeit: string | null
}

/** Bottom-up-Abgeleitage (kinder_status aus GET /api/projekte/{id}). */
export interface ProjektStatusInfo {
  status: ProjektStatus
  fortschritt: number
  kinder_gesamt: number
  kinder_relevant: number
}

/** Projekt-Details inkl. Kinder (GET /api/projekte/{id}). */
export interface ProjektDetails extends Projekt {
  governance_kinder: ProjektKind[]
  pipeline_kinder: ProjektKind[]
  kinder_status: ProjektStatusInfo
  impact_anwendungen_details: { id: string; name: string | null }[]
}

/** Body für POST /api/projekte. */
export interface ProjektCreate {
  workspace_id: string
  titel: string
  beschreibung?: string
  prioritaet?: string
  dsgvo_relevant?: boolean
  ai_relevant?: boolean
  impact_anwendungen?: string[]
  neue_anwendung?: boolean
  wunschdatum_umsetzung?: string
  zielarchitektur?: string[]
  kostenschaetzung?: string
  notizen?: string
}

/** Body für PUT /api/projekte/{id} (nur Projektleiter). */
export interface ProjektUpdate {
  titel?: string
  beschreibung?: string
  /** geplant/in_bearbeitung/umgesetzt → 422; pausiert/canceled = Override. */
  status?: ProjektStatus
  prioritaet?: string
  wunschdatum_umsetzung?: string
  dsgvo_relevant?: boolean
  ai_relevant?: boolean
  zielarchitektur?: string[]
  hld_referenz?: string
  adr_referenz?: string
  kostenschaetzung?: string
  notizen?: string
}

/** Quelle einer Chat-Antwort (Konzept §18.2: direktes LLM oder A2A-Sidecar). */
export type ChatQuelle = 'ollama-cloud' | 'sidecar-a2a'

/** Alle Aktionsarten, die der Chat liefern darf (Konzept §18.5). */
export type ChatAktionArt =
  | 'navigate' | 'expand' | 'collapse' | 'create_child' | 'create_task' | 'highlight'

interface ChatAktionBasis {
  /** Woher die Aktion stammt (LLM direkt oder Sidecar). */
  quelle: ChatQuelle
  /** Vom User ausgeführt? (Frontend setzt das nach der Ausführung.) */
  bestaetigt: boolean
}

/** Canvas auf ein Objekt zentrieren. */
export interface AktionNavigate extends ChatAktionBasis { aktion: 'navigate'; node: string }
/** Objekt im Baum/Canvas aufklappen. */
export interface AktionExpand extends ChatAktionBasis { aktion: 'expand'; node: string }
/** Objekt zuklappen. */
export interface AktionCollapse extends ChatAktionBasis { aktion: 'collapse'; node: string }
/** Mehrere Objekte hervorheben (gelbe Border, 3 Sekunden). */
export interface AktionHighlight extends ChatAktionBasis {
  aktion: 'highlight'; nodes: string[]; reason: string
}
/** Kind-Objekt anlegen (POST /api/objekte). */
export interface AktionCreateChild extends ChatAktionBasis {
  aktion: 'create_child'; parent: string; type: ObjektTyp; titel: string; beschreibung: string
}
/** Kanban-Task anlegen (POST /api/projekte/{id}/kanban). */
export interface AktionCreateTask extends ChatAktionBasis {
  aktion: 'create_task'; titel: string; beschreibung: string; objekt_id: string | null
}

/**
 * Strukturierte Aktion der KI (Konzept §18.5) — das Frontend führt sie aus.
 * navigate/expand/collapse/highlight sind gefahrlos (nur Ansicht),
 * create_child/create_task legen Daten an und werden im UI bestätigt.
 */
export type ChatAktion =
  | AktionNavigate | AktionExpand | AktionCollapse | AktionHighlight
  | AktionCreateChild | AktionCreateTask

/** Aktionen mit Seiteneffekt: nur nach Klick (bzw. Auswahl) ausführen. */
export const AKTION_MUTIERT: ChatAktionArt[] = ['create_child', 'create_task']

/** Icon + Label je Aktionsart (Chat-Karten, Toasts). */
export const AKTION_META: Record<ChatAktionArt, { icon: string; label: string }> = {
  navigate: { icon: '🎯', label: 'Navigieren' },
  expand: { icon: '▼', label: 'Aufklappen' },
  collapse: { icon: '▶', label: 'Zuklappen' },
  create_child: { icon: '➕', label: 'Objekt erstellen' },
  create_task: { icon: '🗂', label: 'Task erstellen' },
  highlight: { icon: '⭐', label: 'Hervorheben' },
}

/** Antwort von POST /api/projekte/{id}/chat */
export interface ProjektChatAntwort {
  antwort: string
  vorgeschlagene_tasks: TaskVorschlag[]
  /** Konzept §18.5 — strukturierte Aktionen, die das Frontend ausführt. */
  aktionen: ChatAktion[]
  kontext: ProjektKontextAnzeige
  /** 'ollama-cloud' = direktes LLM, 'sidecar-a2a' = über den Hermes-Sidecar. */
  quelle: ChatQuelle
  /** Sidecar-Metadaten (nur bei quelle === 'sidecar-a2a'). */
  sidecar?: { agent: string | null; task_id: string; context_id: string }
  /** Gesetzt, wenn der Sidecar ausfiel und auf das LLM zurückgefallen wurde. */
  warnung?: string
  /** Vom Backend gefilterte, ungültige Aktionen (Diagnose, kein Fehler). */
  aktionen_verworfen?: string[]
}

/** KI-Vorschlag: der User bestätigt ihn, dann wird daraus ein Kanban-Task. */
export interface TaskVorschlag {
  titel: string
  beschreibung: string
  objekt_id: string | null
  /** Nur im Frontend: Vorschlag wurde bereits übernommen. */
  uebernommen?: boolean
}

/** Was die KI sieht (Kontext-Anzeige über dem Projekt-Chat). */
export interface ProjektKontextAnzeige {
  anzahl_objekte: number
  anzahl_tasks: number
  tokens: number
}

export interface ProjektChatEintrag {
  ts: number
  frage: string
  antwort: ProjektChatAntwort | null
  fehler?: string
}

export const STATUS_FARBE: Record<Status, string> = {
  entwurf: '#8a8f98',
  verfeinert: '#3b82f6',
  generiert: '#a855f7',
  verifiziert: '#22c55e',
}

export const TYP_ICON: Record<ObjektTyp, string> = {
  idee: '💡', attribut: '🏷️', konzept: '📝', design: '📐', prozess: '⚙️',
  entscheidungstabelle: '📋', datenmodell: '🗄️', modul: '🧩',
  code: '📜', test: '🧪',
  // EAM-Typen (konzept_julyve_005 §3.6)
  application: '🟦', it_architecture: '🏛️', run_environment: '🖥️',
  data_object: '🗄️', interface: '🟧', technical_stack: '📚',
}

/** Kurzlabel pro Typ (Tooltips, Dropdowns) — konzept/design erklären sich sonst nicht. */
export const TYP_LABEL: Record<ObjektTyp, string> = {
  idee: 'Idee', attribut: 'Attribut', konzept: 'Konzept (was?)',
  design: 'HLD (wie?)', prozess: 'Prozess', entscheidungstabelle: 'Entscheidungstabelle',
  datenmodell: 'Datenmodell', modul: 'Modul', code: 'Code', test: 'Test',
  application: 'Application', it_architecture: 'IT-Architecture',
  run_environment: 'Run Environment', data_object: 'Data Object',
  interface: 'Interface', technical_stack: 'Technical Stack',
}

/** Tooltip-Hinweis pro Typ: macht die Achse "was" (konzept) vs. "wie" (design) klar. */
export const TYP_HINWEIS: Record<ObjektTyp, string> = {
  idee: 'Idee: Wurzel-Objekt eines Projekts',
  attribut: 'Attribut: Eigenschaft oder Charakteristik',
  konzept: 'Konzept: WAS soll die App tun? (funktional, technikfrei)',
  design: 'HLD: WIE soll die App gebaut werden? (technisch)',
  prozess: 'Prozess: Ablauf / Use Case',
  entscheidungstabelle: 'Entscheidungstabelle: Bedingungen → Aktionen',
  datenmodell: 'Datenmodell: Entitäten und Beziehungen',
  modul: 'Modul: Implementierungs-Einheit',
  code: 'Code: generierter Code',
  test: 'Test: Testfall',
  application: 'EAM Application: System-of-Record (Ebene 1)',
  it_architecture: 'EAM IT-Architecture: Board-Decision (Ebene 1)',
  run_environment: 'Run Environment: Laufzeitumgebung (Ebene 0)',
  data_object: 'EAM Data Object: Geschäftsobjekt (Ebene 1)',
  interface: 'EAM Interface: Schnittstelle (Ebene 1)',
  technical_stack: 'EAM Technical Stack: erlaubte Technologien (Ebene 1)',
}

// ------------------------------------------------------------- Auth (§19.2)

/** Eingeloggter User (GET /api/auth/me — ohne Passwort-Hash). */
export interface AuthUser {
  id: string
  name: string
  email: string
  rolle: 'admin' | 'editor' | 'viewer'
  verified: boolean
  created_at: string
  phone?: string
  firma?: string
}

/** Antwort von POST /api/auth/login und /register. */
export interface AuthAntwort {
  token: string
  user: AuthUser
}

/** Antwort von POST /api/auth/register. Mit JWT (Auto-Verify) oder ohne (Mail-Flow — Verifizierung per Link nötig). */
export interface RegisterAntwort {
  user: AuthUser
  /**
   * B5-Fix: Bei Auto-Verify (KI_MAIL_ENABLED=false) gibt das Backend einen
   * JWT mit — der Account ist sofort aktiv. Fehlt das Token, kam die
   * Verifizierungs-Mail (klassischer Flow).
   */
  token?: string
}

// ------------------------------------------------------------- Projekt-Mitglieder (§19.3)

/** Einzelnes Mitglied (oder Owner) eines Projekts. */
export interface ProjektMitglied {
  user_id: string
  rolle: 'admin' | 'editor' | 'viewer'
  /** true, wenn dies der Owner ist (Owner kommt NICHT aus mitglieder-JSON). */
  owner: boolean
}

/** Antwort von GET /api/projekte/{id}/mitglieder. */
export interface ProjektMitgliederAntwort {
  projekt_id: string
  mitglieder: ProjektMitglied[]
}

// ------------------------------------------------------------ Forum (§20)

/** Forum-Kategorie (GET /api/forum/kategorien). */
export interface ForumKategorie {
  id: string
  name: string
  beschreibung: string
  created: string
  anzahl_threads: number
  letzter_post: { thread_id: string; titel: string; autor: string; ts: string } | null
}

/** Forum-Thread (GET /api/forum/threads/{id}). */
export interface ForumThread {
  id: string
  kategorie_id: string
  kategorie_name: string
  titel: string
  autor_id: string
  autor_name: string
  created: string
  modified: string
  anzahl_posts?: number
  letzter_post?: { autor: string; ts: string } | null
  posts?: ForumPost[]
}

/** Einzelner Post in einem Thread. */
export interface ForumPost {
  id: string
  thread_id: string
  autor_id: string
  autor_name: string
  inhalt: string
  created: string
  ts: string
}

/** Treffer der Forum-Volltextsuche (GET /api/forum/suche). */
export interface ForumSucheTreffer {
  typ: 'thread' | 'post'
  thread_id: string
  titel: string
  kategorie_name: string
  post_id?: string
  autor: string
  created: string
  snippet?: string
}

const TOKEN_KEY = 'ki-dev-token'

/** Gespeichertes JWT lesen (null = nicht eingeloggt). */
export function authToken(): string | null {
  try { return window.localStorage.getItem(TOKEN_KEY) } catch { return null }
}

/** JWT speichern (nach Login/Register). */
export function setAuthToken(token: string): void {
  try { window.localStorage.setItem(TOKEN_KEY, token) } catch { /* egal */ }
}

/** JWT löschen (Logout oder 401). */
export function clearAuthToken(): void {
  try { window.localStorage.removeItem(TOKEN_KEY) } catch { /* egal */ }
}

/** Authorization-Header für fetch, wenn ein Token vorhanden ist. */
export function authHeader(): Record<string, string> {
  const t = authToken()
  return t ? { Authorization: `Bearer ${t}` } : {}
}

// -------------------------------------------------------------- IDM-SSO
// Die Website leitet mit '?idm_token=<RS256-Access-JWT>' ins Studio
// (pages/api/sso/aistudio.ts). Das IDM-Token gilt ab jetzt als Bearer für
// /api/*: Das Backend (auth_middleware + backend/idm_sso.py) validiert
// RS256 via IDM-JWKS und mappt über die Email (email_bidx = gleiche Email
// = gleicher User). Der Param wird aus der URL entfernt, damit er nicht
// in Referrern/Logs weiterwandert.
export function fangeIdmSsoTokenAb(): string | null {
  if (typeof window === 'undefined') return null
  try {
    const params = new URLSearchParams(window.location.search)
    const token = params.get('idm_token')
    if (!token) return null
    setAuthToken(token)
    params.delete('idm_token')
    const rest = params.toString()
    const cleanUrl = window.location.pathname +
      (rest ? `?${rest}` : '') + window.location.hash
    window.history.replaceState({}, '', cleanUrl)
    return token
  } catch { return null }
}

// Beim Modul-Load abfangen — VOR dem ersten authToken() des App-Bootstrap.
fangeIdmSsoTokenAb()

/** Kompakte Fehlermeldung: Gateway-Antworten (z.B. Cloudflare-502/504-HTML-Seite)
 *  nicht vollständig ins UI werfen — nur Status + kurzer Hinweis bzw. 200 Zeichen.
 *  FastAPI-Errors ({detail: "..."}) werden entpackt: Der Dogfood-Test zeigte
 *  "422: {\"detail\":\"Email bereits registriert: …"}" als rohen JSON-Brocken —
 *  der Anwender soll die Meldung lesen können (Dogfood Issue 2). */
function fehlermeldung(status: number, body: string): string {
  if (/<\s*(html|!doctype)/i.test(body)) return `${status}: Gateway/Proxy-Fehler (Backend vorübergehend nicht erreichbar)`
  try {
    const j = JSON.parse(body)
    if (j && typeof j.detail === 'string' && j.detail.trim() !== '') {
      return `${status}: ${j.detail}`
    }
    if (Array.isArray(j?.detail) && j.detail.length > 0) {
      const first = j.detail[0]
      const msg = first?.msg || first?.message || JSON.stringify(first)
      return `${status}: ${msg}`
    }
  } catch { /* kein JSON — Rohtext bleibt */ }
  return `${status}: ${body.length > 200 ? body.slice(0, 200) + '…' : body}`
}

async function req<T>(pfad: string, init?: RequestInit): Promise<T> {
  const r = await fetch(pfad, {
    ...init,
    headers: { 'Content-Type': 'application/json', ...authHeader(), ...(init?.headers ?? {}) },
  })
  // 401-Interceptor: Nur für NICHT-Auth-Endpoints aufräumen (Token weg +
  // ki-auth-unauthorized → App springt in den Login). Ein gescheitertes
  // Login/Register darf die LoginDialog-Fehleranzeige NICHT überrennen —
  // sonst bleibt der Login-/Registrierungs-"Fehler stumm" (Dogfood Issue 2).
  if (r.status === 401 && !pfad.startsWith('/api/auth/')) {
    // Token ungültig/abgelaufen → aufräumen; App rendert daraufhin den Login.
    clearAuthToken()
    window.dispatchEvent(new Event('ki-auth-unauthorized'))
  }
  // v010 §06: 402 Payment Required — KI-Kontingent aufgebraucht.
  // Globaler Event für den 402-Upgrade-Dialog (BillingPage fängt ihn ab).
  if (r.status === 402) {
    const text = await r.text().catch(() => r.statusText)
    window.dispatchEvent(new CustomEvent('ki-payment-required', {
      detail: { message: fehlermeldung(402, text) }
    }))
    const text2 = await r.clone().text().catch(() => r.statusText)
    throw new Error(fehlermeldung(402, text2))
  }
  if (!r.ok) {
    const text = await r.text().catch(() => r.statusText)
    throw new Error(fehlermeldung(r.status, text))
  }
  return r.json() as Promise<T>
}

/** Wie req(), aber mit optionalem AbortSignal (v005 Sprint 5 Type-ahead).
 *  Kein 401-Logout-Event bei Abbruch — ein Abort ist kein Auth-Fehler. */
async function reqSignal<T>(pfad: string, signal?: AbortSignal): Promise<T> {
  const r = await fetch(pfad, {
    signal,
    headers: { 'Content-Type': 'application/json', ...authHeader() },
  })
  if (!r.ok) {
    const text = await r.text().catch(() => r.statusText)
    throw new Error(fehlermeldung(r.status, text))
  }
  return r.json() as Promise<T>
}

/** Text-GET mit Auth: gibt den Body als String zurück, null bei 404
 *  (Rendering-Tab / Quelldatei sind optional — 404 ist kein Fehlerfall). */
async function reqText(pfad: string): Promise<string | null> {
  const r = await fetch(pfad, { headers: authHeader() })
  if (r.status === 404) return null
  if (!r.ok) {
    const text = await r.text().catch(() => r.statusText)
    throw new Error(fehlermeldung(r.status, text))
  }
  const t = await r.text()
  return t.trim() ? t : null
}

// ----------------------------------------------------- Collab-Hook (Konzept §13)
//
// additiv zur REST-API: nach erfolgreicher Mutation wird dieselbe Op auf dem
// aktiven CollabClient (import via Getter, kein Zirkel-Import) gespiegelt.
// REST bleibt die Quelle der Wahrheit — der WS-Broadcast dient nur dazu, die
// anderen Clients sofort zu benachrichtigen, ohne auf deren Polling zu warten.
import { aktiveCollab } from './collab'

/** Sendet eine Op an den aktiven Collab-Client, falls verbunden. Kein Fehler bei fehlender Verbindung. */
function collabSenden(op: Record<string, unknown>): void {
  try { aktiveCollab()?.sendOp(op) } catch { /* Kollaboration darf REST nie blockieren */ }
}

/** Antwort von POST /api/objekte/{id}/fork (§15 Branching). */
export interface ForkAntwort {
  fork_oid: string
  original_oid: string
  variante_name: string
  erzeugt: string[]
  anzahl: number
  verschachtelt: boolean
}

/** Eintrag in der Varianten-Liste (GET /api/objekte/{id}/varianten). */
export interface VariantenInfo {
  id: string
  type: ObjektTyp
  title: string
  recommended: boolean
  variante_name: string
  variante_von: string | null
  modified: string | null
  children_anzahl: number
}

/** Antwort von POST /api/objekte/{id}/promote (§15). */
export interface PromoteAntwort {
  promotet: string
  original_oid: string
  gruppe: string[]
}

/** Ein geänderter Knoten im Struktur-Diff (§15). */
export interface VergleichGeaendert {
  pfad: string
  a: { type: string; title: string; beschreibung: string; status: string; data_keys: string[] }
  b: { type: string; title: string; beschreibung: string; status: string; data_keys: string[] }
  a_id: string
  b_id: string
  unterschiede: string[]
}

/** Antwort des Struktur-Diffs (§15): GET .../vergleiche/{oid2}. */
export interface VergleichAntwort {
  a: string
  b: string
  neu: { pfad: string; objekt: Objekt }[]
  geloescht: { pfad: string; objekt: Objekt }[]
  geaendert: VergleichGeaendert[]
  anzahl_a: number
  anzahl_b: number
}

// ------------------------------------------------------------ EAM / Drift (§3.6, §7)

/** Guardrails eines EAM-Objekts (konzept_julyve_005 §3.6). */
export interface EamGuardrails {
  stack_adopt: string[]
  stack_hold: string[]
  run_env: string
  interfaces: { name: string; protocol: string; endpoint: string }[]
  owners: { business?: string; data?: string; it?: string; ai?: string }
}

/** Ergebnis eines Drift-Checks für ein code-Objekt. */
export interface DriftErgebnis {
  drift: 'OK' | 'VIOLATION' | 'WARNING' | 'ERROR'
  violations: { type: string; detail: string }[]
  stack: string[]
  guardrails: EamGuardrails | Record<string, never>
  eam_kontext: {
    id: string
    type: string
    title: string
    via: string
  } | null
}

/** Antwort von POST /api/drift/check. */
export interface DriftCheckAntwort {
  drift: 'OK' | 'VIOLATION' | 'ERROR'
  anzahl: number
  anzahl_violations: number
  ergebnisse: DriftErgebnis[]
}

/** Antwort von POST /api/drift/check/{projekt_id}. */
export interface DriftProjektAntwort {
  drift: 'OK' | 'VIOLATION' | 'WARNING'
  anzahl_code_objekte: number
  anzahl_violations: number
  ergebnisse: (DriftErgebnis & { code_oid: string; code_title: string })[]
  projekt_id: string
  projekt_title: string
}

/** Antwort von GET /api/drift/status/{projekt_id}. */
export interface DriftStatusAntwort {
  drift: 'OK' | 'VIOLATION' | 'WARNING'
  anzahl_code_objekte: number
  anzahl_violations: number
  eam_kontext: {
    id: string
    type: string
    title: string
    via: string
  } | null
  projekt_id: string
  projekt_title: string
}

// ------------------------------------------------------------ EAM Bridge (Sprint 4.1, v005-rev2 §9.4)

/** Antwort von GET /api/eam/bridge/context/{node_id}. */
export interface BridgeKontextAntwort {
  workspace_id: string
  node: EamNode
  vererbbare_attribute: {
    run_env: string
    stack_adopt: string[]
    stack_hold: string[]
    interfaces: { id: string; name: string; protocol: string }[]
    data_objects: { id: string; name: string }[]
    owners: Record<string, string | null>
    governance: Record<string, { state: string; signed_at: string | null }>
    kritis: boolean
    gdpr_pii: boolean
  }
  linked_idee_oid: string | null
}

/** Antwort von POST /api/eam/bridge/initialize-project. */
export interface BridgeInitializeAntwort {
  idee: Objekt
  eam_node: { id: string; node_type: string; name: string }
  vererbbare_attribute: Record<string, unknown>
}

/** Antwort von POST /api/eam/bridge/sync-from-idee. */
export interface BridgeSyncAntwort {
  workspace_id: string
  eam_node_id: string
  idee_oid: string
  erzeugt: { id: string; node_type: string; name: string; quelle?: string;
             endpoints?: number; pii?: boolean }[]
  aktualisiert: { id: string; node_type: string; name?: string;
                  status_alt?: string; status_neu?: string;
                  endpoints?: number }[]
  lifecycle_aktiviert: boolean
  synced: boolean
}

/** Antwort von POST /api/drift/v2/check. */
export interface DriftV2Antwort {
  drift: 'OK' | 'VIOLATION' | 'WARNING' | 'ERROR'
  violations: { klasse: string; typ: string; artifact: string;
                detail: string; owner_pillar: string;
                deployment_block: boolean }[]
  deployment_block: boolean
  ownership_updates: Record<string, unknown>
  artefakte?: Record<string, number>
  fehler?: string
}

// ------------------------------------------------------------ EU AI Act (t_b61098f8)

/** Feld-Gruppe des AI-Act-Katalogs (Anzeige-Abschnitt im Editor). */
export interface AiActGruppe {
  id: string
  titel: string
  icon: string
  beschreibung: string
}

/** Ein AI-Act-Feld (key in properties + Metadaten für den Editor). */
export interface AiActFeld {
  key: string
  label: string
  /** 'enum' | 'text' | 'bool' | 'date' */
  typ: string
  /** Erlaubte Werte (bei Enum). */
  werte: string[]
  /** Gruppe (id aus AiActGruppe). */
  gruppe: string
  /** Spiegel-Spalte (Kern-Felder, Migration 0011) — informativ. */
  spalte: string | null
}

/** Antwort von GET /api/eam/ai-act/dashboard. */
export interface AiActDashboard {
  kpis: {
    gesamt_nodes: number
    ai_act_relevant: number
    apps: number
    risiko_gesetzt: number
    art5_verstoesse: number
    art6_indikatoren: number
    art50_pflichten: number
    annexiii_treffer: number
  }
  risiko_verteilung: { risiko: string; count: number; farbe: string }[]
  conformity_status: Record<string, number>
  fria_required: Record<string, number>
  art5: { geprueft: number; verstoesse: number }
  art6: { geprueft: number; indikatoren: number }
  art50: { geprueft: number; pflichten: number }
  annexiii: { treffer: number }
  owner_coverage: { relevant: number; mit_owner: number; prozent: number }
}

// ------------------------------------------------------------ EAM Inventory (Sprint 2.1)

/** Einzelner Knoten in der EAM-Inventory-Liste (PostgreSQL). */
export interface EamNode {
  id: string
  workspace_id: string
  node_type: string
  layer: string
  name: string
  description: string | null
  hierarchy_path: string | null
  status: string
  lx_state: string
  properties: Record<string, unknown>
  category: string | null
  na_fields: string[]
  lx_milestones: { name: string; ts: string }[]
  completion_score: number
  rev: number
  business_owner_id: string | null
  data_owner_id: string | null
  it_owner_id: string | null
  ai_owner_id: string | null
  ownership_governance: Record<string, unknown>
  /** EU AI Act Kern-Felder (Spiegel-Spalten, Migration 0011). */
  ai_act_risk?: string | null
  ai_act_status?: string | null
  ai_act_in_scope?: string | null
  ai_act_fria_required?: string | null
  ai_act_fria_status?: string | null
  /** LeanIX-Parität: neue Felder */
  business_criticality?: string | null
  application_type?: string | null
  kritis_status?: string | null
  lx_ai_usage?: string | null
  lx_ai_risk?: string | null
  lx_ai_type?: string | null
  rto?: string | null
  rpo?: string | null
  personal_data_processing?: string | null
  /** AI-Act-Triage-Meta (JSONB architecture_nodes.ai_act_meta, Migration 0016).
   *  Loose getypt — die JSONB-Struktur hat Migration-abhängige Extra-Keys. */
  ai_act_meta?: Record<string, unknown> | null
  /** PII-Klassifikation (t_e90ffc76): none | personal | special_category. */
  pii_classification?: string | null
  created_at: string
  updated_at: string
}

/** Antwort von GET /api/eam/inventory. */
export interface EamInventoryAntwort {
  items: EamNode[]
  count: number
  has_more: boolean
  next_cursor: string | null
  total_count: number
  facets: {
    by_type: Record<string, number>
    by_layer: Record<string, number>
    by_quality_seal: Record<string, number>
  }
}

// -------------------------------------------------- Dashboard Phase 1 (t_43a1c491)

/** Eine App ohne AI-Owner aus der Owner-Gap-Liste (stats/ai-act). */
export interface EamAiActOwnerGap {
  node_id: string
  workspace_id: string
  name: string
  risk_class: string
  has_it_owner: boolean
}

/** Globaler AI-Act-Triage-Zähler (GET /api/eam/stats/ai-act).
 *  Zahlen kommen hardcodiert vom Backend — keine Frontend-Berechnung. */
export interface EamAiActStats {
  total_apps: number
  classified: number
  unclassified: number
  ai_owner_count: number
  ai_owner_missing: number
  /** Feste Reihenfolge: unacceptable | high | limited | minimal | unclassified. */
  risk_distribution: Record<string, number>
  /** Top-50 Apps ohne AI-Owner (kritikalitäts-sortiert im Backend). */
  owner_gaps: EamAiActOwnerGap[]
}

/** Detailansicht eines EAM-Knotens (Full View). */
export interface EamNodeDetail {
  node: EamNode
  edges: {
    id: string
    source_id: string
    target_id: string
    source_type: string
    target_type: string
    edge_type: string
    properties: Record<string, unknown>
    created_at: string
  }[]
  ownerships: {
    id: string
    pillar: string
    owner_user_id: string
    deputy_user_id: string | null
    owning_user_group_id: string | null
    is_inherited: boolean
    inherited_from_node_id: string | null
    signoff_state: string | null
    signoff_timestamp: string | null
    signoff_comment: string | null
    valid_until: string | null
    assigned_by_user_id: string | null
    created_at: string
  }[]
  revisions: {
    id: string
    rev: number
    change_type: string
    /** Audit-Trail (t_auditrail): Feld-Diff pro Revision (Alt→Neu),
     *  NULL bei Altbestand / INSERT / DELETE. Backend kann jsonb auch als
     *  JSON-String liefern — der UI parst beide Formen. */
    patch: EamRevisionPatchFeld[] | string | null
    snapshot: Record<string, unknown>
    changed_by: string | null
    changed_at: string
  }[]
}

/** Ein geändertes Feld im Revision-patch (Backend: {feld, saeule, alt, neu}). */
export interface EamRevisionPatchFeld {
  feld: string
  /** Säule: Business / Data / IT / AI / Lifecycle / Grunddaten. */
  saeule?: string
  alt: string
  neu: string
}

/** Filter-Facetten (Sidebar). */
export interface EamFacets {
  by_type: Record<string, number>
  by_layer: Record<string, number>
  by_quality_seal: Record<string, number>
  by_owner: Record<string, number>
  /** B7-Fix: Owner-UUID → Anzeigename (Sidebar zeigt Namen statt UUID). */
  by_owner_names?: Record<string, string>
  by_lifecycle: Record<string, number>
  by_ai_act_risk?: Record<string, number>
  total_count: number
}

/** Request-Body POST /api/eam/nodes. */
export interface EamNodeCreate {
  workspace_id: string
  node_type: string
  layer: string
  name: string
  description?: string
  hierarchy_path?: string
  status?: string
  properties?: Record<string, unknown>
  category?: string
  business_criticality?: string
  application_type?: string
  kritis_status?: string
  lx_ai_usage?: string
  lx_ai_risk?: string
  lx_ai_type?: string
  rto?: string
  rpo?: string
  personal_data_processing?: string
}

/** PATCH-Body für EAM-Knoten (rev = optimistic concurrency). */
export interface EamNodeUpdate {
  rev: number
  name?: string
  description?: string
  status?: string
  lx_state?: string
  properties?: Record<string, unknown>
  category?: string
  business_criticality?: string
  application_type?: string
  kritis_status?: string
  lx_ai_usage?: string
  lx_ai_risk?: string
  lx_ai_type?: string
  rto?: string
  rpo?: string
  personal_data_processing?: string
  /** PII-Klassifikation (t_e90ffc76): none | personal | special_category. */
  pii_classification?: string
  na_fields?: string[]
  lx_milestones?: { name: string; ts: string }[]
  completed_score?: number
  /** Triage-Meta (Migration 0016, t_015bc73e): Partial-Update, Alt-Felder
   *  bleiben erhalten, wenn der Payload sie weglässt. Form entspricht
   *  backend/models.py EamAiActMeta (extra=forbid). */
  ai_act_meta?: {
    is_ai_system?: boolean
    /** Einer aus unacceptable | high | limited | minimal. */
    risk_class?: 'unacceptable' | 'high' | 'limited' | 'minimal'
    conformity_status?: 'not_started' | 'in_progress' | 'completed' | 'not_applicable'
    fria_status?: 'required' | 'in_progress' | 'completed' | 'not_required'
    post_market_monitoring?: boolean
    annex_iii_category?: 'biometrics' | 'critical_infra' | 'employment' | 'credit_scoring'
  }
}

/** Antwort von GET /api/eam/ownerships/{node_id}. */
export interface EamOwnershipAntwort {
  node_id: string
  fast_path: {
    business_owner_id: string | null
    data_owner_id: string | null
    it_owner_id: string | null
    ai_owner_id: string | null
    ownership_governance: Record<string, unknown>
  }
  /** B7-Muster: Owner-UUID → Anzeigename (Full View zeigt Namen statt UUID). */
  owner_names?: Record<string, string>
  /** Wählbare Owner für die Edit-Selects (Workspace-Members ∪ bekannte Owner). */
  owner_options?: { id: string; name: string }[]
  assignments: {
    id: string
    pillar: string
    owner_user_id: string
    deputy_user_id: string | null
    owning_user_group_id: string | null
    is_inherited: boolean
    inherited_from_node_id: string | null
    signoff_state: string | null
    signoff_timestamp: string | null
    signoff_comment: string | null
    valid_until: string | null
    assigned_by_user_id: string | null
    created_at: string
  }[]
}

/** Antwort von POST /api/eam/nodes/{node_id}/owners (Pillar-POST). */
export interface EamOwnerPostAntwort {
  id: string
  workspace_id: string
  node_id: string
  pillar: string
  owner_user_id: string
  deputy_user_id: string | null
  is_inherited: boolean
  signoff_state: string | null
  assigned_by_user_id: string | null
  created_at: string
}

/** Antwort von GET /api/eam/quality-seal/{node_id}. */
export interface EamQualitySeal {
  node_id: string
  lx_state: string
  completion_score: number
  na_fields: string[]
  business_owner_id: string | null
  it_owner_id: string | null
  data_owner_id: string | null
  ai_owner_id: string | null
}

/** Antwort von PATCH /api/eam/quality-seal/{node_id}. */
export interface EamQualitySealPatch {
  id: string
  lx_state: string
  rev: number
}

/** Ein Eintrag im Report-Katalog (GET /api/eam/reports) — von Reports.tsx genutzt. */
export interface ReportKatalogEintrag {
  id: string
  label: string
  kategorie: string
  beschreibung: string
  icon: string
  chart_typ: string
}

/**
 * Ein Treffer von GET /api/eam/search (v005 Sprint 5: Global Search Bar).
 *
 * Schlanke Projektion auf die Dropdown-Felder (kein Voll-EamNode) — das
 * Backend liefert nur die Spalten, die die Suchbar rendert/sortiert:
 * id, node_type, layer, name, description, status, lx_state, hierarchy_path,
 * similarity_score. Der Rest des EamNode-Profils lädt der Full View eh nach.
 */
export interface EamSearchItem {
  id: string
  workspace_id: string
  node_type: string
  layer: string
  name: string
  description: string | null
  status: string
  lx_state: string
  hierarchy_path: string | null
  /** nlevel(hierarchy_path): 2=Ebene 0 Infra, 3=Ebene 1 EAM, 4=Ebene 2 KI. */
  pfad_tiefe: number | null
  similarity_score: number
  completion_score: number
  rev: number
}

/** Antwort von GET /api/eam/search. */
export interface EamSearchAntwort {
  query: string
  count: number
  items: EamSearchItem[]
}

// ------------------------------------------------------------ EAM Diagrams (Sprint 3.2)

/** Ein Knoten im EAM-Graph (Blast Radius / Data Flow). */
export interface EamGraphKnoten {
  id: string
  node_type: string
  layer: string
  name: string
  status: string
  /** BFS-Tiefe vom Startknoten (0 = Wurzel). */
  depth: number
}

/** Eine Kante im EAM-Graph. */
export interface EamGraphKante {
  id: string
  source: string
  target: string
  source_type: string
  target_type: string
  edge_type: string
  properties: Record<string, unknown>
}

/** Antwort von GET /api/eam/graph/{node_id}. */
export interface EamGraphAntwort {
  root_id: string
  depth: number
  direction: string
  node_count: number
  edge_count: number
  truncated: boolean
  nodes: EamGraphKnoten[]
  edges: EamGraphKante[]
}

// ------------------------------------------------------------ Landscape Explorer

/** Ein Knoten im Landscape-Tree (GET /api/landscape). */
export interface LandscapeKnoten {
  id: string
  name: string
  node_type: string
  status: string | null
  children: LandscapeKnoten[]
  has_children: boolean
}

/** Antwort von GET /api/landscape. */
export interface LandscapeAntwort {
  workspace_id: string
  name: string
  wurzel: LandscapeKnoten
  /** Phase 2: Prozess↔App/ITC-Verbindungen (relProcessTo*) als Querkanten. */
  verbindungen?: { source: string; target: string; edge_type: string;
                   target_name?: string }[]
  anzahl: number
  stats: {
    business_capabilities: number
    applications: number
    it_components: number
    interfaces: number
    providers: number
    /** seit Backend Phase 2 verfügbar — defensive `?? 0` im UI. */
    processes?: number
    ideas: number
  }
}

// ------------------------------------------------------------ EAM Health

/** Health-Status einer Application (GET /api/eam/health). */
export type EamHealthStatus = 'healthy' | 'degraded' | 'down' | 'unknown'

/** Health-Eintrag je Application: Erreichbarkeit + Latenz + Zeitpunkt. */
export interface EamHealthEintrag {
  status: EamHealthStatus
  latency_ms: number
  last_check: string
}

/** Antwort von GET /api/eam/health: {app_id: Eintrag} — nur Applications. */
export type EamHealthAntwort = Record<string, EamHealthEintrag>

/** Ein Eintrag der API-Key-Liste (GET /api/auth/api-keys) — KEIN Klartext. */
export interface ApiKeyInfo {
  id: string
  name: string
  key_prefix: string
  mcp_enabled: boolean
  expires_at: string | null
  last_used_at: string | null
  revoked_at: string | null
  created_at: string
  workspace_id: string
  workspace_name?: string | null
}

/** Antwort von GET /api/auth/api-keys. */
export interface ApiKeyListe {
  keys: ApiKeyInfo[]
  anzahl: number
}

/** Antwort von POST /api/auth/api-keys — Klartext 'token' nur JETZT sichtbar. */
export interface ApiKeyErstellt {
  id: string
  name: string
  key_prefix: string
  mcp_enabled: boolean
  expires_at: string
  created_at: string
  workspace_id: string
  role?: string
  token: string
}

// ============================================ Workspace-Verwaltung (Phase 3, Task 3.1/3.2)

/** Ein Mitglied eines Workspaces (GET /api/auth/workspaces/{id}/members). */
export interface WorkspaceMember {
  user_id: string
  email: string | null
  name: string | null
  user_rolle?: string | null
  member_role: 'admin' | 'member' | 'viewer'
  status: 'aktiv' | 'eingeladen'
  invited_at: string | null
  accepted_at: string | null
  api_keys_count: number
  /** B7-Muster: vom Backend aufgelöster Anzeigenamen (workspace_mgmt). */
  display_name?: string | null
}

/** Antwort von GET /api/auth/workspaces/{id}/members. */
export interface WorkspaceMembersAntwort {
  members: WorkspaceMember[]
  anzahl: number
}

// Phase 3 Feature 5 (Rollen-Delegation): GET/PUT /api/workspaces/members

/** Member-Zeile aus GET /api/workspaces/members (Rollen-Delegation-View +
 *  Invite-Lifecycle, Konzept v009 Kapitel 15 / Migration 0024). */
export interface WorkspaceDelegationsMember {
  user_id: string
  membership_id?: string | null
  email?: string | null
  name?: string | null
  user_rolle?: string | null
  member_role: string
  status: 'aktiv' | 'eingeladen' | 'abgelaufen' | 'widerrufen' | string
  invited_at?: string | null
  accepted_at?: string | null
  joined_at?: string | null
  invite_expires_at?: string | null
  api_keys_count?: number
  display_name?: string | null
  /** True, wenn die Zeile ein IDM-geborener User ist (S2S-Nachfuellung). */
  idm_user?: boolean
}

/** Antwort von GET /api/workspaces/members?workspace_id=... (Feature 5). */
export interface WorkspaceMembersRollenAntwort {
  workspace_id: string
  workspace_name?: string | null
  owner_user_id: string
  ist_owner: boolean
  /** Eigene Invite-faehige Rolle des Callers (owner | admin | user | viewer). */
  meine_rolle?: string | null
  /** True wenn der Caller einladen darf (owner/admin, Konzept Kap. 15). */
  kann_einladen?: boolean
  rollen: string[]
  members: WorkspaceDelegationsMember[]
  anzahl: number
}

// ------------------------- Workspace-Invite (Konzept v009 Kapitel 15)

/** Antwort von POST /api/workspaces/{id}/members/invite. */
export interface WorkspaceInviteV2Antwort {
  membership_id: string
  user_id: string
  workspace_id: string
  email: string
  name?: string | null
  role: string
  status: string
  invited_at?: string | null
  invite_expires_at?: string | null
  joined_at?: string | null
  pfad?: string | null
  mail_queue_id?: string | null
}

/** Antwort von GET /api/auth/invite/verify (Pre-Verify, nie invalidierend). */
export interface InviteVorschauAntwort {
  valid: boolean
  grund?: string
  requires_password_setup?: boolean
  masked_email?: string
  name?: string | null
  workspace_id?: string
  workspace_name?: string | null
  role?: string
  invited_at?: string | null
  invite_expires_at?: string | null
}

/** Antwort von POST /api/auth/invite/accept (Studio-Session inklusive). */
export interface InviteAcceptAntwort {
  status: string
  member_id?: string
  workspace_id: string
  workspace_name?: string | null
  role?: string
  token?: string | null
  user?: { id: string; name: string; email: string; rolle?: string }
}

/** Workspace-Metadaten (GET/PATCH /api/auth/workspaces/{id}). */
export interface WorkspaceInfo {
  id: string
  name: string
  schema_name: string | null
  owner_user_id?: string | null
  tier: string
  tier_status: string
  credits_total: number
  credits_remaining: number
  credits_reset_day: number
  stripe_customer_id?: string | null
  stripe_subscription_id?: string | null
  created_at?: string | null
}

/** Antwort von GET /api/auth/workspaces/{id} (ist_admin steuert das UI). */
export interface WorkspaceInfoAntwort {
  workspace: WorkspaceInfo
  ist_admin: boolean
}

/** Ein Punkt der Usage-Zeitserie (GET /api/auth/workspaces/{id}/usage). */
export interface UsageTag {
  tag: string
  total_tokens: number
  calls: number
}

/** Antwort von GET /api/auth/workspaces/{id}/usage. */
export interface WorkspaceUsageAntwort {
  workspace_id: string
  tage: number
  tage_series: UsageTag[]
}

/** v010 §06: Credit-Kontingent-Status (GET /api/auth/workspaces/{id}/credits). */
export interface WorkspaceCredits {
  tier: string
  monthly_remaining: number
  topup_remaining: number
  monthly_total: number
  verbraucht_eur: number
  verbraucht_tokens: number
  anzahl_buchungen: number
  reset_date: string | null
  total_remaining: number
}

/** v010 §06: Admin-Usage-Zeile (GET /api/admin/usage). */
export interface AdminUsageWorkspace {
  workspace_id: string
  workspace_name: string
  tier: string
  owner_user_id: string | null
  monthly_remaining: number
  topup_remaining: number
  monthly_total: number
  verbraucht_eur: number
  verbraucht_tokens: number
  anzahl_buchungen: number
}

/** GET /api/auth/workspaces/{id}/lifecycle — Lifecycle-Status (Phase 4). */
export interface WorkspaceLifecycleMail {
  etappe: number
  sent_at: string | null
  mail_to: string | null
  mail_subject: string | null
  error: string | null
}

export interface WorkspaceLifecycleAntwort {
  workspace_id: string
  tier_status: string
  canceled_at: string | null
  schonfrist_rest_tage: number | null
  read_only: boolean
  reminder_mails: WorkspaceLifecycleMail[]
  export_endpunkt: string
}

/** Antwort von POST /api/auth/workspaces/{id}/invite. */
export interface WorkspaceInviteAntwort {
  workspace_id: string
  email: string
  name?: string | null
  role: string
  status: string
  user_id?: string | null
  invitation_id?: string | null
  invited_at?: string | null
  accepted_at?: string | null
  invite_token?: string | null
  mail_versendet?: boolean
}

// ==================================================== Workspace-Management (v008, UserMenu)

/** Ein Workspace in der Verwaltungsliste (GET /api/workspaces). */
export interface WorkspaceListItem {
  id: string
  name: string
  tier: string
  tier_status?: string | null
  schema_name?: string | null
  owner_user_id?: string | null
  /** Membership-Rolle des aktuellen Users ('viewer' bei Public). */
  role?: string | null
  credits_total?: number | null
  credits_remaining?: number | null
  /** Aktive (nicht soft-deleted) architecture_nodes im Workspace-Schema. */
  node_count: number
  created_at?: string | null
}

/** Antwort von GET /api/workspaces. */
export interface WorkspaceListeAntwort {
  workspaces: WorkspaceListItem[]
  anzahl: number
}

/** Antwort von POST /api/workspaces (201 — Workspace + Schema + Owner-Membership). */
export interface WorkspaceErstelltAntwort {
  id: string
  name: string
  schema_name: string
  owner_user_id: string
  tier: string
  tier_status: string
  credits_total: number
  credits_remaining: number
}

/** Antwort von DELETE /api/workspaces/{id} (Hard-Delete + DROP SCHEMA CASCADE). */
export interface WorkspaceLoeschAntwort {
  status: string
  workspace_id: string
  name: string | null
  schema_name: string | null
  schema_gedroppt: boolean
}

// ------------------------------------------------------------ Prozess-Editor (v007 Phase 1)

/** BPMN-artige Knotentypen des Prozess-Editors (Konzept §4.1 — genau 6 im MVP). */
export type ProcessNodeType =
  | 'startEvent' | 'endEvent' | 'userTask' | 'serviceTask'
  | 'exclusiveGateway' | 'parallelGateway'

/** Ein Graph-Knoten in properties.process_graph (Konzept §3.4). */
export interface ProcessGraphNode {
  id: string
  type: ProcessNodeType
  label: string
  position: { x: number; y: number }
  /** Annotationen: { trigger }, { assignee_role }, { beschreibung }, … */
  data?: Record<string, unknown>
}

/** Eine Sequence-Flow-Kante im Graph (Konzept §3.4). */
export interface ProcessGraphEdge {
  id: string
  source: string
  target: string
  type: 'sequenceFlow'
  label?: string
}

/** properties.process_graph als JSONB-Envelope (Konzept §3.4). */
export interface ProcessGraph {
  schema_version: number
  nodes: ProcessGraphNode[]
  edges: ProcessGraphEdge[]
  /** Phase 2: Freitext-Meta (z. B. Owner-Name, wenn Members-API fehlt). */
  meta?: { owner?: string }
}

/** Listeneintrag von GET /api/eam/processes (node_type='Process', L1). */
export interface ProcessListItem {
  id: string
  workspace_id: string
  name: string
  description: string | null
  status: string
  lx_state: string
  /** main | sub | supporting (Konzept §3.2, englische Werte — S−9). */
  category: string | null
  rev: number
  business_owner_id: string | null
  node_count: number
  edge_count: number
  has_graph: boolean
  created_at: string
  updated_at: string
}

/** Antwort von GET /api/eam/processes. */
export interface ProcessListAntwort {
  items: ProcessListItem[]
  count: number
}

/** Antwort von GET/POST/PATCH /api/eam/processes(/…) — Node + Graph. */
export interface ProcessDetail {
  node: EamNode
  process_graph: ProcessGraph
}

// ------------------------------------------------------------ Compliance Phase 2 ('Secure by Design' v1.1)

/** EU-AI-Act-Risikoklasse (Backend ai_act_triage: RISK_*-Konstanten). */
export type AiActRisk = 'unacceptable' | 'high_risk' | 'limited_risk' | 'minimal_risk'

/** Antwort von POST /api/compliance/ai-act-triage (Phase 2B Triage-Wizard). */
export interface AiActTriageResult {
  risk_category: AiActRisk
  /** Phase-1-Kompatibilitaet (identisch zu risk_category). */
  risk_class: AiActRisk
  category: string
  category_label?: string
  annex_reference?: string
  measures: string[]
  hint: string
  matched_signals: string[]
  matched_categories?: string[]
}

/** PII-Feld aus POST /api/compliance/pre-check (Phase 1 Vertrag). */
export interface CompliancePreFeld {
  field: string
  term: string
  classification: 'public' | 'personal' | 'special_category' | 'secret'
  label: string
  layer0_action: string
}

/** Antwort von POST /api/compliance/pre-check (Phase 1). */
export interface CompliancePreCheckAntwort {
  fields: CompliancePreFeld[]
  classification_counts: Record<string, number>
  badges: { id: string; icon: string; label: string }[]
  ai_act_triage: AiActTriageResult
  note_dsgvo: string
  note_et: string
}

/** Eintrag aus GET /api/compliance/audit-log — Actor NUR als pseudonymisierte
 *  user_id-UUID, nie Klarnamen (Saeule 4). */
export interface ComplianceAuditEintrag {
  timestamp: string
  workspace_id: string
  actor_id: string
  action: string
  severity: string
  details?: unknown
}

/** Antwort von GET /api/compliance/audit-log. */
export interface ComplianceAuditLogAntwort {
  workspace_id: string
  count: number
  entries: ComplianceAuditEintrag[]
  note: string
}

/** Antwort von POST /api/compliance/rls-preview (Saeule 6, NUR Preview).
 *  sql/listener sind Datei-Mappings wie beim Eben-2-Artefakt. */
export interface RlsPreviewAntwort {
  workspace_id: string
  tables: string[]
  tenant_entities: unknown[]
  policies: unknown[]
  sql: Record<string, string>
  listener: Record<string, string>
  query_filters: unknown[]
  warnings: unknown[]
  note_dsgvo: string
  note_rls: string
}

/** Zeitschaetzung des Migration-Agenten (Backend schaetzung-Dict). */
export interface MigrationZeitschaetzung {
  row_count?: number
  fields?: number
  estimated_seconds?: number
  estimated_minutes?: number
  throughput_rows_per_second?: number
  batches?: number
  batch_size?: number
}

/** Input von POST /api/compliance/migrate (Saeule 7). */
export interface MigrationStartAnfrage {
  workspace_id: string
  app_id: string
  /** ^[a-zA-Z_][a-zA-Z0-9_]*$ — kein SQL-Ident-Whitelisting umgehen. */
  table_name: string
  fields: string[]
  /** true (Default) = nur Plan zeigen, nichts aendern. */
  dry_run?: boolean
}

/** Antwort von POST /api/compliance/migrate (Plan bzw. laufende Migration). */
export interface MigrationPlanAntwort {
  migration_id: string
  status: string
  progress: number
  dry_run: boolean
  workspace_id: string
  app_id: string
  table_name: string
  fields: string[]
  estimated_time: MigrationZeitschaetzung | null
  steps: unknown[]
  status_url?: string
  note?: string
}

/** Antwort von GET /api/compliance/migrate/:id (Progress/Auto-Rollback). */
export interface MigrationStatusAntwort {
  migration_id: string
  status: string
  progress: number
  dry_run: boolean
  rows_done: number
  rows_total: number
  batches_done: number
  estimated_time: MigrationZeitschaetzung | null
  estimated_remaining_seconds: number | null
  errors: string[]
  rolled_back_steps: unknown[]
  started_at: string | null
  finished_at: string | null
  table_name: string | null
  crypto_shredding_owner: string | null
}

/** Antwort von GET /api/compliance/kms-status (KEK/DEK-Envelope). */
export interface KmsStatus {
  available?: boolean
  error?: string
  algorithm?: string | null
  active_version?: number | string | null
  created_at?: string | null
  rotated_at?: string | null
  rotation_days?: number
  rotation_due?: boolean
  key_dir?: string
  worker_running?: boolean
  dek_owners?: number
  note?: string
}

/** Input von POST /api/compliance/approval/prepare (Saeule 3). */
export interface ApprovalPrepareAnfrage {
  workspace_id?: string
  app_id?: string
  /** ODDS-Spec (julyve.odds/v1) — wird gegen die Guardrails geprueft. */
  spec: Record<string, unknown>
  checks?: Record<string, unknown> | null
  description?: string | null
  health_probe?: Record<string, unknown> | null
}

/** Plan (prepare/approve/status) — _oeffentliche_plan_zusammenfassung + prepare-Erweiterungen. */
export interface ApprovalPlanAntwort {
  approval_token: string
  workspace_id?: string | null
  app_id?: string | null
  description?: string | null
  artifact_ref?: string | null
  spec_hash?: string | null
  checks?: Record<string, unknown>
  status?: string
  deployment_id?: string | null
  created_at?: string | null
  totp?: { algo?: string; step_s?: number; digits?: number; fenster?: number } | null
  history?: unknown[]
  /** prepare-Erweiterungen (voller Plan). */
  spec?: Record<string, unknown>
  health_probe?: Record<string, unknown> | null
  created_by_pseudonym?: string
  deployment_instance_draft?: Record<string, unknown>
}

/** Input von POST /api/compliance/approval/rollback (Auto- oder manuell). */
export interface ApprovalRollbackAnfrage {
  id: string
  trigger?: string
}

/** Antwort von POST /api/compliance/approval/rollback. */
export interface ApprovalRollbackAntwort extends ApprovalPlanAntwort {
  auto_rollback?: boolean
}

/** CycloneDX-1.5-Komponente (Teilmenge). */
export interface SbomKomponente {
  type?: string
  name?: string
  version?: string
  'bom-ref'?: string
  purl?: string
}

/** CycloneDX-1.5-Dokument (Teilmenge). */
export interface SbomDokument {
  bomFormat?: string
  specVersion?: string
  serialNumber?: string
  version?: number
  metadata?: Record<string, unknown>
  components?: SbomKomponente[]
}

/** Antwort von GET /api/compliance/sbom?app_id=... (generiert on-demand). */
export interface SbomAntwort {
  app_id: string
  stored?: boolean
  pfad?: string
  component_count?: number
  bom?: SbomDokument
}

// ---------------------------------------- Compliance Phase 2C (Backend-Persistenz Tier 2/3)

/** Tier-2-Preset (Backend-Vertrag compliance_config, wie complianceShared
 *  PresetKey — hier lokal, da complianceShared aus api.ts importiert). */
export type CompliancePreset = 'logistik' | 'pharma' | 'finanzen' | 'custom'

/** Zeile aus GET/PUT /api/compliance/config — julyve_enterprise.
 *  compliance_config (Migration 0019, Phase 2C). custom_rules sind nur
 *  bekannte Baustein-IDs (Tier-3-Katalog, kein Freitext). */
export interface ComplianceConfig {
  workspace_id: string
  preset: CompliancePreset
  custom_rules: string[]
  updated_by: string | null
  updated_at: string | null
  created_at?: string | null
  source?: 'backend'
  note_dsgvo?: string
  note_custom_rules?: string
  note_audit?: string
}

export const api = {
  // ------------------------------------------------------------ Auth (§19.2)

  /** EAM-Kante anlegen (POST /api/eam/edges, 201). Phase 2 erzeugt daraus
   *  Prozess-Verknüpfungen: edge_type relProcessToApplication|relProcessToITComponent. */
  eamEdgeNeu: (data: { workspace_id: string; source_id: string; target_id: string;
                       edge_type: string; properties?: Record<string, unknown> }) =>
    req<Record<string, unknown>>('/api/eam/edges', {
      method: 'POST', body: JSON.stringify(data),
    }),

  /** EAM-Kante soft-löschen (DELETE /api/eam/edges/{id}) — Entlinken. */
  eamEdgeLoeschen: (edgeId: string, workspaceId: string) =>
    req<{ geloescht: boolean; id: string; edge_type: string }>(
      `/api/eam/edges/${encodeURIComponent(edgeId)}?workspace_id=${encodeURIComponent(workspaceId)}`,
      { method: 'DELETE' }),

  /** POST /api/auth/login — Email + Passwort → JWT + User. */
  authLogin: (email: string, password: string) =>
    req<AuthAntwort>('/api/auth/login', {
      method: 'POST', body: JSON.stringify({ email, password }),
    }),
  /** POST /api/auth/register — Name + Email + Passwort → User + verify_token (201, KEIN JWT). */
  authRegister: (name: string, email: string, password: string,
    schutz?: { website?: string; form_started_at?: number; altcha?: string }) =>
    req<RegisterAntwort>('/api/auth/register', {
      method: 'POST', body: JSON.stringify({ name, email, password, ...schutz }),
    }),
  /** GET /api/auth/config — öffentliche Client-Konfiguration (captcha_enabled). */
  authConfig: () => req<{ captcha_enabled: boolean }>('/api/auth/config'),
  /** GET /api/auth/captcha-challenge — ALTCHA-kompatible PoW-Challenge (nur bei captcha_enabled). */
  authCaptchaChallenge: () => req<{
    algorithm: string; challenge: string; maxnumber: number; salt: string; signature: string
  }>('/api/auth/captcha-challenge'),
  /** GET /api/auth/verify?token=... — Verifizierungs-Link prüfen → JWT + User. */
  authVerify: (token: string) =>
    req<AuthAntwort>(`/api/auth/verify?token=${encodeURIComponent(token)}`),
  /** GET /api/auth/sso — SSO via julyve_user Cookie (auto-login von julyve.de). */
  authSso: () => req<AuthAntwort>('/api/auth/sso'),
  /** GET /api/auth/bff — OIDC-BFF-Session-Status (aistudio_session-Cookie,
   *  Konzept v009 Kapitel 16): {user} oder 401. Das Frontend speichert kein
   *  Rohtoken mehr — die Session lebt serverseitig im Redis. */
  // Konzept v010 16.6.2a (Token-Regel OIDC-Modus): keine token-Rueckgabe mehr —
  // die OIDC-Session lebt ausschliesslich im httpOnly aistudio_session-Cookie.
  authBffMe: () => req<{ user: AuthUser; authentication?: string }>('/api/auth/bff', { cache: 'no-store' }),
  /** GET /api/auth/me — aktuellen User zum Token laden (401 wenn ungültig). */
  authMe: () => req<{ user: AuthUser }>('/api/auth/me', { cache: 'no-store' }),

  // ------------------------------------------------------ API-Keys (Phase 2)

  /** POST /api/auth/api-keys — Key generieren (Klartext NUR in dieser Antwort). */
  apiKeyErstellen: (name: string, mcpEnabled: boolean, expiresAt: string | null) =>
    req<ApiKeyErstellt>('/api/auth/api-keys', {
      method: 'POST',
      body: JSON.stringify({ name, mcp_enabled: mcpEnabled, expires_at: expiresAt }),
    }),
  /** GET /api/auth/api-keys — Keys des Users (KEIN Klartext, nur key_prefix). */
  apiKeys: () => req<ApiKeyListe>('/api/auth/api-keys'),
  /** DELETE /api/auth/api-keys/{id} — Key widerrufen (revoked_at = now()). */
  apiKeyLoeschen: (keyId: string) =>
    req<{ status: string; key_id: string }>(`/api/auth/api-keys/${encodeURIComponent(keyId)}`, {
      method: 'DELETE',
    }),

  // ------------------------------------------- Workspace-Verwaltung (Phase 3)

  /** GET /api/auth/workspaces/{id} — Workspace-Info (alle Member; Admin-Details für Admins). */
  workspaceInfo: (workspaceId: string) =>
    req<WorkspaceInfoAntwort>(`/api/auth/workspaces/${encodeURIComponent(workspaceId)}`),

  /** PATCH /api/auth/workspaces/{id} — Workspace-Name ändern (Admin). */
  workspaceUmbenennen: (workspaceId: string, name: string) =>
    req<{ workspace: WorkspaceInfo }>(`/api/auth/workspaces/${encodeURIComponent(workspaceId)}`, {
      method: 'PATCH', body: JSON.stringify({ name }),
    }),

  /** GET /api/auth/workspaces/{id}/members — Mitgliederliste (NUR Admin). */
  workspaceMembers: (workspaceId: string) =>
    req<WorkspaceMembersAntwort>(
      `/api/auth/workspaces/${encodeURIComponent(workspaceId)}/members`),

  /** POST /api/auth/workspaces/{id}/invite — User einladen (E-Mail + Rolle). */
  workspaceEinladen: (workspaceId: string, email: string, role: string, tokenImResponse: boolean) =>
    req<WorkspaceInviteAntwort>(
      `/api/auth/workspaces/${encodeURIComponent(workspaceId)}/invite`, {
      method: 'POST',
      body: JSON.stringify({ email, role, token_im_response: tokenImResponse }),
    }),

  /** POST /api/auth/workspaces/{id}/einladung/annehmen — eigene Einladung annehmen.
   *  Bearer = normales JWT (Fall B) ODER Invite-Token (Fall A) — daher NICHT
   *  über req() (das setzt den Login-Token), sondern mit explizitem Header. */
  einladungAnnehmen: (workspaceId: string, inviteToken: string | null) =>
    req<{ status: string; role?: string; weg?: string }>(
      `/api/auth/workspaces/${encodeURIComponent(workspaceId)}/einladung/annehmen`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${inviteToken ?? authToken() ?? ''}`,
      },
    }),

  /** PATCH /api/auth/workspaces/{id}/members/{userId} — Rolle ändern (Admin). */
  workspaceRolleSetzen: (workspaceId: string, userId: string, role: string) =>
    req<{ status: string; role: string }>(
      `/api/auth/workspaces/${encodeURIComponent(workspaceId)}/members/${encodeURIComponent(userId)}`,
      { method: 'PATCH', body: JSON.stringify({ role }) }),

  // Phase 3 Feature 5 (Rollen-Delegation):
  /** GET /api/workspaces/members?workspace_id=... — Mitgliederliste MIT Rollen. */
  workspaceMembersRollen: (workspaceId: string) =>
    req<WorkspaceMembersRollenAntwort>(
      `/api/workspaces/members?workspace_id=${encodeURIComponent(workspaceId)}`),

  /** PUT /api/workspaces/members/{memberId}?workspace_id=... — Rolle ändern (NUR Owner). */
  workspaceRolleDelegieren: (workspaceId: string, memberId: string, role: string) =>
    req<{ status: string; role: string; user_id?: string }>(
      `/api/workspaces/members/${encodeURIComponent(memberId)}?workspace_id=${encodeURIComponent(workspaceId)}`,
      { method: 'PUT', body: JSON.stringify({ role }) }),

  // ------------------------- Workspace-Invite (Konzept v009 Kapitel 15)

  /** POST /api/workspaces/{id}/members/invite — Mitglied einladen
   *  (RBAC R-01..R-11 serverseitig; IDM JML-Join-Delegation, 72h-Link-Mail). */
  workspaceMemberEinladen: (
    workspaceId: string, email: string, role: 'viewer' | 'user' | 'admin',
    name?: string) =>
    req<WorkspaceInviteV2Antwort>(
      `/api/workspaces/${encodeURIComponent(workspaceId)}/members/invite`, {
      method: 'POST',
      body: JSON.stringify({ email, role, name: name ?? null }),
    }),

  /** POST /api/workspaces/{id}/members/{memberId}/resend-invite —
   *  Einladung erneut senden (frischer 72h-Token; max 3/24h/Membership). */
  workspaceInviteResend: (workspaceId: string, memberId: string) =>
    req<{ status: string; membership_id: string; invite_expires_at?: string | null }>(
      `/api/workspaces/${encodeURIComponent(workspaceId)}/members/` +
      `${encodeURIComponent(memberId)}/resend-invite`,
      { method: 'POST' }),

  /** DELETE /api/workspaces/{id}/members/{userId} — Einladung widerrufen /
   *  Mitglied entfernen (Status-Badge 'widerrufen' via Membership-Revoke). */
  workspaceMemberWiderrufen: (workspaceId: string, userId: string) =>
    req<{ status: string; user_id?: string }>(
      `/api/workspaces/${encodeURIComponent(workspaceId)}/members/` +
      `${encodeURIComponent(userId)}`,
      { method: 'DELETE' }),

  /** GET /api/auth/invite/verify?token=... — Pre-Verify (masked_email,
   *  requires_password_setup; GET invalidiert den Token NIEMALS). */
  inviteAnfrageVerifizieren: (token: string) =>
    req<InviteVorschauAntwort>(
      `/api/auth/invite/verify?token=${encodeURIComponent(token)}`),

  /** POST /api/auth/invite/accept — Token einloesen + Passwort setzen
   *  (Pfad A) bzw. Pfad-B-Bestaetigung; liefert Studio-Session + Workspace. */
  inviteAkzeptieren: (token: string, password: string, name?: string | null) =>
    req<InviteAcceptAntwort>('/api/auth/invite/accept', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ token, password, name: name ?? null }),
    }),

  /** GET /api/auth/workspaces/{id}/usage?tage=N — Tokens pro Tag (Chart). */
  workspaceUsage: (workspaceId: string, tage: number) =>
    req<WorkspaceUsageAntwort>(
      `/api/auth/workspaces/${encodeURIComponent(workspaceId)}/usage?tage=${tage}`),

  /** v010 §06: GET /api/auth/workspaces/{id}/credits — Kontingent-Balken. */
  workspaceCredits: (workspaceId: string) =>
    req<WorkspaceCredits>(
      `/api/auth/workspaces/${encodeURIComponent(workspaceId)}/credits`),

  /** v010 §06: GET /api/admin/usage — kumulierter Verbrauch (Admin-Sicht). */
  adminUsage: () =>
    req<{ workspaces: AdminUsageWorkspace[] }>('/api/admin/usage'),

  // ------------------------------------------- Workspace-Lifecycle (Phase 4)

  /** GET /api/auth/workspaces/{id}/lifecycle — Read-Only-Status, Schonfrist,
   *  versendete Reminder-Etappen (Konzept v006 04_multi_tenant.md §9.3). */
  workspaceLifecycle: (workspaceId: string) =>
    req<WorkspaceLifecycleAntwort>(
      `/api/auth/workspaces/${encodeURIComponent(workspaceId)}/lifecycle`),

  /** GET /api/eam/export?workspace_id={id} — JSON-Voll-Export aller EAM-Daten
   *  (nodes + edges + ownership + subscriptions). Download als Datei. */
  eamExport: async (workspaceId: string): Promise<void> => {
    const r = await fetch(`/api/eam/export?workspace_id=${encodeURIComponent(workspaceId)}`, {
      headers: { Authorization: `Bearer ${authToken() || ''}` },
    })
    if (!r.ok) throw new Error(`Export fehlgeschlagen (${r.status})`)
    const data = await r.json()
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `julyve-eam-export-${workspaceId.slice(0, 8)}-${new Date().toISOString().slice(0, 10)}.json`
    document.body.appendChild(a)
    a.click()
    a.remove()
    URL.revokeObjectURL(url)
  },

  /** POST /api/stripe/portal-link — Stripe Customer Portal Session URL (Admin). */
  stripePortalLink: (workspaceId: string) =>
    req<{ url: string }>('/api/stripe/portal-link', {
      method: 'POST', body: JSON.stringify({ workspace_id: workspaceId }),
    }),

  /** POST /api/stripe/checkout — Stripe Checkout Session URL (Tier-Upgrade, Admin). */
  stripeCheckout: (workspaceId: string, tier: string) =>
    req<{ url: string }>('/api/stripe/checkout', {
      method: 'POST', body: JSON.stringify({ workspace_id: workspaceId, tier }),
    }),

  // ------------------------------------------------------ Projekt-Mitglieder (§19.3)

  /** Mitgliederliste eines Projekts (Owner + Mitglieder). */
  projektMitglieder: (projektId: string) =>
    req<ProjektMitgliederAntwort>(`/api/projekte/${projektId}/mitglieder`),

  /** Mitglied hinzufügen (oder Rolle überschreiben). Rolle: viewer/editor/admin. */
  projektMitgliedHinzufuegen: (projektId: string, userId: string, rolle: 'viewer' | 'editor' | 'admin') =>
    req<ProjektMitgliederAntwort>(`/api/projekte/${projektId}/mitglied`, {
      method: 'POST', body: JSON.stringify({ user_id: userId, rolle }),
    }),

  /** Mitglied aus dem Projekt entfernen. */
  projektMitgliedEntfernen: (projektId: string, userId: string) =>
    req<ProjektMitgliederAntwort>(`/api/projekte/${projektId}/mitglied/${encodeURIComponent(userId)}`, {
      method: 'DELETE',
    }),

  baum: (workspaceId?: string) => req<BaumAntwort>(`/api/baum${workspaceId ? `?workspace_id=${workspaceId}` : ''}`),
  alleObjekte: (workspaceId?: string) => req<Objekt[]>(`/api/objekte${workspaceId ? `?workspace_id=${workspaceId}` : ''}`),
  objekt: (id: string) => req<Objekt>(`/api/objekte/${id}`),
  /** renderung.md als Text (voller Konzept-Kreislauf) — null bei 404/leer. */
  renderung: (id: string) => reqText(`/api/objekte/${id}/renderung`),
  /** Quelldatei aus dem Konzept-Verzeichnis via API-Proxy — null bei 404. */
  konzeptDatei: (pfad: string, objektId: string) =>
    reqText(`/api/konzept-datei?pfad=${encodeURIComponent(pfad)}&objekt_id=${encodeURIComponent(objektId)}`),
  neu: async (data: { type: ObjektTyp; title: string; parent?: string | null; beschreibung?: string; data?: object }, workspaceId?: string) => {
    const o = await req<Objekt>(`/api/objekte${workspaceId ? `?workspace_id=${workspaceId}` : ''}`, { method: 'POST', body: JSON.stringify(data) })
    collabSenden({ op: 'create', objekt: o })
    return o
  },
  update: async (id: string, felder: Partial<Pick<Objekt, 'title' | 'beschreibung' | 'status' | 'data' | 'links'>>) => {
    const o = await req<Objekt>(`/api/objekte/${id}`, { method: 'PATCH', body: JSON.stringify(felder) })
    collabSenden({ op: 'update', oid: id, felder })
    return o
  },
  loeschen: async (id: string) => {
    const r = await req<{ geloescht: number }>(`/api/objekte/${id}`, { method: 'DELETE' })
    collabSenden({ op: 'delete', oid: id })
    return r
  },
  chatLesen: (id: string) => req<ChatNachricht[]>(`/api/objekte/${id}/chat`),
  chatSenden: (id: string, text: string) =>
    req<{ antwort: string }>(`/api/objekte/${id}/chat`, { method: 'POST', body: JSON.stringify({ text }) }),
  verfeinern: (id: string, wunsch = '') =>
    req<{ objekt: string; erzeugt: Objekt[]; modell: string } | QueueAntwort>(`/api/objekte/${id}/verfeinern?wunsch=${encodeURIComponent(wunsch)}`, { method: 'POST' }),
  /** Queue-Job-Status pollen (§19.9): wartet/laufend/fertig/fehlgeschlagen. */
  queueJobStatus: (jobId: string) =>
    req<QueueJobStatus>(`/api/queue/jobs/${encodeURIComponent(jobId)}`),
  /** Pollt einen Queue-Job bis 'fertig'/'fehlgeschlagen' (Default: 5 Min). */
  queueWarten: async (jobId: string, opts?: { IntervallMs?: number; maxMs?: number; onStatus?: (s: QueueJobStatus) => void }): Promise<QueueJobStatus> => {
    const intervall = opts?.IntervallMs ?? 2000
    const max = opts?.maxMs ?? 300_000
    const start = Date.now()
    for (;;) {
      const status = await api.queueJobStatus(jobId)
      opts?.onStatus?.(status)
      if (status.status === 'fertig' || status.status === 'fehlgeschlagen') return status
      if (Date.now() - start + intervall > max) return status
      await new Promise(resolve => setTimeout(resolve, intervall))
    }
  },
  // 'Vollständig verfeinern' (§10.1a): baut die ganze Hierarchie in einem
  // Rutsch von OBEN nach unten (idee → konzept + design → datenmodell/prozess/
  // modul → code). Varianten werden wie beim schrittweisen Verfeinern erzeugt
  // (data.recommended); abgestiegen wird nur in die EMPFOHLENE Variante, die
  // Alternativen bleiben als Geschwister stehen. Der Lauf endet organisch,
  // sobald die KI nichts mehr zerlegt — mehrere KI-Calls, deshalb dauert der
  // Aufruf deutlich länger als ein Einzelschritt.
  // Befund 22.12. (Cloudflare-524): mit Queue gibt der Endpoint sofort eine
  // QueueAntwort zurück ({queued: true, job: {job_id,...}}) und läuft im
  // Worker weiter — der Client pollt queueJobStatus statt auf HTTP zu warten.
  verfeinernVollstaendig: (id: string) =>
    req<VerfeinerungVollstaendigAntwort | QueueAntwort>(`/api/objekte/${id}/verfeinern_vollstaendig`,
                                         { method: 'POST' }),
  // 'Abstrahieren ↑' (Konzept §18.9.2): KI leitet aus den Kindern ein
  // übergeordnetes Objekt ab und setzt einen 'ersetzt'-Traceability-Link.
  abstrahieren: (id: string) =>
    req<AbstraktionAntwort>(`/api/objekte/${id}/abstrahieren`, { method: 'POST' }),
  // 'Vollständig abstrahieren' (§18.9.5b): baut die ganze Leiter in einem Rutsch
  // (code → datenmodell + prozess → design → konzept → idee) — mehrere KI-Calls,
  // deshalb dauert der Aufruf deutlich länger als ein Einzelschritt.
  abstrahierenVollstaendig: (id: string) =>
    req<VollstaendigAntwort>(`/api/objekte/${id}/abstrahieren_vollstaendig`,
                             { method: 'POST' }),
  /** 'Transformieren' (§18.21 Phase 7 / §18.22): am Design-Knoten drei
      Technologie-Stacks als Varianten anlegen (★ empfohlen + 2 Alternativen). */
  transformieren: (id: string) =>
    req<TransformierungsAntwort>(`/api/objekte/${id}/transformieren`,
                                 { method: 'POST' }),
  generieren: (id: string) =>
    req<{ objekt: string; pfad: string; code: string; modus: string; modell: string;
          validierung: ValidierungAntwort | null } | QueueAntwort>(
      `/api/objekte/${id}/generieren`, { method: 'POST' }),
  /** Validation-Loop (§18.14.1): Compose-Artefakt syntaktisch prüfen. */
  validieren: (id: string) =>
    req<ValidierungAntwort>(`/api/objekte/${id}/validieren`, { method: 'POST' }),
  /** ET-Validierung (§10.3): Vollständigkeit/Konsistenz/Redundanz/Else. */
  validierenET: (id: string) =>
    req<ETValidierungAntwort>(`/api/objekte/${id}/validieren_et`,
                              { method: 'POST' }),
  /** Execution Layer (§18.15 Flow 2): validiertes Compose-Artefakt deployen. */
  deploy: (id: string) =>
    req<DeployAntwort>(`/api/objekte/${id}/deploy`, { method: 'POST' }),
  /** Execution Layer (§18.15 Flow 3): Tests über Hermes ausführen lassen. */
  runTests: (id: string) =>
    req<TestErgebnis>(`/api/objekte/${id}/run_tests`, { method: 'POST' }),
  /** Execution Layer (§18.15 Flow 4): Projekt bauen und auf DockerHub veröffentlichen. */
  buildAndPublish: (id: string) =>
    req<{ status: string; image: string; size_mb: number; digest: string }>(
      `/api/objekte/${id}/build_and_publish`, { method: 'POST' }),
  /** COM-Extraktion (§18.12): Forms/Reports/VBA/Relations aus Access-DB extrahieren. */
  comExtras: (id: string) =>
    req<{ wurzel_id: string; com_objekte: Record<string, unknown>;
          kinder_erstellt: number; kinder_ids: string[] }>(
      `/api/import/${id}/com-extras`, { method: 'POST' }),
  /** Diagnose des Execution Layers (§18.15): Hermes Desktop erreichbar? */
  executionStatus: () => req<ExecutionStatus>('/api/a2a/execution/status'),
  /** 'Neu generieren' auf einem stale Objekt (§18.14.2 Punkt 5). */
  neuGenerieren: (id: string) =>
    req<{ objekt: string; pfad: string; code: string; modus: string; modell: string;
          war_stale: boolean; validierung: ValidierungAntwort | null }>(
      `/api/objekte/${id}/neu_generieren`, { method: 'POST' }),
  // ------------------------------------------------------------ Versionen (§14)
  /** Alle Snapshots des Projekts, zu dem das Objekt gehört (neueste zuerst). */
  versionen: (id: string) =>
    req<{ wurzel_id: string; versionen: VersionMeta[] }>(
      `/api/objekte/${id}/versionen`),
  /** Teilbaum auf einen Snapshot zurücksetzen. */
  versionRollback: (id: string, vid: string) =>
    req<RollbackAntwort>(
      `/api/objekte/${id}/versionen/${encodeURIComponent(vid)}/rollback`,
      { method: 'POST' }),
  // ---------------------------------------------------- Objekt-Snapshots (Phase 6)
  /** Alle Undo-Snapshots eines Objekts (neueste zuerst). */
  objektSnapshots: (id: string) =>
    req<SnapshotsAntwort>(`/api/objekte/${id}/snapshots`),
  /** Objekt auf den Stand vor einem Snapshot zurückrollen. */
  snapshotRestore: (id: string, snapId: string) =>
    req<SnapshotRestoreAntwort>(
      `/api/objekte/${id}/snapshots/${encodeURIComponent(snapId)}/restore`,
      { method: 'POST' }),
  /** Einen Objekt-Snapshot löschen. */
  snapshotLoeschen: (id: string, snapId: string) =>
    req<{ objekt_id: string; snapshot: string; geloescht: boolean }>(
      `/api/objekte/${id}/snapshots/${encodeURIComponent(snapId)}`,
      { method: 'DELETE' }),
  testsGenerieren: (id: string) =>
    req<{ objekt: string; pfad: string; anzahl_tests: number }>(`/api/objekte/${id}/tests`, { method: 'POST' }),
  // Querverweise (Links) — Konzept §12: Hybrid-Modell (Baum + Verweise)
  // §18.9.3: typ='ersetzt' markiert Traceability (neuer Code ersetzt Legacy).
  linkHinzufuegen: (id: string, zielId: string,
                    typ: LinkTyp = 'verweis', beschreibung = '') =>
    req<Objekt>(`/api/objekte/${id}/links`, {
      method: 'POST',
      body: JSON.stringify({ ziel_id: zielId, typ, beschreibung }),
    }),
  linkEntfernen: (id: string, zielId: string, typ?: LinkTyp) =>
    req<Objekt>(`/api/objekte/${id}/links/${encodeURIComponent(zielId)}${typ ? `?typ=${typ}` : ''}`, {
      method: 'DELETE',
    }),
  /** Links eines Objekts, optional nach Typ gefiltert (§18.9.3). */
  links: (id: string, typ?: LinkTyp) =>
    req<Link[]>(`/api/objekte/${id}/links${typ ? `?typ=${typ}` : ''}`),

  // ------------------------------------------------- Import (§18.9.1 / §18.13)
  /** Datei hochladen — einzeln (Altbestand, §18.9.1). §18.13: nutzt intern Multi. */
  importieren: (datei: File) => {
    const form = new FormData()
    form.append('file', datei)
    return req<ImportAntwort>('/api/import', { method: 'POST', body: form })
  },
  /** §18.13: mehrere Dateien in EINEM Upload (eine gemeinsame Wurzel).
   *  §18.21: optionaler Projektname (frei wählbar). */
  importierenMulti: (dateien: File[], name?: string) => {
    const form = new FormData()
    dateien.forEach(d => form.append('files', d))
    if (name) form.append('name', name)
    return req<ImportAntwort>('/api/import', { method: 'POST', body: form })
  },
  /** §18.13: Mixed-Import — Dateien + optionale URL in einem Request. */
  importierenMixed: (dateien: File[], url?: string, name?: string) => {
    const form = new FormData()
    dateien.forEach(d => form.append('files', d))
    if (url) form.append('url', url)
    if (name) form.append('name', name)
    return req<ImportAntwort>('/api/import/mixed', { method: 'POST', body: form })
  },
  /** §18.21: reiner URL-Import (kein File-Upload nötig). */
  importierenUrl: (url: string, name?: string) =>
    req<ImportAntwort>('/api/import/url', {
      method: 'POST', body: JSON.stringify(name ? { url, name } : { url }),
    }),
  importStatus: (wurzelId: string) =>
    req<ImportStatus>(`/api/import/${wurzelId}/status`),
  typen: () =>
    req<{ typen: ObjektTyp[]; status: Status[]; verfeinerung_ziele: Record<string, ObjektTyp[]> }>(
      '/api/typen'),
  // Token-Schätzung für ein Objekt inkl. Subtree (Fallback, falls der Baum
  // keinen token_schaetzung-Wert mitgeliefert hat)
  tokens: (id: string) => req<TokenSchaetzung>(`/api/objekte/${id}/tokens`),

  // ------------------------------------------------------------ Kanban (§18.7)
  kanban: (projektId: string) =>
    req<KanbanTask[]>(`/api/projekte/${projektId}/kanban`),
  taskNeu: (projektId: string, data: { titel: string; beschreibung?: string; objekt_id?: string | null; status?: KanbanStatus }) =>
    req<KanbanTask>(`/api/projekte/${projektId}/kanban`, {
      method: 'POST', body: JSON.stringify(data),
    }),
  taskUpdate: (taskId: string, felder: Partial<Pick<KanbanTask, 'titel' | 'beschreibung' | 'status' | 'objekt_id' | 'ergebnis'>>) =>
    req<KanbanTask>(`/api/kanban/${taskId}`, {
      method: 'PATCH', body: JSON.stringify(felder),
    }),
  taskLoeschen: (taskId: string) =>
    req<{ geloescht: number }>(`/api/kanban/${taskId}`, { method: 'DELETE' }),
  objektTasks: (id: string) => req<KanbanTask[]>(`/api/objekte/${id}/kanban`),

  // ------------------------------------------------ IPD-Projektdemand (0022, §18.x)
  /** Alle IPD-Projekte im Workspace (EAM-Knoten Typ 'Projekt'). */
  projekte: (workspaceId: string) =>
    req<Projekt[]>(`/api/projekte?workspace_id=${workspaceId}`),
  /** Projekt-Details mit Governance-/Pipeline-Kindern (Parent-Child-Kanban). */
  projektDetails: (id: string, workspaceId: string) =>
    req<ProjektDetails>(`/api/projekte/${id}?workspace_id=${workspaceId}`),
  /** Neues Projekt: EAM-Knoten + Kanban-Root-Task + auto-Governance-Kinder. */
  projektErstellen: (data: ProjektCreate) =>
    req<Projekt>('/api/projekte', { method: 'POST', body: JSON.stringify(data) }),
  /** Projekt aktualisieren (nur Projektleiter; computed Status → 422). */
  projektUpdate: (id: string, workspaceId: string, felder: ProjektUpdate) =>
    req<Projekt>(`/api/projekte/${id}?workspace_id=${workspaceId}`, {
      method: 'PUT', body: JSON.stringify(felder),
    }),
  /** Override pausiert: Projekt + offene Governance-/Pipeline-Kinder einfrieren. */
  projektPausieren: (id: string, workspaceId: string) =>
    req<{ id: string; status: ProjektStatus; status_mode: string;
          kinder_eingefroren: Record<string, string> }>(
      `/api/projekte/${id}/pausieren?workspace_id=${workspaceId}`, { method: 'POST' }),
  /** Override canceled: Projekt + offene Kinder canceln (terminal). */
  projektCancel: (id: string, workspaceId: string) =>
    req<{ id: string; status: ProjektStatus; status_mode: string;
          kinder_canceled: Record<string, string> }>(
      `/api/projekte/${id}/cancel?workspace_id=${workspaceId}`, { method: 'POST' }),
  /** Override aufheben (nur bei pausiert) — Status zurück auf bottom-up compute. */
  projektResume: (id: string, workspaceId: string) =>
    req<{ id: string; status: ProjektStatus; status_mode: string; fortschritt: number }>(
      `/api/projekte/${id}/resume?workspace_id=${workspaceId}`, { method: 'POST' }),

  // ----------------------------------- EAM-Kanban (Migration 0012, Governance-Gates)
  /** EAM-Kanban-Task ändern (PATCH /api/eam/kanban/tasks/{id}) — Status-Wechsel
   *  der Governance-Gates (B4-Fix: Gates im UI schließbar). */
  eamKanbanTaskUpdate: (taskId: string, felder: {
    status?: string; title?: string; description?: string;
    assignee_id?: string; reviewer_id?: string; task_payload?: Record<string, unknown>
  }) =>
    req<{ id: string; status: string; title: string; task_type: string;
          workspace_id: string; completed_at: string | null }>(
      `/api/eam/kanban/tasks/${taskId}`, { method: 'PATCH', body: JSON.stringify(felder) }),
  /** EAM-Kanban-Task-Detail (GET /api/eam/kanban/tasks/{id}). */
  eamKanbanTask: (taskId: string) =>
    req<{ id: string; status: string; title: string; task_type: string;
          task_payload: Record<string, unknown>;
          dependencies: { prerequisite_task_id: string; dependency_type: string;
                          title: string; status: string }[] }>(
      `/api/eam/kanban/tasks/${taskId}`),

  // ------------------------------------------------------ Projekt-Chat (§18.7)
  projektKontext: (projektId: string) =>
    req<ProjektKontextAnzeige & { projekt: { id: string; title: string } }>(
      `/api/projekte/${projektId}/kontext`),
  projektChat: (projektId: string, nachricht: string, verlauf: { role: string; text: string }[]) =>
    req<ProjektChatAntwort>(`/api/projekte/${projektId}/chat`, {
      method: 'POST', body: JSON.stringify({ nachricht, verlauf }),
    }),
  /** Diagnose des A2A-Sidecar-Routings (Konzept §18.2). */
  a2aStatus: () =>
    req<{
      aktiv: boolean; url: string; erreichbar: boolean
      agent: string | null; fehler: string | null; version?: string
    }>('/api/a2a/status'),

  // ------------------------------------------------------------ Templates (§17)

  /** Alle wiederverwendbaren Architektur-Pattern (§17.4). */
  templates: () =>
    req<{ templates: TemplateInfo[] }>('/api/templates'),

  /**
   * Template anwenden: erzeugt den Kind-Baum unter `objektId` (§17.5).
   * `variablen` überschreibt die Template-Defaults (§17.6).
   */
  templateAnwenden: (templateId: string, objektId: string, variablen?: Record<string, string>) =>
    req<TemplateAntwort>(`/api/templates/apply/${encodeURIComponent(templateId)}`, {
      method: 'POST', body: JSON.stringify({ objekt_id: objektId, variablen: variablen ?? {} }),
    }),

  // ------------------------------------------------------------ Forum (§20)

  /** Alle Kategorien mit Thread-Anzahl und letztem Post. */
  forumKategorien: () =>
    req<ForumKategorie[]>('/api/forum/kategorien'),

  /** Alle Threads einer Kategorie, neueste zuerst. */
  forumThreads: (kategorieId: string) =>
    req<ForumThread[]>(`/api/forum/kategorien/${kategorieId}/threads`),

  /** Thread mit allen Posts. */
  forumThread: (threadId: string) =>
    req<ForumThread>(`/api/forum/threads/${threadId}`),

  /** Neuen Thread erstellen (JWT erforderlich). */
  forumThreadErstellen: (kategorieId: string, titel: string, inhalt: string) =>
    req<ForumThread>(`/api/forum/kategorien/${kategorieId}/threads`, {
      method: 'POST', body: JSON.stringify({ titel, inhalt }),
    }),

  /** Neuen Post in einem Thread erstellen (JWT erforderlich). */
  forumPostErstellen: (threadId: string, inhalt: string) =>
    req<ForumPost>(`/api/forum/threads/${threadId}/posts`, {
      method: 'POST', body: JSON.stringify({ inhalt }),
    }),

  /** Thread löschen (nur eigener oder Admin). */
  forumThreadLoeschen: (threadId: string) =>
    req<{ geloescht: number }>(`/api/forum/threads/${threadId}`, { method: 'DELETE' }),

  /** Post löschen (nur eigener oder Admin). */
  forumPostLoeschen: (threadId: string, postId: string) =>
    req<{ geloescht: number }>(`/api/forum/threads/${threadId}/posts/${postId}`, { method: 'DELETE' }),

  /** Volltextsuche über Threads und Posts. */
  forumSuche: (q: string) =>
    req<ForumSucheTreffer[]>(`/api/forum/suche?q=${encodeURIComponent(q)}`),

  // ------------------------------------------------------------ Code (§18.10)

  /** Code-Inhalt eines Code-Objekts (Datei via data.pfad oder Snippet). */
  getCode: (id: string) =>
    req<{ code: string; sprache: string; pfad: string; warnung?: string }>(
      `/api/objekte/${id}/code`),
  /** Code-Inhalt speichern (schreibt die Datei bei data.pfad). */
  saveCode: (id: string, code: string) =>
    req<{ status: string; pfad: string }>(`/api/objekte/${id}/code`, {
      method: 'PUT', body: JSON.stringify({ code }),
    }),

  // --------------------------------------------------------- Branching (§15)

  /** Teilbaum-Fork: neue Hintergrund-Variante ab `id` erzeugen. */
  forkObjekt: (id: string, name: string) =>
    req<ForkAntwort>(`/api/objekte/${id}/fork`, {
      method: 'POST', body: JSON.stringify({ name }),
    }),
  /** Alle Varianten eines Objekts (Original + Forks). */
  varianten: (id: string) =>
    req<{ varianten: VariantenInfo[] }>(`/api/objekte/${id}/varianten`),
  /** Variante zur primären machen (recommended umstellen). */
  promote: (id: string) =>
    req<PromoteAntwort>(`/api/objekte/${id}/promote`, { method: 'POST' }),
  /** Struktureller Diff zweier Objekte/Varianten. */
  vergleiche: (id1: string, id2: string) =>
    req<VergleichAntwort>(`/api/objekte/${id1}/vergleiche/${id2}`),

  // ------------------------------------------------------------ EAM / Drift (§3.6, §7)

  /** Guardrails eines EAM-Objekts lesen. */
  eamGuardrails: (id: string) =>
    req<{ oid: string; type: string; title: string; guardrails: EamGuardrails }>(
      `/api/eam/${id}/guardrails`),

  /** Guardrails an einem EAM-Objekt setzen. */
  eamGuardrailsSetzen: (id: string, guardrails: EamGuardrails) =>
    req<{ oid: string; guardrails: EamGuardrails }>(`/api/eam/${id}/guardrails`, {
      method: 'PUT', body: JSON.stringify(guardrails),
    }),

  /** EAM-Objekt mit einer KI-Entwicklungs-Idee verknüpfen. */
  eamLinkIdee: (eamOid: string, ideeId: string) =>
    req<{ eam_oid: string; idee_oid: string; eam_type: string; verknuepft: boolean }>(
      `/api/eam/${eamOid}/link-idee`, {
        method: 'POST', body: JSON.stringify({ idee_id: ideeId }),
      }),

  /** Drift-Check für einzelne code-Objekte. */
  driftCheck: (codeOids: string[]) =>
    req<DriftCheckAntwort>('/api/drift/check', {
      method: 'POST', body: JSON.stringify({ code_oids: codeOids }),
    }),

  /** Drift-Check für ein ganzes Projekt. */
  driftCheckProjekt: (projektId: string) =>
    req<DriftProjektAntwort>(`/api/drift/check/${projektId}`, { method: 'POST' }),

  /** Live-Drift-Status für die EAM Context Bar. */
  driftStatus: (projektId: string) =>
    req<DriftStatusAntwort>(`/api/drift/status/${projektId}`),

  /** Sync to EAM (Bottom-Up): Schema → DataObject/Interface auf Ebene 1. */
  syncToEam: (eamOid: string) =>
    req<{ eam_oid: string; idee_oid: string; synced: boolean;
          erzeugt: { id: string; type: string; title: string; quelle?: string;
                     endpoints?: number }[];
          aktualisiert: { id: string; type: string; status_alt: string;
                          status_neu: string }[] }>(
      `/api/eam/${encodeURIComponent(eamOid)}/sync-to-eam`,
      { method: 'POST', body: JSON.stringify({}) }),

  // ------------------------------------------------------------ EAM Bridge (Sprint 4.1, v005-rev2)

  /** EAM-Kontext für die linke Split-Screen-Seite (Bridge). */
  bridgeKontext: (nodeId: string, workspaceId: string) =>
    req<BridgeKontextAntwort>(
      `/api/eam/bridge/context/${nodeId}?workspace_id=${workspaceId}`),

  /** Top-Down: Application/ITArchitecture → KI-Studio-Projekt initialisieren. */
  bridgeInitialize: (body: { workspace_id: string; node_id: string;
                             titel?: string; beschreibung?: string }) =>
    req<BridgeInitializeAntwort>('/api/eam/bridge/initialize-project', {
      method: 'POST', body: JSON.stringify(body) }),

  /** Bottom-Up: KI-Studio-Projekt → DataObject/Interface ins Inventory. */
  bridgeSyncFromIdee: (body: { workspace_id: string; eam_node_id: string;
                               idee_oid: string }) =>
    req<BridgeSyncAntwort>('/api/eam/bridge/sync-from-idee', {
      method: 'POST', body: JSON.stringify(body) }),

  /** Proposed Change (Mutation Gate) annehmen oder ablehnen. */
  bridgeProposedChangeEntscheidung: (
    nodeId: string, workspaceId: string, rev: number,
    entscheidung: 'accept' | 'reject', kommentar = '') =>
    req<{ node_id: string; entscheidung: string; draft_status: string }>(
      `/api/eam/bridge/nodes/${nodeId}/proposed-changes`, {
        method: 'POST',
        body: JSON.stringify({ workspace_id: workspaceId, rev,
                               entscheidung, kommentar }),
      }),

  /** Drift v2 Full-Scan (§9.4 4.2). */
  driftV2Check: (body: { workspace_id: string; eam_node_id: string;
                          idee_oid: string }) =>
    req<DriftV2Antwort>('/api/drift/v2/check', {
      method: 'POST', body: JSON.stringify(body) }),

  /** EA & AI Assistant: Graph-RAG Query (Sprint 4.5). */
  assistantQuery: (query: string, kontext?: string, workspaceId?: string) =>
    req<{ antwort: string; quelle: string; graph_boden_verwendet?: boolean }>(
      '/api/more/assistant', {
        method: 'POST',
        body: JSON.stringify({ query, kontext, workspace_id: workspaceId }),
      }),

  /** MCP-Tool-Debug-Liste. */
  mcpTools: () =>
    req<{ server: { name: string; version: string };
          tools: { name: string; description: string }[];
          sessions: number }>('/mcp/v1/tools'),

  // ------------------------------------------------------------ EAM Inventory (Sprint 2.1)

  /** Keyset-paginierte Inventory-Liste mit optionaler Facetten-Aggregation.
   *  Table View (t_9aeca3cf): + Suche (q) + Server-Sortierung (sortBy/sortDir). */
  eamInventory: (workspaceId: string, opts?: {
    type?: string
    layer?: string
    status?: string
    lxState?: string
    owner?: string
    /** t_b64a9b23: Apps ohne Owner-Pfeiler — ao|bo|do|it|any (Dashboard-CTAs). */
    missingOwner?: string
    aiActRisk?: string
    aiActStatus?: string
    q?: string
    sortBy?: string
    sortDir?: 'asc' | 'desc'
    limit?: number
    cursor?: string
  }) => {
    const params = new URLSearchParams({ workspace_id: workspaceId })
    if (opts?.type) params.set('type', opts.type)
    if (opts?.layer) params.set('layer', opts.layer)
    if (opts?.status) params.set('status', opts.status)
    if (opts?.lxState) params.set('lx_state', opts.lxState)
    if (opts?.owner) params.set('owner', opts.owner)
    if (opts?.missingOwner) params.set('missing_owner', opts.missingOwner)
    if (opts?.aiActRisk) params.set('ai_act_risk', opts.aiActRisk)
    if (opts?.aiActStatus) params.set('ai_act_status', opts.aiActStatus)
    if (opts?.q) params.set('q', opts.q)
    if (opts?.sortBy) params.set('sort_by', opts.sortBy)
    if (opts?.sortDir) params.set('sort_dir', opts.sortDir)
    if (opts?.limit) params.set('limit', String(opts.limit))
    if (opts?.cursor) params.set('cursor', opts.cursor)
    return req<EamInventoryAntwort>(`/api/eam/inventory?${params}`)
  },

  /** Full View eines einzelnen Knotens. */
  eamInventoryNode: (nodeId: string, workspaceId: string) =>
    req<EamNodeDetail>(`/api/eam/inventory/${nodeId}?workspace_id=${workspaceId}`),

  /** Landscape Explorer: EAM-Landschaft + KI-Entwicklungsideen in EINEM Baum. */
  landscape: (workspaceId: string) =>
    req<LandscapeAntwort>(`/api/landscape?workspace_id=${workspaceId}`),

  /** EAM Health-Status: Erreichbarkeit aller Applications (UI pollt 60s). */
  eamHealth: (workspaceId: string) =>
    req<EamHealthAntwort>(`/api/eam/health?workspace_id=${workspaceId}`),

  /** EU AI Act: Feld-Registry (Gruppen + Felder für datengetriebene Editoren). */
  eamAiActFields: () =>
    req<{ gruppen: AiActGruppe[]; felder: AiActFeld[];
          spiegel_spalten: Record<string, string> }>(
      '/api/eam/ai-act/fields'),

  /** EU AI Act & GRC KPIs (Risiko-Verteilung, Conformity, FRIA, Art 5/6/50). */
  eamAiActDashboard: (workspaceId: string) =>
    req<AiActDashboard>(`/api/eam/ai-act/dashboard?workspace_id=${workspaceId}`),

  /** Aggregierte Filter-Facetten (optional auf Suchmenge eingeschraenkt). */
  eamFacets: (workspaceId: string, q?: string) => {
    const qp = q ? `&q=${encodeURIComponent(q)}` : ''
    return req<EamFacets>(`/api/eam/facets?workspace_id=${workspaceId}${qp}`)
  },

  // -------------------------------------------------- Dashboard Phase 1 (t_43a1c491)

  /** Globaler AI-Act-Triage-Zähler (alle Workspaces, Migration-0016-Logik).
   *  Dashboard-Phase-1-Zahlen: 346-ungetriaged-Balken/Funnel/Pyramide. */
  eamAiActStats: () =>
    req<EamAiActStats>('/api/eam/stats/ai-act'),

  /** AI-Owner auf einem Knoten setzen (Pillar-POST im Pfad-Stil).
   *  ownerUserId = aktuell eingeloggter User („Übernehmen") ODER der
   *  bestehende IT-Owner des Knotens („IT-Owner = AI-Owner"). */
  eamNodeOwnerSetzen: (nodeId: string, workspaceId: string, ownerUserId: string, pillar = 'AI_OWNER') =>
    req<EamOwnerPostAntwort>(`/api/eam/nodes/${encodeURIComponent(nodeId)}/owners`, {
      method: 'POST',
      body: JSON.stringify({ workspace_id: workspaceId, pillar, owner_user_id: ownerUserId }),
    }),

  // -------------------------------------------------- Table View (t_9aeca3cf)

  /** Gespeicherte Inventory-Views des Users (Migration 0011). */
  eamViewsList: (workspaceId: string) =>
    req<{ views: { id: string; name: string; columns: Record<string, unknown>[]; filters: Record<string, unknown>; sort_state: Record<string, unknown>[]; created_at: string; updated_at: string }[]; count: number }>(
      `/api/eam/views?workspace_id=${workspaceId}`,
    ),

  /** View speichern (Upsert auf Name). */
  eamViewSpeichern: (workspaceId: string, view: {
    name: string
    columns: Record<string, unknown>[]
    filters: Record<string, unknown>
    sort_state: Record<string, unknown>[]
  }) =>
    req<{ id: string; name: string; updated: boolean }>(
      `/api/eam/views?workspace_id=${workspaceId}`,
      { method: 'POST', body: JSON.stringify(view) },
    ),

  /** View löschen. */
  eamViewLoeschen: (workspaceId: string, viewId: string) =>
    req<{ deleted: boolean; id: string }>(
      `/api/eam/views/${viewId}?workspace_id=${workspaceId}`,
      { method: 'DELETE' },
    ),

  /** CSV-Export der Tabellenansicht: exakt die sichtbaren Spalten + aktive
   *  Filter/Sortierung. Liefert die Antwort als Blob-Download (Auth via Header,
   *  deshalb fetch statt <a href>). */
  eamInventoryExportCsv: async (workspaceId: string, opts?: {
    columns?: string[]
    type?: string
    layer?: string
    status?: string
    lxState?: string
    owner?: string
    /** t_b64a9b23: Apps ohne Owner-Pfeiler — ao|bo|do|it|any. */
    missingOwner?: string
    q?: string
    sortBy?: string
    sortDir?: 'asc' | 'desc'
  }): Promise<void> => {
    const params = new URLSearchParams({ workspace_id: workspaceId })
    if (opts?.columns?.length) params.set('columns', opts.columns.join(','))
    if (opts?.type) params.set('type', opts.type)
    if (opts?.layer) params.set('layer', opts.layer)
    if (opts?.status) params.set('status', opts.status)
    if (opts?.lxState) params.set('lx_state', opts.lxState)
    if (opts?.owner) params.set('owner', opts.owner)
    if (opts?.missingOwner) params.set('missing_owner', opts.missingOwner)
    if (opts?.q) params.set('q', opts.q)
    if (opts?.sortBy) params.set('sort_by', opts.sortBy)
    if (opts?.sortDir) params.set('sort_dir', opts.sortDir)
    const r = await fetch(`/api/eam/inventory/export.csv?${params}`, {
      headers: { Authorization: `Bearer ${authToken() || ''}` },
    })
    if (!r.ok) throw new Error(`Export fehlgeschlagen: ${r.status}`)
    const blob = await r.blob()
    const cd = r.headers.get('Content-Disposition') || ''
    const m = cd.match(/filename="?([^";]+)"?/)
    const name = m?.[1] || 'eam-inventory-export.csv'
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = name
    document.body.appendChild(a)
    a.click()
    a.remove()
    URL.revokeObjectURL(url)
  },

  /** Neuen EAM-Knoten anlegen. */
  eamNodeNeu: (data: EamNodeCreate) =>
    req<EamNode>('/api/eam/nodes', { method: 'POST', body: JSON.stringify(data) }),

  /** EAM-Knoten aktualisieren (optimistic concurrency). */
  eamNodeUpdate: (nodeId: string, workspaceId: string, felder: EamNodeUpdate) =>
    req<EamNode>(`/api/eam/nodes/${nodeId}?workspace_id=${workspaceId}`, {
      method: 'PATCH', body: JSON.stringify(felder),
    }),

  /** EAM-Knoten löschen (Soft-Delete, t_2a4387b4). RBAC: Admin oder Owner. */
  eamNodeLoeschen: (nodeId: string, workspaceId: string) =>
    req<{ geloescht: boolean; id: string; edges_geloescht: number }>(
      `/api/eam/nodes/${nodeId}?workspace_id=${workspaceId}`,
      { method: 'DELETE' },
    ),

  /** Ownership eines Knotens lesen. */
  eamOwnerships: (nodeId: string, workspaceId: string) =>
    req<EamOwnershipAntwort>(`/api/eam/ownerships/${nodeId}?workspace_id=${workspaceId}`),

  /** Owner für einen Pillar setzen (POST /api/eam/ownerships — Upsert auf
   *  workspace+node+pillar: erneutes Zuweisen ersetzt den bisherigen Owner). */
  eamOwnerSetzen: (workspaceId: string, nodeId: string, pillar: string, ownerUserId: string) =>
    req<EamOwnerPostAntwort>('/api/eam/ownerships', {
      method: 'POST',
      body: JSON.stringify({ workspace_id: workspaceId, node_id: nodeId, pillar, owner_user_id: ownerUserId }),
    }),

  /** Quality Seal lesen. */
  eamQualitySeal: (nodeId: string, workspaceId: string) =>
    req<EamQualitySeal>(`/api/eam/quality-seal/${nodeId}?workspace_id=${workspaceId}`),

  /** Quality Seal setzen (Trigger-Validierung). */
  eamQualitySealUpdate: (nodeId: string, workspaceId: string, rev: number, lxState: string) =>
    req<EamQualitySealPatch>(`/api/eam/quality-seal/${nodeId}?workspace_id=${workspaceId}`, {
      method: 'PATCH', body: JSON.stringify({ rev, lx_state: lxState }),
    }),

  /** EAM Volltext-Suche. */
  eamSearch: (workspaceId: string, q: string, limit?: number) => {
    const params = new URLSearchParams({ workspace_id: workspaceId, q })
    if (limit) params.set('limit', String(limit))
    return req<EamSearchAntwort>(`/api/eam/search?${params}`)
  },
  /** EAM Suche mit AbortSignal (GlobalSearchBar type-ahead: alte Requests abbrechen). */
  eamSearchAbort: (workspaceId: string, q: string, limit: number, signal?: AbortSignal) => {
    const params = new URLSearchParams({ workspace_id: workspaceId, q, limit: String(limit) })
    return reqSignal<EamSearchAntwort>(`/api/eam/search?${params}`, signal)
  },

  // ------------------------------------------------------------ EAM Diagrams (Sprint 3.2)

  /** Blast-Radius / Nachbarschafts-Graph für G6/React Flow. */
  eamGraph: (nodeId: string, workspaceId: string, opts?: {
    depth?: number
    direction?: 'out' | 'in' | 'both'
    limit?: number
  }) => {
    const params = new URLSearchParams({ workspace_id: workspaceId })
    if (opts?.depth) params.set('depth', String(opts.depth))
    if (opts?.direction) params.set('direction', opts.direction)
    if (opts?.limit) params.set('limit', String(opts.limit))
    return req<EamGraphAntwort>(`/api/eam/graph/${nodeId}?${params}`)
  },

  // ------------------------------------------------------------ Prozess-Editor (v007 Phase 1)

  /** Liste aller Prozesse des Workspaces (node_type='Process'). */
  processList: (workspaceId: string) =>
    req<ProcessListAntwort>(
      `/api/eam/processes?workspace_id=${encodeURIComponent(workspaceId)}`),

  /** Prozess mit Graph laden (404, wenn ID fremd oder kein Process). */
  processGet: (nodeId: string, workspaceId: string) =>
    req<ProcessDetail>(
      `/api/eam/processes/${encodeURIComponent(nodeId)}?workspace_id=${encodeURIComponent(workspaceId)}`),

  /** Neuen Prozess anlegen — Node + leerer Graph atomar (Status-Default PLAN). */
  processCreate: (data: { workspace_id: string; name: string;
                           description?: string; category?: string; status?: string }) =>
    req<ProcessDetail>('/api/eam/processes', {
      method: 'POST', body: JSON.stringify(data),
    }),

  /** process_graph gezielt in properties mergen (rev-basiert, 409 bei Konflikt).
   *  NICHT eamNodeUpdate — jener ersetzt properties komplett (Konzept-Risiko R1). */
  processUpdateGraph: (nodeId: string, workspaceId: string, rev: number, processGraph: ProcessGraph) =>
    req<ProcessDetail>(
      `/api/eam/processes/${encodeURIComponent(nodeId)}/graph?workspace_id=${encodeURIComponent(workspaceId)}`,
      { method: 'PATCH', body: JSON.stringify({ rev, process_graph: processGraph }) },
    ),

  /** Prozess löschen (Soft-Delete; RBAC Admin oder Owner). */
  processDelete: (nodeId: string, workspaceId: string) =>
    req<{ geloescht: boolean; id: string; edges_geloescht: number }>(
      `/api/eam/processes/${encodeURIComponent(nodeId)}?workspace_id=${encodeURIComponent(workspaceId)}`,
      { method: 'DELETE' },
    ),

  // ------------------------------------------------------------ v008 Sidecar-Chat

  /** Neue Chat-Session anlegen. */
  chatSessionErstellen: (workspaceId: string, titel?: string) =>
    req<ChatSession>('/api/chat/sessions', {
      method: 'POST',
      body: JSON.stringify({ workspace_id: workspaceId, title: titel ?? undefined }),
    }),

  /** Chat-Session-Liste des Users (Sidebar, neueste zuerst). */
  chatSessions: (workspaceId: string) =>
    req<{ sessions: ChatSession[] }>(
      `/api/chat/sessions?workspace_id=${encodeURIComponent(workspaceId)}`),

  /** Vollen Verlauf einer Session laden. */
  chatVerlauf: (sessionId: string, workspaceId: string) =>
    req<ChatVerlauf>(
      `/api/chat/sessions/${encodeURIComponent(sessionId)}?workspace_id=${encodeURIComponent(workspaceId)}`),

  /** Session umbenennen. */
  chatUmbenennen: (sessionId: string, workspaceId: string, titel: string) =>
    req<ChatSession>(`/api/chat/sessions/${encodeURIComponent(sessionId)}`, {
      method: 'PATCH',
      body: JSON.stringify({ workspace_id: workspaceId, title: titel }),
    }),

  /** Session löschen (inkl. Nachrichten). */
  chatLoeschen: (sessionId: string, workspaceId: string) =>
    req<{ geloescht: boolean; id: string }>(
      `/api/chat/sessions/${encodeURIComponent(sessionId)}?workspace_id=${encodeURIComponent(workspaceId)}`,
      { method: 'DELETE' },
    ),

  /** Nachricht senden → A2A-Sidecar (blocking, robust). */
  chatNachricht: (sessionId: string, workspaceId: string, text: string) =>
    req<ChatNachrichtAntwort>(
      `/api/chat/sessions/${encodeURIComponent(sessionId)}/message`, {
        method: 'POST',
        body: JSON.stringify({ workspace_id: workspaceId, text }),
      }),

  /** Sidecar-Erreichbarkeit (Kopf-Badge). */
  chatHealth: () => req<ChatHealth>('/api/chat/health'),

  /** Datei in die Session hochladen (kein Content-Type-Header bei FormData!). */
  chatUpload: async (sessionId: string, workspaceId: string, file: File) => {
    const form = new FormData()
    form.append('file', file)
    const r = await fetch(
      `/api/chat/sessions/${encodeURIComponent(sessionId)}/upload?workspace_id=${encodeURIComponent(workspaceId)}`,
      { method: 'POST', body: form, headers: { ...authHeader() } })
    if (r.status === 401) {
      clearAuthToken()
      window.dispatchEvent(new Event('ki-auth-unauthorized'))
    }
    if (!r.ok) {
      const text = await r.text().catch(() => r.statusText)
      throw new Error(fehlermeldung(r.status, text))
    }
    return r.json() as Promise<ChatAnhang>
  },

  /** v008 §4.2: Public-Vorlagen in meinen Workspace kopieren (Deep-Clone).
   * t_e6bb502e: `nodeId` optional — nur der Teilbaum dieses Public-Knotens
   * wird geklont (Per-Knoten-Button); ohne nodeId alle Vorlagen. */
  publicClone: (targetWorkspaceId: string, nodeId?: string) =>
    req<PublicCloneAntwort>('/api/eam/public-clone', {
      method: 'POST',
      body: JSON.stringify({
        workspace_id: targetWorkspaceId,
        ...(nodeId ? { node_id: nodeId } : {}),
      }),
    }),

  // ================================================= Workspace-Management (v008, UserMenu)

  /** GET /api/workspaces — alle eigenen Workspaces (Rolle, Tier, Credits, Node-Count). */
  workspacesListe: () => req<WorkspaceListeAntwort>('/api/workspaces'),

  /** POST /api/workspaces — Workspace erstellen (name + tier starter|pro|enterprise). */
  workspaceErstellen: (name: string, tier: string) =>
    req<WorkspaceErstelltAntwort>('/api/workspaces', {
      method: 'POST', body: JSON.stringify({ name, tier }),
    }),

  /** DELETE /api/workspaces/{id} — Workspace löschen (nur Owner; Public unmöglich). */
  workspaceLoeschen: (workspaceId: string) =>
    req<WorkspaceLoeschAntwort>(
      `/api/workspaces/${encodeURIComponent(workspaceId)}`, { method: 'DELETE' }),

  /** GET /api/workspaces/{id}/members — Mitgliederliste (Mitglieder dürfen lesen). */
  workspaceMgmtMembers: (workspaceId: string) =>
    req<WorkspaceMembersAntwort>(
      `/api/workspaces/${encodeURIComponent(workspaceId)}/members`),

  /** POST /api/workspaces/{id}/invite — Mitglied einladen (email + role). */
  workspaceMgmtInvite: (workspaceId: string, email: string, role: string) =>
    req<WorkspaceInviteAntwort>(
      `/api/workspaces/${encodeURIComponent(workspaceId)}/invite`, {
      method: 'POST', body: JSON.stringify({ email, role }),
    }),

  /** DELETE /api/workspaces/{id}/members/{userId} — Mitglied entfernen. */
  workspaceMgmtMitgliedEntfernen: (workspaceId: string, userId: string) =>
    req<{ status: string; user_id: string }>(
      `/api/workspaces/${encodeURIComponent(workspaceId)}/members/${encodeURIComponent(userId)}`,
      { method: 'DELETE' }),

  /** PATCH /api/workspaces/{id}/members/{userId} — Rolle ändern. */
  workspaceMgmtRolle: (workspaceId: string, userId: string, role: string) =>
    req<{ status: string; user_id: string; role: string }>(
      `/api/workspaces/${encodeURIComponent(workspaceId)}/members/${encodeURIComponent(userId)}`,
      { method: 'PATCH', body: JSON.stringify({ role }) }),

  // ---------------------------------------- Compliance Phase 2 (Secure by Design)

  /** PII-Klassifizierung (POST /pre-check, Phase 1 — fuer live-Checks weitergenutzt). */
  compliancePreCheck: (description: string, workspaceId: string) =>
    req<CompliancePreCheckAntwort>('/api/compliance/pre-check', {
      method: 'POST', body: JSON.stringify({ description, workspace_id: workspaceId }),
    }),

  /** Use-Case-Risikoklassifizierung (POST /ai-act-triage, Phase 2B). */
  complianceAiActTriage: (description: string, workspaceId: string) =>
    req<AiActTriageResult>('/api/compliance/ai-act-triage', {
      method: 'POST', body: JSON.stringify({ description, workspace_id: workspaceId }),
    }),

  /** Audit-Eintraege des Workspaces (GET /audit-log; Actor pseudonymisiert). */
  complianceAuditLog: (workspaceId: string, limit = 50) =>
    req<ComplianceAuditLogAntwort>(
      `/api/compliance/audit-log?workspace_id=${encodeURIComponent(workspaceId)}&limit=${limit}`),

  /** RLS-Policy SQL Preview (POST /rls-preview, Saeule 6 — erstellt nichts). */
  complianceRlsPreview: (
    datenmodell: Record<string, unknown>, workspaceId: string, policyName = 'tenant_isolation',
  ) =>
    req<RlsPreviewAntwort>('/api/compliance/rls-preview', {
      method: 'POST',
      body: JSON.stringify({ datenmodell, workspace_id: workspaceId, policy_name: policyName }),
    }),

  /** Data-Migration-Agent starten (POST /migrate, Saeule 7; dry_run Default true). */
  complianceMigrate: (anfrage: MigrationStartAnfrage) =>
    req<MigrationPlanAntwort>('/api/compliance/migrate', {
      method: 'POST', body: JSON.stringify(anfrage),
    }),

  /** Migrations-Status poll (GET /migrate/:id — progress, Auto-Rollback). */
  complianceMigrateStatus: (migrationId: string) =>
    req<MigrationStatusAntwort>(
      `/api/compliance/migrate/${encodeURIComponent(migrationId)}`),

  /** KMS-Status: KEK, Rotation-Faelligkeit, DEK-Belegung (Saeule 1/7). */
  complianceKmsStatus: (workspaceId: string) =>
    req<KmsStatus>(
      `/api/compliance/kms-status?workspace_id=${encodeURIComponent(workspaceId)}`),

  /** Deployment-Plan + approval_token (POST /approval/prepare, Saeule 3). */
  complianceApprovalPrepare: (anfrage: ApprovalPrepareAnfrage) =>
    req<ApprovalPlanAntwort>('/api/compliance/approval/prepare', {
      method: 'POST', body: JSON.stringify(anfrage),
    }),

  /** MFA-Freigabe (POST /approval/approve — mfa_token = 6-stelliger TOTP). */
  complianceApprovalApprove: (approvalToken: string, mfaToken: string) =>
    req<ApprovalPlanAntwort>('/api/compliance/approval/approve', {
      method: 'POST', body: JSON.stringify({ approval_token: approvalToken, mfa_token: mfaToken }),
    }),

  /** Approval-Status ohne Secrets (GET /approval/status?id=...). */
  complianceApprovalStatus: (id: string) =>
    req<ApprovalPlanAntwort>(
      `/api/compliance/approval/status?id=${encodeURIComponent(id)}`),

  /** Auto-/manueller Rollback (POST /approval/rollback). */
  complianceApprovalRollback: (anfrage: ApprovalRollbackAnfrage) =>
    req<ApprovalRollbackAntwort>('/api/compliance/approval/rollback', {
      method: 'POST', body: JSON.stringify(anfrage),
    }),

  /** CycloneDX-SBOM (GET /sbom?app_id=... — generiert on-demand, deterministisch). */
  complianceSbom: (appId: string) =>
    req<SbomAntwort>(
      `/api/compliance/sbom?app_id=${encodeURIComponent(appId)}`),

  /** Phase 2C: Tier-2/3-Konfiguration laden (GET /config — Default
   *  logistik + leere Rules; Backend = Source of Truth). */
  complianceGetConfig: (workspaceId: string) =>
    req<ComplianceConfig>(
      `/api/compliance/config?workspace_id=${encodeURIComponent(workspaceId)}`),

  /** Phase 2C: Preset + custom_rules speichern (PUT /config — pseudonymisiert
   *  auditiert, 'compliance.config_updated'). */
  complianceSaveConfig: (workspaceId: string, preset: CompliancePreset,
                         customRules: string[]) =>
    req<ComplianceConfig>('/api/compliance/config', {
      method: 'PUT',
      body: JSON.stringify({
        workspace_id: workspaceId,
        preset,
        custom_rules: customRules,
      }),
    }),

  // ========================================= v009 DetailPanel-Datei-Upload (Links-Tab)
  // Upload-Endpoints laufen über FormData + fetch direkt (Helpers unten in
  // dateiUpload/dateiApiFetch) — req() erzwingt den JSON-Content-Type und
  // würde die multipart-Boundary zerstören. objekt_id/workspace_id/
  // virtual_path/sofort_analysieren als Query-Params, Datei als Body.

  /** POST /api/files/upload — einzelne Datei am Objekt hochladen. */
  fileUpload: (file: File, objektId: string, workspaceId: string,
               virtualPath?: string, sofortAnalysieren = false) =>
    dateiUpload<DateiEintrag>('/api/files/upload', file, objektId, workspaceId,
                              virtualPath, sofortAnalysieren),

  /** POST /api/files/upload-zip — ZIP/Archiv hochladen (Backend entpackt). */
  fileUploadZip: (file: File, objektId: string, workspaceId: string,
                  virtualPath?: string, sofortAnalysieren = false) =>
    dateiUpload<DateiEintrag>('/api/files/upload-zip', file, objektId, workspaceId,
                              virtualPath, sofortAnalysieren),

  /** GET /api/files/list — hochgeladene Dateien des Objekts. Akzeptiert
   *  Bare-Array oder {files:[...]} (je Backend-Version). */
  fileList: async (objektId: string, workspaceId: string) => {
    const params = new URLSearchParams({ objekt_id: objektId, workspace_id: workspaceId })
    const j = await dateiApiFetch<DateiEintrag[] | { files?: DateiEintrag[] }>(
      `/api/files/list?${params}`, 'GET')
    return Array.isArray(j) ? j : j?.files ?? []
  },

  /** GET /api/files/view/{id} — Inhalt + Filename (Source-Code-Viewer). */
  fileView: (fileId: string) =>
    dateiApiFetch<DateiInhalt>(`/api/files/view/${encodeURIComponent(fileId)}`, 'GET'),

  /** GET /api/files/download/{id} — Datei als Blob (Download-Anchor im Panel). */
  fileDownload: async (fileId: string) => {
    const r = await fetch(`/api/files/download/${encodeURIComponent(fileId)}`, {
      headers: { ...authHeader() },
    })
    if (r.status === 401) {
      clearAuthToken()
      window.dispatchEvent(new Event('ki-auth-unauthorized'))
    }
    if (!r.ok) {
      const text = await r.text().catch(() => r.statusText)
      throw new Error(fehlermeldung(r.status, text))
    }
    return r.blob()
  },

  /** DELETE /api/files/{id} — Datei entfernen (toleranter leerer Body). */
  fileDelete: (fileId: string) =>
    dateiApiFetch<{ status?: string }>(`/api/files/${encodeURIComponent(fileId)}`, 'DELETE'),

  /** POST /api/files/{id}/analyse — Einzelanalyse anstoßen. */
  fileAnalyse: (fileId: string) =>
    dateiApiFetch<DateiEintrag>(`/api/files/${encodeURIComponent(fileId)}/analyse`, 'POST'),

  /** POST /api/files/analyse-batch — alle bereiten Dateien analysieren
   *  (optional auf detected_type-Liste gefiltert). */
  fileBatchAnalyse: (objektId: string, workspaceId: string, fileTypes?: string[]) =>
    dateiApiFetch<BatchAnalyseAntwort>('/api/files/analyse-batch', 'POST', undefined,
      JSON.stringify({ objekt_id: objektId, workspace_id: workspaceId, file_types: fileTypes })),

  /** POST /api/files/{id}/cancel — laufende/queued Analyse abbrechen. */
  fileCancel: (fileId: string) =>
    dateiApiFetch<{ status?: string }>(`/api/files/${encodeURIComponent(fileId)}/cancel`, 'POST'),
}

// ============================================================ v008 Sidecar-Chat

/** Feste UUID des Public Workspace (Konzept v008 §4.2 — bereits in der DB). */
export const PUBLIC_WORKSPACE_ID = 'a1b2c3d4-0000-0000-0000-000000000001'

/** Chat-Session (§1.5 chat_sessions — linke Seitenleiste). */
export interface ChatSession {
  id: string
  workspace_id: string
  user_id: string
  title: string
  a2a_session_state?: Record<string, unknown>
  is_pinned: boolean
  is_archived: boolean
  created_at: string | null
  updated_at: string | null
}

/** Chat-Nachricht des v008-Sidecar-Chats (§1.5 chat_messages). */
export interface ChatNachrichtV008 {
  id: string
  session_id: string
  sender_role: 'user' | 'sidecar' | 'system' | 'tool'
  content_markdown: string
  message_meta: Record<string, unknown>
  created_at: string | null
}

/** Datei-Anhang (§1.5 chat_attachments — +-Button-Upload). */
export interface ChatAnhang {
  id: string
  file_name: string
  mime_type: string
  file_size_bytes: number
  storage_uri: string
  re_analysis_status: string
  created_at: string | null
}

/** Antwort von GET /api/chat/sessions/{id}. */
export interface ChatVerlauf {
  session: ChatSession
  messages: ChatNachrichtV008[]
  attachments: ChatAnhang[]
}

/** Antwort von POST /api/chat/sessions/{id}/message. */
export interface ChatNachrichtAntwort {
  user_message: ChatNachrichtV008
  sidecar_message: ChatNachrichtV008 | null
  system_message?: ChatNachrichtV008 | null
  policy_violation?: string
  sidecar_fehler?: boolean
  queued?: boolean
  job_id?: string
  job?: { queued: boolean; job_id: string | null; prioritaet: string }
}

/** Antwort von GET /api/chat/health. */
export interface ChatHealth {
  a2a_aktiv: boolean
  sidecar_erreichbar: boolean
  sidecar_url: string | null
  agent: string | null
}

/** Antwort von POST /api/eam/public-clone. */
export interface PublicCloneAntwort {
  kopiert: number
  edges_kopiert: number
  /** D3-Fix: Knoten, die schon (idempotent) vorhanden waren und übersprungen wurden. */
  bereits_vorhanden?: number
  source_workspace_id: string
  target_workspace_id: string
  /** t_e6bb502e: Name der Vorlage (bei Per-Knoten-Clone der Knotenname). */
  vorlage?: string
  /** t_e6bb502e: Neue Wurzel-ID der Kopie im Ziel-Workspace (nur bei Per-Knoten-Clone). */
  ziel_wurzel_id?: string | null
}

// ========================================= v009 DetailPanel-Datei-Upload (Links-Tab)
// Typen + Helpers für die /api/files/*-Endpoints (Datei-Upload am Objekt mit
// Analyse-Status-Verfolgung). Die api-Methoden stehen am Ende des api-Objekts.

/** Ein Eintrag aus GET /api/files/list — eine am Objekt hochgeladene Datei. */
export interface DateiEintrag {
  id: string
  filename: string
  /** Originalgröße in Bytes. */
  size_bytes: number
  mime_type?: string | null
  /** Vom Backend erkannter Typ (z.B. 'Natural Program', 'Quellcode'). */
  detected_type?: string | null
  /** Analyse-Fortschritt: bereit|queued|verarbeitung|fertig|fehler|abgebrochen. */
  analyse_status?: string | null
  virtual_path?: string | null
  objekt_id?: string | null
  created_at?: string | null
  /** Fehlermeldung des Backends bei analyse_status = 'fehler'. */
  error?: string | null
}

/** Antwort von GET /api/files/view/{id} — Source-Code-Viewer (read-only). */
export interface DateiInhalt {
  filename: string
  content: string
}

/** Antwort von POST /api/files/analyse-batch. */
export interface BatchAnalyseAntwort {
  status?: string
  /** Anzahl der in die Warteschlange gestellten Dateien. */
  queued?: number
  uebersprungen?: number
}

/** fetch für die /api/files/*-Endpoints: Auth-Header, 401-Cleanup, kompakte
 *  Fehlermeldung, toleranter JSON-Lesezugriff (204/leerer Body → {}). Die
 *  Toleranz brauchts, weil DELETE/Batch-Endpoints teils leer antworten und
 *  req() in dem Fall bei r.json() werfen würde. */
async function dateiApiFetch<T>(
  pfad: string,
  methode: 'GET' | 'POST' | 'DELETE',
  form?: FormData,
  jsonBody?: string,
): Promise<T> {
  const headers: Record<string, string> = { ...authHeader() }
  if (jsonBody !== undefined) headers['Content-Type'] = 'application/json'
  const r = await fetch(pfad, { method: methode, body: form ?? jsonBody, headers })
  // Gleicher 401-Interceptor wie req(): ungültiger Token → Login erzwingen.
  if (r.status === 401 && !pfad.startsWith('/api/auth/')) {
    clearAuthToken()
    window.dispatchEvent(new Event('ki-auth-unauthorized'))
  }
  if (!r.ok) {
    const text = await r.text().catch(() => r.statusText)
    throw new Error(fehlermeldung(r.status, text))
  }
  if (r.status === 204) return {} as T
  const text = await r.text().catch(() => '')
  if (!text.trim()) return {} as T
  try { return JSON.parse(text) as T } catch { return {} as T }
}

/** FormData-Upload gegen /api/files/upload(+ -zip). KEIN Content-Type setzen —
 *  der Browser schreibt die multipart-Boundary selbst (siehe chatUpload).
 *  Objekt/Workspace/Flag/VirtualPath als Query-Params, Datei als Body. */
async function dateiUpload<T>(
  endpoint: '/api/files/upload' | '/api/files/upload-zip',
  file: File, objektId: string, workspaceId: string,
  virtualPath?: string, sofortAnalysieren = false,
): Promise<T> {
  const form = new FormData()
  form.append('file', file)
  const params = new URLSearchParams({
    objekt_id: objektId,
    workspace_id: workspaceId,
    sofort_analysieren: String(sofortAnalysieren),
  })
  if (virtualPath) params.set('virtual_path', virtualPath)
  return dateiApiFetch<T>(`${endpoint}?${params}`, 'POST', form)
}