// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

// VerifyView — Verifizierungs-Seite für /verify?token=...
//
// Wird aufgerufen, wenn ein User den Verifizierungs-Link anklickt.
// Prüft den Token via GET /api/auth/verify, speichert das JWT bei Erfolg
// und lädt die App neu.

import { useEffect, useState } from 'react'
import { api, setAuthToken } from './api'

export default function VerifyView({ onLogin }: { onLogin: () => void }) {
  const [status, setStatus] = useState<'loading' | 'ok' | 'error'>('loading')
  const [meldung, setMeldung] = useState('')

  useEffect(() => {
    const params = new URLSearchParams(window.location.search)
    const token = params.get('token')
    if (!token) {
      setStatus('error')
      setMeldung('Kein Verifizierungs-Token gefunden. Bitte nutze den Link aus der Registrierung.')
      return
    }
    api.authVerify(token)
      .then(antwort => {
        setAuthToken(antwort.token)
        setStatus('ok')
        setMeldung(`Willkommen, ${antwort.user.name}! Dein Konto ist jetzt aktiviert.`)
        setTimeout(() => onLogin(), 1500)
      })
      .catch(e => {
        setStatus('error')
        setMeldung(e instanceof Error ? e.message : String(e))
      })
  }, [onLogin])

  return (
    <div style={{
      position: 'fixed', inset: 0, background: '#14161a',
      display: 'flex', alignItems: 'center', justifyContent: 'center',
      fontFamily: 'system-ui, sans-serif',
    }}>
      <div style={{
        width: 380, background: '#1e2128', borderRadius: 10,
        border: '1px solid #2a2e35', padding: 28, color: '#e8eaed', textAlign: 'center',
      }}>
        <div style={{ fontSize: 32, marginBottom: 12 }}>
          {status === 'loading' ? '⏳' : status === 'ok' ? '✅' : '❌'}
        </div>
        <div style={{ fontSize: 18, fontWeight: 700, marginBottom: 8 }}>
          {status === 'loading' ? 'Verifiziere…' : status === 'ok' ? 'Konto aktiviert!' : 'Verifizierung fehlgeschlagen'}
        </div>
        <div style={{ fontSize: 13, color: '#9aa0a6' }}>
          {meldung}
        </div>
        {status === 'error' && (
          <button
            onClick={() => { window.location.href = '/' }}
            style={{
              marginTop: 20, padding: '8px 20px', fontSize: 13, fontWeight: 600,
              background: '#4c8bf5', color: '#fff', border: 'none', borderRadius: 6,
              cursor: 'pointer', fontFamily: 'system-ui, sans-serif',
            }}
          >← Zurück zur Anmeldung</button>
        )}
      </div>
    </div>
  )
}