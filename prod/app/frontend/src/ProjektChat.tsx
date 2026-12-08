// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  api, AKTION_META, TYP_LABEL,
  type BaumNode, type ChatAktion, type ChatAktionArt, type KanbanTask, type Objekt,
  type ProjektChatAntwort, type ProjektChatEintrag, type TaskVorschlag,
} from './api'

/** Toast-Art (Farbe) — 'ok' = Bestätigung, 'info' = Hinweis, 'fehler' = Problem. */
export type ToastArt = 'ok' | 'info' | 'fehler'

interface Props {
  projektId: string
  /** Wurzel des offenen Projekts — Objekt-Namen für die Kontext-Anzeige. */
  projekt: BaumNode
  /** Task-Vorschlag übernommen → Kanban-Board muss neu laden. */
  onTaskErstellt: () => void
  /** Anzahl Tasks (Kontext-Anzeige, wird nach dem Anlegen aktualisiert). */
  anzahlTasks: number
  /** Mobile: breiteres Layout, Touch-Targets. */
  mobile?: boolean
  /**
   * Chat-Verlauf und Aktions-Status liegen in App, nicht im Chat: eine
   * `navigate`-Aktion wechselt die View — der Chat wird dabei neu gemountet
   * und würde seinen Verlauf sonst verlieren (Konzept §18.5).
   */
  verlauf: ProjektChatEintrag[]
  setVerlauf: React.Dispatch<React.SetStateAction<ProjektChatEintrag[]>>
  aktionsStatus: Record<string, AktionsStatus>
  setAktionsStatus: React.Dispatch<React.SetStateAction<Record<string, AktionsStatus>>>
  // ------------------------------------------------- Agentic Actions (§18.5)
  /** 'navigate': Canvas auf das Objekt zentrieren und die View wechseln. */
  onNavigate?: (id: string) => void
  /** 'expand': Objekt (und seine Vorfahren) aufklappen. */
  onExpand?: (id: string) => void
  /** 'collapse': Objekt zuklappen. */
  onCollapse?: (id: string) => void
  /** 'create_child': Kind-Objekt wurde angelegt (Baum neu laden + auswählen). */
  onChildCreated?: (objekt: Objekt) => void
  /** 'create_task': Kanban-Task wurde angelegt (Board neu laden). */
  onTaskCreated?: (task: KanbanTask) => void
  /** 'highlight': Objekte gelb hervorheben. */
  onHighlight?: (nodes: string[]) => void
  /** Toast anzeigen (lebt in App, damit er View-Wechsel überlebt). */
  onToast?: (text: string, art?: ToastArt) => void
}

/** Baum zu einer flachen Objekt-Liste auflösen. */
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

/** Token-Zahl kompakt: 850 → "850", 2500 → "2.5k", 15400 → "15k". */
function kompakt(tokens: number): string {
  if (tokens >= 10000) return `${Math.round(tokens / 1000)}k`
  if (tokens >= 1000) return `${(tokens / 1000).toFixed(1)}k`
  return String(tokens)
}

/** Kurzbeschreibung einer Aktion für Karte und Toast. */
function aktionText(a: ChatAktion): string {
  switch (a.aktion) {
    case 'navigate': return 'Canvas auf dieses Objekt zentrieren'
    case 'expand': return 'Objekt im Canvas aufklappen'
    case 'collapse': return 'Objekt im Canvas zuklappen'
    case 'highlight': return a.reason || `${a.nodes.length} Objekt(e) hervorheben`
    case 'create_child': return `${TYP_LABEL[a.type] ?? a.type} als Kind anlegen`
    case 'create_task': return a.beschreibung || 'Task im Kanban anlegen'
  }
}

/** Betroffene Objekt-IDs einer Aktion (Karten-Anzeige, Highlight-Callback). */
function aktionObjektIds(a: ChatAktion): string[] {
  switch (a.aktion) {
    case 'navigate': case 'expand': case 'collapse': return [a.node]
    case 'highlight': return a.nodes
    case 'create_child': return [a.parent]
    case 'create_task': return a.objekt_id ? [a.objekt_id] : []
  }
}

/** Aktionen mit Seiteneffekt (Objekt/Task anlegen) — Bestätigung nötig. */
const MUTIEREND: ChatAktionArt[] = ['create_child', 'create_task']

const BTN_PRIMAER: React.CSSProperties = {
  background: '#4c8bf5', color: '#0e1116', border: '1px solid #4c8bf5',
  borderRadius: 6, padding: '8px 14px', fontSize: 13, fontWeight: 700,
  cursor: 'pointer', fontFamily: 'system-ui, sans-serif',
}

const BTN: React.CSSProperties = {
  background: '#2a2e35', color: '#e8eaed', border: '1px solid #343941',
  borderRadius: 6, padding: '6px 12px', fontSize: 12, cursor: 'pointer',
  fontFamily: 'system-ui, sans-serif',
}

// Quelle der Antwort — der User soll sehen, ob der Sidecar (A2A) geantwortet
// hat oder das direkte LLM (Konzept §18.2). Bei Ausfall benennt die Warnung
// den Fallback-Grund.
const QUELLE_LABEL: Record<string, string> = {
  'ollama-cloud': 'LLM direkt',
  'sidecar-a2a': 'Sidecar (A2A)',
}

/** Auto-Execute-Einstellung: der User schaltet sie selbst ein (persistiert). */
const AUTO_KEY = 'ki-dev-auto-aktionen'

function autoStart(): boolean {
  try { return window.localStorage.getItem(AUTO_KEY) === '1' } catch { return false }
}

/** Ausführungs-Zustand einer einzelnen Aktion (liegt in App, s. Props). */
export interface AktionsStatus {
  status: 'laeuft' | 'ok' | 'fehler'
  meldung?: string
}

/**
 * Projekt-Chat (Konzept §18.7): die KI überblickt das GESAMTE Projekt.
 *
 * Seit §18.5 Schritt 3 liefert sie neben Text und Task-Vorschlägen auch
 * **strukturierte Aktionen** (navigate/expand/collapse/create_child/create_task/
 * highlight). Sie erscheinen als klickbare Karten unter der Antwort; mit
 * aktivem Auto-Execute läuft die ganze Liste direkt nach der Antwort durch.
 */
export default function ProjektChat({
  projektId, projekt, onTaskErstellt, anzahlTasks, mobile = false,
  verlauf, setVerlauf, aktionsStatus, setAktionsStatus,
  onNavigate, onExpand, onCollapse, onChildCreated, onTaskCreated, onHighlight,
  onToast,
}: Props) {
  const [eingabe, setEingabe] = useState('')
  const [busy, setBusy] = useState(false)
  const [fehler, setFehler] = useState('')
  const [kontext, setKontext] = useState<{ anzahl_objekte: number; anzahl_tasks: number; tokens: number } | null>(null)
  const [auto, setAuto] = useState<boolean>(autoStart)
  const autoRef = useRef(auto)
  const endeRef = useRef<HTMLDivElement | null>(null)

  useEffect(() => { autoRef.current = auto }, [auto])
  useEffect(() => {
    try { window.localStorage.setItem(AUTO_KEY, auto ? '1' : '0') } catch { /* Privatmodus */ }
  }, [auto])

  // Objekt-Index für die Titel-Auflösung (Aktions-Karten, Toasts).
  const objektIndex = useMemo(() => {
    const map = new Map<string, Objekt>()
    flachMachen([projekt]).forEach(o => map.set(o.id, o))
    return map
  }, [projekt])

  const kontextLaden = useCallback(async () => {
    try {
      const k = await api.projektKontext(projektId)
      setKontext({ anzahl_objekte: k.anzahl_objekte, anzahl_tasks: k.anzahl_tasks, tokens: k.tokens })
    } catch {
      // Kontext-Anzeige ist optional — kein Fehlerbanner dafür
    }
  }, [projektId])

  useEffect(() => { void kontextLaden() }, [kontextLaden])

  useEffect(() => {
    if (kontext) setKontext(k => (k ? { ...k, anzahl_tasks: anzahlTasks } : k))
  }, [anzahlTasks])

  useEffect(() => {
    endeRef.current?.scrollIntoView({ block: 'end' })
  }, [verlauf, busy])

  /** Objekt-Titel zu einer ID (Fallback: die ID selbst). */
  const titel = useCallback(
    (id: string | null) => (id ? objektIndex.get(id)?.title ?? id : ''),
    [objektIndex],
  )

  const toast = useCallback(
    (text: string, art: ToastArt = 'info') => onToast?.(text, art), [onToast])

  /**
   * Eine Aktion ausführen (Konzept §18.5). Wirft bei Fehlern — der Aufrufer
   * zeigt sie an der Karte und als Toast, die übrigen Aktionen laufen weiter.
   */
  const ausfuehren = useCallback(async (a: ChatAktion) => {
    switch (a.aktion) {
      case 'navigate':
        onNavigate?.(a.node)
        toast(`🎯 Navigiere zu „${titel(a.node)}“`)
        break
      case 'expand':
        onExpand?.(a.node)
        toast(`▼ „${titel(a.node)}“ aufgeklappt`)
        break
      case 'collapse':
        onCollapse?.(a.node)
        toast(`▶ „${titel(a.node)}“ zugeklappt`)
        break
      case 'highlight': {
        onHighlight?.(a.nodes)
        const namen = a.nodes.map(n => `„${titel(n)}“`).join(', ')
        toast(`⭐ ${namen || `${a.nodes.length} Objekte`} hervorgehoben${a.reason ? ` — ${a.reason}` : ''}`)
        break
      }
      case 'create_child': {
        const neu = await api.neu({
          type: a.type, title: a.titel, parent: a.parent,
          beschreibung: a.beschreibung,
        })
        onChildCreated?.(neu)
        toast(`➕ „${neu.title}“ (${TYP_LABEL[neu.type] ?? neu.type}) unter „${titel(a.parent)}“ erstellt`, 'ok')
        break
      }
      case 'create_task': {
        const neu = await api.taskNeu(projektId, {
          titel: a.titel, beschreibung: a.beschreibung, objekt_id: a.objekt_id,
        })
        onTaskCreated?.(neu)
        onTaskErstellt()
        toast(`🗂 Task „${neu.titel}“ im Kanban angelegt`, 'ok')
        break
      }
    }
  }, [onNavigate, onExpand, onCollapse, onHighlight, onChildCreated, onTaskCreated,
      onTaskErstellt, projektId, titel, toast])

  /** Aktion mit Zustand ausführen (Klick auf die Karte oder Auto-Execute). */
  const ausfuehrenMitStatus = useCallback(async (key: string, a: ChatAktion) => {
    setAktionsStatus(s => ({ ...s, [key]: { status: 'laeuft' } }))
    try {
      await ausfuehren(a)
      setAktionsStatus(s => ({ ...s, [key]: { status: 'ok' } }))
      return true
    } catch (e) {
      const meldung = e instanceof Error ? e.message : String(e)
      setAktionsStatus(s => ({ ...s, [key]: { status: 'fehler', meldung } }))
      toast(`Aktion fehlgeschlagen: ${meldung}`, 'fehler')
      return false
    }
  }, [ausfuehren, toast])

  const senden = async () => {
    const text = eingabe.trim()
    if (!text || busy) return
    setBusy(true)
    setFehler('')
    setEingabe('')
    // Verlauf für das Backend: nur frage/antwort-Paare, letzte 8
    const verlaufFuerApi = verlauf.slice(-8).flatMap(e => ([
      { role: 'user', text: e.frage },
      { role: 'assistant', text: e.antwort?.antwort ?? e.fehler ?? '' },
    ]))
    const eintrag: ProjektChatEintrag = { ts: Date.now(), frage: text, antwort: null }
    const ei = verlauf.length          // Index des neuen Eintrags (für Aktions-Keys)
    setVerlauf(v => [...v, eintrag])
    try {
      const antwort = await api.projektChat(projektId, text, verlaufFuerApi)
      setVerlauf(v => v.map(e => (e.ts === eintrag.ts ? { ...e, antwort } : e)))
      setKontext(k => (k ? { ...k, ...antwort.kontext } : {
        anzahl_objekte: antwort.kontext.anzahl_objekte,
        anzahl_tasks: antwort.kontext.anzahl_tasks,
        tokens: antwort.kontext.tokens,
      }))
      // Auto-Execute (Toggle): die ganze Aktionsliste direkt ausführen.
      // `navigate` wechselt die View und würde den Chat (und damit die noch
      // offenen Karten) ausblenden — deshalb zuletzt, nach allen anderen
      // Aktionen. Alles andere behält die Reihenfolge der KI bei. Der
      // Original-Index bleibt erhalten: er ist der Schlüssel der Aktions-Karte.
      const reihenfolge = (antwort.aktionen ?? [])
        .map((a, i) => ({ a, i }))
        .sort((x, y) => Number(x.a.aktion === 'navigate') - Number(y.a.aktion === 'navigate'))
      if (autoRef.current && reihenfolge.length > 0) {
        let erledigt = 0
        for (const { a, i } of reihenfolge) {
          if (await ausfuehrenMitStatus(`${ei}-${i}`, a)) erledigt += 1
        }
        toast(`⚡ Auto-Execute: ${erledigt}/${reihenfolge.length} Aktionen ausgeführt`,
              erledigt === reihenfolge.length ? 'ok' : 'fehler')
      }
    } catch (e) {
      const nachricht = e instanceof Error ? e.message : String(e)
      setVerlauf(v => v.map(x => (x.ts === eintrag.ts ? { ...x, fehler: nachricht } : x)))
      setFehler(nachricht)
    } finally {
      setBusy(false)
    }
  }

  // ------------------------------------------------- Aktions-Karten (§18.5)
  // Das Backend macht aus jedem Task-Vorschlag zusätzlich eine 'create_task'-
  // Aktion. Im UI gibt es dafür bewusst NUR eine Karte: diese Aktion wird auf
  // die bestehende Vorschlag-Karte abgebildet (gleicher Titel). Alle übrigen
  // Aktionen erscheinen als eigene Karten darunter.
  const vorschlagZuAktion = (antwort: ProjektChatAntwort): Map<number, number> => {
    const offen = (antwort.vorgeschlagene_tasks ?? []).map(v => v.titel.trim().toLowerCase())
    const map = new Map<number, number>()
    ;(antwort.aktionen ?? []).forEach((a, i) => {
      if (a.aktion !== 'create_task') return
      const j = offen.indexOf(a.titel.trim().toLowerCase())
      if (j >= 0) { offen[j] = '\u0000'; map.set(i, j) }   // jeder Vorschlag nur einmal
    })
    return map
  }

  return (
    <div
      className="projekt-chat"
      data-testid="projekt-chat"
      style={{
        display: 'flex', flexDirection: 'column', width: '100%', height: '100%',
        minHeight: 0,
        background: '#17191e', borderLeft: mobile ? 'none' : '1px solid #2a2e35',
        fontFamily: 'system-ui, sans-serif',
        // Mobile (§18.7-Fix, Bug 1): `overflow: hidden` am Root schnitt den
        // Chat-Kasten ab, wenn der äußere Container (App.tsx) höhenbegrenzt
        // war — Textarea und Touch-Ziele lagen außerhalb und waren nicht
        // antippbar. Auf Mobile übernimmt der äußere Container das Scrollen,
        // der Chat selbst darf nicht clippen.
        overflow: mobile ? 'visible' : 'hidden',
      }}
    >
      <div style={{
        padding: '10px 12px', borderBottom: '1px solid #2a2e35',
        display: 'flex', flexDirection: 'column', gap: 3, flexShrink: 0,
      }}>
        <span style={{ fontSize: 13, fontWeight: 700 }}>💬 Projekt-Chat</span>
        {/* Kontext-Anzeige: was die KI tatsächlich sieht */}
        <span data-testid="projekt-chat-kontext" style={{ fontSize: 10.5, color: '#9aa0a6' }}>
          {kontext
            ? `KI sieht: ${kontext.anzahl_objekte} Objekte, ${kontext.anzahl_tasks} Tasks, ~${kompakt(kontext.tokens)} Token gesamt`
            : 'KI sieht: Projekt-Kontext wird geladen…'}
        </span>
        {/* Auto-Execute: führt alle Aktionen der Antwort sofort aus */}
        <label
          title="Aktionen der KI sofort ausführen — auch Objekt- und Task-Anlage"
          style={{
            display: 'flex', alignItems: 'center', gap: 6, marginTop: 2,
            fontSize: 10.5, color: auto ? '#4c8bf5' : '#9aa0a6', cursor: 'pointer',
          }}
        >
          <input
            type="checkbox"
            data-testid="chat-auto-ausfuehren"
            checked={auto}
            onChange={e => setAuto(e.target.checked)}
            style={{ accentColor: '#4c8bf5', width: 13, height: 13, cursor: 'pointer' }}
          />
          ⚡ Aktionen automatisch ausführen
        </label>
      </div>

      <div style={{
        flex: 1, minHeight: 0, overflow: 'auto', padding: 10,
        display: 'flex', flexDirection: 'column', gap: 10,
      }}>
        {verlauf.length === 0 && (
          <div style={{ fontSize: 12, color: '#6b7280', lineHeight: 1.5 }}>
            Frag den Projekt-Manager: „Was fehlt noch?“ · „Zeig mir die
            unvollständigen Objekte“ · „Schlage die nächsten Tasks vor.“
          </div>
        )}

        {verlauf.map((e, ei) => {
          const antwort = e.antwort
          const aktionen = antwort?.aktionen ?? []
          const vorschlagMap = antwort ? vorschlagZuAktion(antwort) : new Map<number, number>()
          return (
            <div key={e.ts} style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
              <div style={{
                alignSelf: 'flex-end', background: '#2a3b52', border: '1px solid #3d5175',
                borderRadius: 8, padding: '6px 10px', fontSize: 12.5, maxWidth: '92%',
                whiteSpace: 'pre-wrap', wordBreak: 'break-word',
              }}>{e.frage}</div>

              {e.fehler && (
                <div style={{
                  background: '#5f1d1d', color: '#fff', borderRadius: 8,
                  padding: '6px 10px', fontSize: 12, wordBreak: 'break-word',
                }}>Fehler: {e.fehler}</div>
              )}

              {antwort && (
                <div style={{
                  background: '#1e2128', border: '1px solid #2a2e35', borderRadius: 8,
                  padding: '8px 10px', fontSize: 12.5, lineHeight: 1.45,
                  whiteSpace: 'pre-wrap', wordBreak: 'break-word', maxWidth: '100%',
                }}>{antwort.antwort}</div>
              )}

              {antwort && (
                <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                  <span
                    data-testid={`chat-quelle-${ei}`}
                    title={antwort.sidecar
                      ? `Sidecar-Agent: ${antwort.sidecar.agent ?? 'unbekannt'}`
                      : 'Direkter ollama-cloud-Call'}
                    style={{
                      fontSize: 10.5, padding: '2px 7px', borderRadius: 10,
                      border: `1px solid ${antwort.quelle === 'sidecar-a2a' ? '#3d5175' : '#343941'}`,
                      background: antwort.quelle === 'sidecar-a2a' ? '#22314a' : '#20242b',
                      color: antwort.quelle === 'sidecar-a2a' ? '#9dc0f0' : '#9aa0a6',
                    }}
                  >{antwort.quelle === 'sidecar-a2a' ? '🔗 ' : '⚡ '}
                    {QUELLE_LABEL[antwort.quelle] ?? antwort.quelle}</span>
                  {aktionen.length > 0 && (
                    <span
                      data-testid={`chat-aktionen-anzahl-${ei}`}
                      style={{ fontSize: 10.5, color: '#9aa0a6' }}
                    >
                      {aktionen.length} Aktion{aktionen.length === 1 ? '' : 'en'}
                    </span>
                  )}
                </div>
              )}

              {antwort?.warnung && (
                <div
                  data-testid={`chat-warnung-${ei}`}
                  style={{
                    background: '#3a2f16', border: '1px solid #6b5518', color: '#f0d69a',
                    borderRadius: 8, padding: '6px 10px', fontSize: 11.5,
                    wordBreak: 'break-word',
                  }}
                >⚠ {antwort.warnung}</div>
              )}

              {/* Aktionen (§18.5): klickbare Karten. Mobile nutzt dieselbe Liste,
                  nur mit größeren Touch-Targets (styles.css .aktions-karte). */}
              {antwort && aktionen.length > 0 && (
                <div
                  data-testid={`chat-aktionen-${ei}`}
                  style={{ display: 'flex', flexDirection: 'column', gap: 6 }}
                >
                  {aktionen.map((a, ai) => {
                    const vidx = vorschlagMap.get(ai)
                    const istVorschlag = vidx !== undefined
                    const key = `${ei}-${ai}`
                    const st = aktionsStatus[key]
                    const laeuft = st?.status === 'laeuft'
                    const fertig = st?.status === 'ok'
                    const meta = AKTION_META[a.aktion]
                    const mutiert = MUTIEREND.includes(a.aktion)
                    const vorschlag: TaskVorschlag | undefined =
                      istVorschlag ? antwort.vorgeschlagene_tasks[vidx] : undefined
                    const ids = aktionObjektIds(a)
                    const kopf = (a.aktion === 'create_child' || a.aktion === 'create_task')
                      ? a.titel
                      : ids.map(i => `„${titel(i)}“`).join(', ')
                    return (
                      <div
                        key={key}
                        data-testid={istVorschlag
                          ? `chat-vorschlag-${ei}-${vidx}`
                          : `chat-aktion-${ei}-${ai}`}
                        data-aktion={a.aktion}
                        data-status={st?.status ?? 'offen'}
                        className="aktions-karte"
                        style={{
                          background: mutiert ? '#1b2431' : '#1c1f26',
                          border: `1px solid ${fertig ? '#22c55e' : mutiert ? '#33455e' : '#2f353f'}`,
                          borderRadius: 8, padding: '8px 10px',
                          display: 'flex', flexDirection: 'column', gap: 5,
                        }}
                      >
                        <span style={{ fontSize: 12.5, fontWeight: 600 }}>
                          {meta?.icon ?? '⚙'} {kopf || (meta?.label ?? a.aktion)}
                        </span>
                        <span style={{ fontSize: 11.5, color: '#9aa0a6', lineHeight: 1.35 }}>
                          {istVorschlag ? `Task anlegen — ${aktionText(a)}` : aktionText(a)}
                        </span>
                        {ids.length > 0 && !istVorschlag && (
                          <span style={{ fontSize: 11, color: '#9dc0f0' }}>
                            🔗 {ids.map(i => titel(i)).join(' · ')}
                          </span>
                        )}
                        {st?.status === 'fehler' && (
                          <span style={{ fontSize: 11, color: '#f0a0a0' }}>✗ {st.meldung}</span>
                        )}
                        <button
                          type="button"
                          data-testid={istVorschlag
                            ? `chat-vorschlag-uebernehmen-${ei}-${vidx}`
                            : `chat-aktion-ausfuehren-${ei}-${ai}`}
                          disabled={laeuft || fertig}
                          onClick={() => void ausfuehrenMitStatus(key, a)}
                          style={{
                            ...BTN, alignSelf: 'flex-start',
                            background: fertig ? '#1f3a24' : mutiert ? '#2a3b52' : '#2a2e35',
                            borderColor: fertig ? '#22c55e' : mutiert ? '#3d5175' : '#343941',
                            color: fertig ? '#7fd18a' : '#e8eaed',
                            opacity: laeuft ? 0.6 : 1,
                          }}
                        >{laeuft ? 'läuft…'
                          : fertig ? (istVorschlag ? '✓ übernommen' : '✓ ausgeführt')
                            : (istVorschlag ? 'Übernehmen'
                              : a.aktion === 'create_child' ? 'Objekt erstellen'
                                : a.aktion === 'create_task' ? 'Task anlegen'
                                  : 'Ausführen')}</button>
                        {vorschlag?.objekt_id && (
                          <span style={{ fontSize: 11, color: '#9dc0f0' }}>
                            🔗 verknüpft mit {titel(vorschlag.objekt_id)}
                          </span>
                        )}
                      </div>
                    )
                  })}
                </div>
              )}

              {antwort?.aktionen_verworfen && antwort.aktionen_verworfen.length > 0 && (
                <div
                  data-testid={`chat-verworfen-${ei}`}
                  title={antwort.aktionen_verworfen.join('\n')}
                  style={{ fontSize: 10.5, color: '#8a8f98' }}
                >⚑ {antwort.aktionen_verworfen.length} ungültige Aktion(en) gefiltert</div>
              )}
            </div>
          )
        })}

        {busy && (
          <div style={{ fontSize: 12, color: '#9aa0a6' }}>Projekt-Manager denkt nach…</div>
        )}
        <div ref={endeRef} />
      </div>

      {fehler && (
        <div style={{
          background: '#5f1d1d', color: '#fff', padding: '6px 10px', fontSize: 11.5,
          wordBreak: 'break-word',
        }}>{fehler}</div>
      )}

      <div style={{
        display: 'flex', gap: 6, padding: 10, borderTop: '1px solid #2a2e35',
        flexShrink: 0,
      }}>
        <textarea
          data-testid="projekt-chat-eingabe"
          value={eingabe}
          onChange={e => setEingabe(e.target.value)}
          onKeyDown={e => {
            if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); void senden() }
          }}
          rows={2}
          placeholder="Frage zum Projekt… (Enter = senden)"
          style={{
            flex: 1, minWidth: 0, background: '#14161a', color: '#e8eaed',
            border: '1px solid #2a2e35', borderRadius: 6, padding: 8,
            fontFamily: 'system-ui, sans-serif', resize: 'vertical',
            outline: 'none',
            // iOS zoomt bei Fokus automatisch, wenn die Schrift < 16px ist —
            // das verschiebt den Viewport und die Textarea „springt“ weg.
            fontSize: mobile ? 16 : 12.5,
          }}
        />
        <button
          type="button"
          data-testid="projekt-chat-senden"
          onClick={() => void senden()}
          disabled={busy || !eingabe.trim()}
          style={{ ...BTN_PRIMAER, opacity: busy || !eingabe.trim() ? 0.5 : 1, alignSelf: 'stretch' }}
        >Senden</button>
      </div>
    </div>
  )
}
