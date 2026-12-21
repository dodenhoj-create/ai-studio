// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

import { useEffect, useMemo, useState } from 'react'
import { api, authHeader, STATUS_FARBE, TYP_HINWEIS, TYP_ICON, type AuthUser, type BaumNode, type Objekt, type ProjektMitglied } from './api'

interface Props {
  projekte: BaumNode[]
  oeffnen: (id: string) => void
  /** Nach dem Anlegen eines neuen Projekts (App lädt den Baum neu und öffnet es). */
  erstellt: (objekt: Objekt) => void
  /** Eingeloggter User (§19.3: Mitglieder-Button nur für owner/admin). */
  user: AuthUser | null
  /** Nach erfolgreichem Löschen eines Projekts (App lädt den Baum neu). */
  onGeloescht?: (nodeId: string) => void
}

const KARTE: React.CSSProperties = {
  background: '#1e2128', border: '1px solid #2a2e35', borderRadius: 10,
  padding: 14, boxShadow: '0 4px 14px rgba(0,0,0,.35)',
  display: 'flex', flexDirection: 'column', gap: 8, minWidth: 0,
}

const BTN: React.CSSProperties = {
  background: '#2a3b52', color: '#e8eaed', border: '1px solid #3d5175',
  borderRadius: 6, padding: '6px 12px', fontSize: 12, cursor: 'pointer',
}

const BTN_PRIMAER: React.CSSProperties = {
  ...BTN, background: '#4c8bf5', border: '1px solid #4c8bf5',
  color: '#0e1116', fontWeight: 700,
}

/** Anzahl aller Nachfahren (rekursiv) — "wie viele Objekte hängen im Projekt?". */
function zaehleKinder(n: BaumNode): number {
  return (n.children ?? []).reduce((summe, kind) => summe + 1 + zaehleKinder(kind), 0)
}

function alsDatum(iso: string | undefined): string {
  if (!iso) return '—'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return '—'
  return d.toLocaleDateString('de-DE', { day: '2-digit', month: '2-digit', year: 'numeric' })
}

/** Dialog: neues Projekt als Root-Idee anlegen (POST /api/objekte, parent=null). */
function NeuesProjektDialog({ abbrechen, erstellt }: {
  abbrechen: () => void
  erstellt: (objekt: Objekt) => void
}) {
  const [titel, setTitel] = useState('')
  const [beschreibung, setBeschreibung] = useState('')
  const [busy, setBusy] = useState(false)
  const [fehler, setFehler] = useState('')

  const erstellen = async () => {
    const t = titel.trim()
    if (!t || busy) return
    setBusy(true)
    setFehler('')
    try {
      const wsId = window.localStorage.getItem('ki-dev-active-workspace') || undefined
      const neu = await api.neu({ type: 'idee', title: t, beschreibung: beschreibung.trim() }, wsId)
      erstellt(neu)
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
      setBusy(false)
    }
  }

  return (
    <div
      onClick={abbrechen}
      style={{
        position: 'fixed', inset: 0, background: 'rgba(0,0,0,.62)',
        display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 50,
        fontFamily: 'system-ui, sans-serif',
      }}
    >
      <div
        onClick={e => e.stopPropagation()}
        style={{
          width: 480, maxWidth: '92vw', background: '#1e2128',
          border: '1px solid #2a2e35', borderRadius: 10, padding: 18,
          boxShadow: '0 12px 32px rgba(0,0,0,.55)', display: 'flex',
          flexDirection: 'column', gap: 12,
        }}
      >
        <h2 style={{ margin: 0, fontSize: 16 }}>➕ Neues Projekt</h2>

        <label style={{ display: 'flex', flexDirection: 'column', gap: 4, fontSize: 12, color: '#9aa0a6' }}>
          Titel *
          <input
            autoFocus
            value={titel}
            onChange={e => setTitel(e.target.value)}
            onKeyDown={e => { if (e.key === 'Enter') void erstellen() }}
            placeholder="z.B. Kreditvergabe-App"
            style={{
              background: '#14161a', color: '#e8eaed', border: '1px solid #2a2e35',
              borderRadius: 6, padding: 8, fontSize: 13, fontFamily: 'system-ui, sans-serif',
            }}
          />
        </label>

        <label style={{ display: 'flex', flexDirection: 'column', gap: 4, fontSize: 12, color: '#9aa0a6' }}>
          Beschreibung (optional)
          <textarea
            value={beschreibung}
            onChange={e => setBeschreibung(e.target.value)}
            placeholder="Worum geht es in diesem Projekt?"
            style={{
              background: '#14161a', color: '#e8eaed', border: '1px solid #2a2e35',
              borderRadius: 6, padding: 8, fontSize: 13, minHeight: 96, resize: 'vertical',
              fontFamily: 'system-ui, sans-serif',
            }}
          />
        </label>

        {fehler && <div style={{ color: '#f87171', fontSize: 12 }}>Fehler: {fehler}</div>}

        <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end', marginTop: 2 }}>
          <button onClick={abbrechen} style={BTN} disabled={busy}>Abbrechen</button>
          <button
            onClick={() => void erstellen()}
            style={{ ...BTN_PRIMAER, opacity: busy || !titel.trim() ? 0.6 : 1 }}
            disabled={busy || !titel.trim()}
          >
            {busy ? 'Erstelle…' : 'Erstellen'}
          </button>
        </div>
      </div>
    </div>
  )
}

/**
 * Mitglieder-Dialog (§19.3): User per Email einladen, Rolle setzen.
 * Nur sichtbar für Owner oder admin-Mitglieder.
 */
function MitgliederDialog({ projektId, user, schliessen }: {
  projektId: string
  user: AuthUser | null
  schliessen: () => void
}) {
  const [mitglieder, setMitglieder] = useState<ProjektMitglied[]>([])
  const [email, setEmail] = useState('')
  const [rolle, setRolle] = useState<'viewer' | 'editor' | 'admin'>('viewer')
  const [busy, setBusy] = useState(false)
  const [fehler, setFehler] = useState('')

  const laden = async () => {
    try {
      const r = await api.projektMitglieder(projektId)
      setMitglieder(r.mitglieder)
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
    }
  }

  useEffect(() => { void laden() }, [projektId])

  const einladen = async () => {
    const e = email.trim()
    if (!e || busy) return
    setBusy(true)
    setFehler('')
    try {
      // User-ID per Email-Lookup finden (ersetzt das alte prompt).
      const res = await fetch(
        `/api/users/lookup?email=${encodeURIComponent(e)}`,
        { headers: authHeader() },
      )
      if (!res.ok) {
        const d = await res.json().catch(() => ({}))
        throw new Error(d.detail || `User nicht gefunden (HTTP ${res.status})`)
      }
      const data = await res.json()
      const r = await api.projektMitgliedHinzufuegen(projektId, data.id, rolle)
      setMitglieder(r.mitglieder)
      setEmail('')
    } catch (err) {
      setFehler(err instanceof Error ? err.message : String(err))
    } finally {
      setBusy(false)
    }
  }

  const entfernen = async (userId: string) => {
    try {
      const r = await api.projektMitgliedEntfernen(projektId, userId)
      setMitglieder(r.mitglieder)
    } catch (err) {
      setFehler(err instanceof Error ? err.message : String(err))
    }
  }

  const kannVerwalten = user && mitglieder.some(
    m => m.user_id === user.id && (m.rolle === 'admin' || m.owner),
  )

  return (
    <div
      onClick={schliessen}
      style={{
        position: 'fixed', inset: 0, background: 'rgba(0,0,0,.62)',
        display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 50,
        fontFamily: 'system-ui, sans-serif',
      }}
    >
      <div
        onClick={e => e.stopPropagation()}
        style={{
          width: 560, maxWidth: '92vw', background: '#1e2128',
          border: '1px solid #2a2e35', borderRadius: 10, padding: 18,
          boxShadow: '0 12px 32px rgba(0,0,0,.55)', display: 'flex',
          flexDirection: 'column', gap: 12, maxHeight: '80vh', overflow: 'auto',
        }}
      >
        <h2 style={{ margin: 0, fontSize: 16 }}>👥 Mitglieder verwalten</h2>
        <div style={{ fontSize: 12, color: '#9aa0a6' }}>
          Projekt: {projektId}
        </div>

        {fehler && <div style={{ color: '#f87171', fontSize: 12 }}>Fehler: {fehler}</div>}

        {/* Mitgliederliste */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
          {mitglieder.map(m => (
            <div key={m.user_id} style={{
              display: 'flex', alignItems: 'center', gap: 10, padding: '8px 10px',
              background: '#14161a', borderRadius: 6, fontSize: 13,
            }}>
              <span style={{ flex: 1, fontFamily: 'monospace' }}>{m.user_id}</span>
              <span style={{
                fontSize: 11, padding: '2px 6px', borderRadius: 4,
                background: m.owner ? '#4c8bf5' : m.rolle === 'admin' ? '#3d5175' : '#2a2e35',
                color: m.owner ? '#0e1116' : '#e8eaed',
              }}>
                {m.owner ? 'Owner' : m.rolle}
              </span>
              {kannVerwalten && !m.owner && (
                <button
                  onClick={() => void entfernen(m.user_id)}
                  style={{ ...BTN, padding: '2px 8px', fontSize: 11, borderColor: '#5f1d1d', color: '#f0a0a0' }}
                >✕</button>
              )}
            </div>
          ))}
        </div>

        {/* Neues Mitglied einladen — nur für admin/owner */}
        {kannVerwalten && (
          <div style={{
            display: 'flex', gap: 8, alignItems: 'flex-end',
            paddingTop: 8, borderTop: '1px solid #2a2e35',
          }}>
            <label style={{ display: 'flex', flexDirection: 'column', gap: 4, fontSize: 12, color: '#9aa0a6', flex: 1 }}>
              E-Mail
              <input
                value={email}
                onChange={e => setEmail(e.target.value)}
                placeholder="user@example.com"
                style={{
                  background: '#14161a', color: '#e8eaed', border: '1px solid #2a2e35',
                  borderRadius: 6, padding: 8, fontSize: 13,
                }}
              />
            </label>
            <label style={{ display: 'flex', flexDirection: 'column', gap: 4, fontSize: 12, color: '#9aa0a6' }}>
              Rolle
              <select
                value={rolle}
                onChange={e => setRolle(e.target.value as 'viewer' | 'editor' | 'admin')}
                style={{
                  background: '#14161a', color: '#e8eaed', border: '1px solid #2a2e35',
                  borderRadius: 6, padding: 8, fontSize: 13,
                }}
              >
                <option value="viewer">viewer (nur lesen)</option>
                <option value="editor">editor (bearbeiten)</option>
                <option value="admin">admin (verwalten)</option>
              </select>
            </label>
            <button
              onClick={() => void einladen()}
              disabled={busy || !email.trim()}
              style={{ ...BTN_PRIMAER, opacity: busy || !email.trim() ? 0.6 : 1 }}
            >
              Einladen
            </button>
          </div>
        )}

        <div style={{ display: 'flex', justifyContent: 'flex-end', marginTop: 4 }}>
          <button onClick={schliessen} style={BTN}>Schließen</button>
        </div>
      </div>
    </div>
  )
}

/**
 * Projekt-Dashboard (Start-View): alle Wurzel-Objekte als Karten,
 * Neues Projekt anlegen, Projekt öffnen, Projekt löschen (mit Bestätigungsdialog).
 */
export default function ProjectDashboard({ projekte, oeffnen, erstellt, user, onGeloescht }: Props) {
  const [dialog, setDialog] = useState(false)
  const [mitgliederOffen, setMitgliederOffen] = useState<string | null>(null)
  const [loeschZiel, setLoeschZiel] = useState<BaumNode | null>(null)
  const [loeschenLaeuft, setLoeschenLaeuft] = useState(false)

  // Nur Wurzel-Objekte sind Projekte. 'konzept' (und andere Nicht-Idee-Typen)
  // gehören fachlich in ein Projekt und erscheinen hier nicht als eigene Karte —
  // auch dann nicht, wenn ein solches Objekt versehentlich ohne Parent angelegt
  // wurde (dann wäre es technisch eine Wurzel, aber kein Projekt).
  const projekteSichtbar = useMemo(
    () => projekte.filter(p => p.type === 'idee'),
    [projekte],
  )

  const sortiert = [...projekteSichtbar].sort((a, b) => ((b?.modified) ?? '').localeCompare((a?.modified) ?? ''))

  return (
    <div className="dashboard-container" style={{
      flex: 1, minHeight: 0, overflow: 'auto', padding: '24px 28px 40px',
      fontFamily: 'system-ui, sans-serif',
    }}>
      <div style={{
        display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap',
        marginBottom: 20,
      }}>
        <h1 style={{ fontSize: 22, margin: 0 }}>📁 Projekte</h1>
        <span style={{ fontSize: 13, color: '#9aa0a6' }}>
          {sortiert.length} {sortiert.length === 1 ? 'Projekt' : 'Projekte'}
        </span>
        {sortiert.length > 0 && (
          <button
            onClick={() => setDialog(true)}
            style={{ ...BTN_PRIMAER, marginLeft: 'auto', padding: '8px 16px', fontSize: 13 }}
          >
            ➕ Neues Projekt
          </button>
        )}
      </div>

      {sortiert.length === 0 && (
        <div style={{
          ...KARTE, alignItems: 'center', justifyContent: 'center',
          textAlign: 'center', padding: '56px 24px', gap: 14, maxWidth: 640,
          margin: '0 auto', borderStyle: 'dashed',
        }}>
          <div style={{ fontSize: 40 }}>💡</div>
          <div style={{ fontSize: 16, fontWeight: 600 }}>
            Noch keine Projekte. Erstelle dein erstes!
          </div>
          <div style={{ fontSize: 13, color: '#9aa0a6', maxWidth: 420 }}>
            Ein Projekt ist eine Wurzel-Idee. Von dort aus verfeinerst du per KI zu
            Attributen, Designs, Prozessen, Entscheidungstabellen und Code.
          </div>
          <button
            onClick={() => setDialog(true)}
            style={{ ...BTN_PRIMAER, padding: '10px 22px', fontSize: 14, marginTop: 6 }}
          >
            ➕ Erstes Projekt erstellen
          </button>
        </div>
      )}

      {sortiert.length > 0 && (
        <div className="projekt-grid" style={{
          display: 'grid', gap: 16,
          gridTemplateColumns: 'repeat(auto-fill, minmax(280px, 1fr))',
        }}>
          {sortiert.map(p => {
            const farbe = STATUS_FARBE[p.status] ?? '#888'
            const kinder = zaehleKinder(p)
            return (
              <div
                key={p.id}
                onClick={() => oeffnen(p.id)}
                title="Projekt öffnen"
                style={{ ...KARTE, cursor: 'pointer', borderColor: '#2a2e35' }}
                onMouseEnter={e => { e.currentTarget.style.borderColor = '#4c8bf5' }}
                onMouseLeave={e => { e.currentTarget.style.borderColor = '#2a2e35' }}
              >
                <div style={{ display: 'flex', gap: 8, alignItems: 'flex-start' }}>
                  <span style={{ fontSize: 18 }} title={TYP_HINWEIS[p.type]}>{TYP_ICON[p.type] ?? '💡'}</span>
                  <span style={{ fontWeight: 600, fontSize: 15, flex: 1, wordBreak: 'break-word' }}>
                    {p.title}
                  </span>
                  <span style={{
                    fontSize: 10, color: farbe, border: `1px solid ${farbe}`,
                    borderRadius: 4, padding: '1px 5px', whiteSpace: 'nowrap',
                  }}>{p.status}</span>
                </div>

                <div style={{
                  fontSize: 12.5, color: p.beschreibung ? '#b6bcc6' : '#6b7280',
                  lineHeight: 1.45, minHeight: 38,
                  display: '-webkit-box', WebkitLineClamp: 3, WebkitBoxOrient: 'vertical',
                  overflow: 'hidden',
                }}>
                  {p.beschreibung?.trim() || 'Keine Beschreibung'}
                </div>

                <div style={{ display: 'flex', gap: 12, fontSize: 11, color: '#9aa0a6' }}>
                  <span title="Anzahl aller Kind-Objekte (rekursiv)">🧩 {kinder} Kind-Objekte</span>
                  <span>📅 {alsDatum(p.created)}</span>
                </div>
                <div style={{ fontSize: 10, color: '#5c626b' }}>{p.id}</div>

                <div style={{ display: 'flex', gap: 8, marginTop: 2 }}>
                  <button
                    onClick={e => { e.stopPropagation(); oeffnen(p.id) }}
                    style={BTN}
                  >Öffnen</button>
                  <button
                    onClick={e => { e.stopPropagation(); setMitgliederOffen(p.id) }}
                    title="Mitglieder dieses Projekts verwalten"
                    style={BTN}
                  >👥</button>
                  <button
                    onClick={e => { e.stopPropagation(); setLoeschZiel(p) }}
                    title="Projekt löschen"
                    style={{
                      ...BTN,
                      padding: '6px 8px',
                      borderColor: '#5f1d1d',
                      color: '#f0a0a0',
                    }}
                  >🗑</button>
                </div>
              </div>
            )
          })}
        </div>
      )}

      {dialog && (
        <NeuesProjektDialog
          abbrechen={() => setDialog(false)}
          erstellt={neu => { setDialog(false); erstellt(neu) }}
        />
      )}
      {mitgliederOffen && (
        <MitgliederDialog
          projektId={mitgliederOffen}
          user={user}
          schliessen={() => setMitgliederOffen(null)}
        />
      )}
      {loeschZiel && (
        <div
          onClick={() => { if (!loeschenLaeuft) setLoeschZiel(null) }}
          style={{
            position: 'fixed', inset: 0, zIndex: 1003,
            background: 'rgba(0,0,0,0.5)',
            display: 'flex', alignItems: 'center', justifyContent: 'center',
            fontFamily: 'system-ui, sans-serif',
          }}
        >
          <div
            onClick={e => e.stopPropagation()}
            style={{
              background: '#1e2128', border: '1px solid #ef4444',
              borderRadius: 10, padding: '20px 22px', maxWidth: 380, width: '90%',
              boxShadow: '0 8px 32px rgba(0,0,0,0.6)',
            }}
          >
            <div style={{ fontSize: 15, fontWeight: 700, color: '#e8eaed', marginBottom: 8 }}>
              Projekt „{loeschZiel.title}" wirklich löschen?
            </div>
            <div style={{ fontSize: 12, color: '#9aa0a6', lineHeight: 1.5, marginBottom: 16 }}>
              Das Projekt wird mit allen Kind-Objekten entfernt (Soft-Delete) und
              verschwindet aus der Projektliste. Beziehungen werden mitgelöscht.
            </div>
            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8 }}>
              <button
                type="button"
                disabled={loeschenLaeuft}
                onClick={() => setLoeschZiel(null)}
                style={{
                  fontSize: 12, padding: '6px 14px', cursor: 'pointer',
                  color: '#e8eaed', background: '#23262c',
                  border: '1px solid #3d5175', borderRadius: 6,
                }}
              >
                Abbrechen
              </button>
              <button
                type="button"
                disabled={loeschenLaeuft}
                onClick={async () => {
                  setLoeschenLaeuft(true)
                  try {
                    await api.loeschen(loeschZiel.id)
                    setLoeschZiel(null)
                    onGeloescht?.(loeschZiel.id)
                  } catch (e) {
                    alert(e instanceof Error ? e.message : String(e))
                  } finally {
                    setLoeschenLaeuft(false)
                  }
                }}
                style={{
                  fontSize: 12, padding: '6px 14px',
                  cursor: loeschenLaeuft ? 'wait' : 'pointer',
                  color: '#fff', background: '#b91c1c',
                  border: '1px solid #ef4444', borderRadius: 6, fontWeight: 700,
                  opacity: loeschenLaeuft ? 0.6 : 1,
                }}
              >
                {loeschenLaeuft ? 'Lösche…' : 'Löschen'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
