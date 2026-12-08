// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

/**
 * ApiKeys (Multi-Tenant Phase 2, Task 2.4) — API-Key-Verwaltung im Einstellungs-Bereich.
 *
 * Route: #/settings/api-keys
 *
 * - Übersichtstabelle: Name, MCP (ja/nein), Erstellt, Läuft ab, Zuletzt genutzt, Löschen
 * - "+ Neuer Key" Dialog: Name, MCP-Checkbox, Ablaufdatum (Date-Picker + Schnellauswahl
 *   30T/90T/180T/365T)
 * - Show-Once Ergebnis: Key in monospace Read-Only + Copy-in-Zwischenablage Button
 * - Löschen mit Bestätigungsdialog
 * - Hinweis: "API-Keys erben deine Rollen- und Objekt-Rechte"
 *
 * Konzept: konzept_enterprise_workspaces_v3.md §3 — API-Key = User-Proxy
 * (erbt 1:1 RLS-Rolle, Membership, Ownership; einzigartiger Scope: mcp_enabled).
 */

import { useCallback, useEffect, useMemo, useState } from 'react'
import { api, type ApiKeyInfo, type ApiKeyErstellt } from './api'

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
const INPUT_STYLE: React.CSSProperties = {
  background: '#23262c', color: '#e8eaed', border: '1px solid #2a2e35',
  borderRadius: 6, padding: '7px 10px', fontSize: 13, width: '100%',
  fontFamily: 'system-ui, sans-serif',
}
const DIALOG_BACKDROP: React.CSSProperties = {
  position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.55)',
  display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 1000,
}
const DIALOG: React.CSSProperties = {
  background: '#1e2128', border: '1px solid #2a2e35', borderRadius: 10,
  padding: 22, width: 480, maxWidth: '92vw', maxHeight: '86vh', overflow: 'auto',
  fontFamily: 'system-ui, sans-serif',
}

const SCHNELLAUSWAHL: [number, string][] = [
  [30, '30 Tage'], [90, '90 Tage'], [180, '180 Tage'], [365, '365 Tage'],
]

/** ISO-Datum → deutsches Kurzformat (TT.MM.JJJJ) oder '-'. */
function datumKurz(iso: string | null | undefined): string {
  if (!iso) return '-'
  const d = new Date(iso)
  if (isNaN(d.getTime())) return String(iso)
  return d.toLocaleDateString('de-DE', { day: '2-digit', month: '2-digit', year: 'numeric' })
}

/** Schnellauswahl-Tage → 'YYYY-MM-DD' für den Date-Picker (lokal, kein UTC-Shift). */
function datumInTagen(tage: number): string {
  const d = new Date()
  d.setDate(d.getDate() + tage)
  const mm = String(d.getMonth() + 1).padStart(2, '0')
  const dd = String(d.getDate()).padStart(2, '0')
  return `${d.getFullYear()}-${mm}-${dd}`
}

export default function ApiKeys({ onZurueck }: { onZurueck?: () => void }) {
  const [keys, setKeys] = useState<ApiKeyInfo[]>([])
  const [laedt, setLaedt] = useState(true)
  const [fehler, setFehler] = useState('')

  // "+ Neuer Key"-Dialog
  const [dialogOffen, setDialogOffen] = useState(false)
  const [name, setName] = useState('')
  const [mcpEnabled, setMcpEnabled] = useState(false)
  const [expiresInput, setExpiresInput] = useState<string>(() => datumInTagen(90))
  const [erstelle, setErstelle] = useState(false)

  // Show-once Ergebnis
  const [neuerKey, setNeuerKey] = useState<ApiKeyErstellt | null>(null)
  const [kopiert, setKopiert] = useState(false)

  // Löschen-Bestätigung
  const [loeschKandidat, setLoeschKandidat] = useState<ApiKeyInfo | null>(null)
  const [loescht, setLoescht] = useState(false)

  const laden = useCallback(async () => {
    setLaedt(true)
    setFehler('')
    try {
      const antwort = await api.apiKeys()
      setKeys(antwort.keys ?? [])
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
    } finally {
      setLaedt(false)
    }
  }, [])

  useEffect(() => { void laden() }, [laden])

  const aktiveKeys = useMemo(
    () => keys.filter(k => !k.revoked_at),
    [keys],
  )

  const erstelleKey = useCallback(async () => {
    if (!name.trim()) return
    setErstelle(true)
    setFehler('')
    try {
      const erstellt = await api.apiKeyErstellen(
        name.trim(), mcpEnabled, expiresInput || null)
      setNeuerKey(erstellt)
      setDialogOffen(false)
      setName('')
      setMcpEnabled(false)
      setExpiresInput(datumInTagen(90))
      await laden()
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
    } finally {
      setErstelle(false)
    }
  }, [name, mcpEnabled, expiresInput, laden])

  const kopieren = useCallback(async () => {
    if (!neuerKey?.token) return
    try {
      await navigator.clipboard.writeText(neuerKey.token)
      setKopiert(true)
      window.setTimeout(() => setKopiert(false), 2500)
    } catch {
      // Fallback: selektierbares Read-Only-Feld reicht (Show-Once bleibt sichtbar)
    }
  }, [neuerKey])

  const loeschen = useCallback(async () => {
    if (!loeschKandidat) return
    setLoescht(true)
    setFehler('')
    try {
      await api.apiKeyLoeschen(loeschKandidat.id)
      setLoeschKandidat(null)
      await laden()
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
    } finally {
      setLoescht(false)
    }
  }, [loeschKandidat, laden])

  const zurueck = useCallback(() => {
    if (onZurueck) { onZurueck(); return }
    window.location.hash = '#/dashboards'
  }, [onZurueck])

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
        <span style={{ fontSize: 12, color: '#6b7280' }}>Einstellungen · API Keys</span>
      </div>

      <div style={{ flex: 1, overflow: 'auto', padding: '20px 28px' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 10 }}>
          <span style={{ fontSize: 16, fontWeight: 700 }}>🔑 API Keys</span>
          <button
            type="button"
            data-testid="neuer-api-key-btn"
            style={{ ...BTN, background: '#4c8bf5', color: '#0e1116', borderColor: '#4c8bf5', fontWeight: 700 }}
            onClick={() => { setNeuerKey(null); setDialogOffen(true) }}
          >+ Neuer Key</button>
        </div>

        {/* Konzept-Hinweis (Task 2.4): Keys erben die Rechte des Users */}
        <div style={{
          background: '#1f2937', border: '1px solid #3d5175', borderRadius: 8,
          padding: '10px 14px', marginBottom: 16, fontSize: 12.5, color: '#c9d1e8',
          maxWidth: 900,
        }}>
          ⓘ API-Keys erben deine Rollen- und Objekt-Rechte. Ein Key agiert exakt
          in deinem Namen (RLS filtert wie bei deinem Login) — gib ihn nur an
          Werkzeuge weiter, denen du diesen Zugriff vertraust. MCP-Zugriff nur
          bei Keys mit aktivierter MCP-Option.
        </div>

        {fehler && (
          <div style={{
            background: '#3a2024', border: '1px solid #7f3a42', color: '#f4a6ad',
            borderRadius: 8, padding: '10px 14px', marginBottom: 14, fontSize: 12.5,
          }}>{fehler}</div>
        )}

        {/* Tabelle */}
        {laedt ? (
          <div style={{ color: '#9aa0a6', padding: 20 }}>Lade API-Keys…</div>
        ) : (
          <table style={FLAIR_TABELLE} data-testid="api-keys-tabelle">
            <thead>
              <tr>
                <th style={TH}>Name</th>
                <th style={TH}>Key</th>
                <th style={TH}>MCP</th>
                <th style={TH}>Erstellt</th>
                <th style={TH}>Läuft ab</th>
                <th style={TH}>Zuletzt genutzt</th>
                <th style={{ ...TH, textAlign: 'right' }}>Aktionen</th>
              </tr>
            </thead>
            <tbody>
              {aktiveKeys.length === 0 ? (
                <tr><td style={{ ...TD, color: '#9aa0a6' }} colSpan={7}>
                  Noch keine API-Keys vorhanden — mit „+ Neuer Key“ anlegen.
                </td></tr>
              ) : aktiveKeys.map(k => {
                const abgelaufen = k.expires_at && new Date(k.expires_at) <= new Date()
                return (
                  <tr key={k.id} data-testid={`api-key-zeile-${k.id}`}>
                    <td style={TD}>
                      <span style={{ fontWeight: 600 }}>{k.name}</span>
                      {k.workspace_name && (
                        <span style={{ color: '#6b7280', fontSize: 11, marginLeft: 8 }}>
                          ({k.workspace_name})
                        </span>
                      )}
                    </td>
                    <td style={{ ...TD, fontFamily: 'monospace', color: '#9aa0a6', fontSize: 12 }}>
                      {k.key_prefix}…
                    </td>
                    <td style={TD}>{k.mcp_enabled ? '✅ Ja' : '— Nein'}</td>
                    <td style={TD}>{datumKurz(k.created_at)}</td>
                    <td style={{ ...TD, color: abgelaufen ? '#f28b82' : undefined }}>
                      {datumKurz(k.expires_at)}{abgelaufen ? ' (abgelaufen)' : ''}
                    </td>
                    <td style={TD}>{k.last_used_at ? datumKurz(k.last_used_at) : 'nie'}</td>
                    <td style={{ ...TD, textAlign: 'right' }}>
                      <button
                        type="button"
                        style={BTN_GEFAHR}
                        onClick={() => setLoeschKandidat(k)}
                      >Löschen</button>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        )}
      </div>

      {/* "+ Neuer Key"-Dialog */}
      {dialogOffen && (
        <div style={DIALOG_BACKDROP} onClick={() => { if (!erstelle) setDialogOffen(false) }}>
          <div style={DIALOG} onClick={e => e.stopPropagation()} data-testid="neuer-api-key-dialog">
            <div style={{ fontSize: 15, fontWeight: 700, marginBottom: 14 }}>
              Neuen API-Key anlegen
            </div>
            <label style={{ display: 'block', fontSize: 12, color: '#9aa0a6', marginBottom: 4 }}>
              Name (z.B. „CI-Pipeline“, „MCP-Agent“)
            </label>
            <input
              type="text" value={name} onChange={e => setName(e.target.value)}
              placeholder="Mein Schlüssel" style={INPUT_STYLE} maxLength={100}
              autoFocus
            />
            <label style={{
              display: 'flex', alignItems: 'center', gap: 8, marginTop: 14,
              fontSize: 13, cursor: 'pointer',
            }}>
              <input
                type="checkbox" checked={mcpEnabled}
                onChange={e => setMcpEnabled(e.target.checked)}
                data-testid="mcp-checkbox"
              />
              MCP-Zugriff erlauben (Agent-Tools über /mcp/v1)
            </label>
            <label style={{ display: 'block', fontSize: 12, color: '#9aa0a6', margin: '14px 0 4px' }}>
              Läuft ab am
            </label>
            <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginBottom: 8 }}>
              {SCHNELLAUSWAHL.map(([tage, label]) => (
                <button
                  key={tage} type="button" style={BTN_GHOST}
                  onClick={() => setExpiresInput(datumInTagen(tage))}
                >{label}</button>
              ))}
            </div>
            <input
              type="date" value={expiresInput}
              onChange={e => setExpiresInput(e.target.value)}
              style={INPUT_STYLE}
            />
            <div style={{
              display: 'flex', justifyContent: 'flex-end', gap: 8, marginTop: 20,
            }}>
              <button type="button" style={BTN_GHOST}
                onClick={() => setDialogOffen(false)} disabled={erstelle}>Abbrechen</button>
              <button
                type="button" style={{ ...BTN, fontWeight: 700 }}
                disabled={!name.trim() || erstelle}
                onClick={() => { void erstelleKey() }}
              >{erstelle ? 'Erstelle…' : 'Key erstellen'}</button>
            </div>
          </div>
        </div>
      )}

      {/* Show-Once-Ergebnis */}
      {neuerKey && (
        <div style={DIALOG_BACKDROP}>
          <div style={DIALOG} data-testid="api-key-show-once">
            <div style={{ fontSize: 15, fontWeight: 700, marginBottom: 6 }}>
              🔑 API-Key erstellt
            </div>
            <div style={{ fontSize: 12.5, color: '#f4a6ad', marginBottom: 12 }}>
              Dies ist die EINZIGE Anzeige des Schlüssels. Kopiere ihn jetzt —
              er ist später nicht mehr abrufbar (nur SHA-256-Hash bleibt gespeichert).
            </div>
            <input
              readOnly
              value={neuerKey.token}
              onFocus={e => e.currentTarget.select()}
              data-testid="api-key-klartext"
              style={{
                ...INPUT_STYLE,
                fontFamily: 'ui-monospace, SFMono-Regular, Menlo, monospace',
                fontSize: 12, color: '#a7f3d0', background: '#122420',
                borderColor: '#2a4a3a',
              }}
            />
            <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginTop: 12 }}>
              <button type="button" style={{ ...BTN, fontWeight: 700 }} onClick={() => { void kopieren() }}>
                {kopiert ? '✓ Kopiert' : '📋 In Zwischenablage kopieren'}
              </button>
              <span style={{ fontSize: 12, color: '#9aa0a6', fontFamily: 'monospace' }}>
                {neuerKey.key_prefix}…
              </span>
            </div>
            <div style={{ display: 'flex', justifyContent: 'flex-end', marginTop: 20 }}>
              <button type="button" style={BTN}
                onClick={() => setNeuerKey(null)}>Fertig</button>
            </div>
          </div>
        </div>
      )}

      {/* Löschen-Bestätigung */}
      {loeschKandidat && (
        <div style={DIALOG_BACKDROP} onClick={() => { if (!loescht) setLoeschKandidat(null) }}>
          <div style={DIALOG} onClick={e => e.stopPropagation()} data-testid="api-key-loeschen-dialog">
            <div style={{ fontSize: 15, fontWeight: 700, marginBottom: 10 }}>
              API-Key löschen?
            </div>
            <div style={{ fontSize: 13, color: '#c9d1e8', marginBottom: 4 }}>
              „{loeschKandidat.name}" (<code style={{ fontFamily: 'monospace' }}>{loeschKandidat.key_prefix}…</code>)
            </div>
            <div style={{ fontSize: 12.5, color: '#f4a6ad', marginBottom: 16 }}>
              Der Key wird sofort widerrufen (revoked) und verliert beim nächsten
              Request seine Gültigkeit (401). Dies kann nicht rückgängig gemacht werden.
            </div>
            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8 }}>
              <button type="button" style={BTN_GHOST} onClick={() => setLoeschKandidat(null)}
                disabled={loescht}>Abbrechen</button>
              <button type="button"
                style={{ ...BTN_GEFAHR, padding: '7px 14px', background: '#7f1d1d', color: '#fff', borderColor: '#7f1d1d' }}
                onClick={() => { void loeschen() }}
              >{loescht ? 'Lösche…' : 'Endgültig löschen'}</button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
