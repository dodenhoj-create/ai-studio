// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  api, KANBAN_SPALTEN, TYP_ICON,
  type BaumNode, type KanbanStatus, type KanbanTask, type Objekt,
} from './api'

interface Props {
  projektId: string
  /** Wurzel des offenen Projekts — Basis für die Objekt-Auswahlliste. */
  projekt: BaumNode
  /** Klick auf den Objekt-Link: wechselt zum Canvas und selektiert das Objekt. */
  onObjektOeffnen: (id: string) => void
  /** Anzahl Tasks hat sich geändert (Projekt-Chat zeigt sie im Kontext an). */
  onTasksGeaendert?: (anzahl: number) => void
  /** Mobile: breitere Karten/Touch-Targets. */
  mobile?: boolean
  /** Externer Reload-Trigger (z.B. vom Projekt-Chat angelegte Tasks). */
  reloadSignal?: number
}

/** Baum zu einer flachen Objekt-Liste auflösen (für die Objekt-Auswahl). */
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

const KARTE: React.CSSProperties = {
  background: '#1e2128', border: '1px solid #2a2e35', borderRadius: 8,
  padding: 10, display: 'flex', flexDirection: 'column', gap: 6,
  fontSize: 12.5, boxShadow: '0 2px 6px rgba(0,0,0,.3)', cursor: 'grab',
}

const BTN: React.CSSProperties = {
  background: '#2a2e35', color: '#e8eaed', border: '1px solid #343941',
  borderRadius: 5, padding: '3px 7px', fontSize: 11, cursor: 'pointer',
  fontFamily: 'system-ui, sans-serif', lineHeight: 1.2,
}

const BTN_PRIMAER: React.CSSProperties = {
  ...BTN, background: '#4c8bf5', border: '1px solid #4c8bf5',
  color: '#0e1116', fontWeight: 700, padding: '7px 14px', fontSize: 13,
}

const INPUT: React.CSSProperties = {
  width: '100%', background: '#14161a', color: '#e8eaed',
  border: '1px solid #2a2e35', borderRadius: 6, padding: '8px 10px',
  fontSize: 13, fontFamily: 'system-ui, sans-serif', outline: 'none',
}

/** Neuer-Task-Dialog: Titel, Beschreibung, optionaler Objekt-Link. */
function NeuerTaskDialog({ projekt, abbrechen, erstellt }: {
  projekt: BaumNode
  abbrechen: () => void
  erstellt: (t: KanbanTask) => void
}) {
  const [titel, setTitel] = useState('')
  const [beschreibung, setBeschreibung] = useState('')
  const [objektId, setObjektId] = useState('')
  const [busy, setBusy] = useState(false)
  const [fehler, setFehler] = useState('')
  const objekte = useMemo(() => flachMachen([projekt]), [projekt])

  const erstellen = async () => {
    const t = titel.trim()
    if (!t || busy) return
    setBusy(true)
    setFehler('')
    try {
      const neu = await api.taskNeu(projekt.id, {
        titel: t,
        beschreibung: beschreibung.trim(),
        objekt_id: objektId || null,
      })
      erstellt(neu)
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
      setBusy(false)
    }
  }

  return (
    <div
      onClick={() => { if (!busy) abbrechen() }}
      style={{
        position: 'fixed', inset: 0, background: 'rgba(0,0,0,.62)',
        display: 'flex', alignItems: 'center', justifyContent: 'center',
        zIndex: 150, fontFamily: 'system-ui, sans-serif',
      }}
    >
      <div
        onClick={e => e.stopPropagation()}
        style={{
          width: 480, maxWidth: '92vw', background: '#1e2128',
          border: '1px solid #2a2e35', borderRadius: 10, padding: 20,
          display: 'flex', flexDirection: 'column', gap: 12,
        }}
      >
        <h3 style={{ margin: 0, fontSize: 16 }}>➕ Neuer Task</h3>

        <label style={{ display: 'flex', flexDirection: 'column', gap: 4, fontSize: 12, color: '#9aa0a6' }}>
          Titel *
          <input
            autoFocus
            value={titel}
            onChange={e => setTitel(e.target.value)}
            onKeyDown={e => { if (e.key === 'Enter') void erstellen() }}
            placeholder="z.B. Login-Formular bauen"
            style={INPUT}
          />
        </label>

        <label style={{ display: 'flex', flexDirection: 'column', gap: 4, fontSize: 12, color: '#9aa0a6' }}>
          Beschreibung (optional)
          <textarea
            value={beschreibung}
            onChange={e => setBeschreibung(e.target.value)}
            rows={3}
            placeholder="Was ist zu tun?"
            style={{ ...INPUT, resize: 'vertical' }}
          />
        </label>

        <label style={{ display: 'flex', flexDirection: 'column', gap: 4, fontSize: 12, color: '#9aa0a6' }}>
          Objekt-Link (optional)
          <select
            value={objektId}
            onChange={e => setObjektId(e.target.value)}
            style={{ ...INPUT, cursor: 'pointer' }}
          >
            <option value="">— kein Objekt —</option>
            {objekte.map(o => (
              <option key={o.id} value={o.id}>
                {TYP_ICON[o.type]} {o.title}
              </option>
            ))}
          </select>
        </label>

        {fehler && (
          <div style={{ background: '#5f1d1d', color: '#fff', padding: '8px 12px', borderRadius: 6, fontSize: 12 }}>
            {fehler}
          </div>
        )}

        <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end' }}>
          <button onClick={abbrechen} disabled={busy} style={BTN}>Abbrechen</button>
          <button
            onClick={() => void erstellen()}
            disabled={busy || !titel.trim()}
            style={{ ...BTN_PRIMAER, opacity: busy || !titel.trim() ? 0.5 : 1 }}
          >{busy ? 'Erstelle…' : 'Erstellen'}</button>
        </div>
      </div>
    </div>
  )
}

/**
 * Kanban-Board (Konzept §18.7): vier Spalten Todo | Ready | Running | Done.
 * Tasks können an Objekte des Projekts geklinkt sein — der Link navigiert
 * zurück in den Canvas. Statuswechsel per ◀/▶-Buttons und per Drag & Drop.
 */
export default function KanbanBoard({
  projektId, projekt, onObjektOeffnen, onTasksGeaendert, mobile = false,
  reloadSignal = 0,
}: Props) {
  const [tasks, setTasks] = useState<KanbanTask[]>([])
  const [fehler, setFehler] = useState('')
  const [dialog, setDialog] = useState(false)
  const [busyTask, setBusyTask] = useState<string | null>(null)
  const [ziehTask, setZiehTask] = useState<string | null>(null)
  const [ueberSpalte, setUeberSpalte] = useState<KanbanStatus | null>(null)
  // Inline-Ergebnis-Edit statt window.prompt() beim Wechsel auf 'done'.
  const [ergebnisEditTask, setErgebnisEditTask] = useState<string | null>(null)
  const [ergebnisValue, setErgebnisValue] = useState('')

  const objektIndex = useMemo(() => {
    const map = new Map<string, Objekt>()
    flachMachen([projekt]).forEach(o => map.set(o.id, o))
    return map
  }, [projekt])

  const laden = useCallback(async () => {
    try {
      const t = await api.kanban(projektId)
      setTasks(t)
      setFehler('')
      onTasksGeaendert?.(t.length)
    } catch (e) {
      setFehler(`Kanban konnte nicht geladen werden: ${e instanceof Error ? e.message : e}`)
    }
  }, [projektId, onTasksGeaendert])

  useEffect(() => { void laden() }, [laden, reloadSignal])

  const setStatus = useCallback(async (task: KanbanTask, status: KanbanStatus) => {
    if (task.status === status) return
    setBusyTask(task.id)
    try {
      // done verlangt eine Zusammenfassung (Backend-Feld 'ergebnis').
      // Statt window.prompt() nutzen wir einen Inline-Edit auf der Karte.
      let ergebnis = task.ergebnis
      if (status === 'done' && !ergebnis) {
        // Inline-Edit öffnen — der User tippt das Ergebnis direkt auf der Karte.
        setErgebnisEditTask(task.id)
        setErgebnisValue('')
        setBusyTask(null)
        return
      }
      const neu = await api.taskUpdate(task.id, { status, ergebnis })
      setTasks(vorher => vorher.map(t => (t.id === neu.id ? neu : t)))
      setErgebnisEditTask(null)
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
    } finally {
      setBusyTask(null)
    }
  }, [])

  const ergebnisSpeichern = useCallback(async (taskId: string) => {
    const ergebnis = ergebnisValue.trim() || null
    setBusyTask(taskId)
    try {
      const neu = await api.taskUpdate(taskId, { status: 'done', ergebnis })
      setTasks(vorher => vorher.map(t => (t.id === neu.id ? neu : t)))
      setErgebnisEditTask(null)
      setErgebnisValue('')
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
    } finally {
      setBusyTask(null)
    }
  }, [ergebnisValue])

  const loeschen = useCallback(async (task: KanbanTask) => {
    if (!confirm(`Task "${task.titel}" löschen?`)) return
    setBusyTask(task.id)
    try {
      await api.taskLoeschen(task.id)
      setTasks(vorher => {
        const neu = vorher.filter(t => t.id !== task.id)
        onTasksGeaendert?.(neu.length)
        return neu
      })
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
    } finally {
      setBusyTask(null)
    }
  }, [onTasksGeaendert])

  const nachbar = (status: KanbanStatus, richtung: -1 | 1): KanbanStatus | null => {
    const i = KANBAN_SPALTEN.findIndex(s => s.id === status)
    const j = i + richtung
    return j >= 0 && j < KANBAN_SPALTEN.length ? KANBAN_SPALTEN[j].id : null
  }

  return (
    <div
      className="kanban-board"
      data-testid="kanban-board"
      style={{
        display: 'flex', flexDirection: 'column', width: '100%', height: '100%',
        fontFamily: 'system-ui, sans-serif', overflow: 'hidden',
      }}
    >
      <div style={{
        display: 'flex', alignItems: 'center', gap: 10, padding: '10px 14px',
        borderBottom: '1px solid #2a2e35', flexWrap: 'wrap',
      }}>
        <span style={{ fontSize: 14, fontWeight: 700 }}>🗂 Kanban-Board</span>
        <span style={{ fontSize: 11, color: '#9aa0a6' }} data-testid="kanban-anzahl">
          {tasks.length} {tasks.length === 1 ? 'Task' : 'Tasks'}
        </span>
        <button
          type="button"
          data-testid="kanban-neuer-task"
          onClick={() => setDialog(true)}
          style={{ ...BTN_PRIMAER, marginLeft: 'auto' }}
        >➕ Neuer Task</button>
      </div>

      {fehler && (
        <div style={{
          background: '#5f1d1d', color: '#fff', padding: '6px 12px', fontSize: 12,
        }}>{fehler}</div>
      )}

      <div
        className="kanban-spalten"
        style={{
          flex: 1, minHeight: 0, overflow: 'auto', display: 'grid',
          gridTemplateColumns: mobile ? '1fr' : 'repeat(4, minmax(210px, 1fr))',
          gap: 10, padding: 12, alignItems: 'start',
        }}
      >
        {KANBAN_SPALTEN.map(spalte => {
          const drin = tasks.filter(t => t.status === spalte.id)
          const hervor = ueberSpalte === spalte.id
          return (
            <section
              key={spalte.id}
              data-testid={`kanban-spalte-${spalte.id}`}
              onDragOver={e => { e.preventDefault(); setUeberSpalte(spalte.id) }}
              onDragLeave={() => setUeberSpalte(s => (s === spalte.id ? null : s))}
              onDrop={e => {
                e.preventDefault()
                setUeberSpalte(null)
                // Task-ID bevorzugt aus dem DataTransfer: der React-State
                // (ziehTask) ist bei einem schnellen Drag evtl. noch nicht
                // propagiert, der DataTransfer dagegen synchron gesetzt.
                const ausTransfer = e.dataTransfer.getData('text/plain')
                const t = tasks.find(x => x.id === (ausTransfer || ziehTask))
                setZiehTask(null)
                if (t) void setStatus(t, spalte.id)
              }}
              style={{
                background: '#17191e',
                border: `1px solid ${hervor ? spalte.farbe : '#2a2e35'}`,
                borderRadius: 8, padding: 8, minHeight: 120,
              }}
            >
              <header style={{
                display: 'flex', alignItems: 'center', gap: 6, marginBottom: 8,
                fontSize: 12, fontWeight: 700, color: spalte.farbe,
              }}>
                <span>{spalte.icon}</span>
                <span>{spalte.label}</span>
                <span style={{ color: '#6b7280', fontWeight: 400 }}>
                  ({drin.length})
                </span>
              </header>

              <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                {drin.map(task => {
                  const obj = task.objekt_id ? objektIndex.get(task.objekt_id) : undefined
                  const zurueck = nachbar(spalte.id, -1)
                  const vor = nachbar(spalte.id, 1)
                  return (
                    <article
                      key={task.id}
                      data-testid={`kanban-task-${task.id}`}
                      className="kanban-karte"
                      draggable
                      onDragStart={e => {
                        // ID zusätzlich in den DataTransfer: macht den Drop
                        // unabhängig davon, ob der setState schon propagiert ist.
                        try {
                          e.dataTransfer.setData('text/plain', task.id)
                          e.dataTransfer.effectAllowed = 'move'
                        } catch { /* DataTransfer nicht verfügbar (ältere Browser) */ }
                        setZiehTask(task.id)
                      }}
                      onDragEnd={() => setZiehTask(null)}
                      title={task.beschreibung || task.titel}
                      style={{ ...KARTE, opacity: busyTask === task.id ? 0.55 : 1 }}
                    >
                      <div style={{ display: 'flex', gap: 6, alignItems: 'flex-start' }}>
                        <span style={{
                          fontWeight: 600, flex: 1, wordBreak: 'break-word',
                          fontSize: 13,
                        }}>{task.titel}</span>
                        <span style={{
                          fontSize: 9.5, color: spalte.farbe,
                          border: `1px solid ${spalte.farbe}`, borderRadius: 4,
                          padding: '0 4px', whiteSpace: 'nowrap',
                        }}>{task.status}</span>
                      </div>

                      {task.beschreibung && (
                        <div style={{
                          fontSize: 11, color: '#9aa0a6', lineHeight: 1.35,
                          display: '-webkit-box', WebkitLineClamp: 3,
                          WebkitBoxOrient: 'vertical', overflow: 'hidden',
                        }}>{task.beschreibung}</div>
                      )}

                      {/* Objekt-Link: Klick navigiert zu Canvas + selektiert */}
                      {task.objekt_id && (
                        <button
                          type="button"
                          data-testid={`kanban-objektlink-${task.id}`}
                          onClick={() => onObjektOeffnen(task.objekt_id as string)}
                          title={obj
                            ? `Zu "${obj.title}" im Canvas wechseln`
                            : `Objekt ${task.objekt_id}`}
                          style={{
                            ...BTN, textAlign: 'left', display: 'flex', gap: 5,
                            alignItems: 'center', background: '#1b2431',
                            borderColor: '#33455e', color: '#9dc0f0',
                            width: '100%', overflow: 'hidden',
                          }}
                        >
                          <span>{obj ? TYP_ICON[obj.type] : '🔗'}</span>
                          <span style={{
                            overflow: 'hidden', textOverflow: 'ellipsis',
                            whiteSpace: 'nowrap',
                          }}>{obj ? obj.title : task.objekt_id}</span>
                        </button>
                      )}

                      {task.status === 'done' && task.ergebnis && (
                        <div style={{
                          fontSize: 11, color: '#7fd18a', background: 'rgba(34,197,94,.1)',
                          border: '1px solid rgba(34,197,94,.35)', borderRadius: 5,
                          padding: '3px 6px',
                        }}>✅ {task.ergebnis}</div>
                      )}

                      {/* Inline-Ergebnis-Edit statt window.prompt() */}
                      {ergebnisEditTask === task.id && (
                        <div style={{ display: 'flex', gap: 4, marginTop: 4 }}>
                          <input
                            autoFocus
                            value={ergebnisValue}
                            onChange={e => setErgebnisValue(e.target.value)}
                            onKeyDown={e => {
                              if (e.key === 'Enter') void ergebnisSpeichern(task.id)
                              if (e.key === 'Escape') { setErgebnisEditTask(null); setErgebnisValue('') }
                            }}
                            placeholder="Ergebnis / Summary…"
                            style={INPUT}
                          />
                          <button
                            type="button"
                            onClick={() => void ergebnisSpeichern(task.id)}
                            disabled={busyTask === task.id}
                            style={{ ...BTN_PRIMAER, fontSize: 11, padding: '4px 10px' }}
                          >✓</button>
                          <button
                            type="button"
                            onClick={() => { setErgebnisEditTask(null); setErgebnisValue('') }}
                            style={{ ...BTN, fontSize: 11, padding: '4px 10px' }}
                          >✕</button>
                        </div>
                      )}

                      <div style={{ display: 'flex', gap: 4, marginTop: 2 }}>
                        <button
                          type="button"
                          data-testid={`kanban-zurueck-${task.id}`}
                          disabled={!zurueck || busyTask === task.id}
                          title={zurueck ? `Nach ${zurueck} verschieben` : 'Erste Spalte'}
                          onClick={() => zurueck && void setStatus(task, zurueck)}
                          style={{ ...BTN, opacity: zurueck ? 1 : 0.35 }}
                        >◀</button>
                        <button
                          type="button"
                          data-testid={`kanban-vor-${task.id}`}
                          disabled={!vor || busyTask === task.id}
                          title={vor ? `Nach ${vor} verschieben` : 'Letzte Spalte'}
                          onClick={() => vor && void setStatus(task, vor)}
                          style={{ ...BTN, opacity: vor ? 1 : 0.35 }}
                        >▶</button>
                        <button
                          type="button"
                          data-testid={`kanban-loeschen-${task.id}`}
                          disabled={busyTask === task.id}
                          title="Task löschen"
                          onClick={() => void loeschen(task)}
                          style={{
                            ...BTN, marginLeft: 'auto', background: '#2a1a1a',
                            borderColor: '#5f1d1d', color: '#f0a0a0',
                          }}
                        >🗑</button>
                      </div>
                    </article>
                  )
                })}

                {drin.length === 0 && (
                  <div style={{
                    fontSize: 11, color: '#5c626b', padding: '10px 4px',
                    textAlign: 'center', border: '1px dashed #2a2e35',
                    borderRadius: 6,
                  }}>leer</div>
                )}
              </div>
            </section>
          )
        })}
      </div>

      {dialog && (
        <NeuerTaskDialog
          projekt={projekt}
          abbrechen={() => setDialog(false)}
          erstellt={neu => {
            setDialog(false)
            setTasks(vorher => {
              const liste = [...vorher, neu]
              onTasksGeaendert?.(liste.length)
              return liste
            })
          }}
        />
      )}
    </div>
  )
}
