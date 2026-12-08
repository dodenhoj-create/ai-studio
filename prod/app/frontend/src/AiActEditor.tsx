// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

/**
 * AiActEditor (t_b61098f8) — EU-AI-Act-Compliance-Felder pro Fact Sheet.
 *
 * Direct-Manipulation-Neubau (Inline-Edit statt Save-Button): alle Felder
 * sind IMMER editierbar. Jede Feld-Änderung plant 800 ms nach der letzten
 * Eingabe einen Auto-Save (PATCH /api/eam/nodes/{id} mit dem KOMPLETTEN
 * properties-Stand, rev-basiert). Der Speicherstatus läuft über
 * onSpeicherStatus in den subtilen Indikator des FullView-Drawer-Headers
 * (gelb "speichert…" → grün "gespeichert" → aus; rot bei Fehler).
 *
 * Die 10 Gruppen bleiben als Accordion aufklappbar.
 */

import { useEffect, useMemo, useRef, useState } from 'react'
import { api, type AiActFeld, type AiActGruppe, type EamNode } from './api'

/** Speicherstatus des Auto-Save (geteilt mit dem FullView-Indikator). */
export type SpeicherStatus = 'idle' | 'laeuft' | 'ok' | 'fehler'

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

export default function AiActEditor({ node, workspaceId, onGespeichert, onSpeicherStatus }: {
  node: EamNode
  workspaceId: string
  /** Nach erfolgreichem Auto-Save: FullView-Detail auffrischen (Revisions). */
  onGespeichert?: () => void
  /** Speicherstatus → subtiler Indikator im Drawer-Header. */
  onSpeicherStatus?: (status: SpeicherStatus) => void
}) {
  const [gruppen, setGruppen] = useState<AiActGruppe[]>([])
  const [felder, setFelder] = useState<AiActFeld[]>([])
  const [werte, setWerte] = useState<Record<string, unknown>>({})
  const [offeneGruppen, setOffeneGruppen] = useState<Record<string, boolean>>({
    kern: false,
  })
  const [geladen, setGeladen] = useState(false)

  /** Node/Werte-Spiegel für den Debounce-Callback (kein Stale-Closure für rev). */
  const nodeRef = useRef(node)
  const werteRef = useRef(werte)
  /** true zwischen letzter Feld-Eingabe und ihrer erfolgreichen Speicherung. */
  const ungespeichertRef = useRef(false)
  const letzteNodeIdRef = useRef(node.id)
  const timerRef = useRef<number | null>(null)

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

  // Node-Spiegel aktualisieren (Timer-Callbacks lesen hier das frische rev)
  useEffect(() => { nodeRef.current = node })

  // Properties → lokale Editier-Werte. Während laufender Eingaben NICHT
  // überschreiben (sonst frisst ein Detail-Reload zwischenzeitliche
  // Tastenanschläge). Nach erfolgreichem Save bzw. bei Node-Wechsel Re-Sync.
  useEffect(() => {
    const idWechsel = letzteNodeIdRef.current !== node.id
    if (ungespeichertRef.current && !idWechsel) return
    ungespeichertRef.current = false
    letzteNodeIdRef.current = node.id
    werteRef.current = { ...(node.properties || {}) }
    setWerte(werteRef.current)
  }, [node.id, node.properties])

  // Debounce-Timer bei Unmount verwerfen (kein Save nach Dismount auslösen)
  useEffect(() => () => { if (timerRef.current) window.clearTimeout(timerRef.current) }, [])

  const felderJeGruppe = useMemo(() => {
    const m: Record<string, AiActFeld[]> = {}
    for (const f of felder) (m[f.gruppe] ??= []).push(f)
    return m
  }, [felder])

  const risiko = typeof werte.lxEuAiActRisk === 'string'
    ? werte.lxEuAiActRisk : ''

  /** Debounced Auto-Save: kompletter properties-Stand, rev-basiert. */
  const speichereAutomatisch = async () => {
    timerRef.current = null
    const n = nodeRef.current
    if (!n || !workspaceId) return
    const gesendet = werteRef.current
    onSpeicherStatus?.('laeuft')
    const speicher = (basis: EamNode, properties: Record<string, unknown>): Promise<EamNode> =>
      api.eamNodeUpdate(basis.id, workspaceId, { rev: basis.rev, properties })
    const abschluss = (gesendetStand: Record<string, unknown>) => {
      // Nur ohne zusätzliche Eingaben während des Saves ist der Stand
      // synchron — sonst bleibt der Draft unspeichert (neuer Debounce folgt).
      if (werteRef.current === gesendetStand) ungespeichertRef.current = false
    }
    try {
      const aktualisiert = await speicher(n, gesendet)
      nodeRef.current = aktualisiert
      onSpeicherStatus?.('ok')
      onGespeichert?.()
      abschluss(gesendet)
    } catch (e) {
      // Rev-Konflikt (z.B. paralleler Auto-Save der Stammdaten): frischen
      // Stand holen und genau EINMAL mit korrektem rev wiederholen.
      const text = e instanceof Error ? e.message : String(e)
      try {
        if (!text.includes('rev=')) throw e
        const frisch = await api.eamInventoryNode(n.id, workspaceId)
        nodeRef.current = frisch.node
        const erneutGesendet = werteRef.current
        const nochmal = await speicher(frisch.node, erneutGesendet)
        nodeRef.current = nochmal
        onSpeicherStatus?.('ok')
        onGespeichert?.()
        abschluss(erneutGesendet)
      } catch (e2) {
        onSpeicherStatus?.('fehler')
        console.warn('AI-Act-Auto-Save fehlgeschlagen:', e2)
      }
    }
  }

  const setzeWert = (key: string, wert: unknown) => {
    const next = { ...werteRef.current }
    if (wert === '' || wert === null || wert === undefined) delete next[key]
    else next[key] = wert
    werteRef.current = next
    setWerte(next)
    ungespeichertRef.current = true
    if (timerRef.current) window.clearTimeout(timerRef.current)
    // 800 ms Debounce — speichert erst nach der letzten Eingabe.
    timerRef.current = window.setTimeout(() => { void speichereAutomatisch() }, 800)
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
      {/* Kopf: Risiko-Badge + Feldmenge — KEIN Speichern-Button mehr
          (Direct Manipulation: gespeichert wird automatisch; der Status
          läuft in den Indikator oben rechts im Drawer-Header). */}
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
          {felder.length} Felder (LeanIX-QA-Modell) · speichert automatisch
        </span>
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
