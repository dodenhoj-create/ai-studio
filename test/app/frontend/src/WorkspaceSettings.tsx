// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

/**
 * WorkspaceSettings (Multi-Tenant Phase 3, Task 3.1) — Workspace-Verwaltung
 * im Settings-Bereich.
 *
 * Route: #/settings/workspace
 *
 * - Workspace-Info: Name (editierbar), Schema-Name, Workspace-ID, Tier, Credits
 * - Mitgliederliste: Name/E-Mail, Rolle (Admin/Member/Viewer), Status
 *   (Aktiv/Eingeladen), API-Keys-Anzahl, Entfernen-Button
 * - User einladen: E-Mail + Rolle (Admin/Member/Viewer) → POST Einladung
 * - Rolle ändern: Dropdown je Mitglied
 *
 * KONZEPT (konzept_v006/04_multi_tenant.md §2.2/§5.4):
 * - NUR Admin/Owner sieht diese Seite (Backend erzwingt mit 403; das UI
 *   blendet den Tab für Member aus — Verifikation 'Member sieht keine
 *   Mitgliederliste').
 * - Fall-A-Einladungen (E-Mail noch nicht registriert) liefern das
 *   Invite-Token im Response (Dev/Test ohne Mail-Infrastruktur) — das UI
 *   bietet 'Link kopieren' an, damit der eingeladene User die Einladung
 *   annehmen kann.
 */

import { useCallback, useEffect, useMemo, useState } from 'react'
import WorkspaceMembers from './WorkspaceMembers'
import {
  api, type WorkspaceMember, type WorkspaceInfoAntwort,
  type WorkspaceInviteAntwort, type WorkspaceLifecycleAntwort,
} from './api'

// ------------------------------------------------------------ Look (wie ApiKeys)
const FLAIR_TABELLE: React.CSSProperties = {
  width: '100%', borderCollapse: 'collapse', fontSize: 13,
}
const TH: React.CSSProperties = {
  textAlign: 'left', padding: '8px 12px', color: '#9aa0a6', fontWeight: 600,
  borderBottom: '1px solid #2a2e35', whiteSpace: 'nowrap' as const,
}
const TD: React.CSSProperties = {
  padding: '8px 12px', borderBottom: '1px solid #1e2128', color: '#e8eaed',
}
const BTN: React.CSSProperties = {
  background: '#2a3b52', color: '#e8eaed', border: '1px solid #3d5175',
  borderRadius: 6, padding: '7px 14px', fontSize: 12.5, cursor: 'pointer',
  fontFamily: 'system-ui, sans-serif', whiteSpace: 'nowrap' as const,
}
const BTN_GHOST: React.CSSProperties = {
  background: 'transparent', color: '#9aa0a6', border: '1px solid #2a2e35',
  borderRadius: 6, padding: '4px 10px', fontSize: 12, cursor: 'pointer',
  fontFamily: 'system-ui, sans-serif',
}
const BTN_GEFAHR: React.CSSProperties = {
  background: 'transparent', color: '#f28b82', border: '1px solid #5f2f33',
  borderRadius: 6, padding: '4px 10px', fontSize: 12, cursor: 'pointer',
  fontFamily: 'system-ui, sans-serif',
}
const BTN_PRIMAER: React.CSSProperties = {
  ...BTN, background: '#4c8bf5', color: '#0e1116', borderColor: '#4c8bf5',
  fontWeight: 700,
}
const INPUT_STYLE: React.CSSProperties = {
  background: '#23262c', color: '#e8eaed', border: '1px solid #2a2e35',
  borderRadius: 6, padding: '7px 10px', fontSize: 13, width: '100%',
  fontFamily: 'system-ui, sans-serif',
}
const SELECT_STYLE: React.CSSProperties = {
  background: '#23262c', color: '#e8eaed', border: '1px solid #2a2e35',
  borderRadius: 6, padding: '5px 8px', fontSize: 12, cursor: 'pointer',
  fontFamily: 'system-ui, sans-serif',
}
const KARTE: React.CSSProperties = {
  background: '#1b1e25', border: '1px solid #2a2e35', borderRadius: 10,
  padding: 18, marginBottom: 18,
}

/// ISO-Datum → deutsches Kurzformat.
function datumKurz(iso: string | null | undefined): string {
  if (!iso) return '-'
  const d = new Date(iso)
  if (isNaN(d.getTime())) return String(iso)
  return d.toLocaleDateString('de-DE', {
    day: '2-digit', month: '2-digit', year: 'numeric',
  })
}

const ROLLEN: Array<{ id: 'admin' | 'member' | 'viewer'; label: string }> = [
  { id: 'admin', label: 'Admin' },
  { id: 'member', label: 'Member' },
  { id: 'viewer', label: 'Viewer' },
]

const TIER_LABEL: Record<string, string> = {
  starter: 'Starter (Trial)',
  professional: 'Professional',
  business: 'Business',
  enterprise: 'Enterprise',
}

export default function WorkspaceSettings({ onZurueck }: { onZurueck?: () => void }) {
  const [wsId, setWsId] = useState<string>(
    () => localStorage.getItem('ki-dev-active-workspace') || '')
  const [info, setInfo] = useState<WorkspaceInfoAntwort | null>(null)
  const [members, setMembers] = useState<WorkspaceMember[]>([])
  const [laedt, setLaedt] = useState(true)
  const [fehler, setFehler] = useState('')

  // Name editieren
  const [nameEdit, setNameEdit] = useState(false)
  const [nameWert, setNameWert] = useState('')
  const [speichere, setSpeichere] = useState(false)

  // Einladen-Dialog
  const [inviteOffen, setInviteOffen] = useState(false)
  const [email, setEmail] = useState('')
  const [rolle, setRolle] = useState<string>('member')
  const [inviteErgebnis, setInviteErgebnis] = useState<WorkspaceInviteAntwort | null>(null)
  const [laedtInvite, setLaedtInvite] = useState(false)

  // Rolle-Änderung / Entfernen im Gange
  const [busyUserId, setBusyUserId] = useState<string | null>(null)
  // Entfernen-Bestätigung
  const [entferneKandidat, setEntferneKandidat] = useState<WorkspaceMember | null>(null)

  // MT Phase 4 (t_e65fd7d6): Lifecycle (read-only Banner + Daten-Export)
  const [lifecycle, setLifecycle] = useState<WorkspaceLifecycleAntwort | null>(null)
  const [exportiere, setExportiere] = useState(false)

  const zurueck = useCallback(() => {
    if (onZurueck) { onZurueck(); return }
    window.location.hash = '#/dashboards'
  }, [onZurueck])

  /** Workspace-ID vom Backend-/Auth-Kontext ableiten: /api/auth/me liefert
   *  workspaces[]; wir nehmen den zuletzt aktiven (localStorage) oder die
   *  erste Membership. */
  const ladeWorkspaceId = useCallback(async (): Promise<string> => {
    const gespeichert = localStorage.getItem('ki-dev-active-workspace') || ''
    if (gespeichert) return gespeichert
    const me = await api.authMe()
    const ws = (me.user as { workspaces?: Array<{ workspace_id: string }> }).workspaces ?? []
    const first = ws[0]?.workspace_id ?? ''
    if (first) localStorage.setItem('ki-dev-active-workspace', first)
    return first
  }, [])

  const laden = useCallback(async () => {
    setLaedt(true); setFehler('')
    try {
      const wid = wsId || await ladeWorkspaceId()
      if (!wid) {
        setFehler('Kein Workspace zugeordnet (registriere dich oder warte auf Einladung)')
        return
      }
      setWsId(wid)
      const infoAntwort = await api.workspaceInfo(wid)
      setInfo(infoAntwort)
      setNameWert(infoAntwort.workspace.name)
      // MT Phase 4: Lifecycle-Status laden (fehlertolerant — alter Backend-Stand
      // ohne /lifecycle-Endpoint darf die Settings-Seite nicht brechen).
      try {
        const lc = await api.workspaceLifecycle(wid)
        setLifecycle(lc)
      } catch { setLifecycle(null) }
      if (infoAntwort.ist_admin) {
        const m = await api.workspaceMembers(wid)
        setMembers(m.members ?? [])
      } else {
        setMembers([])
      }
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
    } finally {
      setLaedt(false)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [wsId, ladeWorkspaceId])

  useEffect(() => { void laden() }, [laden])

  const istAdmin = info?.ist_admin === true
  const ws = info?.workspace ?? null

  const nameSpeichern = useCallback(async () => {
    if (!wsId || !nameWert.trim()) return
    setSpeichere(true); setFehler('')
    try {
      await api.workspaceUmbenennen(wsId, nameWert.trim())
      setNameEdit(false)
      await laden()
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
    } finally {
      setSpeichere(false)
    }
  }, [wsId, nameWert, laden])

  const einladen = useCallback(async () => {
    if (!wsId || !email.trim()) return
    setLaedtInvite(true); setFehler('')
    try {
      const ergebnis = await api.workspaceEinladen(wsId, email.trim(), rolle, true)
      setInviteErgebnis(ergebnis)
      setInviteOffen(false)
      setEmail('')
      setRolle('member')
      await laden()
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
    } finally {
      setLaedtInvite(false)
    }
  }, [wsId, email, rolle, laden])

  const rolleAendern = useCallback(async (userId: string, neueRolle: string) => {
    if (!wsId) return
    setBusyUserId(userId); setFehler('')
    try {
      await api.workspaceRolleSetzen(wsId, userId, neueRolle)
      await laden()
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
    } finally {
      setBusyUserId(null)
    }
  }, [wsId, laden])

  const entfernen = useCallback(async () => {
    if (!wsId || !entferneKandidat) return
    setBusyUserId(entferneKandidat.user_id); setFehler('')
    try {
      // Bestehender Endpoint aus Phase 1 (DSGVO-Task): Membership revoken.
      await fetch(`/api/auth/workspaces/${encodeURIComponent(wsId)}/members/${encodeURIComponent(entferneKandidat.user_id)}`, {
        method: 'DELETE',
        headers: {           'Content-Type': 'application/json',
          Authorization: `Bearer ${(() => {
            try { return localStorage.getItem('ki-dev-token') || '' } catch { return '' }
          })()}`,
        },
      }).then(async r => { if (!r.ok) throw new Error(`${r.status}: ${await r.text()}`) })
      setEntferneKandidat(null)
      await laden()
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
    } finally {
      setBusyUserId(null)
    }
  }, [wsId, entferneKandidat, laden])

  const inviteLinkKopieren = useCallback(async () => {
    if (!inviteErgebnis?.invite_token) return
    const link = `${window.location.origin}/accept-invite?workspace=${encodeURIComponent(wsId)}&token=${encodeURIComponent(inviteErgebnis.invite_token)}`
    try {
      await navigator.clipboard.writeText(link)
    } catch { /* Clipboard unmöglich — Token bleibt sichtbar */ }
  }, [inviteErgebnis, wsId])

  const creditsProzent = useMemo(() => {
    if (!ws || !ws.credits_total) return 0
    return Math.max(0, Math.min(100, (ws.credits_remaining / ws.credits_total) * 100))
  }, [ws])

  const exportDaten = useCallback(async () => {
    if (!wsId) return
    setExportiere(true); setFehler('')
    try {
      await api.eamExport(wsId)
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
    } finally {
      setExportiere(false)
    }
  }, [wsId])

  return (
    <div style={{
      display: 'flex', flexDirection: 'column', width: '100%', height: '100%',
      background: '#14161a', color: '#e8eaed', fontFamily: 'system-ui, sans-serif',
    }}>
      {/* Header */}
      <div className="app-header" style={{
        display: 'flex', alignItems: 'center', gap: 10, padding: '14px 28px',
        borderBottom: '1px solid #2a2e35',
      }}>
        <button onClick={zurueck} style={BTN}>← Zurück</button>
        <span style={{ fontSize: 17, fontWeight: 700 }}>🌳 Julyve AI Studio</span>
        <span style={{ fontSize: 12, color: '#6b7280' }}>Einstellungen · Workspace</span>
      </div>

      <div style={{ flex: 1, overflow: 'auto', padding: '20px 28px' }}>
        {laedt ? (
          <div style={{ color: '#9aa0a6', padding: 20 }}>Lade Workspace…</div>
        ) : (
          <>
            {fehler && (
              <div style={{
                background: '#3a2024', border: '1px solid #7f3a42', color: '#f4a6ad',
                borderRadius: 8, padding: '10px 14px', marginBottom: 14, fontSize: 12.5,
              }}>{fehler}</div>
            )}

            {/* Workspace-Info */}
            {ws && (
              <div style={KARTE} data-testid="ws-info-karte">
                <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 12 }}>
                  <span style={{ fontSize: 15, fontWeight: 700 }}>🏢 Workspace</span>
                  {istAdmin && !nameEdit && (
                    <button type="button" style={BTN_GHOST} data-testid="ws-name-bearbeiten"
                      onClick={() => { setNameWert(ws.name); setNameEdit(true) }}>✏️ Name</button>
                  )}
                  {istAdmin && <span style={{ flex: 1 }} />}
                  {istAdmin && (
                    <button type="button" style={BTN_GHOST}
                      onClick={() => { window.location.hash = '#/workspace-members' }}
                      data-testid="ws-rollen-btn">
                      👥 Rollen
                    </button>
                  )}
                  {istAdmin && (
                    <button type="button" style={BTN_GHOST}
                      onClick={() => { window.location.hash = '#/settings/billing' }}>
                      💳 Billing
                    </button>
                  )}
                </div>
                {/* Name (editierbar für Admin) */}
                <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 10 }}>
                  {nameEdit ? (
                    <>
                      <input value={nameWert} onChange={e => setNameWert(e.target.value)}
                        style={{ ...INPUT_STYLE, maxWidth: 320 }} autoFocus
                        data-testid="ws-name-input" maxLength={100}
                        onKeyDown={e => { if (e.key === 'Enter') void nameSpeichern() }} />
                      <button type="button" style={BTN_PRIMAER} disabled={speichere}
                        onClick={() => { void nameSpeichern() }}>
                        {speichere ? 'Speichere…' : 'Speichern'}
                      </button>
                      <button type="button" style={BTN_GHOST} disabled={speichere}
                        onClick={() => setNameEdit(false)}>Abbrechen</button>
                    </>
                  ) : (
                    <span style={{ fontSize: 16, fontWeight: 600 }} data-testid="ws-name">
                      {ws.name}
                    </span>
                  )}
                </div>
                <div style={{ display: 'grid', gridTemplateColumns: '180px 1fr', gap: '6px 14px', fontSize: 13 }}>
                  <span style={{ color: '#9aa0a6' }}>Workspace-ID</span>
                  <span style={{ fontFamily: 'monospace', fontSize: 12 }}>{ws.id}</span>
                  <span style={{ color: '#9aa0a6' }}>Schema-Name</span>
                  <span style={{ fontFamily: 'monospace', fontSize: 12 }}>{ws.schema_name ?? '(shared — noch nicht migriert)'}</span>
                  <span style={{ color: '#9aa0a6' }}>Tier</span>
                  <span>{TIER_LABEL[ws.tier] ?? ws.tier} {ws.tier_status ? `· ${ws.tier_status}` : ''}</span>
                  <span style={{ color: '#9aa0a6' }}>Credits</span>
                  <span data-testid="ws-credits">
                    {ws.credits_remaining} / {ws.credits_total}
                    <span style={{ marginLeft: 10, minWidth: 120, display: 'inline-block' }}>
                      <span style={{
                        display: 'inline-block', height: 6, width: '100%', borderRadius: 3,
                        background: '#23262c', verticalAlign: 'middle',
                      }}>
                        <span style={{
                          display: 'block', height: 6, borderRadius: 3,
                          width: `${creditsProzent}%`,
                          background: creditsProzent < 15 ? '#f28b82' : creditsProzent < 40 ? '#fbbf24' : '#22c55e',
                        }} />
                      </span>
                    </span>
                    <span style={{ fontSize: 11, color: '#6b7280', marginLeft: 8 }}>
                      Reset am {ws.credits_reset_day}. des Monats
                    </span>
                  </span>
                </div>
              </div>
            )}

            {/* MT Phase 4: Lifecycle-Banner — Read-Only-Modus bei gekündigtem Abo
                (Konzept v006 04_multi_tenant.md §9.3): Export-Wegweiser + Countdown. */}
            {lifecycle && (lifecycle.read_only || lifecycle.tier_status === 'canceled') && (
              <div data-testid="ws-lifecycle-banner" style={{
                background: '#3a2a20', border: '1px solid #8a5a30', color: '#f5c78a',
                borderRadius: 8, padding: '12px 16px', marginBottom: 14, fontSize: 13,
              }}>
                <div style={{ fontWeight: 700, marginBottom: 4 }}>
                  ⚠️ Abo gekündigt — Workspace im Lese-Modus
                </div>
                <div style={{ color: '#d9b98a' }}>
                  {lifecycle.schonfrist_rest_tage != null
                    ? `Noch ${lifecycle.schonfrist_rest_tage} Tage Schonfrist. `
                    : ''}
                  Schreiboperationen und KI-Funktionen sind deaktiviert.
                  Exportiere deine Architektur-Daten, bevor sie gelöscht werden.
                </div>
                <button type="button" style={{ ...BTN_PRIMAER, marginTop: 10 }}
                  data-testid="ws-export-btn" disabled={exportiere}
                  onClick={() => { void exportDaten() }}>
                  {exportiere ? 'Exportiere…' : '📦 Daten exportieren'}
                </button>
              </div>
            )}

            {/* Mitgliederliste — NUR Admin (Backend erzwingt 403 für Member) */}
            {istAdmin && (
              <div style={KARTE} data-testid="ws-mitglieder-karte">
                <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 10 }}>
                  <span style={{ fontSize: 15, fontWeight: 700 }}>👥 Mitglieder ({members.length})</span>
                  <span style={{ flex: 1 }} />
                  <button type="button" style={BTN_PRIMAER} data-testid="ws-einladen-btn"
                    onClick={() => { setInviteErgebnis(null); setInviteOffen(true) }}>
                    + User einladen
                  </button>
                </div>
                <table style={FLAIR_TABELLE} data-testid="ws-mitglieder-tabelle">
                  <thead>
                    <tr>
                      <th style={TH}>Name</th>
                      <th style={TH}>E-Mail</th>
                      <th style={TH}>Rolle</th>
                      <th style={TH}>Status</th>
                      <th style={TH}>API-Keys</th>
                      <th style={TH}>Eingeladen am</th>
                      <th style={{ ...TH, textAlign: 'right' }}>Aktionen</th>
                    </tr>
                  </thead>
                  <tbody>
                    {members.length === 0 ? (
                      <tr><td style={{ ...TD, color: '#9aa0a6' }} colSpan={7}>
                        Noch keine Mitglieder — lade deinen ersten User ein.
                      </td></tr>
                    ) : members.map(m => (
                      <tr key={m.user_id} data-testid={`ws-member-${m.user_id}`}>
                        <td style={TD}>{m.name ?? '—'}</td>
                        <td style={TD}>{m.email ?? '—'}</td>
                        <td style={TD}>
                          <select
                            value={m.member_role}
                            style={SELECT_STYLE}
                            data-testid={`ws-rolle-${m.user_id}`}
                            disabled={busyUserId === m.user_id}
                            onChange={e => { void rolleAendern(m.user_id, e.target.value) }}
                          >
                            {ROLLEN.map(r => <option key={r.id} value={r.id}>{r.label}</option>)}
                          </select>
                        </td>
                        <td style={TD}>
                          {m.status === 'aktiv'
                            ? <span style={{ color: '#22c55e' }}>Aktiv</span>
                            : <span style={{ color: '#fbbf24' }}>Eingeladen</span>}
                        </td>
                        <td style={TD}>{m.api_keys_count}</td>
                        <td style={TD}>{datumKurz(m.invited_at)}</td>
                        <td style={{ ...TD, textAlign: 'right' }}>
                          <button type="button" style={BTN_GEFAHR}
                            disabled={busyUserId === m.user_id}
                            onClick={() => setEntferneKandidat(m)}>Entfernen</button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                <div style={{ fontSize: 11.5, color: '#6b7280', marginTop: 8 }}>
                  ⓘ Eingeladene User erscheinen mit Status „Eingeladen“ und werden
                  beim Annehmen der Einladung aktiv. Rollen-Änderungen greifen beim
                  nächsten Request.
                </div>
              </div>
            )}

            {/* Feature 5: Rollen-Delegation (optional — sichtbar ab 2 Member,
                blendet sich selbst aus bei nur 1 Mitglied). */}
            {wsId && <WorkspaceMembers workspaceId={wsId} />}

            {/* Member-Hinweis: keine Mitgliederliste sichtbar (Verifikation) */}
            {!istAdmin && (
              <div style={KARTE} data-testid="ws-member-hinweis">
                <div style={{ fontSize: 14, fontWeight: 600, marginBottom: 6 }}>
                  Workspace-Daten
                </div>
                <div style={{ fontSize: 13, color: '#9aa0a6' }}>
                  Du siehst als Member die Workspace-Infos und Credits. Die
                  Mitgliederliste und Einladungen sind Admin/Owner vorbehalten.
                  API-Keys verwaltest du unter 🔑 <a href="#/settings/api-keys"
                    style={{ color: '#4c8bf5' }}>API Keys</a>.
                </div>
              </div>
            )}

            {/* Argon-Fix B15: AI-Routing Region-Allowlist (DPO-Sign-Off) */}
            {wsId && (
              <AiRoutingRegionKarte wsId={wsId} fehlerSetzen={setFehler} />
            )}
          </>
        )}
      </div>

      {/* Einladen-Dialog */}
      {inviteOffen && (
        <div style={{
          position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.55)',
          display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 1000,
        }} onClick={() => { if (!laedtInvite) setInviteOffen(false) }}>
          <div style={{
            background: '#1e2128', border: '1px solid #2a2e35', borderRadius: 10,
            padding: 22, width: 440, maxWidth: '92vw',
          }} onClick={e => e.stopPropagation()} data-testid="ws-einladen-dialog">
            <div style={{ fontSize: 15, fontWeight: 700, marginBottom: 14 }}>
              User einladen
            </div>
            <label style={{ display: 'block', fontSize: 12, color: '#9aa0a6', marginBottom: 4 }}>
              E-Mail
            </label>
            <input type="email" value={email} onChange={e => setEmail(e.target.value)}
              placeholder="name@firma.de" style={INPUT_STYLE} autoFocus
              data-testid="ws-invite-email" />
            <label style={{ display: 'block', fontSize: 12, color: '#9aa0a6', margin: '14px 0 4px' }}>
              Rolle
            </label>
            <select value={rolle} onChange={e => setRolle(e.target.value)}
              style={{ ...SELECT_STYLE, width: '100%' }} data-testid="ws-invite-rolle">
              {ROLLEN.map(r => <option key={r.id} value={r.id}>{r.label}</option>)}
            </select>
            <div style={{ fontSize: 11.5, color: '#6b7280', marginTop: 8 }}>
              Admin = einladen + Settings. Member = lesen + schreiben (owner-basiert).
              Viewer = nur Lesen.
            </div>
            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8, marginTop: 20 }}>
              <button type="button" style={BTN_GHOST} disabled={laedtInvite}
                onClick={() => setInviteOffen(false)}>Abbrechen</button>
              <button type="button" style={BTN_PRIMAER} disabled={!email.trim() || laedtInvite}
                data-testid="ws-invite-absenden"
                onClick={() => { void einladen() }}>
                {laedtInvite ? 'Lade ein…' : 'Einladung senden'}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Invite-Ergebnis (Dev: Token zum Weitergeben) */}
      {inviteErgebnis && (
        <div style={{
          position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.55)',
          display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 1000,
        }}>
          <div style={{
            background: '#1e2128', border: '1px solid #2a2e35', borderRadius: 10,
            padding: 22, width: 480, maxWidth: '92vw',
          }} data-testid="ws-invite-ergebnis">
            <div style={{ fontSize: 15, fontWeight: 700, marginBottom: 6 }}>
              ✉️ Einladung erstellt ({inviteErgebnis.status === 'aktiv' ? 'User existiert — Membership angelegt' : 'wartet auf Annahme'})
            </div>
            <div style={{ fontSize: 13, color: '#c9d1e8', marginBottom: 10 }}>
              {inviteErgebnis.email} als <strong>{inviteErgebnis.role}</strong>
            </div>
            {inviteErgebnis.invite_token ? (
              <>
                <div style={{ fontSize: 12.5, color: '#f4a6ad', marginBottom: 8 }}>
                  E-Mail-Versand ist in dieser Umgebung deaktiviert — übergib den
                  Einladungs-Link dem User direkt (24 h gültig, einmalig nutzbar):
                </div>
                <input readOnly
                  value={`${window.location.origin}/accept-invite?workspace=${encodeURIComponent(inviteErgebnis.workspace_id)}&token=${encodeURIComponent(inviteErgebnis.invite_token)}`}
                  onFocus={e => e.currentTarget.select()}
                  data-testid="ws-invite-link"
                  style={{
                    ...INPUT_STYLE, fontFamily: 'monospace', fontSize: 11.5,
                    color: '#a7f3d0', background: '#122420', borderColor: '#2a4a3a',
                  }} />
                <div style={{ marginTop: 10 }}>
                  <button type="button" style={BTN} onClick={() => { void inviteLinkKopieren() }}>
                    📋 Link kopieren
                  </button>
                </div>
              </>
            ) : (
              <div style={{ fontSize: 12.5, color: '#9aa0a6' }}>
                Der User erscheint in der Mitgliederliste mit Status „Eingeladen“
                und nimmt die Einladung über sein Menü an.
              </div>
            )}
            <div style={{ display: 'flex', justifyContent: 'flex-end', marginTop: 18 }}>
              <button type="button" style={BTN} onClick={() => setInviteErgebnis(null)}>
                Fertig
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Entfernen-Bestätigung */}
      {entferneKandidat && (
        <div style={{
          position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.55)',
          display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 1000,
        }} onClick={() => { if (busyUserId === null) setEntferneKandidat(null) }}>
          <div style={{
            background: '#1e2128', border: '1px solid #2a2e35', borderRadius: 10,
            padding: 22, width: 440, maxWidth: '92vw',
          }} onClick={e => e.stopPropagation()} data-testid="ws-entfernen-dialog">
            <div style={{ fontSize: 15, fontWeight: 700, marginBottom: 10 }}>
              Mitglied entfernen?
            </div>
            <div style={{ fontSize: 13, color: '#c9d1e8', marginBottom: 4 }}>
              {entferneKandidat.name ?? entferneKandidat.email}
            </div>
            <div style={{ fontSize: 12.5, color: '#f4a6ad', marginBottom: 16 }}>
              Die Membership wird widerrufen (revoked). Ist der User Owner von
              EAM-Objekten, erscheint eine Warnung mit der Objektanzahl — der
              User-Account selbst bleibt bestehen (DSGVO-Pseudonymisierung läuft
              separat über die Account-Löschung).
            </div>
            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8 }}>
              <button type="button" style={BTN_GHOST}
                onClick={() => setEntferneKandidat(null)} disabled={busyUserId !== null}>
                Abbrechen
              </button>
              <button type="button"
                style={{ ...BTN_GEFAHR, padding: '7px 14px', background: '#7f1d1d', color: '#fff', borderColor: '#7f1d1d' }}
                onClick={() => { void entfernen() }} disabled={busyUserId !== null}>
                {busyUserId ? 'Entferne…' : 'Endgültig entfernen'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

// ============================================================
// Argon-Fix B15: AI-Routing Region-Allowlist (DPO-Sign-Off)
// Region-Badge pro Provider (🇪🇺 EU / 🇺🇸 US), Warnung bei non-EU,
// allow_non_eu_endpoints-Toggle nur für security_compliance_officer.
// ============================================================

type RoutingUebersicht = {
  default_chains: Record<string, string[]>
  workspace_overrides: Record<string, { provider?: string; model?: string; region?: string }>
  task_types: string[]
  allow_non_eu_endpoints: boolean
  routing_audit: Array<{ event: string; provider?: string; region?: string; ts?: string }>
  provider_regionen: Record<string, { region: string; ist_eu: boolean }>
}

type ProviderZeile = {
  id: string
  beschreibung: string
  konfiguriert: boolean
  region: string
  ist_eu: boolean
}

const REGIONEN_AUSWAHL = [
  { value: '', label: '(Provider-Standard)' },
  { value: 'eu-central-1', label: 'eu-central-1 (EU)' },
  { value: 'eu-west-1', label: 'eu-west-1 (EU)' },
  { value: 'eu-west-3', label: 'eu-west-3 (EU)' },
  { value: 'local', label: 'local (On-Prem — immer erlaubt)' },
  { value: 'us-east-1', label: 'us-east-1 (USA — Requires DPO approval)' },
  { value: 'us-west-2', label: 'us-west-2 (USA — Requires DPO approval)' },
]

function regionBadge(ist_eu: boolean, region: string): React.ReactNode {
  if (region === 'local') {
    return <span style={{ color: '#22c55e', fontSize: 12 }} title="On-Prem — kein Datentransfer ins Ausland">🏢 local</span>
  }
  return ist_eu
    ? <span style={{ color: '#22c55e', fontSize: 12 }} title={`Region: ${region || 'EU-Standard'}`}>🇪🇺 EU</span>
    : <span style={{ color: '#f28b82', fontSize: 12 }} title={`Region: ${region}`}>🇺🇸 non-EU</span>
}

export function AiRoutingRegionKarte({ wsId, fehlerSetzen }: {
  wsId: string
  fehlerSetzen: (text: string) => void
}) {
  const [uebersicht, setUebersicht] = useState<RoutingUebersicht | null>(null)
  const [lade, setLade] = useState(true)
  const [busy, setBusy] = useState(false)
  // DPO identifizieren: /api/auth/me → subscription.eam_role ODER workspace.dpo_user_id (Backend entscheidet; hier UI-Restriktion)
  const [istDpo, setIstDpo] = useState(false)

  const laden = useCallback(async () => {
    setLade(true)
    try {
      const r = await fetch(`/api/ai/gateway/routing?workspace_id=${encodeURIComponent(wsId)}`, {
        headers: { Authorization: `Bearer ${(() => { try { return localStorage.getItem('ki-dev-token') || '' } catch { return '' } })()}` },
      })
      if (!r.ok) throw new Error(`${r.status}: ${await r.text()}`)
      const data = (await r.json()) as RoutingUebersicht
      setUebersicht(data)
      try {
        const me = await api.authMe()
        const user = me.user as { subscription?: { eam_role?: string } } | undefined
        setIstDpo(user?.subscription?.eam_role === 'security_compliance_officer')
      } catch { /* me fehlgeschlagen → Toggle bleibt disabled (Safe-Default) */ }
    } catch (e) {
      fehlerSetzen(e instanceof Error ? e.message : String(e))
    } finally {
      setLade(false)
    }
  }, [wsId, fehlerSetzen])

  useEffect(() => { void laden() }, [laden])

  const allowToggle = async (naechsterWert: boolean) => {
    if (!uebersicht || busy) return
    setBusy(true)
    try {
      const r = await fetch(`/api/ai/gateway/routing/allow-non-eu?workspace_id=${encodeURIComponent(wsId)}`, {
        method: 'PATCH',
        headers: {           'Content-Type': 'application/json',
          Authorization: `Bearer ${(() => { try { return localStorage.getItem('ki-dev-token') || '' } catch { return '' } })()}`,
        },
        body: JSON.stringify({ erlauben: naechsterWert }),
      })
      if (!r.ok) throw new Error(`${r.status}: ${await r.text()}`)
      await laden()
    } catch (e) {
      fehlerSetzen(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }

  const regionSpeichern = async (taskType: string, provider: string, region: string) => {
    setBusy(true)
    try {
      const r = await fetch(`/api/ai/gateway/routing?workspace_id=${encodeURIComponent(wsId)}`, {
        method: 'PUT',
        headers: {           'Content-Type': 'application/json',
          Authorization: `Bearer ${(() => { try { return localStorage.getItem('ki-dev-token') || '' } catch { return '' } })()}`,
        },
        body: JSON.stringify({ task_type: taskType, provider, region }),
      })
      if (!r.ok) throw new Error(`${r.status}: ${await r.text()}`)
      await laden()
    } catch (e) {
      fehlerSetzen(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }

  if (lade && !uebersicht) {
    return <div style={{ ...KARTE, fontSize: 12.5, color: '#9aa0a6' }}>Lade AI-Routing…</div>
  }
  if (!uebersicht) return null

  // Provider-Tabelle: aus provider_regionen (Map) + Katalog-Status (optional)
  const providerZeilen: ProviderZeile[] = Object.entries(uebersicht.provider_regionen).map(
    ([pid, info]) => ({
      id: pid,
      beschreibung: pid,
      konfiguriert: true,
      region: info.region,
      ist_eu: info.ist_eu,
    }))

  return (
    <div style={KARTE} data-testid="ws-ai-routing-karte">
      <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 10 }}>
        <span style={{ fontSize: 15, fontWeight: 700 }}>🛡️ AI-Routing &amp; Region-Allowlist</span>
        <span style={{ flex: 1 }} />
        <span style={{
          fontSize: 11, padding: '2px 8px', borderRadius: 10,
          background: uebersicht.allow_non_eu_endpoints ? '#3a2024' : '#12292a',
          color: uebersicht.allow_non_eu_endpoints ? '#f4a6ad' : '#a7f3d0',
          border: `1px solid ${uebersicht.allow_non_eu_endpoints ? '#7f3a42' : '#2a4a4a'}`,
        }} data-testid="ws-allow-non-eu-status">
          {uebersicht.allow_non_eu_endpoints ? 'non-EU freigegeben (DPO)' : 'nur EU-Endpunkte'}
        </span>
      </div>

      {uebersicht.allow_non_eu_endpoints && (
        <div style={{
          background: '#3a2024', border: '1px solid #7f3a42', color: '#f4a6ad',
          borderRadius: 8, padding: '10px 14px', marginBottom: 12, fontSize: 12.5,
        }} data-testid="ws-non-eu-warnung">
          ⚠️ Non-EU-Endpunkte sind aktuell freigegeben. LLM-Anfragen können
          personenbezogene Daten außerhalb der EU übertragen (DSGVO/AVV).
        </div>
      )}

      <table style={FLAIR_TABELLE} data-testid="ws-region-tabelle">
        <thead>
          <tr>
            <th style={TH}>Provider</th>
            <th style={TH}>Region (Badge)</th>
            <th style={TH}>Task-Override</th>
            <th style={TH}>Region wählen</th>
          </tr>
        </thead>
        <tbody>
          {providerZeilen.map(p => {
            const override = uebersicht.workspace_overrides?.chat
            const istTaskOverride = override?.provider === p.id
            return (
              <tr key={p.id} data-testid={`ws-region-${p.id}`}>
                <td style={TD}>{p.id}</td>
                <td style={TD}>{regionBadge(p.ist_eu, istTaskOverride ? (override?.region ?? '') : p.region)}</td>
                <td style={TD}>
                  {istTaskOverride
                    ? <span style={{ color: '#4c8bf5', fontSize: 12 }}>Override: chat</span>
                    : <span style={{ color: '#6b7280', fontSize: 12 }}>Kette</span>}
                </td>
                <td style={TD}>
                  <select
                    style={SELECT_STYLE}
                    value={istTaskOverride ? (override?.region ?? '') : ''}
                    disabled={busy || !istTaskOverride}
                    onChange={e => { void regionSpeichern('chat', p.id, e.target.value) }}
                    data-testid={`ws-region-select-${p.id}`}
                  >
                    {REGIONEN_AUSWAHL.map(r => (
                      <option key={r.value} value={r.value}>{r.label}</option>
                    ))}
                  </select>
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>

      <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginTop: 14 }}>
        <label style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 13 }}>
          <input
            type="checkbox"
            checked={uebersicht.allow_non_eu_endpoints}
            disabled={!istDpo || busy}
            onChange={e => { void allowToggle(e.target.checked) }}
            data-testid="ws-allow-non-eu-toggle"
          />
          Non-EU-Endpunkte erlauben (allow_non_eu_endpoints)
        </label>
        {!istDpo && (
          <span style={{ fontSize: 11.5, color: '#6b7280' }}>
            🔒 Nur der Security &amp; Compliance Officer (eam_role=security_compliance_officer)
            darf diese Freigabe ändern (Segregation of Duties).
          </span>
        )}
      </div>
      <div style={{ fontSize: 11.5, color: '#fbbf24', marginTop: 8 }}>
        ⚠️ Hinweis: Ein non-EU-Endpunkt überträgt Daten außerhalb der EU.
        Erfordert Freigabe durch den Security &amp; Compliance Officer.
        Jede Freigabe und jeder geblockte Call wird im Routing-Audit protokolliert
        ({uebersicht.routing_audit?.length ?? 0} Einträge).
      </div>
    </div>
  )
}
