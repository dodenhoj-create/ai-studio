// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { api, istComposeCode as istComposeCodeFn, istQueued, istStale, istValidiert, prozessEbeneVon, staleGrund, STATUS_FARBE, testErgebnis, TYP_HINWEIS, TYP_ICON, TYP_LABEL, validierungsFehler, istDeployt, deployPort, deployHealth, istPubliziert, publishImage, istEamTyp, type BaumNode, type ChatNachricht, type DateiEintrag, type DateiInhalt, type ETValidierungAntwort, type Link, type LinkTyp, type Objekt, type SnapshotMeta, type Status, type VersionMeta } from './api'
import EntscheidungstabelleEditor from './EntscheidungstabelleEditor'
import EntscheidungstabelleZusammenfassung from './EntscheidungstabelleZusammenfassung'

interface Props {
  objekt: Objekt | null
  aktualisiert: () => void
  /** Öffnet den Dialog "Kind-Objekt hinzufügen" für die gegebene Projekt-ID. */
  onAddChild: (id: string) => void
  /**
   * Öffnet den Template-Dialog (Konzept §17.5) für die gegebene Objekt-ID.
   * Der Button erscheint nur, wenn mindestens ein Template existiert.
   */
  onTemplateWaehlen?: (id: string) => void
  /** Wurzel(n) des offenen Projekts — Basis für die Link-Auswahlliste. */
  alleObjekte: BaumNode[]
  /** Optional: Klick auf ein verlinktes Objekt wählt es im Panel aus. */
  onObjektWaehlen?: (id: string) => void
  /** Optional: Toast-Meldung anzeigen (lebt in App, überlebt View-Wechsel). */
  onToast?: (text: string, art?: 'ok' | 'info' | 'fehler') => void
  /** EAM Bridge Mode: auf EAM-Objekten erscheint "🚀 In Julyve AI Studio öffnen" (§3.6.C). */
  onBridgeOeffnen?: (eamOid: string) => void
  /** Mobile: Panel füllt die Breite (statt fix 430px) und hat keinen Links-Rahmen. */
  mobile?: boolean
}

/** Baum zu einer flachen Liste aller Objekte auflösen (für Link-Auswahl). */
function flachMachen(wurzeln: BaumNode[]): Objekt[] {
  const out: Objekt[] = []
  const walk = (n: BaumNode) => {
    const { children: _kinder, ...rest } = n
    out.push({ ...rest, children: [] } as Objekt)
    ;(n.children ?? []).forEach(walk)
  }
  wurzeln.forEach(walk)
  return out
}

/**
 * Links auf das Dict-Format normalisieren (Konzept §18.9.3).
 * Objekte aus älteren Datenbeständen tragen Links noch als reine Strings.
 */
export function normalisiereLinks(links: unknown): Link[] {
  if (!Array.isArray(links)) return []
  return links.flatMap(l => {
    if (typeof l === 'string') {
      return [{ ziel_id: l, typ: 'verweis' as LinkTyp, beschreibung: '' }]
    }
    if (l && typeof l === 'object' && typeof (l as Link).ziel_id === 'string') {
      const link = l as Link
      return [{ ...link, typ: link.typ ?? 'verweis', beschreibung: link.beschreibung ?? '' }]
    }
    return []
  })
}

const STATUS_LISTE: Status[] = ['entwurf', 'verfeinert', 'generiert', 'verifiziert']

// --------------------------- Datei-Upload (Links-Tab unten, v009) Konstanten

/** Erlaubte Endungen für den DetailPanel-Upload: Natural (v009 Kapitel 14a)
 *  plus die bekannten Import-Typen (Spiegel von ImportDialog.ERLAUBTE_ENDUNGEN,
 *  das dort nicht exportiert ist). */
const DATEI_UPLOAD_ENDUNGEN = [
  // Natural
  '.nsp', '.nsm', '.nsa', '.nsd', '.nsl', '.nsh', '.nat',
  // Primär
  '.accdb', '.mdb', '.zip', '.tar', '.tar.gz', '.tgz', '.tar.bz2', '.tbz2', '.gz',
  '.py', '.js', '.ts', '.bas', '.java', '.cs', '.go', '.rb',
  '.exe', '.dll', '.asar', '.so', '.dylib', '.har',
  // Sekundär
  '.sql', '.csv', '.txt', '.json', '.md', '.xml', '.svg', '.html',
  '.xlsm', '.xlsx', '.xls', '.docx', '.doc', '.pdf',
  '.png', '.jpg', '.jpeg', '.webp',
]

/** Analyse-Status-Badges (v009): bereit=grau, queued=gelb, verarbeitung=blau,
 *  fertig=grün, fehler=rot, abgebrochen=orange. */
const STATUS_BADGE_DATEIEN: Record<string, { bg: string; fg: string }> = {
  bereit: { bg: '#353b45', fg: '#9aa0a6' },
  queued: { bg: 'rgba(251,191,36,0.15)', fg: '#fbbf24' },
  verarbeitung: { bg: 'rgba(76,139,245,0.18)', fg: '#7aa7f7' },
  fertig: { bg: 'rgba(52,211,153,0.15)', fg: '#34d399' },
  fehler: { bg: 'rgba(248,113,113,0.15)', fg: '#f87171' },
  abgebrochen: { bg: 'rgba(251,146,60,0.15)', fg: '#fb923c' },
}

/** Mini-Button für die Datei-Zeilen (Analysieren/Ansehen/Download/Löschen). */
const DATEI_BTN_MINI: React.CSSProperties = {
  background: 'transparent', border: '1px solid #3d4249', color: '#9aa0a6',
  borderRadius: 4, cursor: 'pointer', fontSize: 11, padding: '2px 7px',
  whiteSpace: 'nowrap',
}

/** Aktive Workspace-ID aus dem localStorage (gleicher Key wie App/TopNav/
 *  WorkspaceSettings — ki-dev-active-workspace). */
function dateiWsId(): string {
  try { return window.localStorage.getItem('ki-dev-active-workspace') || '' } catch { return '' }
}

/** Größe kompakt: B → KB (≥1024) → MB (≥1 MiB). */
function dateiGroesse(bytes: number): string {
  if (bytes >= 1024 * 1024) return `${(bytes / 1024 / 1024).toFixed(1)} MB`
  if (bytes >= 1024) return `${Math.round(bytes / 1024)} KB`
  return `${bytes} B`
}

/** Batch-Übersicht (ab 20 Dateien): Einträge nach detected_type gruppieren. */
function dateiBatchGruppen(dateien: DateiEintrag[]): Map<string, number> {
  const gruppen = new Map<string, number>()
  for (const d of dateien) {
    const typ = d.detected_type || 'Sonstiges'
    gruppen.set(typ, (gruppen.get(typ) ?? 0) + 1)
  }
  return gruppen
}

// Einfaches Zeilen-Rendering für Chat-Nachrichten (Codeblöcke + Text)
function Nachricht({ m }: { m: ChatNachricht }) {
  const teile = m.text.split(/```/)
  return (
    <div style={{ marginBottom: 8 }}>
      {teile.map((t, i) =>
        i % 2 === 1 ? (
          <pre key={i} style={{
            background: '#111318', border: '1px solid #2a2e35', borderRadius: 6,
            padding: 8, fontSize: 12, overflowX: 'auto', whiteSpace: 'pre-wrap',
          }}>{t.replace(/^\w*\n/, '')}</pre>
        ) : (
          <span key={i} style={{ whiteSpace: 'pre-wrap' }}>{t}</span>
        ),
      )}
    </div>
  )
}

export default function DetailPanel({ objekt, aktualisiert, onAddChild, onTemplateWaehlen, alleObjekte, onObjektWaehlen, onToast, onBridgeOeffnen, mobile = false }: Props) {
  const [chat, setChat] = useState<ChatNachricht[]>([])
  const [eingabe, setEingabe] = useState('')
  const [busy, setBusy] = useState<string | null>(null)
  const [tab, setTab] = useState<'inhalt' | 'uebersicht' | 'chat' | 'daten' | 'links'>('inhalt')
  const [linkZiel, setLinkZiel] = useState('')
  const [linkBusy, setLinkBusy] = useState(false)
  const [linkTyp, setLinkTyp] = useState<LinkTyp>('verweis')
  const [linkBeschreibung, setLinkBeschreibung] = useState('')
  const [alleFlach, setAlleFlach] = useState<Objekt[]>([])
  // Templates (§17.5): Nur wenn mindestens eines existiert, erscheint der
  // Button "Template wählen" neben "Verfeinern". Eimal beim Mount geladen —
  // Templates ändern sich nur, wenn Dateien unter templates/ hinzukommen.
  const [templatesVorhanden, setTemplatesVorhanden] = useState(false)
  // Traceability (§18.9.3): 'ersetzt'-Links — ausgehend und eingehend.
  // Die eingehenden kann das Backend nicht indexieren (kein Reverse-Index),
  // deshalb werden sie aus den Link-Listen der Projekt-Objekte gesammelt.
  const [ersetztAusgehend, setErsetztAusgehend] = useState<Link[]>([])
  const [ersetztEingehend, setErsetztEingehend] = useState<Link[]>([])
  const chatEnde = useRef<HTMLDivElement>(null)
  // Voller Konzept-Kreislauf: renderung.md des Objekts (Rendering-Tab) und
  // Quelldatei-Buttons (data.source_files). renderungText null → Tab aus.
  const [renderungText, setRenderungText] = useState<string | null>(null)
  const [quelldateiBusy, setQuelldateiBusy] = useState<string | null>(null)

  // Baum-Objekte als Fallback (falls GET /api/objekte noch nicht geladen ist)
  const ausBaum = useMemo(() => flachMachen(alleObjekte), [alleObjekte])
  const bekannt = alleFlach.length ? alleFlach : ausBaum

  const ladeChat = useCallback(async (id: string) => {
    try { setChat(await api.chatLesen(id)) } catch { setChat([]) }
  }, [])

  useEffect(() => {
    if (objekt) { void ladeChat(objekt.id); setTab('inhalt') }
  }, [objekt?.id, ladeChat, objekt])

  useEffect(() => {
    chatEnde.current?.scrollIntoView({ behavior: 'smooth' })
  }, [chat])

  // Alle Objekte flach laden (Link-Auswahlliste, auch außerhalb des Teilbaums)
  useEffect(() => {
    let abbruch = false
    const wsId = window.localStorage.getItem('ki-dev-active-workspace') || undefined
    void api.alleObjekte(wsId)
      .then(o => { if (!abbruch) setAlleFlach(o) })
      .catch(() => { /* Fallback: Baum-Objekte */ })
    return () => { abbruch = true }
  }, [objekt?.id, objekt?.links])

  // Templates (§17.5): bestimmt, ob der "Template wählen"-Button sichtbar ist.
  useEffect(() => {
    let abbruch = false
    void api.templates()
      .then(r => { if (!abbruch) setTemplatesVorhanden(r.templates.length > 0) })
      .catch(() => { if (!abbruch) setTemplatesVorhanden(false) })
    return () => { abbruch = true }
  }, [])

  // Traceability laden: ausgehende 'ersetzt'-Links dieses Objekts plus die
  // eingehenden (Objekte, die dieses Objekt ersetzen). §18.9.3
  useEffect(() => {
    if (!objekt) return
    let abbruch = false
    const id = objekt.id
    void (async () => {
      try {
        const aus = await api.links(id, 'ersetzt')
        if (!abbruch) setErsetztAusgehend(aus)
      } catch { if (!abbruch) setErsetztAusgehend([]) }
      try {
        const alle = await api.alleObjekte(window.localStorage.getItem('ki-dev-active-workspace') || undefined)
        const ein: Link[] = []
        for (const o of alle) {
          if (o.id === id) continue
          const linksDesAnderen = normalisiereLinks(o.links)
            .filter(l => l.typ === 'ersetzt' && l.ziel_id === id)
          for (const l of linksDesAnderen) {
            ein.push({ ...l, ziel_id: o.id, ziel: o })
          }
        }
        if (!abbruch) setErsetztEingehend(ein)
      } catch { if (!abbruch) setErsetztEingehend([]) }
    })()
    return () => { abbruch = true }
  }, [objekt?.id, objekt?.links, objekt])

  // renderung.md laden (voller Konzept-Kreislauf): GET /api/objekte/{id}/
  // renderung — 404 oder leer → null → der Rendering-Tab wird ausgeblendet.
  // Refetch bei Objekt-Wechsel und nach Objekt-Updates (PATCH regeneriert
  // renderung.md serverseitig).
  useEffect(() => {
    if (!objekt) { setRenderungText(null); return }
    let abbruch = false
    const id = objekt.id
    void api.renderung(id)
      .then(t => { if (!abbruch) setRenderungText(t) })
      .catch(() => { if (!abbruch) setRenderungText(null) })
    return () => { abbruch = true }
  }, [objekt?.id, objekt])

  // Quelldatei-Liste (voller Konzept-Kreislauf): data.source_files →
  // relative Pfade ins Konzept-Verzeichnis (/app/konzept, Bind-Mount).
  const quelleListe = useMemo(() => {
    const sf: unknown = objekt?.data?.source_files
    return Array.isArray(sf)
      ? sf.filter((p): p is string => typeof p === 'string' && p.length > 0)
      : []
  }, [objekt])

  // Quelldatei via API-Proxy laden und als Blob in neuem Browser-Tab zeigen
  // (ein Direkt-Link geht nicht: der Endpoint braucht den Bearer-Header).
  const oeffneQuelldatei = async (pfad: string) => {
    try {
      setQuelldateiBusy(pfad)
      if (!objekt) return
      const text = await api.konzeptDatei(pfad, objekt.id)
      if (text === null) {
        onToast?.(`Quelldatei nicht gefunden: ${pfad}`, 'fehler')
        return
      }
      const blob = new Blob([text], { type: 'text/plain;charset=utf-8' })
      const url = URL.createObjectURL(blob)
      window.open(url, '_blank', 'noopener')
      setTimeout(() => URL.revokeObjectURL(url), 60_000)
    } catch (e) {
      onToast?.(`Quelldatei-Fehler: ${e instanceof Error ? e.message : String(e)}`, 'fehler')
    } finally {
      setQuelldateiBusy(null)
    }
  }

  // Mobile: Panel füllt die Breite; Desktop: fixe 480px (breiter für mehr Lesekomfort).
  const breiteStil: React.CSSProperties = mobile
    ? { width: '100%', minWidth: 0, height: '100%', borderLeft: 'none' }
    : { width: 480, minWidth: 480, borderLeft: '1px solid #2a2e35' }

  // Versionen (§14) + ET-Validierung (§10.3): State-Blöcke. Hooks MÜSSEN vor
  // dem Early-Return (!objekt) laufen — sonst React-Fehler #310
  // ("Rendered more hooks than during the previous render").
  const [versionenOffen, setVersionenOffen] = useState(false)
  const [versionen, setVersionen] = useState<VersionMeta[]>([])
  const [versionenLaden, setVersionenLaden] = useState(false)
  const [versionenBusyVid, setVersionenBusyVid] = useState<string | null>(null)
  // Objekt-Snapshots (Phase 6, Undo): State-Blöcke — ebenfalls vor dem
  // Early-Return, damit die Hook-Reihenfolge stabil bleibt.
  const [snapsOffen, setSnapsOffen] = useState(false)
  const [snaps, setSnaps] = useState<SnapshotMeta[]>([])
  const [snapsLaden, setSnapsLaden] = useState(false)
  const [snapsBusyId, setSnapsBusyId] = useState<string | null>(null)
  const [etValidOffen, setEtValidOffen] = useState(false)
  const [etValid, setEtValid] = useState<ETValidierungAntwort | null>(null)

  // Datei-Upload (v009, Links-Tab unten): Liste + Upload-Status + Source-Viewer.
  // Hooks MÜSSEN vor dem Early-Return stehen (React #310, siehe oben).
  const [dateien, setDateien] = useState<DateiEintrag[]>([])
  const [dateiLaden, setDateiLaden] = useState(false)
  const [dateiBusy, setDateiBusy] = useState<string | null>(null)
  const [sofortAnalyse, setSofortAnalyse] = useState(false)
  const [dateiViewer, setDateiViewer] = useState<DateiInhalt | null>(null)
  const dateiFormRef = useRef<HTMLInputElement>(null)

  /** Datei-Liste des Objekts neu laden (GET /api/files/list + aktiver Workspace). */
  const ladeDateien = useCallback(async (id: string) => {
    setDateiLaden(true)
    try { setDateien(await api.fileList(id, dateiWsId())) }
    catch { setDateien([]) }
    finally { setDateiLaden(false) }
  }, [])

  // Liste beim Mount und nach jedem Objekt-Wechsel frisch laden.
  useEffect(() => {
    if (objekt) void ladeDateien(objekt.id)
    else setDateien([])
  }, [objekt?.id, ladeDateien, objekt])

  /** Ausgewählte Dateien hochladen (sequenziell, danach Liste frisch).
   *  Archive (.zip/.tar/.gz/.tgz) gehen an upload-zip (Backend entpackt),
   *  alles andere an /upload (Konzept 14a §2.2 „📦 ZIP entpacken"). */
  const ARCHIV_ENDUNGEN = ['.zip', '.tar', '.gz', '.tgz']
  const dateiIstArchiv = (f: File) =>
    ARCHIV_ENDUNGEN.some(e => f.name.toLowerCase().endsWith(e))
  const dateienHochladen = async (auswahl: FileList | null) => {
    const liste = Array.from(auswahl ?? [])
    if (!objekt || liste.length === 0) return
    setDateiBusy('upload')
    try {
      let fehler = 0
      for (const f of liste) {
        try {
          if (dateiIstArchiv(f)) {
            await api.fileUploadZip(f, objekt.id, dateiWsId(), undefined, sofortAnalyse)
          } else {
            await api.fileUpload(f, objekt.id, dateiWsId(), undefined, sofortAnalyse)
          }
        } catch { fehler++ }
      }
      if (fehler > 0) {
        onToast?.(`Upload: ${liste.length - fehler} ok · ${fehler} fehlgeschlagen`, 'fehler')
      } else {
        onToast?.(`${liste.length} Datei(en) hochgeladen`, 'ok')
      }
      await ladeDateien(objekt.id)
    } finally {
      setDateiBusy(null)
    }
  }

  const dateiAnalysieren = async (d: DateiEintrag) => {
    if (!objekt) return
    setDateiBusy(d.id)
    try {
      await api.fileAnalyse(d.id)
      onToast?.(`Analyse gestartet: ${d.filename}`, 'info')
      await ladeDateien(objekt.id)
    } catch (e) { onToast?.(`Analyse-Fehler: ${e instanceof Error ? e.message : String(e)}`, 'fehler') }
    finally { setDateiBusy(null) }
  }

  const dateiAbbrechen = async (d: DateiEintrag) => {
    if (!objekt) return
    setDateiBusy(d.id)
    try {
      await api.fileCancel(d.id)
      await ladeDateien(objekt.id)
    } catch (e) { onToast?.(`Abbrechen-Fehler: ${e instanceof Error ? e.message : String(e)}`, 'fehler') }
    finally { setDateiBusy(null) }
  }

  const dateiAnsehen = async (d: DateiEintrag) => {
    setDateiBusy(d.id)
    try {
      const inhalt = await api.fileView(d.id)
      setDateiViewer({ filename: inhalt.filename || d.filename, content: inhalt.content ?? '' })
    } catch (e) { onToast?.(`Ansehen fehlgeschlagen: ${e instanceof Error ? e.message : String(e)}`, 'fehler') }
    finally { setDateiBusy(null) }
  }

  const dateiHerunterladen = async (d: DateiEintrag) => {
    setDateiBusy(d.id)
    try {
      const blob = await api.fileDownload(d.id)
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = d.filename || 'datei'
      document.body.appendChild(a)
      a.click()
      a.remove()
      setTimeout(() => URL.revokeObjectURL(url), 60_000)
    } catch (e) { onToast?.(`Download-Fehler: ${e instanceof Error ? e.message : String(e)}`, 'fehler') }
    finally { setDateiBusy(null) }
  }

  const dateiLoeschen = async (d: DateiEintrag) => {
    if (!objekt) return
    setDateiBusy(d.id)
    try {
      await api.fileDelete(d.id)
      onToast?.(`Gelöscht: ${d.filename}`, 'info')
      await ladeDateien(objekt.id)
    } catch (e) { onToast?.(`Löschen fehlgeschlagen: ${e instanceof Error ? e.message : String(e)}`, 'fehler') }
    finally { setDateiBusy(null) }
  }

  /** Batch-Analyse aller bereit-stehenden Dateien (/api/files/analyse-batch). */
  const dateiBatchAnalysieren = async () => {
    if (!objekt) return
    setDateiBusy('batch')
    try {
      const r = await api.fileBatchAnalyse(objekt.id, dateiWsId())
      onToast?.(`Batch-Analyse gestartet (${r.queued ?? 0} in Warteschlange)`, 'info')
      await ladeDateien(objekt.id)
    } catch (e) { onToast?.(`Batch-Fehler: ${e instanceof Error ? e.message : String(e)}`, 'fehler') }
    finally { setDateiBusy(null) }
  }

  if (!objekt) {
    return (
      <div style={{
        ...breiteStil,
        display: 'flex', alignItems: 'center', justifyContent: 'center',
        color: '#6b7280', fontSize: 14, fontFamily: 'system-ui, sans-serif',
      }}>
        Objekt auswählen…
      </div>
    )
  }

  // KI-Empfehlung (Varianten aus der Verfeinerung, Feature 1)
  const recommended = objekt.data?.recommended
  const begruendung = typeof objekt.data?.begruendung === 'string'
    ? (objekt.data.begruendung as string)
    : undefined
  const hatEmpfehlung = typeof recommended === 'boolean'
  // §18.13: Prozess-Stufe für Badge + Hand-out-Hinweis am Limit.
  const prozessStufe = prozessEbeneVon(objekt)

  // Default Blueprint (§18.12): Open-Source-Check der Wurzel-Idee. Bei einem
  // Volltreffer stehen statt einer tiefen Hierarchie direkt die SBBs im Baum
  // (docker-compose.yml, .env.example, Umgebungsvariablen).
  const blueprintMatch = typeof objekt.data?.blueprint_match === 'string'
    ? (objekt.data.blueprint_match as string)
    : undefined
  const blueprintLoesung = typeof objekt.data?.loesung === 'string'
    ? (objekt.data.loesung as string)
    : undefined
  const blueprintBegruendung = typeof objekt.data?.blueprint_begruendung === 'string'
    ? (objekt.data.blueprint_begruendung as string)
    : undefined
  const istVolltreffer = blueprintMatch === 'volltreffer'
  const blueprintKinder = istVolltreffer
    ? bekannt.filter(o => o.parent === objekt.id)
    : []

  // Stale-State-Management (§18.14.2/§18.14.3): ein ET-/Build-Standard-/
  // Code-Wechsel markiert abhängige Objekte mit `data.stale`. Das Badge zeigt
  // IMMER den gleichen Warn-Look, unabhängig vom Grund.
  const stale = istStale(objekt)
  const staleReason = staleGrund(objekt)
  // Validation-Loop (§18.14.1): 'validated ✓' nur auf geprüften Compose-Artefakten.
  const validated = istValidiert(objekt)
  const validationError = validierungsFehler(objekt)
  const istComposeCode = istComposeCodeFn(objekt)
  // COM-Analyse verfügbar? (Access-DB Import mit import_pfad, §18.12)
  const hatImportPfad = !!(objekt.data as Record<string, unknown>)?.import_pfad
  // Execution Layer (§18.15): Deploy-Status + Test-Ergebnis.
  const deployt = istDeployt(objekt)
  const dPort = deployPort(objekt)
  const dHealth = deployHealth(objekt)
  const tErgebnis = testErgebnis(objekt)
  const publiziert = istPubliziert(objekt)
  const pImage = publishImage(objekt)

  const senden = async () => {
    const text = eingabe.trim()
    if (!text || busy) return
    setEingabe('')
    setBusy('chat')
    // Optimistisch User-Nachricht anzeigen
    setChat(c => [...c, { ts: Date.now() / 1000, role: 'user', text }])
    try {
      const r = await api.chatSenden(objekt.id, text)
      setChat(c => [...c, { ts: Date.now() / 1000, role: 'assistant', text: r.antwort }])
    } catch (e) {
      setChat(c => [...c, {
        ts: Date.now() / 1000, role: 'assistant',
        text: `⚠️ Fehler: ${e instanceof Error ? e.message : e}`,
      }])
    } finally {
      setBusy(null)
    }
  }

  const verfeinern = async () => {
    setBusy('verfeinern')
    try {
      const r = await api.verfeinern(objekt.id)
      if (istQueued(r)) {
        // Queue-Modus (19.9): Job pollen, bis er fertig ist.
        onToast?.('Verfeinerung: Wird verarbeitet... (Warteschlange)', 'info')
        const job = await api.queueWarten(r.job.job_id!, {
          onStatus: st => { if (st.status === 'laufend') onToast?.('Verfeinerung laeuft...', 'info') },
        })
        if (job.status !== 'fertig') {
          alert(`Verfeinerung fehlgeschlagen: ${job.fehler ?? job.status}`)
          return
        }
        onToast?.('Verfeinerung abgeschlossen.', 'ok')
      }
      aktualisiert()
    } catch (e) {
      alert(`Fehler: ${e instanceof Error ? e.message : e}`)
    } finally { setBusy(null) }
  }

  // ---------------- Versionen (§14) ----------------
  const versionenOeffnen = async () => {
    if (!objekt) return
    setVersionenOffen(true)
    setVersionenLaden(true)
    try {
      const r = await api.versionen(objekt.id)
      setVersionen(r.versionen)
    } catch (e) {
      onToast?.(`Versionen konnten nicht geladen werden: ${e instanceof Error ? e.message : e}`, 'fehler')
      setVersionen([])
    } finally {
      setVersionenLaden(false)
    }
  }

  const versionRollback = async (v: VersionMeta) => {
    if (!objekt) return
    const bestaetigt = window.confirm(
      `Projekt auf Stand vom ${v.timestamp} (${v.aktion}) zurücksetzen?\n\n` +
      `Der aktuelle Stand wird vorher als Sicherheits-Snapshot gespeichert. ` +
      `Objekte, die nach diesem Snapshot erzeugt wurden, werden als stale ` +
      `markiert (nicht gelöscht).`)
    if (!bestaetigt) return
    setVersionenBusyVid(v.id)
    try {
      const r = await api.versionRollback(objekt.id, v.id)
      onToast?.(
        `Rollback abgeschlossen: ${r.wiederhergestellt} Objekte wiederhergestellt` +
        (r.stale_markiert.length
          ? `, ${r.stale_markiert.length} als stale markiert`
          : '') + '.', 'ok')
      setVersionenOffen(false)
      aktualisiert()
    } catch (e) {
      onToast?.(`Rollback fehlgeschlagen: ${e instanceof Error ? e.message : e}`, 'fehler')
    } finally {
      setVersionenBusyVid(null)
    }
  }

  const AKTION_LABEL: Record<VersionMeta['aktion'], string> = {
    verfeinern: '↓ Verfeinern',
    verfeinern_vollstaendig: '⏬⏬ Vollständig verfeinern',
    generieren: '⚙ Code generiert',
    neu_generieren: '🔄 Neu generiert',
    rollback_pre: '🛡 Sicherung (vor Rollback)',
    rollback: '↩ Rollback abgeschlossen',
  }

  // ---------------- Objekt-Snapshots (Phase 6, Undo) ----------------
  const SNAP_ACTION_LABEL: Record<SnapshotMeta['action'], string> = {
    verfeinern: '↓ Verfeinern',
    codegen: '⚙ CodeGen',
    manual_edit: '✏️ Manuelle Bearbeitung',
    import: '📥 Import',
    neu_generieren: '🔄 Neu generiert',
    restore: '↩ Sicherung (vor Restore)',
  }

  const snapshotsOeffnen = async () => {
    if (!objekt) return
    setSnapsOffen(true)
    setSnapsLaden(true)
    try {
      const r = await api.objektSnapshots(objekt.id)
      setSnaps(r.snapshots)
    } catch (e) {
      onToast?.(`Snapshots konnten nicht geladen werden: ${e instanceof Error ? e.message : e}`, 'fehler')
      setSnaps([])
    } finally {
      setSnapsLaden(false)
    }
  }

  const snapshotRestore = async (s: SnapshotMeta) => {
    if (!objekt) return
    const bestaetigt = window.confirm(
      `Wirklich wiederherstellen?\n\nObjekt "${objekt.title}" wird auf den Stand ` +
      `vom ${s.timestamp} (Aktion: ${SNAP_ACTION_LABEL[s.action] ?? s.action}) zurückgesetzt. ` +
      `Die aktuellen Daten werden überschrieben — sie werden vorher als ` +
      `Sicherungs-Snapshot gesichert (Restore ist selbst wieder undo-bar).`)
    if (!bestaetigt) return
    setSnapsBusyId(s.id)
    try {
      const r = await api.snapshotRestore(objekt.id, s.id)
      onToast?.(
        `Wiederhergestellt (Stand vom ${r.snapshot_zeit})` +
        (r.safety_snapshot ? ` — vorheriger Stand als ${r.safety_snapshot} gesichert.` : '.'),
        'ok')
      setSnapsOffen(false)
      aktualisiert()
    } catch (e) {
      onToast?.(`Restore fehlgeschlagen: ${e instanceof Error ? e.message : e}`, 'fehler')
    } finally {
      setSnapsBusyId(null)
    }
  }

  const snapshotLoeschen = async (s: SnapshotMeta) => {
    if (!objekt) return
    if (!window.confirm(`Snapshot vom ${s.timestamp} wirklich löschen?`)) return
    setSnapsBusyId(s.id)
    try {
      await api.snapshotLoeschen(objekt.id, s.id)
      setSnaps(prev => prev.filter(x => x.id !== s.id))
      onToast?.('Snapshot gelöscht.', 'ok')
    } catch (e) {
      onToast?.(`Löschen fehlgeschlagen: ${e instanceof Error ? e.message : e}`, 'fehler')
    } finally {
      setSnapsBusyId(null)
    }
  }

  // 'Abstrahieren ↑' (Konzept §18.9.2): KI leitet aus den Kindern ein
  // übergeordnetes Objekt ab. Das Original bleibt erhalten und ist per
  // 'ersetzt'-Link (Traceability) mit dem Neuen verbunden.
  const abstrahieren = async () => {
    setBusy('abstrahieren')
    try {
      const r = await api.abstrahieren(objekt.id)
      if (r.fehler || !r.erzeugt?.length) {
        alert(r.fehler ?? 'Die KI hat kein Objekt erzeugt.')
        return
      }
      const neu = r.erzeugt[0]
      alert(`Abstrahiert zu ${TYP_LABEL[neu.type]} „${neu.title}“` +
        (r.modell ? ` (Modell: ${r.modell})` : ''))
      aktualisiert()
    } catch (e) {
      alert(`Fehler: ${e instanceof Error ? e.message : e}`)
    } finally { setBusy(null) }
  }

  // 'Vollständig verfeinern ⏬⏬' (Konzept §10.1a): baut die komplette
  // Hierarchie in einem Aufruf — idee → konzept + design → datenmodell/prozess/
  // modul → code. Varianten werden wie beim schrittweisen Verfeinern erzeugt
  // (data.recommended); abgestiegen wird nur in die empfohlene Variante. Der
  // Lauf endet organisch, sobald die KI nichts mehr zerlegt — das sind viele
  // KI-Calls hintereinander (mehrere Minuten), deshalb Lade-Animation und
  // Ergebnis als Toast.
  const verfeinernVollstaendig = async () => {
    setBusy('vollstaendig-verfeinern')
    try {
      const r = await api.verfeinernVollstaendig(objekt.id)
      if (istQueued(r)) {
        // Queue-Modus (§19.9, Befund 22.12.): SYNCHRON überlebte der Lauf die
        // ~100 s des Cloudflare-Tunnels nicht (HTTP 524 OHNE Ergebnis) — jetzt
        // job pollen. Ein vollständiger Baum dauert MINUTEN: Cap 60 Min statt
        // der 5-Minuten-Default. Teilbäume, die während des Laufs entstehen,
        // landen mit aktualisiert() im Baum.
        onToast?.('Vollständige Verfeinerung: Wird verarbeitet... (Warteschlange)', 'info')
        let laufToast = false
        const job = await api.queueWarten(r.job.job_id!, {
          maxMs: 60 * 60 * 1000,
          onStatus: st => {
            if (st.status === 'laufend' && !laufToast) {
              laufToast = true
              onToast?.('Vollständige Verfeinerung laeuft... (kann mehrere Minuten dauern)', 'info')
            }
          },
        })
        if (job.status !== 'fertig') {
          onToast?.(
            `Vollständige Verfeinerung fehlgeschlagen: ${job.fehler ?? job.status}`,
            'fehler')
        } else {
          onToast?.('Vollständige Hierarchie erstellt ✓', 'ok')
        }
        aktualisiert()
        return
      }
      if (!r.anzahl_erzeugt) {
        // Nichts zu tun: Blatt-Typ (code/attribut/test) oder bereits verfeinert.
        const grund = r.uebersprungen[0]?.grund
        onToast?.(grund
          ? `Nichts zu verfeinern (${grund}).`
          : 'Nichts zu verfeinern — die Hierarchie steht bereits.',
          'info')
        return
      }
      // Default Blueprint (§18.12): Der Volltreffer hat die Hierarchie
      // kurzgeschlossen — kein Konzept/Prozess/Codegen-Baum, sondern direkt SBBs.
      if (r.blueprint_match === 'volltreffer') {
        onToast?.(
          `Blueprint-Volltreffer: ${r.loesung ?? 'OSS-Lösung'} ✓ — ` +
          `${r.anzahl_erzeugt} SBBs direkt generiert (Ebenen 2+3 übersprungen).`,
          'ok')
        aktualisiert()
        return
      }
      const gebaut = [...new Set(r.erzeugte_typen)].join(', ')
      onToast?.(
        `Vollständige Hierarchie erstellt: ${r.anzahl_erzeugt} Objekte ` +
        `(${gebaut}), Tiefe ${r.max_tiefe}` +
        (r.garantie ? ' ✓' : ` (offen: ${r.fehlende_ebenen.join(', ')})`),
        r.garantie ? 'ok' : 'info')
      aktualisiert()
    } catch (e) {
      onToast?.(`Fehler: ${e instanceof Error ? e.message : e}`, 'fehler')
    } finally { setBusy(null) }
  }

  // 'Build & Publish' (§18.15 Flow 4): Projekt bauen und auf
  // DockerHub veröffentlichen. Nur für Wurzel-Ideen mit data.status === "deployed".
  const buildAndPublish = async () => {
    if (!objekt) return
    if (!confirm(
      'Projekt bauen und auf DockerHub veröffentlichen?\n\n' +
      'Hermes Desktop führt setup-and-push.ps1 aus (docker compose build + push).'
    )) return
    setBusy('build-publish')
    try {
      const r = await api.buildAndPublish(objekt.id)
      onToast?.(
        `Veröffentlicht ✓ ${r.image} (${r.size_mb} MB)`,
        'ok')
      aktualisiert()
    } catch (e) {
      onToast?.(`Build & Publish fehlgeschlagen: ${e instanceof Error ? e.message : e}`, 'fehler')
    } finally { setBusy(null) }
  }

  // Knoten löschen (mit allen Kindern, rekursiv).
  const loeschen = async () => {
    if (!objekt) return
    const titel = objekt.title || objekt.type
    if (!confirm(
      `"${titel}" löschen?\n\n` +
      'Alle Kind-Objekte werden ebenfalls gelöscht. Diese Aktion kann nicht rückgängig gemacht werden.'
    )) return
    setBusy('loeschen')
    try {
      await api.loeschen(objekt.id)
      onToast?.(`"${titel}" gelöscht.`, 'info')
      aktualisiert()  // Baum aktualisiert, Panel zeigt gelöschtes Objekt nicht mehr
    } catch (e) {
      onToast?.(`Löschen fehlgeschlagen: ${e instanceof Error ? e.message : e}`, 'fehler')
    } finally { setBusy(null) }
  }

  // 'vollständig abstrahieren ⏫⏫' (Konzept §18.9.5b): baut die komplette
  // Hierarchie in einem Aufruf — code → datenmodell + prozess → design →
  // konzept → idee. Das sind mehrere KI-Calls hintereinander (30-60 s), deshalb
  // zeigt der Button eine Lade-Animation und die fertige Leiter einen Toast.
  const abstrahierenVollstaendig = async () => {
    setBusy('vollstaendig')
    try {
      const r = await api.abstrahierenVollstaendig(objekt.id)
      const gebaut = r.erzeugte_typen.filter(Boolean)
      if (!gebaut.length) {
        // Nichts zu tun: keine untere Ebene vorhanden (z.B. nur attribute).
        onToast?.(r.warnungen[0] ??
          'Keine abstrahierbare Ebene gefunden — die Hierarchie ist bereits vollständig.',
          'info')
        return
      }
      onToast?.(
        `Vollständige Hierarchie erstellt: ${gebaut.join(' → ')}` +
        (r.garantie ? ' ✓' : ` (offen: ${r.fehlende_ebenen.join(', ')})`),
        r.garantie ? 'ok' : 'info')
    } catch (e) {
      onToast?.(`Fehler: ${e instanceof Error ? e.message : e}`, 'fehler')
    } finally { setBusy(null) }
  }

  // 'Transformieren 🔀' (§18.21 Phase 7 / §18.22): legt am design-Knoten drei
  // Technologie-Stacks als Varianten-Kinder an. Statisch (kein LLM), deshalb
  // kein langer Ladevorgang. User wählt danach Variante → verfeinern.
  const transformieren = async () => {
    setBusy('transformieren')
    try {
      const r = await api.transformieren(objekt.id)
      const empfohlen = r.varianten.find(v => v.data?.recommended === true)
      onToast?.(
        `3 Technologie-Varianten angelegt` +
        (empfohlen ? ` — empfohlen: ${empfohlen.title}` : ''),
        'ok')
      aktualisiert()
    } catch (e) {
      onToast?.(`Fehler: ${e instanceof Error ? e.message : e}`, 'fehler')
    } finally { setBusy(null) }
  }

  const generieren = async () => {
    setBusy('generieren')
    try {
      const r = await api.generieren(objekt.id)
      if (istQueued(r)) {
        // Queue-Modus (19.9): Job pollen, bis er fertig ist.
        onToast?.('Code-Generierung: Wird verarbeitet... (Warteschlange)', 'info')
        const job = await api.queueWarten(r.job.job_id!, {
          onStatus: st => { if (st.status === 'laufend') onToast?.('Code-Generierung laeuft...', 'info') },
        })
        if (job.status !== 'fertig') {
          alert(`Code-Generierung fehlgeschlagen: ${job.fehler ?? job.status}`)
          return
        }
        onToast?.('Code generiert.', 'ok')
      } else if ('pfad' in r) {
        const modus = r.modus === 'fallback' ? ' (regelbasiert, ohne LLM)' : ''
        alert(`Code generiert: ${r.pfad}${modus}\nModell: ${r.modell}`)
      }
      aktualisiert()
    } catch (e) {
      alert(`Fehler: ${e instanceof Error ? e.message : e}`)
    } finally { setBusy(null) }
  }

  const testsGenerieren = async () => {
    setBusy('tests')
    try {
      const r = await api.testsGenerieren(objekt.id)
      alert(`${r.anzahl_tests} Testfälle generiert (1 Regel = 1 Test).`)
      aktualisiert()
    } catch (e) {
      alert(`Fehler: ${e instanceof Error ? e.message : e}`)
    } finally { setBusy(null) }
  }

  // 'Neu generieren' (§18.14.2 Punkt 5): der Nutzer weist die KI an, den Code
  // unter Berücksichtigung der neuen ET-Regeln zu aktualisieren. Der Aufruf
  // räumt die Stale-Flags und generiert neu; danach läuft die Validation-Loop.
  const neuGenerieren = async () => {
    setBusy('neu-generieren')
    try {
      const r = await api.neuGenerieren(objekt.id)
      const v = r.validierung
      const zusatz = v
        ? (v.valid ? ' — validiert ✓' : ` — Validierung fehlgeschlagen: ${v.fehler}`)
        : ''
      alert(`Neu generiert: ${r.pfad}${zusatz}\nModell: ${r.modell}`)
      aktualisiert()
    } catch (e) {
      alert(`Fehler: ${e instanceof Error ? e.message : e}`)
    } finally { setBusy(null) }
  }

  // Validation-Loop manuell anstoßen (§18.14.1) — z.B. nach manueller Korrektur
  // im Code-Viewer. Bei Fehler steht der validation_error am Objekt.
  const validieren = async () => {
    setBusy('validieren')
    try {
      const r = await api.validieren(objekt.id)
      alert(r.valid
        ? `Compose-Validierung erfolgreich (Quelle: ${r.quelle}).`
        : `Validierung fehlgeschlagen (${r.quelle}):\n${r.fehler}`)
      aktualisiert()
    } catch (e) {
      alert(`Fehler: ${e instanceof Error ? e.message : e}`)
    } finally { setBusy(null) }
  }

  // ET-Validierung (Konzept §10.3): Vollständigkeit/Konsistenz/Redundanz/Else.
  // Ergebnis landet im Modal, zusätzlich in data.et_validiert am Objekt.
  const validierenET = async () => {
    setBusy('validieren-et')
    try {
      const r = await api.validierenET(objekt.id)
      setEtValid(r)
      setEtValidOffen(true)
      aktualisiert()
    } catch (e) {
      alert(`ET-Validierung fehlgeschlagen: ${e instanceof Error ? e.message : e}`)
    } finally { setBusy(null) }
  }

  // COM-Analyse (§18.12): Forms/Reports/VBA aus Access-DB extrahieren.
  // Nur sichtbar auf Idee-Objekten mit import_pfad (Access-DB Import).
  const comAnalysieren = async () => {
    if (!objekt) return
    setBusy('com-extras')
    try {
      const r = await api.comExtras(objekt.id)
      onToast?.(
        `COM-Analyse ✓ ${r.kinder_erstellt} Objekte `
        + `(Forms/Reports/VBA/Module)`, 'ok')
      aktualisiert()
    } catch (e) {
      onToast?.(
        `COM-Analyse fehlgeschlagen: ${e instanceof Error ? e.message : e}`,
        'fehler')
    } finally { setBusy(null) }
  }

  // Deploy (§18.15 Flow 2): nur auf validierten Compose-Artefakten. Hermes
  // Desktop startet den Container (docker compose up -d + Healthcheck).
  const deployen = async () => {
    if (!window.confirm(
      'Deploy startet den Container über Hermes Desktop (docker compose up -d). '
      + 'Der Deploy gilt als Bestätigung (§18.15). Fortfahren?')) return
    setBusy('deploy')
    try {
      const r = await api.deploy(objekt.id)
      if (r.deployed) {
        alert(`Deployed ✓\nContainer: ${r.container_id || '(unbekannt)'}\n`
          + `Port: ${r.port ?? '?'}  Health: ${r.health ?? 'unknown'}`)
      } else {
        alert(`Deploy fehlgeschlagen:\n${r.fehler || 'unbekannter Fehler'}`)
      }
      aktualisiert()
    } catch (e) {
      alert(`Fehler: ${e instanceof Error ? e.message : e}`)
    } finally { setBusy(null) }
  }

  // Tests ausführen (§18.15 Flow 3): Hermes führt pytest/npm test aus, das
  // Ergebnis steht danach in `data.results` am test-Objekt.
  const testsAusfuehren = async () => {
    setBusy('run-tests')
    try {
      const r = await api.runTests(objekt.id)
      alert(`Tests ausgeführt (${r.language ?? 'python'}):\n`
        + `${r.passed ?? 0} passed, ${r.failed ?? 0} failed\n\n`
        + String(r.output ?? '').slice(0, 1500))
      aktualisiert()
    } catch (e) {
      alert(`Fehler: ${e instanceof Error ? e.message : e}`)
    } finally { setBusy(null) }
  }

  const statusSetzen = async (s: Status) => {
    await api.update(objekt.id, { status: s })
    aktualisiert()
  }

  const beschreibungSpeichern = async (neu: string) => {
    if (neu !== objekt.beschreibung) {
      await api.update(objekt.id, { beschreibung: neu })
      aktualisiert()
    }
  }

  const linkHinzufuegen = async () => {
    if (!linkZiel || linkBusy) return
    setLinkBusy(true)
    try {
      await api.linkHinzufuegen(objekt.id, linkZiel, linkTyp,
                                linkBeschreibung.trim())
      setLinkZiel('')
      setLinkBeschreibung('')
      aktualisiert()
    } catch (e) {
      alert(`Fehler beim Verlinken: ${e instanceof Error ? e.message : e}`)
    } finally {
      setLinkBusy(false)
    }
  }

  const linkEntfernen = async (zielId: string, typ?: LinkTyp) => {
    try {
      await api.linkEntfernen(objekt.id, zielId, typ)
      aktualisiert()
    } catch (e) {
      alert(`Fehler beim Entfernen des Links: ${e instanceof Error ? e.message : e}`)
    }
  }

  const links = normalisiereLinks(objekt.links)
  const linkKandidaten = bekannt
    .filter(o => o.id !== objekt.id && !links.some(l => l.ziel_id === o.id))
    .sort((a, b) => (a?.title ?? '').localeCompare(b?.title ?? '', 'de'))
  const hatTraceability = ersetztAusgehend.length > 0 || ersetztEingehend.length > 0

  return (
    <div style={{
      ...breiteStil,
      display: 'flex', flexDirection: 'column', fontFamily: 'system-ui, sans-serif',
      background: '#17191e',
    }}>
      {/* Kopf: Titel, Typ, Status */}
      <div style={{ padding: '12px 14px', borderBottom: '1px solid #2a2e35' }}>
        <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          <span style={{ fontSize: 18 }}>{TYP_ICON[objekt.type]}</span>
          <h2 style={{ fontSize: 15, margin: 0, flex: 1 }}>{objekt.title}</h2>
        </div>
        <div style={{ display: 'flex', gap: 6, marginTop: 8, alignItems: 'center', flexWrap: 'wrap' }}>
          <span style={{ fontSize: 11, color: '#9aa0a6' }}>{objekt.id}</span>
          {/* Typ-Badge: 'konzept' (was?) vs. 'design'/HLD (wie?) sichtbar machen */}
          <span
            title={TYP_HINWEIS[objekt.type]}
            style={{
              fontSize: 10, color: '#b6bcc6', border: '1px solid #3d4249',
              borderRadius: 4, padding: '1px 5px', whiteSpace: 'nowrap',
            }}
          >{TYP_ICON[objekt.type]} {TYP_LABEL[objekt.type]}</span>
          <select
            value={objekt.status}
            onChange={e => void statusSetzen(e.target.value as Status)}
            style={{
              background: '#1e2128', color: STATUS_FARBE[objekt.status],
              border: `1px solid ${STATUS_FARBE[objekt.status]}`,
              borderRadius: 4, fontSize: 12, padding: '2px 6px',
            }}
          >
            {STATUS_LISTE.map(s => <option key={s} value={s}>{s}</option>)}
          </select>
          {hatEmpfehlung && (
            <span style={{
              fontSize: 10,
              color: recommended ? '#fbbf24' : '#6b7280',
              border: `1px solid ${recommended ? '#fbbf24' : '#555'}`,
              background: recommended ? 'rgba(251,191,36,.15)' : 'transparent',
              borderRadius: 4, padding: '1px 5px',
            }}>
              {recommended ? '★ Empfohlen' : 'Alternative'}
            </span>
          )}
          {/* §18.13: P-Badge mit Prozess-Stufe (nur bei 'prozess'-Objekten) */}
          {prozessStufe && (
            <span
              data-testid="prozess-ebene-badge"
              title={prozessStufe.ebene >= prozessStufe.max
                ? `Prozess-Ebene ${prozessStufe.ebene}/${prozessStufe.max} (Maximum) — nächste Verfeinerung → Implementierung`
                : `Prozess-Ebene ${prozessStufe.ebene}/${prozessStufe.max}`}
              style={{
                fontSize: 10,
                color: prozessStufe.ebene >= prozessStufe.max ? '#fbbf24' : '#7ea6d9',
                border: `1px solid ${prozessStufe.ebene >= prozessStufe.max ? '#fbbf24' : '#3d5175'}`,
                borderRadius: 4, padding: '1px 5px', whiteSpace: 'nowrap',
              }}
            >P{prozessStufe.ebene}/{prozessStufe.max}</span>
          )}
          {/* Default Blueprint (§18.12): Open-Source-Check der Wurzel-Idee. */}
          {blueprintMatch && (
            <span
              data-testid="blueprint-badge"
              title={blueprintBegruendung ?? 'Default Blueprint (Open-Source-Check)'}
              style={{
                fontSize: 10,
                color: istVolltreffer ? '#22c55e'
                  : blueprintMatch === 'teiltreffer' ? '#38bdf8' : '#9aa0a6',
                border: `1px solid ${istVolltreffer ? '#22c55e'
                  : blueprintMatch === 'teiltreffer' ? '#38bdf8' : '#555'}`,
                background: istVolltreffer ? 'rgba(34,197,94,.15)'
                  : blueprintMatch === 'teiltreffer' ? 'rgba(56,189,248,.12)'
                  : 'transparent',
                borderRadius: 4, padding: '1px 5px', whiteSpace: 'nowrap',
              }}
            >
              {istVolltreffer
                ? `Blueprint: ${blueprintLoesung ?? 'OSS'} ✓`
                : `Blueprint: ${blueprintMatch}`}
            </span>
          )}
          {/* Stale-Badge (§18.14.2/§18.14.3): abhängige Implementierung veraltet.
              Gleicher Look für jeden Grund (ET, Build Standard, Code). */}
          {stale && (
            <span
              data-testid="stale-badge"
              title={staleReason || 'Abhängigkeit geändert — neu generieren'}
              style={{
                fontSize: 10, color: '#fbbf24',
                background: 'rgba(251,191,36,.15)', border: '1px solid #fbbf24',
                borderRadius: 4, padding: '1px 5px', whiteSpace: 'nowrap',
              }}
            >⚠️ stale{staleReason ? `: ${staleReason}` : ''}</span>
          )}
          {/* Validation-Loop (§18.14.1): 'validated ✓' auf geprüften Compose-Artefakten. */}
          {istComposeCode && (
            <span
              data-testid="validated-badge"
              title={validated
                ? 'docker-compose.yml syntaktisch validiert (§18.14.1)'
                : (validationError
                    ? `Validierung fehlgeschlagen: ${validationError}`
                    : 'Noch nicht validiert')}
              style={{
                fontSize: 10,
                color: validated ? '#22c55e' : (validationError ? '#f87171' : '#9aa0a6'),
                background: validated ? 'rgba(34,197,94,.15)' : 'transparent',
                border: `1px solid ${validated ? '#22c55e' : (validationError ? '#f87171' : '#555')}`,
                borderRadius: 4, padding: '1px 5px', whiteSpace: 'nowrap',
              }}
            >{validated ? 'validated ✓' : (validationError ? 'validierung ✕' : 'unvalidiert')}</span>
          )}
          {/* Execution Layer (§18.15): deployed-Badge mit Port + Health. */}
          {deployt && (
            <span
              data-testid="deployed-badge"
              title={`Container deployt über Hermes Desktop — Health: ${dHealth || 'unknown'}`}
              style={{
                fontSize: 10, color: dHealth === 'healthy' ? '#22c55e' : '#fbbf24',
                background: dHealth === 'healthy' ? 'rgba(34,197,94,.15)' : 'rgba(251,191,36,.15)',
                border: `1px solid ${dHealth === 'healthy' ? '#22c55e' : '#fbbf24'}`,
                borderRadius: 4, padding: '1px 5px', whiteSpace: 'nowrap',
              }}
            >📦 deployed{dPort ? ` :${dPort}` : ''} {dHealth === 'healthy' ? '✓' : '⚠'}</span>
          )}
          {/* EAM Bridge Mode (konzept_julyve_005 §3.6.C): auf Application/ITArchitecture
              Fact Sheets erscheint der Top-Down-Button "🚀 In Julyve AI Studio öffnen".
              Wechselt in die Split-Screen Bridge View (links EAM, rechts TOGAF-Baum). */}
          {istEamTyp(objekt.type) && onBridgeOeffnen && (
            <button
              onClick={() => onBridgeOeffnen(objekt.id)}
              data-testid="open-in-ki-studio-btn"
              title="Split-Screen Bridge Mode öffnen: links EAM-Kontext (Guardrails, RunEnv, Owner), rechts KI-Studio Canvas mit dem verknüpften TOGAF-Baum"
              style={{
                fontSize: 10, color: '#4c8bf5', fontWeight: 700,
                background: 'rgba(76,139,245,.15)', border: '1px solid #4c8bf5',
                borderRadius: 6, padding: '3px 8px', whiteSpace: 'nowrap',
                cursor: 'pointer', fontFamily: 'system-ui, sans-serif',
                display: 'inline-flex', alignItems: 'center', gap: 4,
              }}
            >🚀 In Julyve AI Studio öffnen</button>
          )}
        </div>
        {/* §18.13: Hand-out-Hinweis am Prozess-Ebenen-Limit */}
        {prozessStufe && prozessStufe.ebene >= prozessStufe.max && (
          <div
            data-testid="prozess-limit-hinweis"
            style={{
              marginTop: 8, fontSize: 12, color: '#fbbf24',
              background: 'rgba(251,191,36,.08)',
              border: '1px solid rgba(251,191,36,.4)',
              borderRadius: 6, padding: '6px 10px',
            }}
          >
            ⚠️ Prozess-Ebene {prozessStufe.ebene} von {prozessStufe.max} erreicht — die
            nächste Verfeinerung MUSS in Implementierungs-Objekte verzweigen (Modul,
            Code, Entscheidungstabelle oder Datenmodell). Weitere Prozesse sind
            nicht mehr erlaubt.
          </div>
        )}
        {/* KI-Aktionen (Konzept §10.1) */}
        <div style={{ display: 'flex', gap: 6, marginTop: 10, flexWrap: 'wrap' }}>
          <button
            onClick={() => onAddChild(objekt.id)}
            disabled={busy !== null}
            title="Kind-Objekt unter diesem Objekt anlegen"
            style={{
              background: '#2f5d3a', color: '#e8eaed', border: '1px solid #3f7d4e',
              borderRadius: 6, padding: '5px 10px', fontSize: 12, fontWeight: 600,
              cursor: busy !== null ? 'not-allowed' : 'pointer',
            }}
          >➕ Kind-Objekt hinzufügen</button>
          <button onClick={() => void verfeinern()} disabled={busy !== null}
            style={btnStyle} title="KI zerlegt das Objekt in Kind-Objekte (top-down)">↓ Verfeinern</button>
          {/* Template wählen (§17.5): wiederverwendbares Architektur-Pattern als
              Startpunkt. Nur sichtbar, wenn mindestens ein Template existiert. */}
          {templatesVorhanden && onTemplateWaehlen && (
            <button
              onClick={() => onTemplateWaehlen(objekt.id)}
              disabled={busy !== null}
              data-testid="template-waehlen-btn"
              title="Wiederverwendbares Architektur-Pattern als Startpunkt wählen (§17) — erzeugt einen fertigen Kind-Baum"
              style={{
                ...btnStyle, border: '1px solid #7c3aed', color: '#c4b5fd',
                fontWeight: 600,
              }}
            >🧩 Template wählen</button>
          )}
          {/* Versionen (§14): Snapshot-Historie des Projekts — immer verfügbar,
              unabhängig vom Typ. Rollback betrifft immer den ganzen Teilbaum. */}
          <button
            onClick={() => void versionenOeffnen()}
            disabled={busy !== null}
            data-testid="versionen-btn"
            title="Versions-Historie des Projekts anzeigen: jede Verfeinerung/Generierung legt einen Snapshot ab; auf Wunsch kann auf einen früheren Stand zurückgerollt werden (§14)"
            style={{
              ...btnStyle, border: '1px solid #f59e0b', color: '#f59e0b',
              fontWeight: 600,
            }}
          >🕓 Versionen</button>
          {/* Objekt-Snapshots (Phase 6, Undo): Verlauf DIESES Objekts. */}
          <button
            onClick={() => void snapshotsOeffnen()}
            disabled={busy !== null}
            data-testid="snapshots-btn"
            title="Verlauf/Versionen dieses Objekts: vor jeder fachlichen Änderung (Verfeinern, CodeGen, Bearbeitung, Import) wird ein Snapshot gespeichert — hier kann jeder Stand wiederhergestellt werden (Phase 6)"
            style={{
              ...btnStyle, border: '1px solid #3b82f6', color: '#93c5fd',
              fontWeight: 600,
            }}
          >⎌ Verlauf</button>
          <button
            onClick={() => void loeschen()}
            disabled={busy !== null}
            data-testid="delete-btn"
            title="Knoten und alle Kinder löschen (nicht rückgängig zu machen)"
            style={{
              ...btnStyle, border: '1px solid #ef4444', color: '#fca5a5',
              fontWeight: 600,
            }}
          >🗑️ Löschen</button>
          {/* COM-Analyse (§18.12): Forms/Reports/VBA aus Access-DB extrahieren.
              Nur sichtbar wenn import_pfad gesetzt (Access-DB Import). */}
          {hatImportPfad && (
            <button
              onClick={() => void comAnalysieren()}
              disabled={busy !== null}
              data-testid="com-extras-btn"
              title="COM-Objekte extrahieren: Forms, Reports, VBA-Module und Relationen aus der Access-DB (§18.12)"
              style={{
                ...btnStyle, border: '1px solid #8b5cf6', color: '#c4b5fd',
                fontWeight: 600,
              }}
            >{busy === 'com-extras'
              ? '⏳ COM-Analyse…'
              : '🔍 COM-Analyse'}</button>
          )}
          {objekt.type === 'idee' && deployt && !publiziert && (
            <button
              onClick={() => void buildAndPublish()}
              disabled={busy !== null}
              data-testid="build-publish-btn"
              title="Projekt bauen und auf DockerHub veröffentlichen (§18.15 Flow 4). Hermes Desktop führt setup-and-push.ps1 aus: docker compose build + docker push."
              style={{
                ...btnStyle, border: '1px solid #10b981', color: '#6ee7b7',
                fontWeight: 600,
              }}
            >{busy === 'build-publish'
              ? '⏳ Baue und pushe…'
              : '📦 Build & Publish'}</button>
          )}
          {publiziert && (
            <span
              data-testid="published-badge"
              title={`Auf DockerHub veröffentlicht: ${pImage}`}
              style={{
                ...btnStyle, border: '1px solid #10b981', color: '#6ee7b7',
                fontWeight: 600, cursor: 'default',
              }}
            >📦 {pImage}</span>
          )}
          <button
            onClick={() => void verfeinernVollstaendig()}
            disabled={busy !== null}
            data-testid="verfeinern-vollstaendig-btn"
            title="Baut die gesamte Hierarchie von oben nach unten auf: idee → konzept + design → datenmodell/prozess/modul → code (§10.1a). Varianten werden wie beim schrittweisen Verfeinern erzeugt; abgestiegen wird nur in die empfohlene. Ende organisch, wenn die KI nichts mehr zerlegt (mehrere KI-Calls, je nach Projekt mehrere Minuten)."
            style={{
              ...btnStyle, border: '1px solid #7c3aed', color: '#c4b5fd',
              fontWeight: 600,
            }}
          >{busy === 'vollstaendig-verfeinern'
            ? '⏳ Verfeinere Hierarchie…'
            : '⏬⏬ Vollständig verfeinern'}</button>
          <button
            onClick={() => void abstrahieren()}
            disabled={busy !== null}
            data-testid="abstrahieren-btn"
            title="KI leitet aus den Kindern ein übergeordnetes Objekt ab (bottom-up, §18.9)"
            style={btnStyle}
          >↑ Abstrahieren</button>
          {(objekt.children?.length ?? 0) > 0 && (
            <button
              onClick={() => void abstrahierenVollstaendig()}
              disabled={busy !== null}
              data-testid="abstrahieren-vollstaendig-btn"
              title="Baut die gesamte Hierarchie von unten nach oben auf: code → datenmodell + prozess → design → konzept → idee (§18.9.5b). Dauert 30-60 s (mehrere KI-Calls)."
              style={{
                ...btnStyle, border: '1px solid #7c3aed', color: '#c4b5fd',
                fontWeight: 600,
              }}
            >{busy === 'vollstaendig' ? '⏳ Abstrahiere Hierarchie…' : '⏫⏫ Vollständig abstrahieren'}</button>
          )}
          {objekt.type === 'design' && (
            <button
              onClick={() => void transformieren()}
              disabled={busy !== null}
              data-testid="transformieren-btn"
              title="Phase 7 (§18.21/§18.22): drei Technologie-Stacks (Python+FastAPI+PostgreSQL+React ★, Node+Express+MongoDB+Vue, C#+ASP.NET+SQL Server+Blazor) als Varianten-Kinder anlegen — danach Variante wählen und 'Vollständig verfeinern' starten."
              style={{
                ...btnStyle, border: '1px solid #3b82f6', color: '#93c5fd',
                background: 'rgba(59,130,246,.10)', fontWeight: 600,
              }}
            >{busy === 'transformieren'
              ? '⏳ Lege Varianten an…'
              : '🔀 Transformieren'}</button>
          )}
          {objekt.type === 'entscheidungstabelle' && (
            <>
              <button onClick={() => void generieren()} disabled={busy !== null}
                style={btnStyle}>⚙ Code</button>
              <button onClick={() => void testsGenerieren()} disabled={busy !== null}
                style={btnStyle}>🧪 Tests</button>
              {/* ET-Validierung (§10.3): Vollständigkeit, Konsistenz,
                  Redundanz, Else-Regel — Ergebnis im Modal. */}
              <button
                onClick={() => void validierenET()}
                disabled={busy !== null}
                data-testid="validieren-et-btn"
                title="Entscheidungstabelle auf Vollständigkeit, Konsistenz, Redundanz und Else-Regel prüfen (§10.3)"
                style={{
                  ...btnStyle, border: '1px solid #22c55e', color: '#22c55e',
                  background: 'rgba(34,197,94,.10)', fontWeight: 600,
                }}
              >{busy === 'validieren-et' ? '⏳ Prüfe…' : '✓ ET validieren'}</button>
            </>
          )}
          {objekt.type !== 'entscheidungstabelle' && (
            <button onClick={() => void generieren()} disabled={busy !== null}
              style={btnStyle}>⚙ Code</button>
          )}
          {/* 'Neu generieren' (§18.14.2 Punkt 5): nur auf stale code-Objekten.
              Weist die KI an, den Code unter den neuen Regeln zu aktualisieren. */}
          {stale && objekt.type === 'code' && (
            <button
              onClick={() => void neuGenerieren()}
              disabled={busy !== null}
              data-testid="neu-generieren-btn"
              title="Code unter den geänderten Regeln neu generieren und neu validieren (§18.14.2)"
              style={{
                ...btnStyle, border: '1px solid #fbbf24', color: '#fbbf24',
                background: 'rgba(251,191,36,.12)', fontWeight: 600,
              }}
            >{busy === 'neu-generieren' ? '⏳ Generiere neu…' : '🔄 Neu generieren'}</button>
          )}
          {/* Validation-Loop manuell (§18.14.1) auf Compose-Artefakten. */}
          {istComposeCode && (
            <button
              onClick={() => void validieren()}
              disabled={busy !== null}
              data-testid="validieren-btn"
              title="docker-compose-Inhalt syntaktisch prüfen (§18.14.1)"
              style={btnStyle}
            >{busy === 'validieren' ? '⏳ Prüfe…' : '✓ Validieren'}</button>
          )}
          {/* Deploy (§18.15 Flow 2): nur auf validierten Compose-Artefakten.
              Hermes Desktop startet den Container (docker compose up -d). */}
          {istComposeCode && validated && (
            <button
              onClick={() => void deployen()}
              disabled={busy !== null}
              data-testid="deploy-btn"
              title="Container über Hermes Desktop starten (docker compose up -d + Healthcheck, §18.15)"
              style={{
                ...btnStyle, border: '1px solid #22c55e', color: '#22c55e',
                background: 'rgba(34,197,94,.12)', fontWeight: 600,
              }}
            >{busy === 'deploy' ? '⏳ Deploye…' : '🚀 Deploy'}</button>
          )}
          {/* Tests ausführen (§18.15 Flow 3) auf test-Objekten. */}
          {objekt.type === 'test' && (
            <button
              onClick={() => void testsAusfuehren()}
              disabled={busy !== null}
              data-testid="run-tests-btn"
              title="Tests über Hermes Desktop ausführen (pytest/npm test, §18.15)"
              style={{
                ...btnStyle, border: '1px solid #38bdf8', color: '#38bdf8',
                fontWeight: 600,
              }}
            >{busy === 'run-tests' ? '⏳ Teste…' : '▶ Tests ausführen'}</button>
          )}
        </div>
        {busy && <div style={{ fontSize: 12, color: '#a855f7', marginTop: 6 }}
          data-testid="busy-anzeige">
          {busy === 'vollstaendig' || busy === 'vollstaendig-verfeinern'
            ? <span className="spin">⏳</span>
            : null} KI arbeitet… ({busy})</div>}
      </div>

      {/* Tabs: Inhalt / AI-Chat / Daten / Links (+ Rendering, nur wenn
          renderung.md Inhalt liefert — voller Konzept-Kreislauf) */}
      <div className="detail-tabs" style={{ display: 'flex', borderBottom: '1px solid #2a2e35', flexShrink: 0 }}>
        {((['inhalt', 'uebersicht', 'chat', 'daten', 'links'] as const)
           .filter(t => t !== 'uebersicht' || renderungText !== null)
        ).map(t => (
          <div key={t} onClick={() => setTab(t)} data-testid={`tab-${t}`}
            style={{
              padding: '8px 14px', fontSize: 13, cursor: 'pointer', whiteSpace: 'nowrap',
              borderBottom: tab === t ? '2px solid #4c8bf5' : '2px solid transparent',
              color: tab === t ? '#e8eaed' : '#9aa0a6',
            }}>
            {t === 'inhalt' ? 'Beschreibung'
              : t === 'uebersicht' ? '📄 Übersicht'
              : t === 'chat' ? `💬 Chat${chat.length ? ` (${chat.length})` : ''}`
              : t === 'daten' ? 'JSON'
              : `🔗 Links${links.length ? ` (${links.length})` : ''}`}
          </div>
        ))}
      </div>

      <div style={{ flex: 1, overflow: 'auto', padding: 12 }}>
        {tab === 'inhalt' && (
          <>

            {hatEmpfehlung && (
              <div style={{
                background: recommended ? 'rgba(251,191,36,.08)' : '#1e2128',
                border: `1px solid ${recommended ? 'rgba(251,191,36,.3)' : '#2a2e35'}`,
                borderRadius: 6, padding: '8px 10px', marginBottom: 10, fontSize: 12,
              }}>
                <div style={{
                  fontWeight: 600,
                  color: recommended ? '#fbbf24' : '#9aa0a6',
                }}>
                  {recommended ? '★ KI-Empfehlung' : 'ℹ Alternative Variante'}
                </div>
                <div style={{ color: '#c7d0dd', marginTop: 4 }}>
                  KI-Empfehlung: {begruendung ?? '—'}
                </div>
              </div>
            )}
            {/* Default Blueprint (§18.12): Bei einem Volltreffer wurde die
                Hierarchie kurzgeschlossen — die generierten Artefakte stehen
                direkt unter der Idee. */}
            {istVolltreffer && (
              <div
                data-testid="blueprint-artefakte"
                style={{
                  background: 'rgba(34,197,94,.08)', border: '1px solid rgba(34,197,94,.3)',
                  borderRadius: 6, padding: '8px 10px', marginBottom: 10, fontSize: 12,
                }}
              >
                <div style={{ fontWeight: 600, color: '#22c55e' }}>
                  ✓ Blueprint-Volltreffer: {blueprintLoesung ?? 'Open-Source-Lösung'}
                </div>
                <div style={{ color: '#c7d0dd', marginTop: 4 }}>
                  Open-Source-Lösung deckt das Problem ab — die Ebenen 2+3 wurden
                  übersprungen, die SBBs direkt nach Docker Build Standard generiert.
                </div>
                {blueprintKinder.length > 0 && (
                  <div style={{ marginTop: 6 }}>
                    {blueprintKinder.map(k => (
                      <div key={k.id} style={{
                        display: 'flex', gap: 6, alignItems: 'center', marginTop: 2,
                      }}>
                        <span style={{ fontSize: 13 }}>{TYP_ICON[k.type]}</span>
                        <button
                          onClick={() => onObjektWaehlen?.(k.id)}
                          data-testid={`blueprint-kind-${k.id}`}
                          style={{
                            background: 'transparent', border: 'none', color: '#7ea6e0',
                            cursor: 'pointer', padding: 0, fontSize: 12,
                            textDecoration: 'underline',
                          }}
                        >{k.title}</button>
                      </div>
                    ))}
                  </div>
                )}
                {blueprintBegruendung && (
                  <div style={{ color: '#9aa0a6', marginTop: 6, fontSize: 11 }}>
                    {blueprintBegruendung}
                  </div>
                )}
              </div>
            )}
            <BeschreibungEditor objekt={objekt} speichern={beschreibungSpeichern} />
            {/* Stale-Zustand (§18.14): Warn-Box mit Grund + 'Neu generieren'.
                Gleicher Aufbau wie das Validierungs-Fehlerfeld — die Box erklärt
                dem Nutzer, WARUM die Implementierung veraltet ist. */}
            {stale && (
              <div
                data-testid="stale-box"
                style={{
                  background: 'rgba(251,191,36,.08)', border: '1px solid rgba(251,191,36,.3)',
                  borderRadius: 6, padding: '8px 10px', marginTop: 10, fontSize: 12,
                }}
              >
                <div style={{ fontWeight: 600, color: '#fbbf24' }}>
                  ⚠️ Veraltet (stale)
                </div>
                <div style={{ color: '#c7d0dd', marginTop: 4 }}>
                  {staleReason || 'Eine Abhängigkeit hat sich geändert.'} — die
                  Implementierung muss neu generiert werden (§18.14.2).
                </div>
                {objekt.type === 'code' && (
                  <button
                    onClick={() => void neuGenerieren()}
                    disabled={busy !== null}
                    data-testid="stale-neu-generieren-btn"
                    style={{
                      ...btnStyle, marginTop: 8, border: '1px solid #fbbf24',
                      color: '#fbbf24', background: 'rgba(251,191,36,.12)',
                      fontWeight: 600,
                    }}
                  >{busy === 'neu-generieren' ? '⏳ Generiere neu…' : '🔄 Neu generieren'}</button>
                )}
              </div>
            )}
            {/* Validation-Loop-Ergebnis (§18.14.1): Fehlertext des Compose-Checks. */}
            {validationError && (
              <div
                data-testid="validation-error-box"
                style={{
                  background: 'rgba(248,113,113,.08)', border: '1px solid rgba(248,113,113,.3)',
                  borderRadius: 6, padding: '8px 10px', marginTop: 10, fontSize: 12,
                }}
              >
                <div style={{ fontWeight: 600, color: '#f87171' }}>
                  ✕ Compose-Validierung fehlgeschlagen
                </div>
                <pre style={{
                  color: '#fca5a5', marginTop: 6, marginBottom: 0, fontSize: 11,
                  whiteSpace: 'pre-wrap', wordBreak: 'break-word', maxHeight: 160,
                  overflow: 'auto',
                }}>{validationError}</pre>
              </div>
            )}
            {/* Auto-Zusammenfassung (§3.5): Kopfzeile + Regel-Vorschau direkt
                aus objekt.data — das Tab "Daten (JSON)" bleibt zum Bearbeiten. */}
            {objekt.type === 'entscheidungstabelle' && (
              <EntscheidungstabelleZusammenfassung objekt={objekt} />
            )}
            {/* Test-Ergebnis-Panel (§18.15 Flow 3): passed/failed + Output.
                Das Ergebnis steht in `data.results` am test-Objekt. */}
            {objekt.type === 'test' && tErgebnis && (
              <div
                data-testid="test-ergebnis-panel"
                style={{
                  background: tErgebnis.failed
                    ? 'rgba(248,113,113,.08)' : 'rgba(34,197,94,.08)',
                  border: `1px solid ${tErgebnis.failed
                    ? 'rgba(248,113,113,.3)' : 'rgba(34,197,94,.3)'}`,
                  borderRadius: 6, padding: '8px 10px', marginTop: 10, fontSize: 12,
                }}
              >
                <div style={{
                  fontWeight: 600,
                  color: tErgebnis.failed ? '#f87171' : '#22c55e',
                }}>
                  {tErgebnis.failed ? '✕' : '✓'} Testlauf
                  {' '}({tErgebnis.language ?? 'python'}) — {tErgebnis.passed ?? 0} passed,
                  {' '}{tErgebnis.failed ?? 0} failed
                </div>
                {tErgebnis.fehler && (
                  <div style={{ color: '#fca5a5', marginTop: 4 }}>{tErgebnis.fehler}</div>
                )}
                {tErgebnis.output && (
                  <pre style={{
                    color: '#c7d0dd', marginTop: 6, marginBottom: 0, fontSize: 11,
                    whiteSpace: 'pre-wrap', wordBreak: 'break-word', maxHeight: 200,
                    overflow: 'auto',
                  }}>{tErgebnis.output}</pre>
                )}
              </div>
            )}
          </>
        )}
        {/* Übersicht-Tab (voller Konzept-Kreislauf): renderung.md als Text.
            Der Tab existiert nur, wenn der Endpoint Inhalt liefert — bei 404
            oder leerem Text fehlt er komplett. */}
        {tab === 'uebersicht' && renderungText && (
          <div data-testid="uebersicht-inhalt">
            <pre style={{
              color: '#c7d0dd', fontSize: 12.5, lineHeight: 1.55, margin: 0,
              whiteSpace: 'pre-wrap', wordBreak: 'break-word',
              fontFamily: "'JetBrains Mono', 'Cascadia Code', Consolas, monospace",
            }}>{renderungText}</pre>
          </div>
        )}
        {tab === 'chat' && (
          <>
            <div style={{ marginBottom: 10 }}>
              {chat.length === 0 && (
                <div style={{ color: '#6b7280', fontSize: 13 }}>
                  Noch keine Nachrichten. Frag die KI z.B. „Welche Bedingungen fehlen noch?“
                </div>
              )}
              {chat.map((m, i) => (
                <div key={i} style={{
                  background: m.role === 'user' ? '#1f2a3d' : '#1e2128',
                  border: `1px solid ${m.role === 'user' ? '#2d3d5c' : '#2a2e35'}`,
                  borderRadius: 8, padding: '8px 10px', fontSize: 13,
                  marginBottom: 2,
                }}>
                  <div style={{ fontSize: 10, color: m.role === 'user' ? '#7ea6e0' : '#a855f7', marginBottom: 4 }}>
                    {m.role === 'user' ? 'Du' : 'KI'} · {new Date(m.ts * 1000).toLocaleTimeString('de-DE')}
                  </div>
                  <Nachricht m={m} />
                </div>
              ))}
              <div ref={chatEnde} />
            </div>
            <div style={{ display: 'flex', gap: 6 }}>
              <textarea
                value={eingabe}
                onChange={e => setEingabe(e.target.value)}
                onKeyDown={e => {
                  if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); void senden() }
                }}
                placeholder={`Nachricht zu "${objekt.title}"…`}
                style={{
                  flex: 1, background: '#1e2128', color: '#e8eaed',
                  border: '1px solid #2a2e35', borderRadius: 6,
                  padding: 8, fontSize: 13, resize: 'vertical', minHeight: 44,
                  fontFamily: 'system-ui, sans-serif',
                }}
              />
              <button onClick={() => void senden()} disabled={busy !== null || !eingabe.trim()}
                style={{ ...btnStyle, alignSelf: 'flex-end' }}>➤</button>
            </div>
          </>
        )}
        {tab === 'daten' && objekt.type === 'entscheidungstabelle' && (
          <EntscheidungstabelleEditor objekt={objekt} aktualisiert={aktualisiert} />
        )}
        {/* B9-Fix: Code-Viewer nicht nur für type==='code', sondern für JEDES
            Objekt mit generiertem Code (data.pfad / data.code) — Codegen auf
            einem idee/modul-Objekt schreibt data.pfad am Objekt selbst; der
            User sah bisher nie das Ergebnis (Testbericht B9). */}
        {tab === 'daten' && hatGeneriertenCode(objekt) && (
          <CodeViewer objekt={objekt} aktualisiert={aktualisiert} />
        )}
        {tab === 'daten' && !hatGeneriertenCode(objekt) && objekt.type !== 'entscheidungstabelle' && (
          <DatenEditor objekt={objekt} aktualisiert={aktualisiert} />
        )}
        {tab === 'links' && (
          <div>
            {/* Traceability (Konzept §18.9.3): 'ersetzt'-Links in beide
                Richtungen — was dieses Objekt ersetzt und was es ersetzt. */}
            {hatTraceability && (
              <div
                data-testid="traceability-box"
                style={{
                  background: 'rgba(251,191,36,0.06)',
                  border: '1px solid rgba(251,191,36,0.28)',
                  borderRadius: 6, padding: '9px 11px', marginBottom: 12,
                }}
              >
                <div style={{
                  fontSize: 11, color: '#fbbf24', fontWeight: 600,
                  marginBottom: 6, textTransform: 'uppercase', letterSpacing: 0.5,
                }}>🔄 Traceability</div>
                {ersetztAusgehend.map((l, i) => (
                  <div key={`aus-${i}`} data-testid="traceability-ausgehend"
                    style={{ fontSize: 12, color: '#c7d0dd', marginBottom: 4, display: 'flex', gap: 6 }}>
                    <span>🔄</span>
                    <span style={{ color: '#9aa0a6', whiteSpace: 'nowrap' }}>Ersetzt:</span>
                    <span
                      onClick={() => onObjektWaehlen?.(l.ziel_id)}
                      title={l.beschreibung || l.ziel_id}
                      style={{
                        cursor: onObjektWaehlen ? 'pointer' : 'default',
                        color: onObjektWaehlen ? '#4c8bf5' : '#e8eaed',
                        overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
                      }}
                    >{l.ziel ? `${TYP_ICON[l.ziel.type]} ${l.ziel.title}` : l.ziel_id}</span>
                  </div>
                ))}
                {ersetztEingehend.map((l, i) => (
                  <div key={`ein-${i}`} data-testid="traceability-eingehend"
                    style={{ fontSize: 12, color: '#c7d0dd', marginBottom: 4, display: 'flex', gap: 6 }}>
                    <span>🔄</span>
                    <span style={{ color: '#9aa0a6', whiteSpace: 'nowrap' }}>Ersetzt durch:</span>
                    <span
                      onClick={() => onObjektWaehlen?.(l.ziel_id)}
                      title={l.beschreibung || l.ziel_id}
                      style={{
                        cursor: onObjektWaehlen ? 'pointer' : 'default',
                        color: onObjektWaehlen ? '#4c8bf5' : '#e8eaed',
                        overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
                      }}
                    >{l.ziel ? `${TYP_ICON[l.ziel.type]} ${l.ziel.title}` : l.ziel_id}</span>
                  </div>
                ))}
              </div>
            )}

            {/* Link-Formular: Ziel + Typ (Verweis/Ersetzt) + Beschreibung */}
            <div style={{ display: 'flex', flexDirection: 'column', gap: 6, marginBottom: 10 }}>
              <select
                value={linkZiel}
                onChange={e => setLinkZiel(e.target.value)}
                data-testid="link-ziel"
                style={{
                  background: '#1e2128', color: '#e8eaed',
                  border: '1px solid #2a2e35', borderRadius: 6,
                  padding: '6px 8px', fontSize: 12,
                  fontFamily: 'system-ui, sans-serif',
                }}
              >
                <option value="">Objekt zum Verlinken wählen…</option>
                {linkKandidaten.map(o => (
                  <option key={o.id} value={o.id}>
                    {TYP_ICON[o.type]} {o.title} ({o.type})
                  </option>
                ))}
              </select>
              <div style={{ display: 'flex', gap: 6 }}>
                <select
                  value={linkTyp}
                  onChange={e => setLinkTyp(e.target.value as LinkTyp)}
                  data-testid="link-typ"
                  style={{
                    background: '#1e2128', color: '#e8eaed',
                    border: '1px solid #2a2e35', borderRadius: 6,
                    padding: '6px 8px', fontSize: 12, minWidth: 110,
                    fontFamily: 'system-ui, sans-serif',
                  }}
                >
                  <option value="verweis">🔗 Verweis</option>
                  <option value="ersetzt">🔄 Ersetzt</option>
                </select>
                <input
                  value={linkBeschreibung}
                  onChange={e => setLinkBeschreibung(e.target.value)}
                  data-testid="link-beschreibung"
                  placeholder={linkTyp === 'ersetzt'
                    ? 'z.B. Python-Code ersetzt VBA-Modul'
                    : 'Beschreibung (optional)'}
                  style={{
                    flex: 1, background: '#1e2128', color: '#e8eaed',
                    border: '1px solid #2a2e35', borderRadius: 6,
                    padding: '6px 8px', fontSize: 12, outline: 'none',
                    fontFamily: 'system-ui, sans-serif',
                  }}
                />
                <button
                  onClick={() => void linkHinzufuegen()}
                  disabled={!linkZiel || linkBusy}
                  data-testid="link-hinzufuegen"
                  style={{
                    ...btnStyle,
                    opacity: !linkZiel || linkBusy ? 0.5 : 1,
                    cursor: !linkZiel || linkBusy ? 'not-allowed' : 'pointer',
                    whiteSpace: 'nowrap',
                  }}
                >➕ Verlinken</button>
              </div>
            </div>
            {links.length === 0 && (
              <div style={{ color: '#6b7280', fontSize: 13 }}>
                Keine Querverweise. Links sind Verweise auf andere Objekte — sie
                erscheinen als gestrichelte Kante im Canvas, nicht als Kind im Baum.
                Der Typ „Ersetzt“ markiert Traceability (z.B. neuer Code ersetzt
                ein Legacy-Modul).
              </div>
            )}
            {links.map((l, i) => {
              const ziel = l.ziel ?? bekannt.find(o => o.id === l.ziel_id)
              const istErsetzt = l.typ === 'ersetzt'
              return (
                <div key={`${l.ziel_id}-${l.typ}-${i}`} style={{
                  display: 'flex', alignItems: 'center', gap: 8,
                  background: '#1e2128',
                  border: `1px solid ${istErsetzt ? 'rgba(251,191,36,0.3)' : '#2a2e35'}`,
                  borderRadius: 6, padding: '7px 10px', marginBottom: 4, fontSize: 13,
                }}>
                  <span title={istErsetzt ? 'Ersetzt (Traceability)' : 'Verweis'}>
                    {istErsetzt ? '🔄' : '🔗'}
                  </span>
                  <span
                    onClick={() => onObjektWaehlen?.(l.ziel_id)}
                    title={l.beschreibung || ziel?.beschreibung || l.ziel_id}
                    style={{
                      flex: 1, overflow: 'hidden', textOverflow: 'ellipsis',
                      whiteSpace: 'nowrap',
                      cursor: onObjektWaehlen ? 'pointer' : 'default',
                      color: onObjektWaehlen ? '#4c8bf5' : '#e8eaed',
                    }}
                  >
                    {ziel ? `${TYP_ICON[ziel.type]} ${ziel.title}` : l.ziel_id}
                    {l.beschreibung && (
                      <span style={{ color: '#6b7280', marginLeft: 6, fontSize: 11 }}>
                        — {l.beschreibung}
                      </span>
                    )}
                  </span>
                  <span style={{ fontSize: 10, color: '#6b7280' }}>{l.ziel_id}</span>
                  <button
                    onClick={() => void linkEntfernen(l.ziel_id, l.typ)}
                    title={`${istErsetzt ? 'Ersetzt-Link' : 'Link'} entfernen`}
                    style={{
                      background: 'transparent', border: '1px solid #3d4249',
                      color: '#9aa0a6', borderRadius: 4, cursor: 'pointer',
                      fontSize: 11, padding: '1px 6px',
                    }}
                  >✕ Entfernen</button>
                </div>
              )
            })}
            <div style={{ fontSize: 11, color: '#6b7280', marginTop: 10 }}>
              {bekannt.length} Objekte im Projekt · Querverweise werden als
              gestrichelte graue Kanten im Canvas gezeichnet.
            </div>
            {/* Quelldateien (voller Konzept-Kreislauf, unten optisch ab-
                getrennt von den Objekt-Verweisen): data.source_files verweist
                auf Markdown-Dateien im Konzept-Verzeichnis (Bind-Mount
                /app/konzept). Klick → via API-Proxy laden und als Blob in
                neuem Browser-Tab anzeigen. */}
            {quelleListe.length > 0 && (
              <div style={{ marginTop: 14, paddingTop: 12, borderTop: '1px solid #2a2e35' }}>
                <div data-testid="quelldateien-box" style={{
                  background: 'rgba(52,211,153,.06)',
                  border: '1px solid rgba(52,211,153,.3)',
                  borderRadius: 6, padding: '8px 10px',
                }}>
                  <div style={{
                    fontSize: 11, color: '#34d399', fontWeight: 600,
                    marginBottom: 6, textTransform: 'uppercase', letterSpacing: 0.5,
                  }}>📄 Quelldateien</div>
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                    {quelleListe.map((p, i) => (
                      <button key={p + i} data-testid={`quelldatei-${i}`} disabled={quelldateiBusy !== null}
                        onClick={() => void oeffneQuelldatei(p)}
                        style={{
                          ...btnStyle,
                          border: '1px solid #34d399', color: '#34d399', fontSize: 12,
                          opacity: quelldateiBusy === p ? 0.6 : 1,
                        }}>
                        {quelldateiBusy === p ? '⏳ Lade…' : '📄 Quelldatei öffnen'} · {p}
                      </button>
                    ))}
                  </div>
                </div>
              </div>
            )}

            {/* Datei-Upload (v009): Quelldateien direkt am Objekt hochladen,
                Analyse-Status verfolgen, Source-Code ansehen. Bewusst UNTER der
                Quelldateien-Box (data.source_files bleibt unverändert).
                Dark-Theme: bg #1b1e25 · Border #2a2e35 · Text #e8eaed
                · Akzent #4c8bf5. */}
            <div style={{ marginTop: 14, paddingTop: 12, borderTop: '1px solid #2a2e35' }}>
              <div data-testid="upload-box" style={{
                background: '#1b1e25', border: '1px solid #2a2e35',
                borderRadius: 6, padding: '10px 12px',
              }}>
                <div style={{
                  fontSize: 11, color: '#4c8bf5', fontWeight: 600,
                  marginBottom: 8, textTransform: 'uppercase', letterSpacing: 0.5,
                }}>📋 Dateien</div>

                {/* Upload-Zeile: Button (verstecktes File-Input) + Sofort-Analyse-Box */}
                <div style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap', marginBottom: 8 }}>
                  <button
                    data-testid="datei-upload-button"
                    onClick={() => dateiFormRef.current?.click()}
                    disabled={dateiBusy !== null}
                    style={{
                      ...btnStyle,
                      background: '#4c8bf5', border: '1px solid #4c8bf5',
                      color: '#fff', fontWeight: 600,
                      opacity: dateiBusy !== null ? 0.6 : 1,
                      cursor: dateiBusy !== null ? 'wait' : 'pointer',
                    }}
                  >{dateiBusy === 'upload' ? '⏳ Ladet hoch…' : '⬆ Dateien hochladen'}</button>
                  <label style={{
                    display: 'flex', alignItems: 'center', gap: 5,
                    fontSize: 12, color: '#9aa0a6', cursor: 'pointer',
                  }}>
                    <input
                      type="checkbox"
                      data-testid="datei-sofort-analyse"
                      checked={sofortAnalyse}
                      onChange={e => setSofortAnalyse(e.target.checked)}
                    />
                    Sofort analysieren
                  </label>
                  <span style={{ fontSize: 11, color: '#6b7280' }}>
                    Natural (.nsp, .nsm, .nsa, .nsd, .nsl, .nsh, .nsn, .nsc, .nss, .ns7, .nsg, .nst, .sag) + Code, Docs, Daten
                  </span>
                  <input
                    ref={dateiFormRef}
                    type="file"
                    multiple
                    accept={DATEI_UPLOAD_ENDUNGEN.join(',')}
                    style={{ display: 'none' }}
                    onChange={e => { void dateienHochladen(e.target.files); e.target.value = '' }}
                  />
                </div>

                {/* Batch-Übersicht ab 20 Dateien: nach detected_type gruppiert,
                    plus Sammel-Aktion „Alle bereiten analysieren“. */}
                {dateien.length >= 20 && (
                  <div data-testid="datei-batch" style={{
                    border: '1px solid #2a2e35', borderRadius: 6,
                    background: '#22262e', padding: '8px 10px', marginBottom: 8,
                  }}>
                    <div style={{ fontSize: 11, color: '#6b7280', marginBottom: 6 }}>
                      Batch-Übersicht · {dateien.length} Dateien nach Typ:
                    </div>
                    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, alignItems: 'center' }}>
                      {[...dateiBatchGruppen(dateien).entries()]
                        .sort((a, b) => a[0].localeCompare(b[0]))
                        .map(([typ, n]) => (
                          <span key={typ} style={{
                            fontSize: 11, color: '#4c8bf5',
                            background: 'rgba(76,139,245,0.12)',
                            border: '1px solid rgba(76,139,245,0.3)',
                            borderRadius: 4, padding: '2px 7px',
                          }}>{typ}: {n}</span>
                        ))}
                      <button
                        data-testid="datei-batch-analysieren"
                        onClick={() => void dateiBatchAnalysieren()}
                        disabled={dateiBusy !== null}
                        style={{
                          ...DATEI_BTN_MINI, color: '#4c8bf5',
                          borderColor: 'rgba(76,139,245,0.5)', marginLeft: 'auto',
                        }}
                      >▶ Alle bereiten analysieren</button>
                    </div>
                  </div>
                )}

                {/* Datei-Liste: Name + erkannter Typ + Größe + Status-Badge +
                    Zeilen-Aktionen (Analysieren nur bei bereit/fehler). */}
                {dateiLaden ? (
                  <div style={{ color: '#6b7280', fontSize: 12 }}>Lade Dateien…</div>
                ) : dateien.length === 0 ? (
                  <div data-testid="dateien-leer" style={{ color: '#6b7280', fontSize: 12 }}>
                    Noch keine Dateien hochgeladen.
                  </div>
                ) : (
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                    {dateien.map(d => {
                      const badge = STATUS_BADGE_DATEIEN[d.analyse_status ?? 'bereit']
                        ?? STATUS_BADGE_DATEIEN.bereit
                      const kannAnalysieren = d.analyse_status == null
                        || d.analyse_status === ''
                        || d.analyse_status === 'bereit'
                        || d.analyse_status === 'fehler'
                      const laeuft = d.analyse_status === 'queued'
                        || d.analyse_status === 'verarbeitung'
                      return (
                        <div key={d.id} data-testid={`datei-zeile-${d.id}`} style={{
                          display: 'flex', alignItems: 'center', gap: 8,
                          background: '#22262e', border: '1px solid #2a2e35',
                          borderRadius: 6, padding: '6px 9px', fontSize: 12,
                        }}>
                          <span title={d.filename} style={{
                            flex: '1 1 auto', minWidth: 0, color: '#e8eaed',
                            overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
                          }}>{d.filename}</span>
                          {d.detected_type && (
                            <span style={{ color: '#4c8bf5', fontSize: 11, whiteSpace: 'nowrap' }}>
                              {d.detected_type}
                            </span>
                          )}
                          <span style={{ color: '#6b7280', fontSize: 11, whiteSpace: 'nowrap' }}>
                            {dateiGroesse(d.size_bytes)}
                          </span>
                          <span data-testid={`datei-status-${d.id}`} style={{
                            fontSize: 10, padding: '1px 7px', borderRadius: 999,
                            border: '1px solid currentColor', whiteSpace: 'nowrap',
                            color: badge.fg, background: badge.bg,
                          }}>{d.analyse_status || 'bereit'}</span>
                          {kannAnalysieren && (
                            <button
                              onClick={() => void dateiAnalysieren(d)}
                              disabled={dateiBusy !== null}
                              title="Analyse starten"
                              style={DATEI_BTN_MINI}
                            >▶ Analysieren</button>
                          )}
                          {laeuft && (
                            <button
                              onClick={() => void dateiAbbrechen(d)}
                              disabled={dateiBusy !== null}
                              title="Analyse abbrechen"
                              style={DATEI_BTN_MINI}
                            >■ Abbrechen</button>
                          )}
                          <button
                            onClick={() => void dateiAnsehen(d)}
                            disabled={dateiBusy !== null}
                            title="Im Source-Code-Viewer ansehen"
                            style={DATEI_BTN_MINI}
                          >Ansehen</button>
                          <button
                            onClick={() => void dateiHerunterladen(d)}
                            disabled={dateiBusy !== null}
                            title="Datei herunterladen"
                            style={DATEI_BTN_MINI}
                          >Download</button>
                          <button
                            onClick={() => void dateiLoeschen(d)}
                            disabled={dateiBusy !== null}
                            title="Datei löschen"
                            style={{ ...DATEI_BTN_MINI, color: '#f87171', borderColor: 'rgba(248,113,113,0.4)' }}
                          >Löschen</button>
                        </div>
                      )
                    })}
                  </div>
                )}
              </div>
            </div>

            {/* Source-Code-Viewer (v009): Inhalt via GET /api/files/view/{id},
                read-only im <pre>, dunkel. position:fixed → Position im JSX egal. */}
            {dateiViewer && (
              <div
                onClick={() => setDateiViewer(null)}
                style={{
                  position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.55)',
                  display: 'flex', alignItems: 'center', justifyContent: 'center',
                  zIndex: 1000,
                }}
              >
                <div
                  data-testid="datei-viewer"
                  onClick={e => e.stopPropagation()}
                  style={{
                    background: '#1b1e25', border: '1px solid #2a2e35',
                    borderRadius: 10, padding: 14,
                    width: '82%', maxWidth: 920, maxHeight: '80vh',
                    display: 'flex', flexDirection: 'column',
                  }}
                >
                  <div style={{
                    display: 'flex', justifyContent: 'space-between',
                    alignItems: 'center', marginBottom: 10, gap: 8,
                  }}>
                    <span style={{
                      color: '#e8eaed', fontWeight: 600, fontSize: 13,
                      overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
                    }}>📄 {dateiViewer.filename}</span>
                    <button
                      data-testid="datei-viewer-schliessen"
                      onClick={() => setDateiViewer(null)}
                      style={{
                        background: 'transparent', border: 'none', color: '#9aa0a6',
                        cursor: 'pointer', fontSize: 18, padding: 0, flexShrink: 0,
                      }}
                    >✕</button>
                  </div>
                  <pre
                    data-testid="datei-viewer-inhalt"
                    style={{
                      flex: 1, overflow: 'auto', margin: 0, textAlign: 'left',
                      background: '#111318', border: '1px solid #2a2e35',
                      borderRadius: 6, padding: 10, fontSize: 12, lineHeight: 1.5,
                      color: '#e8eaed', whiteSpace: 'pre-wrap', wordBreak: 'break-word',
                      fontFamily: 'ui-monospace, SFMono-Regular, Menlo, monospace',
                    }}
                  >{dateiViewer.content}</pre>
                </div>
              </div>
            )}
          </div>
        )}
      </div>

      {/* Versionen-Modal (§14): Timeline der Snapshots + Rollback */}
      {versionenOffen && (
        <div
          onClick={() => setVersionenOffen(false)}
          style={{
            position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.55)',
            display: 'flex', alignItems: 'center', justifyContent: 'center',
            zIndex: 1000,
          }}
        >
          <div
            data-testid="versionen-modal"
            onClick={e => e.stopPropagation()}
            style={{
              background: '#1a1d23', border: '1px solid #2a2e35',
              borderRadius: 10, padding: 16, maxWidth: 560, width: '92%',
              maxHeight: '75vh', overflowY: 'auto',
            }}
          >
            <div style={{
              display: 'flex', justifyContent: 'space-between',
              alignItems: 'center', marginBottom: 12,
            }}>
              <span style={{ color: '#e8eaed', fontWeight: 600 }}>
                🕓 Versions-Historie (Projekt-Snapshots)
              </span>
              <button
                onClick={() => setVersionenOffen(false)}
                data-testid="versionen-schliessen"
                style={{
                  background: 'transparent', border: 'none', color: '#9aa0a6',
                  cursor: 'pointer', fontSize: 18, padding: 0,
                }}
              >✕</button>
            </div>
            <div style={{ color: '#9aa0a6', fontSize: 12, marginBottom: 10, lineHeight: 1.5 }}>
              Jede KI-Aktion (Verfeinern, Generieren, Neu generieren) legt
              vorher einen Snapshot des Projekts ab. Ein Rollback stellt den
              kompletten Projekt-Teilbaum wieder her und markiert später
              erzeugte Objekte als stale (nichts wird gelöscht).
            </div>
            {versionenLaden ? (
              <div style={{ color: '#9aa0a6' }}>Lade Versionen…</div>
            ) : versionen.length === 0 ? (
              <div style={{ color: '#9aa0a6' }} data-testid="versionen-leer">
                Noch keine Snapshots vorhanden — die erste Verfeinerung legt
                automatisch einen an.
              </div>
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                {versionen.map(v => (
                  <div
                    key={v.id}
                    data-testid={`version-${v.id}`}
                    style={{
                      display: 'flex', justifyContent: 'space-between',
                      alignItems: 'center', gap: 8,
                      padding: '8px 10px', border: '1px solid #2a2e35',
                      borderRadius: 8, background: '#22262e',
                    }}
                  >
                    <div style={{ flex: 1, minWidth: 0 }}>
                      <div style={{ color: '#e8eaed', fontSize: 13, fontWeight: 600 }}>
                        {AKTION_LABEL[v.aktion] ?? v.aktion}
                        <span style={{
                          color: '#6b7280', fontWeight: 400, marginLeft: 8,
                          fontSize: 11,
                        }}>
                          {v.anzahl_objekte} Objekte
                        </span>
                      </div>
                      <div style={{ color: '#9aa0a6', fontSize: 11, marginTop: 2 }}>
                        {v.timestamp}
                        {v.ausloeser_oid && (
                          <span style={{ color: '#6b7280' }}>
                            {' '}· auf {v.ausloeser_oid}
                          </span>
                        )}
                        {v.notiz && (
                          <span style={{ color: '#6b7280' }}>
                            {' '}· {v.notiz}
                          </span>
                        )}
                      </div>
                    </div>
                    <button
                      onClick={() => void versionRollback(v)}
                      disabled={versionenBusyVid !== null}
                      data-testid={`rollback-${v.id}`}
                      style={{
                        background: 'rgba(245,158,11,.12)',
                        border: '1px solid #f59e0b', color: '#f59e0b',
                        borderRadius: 6, padding: '4px 10px', fontSize: 12,
                        cursor: versionenBusyVid !== null ? 'not-allowed' : 'pointer',
                        fontWeight: 600, whiteSpace: 'nowrap',
                      }}
                    >
                      {versionenBusyVid === v.id ? '⏳ ...' : '↩ Rollback'}
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      {/* Objekt-Snapshots-Modal (Phase 6, Undo): Timeline pro Objekt */}
      {snapsOffen && (
        <div
          onClick={() => setSnapsOffen(false)}
          style={{
            position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.55)',
            display: 'flex', alignItems: 'center', justifyContent: 'center',
            zIndex: 1000,
          }}
        >
          <div
            data-testid="snapshots-modal"
            onClick={e => e.stopPropagation()}
            style={{
              background: '#1a1d23', border: '1px solid #2a2e35',
              borderRadius: 10, padding: 16, maxWidth: 560, width: '92%',
              maxHeight: '75vh', overflowY: 'auto',
            }}
          >
            <div style={{
              display: 'flex', justifyContent: 'space-between',
              alignItems: 'center', marginBottom: 12,
            }}>
              <span style={{ color: '#e8eaed', fontWeight: 600 }}>
                ⎌ Verlauf — {objekt.title}
              </span>
              <button
                onClick={() => setSnapsOffen(false)}
                data-testid="snapshots-schliessen"
                style={{
                  background: 'transparent', border: 'none', color: '#9aa0a6',
                  cursor: 'pointer', fontSize: 18, padding: 0,
                }}
              >✕</button>
            </div>
            <div style={{ color: '#9aa0a6', fontSize: 12, marginBottom: 10, lineHeight: 1.5 }}>
              Vor jeder fachlichen Änderung dieses Objekts (Verfeinern, CodeGen,
              manuelle Bearbeitung, Import) wird automatisch ein Snapshot des
              kompletten Objekt-Stands gespeichert. „Wiederherstellen" setzt das
              Objekt auf den Snapshot-Stand zurück — der aktuelle Stand wird
              vorher gesichert (Restore ist selbst wieder rückgängig machbar).
              Max. 20 pro Objekt, ältere/30+ Tage alte werden automatisch gelöscht.
            </div>
            {snapsLaden ? (
              <div style={{ color: '#9aa0a6' }}>Lade Snapshots…</div>
            ) : snaps.length === 0 ? (
              <div style={{ color: '#9aa0a6' }} data-testid="snapshots-leer">
                Noch keine Snapshots — die erste Änderung legt automatisch einen an.
              </div>
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                {snaps.map(s => (
                  <div
                    key={s.id}
                    data-testid={`snapshot-${s.id}`}
                    style={{
                      display: 'flex', justifyContent: 'space-between',
                      alignItems: 'center', gap: 8,
                      padding: '8px 10px', border: '1px solid #2a2e35',
                      borderRadius: 8, background: '#22262e',
                    }}
                  >
                    <div style={{ flex: 1, minWidth: 0 }}>
                      <div style={{ color: '#e8eaed', fontSize: 13, fontWeight: 600 }}>
                        {SNAP_ACTION_LABEL[s.action] ?? s.action}
                        <span style={{
                          color: '#6b7280', fontWeight: 400, marginLeft: 8,
                          fontSize: 11,
                        }}>
                          von {s.user || 'unbekannt'}
                        </span>
                      </div>
                      <div style={{ color: '#9aa0a6', fontSize: 11, marginTop: 2 }}>
                        {s.timestamp}
                        {s.notiz && (
                          <span style={{ color: '#6b7280' }}>
                            {' '}· {s.notiz}
                          </span>
                        )}
                      </div>
                    </div>
                    <div style={{ display: 'flex', gap: 4 }}>
                      <button
                        onClick={() => void snapshotRestore(s)}
                        disabled={snapsBusyId !== null}
                        data-testid={`snapshot-restore-${s.id}`}
                        style={{
                          background: 'rgba(59,130,246,.12)',
                          border: '1px solid #3b82f6', color: '#93c5fd',
                          borderRadius: 6, padding: '4px 10px', fontSize: 12,
                          cursor: snapsBusyId !== null ? 'not-allowed' : 'pointer',
                          fontWeight: 600, whiteSpace: 'nowrap',
                        }}
                      >
                        {snapsBusyId === s.id ? '⏳ ...' : '↩ Wiederherstellen'}
                      </button>
                      <button
                        onClick={() => void snapshotLoeschen(s)}
                        disabled={snapsBusyId !== null}
                        data-testid={`snapshot-delete-${s.id}`}
                        title="Diesen Snapshot löschen"
                        style={{
                          background: 'transparent',
                          border: '1px solid #3d4249', color: '#9aa0a6',
                          borderRadius: 6, padding: '4px 8px', fontSize: 12,
                          cursor: snapsBusyId !== null ? 'not-allowed' : 'pointer',
                        }}
                      >✕</button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      {/* ET-Validierungs-Modal (§10.3): strukturiertes Prüf-Ergebnis */}
      {etValidOffen && etValid && (
        <div
          onClick={() => setEtValidOffen(false)}
          style={{
            position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.55)',
            display: 'flex', alignItems: 'center', justifyContent: 'center',
            zIndex: 1000,
          }}
        >
          <div
            data-testid="et-validierung-modal"
            onClick={e => e.stopPropagation()}
            style={{
              background: '#1a1d23', border: '1px solid #2a2e35',
              borderRadius: 10, padding: 16, maxWidth: 620, width: '92%',
              maxHeight: '78vh', overflowY: 'auto',
            }}
          >
            <div style={{
              display: 'flex', justifyContent: 'space-between',
              alignItems: 'center', marginBottom: 12,
            }}>
              <span style={{ color: '#e8eaed', fontWeight: 600 }}>
                ✓ ET-Validierung (§10.3)
              </span>
              <button
                onClick={() => setEtValidOffen(false)}
                data-testid="et-validierung-schliessen"
                style={{
                  background: 'transparent', border: 'none', color: '#9aa0a6',
                  cursor: 'pointer', fontSize: 18, padding: 0,
                }}
              >✕</button>
            </div>

            {/* Gesamt-Status */}
            <div style={{
              padding: '10px 12px', borderRadius: 8, marginBottom: 12,
              background: etValid.valid
                ? 'rgba(34,197,94,.12)' : 'rgba(239,68,68,.12)',
              border: `1px solid ${etValid.valid ? '#22c55e' : '#ef4444'}`,
              color: etValid.valid ? '#22c55e' : '#ef4444',
              fontWeight: 600, fontSize: 13,
            }} data-testid="et-validierung-gesamt">
              {etValid.valid
                ? '✓ Tabelle ist vollständig und konsistent (data.et_validiert = true)'
                : '✗ Tabelle weist Mängel auf — Details unten'}
            </div>

            {/* Vier Einzel-Checks */}
            <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
              {([
                ['Vollständigkeit (alle 2^n Kombinationen)', etValid.vollstaendig],
                ['Konsistenz (keine Widersprüche)', etValid.konsistent],
                ['Redundanzfrei', etValid.redundanzfrei],
                ['Else-Regel vorhanden', etValid.hat_else],
              ] as [string, boolean][]).map(([label, ok]) => (
                <div key={label} style={{
                  display: 'flex', justifyContent: 'space-between',
                  padding: '6px 10px', borderRadius: 6,
                  background: '#22262e', border: '1px solid #2a2e35',
                  color: '#e8eaed', fontSize: 12,
                }}>
                  <span>{label}</span>
                  <span style={{ color: ok ? '#22c55e' : '#ef4444', fontWeight: 700 }}>
                    {ok ? '✅' : '❌'}
                  </span>
                </div>
              ))}
            </div>

            {/* Fehlerdetails */}
            {etValid.fehler.length > 0 && (
              <div style={{ marginTop: 12 }}>
                <div style={{ color: '#ef4444', fontWeight: 600, fontSize: 12, marginBottom: 6 }}>
                  Fehler ({etValid.fehler.length})
                </div>
                {etValid.fehler.map((f, i) => (
                  <div key={i} style={{
                    color: '#fca5a5', fontSize: 12, padding: '4px 8px',
                    background: 'rgba(239,68,68,.06)', borderRadius: 4,
                    marginBottom: 4,
                  }}>{f}</div>
                ))}
              </div>
            )}

            {/* Fehlende Kombinationen */}
            {etValid.fehlende_kombinationen.length > 0 && (
              <div style={{ marginTop: 12 }}>
                <div style={{ color: '#fbbf24', fontWeight: 600, fontSize: 12, marginBottom: 6 }}>
                  Fehlende Kombinationen ({etValid.fehlende_kombinationen.length})
                </div>
                <div style={{
                  fontFamily: 'monospace', fontSize: 11, color: '#cbd5e1',
                  background: '#0f1216', padding: 8, borderRadius: 6,
                  maxHeight: 160, overflowY: 'auto', whiteSpace: 'pre-wrap',
                }} data-testid="et-validierung-fehlende">
                  {etValid.fehlende_kombinationen.map(k =>
                    Object.entries(k).map(([kk, vv]) => `${kk}=${vv}`).join(', ')
                  ).join('\n')}
                </div>
              </div>
            )}

            {/* Widersprüche */}
            {etValid.widersprueche.length > 0 && (
              <div style={{ marginTop: 12 }}>
                <div style={{ color: '#ef4444', fontWeight: 600, fontSize: 12, marginBottom: 6 }}>
                  Widersprüche ({etValid.widersprueche.length})
                </div>
                {etValid.widersprueche.map((w, i) => (
                  <div key={i} style={{
                    padding: '6px 10px', background: '#22262e',
                    border: '1px solid #ef4444', borderRadius: 6, marginBottom: 4,
                    fontSize: 12, color: '#e8eaed',
                  }} data-testid={`et-widerspruch-${i}`}>
                    <b>{w.regel_a}</b> ↔ <b>{w.regel_b}</b>
                    <div style={{ color: '#9aa0a6', fontSize: 11, marginTop: 2 }}>
                      {w.regel_a}: {JSON.stringify(w.aktionen_a)}<br />
                      {w.regel_b}: {JSON.stringify(w.aktionen_b)}
                    </div>
                  </div>
                ))}
              </div>
            )}

            {/* Redundanzen */}
            {etValid.redundante_regeln.length > 0 && (
              <div style={{ marginTop: 12 }}>
                <div style={{ color: '#fbbf24', fontWeight: 600, fontSize: 12, marginBottom: 6 }}>
                  Redundante Regeln ({etValid.redundante_regeln.length})
                </div>
                {etValid.redundante_regeln.map((r, i) => (
                  <div key={i} style={{
                    fontSize: 12, color: '#cbd5e1', padding: '4px 8px',
                    background: '#22262e', borderRadius: 4, marginBottom: 4,
                  }}>
                    <b>{r.regel}</b> ist durch <b>{r.abgedeckt_von}</b> vollständig abgedeckt
                  </div>
                ))}
              </div>
            )}

            {/* Warnings */}
            {etValid.warnings.length > 0 && (
              <div style={{ marginTop: 12 }}>
                {etValid.warnings.map((w, i) => (
                  <div key={i} style={{
                    color: '#fbbf24', fontSize: 11, fontStyle: 'italic',
                  }}>⚠ {w}</div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  )
}

const btnStyle: React.CSSProperties = {
  background: '#2a3b52', color: '#e8eaed', border: '1px solid #3d5175',
  borderRadius: 6, padding: '5px 10px', fontSize: 12, cursor: 'pointer',
}

function BeschreibungEditor({ objekt, speichern }: {
  objekt: Objekt; speichern: (neu: string) => void
}) {
  const [text, setText] = useState(objekt.beschreibung)
  useEffect(() => { setText(objekt.beschreibung) }, [objekt.id, objekt.beschreibung])
  return (
    <>
      <textarea
        value={text}
        onChange={e => setText(e.target.value)}
        onBlur={() => speichern(text)}
        style={{
          width: '100%', minHeight: 120, background: '#1e2128',
          color: '#e8eaed', border: '1px solid #2a2e35', borderRadius: 6,
          padding: 8, fontSize: 13, fontFamily: 'system-ui, sans-serif',
          resize: 'vertical',
        }}
      />
      <div style={{ fontSize: 11, color: '#6b7280', marginTop: 6 }}>
        Änderungen werden beim Verlassen des Feldes gespeichert.
      </div>
    </>
  )
}

function DatenEditor({ objekt, aktualisiert }: { objekt: Objekt; aktualisiert: () => void }) {
  const [text, setText] = useState(JSON.stringify(objekt.data ?? {}, null, 2))
  const [fehler, setFehler] = useState('')
  useEffect(() => { setText(JSON.stringify(objekt.data ?? {}, null, 2)); setFehler('') },
    [objekt.id, objekt.data])
  const speichern = async () => {
    try {
      const data = JSON.parse(text)
      await api.update(objekt.id, { data })
      setFehler('')
      aktualisiert()
    } catch (e) {
      setFehler(`Ungültiges JSON: ${e instanceof Error ? e.message : e}`)
    }
  }
  return (
    <>
      <textarea
        value={text}
        onChange={e => setText(e.target.value)}
        spellCheck={false}
        style={{
          width: '100%', minHeight: 260, background: '#111318',
          color: '#c7d0dd', border: '1px solid #2a2e35', borderRadius: 6,
          padding: 8, fontSize: 12, fontFamily: 'ui-monospace, Consolas, monospace',
          resize: 'vertical',
        }}
      />
      {fehler && <div style={{ color: '#f87171', fontSize: 12, marginTop: 4 }}>{fehler}</div>}
      <button onClick={() => void speichern()} style={{ ...btnStyle, marginTop: 8 }}>
        Daten speichern
      </button>
      <div style={{ fontSize: 11, color: '#6b7280', marginTop: 8 }}>
        Entscheidungstabellen: <code>bedingungen</code>, <code>aktionen</code>,
        {' '}<code>regeln</code> (je Regel: <code>id</code>, <code>bedingungen</code>, <code>aktionen</code>),
        {' '}<code>else_aktion</code>
      </div>
    </>
  )
}

// ------------------------------------------------- Code-Viewer (Konzept §18.10)

const SPRACHE_ICON: Record<string, string> = {
  python: '🐍', typescript: '📜', javascript: '📜', css: '🎨',
  yaml: '📄', dockerfile: '🐳', bash: '💻', markdown: '📝', text: '📄',
}

/**
 * B9-Fix: Hat das Objekt generierten Code (Code-Datei oder Snippet)?
 * Ermittelt das Code-Viewer-Gating — auch für Nicht-'code'-Objekte, bei
 * denen Codegen data.pfad am Objekt selbst setzt (idee/modul/…).
 */
function hatGeneriertenCode(objekt: Objekt): boolean {
  const d = (objekt.data ?? {}) as { pfad?: string; code?: string }
  if (objekt.type === 'code') return true
  return !!d.pfad || d.code != null
}

/**
 * Daten-Tab für `code`-Objekte: zeigt den Quellcode der verknüpften Datei
 * (`data.pfad`) bzw. das Snippet (`data.code`) statt des JSON-Editors.
 */
function CodeViewer({ objekt, aktualisiert }: { objekt: Objekt; aktualisiert: () => void }) {
  const [code, setCode] = useState('')
  const [sprache, setSprache] = useState('text')
  const [pfad, setPfad] = useState('')
  const [warnung, setWarnung] = useState('')
  const [laden, setLaden] = useState(true)
  const [gespeichert, setGespeichert] = useState(false)

  const objektData = objekt.data as { pfad?: string; sprache?: string; code_fehlt?: boolean } | undefined
  // B10-Fix: explizite 'fehlerhaft'-Darstellung, wenn der Repair-Pass bzw. die
  // Verfeinerung das Objekt als code_fehlt markiert hat — oder wenn getCode
  // 'Weder data.pfad noch data.code' meldet (Altbestand).
  const codeFehlt = objektData?.code_fehlt === true
    || warnung.includes('Weder data.pfad noch data.code')

  useEffect(() => {
    let abgebrochen = false
    setLaden(true)
    setWarnung('')
    api.getCode(objekt.id).then(r => {
      if (abgebrochen) return
      setCode(r.code ?? '')
      setSprache(r.sprache || 'text')
      setPfad(r.pfad ?? '')
      if (r.warnung) setWarnung(r.warnung)
      setLaden(false)
    }).catch(e => {
      if (abgebrochen) return
      setCode('')
      setSprache(objektData?.sprache || 'text')
      setPfad(objektData?.pfad || '')
      setWarnung(`Code konnte nicht geladen werden: ${e instanceof Error ? e.message : e}`)
      setLaden(false)
    })
    return () => { abgebrochen = true }
  }, [objekt.id, objektData?.pfad, objektData?.sprache])

  const speichern = async () => {
    try {
      await api.saveCode(objekt.id, code)
      setGespeichert(true)
      setTimeout(() => setGespeichert(false), 2000)
      aktualisiert()
    } catch (e) {
      setWarnung(`Fehler beim Speichern: ${e instanceof Error ? e.message : e}`)
    }
  }

  const icon = SPRACHE_ICON[sprache] ?? '📄'

  return (
    <>
      <div style={{
        display: 'flex', alignItems: 'center', gap: 8, marginBottom: 6,
        fontSize: 12, color: '#9aa0a6',
      }}>
        <span data-testid="code-sprache">{icon} {sprache || 'text'}</span>
        {pfad && (
          <span data-testid="code-pfad" style={{
            color: '#6b7280', overflow: 'hidden',
            textOverflow: 'ellipsis', whiteSpace: 'nowrap',
          }}>
            📁 {pfad}
          </span>
        )}
      </div>
      {warnung && (
        <div
          data-testid={codeFehlt ? 'code-fehlerhaft' : 'code-warnung'}
          style={{
            background: codeFehlt ? 'rgba(239,68,68,0.08)' : 'rgba(245,158,11,0.08)',
            border: `1px solid ${codeFehlt ? 'rgba(239,68,68,0.35)' : 'rgba(245,158,11,0.25)'}`,
            borderRadius: 6, padding: '6px 10px', marginBottom: 6,
            fontSize: 12, color: codeFehlt ? '#f87171' : '#f59e0b',
          }}>
          {codeFehlt
            ? '⚠️ Als fehlerhaft markiert (data.code_fehlt): für dieses Objekt wurde noch kein Code generiert — oben „⚙ Code generieren“ ausführen, dann erscheint das Artefakt hier im Viewer.'
            : `⚠️ ${warnung}`}
        </div>
      )}
      <textarea
        value={code}
        onChange={e => setCode(e.target.value)}
        spellCheck={false}
        disabled={laden}
        data-testid="code-viewer"
        style={{
          width: '100%', minHeight: 300, background: '#111318',
          color: '#c7d0dd', border: '1px solid #2a2e35', borderRadius: 6,
          padding: 8, fontSize: 12, fontFamily: 'ui-monospace, Consolas, monospace',
          resize: 'vertical',
        }}
      />
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginTop: 8 }}>
        <button onClick={() => void speichern()} disabled={laden}
          data-testid="code-speichern" style={btnStyle}>
          Code speichern
        </button>
        {gespeichert && <span style={{ fontSize: 12, color: '#22c55e' }}>✓ Gespeichert</span>}
        <span style={{ fontSize: 11, color: '#6b7280' }}>
          {code.split('\n').length} Zeilen
        </span>
      </div>
    </>
  )
}