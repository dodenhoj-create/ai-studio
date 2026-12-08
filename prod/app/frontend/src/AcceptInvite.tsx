// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

/**
 * AcceptInvite (Konzept v009 Kapitel 15.6, Task 3.4) — Zielseite
 * /auth/invite?token=...&ws=... fuer eingeholte Workspace-Mitglieder:
 *   - Pre-Verify via GET /api/auth/invite/verify (masked_email, Rolle,
 *     Workspace, Gueltigkeit; GET invalidiert den Token NIEMALS),
 *   - Passwort setzen (2x zur Bestaetigung, min. 12 Zeichen, IDM-Policy
 *     mit Argon2id-Hashing) — nur wenn requires_password_setup,
 *   - Accept via POST /api/auth/invite/accept (Token-Einloesung, Single-Use),
 *   - nach Erfolg: Studio-Session speichern (token + User), aktiven
 *     Workspace setzen und Auto-Redirect in den Workspace-Chat.
 * Pfad B (bereits aktiver IDM-User): requires_password_setup=false —
 * die Seite zeigt den Nachweis-Hinweis (IDM-Anmeldung noetig; Passwort
 * wird hier bewusst NICHT ueberschrieben, Account-Takeover-Schutz).
 */

import { useEffect, useState } from 'react'

import { api, setAuthToken } from './api'
import { ACTIVE_WS_KEY } from './UserMenu'

const WRAP: React.CSSProperties = {
  minHeight: '100vh', background: '#14161a', color: '#e8eaed',
  display: 'flex', alignItems: 'center', justifyContent: 'center',
  fontFamily: 'system-ui, sans-serif', padding: 20,
}
const KARTE: React.CSSProperties = {
  width: 'min(480px, 94vw)', background: '#1b1e25',
  border: '1px solid #2a2e35', borderRadius: 12, padding: 24,
}
const LOGO: React.CSSProperties = {
  letterSpacing: 2, fontSize: 13, fontWeight: 800, color: '#7ab5ff',
  marginBottom: 14,
}
const LABEL: React.CSSProperties = {
  display: 'block', fontSize: 12, fontWeight: 600, color: '#8a919c',
  margin: '12px 0 5px',
}
const INPUT: React.CSSProperties = {
  width: '100%', background: '#14161a', color: '#e8eaed',
  border: '1px solid #2a2e35', borderRadius: 7, padding: '9px 11px',
  fontSize: 13.5, boxSizing: 'border-box',
}
const BUTTON: React.CSSProperties = {
  width: '100%', background: '#2b4a8c', color: '#fff', border: 'none',
  borderRadius: 8, padding: '11px 16px', fontSize: 13.5, fontWeight: 700,
  cursor: 'pointer', marginTop: 16,
}
const BADGE: React.CSSProperties = {
  display: 'inline-block', padding: '2px 10px', borderRadius: 20,
  fontSize: 11.5, fontWeight: 600, background: 'rgba(122,181,255,.15)',
  color: '#7ab5ff',
}

export default function AcceptInvite() {
  const params = new URLSearchParams(window.location.search)
  const [token, setToken] = useState(params.get('token') ?? '')
  const [vorschau, setVorschau] = useState<{
    valid: boolean; grund?: string; requires_password_setup?: boolean;
    masked_email?: string; workspace_name?: string | null; role?: string;
    invite_expires_at?: string | null
  } | null>(null)
  const [pruefe, setPruefe] = useState(true)
  const [pw1, setPw1] = useState('')
  const [pw2, setPw2] = useState('')
  const [sende, setSende] = useState(false)
  const [fehler, setFehler] = useState<string | null>(null)
  const [erfolg, setErfolg] = useState<{ ws?: string; name?: string } | null>(null)

  // Pre-Verify (liest nur; invalidiert NICHT). Token auch aus Eingabefeld.
  useEffect(() => {
    let aktiv = true
    const t = token.trim()
    if (!t) { setPruefe(false); setVorschau(null); return }
    setPruefe(true)
    void (async () => {
      try {
        const v = await api.inviteAnfrageVerifizieren(t)
        if (aktiv) { setVorschau(v); setPruefe(false) }
      } catch (e) {
        if (aktiv) {
          setVorschau({ valid: false, grund: e instanceof Error ? e.message : String(e) })
          setPruefe(false)
        }
      }
    })()
    return () => { aktiv = false }
  }, [token])

  const akzeptieren = async (e: React.FormEvent) => {
    e.preventDefault()
    setFehler(null)
    const t = token.trim()
    if (!t) { setFehler('Einladungs-Token erforderlich.'); return }
    const brauchtPasswort = vorschau?.requires_password_setup !== false
    if (brauchtPasswort) {
      if (pw1.length < 12) {
        setFehler('Das Passwort braucht mindestens 12 Zeichen (IDM-Passwort-Policy).')
        return
      }
      if (pw1 !== pw2) {
        setFehler('Die Passwörter stimmen nicht überein.')
        return
      }
    }
    setSende(true)
    try {
      const r = await api.inviteAkzeptieren(t, brauchtPasswort ? pw1 : '')
      if (r.token) setAuthToken(r.token)
      const ws = r.workspace_id
      try { if (ws) window.localStorage.setItem(ACTIVE_WS_KEY, ws) } catch { /* egal */ }
      setErfolg({ ws, name: r.workspace_name ?? undefined })
    } catch (err) {
      setFehler(err instanceof Error ? err.message : String(err))
    } finally {
      setSende(false)
    }
  }

  // Auto-Redirect nach Erfolg (Konzept 15.4: direkt in den Workspace-Chat).
  useEffect(() => {
    if (!erfolg) return
    const ziel = erfolg.ws
      ? `/w/${encodeURIComponent(erfolg.ws)}/chat`
      : '/#/#/chat'
    const timer = window.setTimeout(() => { window.location.href = ziel }, 1200)
    return () => window.clearTimeout(timer)
  }, [erfolg])

  return (
    <div style={WRAP}>
      <div style={KARTE} data-testid="accept-invite">
        <div style={LOGO}>JULYVE&nbsp;AI&nbsp;STUDIO</div>
        <h1 style={{ fontSize: 17, fontWeight: 700, margin: '0 0 6px' }}>
          Workspace-Einladung
        </h1>
        <p style={{ fontSize: 12.5, color: '#9aa0a6', margin: '0 0 10px', lineHeight: 1.5 }}>
          Du wurdest als Mitglied in einen Julyve AI Studio Workspace
          eingeladen. Bestätige hier deine Einladung und lege dein
          Passwort fest.
        </p>

        <label htmlFor="invite-token" style={LABEL}>Einladungs-Token</label>
        <input id="invite-token" data-testid="invite-token-input" type="text"
          value={token} onChange={(e) => setToken(e.target.value)}
          placeholder="Token aus der Einladungs-E-Mail (URL-Parameter wird automatisch übernommen)"
          style={{ ...INPUT, fontFamily: 'monospace', fontSize: 12 }} />

        {pruefe && <p style={{ fontSize: 12, color: '#8a919c' }}>Prüfe Token…</p>}

        {vorschau && !vorschau.valid && (
          <div role="alert" data-testid="invite-fehler"
            style={{
              marginTop: 12, fontSize: 12.5, color: '#ff8a8a',
              background: 'rgba(255,90,90,.08)',
              border: '1px solid rgba(255,90,90,.4)', borderRadius: 7,
              padding: '9px 11px',
            }}>
            Diese Einladung ist nicht (mehr) gültig
            {vorschau.grund ? `: ${vorschau.grund}` : '.'} Bitte wende dich an
            den Workspace-Owner für eine neue Einladung („Erneut senden“).
          </div>
        )}

        {vorschau?.valid && (
          <div style={{
            marginTop: 12, background: '#14161a',
            border: '1px solid #2a2e35', borderRadius: 7, padding: '11px 13px',
            fontSize: 12.5, lineHeight: 1.7,
          }} data-testid="invite-vorschau">
            <div><b>E-Mail:</b> {vorschau.masked_email}</div>
            <div><b>Workspace:</b> {vorschau.workspace_name ?? '—"'} </div>
            <div><b>Rolle:</b> <span style={BADGE}>{vorschau.role}</span></div>
            {vorschau.invite_expires_at && (
              <div style={{ color: '#8a919c', fontSize: 11.5 }}>
                Gültig bis: {new Date(vorschau.invite_expires_at).toLocaleString('de-DE')}
              </div>
            )}
          </div>
        )}

        {vorschau?.valid && vorschau.requires_password_setup === false && (
          <div style={{
            marginTop: 12, fontSize: 12.5, color: '#f3c15f',
            background: 'rgba(243,193,95,.1)',
            border: '1px solid rgba(243,193,95,.4)',
            borderRadius: 7, padding: '9px 11px', lineHeight: 1.5,
          }} data-testid="invite-pfad-b-hinweis">
            Für diesen Account ist bereits ein Julyve-Konto aktiv. Das
            Passwort wird <b>nicht</b> überschrieben — melde dich mit deinem
            bestehenden Account an (Studio oder julyve.de), um den
            Workspace-Beitritt abzuschließen.
          </div>
        )}

        <form onSubmit={akzeptieren}>
          {vorschau?.valid && vorschau.requires_password_setup !== false && (
            <>
              <label htmlFor="invite-passwort" style={LABEL}>
                Neues Passwort <span style={{ color: '#ff7676' }}>*</span>
                <span style={{ fontWeight: 400 }}>
                  &nbsp;(min. 12 Zeichen, wird im IDM via Argon2id gehasht)
                </span>
              </label>
              <input id="invite-passwort" data-testid="invite-passwort"
                type="password" value={pw1} required minLength={12}
                onChange={(e) => setPw1(e.target.value)}
                autoComplete="new-password" style={INPUT} />
              <label htmlFor="invite-passwort2" style={LABEL}>
                Passwort bestätigen <span style={{ color: '#ff7676' }}>*</span>
              </label>
              <input id="invite-passwort2" data-testid="invite-passwort2"
                type="password" value={pw2} required minLength={12}
                onChange={(e) => setPw2(e.target.value)}
                autoComplete="new-password" style={INPUT} />
            </>
          )}

          {fehler && (
            <div role="alert" data-testid="invite-accept-fehler"
              style={{
                marginTop: 12, fontSize: 12.5, color: '#ff8a8a',
                background: 'rgba(255,90,90,.08)',
                border: '1px solid rgba(255,90,90,.4)',
                borderRadius: 7, padding: '9px 11px',
              }}>{fehler}</div>
          )}

          {erfolg && (
            <div data-testid="invite-erfolg" style={{
              marginTop: 12, fontSize: 12.5, color: '#8fe3a1',
              background: 'rgba(80,160,90,.1)',
              border: '1px solid rgba(80,160,90,.45)',
              borderRadius: 7, padding: '9px 11px',
            }}>
              ✅ Einladung angenommen — dein Account ist aktiv! Du wirst
              gleich in den Workspace geleitet…
            </div>
          )}

          {vorschau?.valid && !erfolg && (
            <button type="submit" data-testid="invite-accept-btn"
              disabled={sende || pruefe}
              style={{ ...BUTTON, opacity: sende || pruefe ? 0.6 : 1 }}>
              {sende ? 'Aktiviere Account…'
                : (vorschau.requires_password_setup === false
                  ? 'Beitritt bestätigen'
                  : 'Einladung annehmen & Passwort festlegen →')}
            </button>
          )}
        </form>

        <p style={{ fontSize: 11, color: '#6b7280', marginTop: 14, lineHeight: 1.5 }}>
          Sicherheitshinweis: Dieser Link ist persönlich und nur einmalig
          verwendbar. Der Server speichert ausschließlich einen SHA-256-Hash
          des Tokens (AD-v009-17). Wenn du diese Einladung nicht erwartet
          hast, kannst du diese Seite gefahrlos schließen.
        </p>
      </div>
    </div>
  )
}

/** Die Anzeige muss die Minifizierung ueberleben (Verifikation grept dist). */
;(AcceptInvite as unknown as { displayName?: string }).displayName = 'AcceptInvite'
