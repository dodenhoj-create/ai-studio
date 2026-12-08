// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

/**
 * WorkspaceInviteModal (Konzept v009 Kapitel 15.6.2) — Einladungs-Dialog
 * fuer Workspace-Mitglieder:
 *   - E-Mail-Input (Pflicht, Format-Validierung)
 *   - optionales Namensfeld (IDM verschluesselt AES-256-GCM)
 *   - Rollen-Dropdown: viewer (STRIKTES Default, AD-v009-16) / user / admin
 *   - Sende-Button -> POST /api/workspaces/{id}/members/invite
 *     (RBAC R-01..R-11 serverseitig; IDM JML-Join-Delegation)
 * Sichtbar nur fuer owner/admin (caller-Pruefung passiert im Parent).
 */

import { useState } from 'react'
import { api } from './api'

export type WorkspaceRole = 'owner' | 'admin' | 'user' | 'member' | 'viewer'
export type InvitableRole = 'viewer' | 'user' | 'admin'

export interface WorkspaceMemberDTO {
  membership_id: string
  user_id: string
  workspace_id?: string
  email: string
  name?: string | null
  role: string
  status: string
  invited_at?: string | null
  invite_expires_at?: string | null
  joined_at?: string | null
  pfad?: string | null
  mail_queue_id?: string | null
}

const ROLLEN: Array<{ value: InvitableRole; label: string; beschreibung: string }> = [
  { value: 'viewer', label: 'Viewer (Standard)', beschreibung: 'Nur Lesezugriff auf Inventory, Diagramme, Reports und Chat-Verlaeufe.' },
  { value: 'user', label: 'User', beschreibung: 'Arbeiten im Sidecar-Chat, Kanban-Tasks und EA-Modellierung.' },
  { value: 'admin', label: 'Admin', beschreibung: 'Mitglieder einladen, Rollen delegieren und Workspace konfigurieren.' },
]

const overlay: React.CSSProperties = {
  position: 'fixed', inset: 0, zIndex: 90,
  background: 'rgba(10,12,16,.6)',
  display: 'flex', alignItems: 'center', justifyContent: 'center',
}
const karte: React.CSSProperties = {
  width: 'min(520px, 92vw)', background: '#1b1e25',
  border: '1px solid #2a2e35', borderRadius: 12, padding: 20,
  color: '#e8eaed', fontFamily: 'system-ui, sans-serif',
}
const label: React.CSSProperties = {
  display: 'block', fontSize: 12, fontWeight: 600,
  color: '#8a919c', marginBottom: 5,
}
const input: React.CSSProperties = {
  width: '100%', background: '#14161a', color: '#e8eaed',
  border: '1px solid #2a2e35', borderRadius: 7, padding: '8px 10px',
  fontSize: 13, boxSizing: 'border-box',
}
const hinweisBox: React.CSSProperties = {
  fontSize: 11.5, color: '#9aa0a6', background: '#14161a',
  border: '1px solid #2a2e35', borderRadius: 7, padding: '9px 11px',
  lineHeight: 1.5,
}

export default function WorkspaceInviteModal(props: {
  workspaceId: string
  workspaceName?: string | null
  callerRole: WorkspaceRole
  offen: boolean
  onClose: () => void
  onErfolg: (member: WorkspaceMemberDTO) => void
}) {
  const [email, setEmail] = useState('')
  const [name, setName] = useState('')
  const [rolle, setRolle] = useState<InvitableRole>('viewer')
  const [sende, setSende] = useState(false)
  const [fehler, setFehler] = useState<string | null>(null)

  if (!props.offen) return null
  const kannEinladen = props.callerRole === 'owner' || props.callerRole === 'admin'
  if (!kannEinladen) return null

  const absenden = async (e: React.FormEvent) => {
    e.preventDefault()
    setFehler(null)
    const normalEmail = email.trim().toLowerCase()
    if (!normalEmail || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(normalEmail)) {
      setFehler('Bitte geben Sie eine gültige E-Mail-Adresse ein.')
      return
    }
    setSende(true)
    try {
      const member = await api.workspaceMemberEinladen(
        props.workspaceId, normalEmail, rolle,
        name.trim() ? name.trim() : undefined)
      setEmail(''); setName(''); setRolle('viewer')
      props.onErfolg(member as WorkspaceMemberDTO)
      props.onClose()
    } catch (err) {
      // api.ts fehlermeldung() liefert ERR_*-Details lesbar aufbereitet
      setFehler(err instanceof Error ? err.message : 'Unbekannter Fehler')
    } finally {
      setSende(false)
    }
  }

  return (
    <div style={overlay}
      role="dialog" aria-modal="true"
      aria-labelledby="ws-invite-modal-title"
      onClick={(e) => { if (e.target === e.currentTarget) props.onClose() }}>
      <div style={karte} data-testid="ws-invite-modal">
        <div style={{
          display: 'flex', alignItems: 'center', justifyContent: 'space-between',
          borderBottom: '1px solid #2a2e35', paddingBottom: 12, marginBottom: 14,
        }}>
          <h2 id="ws-invite-modal-title" style={{ fontSize: 15.5, fontWeight: 700, margin: 0 }}>
            User in Workspace „{props.workspaceName ?? 'Workspace'}“ einladen
          </h2>
          <button type="button" onClick={props.onClose}
            data-testid="ws-invite-schliessen"
            aria-label="Schließen"
            style={{
              background: 'transparent', border: 'none',
              color: '#8a919c', fontSize: 16, cursor: 'pointer', padding: 4,
            }}>✕</button>
        </div>

        <form onSubmit={absenden} style={{ display: 'flex', flexDirection: 'column', gap: 13 }}>
          {fehler && (
            <div role="alert" data-testid="ws-invite-fehler"
              style={{
                fontSize: 12.5, color: '#ff8a8a', background: 'rgba(255,90,90,.08)',
                border: '1px solid rgba(255,90,90,.4)', borderRadius: 7, padding: '8px 11px',
              }}>{fehler}</div>
          )}

          <div>
            <label htmlFor="invite-email" style={label}>
              E-Mail-Adresse <span style={{ color: '#ff7676' }}>*</span>
            </label>
            <input id="invite-email" data-testid="ws-invite-email" type="email"
              required autoFocus value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="kollege@unternehmen.de" style={input} />
          </div>

          <div>
            <label htmlFor="invite-name" style={label}>Name (optional)</label>
            <input id="invite-name" data-testid="ws-invite-name" type="text"
              value={name} onChange={(e) => setName(e.target.value)}
              placeholder="Vor- und Nachname" maxLength={120} style={input} />
            <p style={{ fontSize: 10.5, color: '#6b7280', margin: '4px 0 0' }}>
              Wird im IDM AES-256-GCM-verschlüsselt gespeichert.
            </p>
          </div>

          <div>
            <label htmlFor="invite-role" style={label}>
              Rolle im Workspace <span style={{ color: '#ff7676' }}>*</span>
            </label>
            <select id="invite-role" data-testid="ws-invite-rolle"
              value={rolle}
              onChange={(e) => setRolle(e.target.value as InvitableRole)}
              style={{ ...input, cursor: 'pointer' }}>
              {ROLLEN.map((r) => (
                <option key={r.value} value={r.value}>
                  {r.label} — {r.beschreibung}
                </option>
              ))}
            </select>
          </div>

          <div style={hinweisBox}>
            ℹ️ Der Kollege erhält über das Julyve IDM eine E-Mail mit einem 72 Stunden
            gültigen Link zum Festlegen des Passworts (JML-Join-Prozess). Bis zur
            Bestätigung erscheint der Status als{' '}
            <span style={{ color: '#f3c15f', fontWeight: 600 }}>eingeladen</span>.
          </div>

          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 10, paddingTop: 4 }}>
            <button type="button" onClick={props.onClose} disabled={sende}
              style={{
                background: '#23262c', color: '#c9cdd3', border: '1px solid #2a2e35',
                borderRadius: 7, padding: '8px 16px', fontSize: 12.5,
                cursor: 'pointer', opacity: sende ? 0.5 : 1,
              }}>Abbrechen</button>
            <button type="submit" disabled={sende}
              data-testid="ws-invite-senden"
              style={{
                background: '#2b4a8c', color: '#fff', border: 'none',
                borderRadius: 7, padding: '8px 16px', fontSize: 12.5,
                fontWeight: 600, cursor: 'pointer', opacity: sende ? 0.6 : 1,
              }}>
              {sende ? 'Sende Einladung…' : 'Einladung senden'}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}

/** Die Anzeige muss die Minifizierung ueberleben (Verifikation grept dist). */
WorkspaceInviteModal.displayName = 'WorkspaceInviteModal'
