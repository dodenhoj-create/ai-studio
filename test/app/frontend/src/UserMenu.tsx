// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

/**
 * UserMenu + WorkspaceSwitcher (Multi-Tenant Phase 3, Task 3.3 + 3.4).
 *
 * UserMenu: Avatar-Button im TopNav → Dropdown
 *   Profil | API Keys | Workspace (nur Admin/Owner) | Abmelden
 * WorkspaceSwitcher: sichtbar, wenn der User in MEHREREN Workspaces ist —
 *   Auswahl setzt `ki-dev-active-workspace` (localStorage) und feuert
 *   'ki-workspace-changed' (TopNav/App listen) + Reload der Daten.
 *
 * Konzept (konzept_v006/04_multi_tenant.md §2.4): die Workspace-Auswahl ist
 * URL-verankert — Phase 4 (Global Search) verankert /w/{slug}/... in der URL;
 * bis dahin dient localStorage als Übergangsquelle (Task-Body 3.4) und der
 * Event 'ki-workspace-changed' triggert einen vollständigen Kontext-Reload,
 * damit Tab-Konflikte (zwei Tabs, zwei Workspaces) durch den Reload sichtbar
 * werden statt still falsch zu speichern.
 */

import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { api, clearAuthToken, type AuthUser } from './api'
// v008 Workspace-Management: Modal-Flow (Neu/Löschen/Mitglieder) aus dem Menü.
import { WorkspaceNeuForm, WorkspaceVerwaltungsModal } from './WorkspaceManagement'

export interface UserWorkspace {
  workspace_id: string
  workspace_name?: string | null
  role?: string
  tier?: string | null
}

/** localStorage-Key des aktiven Workspace (gleicher Key wie App/Settings). */
export const ACTIVE_WS_KEY = 'ki-dev-active-workspace'
/** Event bei Workspace-Wechsel (Kontext-Reload in allen Mount-Spots). */
export const WORKSPACE_CHANGED_EVENT = 'ki-workspace-changed'

export function aktiveWorkspaceId(): string {
  try { return localStorage.getItem(ACTIVE_WS_KEY) || '' } catch { return '' }
}

export function setzeAktivenWorkspace(workspaceId: string): void {
  try {
    if (workspaceId) localStorage.setItem(ACTIVE_WS_KEY, workspaceId)
    else localStorage.removeItem(ACTIVE_WS_KEY)
  } catch { /* egal */ }
}

function initialen(name: string): string {
  const teile = name.trim().split(/\s+/).filter(Boolean)
  if (teile.length === 0) return '?'
  if (teile.length === 1) return teile[0].slice(0, 2).toUpperCase()
  return (teile[0][0] + teile[teile.length - 1][0]).toUpperCase()
}

function userFarbe(name: string): string {
  let h = 0
  for (let i = 0; i < name.length; i++) h = (h * 31 + name.charCodeAt(i)) >>> 0
  return `hsl(${h % 360}, 65%, 55%)`
}

/**
 * PublicKopierenZeile (v008 §4.2): Zeile im Workspace-Switcher mit dem
 * 'In meinen Workspace kopieren'-Button für die Public-Vorlagen.
 * Sichtbar, wenn ein `tier='public'`-Workspace existiert UND der aktive
 * Workspace nicht selbst der Public Workspace ist (dort bleibt alles
 * read-only — Kopieren ZIELT immer in einen normalen Workspace).
 */
function PublicKopierenZeile({ workspaces, aktiverWs }: {
  workspaces: UserWorkspace[]
  aktiverWs: string
}) {
  const publicWs = useMemo(
    () => workspaces.find(w => w.tier === 'public') ?? null,
    [workspaces])
  const [status, setStatus] = useState<{ ok: boolean; text: string } | null>(null)
  const [beschaeftigt, setBeschaeftigt] = useState(false)

  if (!publicWs && !status) return null
  if (publicWs && aktiverWs === publicWs.workspace_id && !status) return null

  return (
    <div data-testid="public-clone-zeile" style={{
      borderTop: '1px solid #2a2e35', marginTop: 4, padding: '6px 12px',
    }}>
      <button
        type="button"
        data-testid="public-clone-btn"
        disabled={beschaeftigt || !publicWs}
        onClick={() => {
          if (!publicWs) return
          setBeschaeftigt(true)
          setStatus(null)
          void (async () => {
            try {
              const r = await api.publicClone(aktiverWs)
              setStatus({
                ok: true,
                text: r.kopiert > 0
                  ? `✅ ${r.kopiert} Vorlagen-Knoten (+${r.edges_kopiert} Kanten) kopiert`
                  : `✅ Vorlagen schon vorhanden — keine Duplikate erzeugt (übersprungen: ${r.bereits_vorhanden ?? 0})`,
              })
            } catch (e) {
              setStatus({
                ok: false,
                text: `Kopieren fehlgeschlagen: ${e instanceof Error ? e.message : String(e)}`,
              })
            } finally {
              setBeschaeftigt(false)
              setTimeout(() => setStatus(null), 5000)
            }
          })()
        }}
        style={{
          display: 'flex', width: '100%', alignItems: 'center', gap: 8,
          background: 'transparent', border: '1px solid #3d5175', borderRadius: 6,
          color: '#9dc0f0', padding: '6px 10px', fontSize: 12, cursor: 'pointer',
          fontFamily: 'system-ui, sans-serif', textAlign: 'left',
          opacity: beschaeftigt ? 0.6 : 1,
        }}
        title="Alle Vorlagen des Public Workspace als Kopie in diesen Workspace übertragen (Bestandsknoten bleiben unangetastet)"
      >
        <span>{beschaeftigt ? '⏳' : '📥'}</span>
        <span style={{ flex: 1 }}>Öffentliche Vorlagen in diesen Workspace kopieren</span>
      </button>
      {status && (
        <div data-testid="public-clone-status" style={{
          marginTop: 4, fontSize: 11, padding: '4px 8px', borderRadius: 4,
          background: status.ok ? '#12331a' : '#2b1717',
          color: status.ok ? '#7ee08a' : '#f28b82',
          border: `1px solid ${status.ok ? '#2e7d32' : '#5c2b2b'}`,
        }}>{status.text}</div>
      )}
    </div>
  )
}

/**
 * Workspace-Switcher (Task 3.4): Dropdown im TopNav NUR bei Multi-Workspace-
 * Usern (2+ Memberships). Zeigt Workspace-Name + Rolle; Wechsel → localStorage
 * + Event + optionaler onGeaendert-Callback (Daten-Reload).
 */
export function WorkspaceSwitcher(_props: { workspaces: UserWorkspace[]; onGeaendert?: (workspaceId: string) => void }) {
  // v009: Switcher ist ins UserMenu integriert. Backward-Compat-Stub.
  void _props
  return null
}

/**
 * UserMenu (Task 3.3): Avatar → Dropdown mit Profil | API Keys |
 * Workspace (nur wenn istAdmin) | Abmelden.
 *
 * istAdmin wird NICHT client-seitig geraten: die Workspace-Settings-Seite
 * liefert `ist_admin` aus dem Backend (Membership-Rolle). Ist der User in
 * mehreren Workspaces, reicht EIN Admin-Seat, um den Workspace-Punkt zu
 * zeigen — das Backend schützt jeden Endpoint einzeln (403 für Member).
 */
export function UserMenu({ user, workspaces }: {
  user: AuthUser
  workspaces: UserWorkspace[]
}) {
  const [offen, setOffen] = useState(false)
  const [istAdmin, setIstAdmin] = useState(false)
  const [wsVerwaltungOffen, setWsVerwaltungOffen] = useState(false)
  const [wsNeuOffen, setWsNeuOffen] = useState(false)
  const [aktivWs, setAktivWs] = useState<string>(() => aktiveWorkspaceId())
  const ref = useRef<HTMLDivElement | null>(null)

  const aktueller = useMemo(() => {
    const id = aktivWs || workspaces[0]?.workspace_id || ''
    return workspaces.find(w => w.workspace_id === id) ?? workspaces[0] ?? null
  }, [workspaces, aktivWs])

  const hatMehrere = workspaces.length >= 2

  const adminPruefen = useCallback(async () => {
    try {
      const wid = aktiveWorkspaceId() || workspaces[0]?.workspace_id || ''
      if (!wid) { setIstAdmin(false); return }
      const r = await api.workspaceInfo(wid)
      setIstAdmin(r.ist_admin === true)
    } catch {
      setIstAdmin(false)
    }
  }, [workspaces])

  useEffect(() => { void adminPruefen() }, [adminPruefen])

  useEffect(() => {
    const onWsChanged = () => setAktivWs(aktiveWorkspaceId())
    window.addEventListener(WORKSPACE_CHANGED_EVENT, onWsChanged)
    return () => window.removeEventListener(WORKSPACE_CHANGED_EVENT, onWsChanged)
  }, [])

  useEffect(() => {
    const onDocClick = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOffen(false)
    }
    document.addEventListener('mousedown', onDocClick)
    return () => document.removeEventListener('mousedown', onDocClick)
  }, [])

  const navigieren = (hash: string) => {
    setOffen(false)
    window.location.hash = hash
  }

  const abmelden = () => {
    setOffen(false)
    try { clearAuthToken() } catch { /* egal */ }
    try { window.location.href = '/api/auth/logout' } catch { /* egal */ }
  }

  const workspaceWechseln = (workspaceId: string) => {
    setAktivWs(workspaceId)
    setzeAktivenWorkspace(workspaceId)
    setOffen(false)
    window.dispatchEvent(new Event(WORKSPACE_CHANGED_EVENT))
    window.location.reload()
  }

  // "Workspace-Settings" entfernt (Duplikat von "Mitglieder & Rollen").
  const punkte: Array<{ label: string; hash: string; testid: string; zeige: boolean; icon: string }> = [
    { label: 'Profil', hash: '#/settings/profile', testid: 'usermenu-profil', zeige: true, icon: '👤' },
    { label: 'API Keys', hash: '#/settings/api-keys', testid: 'usermenu-api-keys', zeige: true, icon: '🔑' },
    { label: 'Mitglieder & Rollen', hash: '#/settings/workspace', testid: 'usermenu-workspace', zeige: istAdmin, icon: '👥' },
    { label: 'Abrechnung', hash: '#/settings/billing', testid: 'usermenu-billing', zeige: true, icon: '💳' },
  ]

  return (
    <div ref={ref} style={{ position: 'relative' }} data-testid="user-menu">
      <button
        type="button"
        data-testid="usermenu-btn"
        aria-expanded={offen}
        onClick={() => setOffen(o => !o)}
        style={{
          display: 'inline-flex', alignItems: 'center', gap: 8,
          background: 'transparent', border: 'none', cursor: 'pointer',
          color: '#e8eaed', fontFamily: 'system-ui, sans-serif', padding: 2,
        }}
        title={`${user.name} — ${user.email}${aktueller ? ` | ${aktueller.workspace_name ?? ''}` : ''}`}
      >
        <span style={{ position: 'relative' }}>
          <span style={{
            width: 26, height: 26, borderRadius: '50%',
            background: userFarbe(user.name), color: '#fff',
            fontSize: 11, fontWeight: 700,
            display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
          }}>{initialen(user.name)}</span>
          {aktueller && (
            <span data-testid="avatar-ws-badge" style={{
              position: 'absolute', bottom: -1, right: -1,
              width: 9, height: 9, borderRadius: '50%',
              background: `hsl(${Array.from(aktueller.workspace_name ?? aktueller.workspace_id).reduce((h, c) => (h * 31 + c.charCodeAt(0)) >>> 0, 0) % 360}, 70%, 50%)`,
              border: '2px solid #1a1d23',
            }} />
          )}
        </span>
        <span style={{ fontSize: 8, color: '#9aa0a6' }}>{offen ? '▲' : '▼'}</span>
      </button>
      {offen && (
        <div style={{
          position: 'absolute', top: 'calc(100% + 6px)', right: 0, zIndex: 1200,
          background: '#1b1e25', border: '1px solid #2a2e35', borderRadius: 8,
          minWidth: 240, maxWidth: 300, boxShadow: '0 8px 24px rgba(0,0,0,0.5)', overflow: 'hidden',
        }} data-testid="usermenu-dropdown">
          <div style={{
            padding: '8px 12px 6px', borderBottom: '1px solid #2a2e35',
          }}>
            <div style={{ fontSize: 12.5, fontWeight: 600 }}>{user.name}</div>
            <div style={{ fontSize: 11, color: '#9aa0a6', overflow: 'hidden', textOverflow: 'ellipsis' }}>
              {user.email}
            </div>
          </div>
          {/* Workspace-Block: Switcher + Neuer Workspace (v009 Refactoring). */}
          {aktueller && (
            <>
              <div style={{
                fontSize: 10, color: '#6b7280', padding: '6px 10px 2px',
                textTransform: 'uppercase', letterSpacing: 0.5,
              }}>Workspace</div>
              {hatMehrere ? (
                workspaces.map(w => {
                  const istPublic = w.tier === 'public'
                  const istAktiv = w.workspace_id === aktueller.workspace_id
                  return (
                    <button
                      key={w.workspace_id}
                      type="button"
                      data-testid={`ws-switcher-option-${w.workspace_id}`}
                      onClick={() => workspaceWechseln(w.workspace_id)}
                      style={{
                        display: 'flex', width: '100%', alignItems: 'center', gap: 8,
                        background: istAktiv ? '#23262c' : 'transparent',
                        border: 'none', color: '#e8eaed', textAlign: 'left',
                        padding: '7px 12px', fontSize: 12.5, cursor: 'pointer',
                        fontFamily: 'system-ui, sans-serif',
                        borderLeft: istAktiv ? '2px solid #4c8bf5' : '2px solid transparent',
                      }}
                      onMouseEnter={e => { if (!istAktiv) e.currentTarget.style.background = '#1f2228' }}
                      onMouseLeave={e => { if (!istAktiv) e.currentTarget.style.background = 'transparent' }}
                    >
                      <span style={{ color: istAktiv ? '#4c8bf5' : '#6b7280', fontSize: 10 }}>
                        {istAktiv ? '●' : '○'}
                      </span>
                      <span style={{ color: istPublic ? '#e8b45a' : '#6b7280' }}>
                        {istPublic ? '📦' : '🏢'}
                      </span>
                      <span style={{
                        flex: 1, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
                        fontWeight: istAktiv ? 600 : 400,
                      }}>
                        {w.workspace_name ?? w.workspace_id.slice(0, 8)}
                        {istPublic && (
                          <span data-testid="ws-public-readonly" style={{
                            fontSize: 9, color: '#9aa0a6', border: '1px solid #3d5175',
                            borderRadius: 3, padding: '0 4px', marginLeft: 6,
                          }}>read-only</span>
                        )}
                      </span>
                      <span style={{ fontSize: 10, color: '#9aa0a6' }}>{w.role ?? ''}</span>
                    </button>
                  )
                })
              ) : (
                <div style={{
                  display: 'flex', alignItems: 'center', gap: 8,
                  padding: '7px 12px', fontSize: 12.5, color: '#e8eaed',
                  fontFamily: 'system-ui, sans-serif',
                  borderLeft: '2px solid #4c8bf5',
                  background: '#23262c',
                }}>
                  <span style={{ color: '#4c8bf5', fontSize: 10 }}>●</span>
                  <span style={{ color: '#6b7280' }}>🏢</span>
                  <span style={{ flex: 1, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', fontWeight: 600 }}>
                    {aktueller.workspace_name ?? aktueller.workspace_id.slice(0, 8)}
                  </span>
                  <span style={{ fontSize: 10, color: '#9aa0a6' }}>{aktueller.role ?? ''}</span>
                </div>
              )}
              <PublicKopierenZeile workspaces={workspaces} aktiverWs={aktueller.workspace_id} />
              <button
                type="button"
                data-testid="usermenu-ws-neu"
                onClick={() => { setOffen(false); setWsNeuOffen(true) }}
                style={{
                  display: 'flex', width: '100%', alignItems: 'center', gap: 8,
                  background: 'transparent', border: 'none', color: '#9dc0f0',
                  textAlign: 'left', padding: '7px 12px', fontSize: 12.5,
                  cursor: 'pointer', fontFamily: 'system-ui, sans-serif',
                }}
                onMouseEnter={e => { e.currentTarget.style.background = '#1f2228' }}
                onMouseLeave={e => { e.currentTarget.style.background = 'transparent' }}
              >
                <span>➕</span>
                <span>Neuer Workspace</span>
              </button>
            </>
          )}

          {/* Trennlinie zwischen Workspace und Konto. */}
          <div style={{ borderTop: '1px solid #2a2e35' }} />

          {/* Konto-Menüpunkte. */}
          {punkte.filter(p => p.zeige).map(p => (
            <button
              key={p.testid}
              type="button"
              data-testid={p.testid}
              onClick={() => navigieren(p.hash)}
              style={{
                display: 'flex', width: '100%', alignItems: 'center', gap: 8,
                background: 'transparent', border: 'none', color: '#e8eaed',
                textAlign: 'left', padding: '8px 12px', fontSize: 12.5,
                cursor: 'pointer', fontFamily: 'system-ui, sans-serif',
              }}
              onMouseEnter={e => { e.currentTarget.style.background = '#23262c' }}
              onMouseLeave={e => { e.currentTarget.style.background = 'transparent' }}
            >
              <span>{p.icon}</span>
              <span>{p.label}</span>
            </button>
          ))}

          {/* Workspaces verwalten. */}
          <button
            type="button"
            data-testid="usermenu-ws-verwalten"
            onClick={() => { setOffen(false); setWsVerwaltungOffen(true) }}
            style={{
              display: 'flex', width: '100%', alignItems: 'center', gap: 8,
              background: 'transparent', border: 'none', color: '#e8eaed',
              textAlign: 'left', padding: '8px 12px', fontSize: 12.5,
              cursor: 'pointer', fontFamily: 'system-ui, sans-serif',
            }}
            onMouseEnter={e => { e.currentTarget.style.background = '#23262c' }}
            onMouseLeave={e => { e.currentTarget.style.background = 'transparent' }}
          >
            <span>🏢</span>
            <span>Workspaces verwalten</span>
          </button>
          <div style={{ borderTop: '1px solid #2a2e35' }} />
          <button
            type="button"
            data-testid="usermenu-logout"
            onClick={abmelden}
            style={{
              display: 'flex', width: '100%', alignItems: 'center', gap: 8,
              background: 'transparent', border: 'none', color: '#f28b82',
              textAlign: 'left', padding: '9px 12px', fontSize: 12.5,
              cursor: 'pointer', fontFamily: 'system-ui, sans-serif',
            }}
            onMouseEnter={e => { e.currentTarget.style.background = '#23262c' }}
            onMouseLeave={e => { e.currentTarget.style.background = 'transparent' }}
          >
            <span>🚪</span>
            <span>Abmelden</span>
          </button>
        </div>
      )}
      {/* v008: Workspace-Management-Modals (Neuer Workspace / Verwaltung).
          Nach Erstellen wird der neue Workspace sofort aktiv gesetzt + Reload,
          damit Switcher/Listen den neuen Kontext zeigen. */}
      {wsVerwaltungOffen && (
        <WorkspaceVerwaltungsModal user={user} onClose={() => setWsVerwaltungOffen(false)} />
      )}
      {wsNeuOffen && (
        <div style={{
          position: 'fixed', inset: 0, zIndex: 2500, background: 'rgba(0,0,0,0.55)',
          display: 'flex', alignItems: 'center', justifyContent: 'center',
        }} data-testid="neuer-workspace-overlay"
        onClick={e => { if (e.target === e.currentTarget) setWsNeuOffen(false) }}>
          <div style={{
            background: '#1b1e25', border: '1px solid #2a2e35', borderRadius: 10,
            boxShadow: '0 12px 40px rgba(0,0,0,0.6)', padding: 18,
            width: 'min(480px, 92vw)', fontFamily: 'system-ui, sans-serif',
          }} data-testid="neuer-workspace-modal">
            <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
              <button type="button" data-testid="neuer-workspace-schliessen"
                onClick={() => setWsNeuOffen(false)}
                style={{ background: 'transparent', color: '#9aa0a6', border: '1px solid #2a2e35', borderRadius: 6, padding: '4px 10px', fontSize: 12, cursor: 'pointer' }}>
                ✕
              </button>
            </div>
            <WorkspaceNeuForm
              onErstellt={ws => {
                setWsNeuOffen(false)
                setzeAktivenWorkspace(ws.id)
                window.location.reload()
              }}
            />
          </div>
        </div>
      )}
      {/* Workspace-Switcher hängt im selben Header-Bereich — als eigenes
          Element neben dem Avatar (siehe WorkspaceUserLeiste unten). */}
    </div>
  )
}

/**
 * Kombinierte Leiste (Switcher + UserMenu) für die Mount-Spots in App/Dashboards/
 * Inventory: rendert Switcher nur bei ≥2 Workspaces, sonst nur das Menü.
 * `user` wird von der aufrufenden Seite aus dem App-State durchgereicht.
 */
export function WorkspaceUserLeiste({ user }: {
  user: AuthUser | null
}) {
  const [workspaces, setWorkspaces] = useState<UserWorkspace[]>([])

  useLoadWorkspaces(setWorkspaces)

  if (!user) return null
  return (
    <UserMenu user={user} workspaces={workspaces} />
  )
}

/** Workspaces des Users laden (aus dem /me-Kontext). */
function useLoadWorkspaces(setzen: (ws: UserWorkspace[]) => void): void {
  useEffect(() => {
    let aktiv = true
    void (async () => {
      try {
        // v009: authBffMe (BFF-Cookie) statt authMe (Bearer-Token) —
        // nach OIDC-Login gibt es kein Bearer-Token im localStorage.
        // Fallback authMe: direkte Logins (Registrierung/Passwort) haben
        // KEIN BFF-Cookie — ohne den Fallback bliebe der Workspace-
        // Switcher dort leer (t_e6bb502e: Public-Workspace-Wechsel muss
        // für jeden Login-Weg funktionieren).
        let me: { user: AuthUser }
        try {
          me = await api.authBffMe()
        } catch {
          me = await api.authMe()
        }
        const ws = ((me.user as { workspaces?: UserWorkspace[] }).workspaces) ?? []
        if (aktiv) setzen(ws)
        // Fallback: localStorage auf einen GÜLTIGEN Workspace korrigieren.
        if (aktiv && ws.length > 0) {
          const store = aktiveWorkspaceId()
          if (!ws.some(w => w.workspace_id === store)) {
            setzeAktivenWorkspace(ws[0].workspace_id)
            window.dispatchEvent(new Event(WORKSPACE_CHANGED_EVENT))
          }
        }
      } catch { /* nicht eingeloggt / Netzwerk — Menü bleibt leer */ }
    })()
    return () => { aktiv = false }
  }, [setzen])
}
