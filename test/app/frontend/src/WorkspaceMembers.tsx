// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

/**
 * WorkspaceMembers (Phase 3 Feature 5: Rollen-Delegation, OPTIONAL) —
 * Mitgliederliste MIT Rollen; der Owner kann Rollen an Workspace-Member
 * delegieren.
 *
 * Rollen (konzept 'Secure by Design' v1.1, Feature 5):
 *   owner              = alles (gebunden an workspaces.owner_user_id)
 *   admin              = alles ausser User-Verwaltung
 *   compliance_officer = Compliance-Config editieren
 *   developer          = Apps bauen
 *   viewer             = nur lesen
 *
 * OPTIONAL: sichtbar ab 2 Mitgliedern — bei nur 1 Member rendert die
 * Komponente NICHTS (Default bleibt 'Owner macht alles').
 *
 * API: GET /api/workspaces/members?workspace_id=... (listet Member mit
 * Rollen) + PUT /api/workspaces/members/{memberId}?workspace_id=...
 * (Rolle ändern — NUR Owner, Backend erzwingt 403 für andere).
 */

import { useCallback, useEffect, useState } from 'react'

import { api } from './api'

// ------------------------------------------------------------------ Typen

interface DelegationsMember {
  user_id: string
  email?: string | null
  name?: string | null
  user_rolle?: string | null
  member_role: string
  status: 'aktiv' | 'eingeladen'
  invited_at?: string | null
  accepted_at?: string | null
  api_keys_count?: number
  display_name?: string | null
}

interface MembersRollenAntwort {
  workspace_id: string
  workspace_name?: string | null
  owner_user_id: string
  ist_owner: boolean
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
}

const ROLLEN_BADGE: Record<string, { bg: string; fg: string }> = {
  owner: { bg: '#42351d', fg: '#f3c15f' },
  admin: { bg: '#1e3a5f', fg: '#7ab5ff' },
  compliance_officer: { bg: '#1e3f29', fg: '#8fe3a1' },
  developer: { bg: '#3f2e1e', fg: '#ffb567' },
  viewer: { bg: '#23262c', fg: '#9aa0a6' },
  member: { bg: '#23262c', fg: '#9aa0a6' },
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

// ------------------------------------------------------------------ Komponente

export default function WorkspaceMembers({ workspaceId }: { workspaceId: string }) {
  const [daten, setDaten] = useState<MembersRollenAntwort | null>(null)
  const [laedt, setLaedt] = useState(true)
  const [fehler, setFehler] = useState<string | null>(null)
  const [busyId, setBusyId] = useState<string | null>(null)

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

  // OPTIONAL-Regel: bei nur 1 Member (Default 'Owner macht alles')
  // rendert die Komponente NICHTS.
  if (daten !== null && daten.members.length < 2) return null
  if (daten === null && !laedt && fehler) return null

  const istOwner = daten?.ist_owner === true
  const members = daten?.members ?? []

  return (
    <div style={KARTE} data-testid="workspace-members">
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 12, flexWrap: 'wrap' }}>
        <div>
          <div style={{ fontSize: 14.5, fontWeight: 700 }}>
            👥 Rollen-Delegation {daten?.workspace_name ? `— ${daten.workspace_name}` : ''}
          </div>
          <div style={HINWEIS}>
            {istOwner
              ? 'Du bist Workspace-Owner — delegiere Rollen an Member.'
              : 'Rollen werden vom Workspace-Owner vergeben.'}
          </div>
        </div>
        <button type="button" data-testid="workspace-members-reload" onClick={laden}
          style={{ ...BUTTON, background: '#23262c', opacity: laedt ? 0.6 : 1 }}>
          {laedt ? 'Lade…' : '↻ Aktualisieren'}
        </button>
      </div>
      {fehler && <div style={{ color: '#ff8a8a', fontSize: 12.5, marginTop: 10 }}>{fehler}</div>}
      <div style={{ border: '1px solid #2a2e35', borderRadius: 8, overflow: 'auto', marginTop: 12 }}>
        <table style={TABELLE} data-testid="workspace-members-tabelle">
          <thead>
            <tr>
              <th style={TH}>Name</th>
              <th style={TH}>E-Mail</th>
              <th style={TH}>Rolle</th>
              <th style={TH}>Status</th>
              <th style={{ ...TH, textAlign: 'right' }}>Rolle ändern</th>
            </tr>
          </thead>
          <tbody>
            {members.map(m => {
              const istOwnerZeile = m.member_role === 'owner'
                    || m.user_id === daten?.owner_user_id
              return (
                <tr key={m.user_id} data-testid={`ws-deleg-member-${m.user_id}`}>
                  <td style={TD}>{m.display_name ?? m.name ?? '—'}</td>
                  <td style={TD}>{m.email ?? '—'}</td>
                  <td style={TD}>{rolleChip(m.member_role)}</td>
                  <td style={TD}>
                    {m.status === 'aktiv'
                      ? <span style={{ color: '#8fe3a1' }}>Aktiv</span>
                      : <span style={{ color: '#ffb567' }}>Eingeladen</span>}
                  </td>
                  <td style={{ ...TD, textAlign: 'right' }}>
                    {istOwner && !istOwnerZeile ? (
                      <select
                        data-testid={`ws-deleg-rolle-${m.user_id}`}
                        value={ROLLEN_LABEL[m.member_role] ? m.member_role : 'member'}
                        disabled={busyId === m.user_id}
                        style={{ ...SELECT, opacity: busyId === m.user_id ? 0.6 : 1 }}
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
                  </td>
                </tr>
              )
            })}
            {members.length === 0 && !laedt && (
              <tr><td colSpan={5} style={{ ...TD, color: '#8a919c' }}>
                Keine weiteren Members — lade User unter Workspace einladen.
              </td></tr>
            )}
          </tbody>
        </table>
      </div>
      <div style={{ ...HINWEIS, marginTop: 8 }}>
        owner = alles · admin = alles ausser User-Verwaltung ·
        compliance_officer = Compliance-Config editieren · developer =
        Apps bauen · viewer = nur lesen. Rollen-Änderungen werden
        pseudonymisiert auditiert.
      </div>
    </div>
  )
}

/** Die Anzeige muss die Minifizierung ueberleben (Verifikation grept dist). */
WorkspaceMembers.displayName = 'WorkspaceMembers'
