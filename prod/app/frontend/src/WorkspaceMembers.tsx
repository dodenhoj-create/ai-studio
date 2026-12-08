// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

/**
 * WorkspaceMembers (Phase 3 Feature 5: Rollen-Delegation + Konzept v009
 * Kapitel 15: Workspace-Invite) — Mitgliederliste MIT Rollen, Status-Badges
 * (aktiv/eingeladen/abgelaufen/widerrufen), Invite-Button im Header
 * (+ WorkspaceInviteModal) und Aktions-Buttons Erneut senden / Widerrufen.
 *
 * Rollen (konzept 'Secure by Design' v1.1, Feature 5):
 *   owner              = alles (gebunden an workspaces.owner_user_id)
 *   admin              = alles ausser User-Verwaltung
 *   compliance_officer = Compliance-Config editieren
 *   developer          = Apps bauen
 *   viewer             = nur lesen
 *
 * API: GET /api/workspaces/members?workspace_id=... + PUT .../members/{id}
 * + POST .../members/invite + POST .../members/{id}/resend-invite
 * + DELETE .../members/{user_id}.
 */

import { useCallback, useEffect, useState } from 'react'

import { api } from './api'
import WorkspaceInviteModal, {
  type WorkspaceMemberDTO,
  type WorkspaceRole,
} from './WorkspaceInviteModal'

// ------------------------------------------------------------------ Typen

interface DelegationsMember {
  user_id: string
  membership_id?: string | null
  email?: string | null
  name?: string | null
  user_rolle?: string | null
  member_role: string
  status: string
  invited_at?: string | null
  accepted_at?: string | null
  joined_at?: string | null
  invite_expires_at?: string | null
  api_keys_count?: number
  display_name?: string | null
  idm_user?: boolean
}

interface MembersRollenAntwort {
  workspace_id: string
  workspace_name?: string | null
  owner_user_id: string
  ist_owner: boolean
  meine_rolle?: string | null
  kann_einladen?: boolean
  rollen: string[]
  members: DelegationsMember[]
  anzahl: number
}

// ------------------------------------------------------------------ Styles

const KARTE: React.CSSProperties = {
  background: '#1b1e25',
  border: '1px solid #2a2e35',
  borderRadius: 10,
  padding: 18,
  margin: '0 0 18px',
}

const TABELLE: React.CSSProperties = {
  width: '100%',
  borderCollapse: 'collapse',
  fontSize: 12.5,
}

const TH: React.CSSProperties = {
  textAlign: 'left',
  padding: '8px 12px',
  color: '#8a919c',
  fontWeight: 600,
  background: '#14161a',
}

const TD: React.CSSProperties = {
  padding: '8px 12px',
  borderTop: '1px solid #2a2e35',
  color: '#e8eaed',
}

const BUTTON: React.CSSProperties = {
  background: '#2b4a8c',
  color: '#fff',
  border: 'none',
  borderRadius: 7,
  padding: '7px 14px',
  fontSize: 12.5,
  fontWeight: 600,
  cursor: 'pointer',
  fontFamily: 'system-ui, sans-serif',
}

const KLEINER_BUTTON: React.CSSProperties = {
  ...BUTTON,
  padding: '4px 10px',
  fontSize: 11.5,
  background: '#23262c',
  border: '1px solid #2a2e35',
  borderRadius: 6,
  color: '#c9cdd3',
}

const SELECT: React.CSSProperties = {
  background: '#14161a',
  color: '#e8eaed',
  border: '1px solid #2a2e35',
  borderRadius: 6,
  padding: '5px 8px',
  fontSize: 12,
  cursor: 'pointer',
  fontFamily: 'system-ui, sans-serif',
}

const HINWEIS: React.CSSProperties = {
  fontSize: 11.5,
  color: '#8a919c',
  lineHeight: 1.5,
}

const ROLLEN_LABEL: Record<string, string> = {
  owner: 'Owner (alles)',
  admin: 'Admin (alles ausser User-Verwaltung)',
  compliance_officer: 'Compliance Officer (Compliance-Config editieren)',
  developer: 'Developer (Apps bauen)',
  viewer: 'Viewer (nur lesen)',
  member: 'Member (Legacy)',
  user: 'User (Standard-Mitglied)',
}

const ROLLEN_BADGE: Record<string, { bg: string; fg: string }> = {
  owner: { bg: '#42351d', fg: '#f3c15f' },
  admin: { bg: '#1e3a5f', fg: '#7ab5ff' },
  compliance_officer: { bg: '#1e3f29', fg: '#8fe3a1' },
  developer: { bg: '#3f2e1e', fg: '#ffb567' },
  viewer: { bg: '#23262c', fg: '#9aa0a6' },
  member: { bg: '#23262c', fg: '#9aa0a6' },
  user: { bg: '#2f3b2a', fg: '#b9d98f' },
}

/** Status-Badges (Konzept 15.6.1): aktiv gruen, eingeladen gelb,
 *  abgelaufen grau, widerrufen rot, gesperrt orange. */
const STATUS_BADGE: Record<string, { bg: string; fg: string; text: string }> = {
  aktiv: { bg: 'rgba(80,160,90,.16)', fg: '#8fe3a1', text: '● aktiv' },
  eingeladen: { bg: 'rgba(243,193,95,.15)', fg: '#f3c15f', text: '◌ eingeladen' },
  abgelaufen: { bg: 'rgba(138,145,156,.14)', fg: '#9aa0a6', text: '◌ abgelaufen' },
  widerrufen: { bg: 'rgba(255,120,120,.14)', fg: '#ff8a8a', text: '✕ widerrufen' },
  gesperrt: { bg: 'rgba(255,150,70,.15)', fg: '#ffb567', text: '‖ gesperrt' },
}

function rolleChip(rolle: string): React.ReactNode {
  const s = ROLLEN_BADGE[rolle] ?? ROLLEN_BADGE.viewer
  return (
    <span style={{
      display: 'inline-block', padding: '2px 10px', borderRadius: 20,
      fontSize: 11.5, fontWeight: 600, background: s.bg, color: s.fg,
    }}>{rolle === 'owner' ? '👑 ' : ''}{rolle}</span>
  )
}

function statusBadge(status: string): React.ReactNode {
  const s = STATUS_BADGE[status] ?? STATUS_BADGE.eingeladen
  return (
    <span data-testid="ws-member-status-badge" style={{
      display: 'inline-block', padding: '2px 10px', borderRadius: 20,
      fontSize: 11.5, fontWeight: 600, background: s.bg, color: s.fg,
    }}>{s.text}</span>
  )
}

/** Guentigkeit-Anzeige fuer eingeladene Members (Konzept 15.6.1). */
function ablaufHinweis(m: DelegationsMember): string {
  if (m.status !== 'eingeladen' || !m.invite_expires_at) return ''
  const ms = new Date(m.invite_expires_at).getTime() - Date.now()
  if (!Number.isFinite(ms)) return ''
  const stunden = Math.max(0, Math.floor(ms / 3600000))
  if (stunden === 0) return ' — läuft ab in <1h'
  return ` — läuft ab in ${stunden}h`
}

// ------------------------------------------------------------------ Komponente

export default function WorkspaceMembers({ workspaceId }: { workspaceId: string }) {
  const [daten, setDaten] = useState<MembersRollenAntwort | null>(null)
  const [laedt, setLaedt] = useState(true)
  const [fehler, setFehler] = useState<string | null>(null)
  const [busyId, setBusyId] = useState<string | null>(null)
  const [modalOffen, setModalOffen] = useState(false)
  const [info, setInfo] = useState<string | null>(null)

  const laden = useCallback(async () => {
    setLaedt(true)
    setFehler(null)
    try {
      const d = await api.workspaceMembersRollen(workspaceId)
      setDaten(d)
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
    } finally {
      setLaedt(false)
    }
  }, [workspaceId])

  useEffect(() => { void laden() }, [laden])

  const rolleAendern = async (memberId: string, rolle: string) => {
    setBusyId(memberId)
    setFehler(null)
    try {
      await api.workspaceRolleDelegieren(workspaceId, memberId, rolle)
      await laden()
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
    } finally {
      setBusyId(null)
    }
  }

  const resendEinladung = async (m: DelegationsMember) => {
    const ziel = m.membership_id || m.user_id
    setBusyId(ziel)
    setFehler(null); setInfo(null)
    try {
      await api.workspaceInviteResend(workspaceId, ziel)
      setInfo('Einladung erneut gesendet (frischer 72h-Token).')
      await laden()
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
    } finally {
      setBusyId(null)
    }
  }

  const widerrufen = async (m: DelegationsMember) => {
    setBusyId(m.user_id)
    setFehler(null); setInfo(null)
    try {
      await api.workspaceMemberWiderrufen(workspaceId, m.user_id)
      setInfo('Einladung widerrufen.')
      await laden()
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
    } finally {
      setBusyId(null)
    }
  }

  const onInviteErfolg = (member: WorkspaceMemberDTO) => {
    setInfo(`Einladung an ${member.email} gesendet (72h gültig, Rolle: ${member.role}).`)
    void laden()
  }

  const istOwner = daten?.ist_owner === true
  const meineRolle = (daten?.meine_rolle ?? (istOwner ? 'owner' : '')) as WorkspaceRole
  const kannEinladen = daten?.kann_einladen === true
    || istOwner
    || meineRolle === 'admin'
  const members = daten?.members ?? []
  const laeuft = (ziel: string | null | undefined) =>
    ziel != null && busyId === ziel

  return (
    <div style={KARTE} data-testid="workspace-members">
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 12, flexWrap: 'wrap' }}>
        <div>
          <div style={{ fontSize: 14.5, fontWeight: 700 }}>
            👥 Mitglieder &amp; Rollen-Delegation {daten?.workspace_name ? `— ${daten.workspace_name}` : ''}
          </div>
          <div style={HINWEIS}>
            {istOwner
              ? 'Du bist Workspace-Owner — lade Kollegen ein und delegiere Rollen.'
              : kannEinladen
                ? 'Du darfst Mitglieder in diesen Workspace einladen.'
                : 'Rollen und Einladungen werden vom Workspace-Owner bzw. Admins verwaltet.'}
          </div>
        </div>
        <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          <button type="button" data-testid="workspace-members-reload" onClick={laden}
            style={{ ...KLEINER_BUTTON, opacity: laedt ? 0.6 : 1 }}>
            {laedt ? 'Lade…' : '↻ Aktualisieren'}
          </button>
          {kannEinladen && (
            <button type="button" data-testid="workspace-invite-btn"
              onClick={() => setModalOffen(true)}
              title="Neues Mitglied per E-Mail einladen (IDM JML-Join, 72h-Link)"
              style={BUTTON}>
              + User einladen
            </button>
          )}
        </div>
      </div>
      {(fehler || info) && (
        <div style={{ marginTop: 10 }}>
          {fehler && <div role="alert" style={{ color: '#ff8a8a', fontSize: 12.5 }} data-testid="ws-members-fehler">{fehler}</div>}
          {info && !fehler && <div style={{ color: '#8fe3a1', fontSize: 12.5 }} data-testid="ws-members-info">{info}</div>}
        </div>
      )}
      <div style={{ border: '1px solid #2a2e35', borderRadius: 8, overflow: 'auto', marginTop: 12 }}>
        <table style={TABELLE} data-testid="workspace-members-tabelle">
          <thead>
            <tr>
              <th style={TH}>Name</th>
              <th style={TH}>E-Mail</th>
              <th style={TH}>Rolle</th>
              <th style={TH}>Status</th>
              <th style={{ ...TH, textAlign: 'right' }}>Aktionen</th>
            </tr>
          </thead>
          <tbody>
            {members.map(m => {
              const istOwnerZeile = m.member_role === 'owner'
                    || m.user_id === daten?.owner_user_id
              const kannRolleAendern = istOwner && !istOwnerZeile
              const kannResend = kannEinladen
                && (m.status === 'eingeladen' || m.status === 'abgelaufen')
              const kannWiderrufen = kannEinladen
                && (m.status === 'eingeladen' || m.status === 'abgelaufen')
              const resendZiel = m.membership_id || m.user_id
              return (
                <tr key={m.membership_id || m.user_id} data-testid={`ws-deleg-member-${m.user_id}`}>
                  <td style={TD}>
                    {m.display_name ?? m.name ?? '—'}
                    {m.status === 'eingeladen'
                      ? <div style={{ ...HINWEIS, fontSize: 10.5 }}>eingeladen{ablaufHinweis(m)}</div> : null}
                  </td>
                  <td style={TD}>{m.email ?? '—'}</td>
                  <td style={TD}>{rolleChip(m.member_role)}</td>
                  <td style={TD}>{statusBadge(m.status)}</td>
                  <td style={{ ...TD, textAlign: 'right' }}>
                    <div style={{ display: 'flex', gap: 6, justifyContent: 'flex-end', alignItems: 'center' }}>
                      {kannRolleAendern ? (
                        <select
                          data-testid={`ws-deleg-rolle-${m.user_id}`}
                          value={ROLLEN_LABEL[m.member_role] ? m.member_role : 'member'}
                          disabled={laeuft(m.user_id)}
                          style={{ ...SELECT, opacity: laeuft(m.user_id) ? 0.6 : 1 }}
                          onChange={e => { void rolleAendern(m.user_id, e.target.value) }}
                        >
                          {['admin', 'compliance_officer', 'developer', 'viewer',
                            ...(!ROLLEN_LABEL[m.member_role] || m.member_role === 'member'
                              ? ['member'] : []),
                          ].map(r => (
                            <option key={r} value={r}>{ROLLEN_LABEL[r] ?? r}</option>
                          ))}
                        </select>
                      ) : (
                        <span style={{ color: '#6b7280', fontSize: 11.5 }}>
                          {istOwnerZeile ? 'fixiert' : 'nur Owner'}
                        </span>
                      )}
                      {kannResend && (
                        <button type="button" data-testid={`ws-resend-${m.user_id}`}
                          disabled={laeuft(resendZiel)}
                          title="Frischen 72h-Token erzeugen und E-Mail erneut senden"
                          style={{ ...KLEINER_BUTTON, opacity: laeuft(resendZiel) ? 0.5 : 1 }}
                          onClick={() => { void resendEinladung(m) }}>
                          Erneut senden
                        </button>
                      )}
                      {kannWiderrufen && (
                        <button type="button" data-testid={`ws-revoke-${m.user_id}`}
                          disabled={laeuft(m.user_id)}
                          title="Einladung widerrufen (Token wird ungueltig)"
                          style={{ ...KLEINER_BUTTON, color: '#ff8a8a', borderColor: 'rgba(255,120,120,.45)', opacity: laeuft(m.user_id) ? 0.5 : 1 }}
                          onClick={() => { void widerrufen(m) }}>
                          Widerrufen
                        </button>
                      )}
                    </div>
                  </td>
                </tr>
              )
            })}
            {members.length === 0 && !laedt && (
              <tr><td colSpan={5} style={{ ...TD, color: '#8a919c' }}>
                Noch keine weiteren Mitglieder — lade User über „+ User einladen“ ein.
              </td></tr>
            )}
          </tbody>
        </table>
      </div>
      <div style={{ ...HINWEIS, marginTop: 8 }}>
        owner = alles · admin = alles ausser User-Verwaltung ·
        user = Standard-Mitglied · compliance_officer = Compliance-Config
        editieren · developer = Apps bauen · viewer = nur lesen. Einladungen
        laufen über das zentrale Julyve IDM (JML-Join) und sind 72 Stunden
        gültig. Rollen-Änderungen werden pseudonymisiert auditiert.
      </div>

      <WorkspaceInviteModal
        workspaceId={workspaceId}
        workspaceName={daten?.workspace_name ?? null}
        callerRole={meineRolle === 'admin' ? 'admin' : 'owner'}
        offen={modalOffen && kannEinladen}
        onClose={() => setModalOffen(false)}
        onErfolg={onInviteErfolg}
      />
    </div>
  )
}

/** Die Anzeige muss die Minifizierung ueberleben (Verifikation grept dist). */
WorkspaceMembers.displayName = 'WorkspaceMembers'
