// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

/**
 * WorkspaceManagement (v008) — Workspace-Verwaltung im UserMenu-Modal-Flow.
 *
 * Drei Modal-Ebenen über dem UserMenu:
 *  1. Workspace-Liste: alle Workspaces des Users mit Rolle, Tier, Node-Count;
 *     je Zeile 'Mitglieder verwalten' (👥) und 'Workspace löschen' (🗑, nur
 *     eigene Workspaces, niemals der Public Workspace).
 *  2. 'Neuer Workspace': Name + Tier-Auswahl (starter/pro/enterprise) →
 *     POST /api/workspaces (legt Registry + Data-Schema + Owner-Membership an).
 *  3. Löschen: Bestätigungs-Dialog 'Alle Daten gehen verloren!' mit
 *     Workspace-Name-Tipp-Doppel-Check → DELETE /api/workspaces/{id}.
 *  4. Mitglieder: Liste mit Rollen-Dropdown, Einladen (E-Mail + Rolle),
 *     Entfernen.
 */
import { useCallback, useEffect, useRef, useState } from 'react'
import {
  api, type AuthUser, type WorkspaceListItem,
  type WorkspaceMember, type WorkspaceMembersAntwort,
} from './api'
import {
  ACTIVE_WS_KEY, aktiveWorkspaceId, setzeAktivenWorkspace,
  WORKSPACE_CHANGED_EVENT,
} from './UserMenu'

// ---------------------------------------------------------------- Look
const OVERLAY: React.CSSProperties = {
  position: 'fixed', inset: 0, zIndex: 2000, background: 'rgba(0,0,0,0.55)',
  display: 'flex', alignItems: 'center', justifyContent: 'center',
}
const MODAL: React.CSSProperties = {
  background: '#1b1e25', border: '1px solid #2a2e35', borderRadius: 10,
  boxShadow: '0 12px 40px rgba(0,0,0,0.6)', padding: 18, width: 'min(760px, 92vw)',
  maxHeight: '86vh', overflowY: 'auto',
  fontFamily: 'system-ui, sans-serif',
}
const TITEL: React.CSSProperties = {
  fontSize: 15, fontWeight: 700, color: '#e8eaed', margin: 0,
  display: 'flex', alignItems: 'center', gap: 8,
}
const BTN: React.CSSProperties = {
  background: '#2a3b52', color: '#e8eaed', border: '1px solid #3d5175',
  borderRadius: 6, padding: '6px 12px', fontSize: 12.5, cursor: 'pointer',
  fontFamily: 'system-ui, sans-serif', whiteSpace: 'nowrap',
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
const INPUT: React.CSSProperties = {
  background: '#23262c', color: '#e8eaed', border: '1px solid #2a2e35',
  borderRadius: 6, padding: '7px 10px', fontSize: 13, width: '100%',
  fontFamily: 'system-ui, sans-serif', boxSizing: 'border-box',
}
const SELECT: React.CSSProperties = {
  background: '#23262c', color: '#e8eaed', border: '1px solid #2a2e35',
  borderRadius: 6, padding: '6px 8px', fontSize: 12.5, cursor: 'pointer',
  fontFamily: 'system-ui, sans-serif',
}
const TABELLE: React.CSSProperties = {
  width: '100%', borderCollapse: 'collapse', fontSize: 12.5,
}
const TH: React.CSSProperties = {
  textAlign: 'left', padding: '6px 10px', color: '#9aa0a6', fontWeight: 600,
  borderBottom: '1px solid #2a2e35', whiteSpace: 'nowrap',
}
const TD: React.CSSProperties = {
  padding: '7px 10px', borderBottom: '1px solid #1e2128', color: '#e8eaed',
}
const BADGE: React.CSSProperties = {
  fontSize: 9.5, color: '#9aa0a6', border: '1px solid #3d5175',
  borderRadius: 4, padding: '1px 5px', whiteSpace: 'nowrap' as const,
}
const SCHLIESSEN_TOPF: React.CSSProperties = {
  display: 'flex', justifyContent: 'flex-end', paddingBottom: 8,
}

const TIER_LABEL: Record<string, string> = {
  starter: 'Starter', pro: 'Pro', enterprise: 'Enterprise',
  public: 'Public', trial: 'Trial',
}
const ROLLEN = ['admin', 'member', 'viewer']

function tierBadge(tier: string): JSX.Element {
  const farbe = tier === 'public' ? '#e8b45a'
    : tier === 'enterprise' ? '#22c55e' : tier === 'pro' ? '#9aa0f0' : '#9aa0a6'
  return <span style={{ ...BADGE, color: farbe }}>
    {TIER_LABEL[tier] ?? tier}
  </span>
}

/// Fehlerstatus-Auskopplung: Message aus Error lesen.
function msgVon(e: unknown): string {
  return e instanceof Error ? e.message : String(e)
}

// ================================================================ Listemodal

export function WorkspaceVerwaltungsModal({ user, onClose }: {
  user: AuthUser
  onClose: () => void
}) {
  const [liste, setListe] = useState<WorkspaceListItem[]>([])
  const [geladen, setGeladen] = useState(false)
  const [neuFormOffen, setNeuFormOffen] = useState(false)
  const [loeschZiel, setLoeschZiel] = useState<WorkspaceListItem | null>(null)
  const [mitgliederZiel, setMitgliederZiel] = useState<WorkspaceListItem | null>(null)
  const [fehler, setFehler] = useState<string | null>(null)
  // Etwas wurde erstellt/geloescht: beim Schliessen EINMAL reloaden — das
  // aktualisiert Switcher/Alle-Listen. WAEHREND das Modal offen ist KEIN
  // WORKSPACE_CHANGED_EVENT dispatchen (App.tsx laedt darauf komplett neu und
  // wuerde das Modal unmounten).
  const hatGeaendert = useRef(false)

  const laden = useCallback(async () => {
    try {
      const r = await api.workspacesListe()
      setListe(r.workspaces ?? [])
      setFehler(null)
    } catch (e) {
      setFehler(`Laden fehlgeschlagen: ${msgVon(e)}`)
    } finally {
      setGeladen(true)
    }
  }, [])

  useEffect(() => { void laden() }, [laden])

  const schliessen = () => {
    const changed = hatGeaendert.current
    onClose()
    if (changed) {
      try { window.dispatchEvent(new Event(WORKSPACE_CHANGED_EVENT)) } catch { /* egal */ }
      window.location.reload()
    }
  }

  return (
    <div style={OVERLAY} data-testid="ws-verwaltung-overlay"
      onClick={e => { if (e.target === e.currentTarget) schliessen() }}>
      <div style={MODAL} data-testid="ws-verwaltung-modal">
        <div style={SCHLIESSEN_TOPF}>
          <button type="button" data-testid="ws-verwaltung-schliessen"
            onClick={schliessen} style={{ ...BTN_GEFAHR, color: '#9aa0a6', borderColor: '#2a2e35' }}>✕ Schließen</button>
        </div>
        <h2 style={TITEL}>🏢 Workspaces verwalten</h2>
        <p style={{ color: '#9aa0a6', fontSize: 11.5, margin: '4px 0 12px' }}>
          Eingeloggter User wird als Owner (admin) registriert. Löschen geht
          endgültig — Data-Schema (DROP CASCADE), Memberships und Vorlagen.
        </p>

        <div style={{ display: 'flex', gap: 8, marginBottom: 10 }}>
          <button type="button" data-testid="ws-neu-btn"
            onClick={() => setNeuFormOffen(o => !o)} style={BTN_PRIMAER}>
            ＋ Neuer Workspace
          </button>
          <button type="button" data-testid="ws-liste-neuladen"
            onClick={() => void laden()} style={BTN}>⟳ Aktualisieren</button>
        </div>

        {neuFormOffen && (
          <WorkspaceNeuForm
            onErstellt={ws => {
              setNeuFormOffen(false)
              setzeAktivenWorkspace(ws.id)
              hatGeaendert.current = true
              void laden()
            }}
            onAbbrechen={() => setNeuFormOffen(false)}
          />
        )}

        {fehler && (
          <div data-testid="ws-verwaltung-fehler" style={{
            color: '#f28b82', fontSize: 12, padding: '6px 0',
          }}>{fehler}</div>
        )}

        <table style={TABELLE} data-testid="ws-verwaltung-liste">
          <thead>
            <tr>
              <th style={TH}>Workspace</th>
              <th style={TH}>Rolle</th>
              <th style={TH}>Tier</th>
              <th style={TH}>Nodes</th>
              <th style={TH}>Aktionen</th>
            </tr>
          </thead>
          <tbody>
            {geladen && liste.length === 0 && (
              <tr><td style={{ ...TD, color: '#6b7280' }} colSpan={5}>
                Noch keine Workspaces.
              </td></tr>
            )}
            {liste.map(w => {
              const istOwner = (w.owner_user_id ?? '') === user.id
              const istPublic = w.tier === 'public'
              return (
                <tr key={w.id} data-testid={`ws-zeile-${w.id}`}>
                  <td style={TD}>
                    <span style={{ fontWeight: 600 }}>
                      {w.name}
                    </span>
                    {istPublic && <span data-testid="ws-public-badge"
                      style={{ ...BADGE, color: '#e8b45a', marginLeft: 6 }}>read-only</span>}
                    <div style={{ color: '#6b7280', fontSize: 10.5, fontFamily: 'monospace' }}>
                      {w.schema_name ?? w.id.slice(0, 8)}
                    </div>
                  </td>
                  <td style={TD}>{w.role ?? '-'}</td>
                  <td style={TD}>{tierBadge(w.tier)}</td>
                  <td style={TD} data-testid={`ws-nodes-${w.id}`}>{w.node_count}</td>
                  <td style={TD}>
                    <div style={{ display: 'flex', gap: 6 }}>
                      <button type="button" title="Mitglieder verwalten"
                        data-testid={`ws-mitglieder-${w.id}`}
                        onClick={() => setMitgliederZiel(w)} style={BTN}>👥 Mitglieder</button>
                      {istOwner && !istPublic && (
                        <button type="button" title="Workspace löschen"
                          data-testid={`ws-loeschen-${w.id}`}
                          onClick={() => setLoeschZiel(w)} style={BTN_GEFAHR}>🗑 Löschen</button>
                      )}
                    </div>
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>

        {mitgliederZiel && (
          <MitgliederModal
            workspace={mitgliederZiel}
            user={user}
            onClose={() => setMitgliederZiel(null)}
          />
        )}
        {loeschZiel && (
          <WorkspaceLoeschDialog
            workspace={loeschZiel}
            onGeloescht={wsId => {
              setLoeschZiel(null)
              hatGeaendert.current = true
              // Aktiven Workspace korrigieren, wenn es der geloeschte war
              // (Reload + Event beim Schliessen des Modals).
              try {
                if (aktiveWorkspaceId() === wsId) {
                  const rest = liste.filter(x => x.id !== wsId && x.tier !== 'public')
                  if (rest.length > 0) setzeAktivenWorkspace(rest[0].id)
                  else window.localStorage.removeItem(ACTIVE_WS_KEY)
                }
              } catch { /* egal */ }
              void laden()
            }}
            onAbbrechen={() => setLoeschZiel(null)}
          />
        )}
      </div>
    </div>
  )
}

// ================================================================ Neuer Workspace

export function WorkspaceNeuForm({ onErstellt, onAbbrechen }: {
  onErstellt: (ws: { id: string; name: string }) => void
  onAbbrechen?: () => void
}) {
  const [name, setName] = useState('')
  const [tier, setTier] = useState('starter')
  const [beschaeftigt, setBeschaeftigt] = useState(false)
  const [fehler, setFehler] = useState<string | null>(null)

  const erstellen = () => {
    if (!name.trim()) {
      setFehler('Bitte einen Workspace-Namen angeben')
      return
    }
    setBeschaeftigt(true)
    setFehler(null)
    void (async () => {
      try {
        const ws = await api.workspaceErstellen(name.trim(), tier)
        onErstellt?.(ws)
      } catch (e) {
        setFehler(`Erstellen fehlgeschlagen: ${msgVon(e)}`)
      } finally {
        setBeschaeftigt(false)
      }
    })()
  }

  return (
    <div data-testid="ws-neu-form" style={{
      background: '#23262c', border: '1px solid #2a2e35', borderRadius: 8,
      padding: 12, marginBottom: 12,
    }}>
      <div style={{ fontSize: 12.5, fontWeight: 600, marginBottom: 8 }}>
        Neuen Workspace erstellen
      </div>
      <div style={{ display: 'flex', gap: 8, alignItems: 'flex-end', flexWrap: 'wrap' }}>
        <label style={{ flex: '1 1 220px', color: '#9aa0a6', fontSize: 11 }}>
          Name
          <input style={INPUT} data-testid="ws-neu-name" value={name}
            placeholder="z.B. Projekt Phoenix"
            onChange={e => setName(e.target.value)} />
        </label>
        <label style={{ color: '#9aa0a6', fontSize: 11 }}>
          Tier
          <select style={SELECT} data-testid="ws-neu-tier" value={tier}
            onChange={e => setTier(e.target.value)}>
            <option value="starter">Starter</option>
            <option value="pro">Pro</option>
            <option value="enterprise">Enterprise</option>
          </select>
        </label>
        <button type="button" data-testid="ws-neu-erstellen"
          disabled={beschaeftigt || !name.trim()}
          onClick={erstellen} style={BTN_PRIMAER}>
          {beschaeftigt ? '⏳ Erstelle…' : '✅ Erstellen'}
        </button>
        {onAbbrechen && (
          <button type="button" data-testid="ws-neu-abbrechen"
            onClick={onAbbrechen} style={BTN}>Abbrechen</button>
        )}
      </div>
      {fehler && (
        <div data-testid="ws-neu-fehler" style={{
          color: '#f28b82', fontSize: 11.5, marginTop: 8,
        }}>{fehler}</div>
      )}
    </div>
  )
}

// ================================================================ Löschen-Bestätigung

export function WorkspaceLoeschDialog({ workspace, onGeloescht, onAbbrechen }: {
  workspace: WorkspaceListItem
  onGeloescht: (workspaceId: string) => void
  onAbbrechen: () => void
}) {
  const [text, setText] = useState('')
  const [beschaeftigt, setBeschaeftigt] = useState(false)
  const [fehler, setFehler] = useState<string | null>(null)
  const bestaetigt = text === workspace.name

  const loeschen = () => {
    if (!bestaetigt || beschaeftigt) return
    setBeschaeftigt(true)
    setFehler(null)
    void (async () => {
      try {
        await api.workspaceLoeschen(workspace.id)
        onGeloescht?.(workspace.id)
      } catch (e) {
        setFehler(`Löschen fehlgeschlagen: ${msgVon(e)}`)
        setBeschaeftigt(false)
      }
    })()
  }

  return (
    <div style={OVERLAY} data-testid="ws-loesch-overlay"
      onClick={e => { if (e.target === e.currentTarget && onAbbrechen) onAbbrechen() }}>
      <div style={{ ...MODAL, width: 'min(520px, 92vw)' }} data-testid="ws-loesch-modal">
        <h2 style={{ ...TITEL, color: '#f28b82' }}>⚠️ Workspace löschen</h2>
        <p style={{ color: '#e8b45a', fontSize: 12.5, fontWeight: 600, margin: '8px 0' }}>
          Alle Daten gehen verloren!
        </p>
        <p style={{ color: '#9aa0a6', fontSize: 11.5, marginTop: 0 }}>
          Der Workspace <strong style={{ color: '#e8eaed' }}>{workspace.name}</strong>{' '}
          ({workspace.node_count} Nodes) samt gesamtem Data-Schema
          {' '}(<code style={{ fontFamily: 'monospace' }}>{workspace.schema_name}</code>),
          allen Memberships und Chat-Verläufen wird ENDGÜLTIG gelöscht.
        </p>
        <label style={{ color: '#9aa0a6', fontSize: 11, display: 'block' }}>
          Workspace-Name eingeben zum Bestätigen
          <input style={INPUT} data-testid="ws-loesch-name-input" value={text}
            placeholder={workspace.name}
            onChange={e => setText(e.target.value)} />
        </label>
        {fehler && (
          <div data-testid="ws-loesch-fehler" style={{
            color: '#f28b82', fontSize: 11.5, marginTop: 8,
          }}>{fehler}</div>
        )}
        <div style={{ display: 'flex', gap: 8, marginTop: 12, justifyContent: 'flex-end' }}>
          <button type="button" data-testid="ws-loesch-abbrechen"
            onClick={onAbbrechen} style={BTN}>Abbrechen</button>
          <button type="button" data-testid="ws-loesch-bestaetigen"
            disabled={!bestaetigt || beschaeftigt}
            onClick={loeschen}
            style={{ ...BTN_PRIMAER, background: bestaetigt ? '#e05252' : '#5f2f33',
                     color: '#fff', borderColor: bestaetigt ? '#e05252' : '#5f2f33' }}>
            {beschaeftigt ? '⏳ Lösche…' : '🗑 Endgültig löschen'}
          </button>
        </div>
      </div>
    </div>
  )
}

// ================================================================ Mitglieder

function RolleBadge({ status }: { status: string }) {
  const aktiv = status === 'aktiv'
  return <span style={{
    ...BADGE, color: aktiv ? '#7ee08a' : '#e8b45a',
    borderColor: aktiv ? '#2e7d32' : '#5c4b2b',
  }}>{aktiv ? 'aktiv' : 'eingeladen'}</span>
}

export function MitgliederModal({ workspace, user, onClose }: {
  workspace: WorkspaceListItem
  user: AuthUser
  onClose: () => void
}) {
  const [members, setMembers] = useState<WorkspaceMember[]>([])
  const [geladen, setGeladen] = useState(false)
  const [email, setEmail] = useState('')
  const [rolle, setRolle] = useState('member')
  const [status, setStatus] = useState<{ ok: boolean; text: string } | null>(null)
  const [istAdmin, setIstAdmin] = useState(false)

  const laden = useCallback(async () => {
    try {
      const r: WorkspaceMembersAntwort = await api.workspaceMgmtMembers(workspace.id)
      setMembers(r.members ?? [])
      setGeladen(true)
      // Admin-Status aus der eigenen Membership-Zeile ableiten (kein 403-Raten).
      setIstAdmin(workspace.role === 'admin' || workspace.owner_user_id === user.id)
    } catch (e) {
      setStatus({ ok: false, text: `Laden fehlgeschlagen: ${msgVon(e)}` })
      setGeladen(true)
    }
  }, [workspace.id, workspace.role, workspace.owner_user_id, user.id])

  useEffect(() => { void laden() }, [laden])

  const einladen = () => {
    if (!email.trim()) {
      setStatus({ ok: false, text: 'Bitte eine E-Mail angeben' })
      return
    }
    void (async () => {
      try {
        const r = await api.workspaceMgmtInvite(workspace.id, email.trim(), rolle)
        setStatus({
          ok: true,
          text: r.status === 'eingeladen'
            ? `✅ ${email} als ${rolle} eingeladen${r.user_id ? ' (Registrierung offen)' : ''}`
            : `✅ ${email} als ${rolle} hinzugefügt`,
        })
        setEmail('')
        await laden()
        setTimeout(() => setStatus(null), 4000)
      } catch (e) {
        setStatus({ ok: false, text: `Einladen fehlgeschlagen: ${msgVon(e)}` })
      }
    })()
  }

  const rolleAendern = (userId: string, neueRolle: string) => {
    void (async () => {
      try {
        await api.workspaceMgmtRolle(workspace.id, userId, neueRolle)
        setStatus({ ok: true, text: '✅ Rolle aktualisiert' })
        await laden()
        setTimeout(() => setStatus(null), 3000)
      } catch (e) {
        setStatus({ ok: false, text: `Rolle ändern fehlgeschlagen: ${msgVon(e)}` })
        await laden()
      }
    })()
  }

  const entfernen = (userId: string) => {
    void (async () => {
      try {
        await api.workspaceMgmtMitgliedEntfernen(workspace.id, userId)
        setStatus({ ok: true, text: '✅ Mitglied entfernt' })
        await laden()
        setTimeout(() => setStatus(null), 3000)
      } catch (e) {
        setStatus({ ok: false, text: `Entfernen fehlgeschlagen: ${msgVon(e)}` })
      }
    })()
  }

  return (
    <div style={OVERLAY} data-testid="ws-mitglieder-overlay"
      onClick={e => { if (e.target === e.currentTarget) onClose() }}>
      <div style={{ ...MODAL, width: 'min(680px, 92vw)' }} data-testid="ws-mitglieder-modal">
        <div style={SCHLIESSEN_TOPF}>
          <button type="button" data-testid="ws-mitglieder-schliessen"
            onClick={onClose}
            style={{ ...BTN_GEFAHR, color: '#9aa0a6', borderColor: '#2a2e35' }}>✕ Schließen</button>
        </div>
        <h2 style={TITEL}>👥 Mitglieder — {workspace.name}</h2>
        <p style={{ color: '#9aa0a6', fontSize: 11.5, margin: '4px 0 12px' }}>
          Rollen: admin (verwalten), member (arbeiten), viewer (lesen).
        </p>

        {istAdmin && (
          <div data-testid="ws-invite-form" style={{
            background: '#23262c', border: '1px solid #2a2e35', borderRadius: 8,
            padding: 10, marginBottom: 12,
          }}>
            <div style={{ display: 'flex', gap: 8, alignItems: 'flex-end', flexWrap: 'wrap' }}>
              <label style={{ flex: '1 1 200px', color: '#9aa0a6', fontSize: 11 }}>
                E-Mail
                <input style={INPUT} data-testid="ws-invite-email" value={email}
                  placeholder="user@example.com"
                  onChange={e => setEmail(e.target.value)} />
              </label>
              <label style={{ color: '#9aa0a6', fontSize: 11 }}>
                Rolle
                <select style={SELECT} data-testid="ws-invite-role" value={rolle}
                  onChange={e => setRolle(e.target.value)}>
                  {ROLLEN.map(r => <option key={r} value={r}>{r}</option>)}
                </select>
              </label>
              <button type="button" data-testid="ws-invite-btn" onClick={einladen}
                style={BTN_PRIMAER}>＋ Einladen</button>
            </div>
          </div>
        )}

        {status && (
          <div data-testid="ws-mitglieder-status" style={{
            fontSize: 12, padding: '5px 8px', borderRadius: 4, marginBottom: 8,
            background: status.ok ? '#12331a' : '#2b1717',
            color: status.ok ? '#7ee08a' : '#f28b82',
            border: `1px solid ${status.ok ? '#2e7d32' : '#5c2b2b'}`,
          }}>{status.text}</div>
        )}

        <table style={TABELLE} data-testid="ws-mitglieder-liste">
          <thead>
            <tr>
              <th style={TH}>Mitglied</th>
              <th style={TH}>Rolle</th>
              <th style={TH}>Status</th>
              {istAdmin && <th style={TH}>Aktionen</th>}
            </tr>
          </thead>
          <tbody>
            {geladen && members.length === 0 && (
              <tr><td style={{ ...TD, color: '#6b7280' }} colSpan={4}>
                Keine Mitglieder gefunden.
              </td></tr>
            )}
            {members.map(m => {
              const istBesitzer = m.user_id === workspace.owner_user_id
              return (
                <tr key={m.user_id} data-testid={`ws-mitglied-zeile-${m.user_id}`}>
                  <td style={TD}>
                    <div style={{ fontWeight: 600 }}>
                      {m.display_name ?? m.name ?? m.email ?? m.user_id.slice(0, 8)}
                      {istBesitzer && (
                        <span style={{ ...BADGE, color: '#4c8bf5', marginLeft: 6 }}>Owner</span>
                      )}
                    </div>
                    <div style={{ color: '#6b7280', fontSize: 10.5 }}>
                      {m.email ?? ''}
                    </div>
                  </td>
                  <td style={TD}>
                    {istAdmin && !istBesitzer ? (
                      <select style={SELECT}
                        data-testid={`ws-rolle-${m.user_id}`}
                        value={m.member_role}
                        onChange={e => rolleAendern(m.user_id, e.target.value)}>
                        {ROLLEN.map(r => <option key={r} value={r}>{r}</option>)}
                      </select>
                    ) : (
                      <span>{m.member_role}</span>
                    )}
                  </td>
                  <td style={TD}><RolleBadge status={m.status} /></td>
                  {istAdmin && (
                    <td style={TD}>
                      {!istBesitzer && m.user_id !== user.id && (
                        <button type="button" data-testid={`ws-mitglied-weg-${m.user_id}`}
                          onClick={() => entfernen(m.user_id)} style={BTN_GEFAHR}>✖ Entfernen</button>
                      )}
                    </td>
                  )}
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </div>
  )
}
