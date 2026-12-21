// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

/**
 * AI-Studio Baumansicht (v010 §2.6) — Datei-Explorer-Stil mit lokalem
 * Baumfilter (analog Landscape Explorer, aber als DOM-Liste statt Canvas).
 *
 *   - Toggle Liste ↔ Baum (App.tsx schaltet zwischen ProjectDashboard und
 *     dieser Komponente; localStorage 'ai-studio-view-mode').
 *   - Kollabierbare Knoten: Typ-Icon, Titel, Status-Badge, Aktions-Buttons.
 *   - Lokaler Suchfilter: Match auf Titel + Beschreibung, Treffer normal,
 *     Nicht-Treffer gedimmt (opacity 0.25), Vorfahren von Treffern sichtbar
 *     + aufgeklappt (Kontextpfad) — exakt wie LandscapeExplorer.tsx.
 *   - Performance: KINDER_SICHTBAR_MAX (lazy cap), nur sichtbare Knoten
 *     werden gerendert.
 *   - Mobile: Touch-Targets ≥ 36px, Zeilenhöhe 44px, Einzug 12px/Ebene.
 */
import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  api, authHeader, STATUS_FARBE, TYP_ICON, TYP_LABEL,
  type AuthUser, type BaumNode, type ProjektMitglied,
} from './api'

interface Props {
  /** Alle Wurzel-Objekte (Projekte) mit Kindern — aus GET /api/baum. */
  projekte: BaumNode[]
  /** Projekt öffnen (App.tsx: projektOeffnen). */
  oeffnen: (id: string) => void
  /** Eingeloggter User (§19.3: Mitglieder-Button nur für owner/admin). */
  user: AuthUser | null
  /** Nach Löschen eines Projekts (App lädt Baum neu). */
  onGeloescht?: (nodeId: string) => void
  /** Mobile: größere Zeilen und Touch-Targets. */
  mobile?: boolean
}

/** Performance-Cap: max. Kinder pro aufgeklapptem Knoten (wie Landscape). */
const KINDER_SICHTBAR_MAX = 50

const BTN: React.CSSProperties = {
  background: '#2a3b52', color: '#e8eaed', border: '1px solid #3d5175',
  borderRadius: 6, padding: '6px 12px', fontSize: 12, cursor: 'pointer',
}

/** Findet die Wurzel-ID (Projekt) für einen Knoten — wird gebraucht wenn
 *  "Öffnen" auf einem Kind-Knoten geklickt wird (öffnet das Eltern-Projekt). */
function findeWurzelId(node: BaumNode, wurzeln: BaumNode[]): string {
  // Wurzel-Knoten sind direkte Kinder von baum.wurzeln
  for (const w of wurzeln) {
    if (w.id === node.id) return w.id
    const inSubtree = (k: BaumNode): boolean => {
      if (k.id === node.id) return true
      return (k.children ?? []).some(inSubtree)
    }
    if (inSubtree(w)) return w.id
  }
  return node.id
}

/** Mitglieder-Dialog (wiederverwendet aus ProjectDashboard — gleiche Logik). */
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
        <div style={{ fontSize: 12, color: '#9aa0a6' }}>Projekt: {projektId}</div>
        {fehler && <div style={{ color: '#f87171', fontSize: 12 }}>Fehler: {fehler}</div>}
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
              }}>{m.owner ? 'Owner' : m.rolle}</span>
              {kannVerwalten && !m.owner && (
                <button
                  onClick={() => void entfernen(m.user_id)}
                  style={{ ...BTN, padding: '2px 8px', fontSize: 11, borderColor: '#5f1d1d', color: '#f0a0a0' }}
                >✕</button>
              )}
            </div>
          ))}
        </div>
        {kannVerwalten && (
          <div style={{ display: 'flex', gap: 8, alignItems: 'flex-end', paddingTop: 8, borderTop: '1px solid #2a2e35' }}>
            <label style={{ display: 'flex', flexDirection: 'column', gap: 4, fontSize: 12, color: '#9aa0a6', flex: 1 }}>
              E-Mail
              <input
                value={email}
                onChange={e => setEmail(e.target.value)}
                placeholder="user@example.com"
                style={{ background: '#14161a', color: '#e8eaed', border: '1px solid #2a2e35', borderRadius: 6, padding: 8, fontSize: 13 }}
              />
            </label>
            <label style={{ display: 'flex', flexDirection: 'column', gap: 4, fontSize: 12, color: '#9aa0a6' }}>
              Rolle
              <select
                value={rolle}
                onChange={e => setRolle(e.target.value as 'viewer' | 'editor' | 'admin')}
                style={{ background: '#14161a', color: '#e8eaed', border: '1px solid #2a2e35', borderRadius: 6, padding: 8, fontSize: 13 }}
              >
                <option value="viewer">viewer (nur lesen)</option>
                <option value="editor">editor (bearbeiten)</option>
                <option value="admin">admin (verwalten)</option>
              </select>
            </label>
            <button
              onClick={() => void einladen()}
              disabled={busy || !email.trim()}
              style={{ ...BTN, background: '#4c8bf5', borderColor: '#4c8bf5', color: '#0e1116', fontWeight: 700, opacity: busy || !email.trim() ? 0.6 : 1 }}
            >Einladen</button>
          </div>
        )}
        <div style={{ display: 'flex', justifyContent: 'flex-end', marginTop: 4 }}>
          <button onClick={schliessen} style={BTN}>Schließen</button>
        </div>
      </div>
    </div>
  )
}

/** Lösch-Bestätigungs-Dialog für Wurzel-Objekte (Projekte). */
function LoeschDialog({ ziel, abbrechen, bestätigt }: {
  ziel: BaumNode
  abbrechen: () => void
  bestätigt: () => void
}) {
  const [busy, setBusy] = useState(false)
  return (
    <div
      onClick={() => { if (!busy) abbrechen() }}
      style={{
        position: 'fixed', inset: 0, zIndex: 1003, background: 'rgba(0,0,0,0.5)',
        display: 'flex', alignItems: 'center', justifyContent: 'center',
        fontFamily: 'system-ui, sans-serif',
      }}
    >
      <div
        onClick={e => e.stopPropagation()}
        style={{
          background: '#1e2128', border: '1px solid #ef4444', borderRadius: 10,
          padding: '20px 22px', maxWidth: 380, width: '90%',
          boxShadow: '0 8px 32px rgba(0,0,0,0.6)',
        }}
      >
        <div style={{ fontSize: 15, fontWeight: 700, color: '#e8eaed', marginBottom: 8 }}>
          Projekt „{ziel.title}" wirklich löschen?
        </div>
        <div style={{ fontSize: 12, color: '#9aa0a6', lineHeight: 1.5, marginBottom: 16 }}>
          Das Projekt wird mit allen Kind-Objekten entfernt (Soft-Delete) und
          verschwindet aus der Projektliste. Beziehungen werden mitgelöscht.
        </div>
        <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8 }}>
          <button type="button" disabled={busy} onClick={abbrechen}
            style={{ fontSize: 12, padding: '6px 14px', cursor: 'pointer', color: '#e8eaed', background: '#23262c', border: '1px solid #3d5175', borderRadius: 6 }}>
            Abbrechen
          </button>
          <button type="button" disabled={busy}
            onClick={async () => { setBusy(true); bestätigt() }}
            style={{
              fontSize: 12, padding: '6px 14px', cursor: busy ? 'wait' : 'pointer',
              color: '#fff', background: '#b91c1c', border: '1px solid #ef4444',
              borderRadius: 6, fontWeight: 700, opacity: busy ? 0.6 : 1,
            }}>
            {busy ? 'Lösche…' : 'Löschen'}
          </button>
        </div>
      </div>
    </div>
  )
}

/**
 * AI-Studio Baumansicht — Datei-Explorer mit lokalem Baumfilter.
 */
export default function AiStudioBaum({ projekte, oeffnen, user, onGeloescht, mobile = false }: Props) {
  const [aufgeklappt, setAufgeklappt] = useState<Set<string>>(new Set())
  const [suche, setSuche] = useState('')
  const [mitgliederOffen, setMitgliederOffen] = useState<string | null>(null)
  const [loeschZiel, setLoeschZiel] = useState<BaumNode | null>(null)

  // Nur Wurzel-Objekte sind Projekte (wie ProjectDashboard).
  const projekteSichtbar = useMemo(
    () => projekte.filter(p => p.type === 'idee'),
    [projekte],
  )

  // ---- Suchfilter (analog LandscapeExplorer.tsx suchFilter-Memo) ----
  // Match auf Titel + Beschreibung; Vorfahren von Treffern werden
  // aufgeklappt (Kontextpfad), Nicht-Treffer gedimmt.
  const suchFilter = useMemo(() => {
    const q = suche.trim().toLowerCase()
    if (!q) return { matches: null as Set<string> | null, ancestors: new Set<string>() }
    const matches = new Set<string>()
    const ancestors = new Set<string>()
    const walk = (k: BaumNode, pfad: string[]): boolean => {
      const titel = (k.title ?? '').toLowerCase()
      const beschr = (k.beschreibung ?? '').toLowerCase()
      const selbst = titel.includes(q) || beschr.includes(q)
      let kindTreffer = false
      for (const c of (k.children ?? [])) {
        if (walk(c, [...pfad, k.id])) kindTreffer = true
      }
      if (selbst || kindTreffer) {
        matches.add(k.id)
        pfad.forEach(id => ancestors.add(id))
        return true
      }
      return false
    }
    projekteSichtbar.forEach(w => walk(w, []))
    return { matches, ancestors }
  }, [suche, projekteSichtbar])

  // Effektiv aufgeklappt: manuelle Aufklapp-States ∪ Vorfahren der Treffer.
  const effAufgeklappt = useMemo(() => {
    if (!suchFilter.matches) return aufgeklappt
    const kombiniert = new Set(aufgeklappt)
    suchFilter.ancestors.forEach(id => kombiniert.add(id))
    return kombiniert
  }, [aufgeklappt, suchFilter])

  const toggle = useCallback((id: string) => {
    setAufgeklappt(prev => {
      const neu = new Set(prev)
      if (neu.has(id)) neu.delete(id)
      else neu.add(id)
      return neu
    })
  }, [])

  // Initial: alle Wurzeln aufgeklappt (ersten Ebene sichtbar).
  useEffect(() => {
    setAufgeklappt(new Set(projekteSichtbar.map(p => p.id)))
  }, [projekteSichtbar])

  const allesAufklappen = () => {
    const neu = new Set<string>()
    const walk = (k: BaumNode) => {
      if ((k.children ?? []).length > 0) neu.add(k.id)
      ;(k.children ?? []).forEach(walk)
    }
    projekteSichtbar.forEach(walk)
    setAufgeklappt(neu)
  }

  const allesZuklappen = () => {
    setAufgeklappt(new Set())
  }

  // Knoten zählen (gesamt, für Performance-Hinweis).
  const gesamt = useMemo(() => {
    let n = 0
    const walk = (k: BaumNode) => { n++; (k.children ?? []).forEach(walk) }
    projekteSichtbar.forEach(walk)
    return n
  }, [projekteSichtbar])

  // ---- Baum-Zeile rendern ----
  const zeile = (n: BaumNode, tiefe: number, istWurzel: boolean): React.ReactNode => {
    const offen = effAufgeklappt.has(n.id)
    const kinder = n.children ?? []
    const hatKinder = kinder.length > 0
    const farbe = STATUS_FARBE[n.status as keyof typeof STATUS_FARBE] ?? '#888'
    const gedimmt = suchFilter.matches !== null && !suchFilter.matches.has(n.id)
    const knopfGroesse = mobile ? 36 : 20
    const einzug = mobile ? 12 : 14

    // Kinder gecappt (KINDER_SICHTBAR_MAX) wenn kein aktiver Filter.
    const sichtbareKinder = suchFilter.matches
      ? kinder
      : kinder.slice(0, KINDER_SICHTBAR_MAX)
    const gekuerzt = !suchFilter.matches && kinder.length > KINDER_SICHTBAR_MAX

    return (
      <div key={n.id}>
        <div
          data-testid={`ai-studio-baum-node-${n.id}`}
          className="baum-zeile"
          onClick={() => istWurzel && oeffnen(n.id)}
          style={{
            display: 'flex', alignItems: 'center', gap: 4,
            padding: mobile ? '8px 4px' : '3px 4px',
            paddingLeft: 4 + tiefe * einzug,
            minHeight: mobile ? 44 : undefined,
            borderRadius: 4,
            cursor: istWurzel ? 'pointer' : 'default',
            fontSize: mobile ? 15 : 13,
            background: 'transparent',
            opacity: gedimmt ? 0.25 : 1,
          }}
          onMouseEnter={e => { e.currentTarget.style.background = gedimmt ? 'transparent' : '#23262c' }}
          onMouseLeave={e => { e.currentTarget.style.background = 'transparent' }}
        >
          {/* Aufklapp-Pfeil */}
          <span
            onClick={e => { e.stopPropagation(); if (hatKinder) toggle(n.id) }}
            style={{
              width: mobile ? 28 : 16, textAlign: 'center',
              cursor: hatKinder ? 'pointer' : 'default',
              opacity: hatKinder ? 1 : 0.25,
            }}
          >
            {hatKinder ? (offen ? '▼' : '▶') : '·'}
          </span>
          {/* Typ-Icon */}
          <span title={TYP_LABEL[n.type] ?? n.type}>{TYP_ICON[n.type] ?? '💡'}</span>
          {/* Titel */}
          <span
            style={{ flex: 1, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}
            title={n.title}
          >
            {n.title}
          </span>
          {/* Status-Badge */}
          <span style={{
            fontSize: 10, color: farbe, border: `1px solid ${farbe}`,
            borderRadius: 4, padding: '1px 5px', whiteSpace: 'nowrap', flexShrink: 0,
          }}>{n.status}</span>
          {/* Kinder-Anzahl */}
          {hatKinder && (
            <span style={{ color: '#6b7280', fontSize: 10, flexShrink: 0 }}>
              {kinder.length}
            </span>
          )}
          {/* Aktionen */}
          <button
            type="button"
            data-testid={`ai-studio-baum-open-${n.id}`}
            title={istWurzel ? 'Projekt öffnen' : 'Projekt öffnen (Eltern-Projekt)'}
            onClick={e => { e.stopPropagation(); oeffnen(findeWurzelId(n, projekteSichtbar)) }
            }
            style={{
              border: 'none', background: 'transparent', color: '#4c8bf5',
              cursor: 'pointer', fontSize: mobile ? 14 : 13, padding: '2px 4px',
              flexShrink: 0, lineHeight: 1, width: knopfGroesse, height: knopfGroesse,
              display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
            }}
          >↗</button>
          {/* Mitglieder + Löschen nur auf Wurzel-Objekten (Projekten) */}
          {istWurzel && (
            <>
              <button
                type="button"
                title="Mitglieder dieses Projekts verwalten"
                onClick={e => { e.stopPropagation(); setMitgliederOffen(n.id) }}
                style={{
                  border: 'none', background: 'transparent', color: '#9aa0a6',
                  cursor: 'pointer', fontSize: mobile ? 14 : 13, padding: '2px 4px',
                  flexShrink: 0, lineHeight: 1, width: knopfGroesse, height: knopfGroesse,
                  display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
                }}
              >👥</button>
              <button
                type="button"
                title="Projekt löschen"
                onClick={e => { e.stopPropagation(); setLoeschZiel(n) }}
                style={{
                  border: 'none', background: 'transparent', color: '#f0a0a0',
                  cursor: 'pointer', fontSize: mobile ? 14 : 13, padding: '2px 4px',
                  flexShrink: 0, lineHeight: 1, width: knopfGroesse, height: knopfGroesse,
                  display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
                }}
              >🗑</button>
            </>
          )}
        </div>
        {/* Kinder (nur wenn aufgeklappt — lazy rendering) */}
        {offen && hatKinder && (
          <>
            {sichtbareKinder.map(k => zeile(k, tiefe + 1, false))}
            {gekuerzt && (
              <div style={{
                paddingLeft: 4 + (tiefe + 1) * einzug,
                fontSize: 11, color: '#f59e0b', padding: '2px 4px',
              }}>
                ⚡ {kinder.length - KINDER_SICHTBAR_MAX} weitere Kinder — filtern für gezielte Treffer
              </div>
            )}
          </>
        )}
      </div>
    )
  }

  return (
    <div
      data-testid="ai-studio-baum"
      className="dashboard-container"
      style={{
        flex: 1, minHeight: 0, overflow: 'auto', padding: '16px 20px 40px',
        fontFamily: 'system-ui, sans-serif',
      }}
    >
      {/* Header: Titel + Stats + Filter + Expand/Collapse */}
      <div style={{
        display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap',
        marginBottom: 16,
      }}>
        <h1 style={{ fontSize: 22, margin: 0 }}>🌳 Baum</h1>
        <span style={{ fontSize: 13, color: '#9aa0a6' }}>
          {projekteSichtbar.length} {projekteSichtbar.length === 1 ? 'Projekt' : 'Projekte'} · {gesamt} Objekte
        </span>
        <input
          data-testid="ai-studio-baum-filter"
          type="search"
          placeholder="🔍 Baum filtern (lokal)"
          title="Lokales Filter: highlightet Treffer im Baum — Global Search in der Topnav ist die generelle Suche"
          value={suche}
          onChange={e => setSuche(e.target.value)}
          style={{
            background: '#1b1e25', color: '#e8eaed', border: '1px solid #3d5175',
            borderRadius: 6, padding: '6px 10px', fontSize: 12.5,
            minWidth: 180, outline: 'none', flex: mobile ? '1 1 100%' : '0 0 auto',
          }}
        />
        <button
          type="button"
          data-testid="ai-studio-baum-alles-aufklappen"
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
          data-testid="ai-studio-baum-alles-zuklappen"
          onClick={allesZuklappen}
          title="Alles zuklappen"
          style={{
            background: '#2a3b52', color: '#e8eaed', border: '1px solid #3d5175',
            borderRadius: 6, padding: '6px 10px', fontSize: 12, cursor: 'pointer',
            whiteSpace: 'nowrap',
          }}
        >－ Zuklappen</button>
      </div>

      {/* Baum */}
      {projekteSichtbar.length === 0 ? (
        <div style={{
          background: '#1e2128', border: '1px solid #2a2e35', borderRadius: 10,
          padding: '56px 24px', textAlign: 'center', maxWidth: 640, margin: '0 auto',
          borderStyle: 'dashed',
        }}>
          <div style={{ fontSize: 40 }}>💡</div>
          <div style={{ fontSize: 16, fontWeight: 600, marginTop: 8 }}>
            Noch keine Projekte.
          </div>
          <div style={{ fontSize: 13, color: '#9aa0a6', maxWidth: 420, margin: '8px auto 0' }}>
            Wechsle zur Listen-Ansicht (☰) um ein neues Projekt zu erstellen.
          </div>
        </div>
      ) : (
        <div style={{
          background: '#1b1e25', border: '1px solid #2a2e35', borderRadius: 8,
          padding: mobile ? '8px 4px' : '6px 8px',
        }}>
          {projekteSichtbar.map(w => zeile(w, 0, true))}
        </div>
      )}

      {/* Dialoge */}
      {mitgliederOffen && (
        <MitgliederDialog
          projektId={mitgliederOffen}
          user={user}
          schliessen={() => setMitgliederOffen(null)}
        />
      )}
      {loeschZiel && (
        <LoeschDialog
          ziel={loeschZiel}
          abbrechen={() => setLoeschZiel(null)}
          bestätigt={async () => {
            try {
              await api.loeschen(loeschZiel.id)
              setLoeschZiel(null)
              onGeloescht?.(loeschZiel.id)
            } catch (e) {
              alert(e instanceof Error ? e.message : String(e))
            }
          }}
        />
      )}
    </div>
  )
}
