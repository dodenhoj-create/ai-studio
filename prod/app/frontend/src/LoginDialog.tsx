// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

// Login-Dialog (§19.2): Anmelden / Registrieren.
//
// Zwei Tabs ("Anmelden" | "Registrieren"). Nach erfolgreichem Login
// wird das JWT in localStorage (`ki-dev-token`) abgelegt und die App per
// Reload neu gestartet.
//
// Registrierung: Bei Auto-Verify (KI_MAIL_ENABLED=false) setzt das Backend
// sofort ein JWT (direkter Login). Nur im echten Mail-Flow erscheint der
// "Bitte prüfe dein Postfach"-Screen; dann gilt /verify?token=....

import { useEffect, useRef, useState } from 'react'
import { api, setAuthToken } from './api'
import { setzeCollabUserName } from './collab'

type Tab = 'login' | 'register'

export default function LoginDialog({ onLogin }: { onLogin: () => void }) {
  // /register[?plan=free] (CTA der Website) oeffnet direkt den Registrieren-Tab.
  const [tab, setTab] = useState<Tab>(
    () => (window.location.pathname.startsWith('/register') ? 'register' : 'login'))
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [fehler, setFehler] = useState('')
  const [busy, setBusy] = useState(false)

  // Missbrauchsschutz (Self-Registration): Honeypot-Feld (fuer Menschen
  // unsichtbar), Zeitpunkt des Formular-Oeffnens und optionales Captcha
  // (nur wenn der Server captcha_enabled=true meldet).
  const [honeypot, setHoneypot] = useState('')
  const formStartedAt = useRef<number>(Date.now())
  const [captchaAktiv, setCaptchaAktiv] = useState(false)
  useEffect(() => {
    if (tab === 'register') formStartedAt.current = Date.now()
  }, [tab])
  useEffect(() => {
    api.authConfig().then(c => setCaptchaAktiv(!!c.captcha_enabled)).catch(() => { /* egal */ })
  }, [])

  // Nach Registrierung: "Bitte prüfe dein Postfach"-Screen
  const [pendingVerify, setPendingVerify] = useState<string | null>(null)

  const absenden = async () => {
    setFehler('')
    setBusy(true)
    try {
      if (tab === 'login') {
        // Konzept v009 Kapitel 16.7.3 (Task 2.4): Kein lokales Passwort-
        // Formular mehr — der Login laeuft ueber den zentralen IDM-OIDC-Flow
        // (Top-Level-Navigation statt fetch). Nach dem Callback landet der
        // Browser mit der BFF-Session (aistudio_session-Cookie) hier.
        window.location.href = '/api/auth/login'
        return
      } else {
        // B5-Fix: das Backend liefert bei Auto-Verify (KI_MAIL_ENABLED=false)
        // SOFORT ein Token mit — der Account ist ohne Mail-Klick aktiv.
        // Der alte Code warf das Token weg und zeigte immer den
        // "Verifizierungs-Mail"-Screen → widersprüchliches UI (Testbericht B5).
        let altcha: string | undefined
        if (captchaAktiv) {
          // Widget/Loeser nur laden, wenn der Server das Captcha verlangt.
          const { loesCaptcha } = await import('./captcha')
          altcha = await loesCaptcha()
        }
        const antwort = await api.authRegister(name.trim(), email.trim(), password, {
          website: honeypot,
          form_started_at: formStartedAt.current,
          altcha,
        })
        if (antwort?.token) {
          // Auto-Verify-Fall: Token setzen + direkt einloggen.
          setAuthToken(antwort.token)
          setzeCollabUserName(antwort.user.name)
          try { window.localStorage.setItem('ki-dev-user', antwort.user.name) } catch { /* egal */ }
          try {
            const me = await api.authMe()
            const ws = (me.user as { workspaces?: Array<{ workspace_id: string }> }).workspaces ?? []
            if (ws.length > 0) {
              window.localStorage.setItem('ki-dev-active-workspace', ws[0].workspace_id)
            }
          } catch { /* nicht kritisch — useLoadWorkspaces hat Fallback */ }
          onLogin()
        } else {
          // Echter Mail-Flow: KEIN Token — Verifizierung per Mail-Link nötig.
          setPendingVerify(email.trim())
        }
      }
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }

  const inputStyle: React.CSSProperties = {
    width: '100%', padding: '9px 12px', fontSize: 14, borderRadius: 6,
    border: '1px solid #3d5175', background: '#14161a', color: '#e8eaed',
    fontFamily: 'system-ui, sans-serif', boxSizing: 'border-box',
  }

  // --- "Bitte prüfe dein Postfach"-Screen nach Registrierung ---
  if (pendingVerify) {
    return (
      <div style={{
        position: 'fixed', inset: 0, background: '#14161a',
        display: 'flex', alignItems: 'center', justifyContent: 'center',
        fontFamily: 'system-ui, sans-serif',
      }}>
        <div style={{
          width: 420, background: '#1e2128', borderRadius: 10,
          border: '1px solid #2a2e35', padding: 28, color: '#e8eaed', textAlign: 'center',
        }}>
          <div style={{ fontSize: 36, marginBottom: 12 }}>📧</div>
          <div style={{ fontSize: 18, fontWeight: 700, marginBottom: 8 }}>
            Fast geschafft!
          </div>
          <div style={{ fontSize: 13, color: '#9aa0a6', marginBottom: 8 }}>
            Wir haben eine Verifizierungs-Mail an
          </div>
          <div style={{ fontSize: 14, fontWeight: 600, color: '#4c8bf5', marginBottom: 16 }}>
            {pendingVerify}
          </div>
          <div style={{ fontSize: 13, color: '#9aa0a6', marginBottom: 20 }}>
            geschickt. Bitte klicke auf den Link in der Mail, um dein
            Konto zu aktivieren. Prüfe auch deinen Spam-Ordner.
          </div>

          <button
            onClick={() => { setPendingVerify(null); setTab('login'); setName(''); setEmail(''); setPassword('') }}
            style={{
              width: '100%', padding: '8px 0', fontSize: 12,
              background: 'transparent', color: '#6b7280',
              border: 'none', cursor: 'pointer',
              fontFamily: 'system-ui, sans-serif',
            }}
          >
            ← Zurück zum Login
          </button>
        </div>
      </div>
    )
  }

  // --- Login / Register Form ---
  return (
    <div style={{
      position: 'fixed', inset: 0, background: '#14161a',
      display: 'flex', alignItems: 'center', justifyContent: 'center',
      fontFamily: 'system-ui, sans-serif',
    }}>
      <div style={{
        width: 380, background: '#1e2128', borderRadius: 10,
        border: '1px solid #2a2e35', padding: 28, color: '#e8eaed',
      }}>
        <div style={{ fontSize: 20, fontWeight: 700, marginBottom: 4 }}>
          🌳 Julyve AI Studio
        </div>
        <div style={{ fontSize: 12, color: '#6b7280', marginBottom: 20 }}>
          Vom Konzept zum Code — objektorientiert
        </div>

        {/* Tabs */}
        <div style={{ display: 'flex', gap: 0, marginBottom: 20, borderBottom: '1px solid #2a2e35' }}>
          {(['login', 'register'] as Tab[]).map(t => (
            <button
              key={t}
              type="button"
              onClick={() => { setTab(t); setFehler('') }}
              style={{
                flex: 1, padding: '8px 0', fontSize: 13, fontWeight: tab === t ? 700 : 400,
                background: 'transparent', border: 'none', cursor: 'pointer',
                color: tab === t ? '#4c8bf5' : '#9aa0a6',
                borderBottom: tab === t ? '2px solid #4c8bf5' : '2px solid transparent',
                fontFamily: 'system-ui, sans-serif',
              }}
            >{t === 'login' ? 'Anmelden' : 'Registrieren'}</button>
          ))}
        </div>

        <form onSubmit={e => { e.preventDefault(); void absenden() }}>
          {tab === 'register' && (
            <div style={{ marginBottom: 14 }}>
              <label style={{ fontSize: 12, color: '#9aa0a6', display: 'block', marginBottom: 4 }}>
                Name
              </label>
              <input
                style={inputStyle}
                type="text"
                value={name}
                onChange={e => setName(e.target.value)}
                placeholder="Dein Name"
                required
                autoFocus
              />
            </div>
          )}
          <div style={{ marginBottom: 14 }}>
            <label style={{ fontSize: 12, color: '#9aa0a6', display: 'block', marginBottom: 4 }}>
              Email
            </label>
            <input
              style={inputStyle}
              type="email"
              value={email}
              onChange={e => setEmail(e.target.value)}
              placeholder="email@example.com"
              required
              autoFocus={tab === 'login'}
              data-testid="login-email"
            />
          </div>
          {tab === 'register' && (
            // Honeypot: nicht sichtbar (0x0, ausserhalb), nicht per Tab
            // erreichbar, fuer Screenreader versteckt. Menschen lassen ihn
            // leer; Bots, die alle Felder fuellen, werden serverseitig
            // (neutral) abgewiesen.
            <div aria-hidden="true" style={{
              position: 'absolute', left: -10000, top: 'auto', width: 0, height: 0,
              overflow: 'hidden', opacity: 0, pointerEvents: 'none',
            }}>
              <input
                type="text"
                name="website"
                tabIndex={-1}
                autoComplete="off"
                value={honeypot}
                onChange={e => setHoneypot(e.target.value)}
                style={{ width: 0, height: 0, padding: 0, border: 0 }}
                data-testid="register-website"
              />
            </div>
          )}
          <div style={{ marginBottom: 20 }}>
            <label style={{ fontSize: 12, color: '#9aa0a6', display: 'block', marginBottom: 4 }}>
              Passwort
            </label>
            <input
              style={inputStyle}
              type="password"
              value={password}
              onChange={e => setPassword(e.target.value)}
              placeholder={tab === 'register' ? 'Mind. 6 Zeichen' : 'Passwort'}
              required
              minLength={tab === 'register' ? 6 : undefined}
              data-testid="login-password"
            />
          </div>

          {fehler && (
            <div style={{
              background: '#5f1d1d', color: '#fff', borderRadius: 6,
              padding: '8px 12px', fontSize: 13, marginBottom: 16,
            }}>{fehler}</div>
          )}

          {/* Konzept v009 Kapitel 16: Login-Tab navigiert direkt in den OIDC-
              Flow — KEIN Form-Submit (die required-Felder des Legacy-Formulars
              wuerden sonst den Submit-Klick per HTML5-Validierung blocken). */}
          <button
            type={tab === 'login' ? 'button' : 'submit'}
            onClick={tab === 'login' ? () => { window.location.href = '/api/auth/login'; } : undefined}
            disabled={busy}
            data-testid="login-submit"
            style={{
              width: '100%', padding: '10px 0', fontSize: 14, fontWeight: 600,
              background: busy ? '#2a3b52' : '#4c8bf5', color: '#fff',
              border: 'none', borderRadius: 6, cursor: busy ? 'wait' : 'pointer',
              fontFamily: 'system-ui, sans-serif',
            }}
          >
            {busy ? '…' : tab === 'login' ? 'Anmelden' : 'Registrieren'}
          </button>
        </form>

        <div style={{ marginTop: 16, fontSize: 11, color: '#6b7280', textAlign: 'center' }}>
          {tab === 'login'
            ? 'Noch kein Konto? → Registrieren'
            : 'Bereits registriert? → Anmelden'}
        </div>
      </div>
    </div>
  )
}