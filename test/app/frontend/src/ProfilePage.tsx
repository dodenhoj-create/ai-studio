// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

/**
 * ProfilePage — Benutzerprofil im Settings-Bereich.
 *
 * Route: #/settings/profile
 *
 * Zeigt die Profil-Daten des angemeldeten Users (Name, E-Mail, Telefon,
 * Firma, Rolle, Verifiziert-Status, Account erstellt am, User-ID).
 *
 * Daten via GET /api/auth/me (bereits im App-Kontext als `user` vorhanden).
 * Editierbar: Name, Telefon, Firma via PATCH /api/auth/me.
 */

import { useState, useEffect, useRef } from 'react'
import { type AuthUser, authHeader } from './api'

const KARTE: React.CSSProperties = {
  background: '#1e2128', border: '1px solid #2a2e35', borderRadius: 10,
  padding: 22, maxWidth: 640, fontFamily: 'system-ui, sans-serif',
}
const LABEL: React.CSSProperties = {
  color: '#9aa0a6', fontSize: 12, fontWeight: 600, textTransform: 'uppercase',
  letterSpacing: 0.5, marginBottom: 4,
}
const WERT: React.CSSProperties = {
  color: '#e8eaed', fontSize: 14,
}
const BTN_GHOST: React.CSSProperties = {
  background: 'transparent', color: '#9aa0a6', border: '1px solid #2a2e35',
  borderRadius: 6, padding: '4px 10px', fontSize: 12, cursor: 'pointer',
  fontFamily: 'system-ui, sans-serif',
}
const ZEILE: React.CSSProperties = {
  display: 'flex', alignItems: 'center', justifyContent: 'space-between',
  padding: '12px 0', borderBottom: '1px solid #2a2e35',
}
const BADGE: React.CSSProperties = {
  fontSize: 10, padding: '2px 8px', borderRadius: 4, border: '1px solid #3d5175',
  color: '#9aa0a6',
}
const BADGE_OK: React.CSSProperties = {
  ...BADGE, borderColor: '#1e4d2b', color: '#81c995',
}

function formatDatum(iso: string): string {
  if (!iso) return '—'
  const d = new Date(iso)
  return d.toLocaleDateString('de-DE', { day: 'numeric', month: 'long', year: 'numeric' })
}

const INPUT_STYLE: React.CSSProperties = {
  background: '#14161a', color: '#e8eaed', border: '1px solid #3d5175',
  borderRadius: 6, padding: '6px 10px', fontSize: 14, width: 240,
  fontFamily: 'system-ui, sans-serif', outline: 'none',
}
const BTN_SAVE: React.CSSProperties = {
  background: '#1e4d2b', color: '#e8eaed',
  border: 'none', borderRadius: 6, padding: '6px 14px', fontSize: 13,
  cursor: 'pointer', fontFamily: 'system-ui, sans-serif',
}

type EditierbaresFeld = 'name' | 'phone' | 'firma'

export function ProfilePage({ user, onUserUpdated }: { user: AuthUser; onUserUpdated?: (u: AuthUser) => void }) {
  const [editFeld, setEditFeld] = useState<EditierbaresFeld | null>(null)
  const [feldWerte, setFeldWerte] = useState<Record<string, string>>({
    name: user.name,
    phone: user.phone ?? '',
    firma: user.firma ?? '',
  })
  const [speichernBusy, setSpeichernBusy] = useState(false)
  const [profilFehler, setProfilFehler] = useState('')
  const [profilErfolg, setProfilErfolg] = useState('')
  const inputRefs = useRef<Record<string, HTMLInputElement | null>>({})

  // Wenn der Parent den user aktualisiert (z.B. nach PATCH), die Input-Felder
  // synchronisieren — sonst zeigen die Bearbeiten-Felder weiter die alten Werte.
  useEffect(() => {
    setFeldWerte({
      name: user.name,
      phone: user.phone ?? '',
      firma: user.firma ?? '',
    })
  }, [user.name, user.phone, user.firma])

  const feldSpeichern = async (feld: EditierbaresFeld) => {
    // Ref als verlässliche Quelle: liest den tatsächlichen DOM-Wert,
    // auch wenn React-State durch programmatic value-Setting nicht
    // aktualisiert wurde (z.B. E2E-Browser-Automatisierung).
    const aktuellerWert = inputRefs.current[feld]?.value ?? feldWerte[feld]
    if (speichernBusy) return
    // Name darf nicht leer sein; phone/firma dürfen geleert werden
    if (feld === 'name' && !aktuellerWert.trim()) return
    setSpeichernBusy(true)
    setProfilFehler('')
    setProfilErfolg('')
    try {
      const res = await fetch('/api/auth/me', {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json', ...authHeader() },
        body: JSON.stringify({ [feld]: aktuellerWert.trim() }),
      })
      if (!res.ok) {
        const d = await res.json().catch(() => ({}))
        throw new Error(d.detail || `HTTP ${res.status}`)
      }
      const data = await res.json()
      const labelMap: Record<EditierbaresFeld, string> = {
        name: 'Name', phone: 'Telefon', firma: 'Firma',
      }
      setProfilErfolg(`${labelMap[feld]} aktualisiert.`)
      setEditFeld(null)
      // Collab-Name sofort aktualisieren
      try { window.localStorage.setItem('ki-dev-user', data.user.name) } catch { /* egal */ }
      // Parent-State (App.user) direkt aktualisieren — kein Reload nötig,
      // die frischen Werte sind sofort in der ganzen App sichtbar.
      onUserUpdated?.(data.user)
    } catch (e) {
      setProfilFehler(e instanceof Error ? e.message : String(e))
    } finally {
      setSpeichernBusy(false)
    }
  }

  const renderEditierbar = (feld: EditierbaresFeld, label: string, wert: string) => {
    const isEditing = editFeld === feld
    return (
      <div style={ZEILE}>
        <div style={{ flex: 1 }}>
          <div style={LABEL}>{label}</div>
          {isEditing ? (
            <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
              <input
                ref={el => { inputRefs.current[feld] = el }}
                value={feldWerte[feld] ?? ''}
                onChange={e => setFeldWerte(prev => ({ ...prev, [feld]: e.target.value }))}
                onKeyDown={e => {
                  if (e.key === 'Enter') feldSpeichern(feld)
                  if (e.key === 'Escape') {
                    setEditFeld(null)
                    setFeldWerte(prev => ({ ...prev, [feld]: wert }))
                  }
                }}
                autoFocus
                style={INPUT_STYLE}
              />
              <button
                onClick={() => feldSpeichern(feld)}
                disabled={speichernBusy || (feld === 'name' && !(feldWerte[feld]?.trim()))}
                style={{
                  ...BTN_SAVE,
                  background: speichernBusy ? '#2a2e35' : '#1e4d2b',
                  cursor: speichernBusy ? 'wait' : 'pointer',
                }}
              >{speichernBusy ? '…' : 'Speichern'}</button>
              <button
                onClick={() => { setEditFeld(null); setFeldWerte(prev => ({ ...prev, [feld]: wert })) }}
                style={BTN_GHOST}
              >Abbrechen</button>
            </div>
          ) : (
            <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
              <span style={WERT}>{wert || '—'}</span>
              <button
                onClick={() => setEditFeld(feld)}
                style={BTN_GHOST}
              >✏️ Bearbeiten</button>
            </div>
          )}
        </div>
      </div>
    )
  }

  return (
    <div style={{ padding: '24px 32px', color: '#e8eaed', fontFamily: 'system-ui, sans-serif' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 24 }}>
        <button style={BTN_GHOST} onClick={() => { window.location.hash = '#/dashboards' }}>← Zurück</button>
        <span style={{ fontSize: 18, fontWeight: 700 }}>👤 Profil</span>
      </div>

      {/* Profilkarte */}
      <div style={KARTE}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 16, marginBottom: 20 }}>
          <div style={{
            width: 56, height: 56, borderRadius: '50%',
            background: '#2a3b52', color: '#e8eaed',
            fontSize: 22, fontWeight: 700,
            display: 'flex', alignItems: 'center', justifyContent: 'center',
          }}>{user.name?.charAt(0)?.toUpperCase() ?? '?'}</div>
          <div>
            <div style={{ fontSize: 16, fontWeight: 700 }}>{user.name}</div>
            <div style={{ fontSize: 13, color: '#9aa0a6' }}>{user.email}</div>
          </div>
        </div>

        {/* Name (editierbar via PATCH /api/auth/me) */}
        {renderEditierbar('name', 'Name', user.name)}
        {profilFehler && (
          <div style={{ color: '#ff6b6b', fontSize: 12, padding: '4px 0' }}>⚠️ {profilFehler}</div>
        )}
        {profilErfolg && (
          <div style={{ color: '#81c995', fontSize: 12, padding: '4px 0' }}>✅ {profilErfolg}</div>
        )}

        {/* Telefon (editierbar via PATCH /api/auth/me) */}
        {renderEditierbar('phone', 'Telefon', user.phone ?? '')}

        {/* Firma (editierbar via PATCH /api/auth/me) */}
        {renderEditierbar('firma', 'Firma', user.firma ?? '')}

        {/* E-Mail (read-only) */}
        <div style={ZEILE}>
          <div style={{ flex: 1 }}>
            <div style={LABEL}>E-Mail</div>
            <div style={WERT}>{user.email}</div>
          </div>
        </div>

        {/* Rolle */}
        <div style={ZEILE}>
          <div style={{ flex: 1 }}>
            <div style={LABEL}>Rolle</div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <span style={WERT}>{user.rolle}</span>
              <span style={BADGE}>{user.rolle === 'admin' ? 'Administrator' : user.rolle === 'editor' ? 'Editor' : 'Viewer'}</span>
            </div>
          </div>
        </div>

        {/* Verifiziert */}
        <div style={ZEILE}>
          <div style={{ flex: 1 }}>
            <div style={LABEL}>Verifiziert</div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <span style={WERT}>{user.verified ? 'Ja' : 'Nein'}</span>
              {user.verified && <span style={BADGE_OK}>✓ Verifiziert</span>}
            </div>
          </div>
        </div>

        {/* Account erstellt */}
        <div style={ZEILE}>
          <div style={{ flex: 1 }}>
            <div style={LABEL}>Account erstellt</div>
            <div style={WERT}>{formatDatum(user.created_at)}</div>
          </div>
        </div>

        {/* User-ID */}
        <div style={{ ...ZEILE, borderBottom: 'none' }}>
          <div style={{ flex: 1 }}>
            <div style={LABEL}>User-ID</div>
            <div style={{ ...WERT, fontFamily: 'monospace', fontSize: 12 }}>{user.id}</div>
          </div>
        </div>
      </div>

    </div>
  )
}
