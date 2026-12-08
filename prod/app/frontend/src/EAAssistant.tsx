// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

// EA & AI Assistant (Sprint 4.2): globaler Slide-Over Drawer.
//
// Öffnet via Alt+A (globaler Keyboard-Handler) oder via Klick auf den
// ✨-Assistant-Button im Header. Der Drawer liegt als fixed-Element über
// allen Views und sendet Queries an den Backend-Endpoint /api/more/assistant
// (nutzt intern den bestehenden LLM-Client, glm-5.3-flash via ollama-cloud).
//
// Später soll hier das Sovereign AI Gateway (Mistral EU) angebunden werden —
// für den Test-Sprint reicht ollama-cloud aus.

import { useCallback, useEffect, useRef, useState } from 'react'
import { authHeader } from './api'

/** EAM-Workspace (Dev-Workspace, identisch zu Inventory/Dashboards). */
const EA_WS = '00000000-0000-0000-0000-000000000001'

export interface EAAssistantEintrag {
  ts: number
  frage: string
  antwort: string | null
  fehler?: string
  graph_rag?: boolean
}

interface Props {
  /** Sichtbar? Wird von App.tsx gesteuert (Alt+A-Handler + Icon-Button). */
  offen: boolean
  onSchliessen: () => void
  /** Aktuelle Route/Seite (z.B. 'more/todos', 'dashboard') als Kontext-Hinweis. */
  kontext: string
}

const BEISPIEL_QUERIES = [
  'Zeige alle KRITIS-Applikationen mit gebrochenem Quality Seal und ohne AI Owner',
  'Welche ADRs sind noch nicht umgesetzt?',
  'Liste alle offenen Drift-Alerts',
]

export default function EAAssistant({ offen, onSchliessen, kontext }: Props) {
  const [eingabe, setEingabe] = useState('')
  const [busy, setBusy] = useState(false)
  const [verlauf, setVerlauf] = useState<EAAssistantEintrag[]>([])
  const endeRef = useRef<HTMLDivElement | null>(null)
  const inputRef = useRef<HTMLTextAreaElement | null>(null)

  // Fokus auf die Eingabe, wenn der Drawer geöffnet wird.
  useEffect(() => {
    if (offen) {
      // Kurze Verzögerung, damit die Transition starten kann
      const t = window.setTimeout(() => inputRef.current?.focus(), 100)
      return () => window.clearTimeout(t)
    }
  }, [offen])

  useEffect(() => {
    endeRef.current?.scrollIntoView({ block: 'end' })
  }, [verlauf, busy])

  // Escape schließt den Drawer (zusätzlich zum globalen Alt+A-Toggle).
  useEffect(() => {
    if (!offen) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.stopPropagation()
        onSchliessen()
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [offen, onSchliessen])

  const senden = useCallback(async (frageOverride?: string) => {
    const text = (frageOverride ?? eingabe).trim()
    if (!text || busy) return
    setBusy(true)
    setEingabe('')
    const eintrag: EAAssistantEintrag = { ts: Date.now(), frage: text, antwort: null }
    setVerlauf(v => [...v, eintrag])
    try {
      const r = await fetch('/api/more/assistant', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...authHeader() },
        body: JSON.stringify({ query: text, kontext, workspace_id: EA_WS }),
      })
      if (!r.ok) throw new Error(`${r.status}: ${await r.text()}`)
      const data = await r.json() as { antwort: string; quelle?: string;
                                       graph_boden_verwendet?: boolean }
      setVerlauf(v => v.map(e => (e.ts === eintrag.ts ? {
        ...e, antwort: data.antwort,
        graph_rag: data.graph_boden_verwendet === true,
      } : e)))
    } catch (e) {
      const msg = e instanceof Error ? e.message : String(e)
      setVerlauf(v => v.map(e => (e.ts === eintrag.ts ? { ...e, fehler: msg } : e)))
    } finally {
      setBusy(false)
    }
  }, [eingabe, busy, kontext])

  return (
    <>
      {/* Overlay: Klick schließt den Drawer */}
      <div
        data-testid="ea-assistant-overlay"
        onClick={onSchliessen}
        style={{
          position: 'fixed', inset: 0,
          background: 'rgba(0,0,0,0.45)',
          opacity: offen ? 1 : 0,
          pointerEvents: offen ? 'auto' : 'none',
          transition: 'opacity 200ms ease',
          zIndex: 998,
        }}
      />
      {/* Drawer: Slide-Over von rechts */}
      <aside
        data-testid="ea-assistant-drawer"
        role="dialog"
        aria-label="EA & AI Assistant"
        aria-hidden={!offen}
        style={{
          position: 'fixed',
          top: 0,
          right: 0,
          height: '100vh',
          width: 'min(440px, 92vw)',
          background: '#17191e',
          borderLeft: '1px solid #2a2e35',
          boxShadow: '-12px 0 32px rgba(0,0,0,0.5)',
          transform: offen ? 'translateX(0)' : 'translateX(100%)',
          transition: 'transform 220ms cubic-bezier(.3,.7,.3,1)',
          zIndex: 999,
          display: 'flex',
          flexDirection: 'column',
          fontFamily: 'system-ui, sans-serif',
          color: '#e8eaed',
        }}
      >
        {/* Header */}
        <div style={{
          display: 'flex', alignItems: 'center', gap: 8,
          padding: '12px 14px',
          borderBottom: '1px solid #2a2e35',
          flexShrink: 0,
        }}>
          <span style={{ fontSize: 18 }}>✨</span>
          <div style={{ flex: 1, minWidth: 0 }}>
            <div style={{ fontSize: 14, fontWeight: 700 }}>EA &amp; AI Assistant</div>
            <div style={{ fontSize: 10.5, color: '#9aa0a6' }}>
              Kontext: {kontext} · Modell: glm-5.3-flash (ollama-cloud)
            </div>
          </div>
          <button
            type="button"
            onClick={onSchliessen}
            data-testid="ea-assistant-close"
            title="Schließen (Esc oder Alt+A)"
            style={{
              background: 'transparent', border: 'none', color: '#9aa0a6',
              fontSize: 20, cursor: 'pointer', lineHeight: 1, padding: '4px 8px',
            }}
          >×</button>
        </div>

        {/* Verlauf */}
        <div style={{
          flex: 1, minHeight: 0, overflowY: 'auto',
          padding: 14, display: 'flex', flexDirection: 'column', gap: 10,
        }}>
          {verlauf.length === 0 && (
            <div style={{ fontSize: 12, color: '#6b7280', lineHeight: 1.55 }}>
              Frag den EA &amp; AI Assistant zur IT-Landschaft — z.B. nach
              Quality Seals, ADRs, offenen Auflagen oder Compliance-Lücken.
              <div style={{ marginTop: 12, display: 'flex', flexDirection: 'column', gap: 6 }}>
                {BEISPIEL_QUERIES.map(q => (
                  <button
                    key={q}
                    type="button"
                    onClick={() => void senden(q)}
                    data-testid={`ea-assistant-beispiel-${q.slice(0, 18)}`}
                    style={{
                      background: '#1e2128', border: '1px solid #2a2e35',
                      borderRadius: 6, padding: '7px 10px',
                      color: '#9dc0f0', fontSize: 12, textAlign: 'left',
                      cursor: 'pointer', fontFamily: 'inherit',
                    }}
                  >💡 {q}</button>
                ))}
              </div>
            </div>
          )}
          {verlauf.map(e => (
            <div key={e.ts} style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
              <div style={{
                alignSelf: 'flex-end', background: '#2a3b52',
                border: '1px solid #3d5175', borderRadius: 8,
                padding: '6px 10px', fontSize: 12.5, maxWidth: '92%',
                whiteSpace: 'pre-wrap', wordBreak: 'break-word',
              }}>{e.frage}</div>
              {e.fehler && (
                <div style={{
                  background: '#5f1d1d', color: '#fff', borderRadius: 8,
                  padding: '6px 10px', fontSize: 12, wordBreak: 'break-word',
                }}>Fehler: {e.fehler}</div>
              )}
              {e.antwort && (
                <div style={{
                  background: '#1e2128', border: '1px solid #2a2e35',
                  borderRadius: 8, padding: '8px 10px',
                  fontSize: 12.5, lineHeight: 1.5,
                  whiteSpace: 'pre-wrap', wordBreak: 'break-word',
                }}>
                  {e.antwort}
                  {e.graph_rag && (
                    <div style={{
                      marginTop: 6, fontSize: 10, color: '#4ade80',
                      fontFamily: 'monospace',
                    }}>⚡ Graph-RAG (EAM-Inventory-Kontext)</div>
                  )}
                </div>
              )}
            </div>
          ))}
          {busy && (
            <div style={{ fontSize: 12, color: '#9aa0a6' }}>Assistant denkt nach…</div>
          )}
          <div ref={endeRef} />
        </div>

        {/* Eingabe */}
        <div style={{
          display: 'flex', gap: 6, padding: 10,
          borderTop: '1px solid #2a2e35', flexShrink: 0,
        }}>
          <textarea
            ref={inputRef}
            data-testid="ea-assistant-input"
            value={eingabe}
            onChange={e => setEingabe(e.target.value)}
            onKeyDown={e => {
              if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault()
                void senden()
              }
            }}
            rows={2}
            placeholder="Frage zur Architektur… (Enter = senden, Alt+A = Toggle)"
            style={{
              flex: 1, minWidth: 0, background: '#14161a', color: '#e8eaed',
              border: '1px solid #2a2e35', borderRadius: 6, padding: 8,
              fontFamily: 'system-ui, sans-serif', resize: 'vertical',
              outline: 'none', fontSize: 12.5,
            }}
          />
          <button
            type="button"
            data-testid="ea-assistant-send"
            onClick={() => void senden()}
            disabled={busy || !eingabe.trim()}
            style={{
              background: '#4c8bf5', color: '#0e1116',
              border: '1px solid #4c8bf5', borderRadius: 6,
              padding: '8px 14px', fontSize: 13, fontWeight: 700,
              cursor: busy || !eingabe.trim() ? 'not-allowed' : 'pointer',
              opacity: busy || !eingabe.trim() ? 0.5 : 1,
              alignSelf: 'stretch',
              fontFamily: 'system-ui, sans-serif',
            }}
          >Senden</button>
        </div>
      </aside>
    </>
  )
}
