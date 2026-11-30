// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

/**
 * AiActEditor (Task t_b61098f8) — EU-AI-Act-Compliance-Felder pro Fact Sheet.
 *
 * Datengetrieben aus der Feld-Registry (GET /api/eam/ai-act/fields):
 * ~88 Felder in 10 Gruppen (Kern, Conformity, Dokumentation, Post-Market,
 * Annex III, Art 5/6/50, AI Usage, DSGVO). Editoren je Typ:
 * enum → <select>, date → <input type=date>, sonst Textarea/Text.
 *
 * Speichern: PATCH /api/eam/nodes/{id} mit dem KOMPLETTEN properties-Stand
 * (optimistic concurrency via rev, Backend validiert die Enums).
 */

import { useEffect, useMemo, useState } from 'react'
import { api, type AiActFeld, type AiActGruppe, type EamNode } from './api'

const FELDER_LABEL: React.CSSProperties = {
  fontSize: 11,
  fontWeight: 700,
  color: '#9aa0a6',
  textTransform: 'uppercase',
  letterSpacing: '0.05em',
  marginBottom: 6,
}

const GRUPPE_RAHMEN: React.CSSProperties = {
  marginBottom: 16,
  border: '1px solid #2a2e35',
  borderRadius: 8,
  padding: '12px 14px',
  background: '#1a1d23',
}

const INPUT_STIL: React.CSSProperties = {
  width: '100%',
  fontSize: 12,
  color: '#e8eaed',
  background: '#23262c',
  border: '1px solid #2a2e35',
  borderRadius: 6,
  padding: '6px 8px',
  fontFamily: 'system-ui, sans-serif',
  boxSizing: 'border-box',
}

/** Kern-Felder prominent oben (Spiegel-Spalten, Migration 0011). */
const KERN_KEYS = [
  'lxEuAiActRisk',
  'lxEuAiActStatus',
  'lxEuAiActInScope',
  'lxEuAiActFriaRequired',
  'lxEuAiActFriaStatus',
  'lxEuAiActFriaCompletionDate',
]

/** Risko-Farbcodes für die Kern-Klassifizierung. */
const RISIKO_FARBE: Record<string, string> = {
  prohibited: '#ef4444',
  'high-risk': '#f59e0b',
  'limited-risk': '#3b82f6',
  'minimal-risk': '#22c55e',
}

export default function AiActEditor({ node, workspaceId, onGespeichert, onToast }: {
  node: EamNode
  workspaceId: string
  /** Nach erfolgreichem PATCH aufrufen (Full View neu laden). */
  onGespeichert: () => void
  /** Toast-Meldung (App-Level). */
  onToast?: (text: string, art?: 'ok' | 'info' | 'fehler') => void
}) {
  const [gruppen, setGruppen] = useState<AiActGruppe[]>([])
  const [felder, setFelder] = useState<AiActFeld[]>([])
  const [werte, setWerte] = useState<Record<string, unknown>>({})
  const [offeneGruppen, setOffeneGruppen] = useState<Record<string, boolean>>({
    kern: true,
  })
  const [busy, setBusy] = useState(false)
  const [geladen, setGeladen] = useState(false)

  // Registry laden (einmal — statischer Katalog)
  useEffect(() => {
    let aktiv = true
    api.eamAiActFields()
      .then((r) => {
        if (!aktiv) return
        setGruppen(r.gruppen)
        setFelder(r.felder)
        setGeladen(true)
      })
      .catch(() => { if (aktiv) setGeladen(true) })
    return () => { aktiv = false }
  }, [])

  // Properties → lokale Editier-Werte
  useEffect(() => {
    setWerte({ ...(node.properties || {}) })
  }, [node.id, node.properties])

  const felderJeGruppe = useMemo(() => {
    const m: Record<string, AiActFeld[]> = {}
    for (const f of felder) (m[f.gruppe] ??= []).push(f)
    return m
  }, [felder])

  const risiko = typeof werte.lxEuAiActRisk === 'string'
    ? werte.lxEuAiActRisk : ''

  const setzeWert = (key: string, wert: unknown) => {
    setWerte((prev) => {
      const next = { ...prev }
      if (wert === '' || wert === null || wert === undefined) delete next[key]
      else next[key] = wert
      return next
    })
  }

  const speichern = async () => {
    setBusy(true)
    try {
      await api.eamNodeUpdate(node.id, workspaceId, {
        rev: node.rev,
        properties: werte,
      })
      onToast?.('EU-AI-Act-Felder gespeichert.', 'ok')
      onGespeichert()
    } catch (e) {
      onToast?.(e instanceof Error ? e.message : String(e), 'fehler')
    } finally {
      setBusy(false)
    }
  }

  const feldEditor = (f: AiActFeld) => {
    const wert = werte[f.key]
    const istKern = KERN_KEYS.includes(f.key)
    if (f.typ === 'enum') {
      return (
        <select
          data-testid={`aiact-input-${f.key}`}
          value={typeof wert === 'string' ? wert : ''}
          onChange={(e) => setzeWert(f.key, e.target.value)}
          style={INPUT_STIL}
        >
          <option value="">— nicht gesetzt —</option>
          {f.werte.map((w) => (
            <option key={w} value={w}>{w}</option>
          ))}
        </select>
      )
    }
    if (f.typ === 'date') {
      return (
        <input
          type="date"
          data-testid={`aiact-input-${f.key}`}
          value={typeof wert === 'string' ? wert : ''}
          onChange={(e) => setzeWert(f.key, e.target.value)}
          style={INPUT_STIL}
        />
      )
    }
    return (
      <textarea
        data-testid={`aiact-input-${f.key}`}
        rows={istKern ? 2 : 2}
        value={typeof wert === 'string' ? wert : ''}
        onChange={(e) => setzeWert(f.key, e.target.value)}
        style={{ ...INPUT_STIL, resize: 'vertical' }}
      />
    )
  }

  return (
    <div data-testid="aiact-editor">
      {/* Kopf: Risiko-Badge + Speichern */}
      <div style={{
        display: 'flex', alignItems: 'center', gap: 8, marginBottom: 14,
      }}>
        {risiko && (
          <span style={{
            fontSize: 11, fontWeight: 700,
            color: RISIKO_FARBE[risiko] ?? '#9aa0a6',
            background: `${RISIKO_FARBE[risiko] ?? '#9aa0a6'}18`,
            border: `1px solid ${RISIKO_FARBE[risiko] ?? '#9aa0a6'}`,
            borderRadius: 4, padding: '2px 8px', textTransform: 'uppercase',
          }}>
            {risiko}
          </span>
        )}
        <span style={{ fontSize: 11, color: '#6b7280', flex: 1 }}>
          {felder.length} Felder (LeanIX-QA-Modell)
        </span>
        <button
          type="button"
          data-testid="aiact-speichern"
          onClick={speichern}
          disabled={busy}
          style={{
            fontSize: 12, fontWeight: 700, cursor: busy ? 'wait' : 'pointer',
            color: '#fff', background: busy ? '#3d5175' : '#4c8bf5',
            border: 'none', borderRadius: 6, padding: '6px 14px',
          }}
        >
          {busy ? 'Speichere…' : '💾 Speichern'}
        </button>
      </div>

      {!geladen && <div style={{ fontSize: 12, color: '#9aa0a6' }}>Lade Feld-Registry…</div>}

      {gruppen.map((g) => {
        const fs = felderJeGruppe[g.id] ?? []
        if (fs.length === 0) return null
        const offen = offeneGruppen[g.id] ?? false
        const gesetzt = fs.filter((f) => {
          const v = werte[f.key]
          return v !== undefined && v !== null && v !== ''
        }).length
        return (
          <div key={g.id} style={GRUPPE_RAHMEN}>
            <div
              data-testid={`aiact-gruppe-${g.id}`}
              onClick={() => setOffeneGruppen((p) => ({ ...p, [g.id]: !offen }))}
              style={{
                display: 'flex', alignItems: 'center', gap: 8, cursor: 'pointer',
              }}
            >
              <span style={{ fontSize: 14 }}>{g.icon}</span>
              <span style={{ fontSize: 12, fontWeight: 700, color: '#e8eaed' }}>
                {g.titel}
              </span>
              <span style={{
                fontSize: 10, color: '#9aa0a6',
                background: 'rgba(154,160,166,0.12)',
                border: '1px solid rgba(154,160,166,0.35)',
                borderRadius: 10, padding: '1px 6px',
              }}>
                {gesetzt}/{fs.length}
              </span>
              <span style={{ marginLeft: 'auto', color: '#6b7280', fontSize: 11 }}>
                {offen ? '▾' : '▸'}
              </span>
            </div>
            {offen && (
              <div style={{ marginTop: 10, display: 'flex', flexDirection: 'column', gap: 8 }}>
                {fs.map((f) => (
                  <div key={f.key}>
                    <div style={FELDER_LABEL}>{f.label}</div>
                    {feldEditor(f)}
                  </div>
                ))}
              </div>
            )}
          </div>
        )
      })}
    </div>
  )
}
