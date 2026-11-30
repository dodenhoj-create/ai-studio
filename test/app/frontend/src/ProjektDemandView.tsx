// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

/**
 * ProjektDemandView (IPD-Projektdemand, Migration 0022, Konzept
 * ipd_projektdemand_workflow.md v1.4) — Route #/projekte.
 *
 * - Projekt-Liste: alle IPD-Projekte im Workspace mit Status-Badge
 *   (geplant/in_bearbeitung/umgesetzt = computed; pausiert/canceled = Override)
 * - Projekt-Details: alle Felder + Governance-/Pipeline-Kinder + Fortschritt
 * - Neues Projekt: Dialog (titel, beschreibung, prioritaet, dsgvo/ai-Relevanz,
 *   impact_anwendungen, neue_anwendung) — Governance-Kinder werden automatisch
 *   im Backend erzeugt
 * - Pausieren/Resume/Cancel: nur sichtbar fuer den Projektleiter
 *
 * Deutsch: UI-Texte, Englisch: Code.
 */
import { useCallback, useEffect, useState, type CSSProperties, type ReactNode } from 'react'
import {
  api,
  PROJEKT_STATUS_META,
  PROJEKT_PRIO_META,
  type Projekt,
  type ProjektDetails,
  type ProjektKind,
  type ProjektStatus,
} from './api'

interface AppAuszug {
  id: string
  name: string
}

function statusBadge(status: ProjektStatus | string | undefined) {
  const meta = PROJEKT_STATUS_META[status as ProjektStatus]
    ?? { label: String(status ?? '—'), farbe: '#8a8f98', icon: '•' }
  return (
    <span
      data-testid="ipd-status-badge"
      style={{
        display: 'inline-flex', alignItems: 'center', gap: 4,
        padding: '2px 10px', borderRadius: 999,
        background: `${meta.farbe}22`, color: meta.farbe,
        border: `1px solid ${meta.farbe}55`,
        fontSize: 11.5, fontWeight: 600, whiteSpace: 'nowrap',
      }}
    >
      {meta.icon} {meta.label}
    </span>
  )
}

function kindFarbe(status: string): string {
  if (status === 'COMPLETED' || status === 'APPROVED') return '#22c55e'
  if (status === 'IN_PROGRESS' || status === 'IN_REVIEW') return '#fbbf24'
  if (status === 'READY') return '#3b82f6'
  if (status === 'CANCELLED' || status === 'BLOCKED') return '#ef4444'
  return '#8a8f98'
}

export default function ProjektDemandView({ workspaceId, benutzerId }: {
  workspaceId: string
  benutzerId: string
}) {
  const [projekte, setProjekte] = useState<Projekt[]>([])
  const [details, setDetails] = useState<ProjektDetails | null>(null)
  const [anwendungen, setAnwendungen] = useState<AppAuszug[]>([])
  const [dialogOffen, setDialogOffen] = useState(false)
  const [fehler, setFehler] = useState('')
  const [hinweis, setHinweis] = useState('')
  const [busy, setBusy] = useState(false)
  const [ladebalken, setLadebalken] = useState(true)

  // Neues-Projekt-Formular
  const [tForm, setTForm] = useState('')
  const [bForm, setBForm] = useState('')
  const [prioForm, setPrioForm] = useState('medium')
  const [dsgvoForm, setDsgvoForm] = useState(false)
  const [aiForm, setAiForm] = useState(false)
  const [neueAppForm, setNeueAppForm] = useState(false)
  const [impactForm, setImpactForm] = useState<string[]>([])
  const [wunschForm, setWunschForm] = useState('')

  const laden = useCallback(async () => {
    setLadebalken(true)
    try {
      const liste = await api.projekte(workspaceId)
      setProjekte(liste)
      try {
        const inv = await api.eamInventory(workspaceId, { type: 'Application', limit: 200 })
        setAnwendungen(inv.items.map(i => ({ id: i.id, name: i.name })))
      } catch {/* Anwendungsliste optional */}
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
    } finally {
      setLadebalken(false)
    }
  }, [workspaceId])

  useEffect(() => { void laden() }, [laden])

  const detailsLaden = useCallback(async (id: string) => {
    setFehler('')
    try {
      const d = await api.projektDetails(id, workspaceId)
      setDetails(d)
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
    }
  }, [workspaceId])

  const projektErstellen = async () => {
    if (!tForm.trim()) return
    setBusy(true)
    setFehler('')
    try {
      const neu = await api.projektErstellen({
        workspace_id: workspaceId,
        titel: tForm.trim(),
        beschreibung: bForm.trim(),
        prioritaet: prioForm,
        dsgvo_relevant: dsgvoForm,
        ai_relevant: aiForm,
        impact_anwendungen: impactForm,
        neue_anwendung: neueAppForm,
        wunschdatum_umsetzung: wunschForm || undefined,
      })
      setDialogOffen(false)
      setHinweis(`Projekt ${neu.ipd_id ?? ''} erstellt — Governance-Kind-Tasks automatisch angelegt.`)
      setTForm(''); setBForm(''); setPrioForm('medium'); setDsgvoForm(false)
      setAiForm(false); setNeueAppForm(false); setImpactForm([]); setWunschForm('')
      await laden()
      void detailsLaden(neu.id)
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }

  const overrideAusfuehren = async (
    aktion: 'pausieren' | 'cancel' | 'resume', id: string) => {
    setBusy(true)
    setFehler(''); setHinweis('')
    try {
      if (aktion === 'pausieren') {
        const r = await api.projektPausieren(id, workspaceId)
        setHinweis('Projekt pausiert — ' + Object.keys(r.kinder_eingefroren ?? {}).length + ' offene Kinder eingefroren.')
      } else if (aktion === 'cancel') {
        const r = await api.projektCancel(id, workspaceId)
        setHinweis('Projekt gecancelt — ' + Object.keys(r.kinder_canceled ?? {}).length + ' offene Kinder gecancelt.')
      } else {
        await api.projektResume(id, workspaceId)
        setHinweis('Projekt fortgesetzt — Status wieder bottom-up computed.')
      }
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
      void detailsLaden(id)
    }
  }

  const istLeiter = (p: Projekt | ProjektDetails) =>
    !!benutzerId && p.projektleiter === benutzerId

  const kannOverride = (p: Projekt | ProjektDetails) =>
    istLeiter(p) && (p.status === 'geplant' || p.status === 'in_bearbeitung'
      || p.status === 'umgesetzt' || p.status === 'pausiert')

  // ------------------------------------------------------------------
  // Governance-Gates (B4-Fix): Gates im UI sichtbar und schließbar.
  // Ein Gate ist "geschlossen" bei Kanban-Status COMPLETED (Standard) bzw.
  // APPROVED (Board). Schließen dürfen nur der Projektleiter/Owner — der
  // Button ruft ein echtes Kanban-Task-Update auf (PATCH /api/eam/kanban/
  // tasks/{id}); der Projekt-Status wird im Backend bottom-up nachgezogen.
  const gateGeschlossen = (k: ProjektKind) =>
    k.status === 'COMPLETED' || k.status === 'APPROVED'

  const gateSchliessen = async (k: ProjektKind, projekt_id: string) => {
    setBusy(true)
    setFehler(''); setHinweis('')
    try {
      const status = k.schluessel === 'board' ? 'APPROVED' : 'COMPLETED'
      await api.eamKanbanTaskUpdate(k.id, { status })
      setHinweis(`✅ Gate „${k.titel}“ geschlossen (${status}) — Projekt-Status wird neu berechnet.`)
    } catch (e) {
      setFehler(`Gate „${k.titel}“ konnte nicht geschlossen werden: ${
        e instanceof Error ? e.message : String(e)}`)
    } finally {
      setBusy(false)
      void detailsLaden(projekt_id)
    }
  }

  const kindZeile = (k: ProjektKind, darfSchliessen: boolean, projekt_id: string) => (
    <div key={k.id} data-testid="ipd-kind-zeile" style={{
      display: 'flex', alignItems: 'center', gap: 10,
      padding: '7px 10px', borderBottom: '1px solid #23262c', fontSize: 12.5,
    }}>
      <span style={{ color: '#6b7280', fontSize: 10.5, width: 90, flexShrink: 0 }}>
        {k.kategorie === 'governance' ? 'GOVERNANCE' : 'PIPELINE'}
      </span>
      <span style={{ color: kindFarbe(k.status), fontWeight: 700, width: 90, flexShrink: 0, fontSize: 11 }}>
        {k.status}
      </span>
      <span style={{ color: '#e8eaed', flex: 1, minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis' }}>
        {k.titel}
      </span>
      {k.kategorie === 'governance' && (
        <span data-testid="ipd-gate-status" style={{
          fontSize: 10.5, padding: '1px 9px', borderRadius: 999, whiteSpace: 'nowrap',
          color: gateGeschlossen(k) ? '#4ade80' : '#fbbf24',
          background: gateGeschlossen(k) ? '#1f2b22' : '#32260d',
          border: `1px solid ${gateGeschlossen(k) ? '#22c55e' : '#b45309'}`,
        }}>
          {gateGeschlossen(k) ? '🔒 geschlossen' : '🔓 offen'}
        </span>
      )}
      {k.kategorie === 'governance' && !gateGeschlossen(k) && k.status !== 'CANCELLED' && darfSchliessen && (
        <button
          type="button"
          data-testid="ipd-gate-btn"
          disabled={busy || !!k.eingefroren}
          title={k.eingefroren
            ? 'Projekt pausiert — Kinder sind eingefroren, erst fortsetzen'
            : 'Governance-Gate schließen (Kanban-Status COMPLETED/APPROVED setzen)'}
          onClick={() => void gateSchliessen(k, projekt_id)}
          style={{
            background: '#1f2b22', border: '1px solid #22c55e', color: '#4ade80',
            borderRadius: 6, padding: '3px 10px', fontSize: 11.5,
            cursor: busy || k.eingefroren ? 'wait' : 'pointer', fontWeight: 600,
            whiteSpace: 'nowrap', opacity: busy || k.eingefroren ? 0.5 : 1,
          }}
        >✅ Gate schließen</button>
      )}
      {k.eingefroren && (
        <span style={{ color: '#f97316', fontSize: 10.5 }}>❄️ eingefroren ({k.eingefroren})</span>
      )}
    </div>
  )

  return (
    <div data-testid="ipd-projekte-view" style={{
      display: 'flex', flexDirection: 'column', width: '100%', height: '100%',
      padding: '18px 28px', gap: 14, fontFamily: 'system-ui, sans-serif',
      boxSizing: 'border-box', maxWidth: 1280, margin: '0 auto',
    }}>
      {/* Kopf */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
        <span style={{ fontSize: 19, fontWeight: 700 }}>🏗️ IPD-Projekte</span>
        <span style={{ fontSize: 12.5, color: '#6b7280' }}>
          IT-Projektdemand: von der Anforderung zur Anwendung (Governance → Pipeline)
        </span>
        <button
          type="button"
          data-testid="ipd-projekt-neu"
          onClick={() => setDialogOffen(true)}
          style={{
            marginLeft: 'auto', background: '#2a3b52', color: '#e8eaed',
            border: '1px solid #3d5175', borderRadius: 6,
            padding: '8px 16px', fontSize: 12.5, cursor: 'pointer',
            fontWeight: 600, whiteSpace: 'nowrap',
          }}
        >
          ＋ Neues Projekt
        </button>
      </div>

      {fehler && (
        <div data-testid="ipd-fehler" style={{
          background: '#3b1f22', border: '1px solid #ef4444', color: '#f87171',
          borderRadius: 8, padding: '10px 14px', fontSize: 12.5,
        }}>{fehler}</div>
      )}
      {hinweis && !fehler && (
        <div data-testid="ipd-hinweis" style={{
          background: '#1f2b22', border: '1px solid #22c55e', color: '#4ade80',
          borderRadius: 8, padding: '10px 14px', fontSize: 12.5,
        }}>{hinweis}</div>
      )}

      {/* Detail-Ansicht */}
      {details && (
        <div data-testid="ipd-projekt-detail" style={{
          background: '#1b1e25', border: '1px solid #2a2e35', borderRadius: 10,
          padding: 16, display: 'flex', flexDirection: 'column', gap: 12,
        }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
            <button
              type="button" data-testid="ipd-detail-zurueck"
              onClick={() => setDetails(null)}
              style={{
                background: 'transparent', border: '1px solid #3d5175',
                color: '#9aa0a6', borderRadius: 6, padding: '5px 12px',
                fontSize: 12, cursor: 'pointer',
              }}
            >← Zurück zur Liste</button>
            <span style={{ fontSize: 16, fontWeight: 700 }}>
              {details.ipd_id ?? 'IPD'} — {details.titel}
            </span>
            {statusBadge(details.status)}
            {!details.status_mode && null}
          </div>

          {/* Fortschritt */}
          <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
            <div style={{ flex: 1, height: 8, background: '#23262c', borderRadius: 999, overflow: 'hidden' }}>
              <div style={{
                width: `${details.fortschritt}%`, height: '100%',
                background: 'linear-gradient(90deg,#3b82f6,#22c55e)',
              }} />
            </div>
            <span style={{ fontSize: 12, color: '#9aa0a6', whiteSpace: 'nowrap' }}>
              {details.fortschritt}% · {details.kinder_status?.kinder_gesamt ?? details.governance_kinder.length} Kinder
              · status_mode: {details.status_mode}
            </span>
          </div>

          {/* Feldgrid */}
          <div style={{
            display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(220px,1fr))',
            gap: '10px 16px', fontSize: 12.5,
          }}>
            <Feld label="Priorität">
              <span style={{ color: PROJEKT_PRIO_META[details.prioritaet]?.farbe ?? '#e8eaed', fontWeight: 600 }}>
                {PROJEKT_PRIO_META[details.prioritaet]?.label ?? details.prioritaet}
              </span>
            </Feld>
            <Feld label="Projektleiter">
              {istLeiter(details) ? 'Ich' : (details.projektleiter ? details.projektleiter.slice(0, 8) + '…' : '—')}
            </Feld>
            <Feld label="Eingerichtet">{(details.datum_einrichtung ?? '').slice(0, 10) || '—'}</Feld>
            <Feld label="Wunschdatum">{details.wunschdatum_umsetzung || '—'}</Feld>
            <Feld label="DSGVO relevant">{details.dsgvo_relevant ? '✅ Ja' : 'Nein'}</Feld>
            <Feld label="AI relevant">
              {details.ai_relevant ? '✅ Ja' : 'Nein'}
              {details.ai_act_risikoklasse ? ` (${details.ai_act_risikoklasse})` : ''}
            </Feld>
            <Feld label="Neue Anwendung">{details.neue_anwendung ? '✅ Ja' : 'Nein'}</Feld>
            <Feld label="Datum Umsetzung">{(details.datum_umsetzung ?? '').slice(0, 10) || '—'}</Feld>
            <Feld label="Kosten/Ergebnis">{details.kostenschaetzung || '—'}</Feld>
          </div>

          <div style={{ fontSize: 12.5, color: '#9aa0a6' }}>{details.beschreibung}</div>

          {/* Impact-Anwendungen (1:N → Pipeline-Container) */}
          {(details.impact_anwendungen_details?.length ?? 0) > 0 && (
            <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center' }}>
              <span style={{ fontSize: 11, color: '#6b7280', textTransform: 'uppercase' }}>Impact:</span>
              {details.impact_anwendungen_details.map(a => (
                <span key={a.id} style={{
                  background: '#23262c', border: '1px solid #2a2e35', borderRadius: 6,
                  padding: '3px 9px', fontSize: 11.5, color: '#9cc1f7',
                }}>{a.name ?? a.id.slice(0, 8) + '…'}</span>
              ))}
            </div>
          )}

          {/* Kinder (Parent-Child-Kanban) */}
          <div style={{ background: '#14161a', border: '1px solid #23262c', borderRadius: 8, overflow: 'hidden' }}>
            <div style={{ padding: '8px 10px', fontSize: 11, color: '#6b7280', textTransform: 'uppercase' }}>
              Governance- &amp; Pipeline-Kinder (Kanban)
            </div>
            {details.governance_kinder.map(k => kindZeile(k, istLeiter(details), details.id))}
            {details.pipeline_kinder.map(k => kindZeile(k, false, details.id))}
            {(details.governance_kinder.length + details.pipeline_kinder.length) === 0 && (
              <div style={{ padding: '10px', fontSize: 12, color: '#6b7280' }}>Keine Kinder angelegt.</div>
            )}
          </div>

          {/* Aktionen (nur Projektleiter) */}
          {istLeiter(details) && (
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
              {kannOverride(details) && details.status !== 'pausiert' && (
                <button
                  type="button" data-testid="ipd-projekt-pausieren" disabled={busy}
                  onClick={() => overrideAusfuehren('pausieren', details.id)}
                  style={{
                    background: '#3a2a18', border: '1px solid #f97316', color: '#f97316',
                    borderRadius: 6, padding: '7px 14px', fontSize: 12.5,
                    cursor: busy ? 'wait' : 'pointer', fontWeight: 600,
                  }}
                >⏸️ Pausieren</button>
              )}
              {details.status === 'pausiert' && (
                <button
                  type="button" data-testid="ipd-projekt-resume" disabled={busy}
                  onClick={() => overrideAusfuehren('resume', details.id)}
                  style={{
                    background: '#1f2b22', border: '1px solid #22c55e', color: '#4ade80',
                    borderRadius: 6, padding: '7px 14px', fontSize: 12.5,
                    cursor: busy ? 'wait' : 'pointer', fontWeight: 600,
                  }}
                >▶️ Fortsetzen</button>
              )}
              {kannOverride(details) && (
                <button
                  type="button" data-testid="ipd-projekt-cancel" disabled={busy}
                  onClick={() => overrideAusfuehren('cancel', details.id)}
                  style={{
                    background: '#3b1f22', border: '1px solid #ef4444', color: '#f87171',
                    borderRadius: 6, padding: '7px 14px', fontSize: 12.5,
                    cursor: busy ? 'wait' : 'pointer', fontWeight: 600,
                  }}
                >🚫 Canceln</button>
              )}
              <span style={{ alignSelf: 'center', fontSize: 11, color: '#6b7280' }}>
                computed Status (geplant/in_bearbeitung/umgesetzt) ist read-only — nur Pausieren/Canceln sind Overrides.
              </span>
            </div>
          )}
        </div>
      )}

      {/* Liste */}
      {!details && (
        <div data-testid="ipd-projekt-liste" style={{
          background: '#1b1e25', border: '1px solid #2a2e35', borderRadius: 10,
          overflow: 'hidden', flex: 0,
        }}>
          <div style={{ display: 'flex', gap: 10, padding: '10px 14px', borderBottom: '2px solid #23262c', fontSize: 11, color: '#6b7280', textTransform: 'uppercase' }}>
            <span style={{ width: 110 }}>ID</span>
            <span style={{ flex: 1 }}>Titel</span>
            <span style={{ width: 110 }}>Status</span>
            <span style={{ width: 90 }}>Prio</span>
            <span style={{ width: 90 }}>Fortschritt</span>
            <span style={{ width: 100 }}>Eingerichtet</span>
          </div>
          {ladebalken && (
            <div style={{ padding: 16, fontSize: 12.5, color: '#6b7280' }}>Lade Projekte…</div>
          )}
          {!ladebalken && projekte.length === 0 && (
            <div style={{ padding: 18, fontSize: 12.5, color: '#6b7280' }}>
              Noch keine IPD-Projekte — lege das erste Projekt an.
            </div>
          )}
          {projekte.map(p => (
            <button
              key={p.id} type="button" data-testid="ipd-projekt-zeile"
              onClick={() => void detailsLaden(p.id)}
              style={{
                display: 'flex', gap: 10, width: '100%', alignItems: 'center',
                padding: '11px 14px', borderBottom: '1px solid #23262c',
                background: 'transparent', borderLeft: 'none', borderRight: 'none',
                borderTop: 'none', textAlign: 'left', cursor: 'pointer', fontSize: 12.5,
                color: '#e8eaed', fontFamily: 'system-ui, sans-serif',
              }}
              onMouseEnter={e => { e.currentTarget.style.background = '#20242b' }}
              onMouseLeave={e => { e.currentTarget.style.background = 'transparent' }}
            >
              <span style={{ width: 110, color: '#9cc1f7', fontFamily: 'monospace', fontSize: 11.5 }}>{p.ipd_id ?? 'IPD'}</span>
              <span style={{ flex: 1, minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                {p.titel}
              </span>
              <span style={{ width: 110 }}>{statusBadge(p.status)}</span>
              <span style={{ width: 90, color: PROJEKT_PRIO_META[p.prioritaet]?.farbe ?? '#e8eaed', fontSize: 11.5 }}>
                {PROJEKT_PRIO_META[p.prioritaet]?.label ?? p.prioritaet}
              </span>
              <span style={{ width: 90, color: '#9aa0a6', fontSize: 11.5 }}>{p.fortschritt}%</span>
              <span style={{ width: 100, color: '#6b7280', fontSize: 11.5 }}>
                {(p.datum_einrichtung ?? '').slice(0, 10)}
              </span>
            </button>
          ))}
        </div>
      )}
      {dialogOffen && (
        <div data-testid="ipd-neu-dialog" style={{
          position: 'fixed', inset: 0, zIndex: 1400,
          background: 'rgba(0,0,0,0.6)', display: 'flex',
          alignItems: 'center', justifyContent: 'center', padding: 24,
        }}>
          <div style={{
            background: '#1b1e25', border: '1px solid #2a2e35', borderRadius: 12,
            width: 560, maxWidth: '95vw', maxHeight: '90vh', overflow: 'auto',
            padding: 20, display: 'flex', flexDirection: 'column', gap: 12,
          }}>
            <div style={{ fontSize: 16, fontWeight: 700 }}>🏗️ Neues IPD-Projekt</div>

            <label style={{ fontSize: 12, color: '#9aa0a6', display: 'grid', gap: 4 }}>
              Titel *
              <input
                data-testid="ipd-neu-titel"
                value={tForm} onChange={e => setTForm(e.target.value)}
                placeholder="Kurze Zusammenfassung des Vorhabens"
                style={inputStil}
              />
            </label>

            <label style={{ fontSize: 12, color: '#9aa0a6', display: 'grid', gap: 4 }}>
              Beschreibung
              <textarea
                data-testid="ipd-neu-beschreibung"
                value={bForm} onChange={e => setBForm(e.target.value)}
                rows={3}
                style={{ ...inputStil, resize: 'vertical' }}
              />
            </label>

            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
              <label style={{ fontSize: 12, color: '#9aa0a6', display: 'grid', gap: 4 }}>
                Priorität
                <select
                  data-testid="ipd-neu-prioritaet"
                  value={prioForm} onChange={e => setPrioForm(e.target.value)}
                  style={inputStil}
                >
                  <option value="hoch">Hoch</option>
                  <option value="medium">Medium</option>
                  <option value="niedrig">Niedrig</option>
                </select>
              </label>
              <label style={{ fontSize: 12, color: '#9aa0a6', display: 'grid', gap: 4 }}>
                Wunschdatum Umsetzung
                <input
                  data-testid="ipd-neu-wunschdatum"
                  type="date"
                  value={wunschForm} onChange={e => setWunschForm(e.target.value)}
                  style={inputStil}
                />
              </label>
            </div>

            <label style={{ fontSize: 12, color: '#9aa0a6', display: 'grid', gap: 4 }}>
              Betroffene Anwendungen (Impact — pro App entsteht später ein Pipeline-Container)
              <div data-testid="ipd-neu-impact" style={{
                display: 'flex', flexWrap: 'wrap', gap: 6, maxHeight: 120,
                overflow: 'auto', padding: 6,
                border: '1px solid #2a2e35', borderRadius: 6,
              }}>
                {anwendungen.length === 0 && (
                  <span style={{ fontSize: 11.5, color: '#6b7280', padding: 4 }}>
                    Keine Anwendungen im Inventory.
                  </span>
                )}
                {anwendungen.map(a => {
                  const aktiv = impactForm.includes(a.id)
                  return (
                    <button key={a.id} type="button"
                      onClick={() => setImpactForm(v => aktiv ? v.filter(x => x !== a.id) : [...v, a.id])}
                      style={{
                        background: aktiv ? '#2a4a7b' : '#23262c',
                        border: '1px solid ' + (aktiv ? '#4c8bf5' : '#2a2e35'),
                        color: aktiv ? '#9cc1f7' : '#9aa0a6',
                        borderRadius: 6, padding: '3px 9px', fontSize: 11.5, cursor: 'pointer',
                      }}
                    >{a.name}</button>
                  )
                })}
              </div>
            </label>

            <div style={{ display: 'grid', gap: 8, fontSize: 12.5 }}>
              <label style={{ display: 'flex', gap: 8, alignItems: 'center', cursor: 'pointer' }}>
                <input data-testid="ipd-neu-dsgvo" type="checkbox"
                  checked={dsgvoForm} onChange={e => setDsgvoForm(e.target.checked)} />
                DSGVO-relevant → Compliance Pre-Check (Governance-Task wird automatisch angelegt)
              </label>
              <label style={{ display: 'flex', gap: 8, alignItems: 'center', cursor: 'pointer' }}>
                <input data-testid="ipd-neu-ai" type="checkbox"
                  checked={aiForm} onChange={e => setAiForm(e.target.checked)} />
                AI-relevant → AI-Act-Triage (Governance-Task wird automatisch angelegt)
              </label>
              <label style={{ display: 'flex', gap: 8, alignItems: 'center', cursor: 'pointer' }}>
                <input data-testid="ipd-neu-neue-app" type="checkbox"
                  checked={neueAppForm} onChange={e => setNeueAppForm(e.target.checked)} />
                Neue Anwendung (major → Architektur-Board / ADR)
              </label>
            </div>

            <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end', marginTop: 4 }}>
              <button type="button" onClick={() => setDialogOffen(false)}
                style={{ ...buttonStil, background: 'transparent', color: '#9aa0a6', border: '1px solid #3d5175' }}>
                Abbrechen
              </button>
              <button
                type="button" data-testid="ipd-neu-speichern"
                onClick={() => void projektErstellen()} disabled={busy || !tForm.trim()}
                style={{ ...buttonStil, opacity: busy || !tForm.trim() ? 0.6 : 1 }}
              >{busy ? 'Erstelle…' : 'Erstellen'}</button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

const inputStil: CSSProperties = {
  background: '#14161a', border: '1px solid #2a2e35', borderRadius: 6,
  color: '#e8eaed', padding: '8px 10px', fontSize: 12.5,
  fontFamily: 'system-ui, sans-serif', width: '100%', boxSizing: 'border-box',
}

const buttonStil: CSSProperties = {
  background: '#2a4a7b', border: '1px solid #4c8bf5', color: '#e8eaed',
  borderRadius: 6, padding: '8px 16px', fontSize: 12.5, cursor: 'pointer',
  fontWeight: 600,
}

function Feld({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div style={{ display: 'grid', gap: 3 }}>
      <span style={{ fontSize: 10.5, color: '#6b7280', textTransform: 'uppercase' }}>{label}</span>
      <span style={{ color: '#e8eaed' }}>{children}</span>
    </div>
  )
}
