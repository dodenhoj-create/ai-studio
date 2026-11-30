// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

/**
 * FullViewPage (Sprint 2.3, v005 §9.2) — Fact Sheet Full View (Vollbild-Route).
 *
 * Route: #/inventory/<type>/<id>  (Klick auf einen Fact Sheet im Inventory
 * oder aus der Command Palette).
 *
 * Sticky Header: Typ-Icon + Name, Quality-Seal-Button, Completion-Score-Ring,
 * 4-Owner-Leiste, "⚡ Open in KI-Studio" (Bridge).
 *
 * 10 Sektionen (LeanIX-Parität):
 *   1. Overview                       — Beschreibung, Kategorie, Pfad, Meta
 *   2. Ownership & RACI               — 4-Säulen-Assignments mit Signoff
 *   3. Lifecycle & Milestones         — Klasse·Status-Badge + lx_milestones-Timeline
 *   4. Business Context               — Business-Capability-Relations
 *   5. Functional / Technical Fit     — na_fields + completion
 *   6. Interfaces & Data Objects      — Interface/DataObject-Relations
 *   7. Infrastructure & FinOps        — Provider/RunEnvironment-Relations
 *   8. Compliance / GRC / GDPR        — Quality Seal + Guardrails-Verweis
 *   9. Linked AI Execution Tree       — linked_idee_id → KI-Studio / Sub-Tree
 *  10. Documents / SBOM / Audit       — Revisions-Historie + Properties (JSON)
 */

import { useCallback, useEffect, useState } from 'react'
import { api, type EamNodeDetail } from './api'

// ------------------------------------------------------------------ Helfer

function sealMeta(state: string): { icon: string; text: string; farbe: string } {
  const map: Record<string, { icon: string; text: string; farbe: string }> = {
    APPROVED: { icon: '✅', text: 'Approved', farbe: '#22c55e' },
    DRAFT: { icon: '📝', text: 'Draft', farbe: '#3b82f6' },
    REJECTED: { icon: '❌', text: 'Rejected', farbe: '#ef4444' },
    BROKEN: { icon: '🔧', text: 'Broken', farbe: '#f59e0b' },
  }
  return map[state?.toUpperCase()] ?? { icon: '❓', text: state, farbe: '#9aa0a6' }
}

function lifecycleKlasse(type: string): string {
  if (['RunEnvironment', 'Application', 'ITComponent', 'Interface', 'TechnicalStack', 'Provider', 'DataObject'].includes(type)) return 'A'
  if (['Objective', 'BusinessCapability', 'Process', 'UserGroup'].includes(type)) return 'B'
  if (['ITArchitecture', 'Project'].includes(type)) return 'C'
  return 'D'
}

function lifecycleMeta(status: string): { text: string; farbe: string } {
  const map: Record<string, { farbe: string; text: string }> = {
    PLAN: { farbe: '#9aa0a6', text: 'Plan' },
    PHASE_IN: { farbe: '#3b82f6', text: 'Phase-In' },
    ACTIVE: { farbe: '#22c55e', text: 'Active' },
    PHASE_OUT: { farbe: '#f59e0b', text: 'Phase-Out' },
    END_OF_LIFE: { farbe: '#ef4444', text: 'End of Life' },
    BOARD_DRAFT: { farbe: '#9aa0a6', text: 'Board Draft' },
    BOARD_PRESENTATION: { farbe: '#3b82f6', text: 'Board Presentation' },
    BOARD_APPROVED: { farbe: '#22c55e', text: 'Board Approved' },
    BOARD_APPROVED_WITH_CONDITIONS: { farbe: '#a3e635', text: 'Approved w/ Conditions' },
    BOARD_REJECTED: { farbe: '#ef4444', text: 'Board Rejected' },
    BOARD_IMPLEMENTED: { farbe: '#06b6d4', text: 'Implemented' },
    BOARD_VERIFIED: { farbe: '#22c55e', text: 'Verified' },
    AI_GENERATING: { farbe: '#8b5cf6', text: 'AI Generating' },
    AI_REFINED: { farbe: '#8b5cf6', text: 'AI Refined' },
    ET_VALIDATED: { farbe: '#3b82f6', text: 'ET Validated' },
    TEST_PASSED: { farbe: '#22c55e', text: 'Test Passed' },
    TEST_FAILED: { farbe: '#ef4444', text: 'Test Failed' },
    DEPLOYED_PRODUCTION: { farbe: '#22c55e', text: 'Deployed Prod' },
  }
  return map[status?.toUpperCase()] ?? { farbe: '#9aa0a6', text: status }
}

function typIcon(type: string): string {
  const map: Record<string, string> = {
    RunEnvironment: '🖥️', Objective: '🎯', Application: '🟦', ITComponent: '🧩',
    Interface: '🟧', BusinessCapability: '💼', Process: '⚙️', TechnicalStack: '📚',
    Provider: '🏢', DataObject: '🗄️', ITArchitecture: '🏛️', UserGroup: '👥',
    Project: '📋', idee: '💡', konzept: '📐', design: '🎨', prozess: '⚙️',
    entscheidungstabelle: '📊', datenmodell: '🗂️', modul: '🧱', code: '💻', test: '🧪',
    attribut: '🏷️',
  }
  return map[type] ?? '📦'
}

/** Layer-Label lesbar. */
function layerLabel(layer: string): string {
  const map: Record<string, string> = {
    LAYER_0_INFRA: 'Ebene 0: Infrastruktur',
    LAYER_1_EAM: 'Ebene 1: EAM',
    LAYER_2_EXECUTION: 'Ebene 2: Execution',
  }
  return map[layer] ?? layer
}

/** Properties-Wert als sicherer String (unknown → string). */
function propText(props: Record<string, unknown>, key: string): string {
  const v = props[key]
  if (v === undefined || v === null) return ''
  if (typeof v === 'string') return v
  if (typeof v === 'number' || typeof v === 'boolean') return String(v)
  return JSON.stringify(v)
}

/** Relationen nach Edge-Typ gruppieren für die Sektions-Darstellung. */
function edgesInSektion(edges: EamNodeDetail['edges'], patterns: string[]): EamNodeDetail['edges'] {
  return edges.filter(e =>
    patterns.some(p => e.edge_type.toLowerCase().includes(p.toLowerCase())))
}

// ------------------------------------------------------------------ Completion-Ring

function CompletionRing({ pct, size = 44 }: { pct: number; size?: number }) {
  const radius = (size - 8) / 2
  const circumference = 2 * Math.PI * radius
  const offset = circumference * (1 - Math.min(Math.max(pct, 0), 100) / 100)
  const farbe = pct >= 80 ? '#22c55e' : pct >= 50 ? '#f59e0b' : '#ef4444'
  return (
    <svg
      data-testid="fullview-completion-ring"
      width={size}
      height={size}
      style={{ transform: 'rotate(-90deg)' }}
      role="img"
      aria-label={`Completion Score: ${pct}%`}
    >
      <circle
        cx={size / 2} cy={size / 2} r={radius}
        fill="none" stroke="#2a2e35" strokeWidth={5}
      />
      <circle
        cx={size / 2} cy={size / 2} r={radius}
        fill="none" stroke={farbe} strokeWidth={5}
        strokeDasharray={circumference} strokeDashoffset={offset}
        strokeLinecap="round"
      />
      <text
        x="50%" y="50%" textAnchor="middle" dominantBaseline="central"
        transform={`rotate(90 ${size / 2} ${size / 2})`}
        style={{ fontSize: 10, fontWeight: 700, fill: '#e8eaed' }}
      >
        {pct}%
      </text>
    </svg>
  )
}

// ------------------------------------------------------------------ Sektions-Rahmen

function Sektion({ nr, titel, anchor, children }: {
  nr: number
  titel: string
  anchor: string | number
  children?: React.ReactNode
}) {
  return (
    <section
      id={`fv-sek-${anchor}`}
      data-testid={`fv-sektion-${nr}`}
      style={{
        background: '#1e2128', border: '1px solid #2a2e35', borderRadius: 10,
        padding: '16px 20px', marginBottom: 14,
      }}
    >
      <h2 style={{
        fontSize: 13, fontWeight: 700, color: '#9aa0a6', margin: '0 0 12px',
        textTransform: 'uppercase', letterSpacing: '0.05em',
        display: 'flex', alignItems: 'center', gap: 8,
      }}>
        <span style={{
          background: '#23262c', border: '1px solid #2a2e35', borderRadius: 4,
          padding: '1px 7px', fontSize: 11, color: '#4c8bf5',
        }}>{nr}</span>
        <span>{titel}</span>
      </h2>
      {children}
    </section>
  )
}

const ZEILE: React.CSSProperties = {
  display: 'flex', justifyContent: 'space-between', alignItems: 'center',
  gap: 8, padding: '6px 10px', background: '#23262c', borderRadius: 6,
  fontSize: 12, marginBottom: 4,
}

const CHIP: React.CSSProperties = {
  fontSize: 11, color: '#9aa0a6', background: 'rgba(154,160,166,0.12)',
  border: '1px solid rgba(154,160,166,0.35)', borderRadius: 4,
  padding: '2px 8px',
}

// ------------------------------------------------------------------ Hauptkomponente

export default function FullViewPage({ nodeId, workspaceId }: {
  nodeId: string
  workspaceId: string
}) {
  const [detail, setDetail] = useState<EamNodeDetail | null>(null)
  const [loading, setLoading] = useState(false)
  const [fehler, setFehler] = useState('')
  // Quality-Seal-Umschaltung (optimistisch, rev-basiert)
  const [sealBusy, setSealBusy] = useState(false)
  const [sealMeldung, setSealMeldung] = useState('')
  // Aktive Sektion (Scroll-Sync in der Sektionsnavi)
  const [aktiveSektion, setAktiveSektion] = useState(1)

  const laden = useCallback(async () => {
    setLoading(true)
    setFehler('')
    try {
      const d = await api.eamInventoryNode(nodeId, workspaceId)
      setDetail(d)
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
    } finally {
      setLoading(false)
    }
  }, [nodeId, workspaceId])

  useEffect(() => { void laden() }, [laden])

  // Scroll-Spy: aktive Sektion beim Scrollen markieren
  useEffect(() => {
    const onScroll = () => {
      const el = document.getElementById('fv-body')
      if (!el) return
      let aktuell = 1
      for (let i = 1; i <= 10; i++) {
        const sek = document.getElementById(`fv-sek-${i}`)
        if (sek && sek.getBoundingClientRect().top < 140) aktuell = i
      }
      setAktiveSektion(aktuell)
    }
    window.addEventListener('scroll', onScroll, { passive: true })
    return () => window.removeEventListener('scroll', onScroll)
  }, [])

  if (loading && !detail) {
    return (
      <div data-testid="fullview-page-loading" style={{
        display: 'flex', alignItems: 'center', justifyContent: 'center',
        width: '100%', height: '100%', background: '#14161a', color: '#9aa0a6',
        fontFamily: 'system-ui, sans-serif', fontSize: 14,
      }}>Lade Fact Sheet…</div>
    )
  }

  if (fehler && !detail) {
    return (
      <div style={{
        padding: 40, background: '#14161a', color: '#f87171',
        fontFamily: 'system-ui, sans-serif', fontSize: 14,
      }}>
        {fehler}
        <div><a href="#/inventory" style={{ color: '#4c8bf5', fontSize: 12 }}>← zurück zum Inventory</a></div>
      </div>
    )
  }

  const node = detail?.node
  if (!node) return null
  const seal = sealMeta(node.lx_state)
  const lc = lifecycleMeta(node.status)
  const klasse = lifecycleKlasse(node.node_type)
  // completion: DB speichert gemischt 0-1 und 0-100 → normalisieren
  const completionPct = node.completion_score <= 1 ? Math.round(node.completion_score * 100) : Math.round(node.completion_score)

  const ownerSaeulen: { pillar: string; label: string; icon: string; id: string | null }[] = [
    { pillar: 'BUSINESS_OWNER', label: 'Business', icon: '💼', id: node.business_owner_id },
    { pillar: 'DATA_OWNER', label: 'Data', icon: '🗄️', id: node.data_owner_id },
    { pillar: 'IT_OWNER', label: 'IT', icon: '🖥️', id: node.it_owner_id },
    { pillar: 'AI_OWNER', label: 'AI', icon: '🤖', id: node.ai_owner_id },
  ]
  const ownerships = detail?.ownerships ?? []

  const setSeal = async (ziel: string) => {
    setSealBusy(true)
    setSealMeldung('')
    try {
      await api.eamQualitySealUpdate(nodeId, workspaceId, node.rev, ziel)
      setSealMeldung(`Seal → ${ziel} gespeichert`)
      await laden()
    } catch (e) {
      setSealMeldung(`Fehler: ${e instanceof Error ? e.message : String(e)}`)
    } finally {
      setSealBusy(false)
    }
  }

  const props = node.properties ?? {}
  const propsAnzahl = Object.keys(props).length

  // ---------- Relationen je Sektion
  const bizRel = edgesInSektion(detail?.edges ?? [], ['BusinessCapability', 'Process', 'UserGroup'])
  const techRel = edgesInSektion(detail?.edges ?? [], ['Interface', 'DataObject'])
  const infraRel = edgesInSektion(detail?.edges ?? [], ['Provider', 'RunEnvironment', 'TechnicalStack', 'ITComponent'])
  const eigeneEdges = detail?.edges ?? []

  return (
    <div
      data-testid="fullview-page"
      style={{
        display: 'flex', flexDirection: 'column', width: '100%', height: '100%',
        background: '#14161a', color: '#e8eaed', fontFamily: 'system-ui, sans-serif',
      }}
    >
      {/* ================= Sticky Header ================= */}
      <div
        data-testid="fullview-header"
        style={{
          position: 'sticky', top: 0, zIndex: 100,
          background: '#17191e', borderBottom: '1px solid #2a2e35',
          padding: '12px 20px', display: 'flex', alignItems: 'center', gap: 12,
          flexWrap: 'wrap',
        }}
      >
        <a
          href="#/inventory"
          data-testid="fullview-zurueck"
          style={{ color: '#9aa0a6', textDecoration: 'none', fontSize: 13, whiteSpace: 'nowrap' }}
        >← Inventory</a>
        <span style={{ fontSize: 22 }}>{typIcon(node.node_type)}</span>
        <div style={{ minWidth: 220 }}>
          <div data-testid="fullview-name" style={{ fontSize: 16, fontWeight: 700 }}>
            {node.name}
          </div>
          <div style={{ fontSize: 11, color: '#6b7280' }}>
            {node.node_type} · {layerLabel(node.layer)}
            {node.hierarchy_path ? ` · Pfad: ${node.hierarchy_path.split('.').slice(-2).join('.')}` : ''}
          </div>
        </div>
        {/* Quality-Seal-Button (Seal-Zyklus: DRAFT → APPROVED → BROKEN → DRAFT) */}
        <button
          type="button"
          data-testid="fullview-seal-btn"
          disabled={sealBusy}
          onClick={async () => {
            const zyklus: Record<string, string> = { DRAFT: 'APPROVED', APPROVED: 'BROKEN', BROKEN: 'DRAFT', REJECTED: 'DRAFT' }
            await setSeal(zyklus[node.lx_state.toUpperCase()] ?? 'APPROVED')
          }}
          title="Quality Seal umschalten (Zyklus: Draft → Approved → Broken)"
          style={{
            display: 'flex', alignItems: 'center', gap: 6,
            fontSize: 12, fontWeight: 700,
            color: seal.farbe, background: `${seal.farbe}18`,
            border: `1px solid ${seal.farbe}`, borderRadius: 6,
            padding: '6px 12px', cursor: sealBusy ? 'wait' : 'pointer',
            fontFamily: 'system-ui, sans-serif', whiteSpace: 'nowrap',
          }}
        >
          {seal.icon} {seal.text}
        </button>
        {/* Completion-Score-Ring */}
        <CompletionRing pct={completionPct} />
        {/* 4-Owner-Leiste */}
        <div data-testid="fullview-owner-leiste" style={{ display: 'flex', gap: 4 }}>
          {ownerSaeulen.map((o) => (
            <span
              key={o.pillar}
              title={`${o.label} Owner: ${o.id ?? 'nicht zugewiesen'}`}
              style={{
                fontSize: 10, fontWeight: 700, width: 26, height: 26,
                borderRadius: '50%', display: 'inline-flex',
                alignItems: 'center', justifyContent: 'center',
                background: o.id ? 'rgba(76,139,245,0.2)' : 'rgba(154,160,166,0.12)',
                color: o.id ? '#4c8bf5' : '#6b7280',
                border: `1px solid ${o.id ? '#4c8bf5' : '#2a2e35'}`,
              }}
            >{o.icon}</span>
          ))}
        </div>
        {/* Bridge-Button (Application/ITArchitecture) */}
        {['Application', 'ITArchitecture', 'application', 'it_architecture'].includes(node.node_type) && (
          <button
            type="button"
            data-testid="fullview-open-in-ki-studio"
            onClick={() => { window.location.hash = `#/bridge/${nodeId}` }}
            title="Split-Screen Bridge: EAM-Kontext links, KI-Studio-Canvas rechts"
            style={{
              fontSize: 11, fontWeight: 700, color: '#4c8bf5',
              background: 'rgba(76,139,245,.15)', border: '1px solid #4c8bf5',
              borderRadius: 6, padding: '6px 10px', cursor: 'pointer',
              whiteSpace: 'nowrap',
            }}
          >
            ⚡ Open in KI-Studio
          </button>
        )}
        {/* Lifecycle-Badge */}
        <span
          data-testid="fullview-lifecycle-badge"
          title={`Klasse ${klasse}`}
          style={{
            fontSize: 11, color: lc.farbe, background: `${lc.farbe}18`,
            border: `1px solid ${lc.farbe}`, borderRadius: 4, padding: '2px 8px',
            whiteSpace: 'nowrap',
          }}
        >
          {klasse}·{lc.text}
        </span>
        {sealMeldung && (
          <span style={{ fontSize: 11, color: '#6b7280' }}>{sealMeldung}</span>
        )}
      </div>

      {/* ================= Sektionsnavi (Sticky, zweite Zeile) ================= */}
      <div style={{
        position: 'sticky', top: 65, zIndex: 90,
        background: '#14161a', borderBottom: '1px solid #2a2e35',
        padding: '6px 20px', display: 'flex', gap: 6, flexWrap: 'wrap',
        fontSize: 11, overflowX: 'auto',
      }}>
        {[
          ['Overview', 1], ['Ownership & RACI', 2], ['Lifecycle & Milestones', 3],
          ['Business Context', 4], ['Functional/Technical Fit', 5],
          ['Interfaces & Data Objects', 6], ['Infrastructure & FinOps', 7],
          ['Compliance/GRC', 8], ['Linked AI Tree', 9], ['Documents/Audit', 10],
        ].map(([label, nr]) => (
          <a
            key={nr}
            href={`#/inventory/${node.node_type}/${nodeId}?sek=${nr}`}
            onClick={(e) => {
              e.preventDefault()
              document.getElementById(`fv-sek-${nr}`)?.scrollIntoView({ behavior: 'smooth', block: 'start' })
            }}
            data-testid={`fullview-nav-${nr}`}
            style={{
              color: aktiveSektion === nr ? '#4c8bf5' : '#9aa0a6',
              background: aktiveSektion === nr ? '#23262c' : 'transparent',
              border: '1px solid transparent', borderRadius: 4,
              padding: '3px 8px', textDecoration: 'none', whiteSpace: 'nowrap',
              fontWeight: aktiveSektion === nr ? 700 : 400,
            }}
          >{nr}. {label}</a>
        ))}
      </div>

      {/* ================= Body: 10 Sektionen ================= */}
      <div id="fv-body" style={{ flex: 1, overflowY: 'auto', padding: '16px 20px 60px' }}>
        {/* ---- 1. Overview ---- */}
        <Sektion nr={1} titel="Overview" anchor={1}>
          <div style={{ fontSize: 13, lineHeight: 1.6, color: '#e8eaed', marginBottom: 10 }}>
            {node.description || <span style={{ color: '#6b7280' }}>Keine Beschreibung erfasst.</span>}
          </div>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
            <span style={CHIP}>Kategorie: {node.category ?? '—'}</span>
            <span style={CHIP}>Layer: {layerLabel(node.layer)}</span>
            <span style={CHIP}>Type: {node.node_type}</span>
            <span style={CHIP}>Completion: {completionPct}%</span>
            <span style={CHIP}>Erstellt: {new Date(node.created_at).toLocaleDateString('de-DE')}</span>
            <span style={CHIP}>Aktualisiert: {new Date(node.updated_at).toLocaleDateString('de-DE')}</span>
          </div>
        </Sektion>

        {/* ---- 2. Ownership & RACI ---- */}
        <Sektion nr={2} titel="Ownership & RACI" anchor={2}>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(2, 1fr)', gap: 8 }}>
            {ownerSaeulen.map((o) => {
              const assign = ownerships.find(x => x.pillar === o.pillar)
              return (
                <div
                  key={o.pillar}
                  data-testid={`fv-owner-${o.pillar}`}
                  style={{
                    background: '#23262c', borderRadius: 8, padding: '10px 12px',
                    border: `1px solid ${o.id ? '#3d5175' : '#2a2e35'}`,
                  }}
                >
                  <div style={{ fontSize: 12, fontWeight: 700, marginBottom: 4 }}>
                    {o.icon} {o.label} Owner
                  </div>
                  <div style={{ fontSize: 11, color: o.id ? '#4c8bf5' : '#6b7280', fontFamily: 'monospace' }}>
                    {o.id ? `${o.id.slice(0, 12)}…` : '— nicht zugewiesen'}
                  </div>
                  <div style={{ fontSize: 10, color: '#9aa0a6', marginTop: 4 }}>
                    Signoff: {assign?.signoff_state ?? '—'}
                    {assign?.is_inherited ? ' · inherited' : ''}
                  </div>
                </div>
              )
            })}
          </div>
        </Sektion>

        {/* ---- 3. Lifecycle & Milestones ---- */}
        <Sektion nr={3} titel="Lifecycle & Milestones" anchor={3}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 12, flexWrap: 'wrap' }}>
            <span style={{
              fontSize: 12, color: lc.farbe, background: `${lc.farbe}18`,
              border: `1px solid ${lc.farbe}`, borderRadius: 6, padding: '4px 10px', fontWeight: 700,
            }}>{klasse}·{lc.text}</span>
            <span style={CHIP}>Klasse {klasse} — {klasse === 'A' ? 'Temporal Asset (5 Phasen)' : klasse === 'B' ? 'Structural' : klasse === 'C' ? 'Governance Stage-Gate' : 'TOGAF State Machine'}</span>
          </div>
          {(node.lx_milestones?.length ?? 0) > 0 ? (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
              {node.lx_milestones!.map((m, i) => (
                <div key={i} style={ZEILE}>
                  <span>🏁 {m.name}</span>
                  <span style={{ color: '#9aa0a6', fontSize: 11 }}>{
                    m.ts ? new Date(m.ts).toLocaleDateString('de-DE') : '—'
                  }</span>
                </div>
              ))}
            </div>
          ) : (
            <div style={{ fontSize: 12, color: '#6b7280' }}>Keine Milestones erfasst (lx_milestones leer).</div>
          )}
        </Sektion>

        {/* ---- 4. Business Context ---- */}
        <Sektion nr={4} titel="Business Context" anchor={4}>
          {bizRel.length > 0 ? (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
              {bizRel.map((e) => (
                <div key={e.id} style={ZEILE}>
                  <span>{e.source_id === node.id ? '→' : '←'} {e.edge_type}</span>
                  <span style={{ color: '#9aa0a6', fontSize: 11 }}>
                    {e.source_id === node.id ? e.target_id.slice(0, 8) + '…' : e.source_id.slice(0, 8) + '…'}
                  </span>
                </div>
              ))}
            </div>
          ) : (
            <div style={{ fontSize: 12, color: '#6b7280' }}>
              Keine Business-Relations (Business Capability / Process / User Group).
            </div>
          )}
        </Sektion>

        {/* ---- 5. Functional/Technical Fit ---- */}
        <Sektion nr={5} titel="Functional / Technical Fit" anchor={5}>
          {(node.na_fields?.length ?? 0) > 0 ? (
            <div style={{ marginBottom: 10 }}>
              <div style={{ fontSize: 11, color: '#9aa0a6', marginBottom: 4 }}>N/A-Felder (nicht relevant):</div>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                {node.na_fields!.map((f) => <span key={f} style={CHIP}>{f}</span>)}
              </div>
            </div>
          ) : (
            <div style={{ fontSize: 12, color: '#6b7280', marginBottom: 10 }}>Alle Felder relevant (keine N/A-Markierungen).</div>
          )}
          <div style={ZEILE}>
            <span>Completion Score</span>
            <span style={{ fontWeight: 700 }}>{completionPct}%</span>
          </div>
          <div style={ZEILE}>
            <span>Na-Felder</span>
            <span>{node.na_fields?.length ?? 0}</span>
          </div>
        </Sektion>

        {/* ---- 6. Interfaces & Data Objects ---- */}
        <Sektion nr={6} titel="Interfaces & Data Objects" anchor={6}>
          {techRel.length > 0 ? (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
              {techRel.map((e) => (
                <div key={e.id} style={ZEILE}>
                  <span>{e.source_id === node.id ? '→' : '←'} {e.edge_type}</span>
                  <span style={{ color: '#9aa0a6', fontSize: 11 }}>
                    {e.source_id === node.id ? e.target_id.slice(0, 8) + '…' : e.source_id.slice(0, 8) + '…'}
                  </span>
                </div>
              ))}
            </div>
          ) : (
            <div style={{ fontSize: 12, color: '#6b7280' }}>Keine Interface-/DataObject-Relations.</div>
          )}
        </Sektion>

        {/* ---- 7. Infrastructure & FinOps ---- */}
        <Sektion nr={7} titel="Infrastructure & FinOps" anchor={7}>
          {infraRel.length > 0 ? (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 4, marginBottom: 8 }}>
              {infraRel.map((e) => (
                <div key={e.id} style={ZEILE}>
                  <span>{e.source_id === node.id ? '→' : '←'} {e.edge_type}</span>
                  <span style={{ color: '#9aa0a6', fontSize: 11 }}>
                    {e.source_id === node.id ? e.target_id.slice(0, 8) + '…' : e.source_id.slice(0, 8) + '…'}
                  </span>
                </div>
              ))}
            </div>
          ) : (
            <div style={{ fontSize: 12, color: '#6b7280', marginBottom: 8 }}>
              Keine Infrastruktur-Relations (Provider / RunEnvironment / Technical Stack).
            </div>
          )}
          {/* FinOps-Metadaten aus Properties */}
          {propText(props, 'host_port') && (
            <div style={ZEILE}><span>Host-Port</span><span style={{ fontFamily: 'monospace' }}>{propText(props, 'host_port')}</span></div>
          )}
          {propText(props, 'docker_container') && (
            <div style={ZEILE}><span>Docker Container</span><span style={{ fontFamily: 'monospace' }}>{propText(props, 'docker_container')}</span></div>
          )}
          {propText(props, 'docker_networks') && (
            <div style={ZEILE}><span>Docker Networks</span><span style={{ fontFamily: 'monospace' }}>{propText(props, 'docker_networks')}</span></div>
          )}
        </Sektion>

        {/* ---- 8. Compliance / GRC / GDPR ---- */}
        <Sektion nr={8} titel="Compliance / GRC / GDPR" anchor={8}>
          <div style={ZEILE}>
            <span>Quality Seal</span>
            <span style={{ color: seal.farbe, fontWeight: 700 }}>{seal.icon} {seal.text}</span>
          </div>
          <div style={ZEILE}>
            <span>Owner-Governance</span>
            <span style={{ fontSize: 11, color: '#9aa0a6' }}>
              {JSON.stringify(node.ownership_governance ?? {}).slice(0, 60)}
            </span>
          </div>
          <div style={ZEILE}>
            <span>EU AI Act Relevanz</span>
            <span style={{ fontSize: 11, color: node.ai_owner_id ? '#22c55e' : '#f59e0b' }}>
              {node.ai_owner_id ? 'AI Owner zugewiesen' : 'Kein AI Owner — Prüfbedarf'}
            </span>
          </div>
        </Sektion>

        {/* ---- 9. Linked AI Execution Tree ---- */}
        <Sektion nr={9} titel="Linked AI Execution Tree" anchor={9}>
          {(() => {
            const linkedIdee = props.linked_idee_id ?? props.linkedIdeeId
            if (linkedIdee) {
              return (
                <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                  <span style={{ fontSize: 13 }}>🔗 Verknüpfte idee: <code style={{ color: '#4c8bf5' }}>{String(linkedIdee).slice(0, 12)}…</code></span>
                  <button
                    type="button"
                    data-testid="fv-open-ki-tree"
                    onClick={() => { window.location.hash = `#/bridge/${nodeId}` }}
                    style={{
                      fontSize: 12, color: '#0e1116', background: '#4c8bf5',
                      border: '1px solid #4c8bf5', borderRadius: 6,
                      padding: '5px 12px', cursor: 'pointer', fontWeight: 700,
                    }}
                  >⚡ KI-Studio öffnen</button>
                </div>
              )
            }
            return (
              <div style={{ fontSize: 12, color: '#6b7280' }}>
                Kein KI-Execution-Tree verknüpft (linked_idee_id nicht gesetzt).
                Application/ITArchitecture-Fact-Sheets können über „⚡ Open in KI-Studio“ verknüpft werden.
              </div>
            )
          })()}
          {/* Sub-Tree-Verweis (ltree, Sprint 1.2) */}
          {node.hierarchy_path && (
            <div style={{ marginTop: 10, fontSize: 11, color: '#9aa0a6' }}>
              Hierarchy Path (<code>{node.hierarchy_path.slice(0, 60)}{node.hierarchy_path.length > 60 ? '…' : ''}</code>)
            </div>
          )}
        </Sektion>

        {/* ---- 10. Documents / SBOM / Audit ---- */}
        <Sektion nr={10} titel="Documents / SBOM / Audit" anchor={10}>
          <div style={{ fontSize: 11, color: '#9aa0a6', marginBottom: 6 }}>
            Änderungshistorie ({detail?.revisions.length ?? 0} Revisionen, letzte 20) — Audit-Trail:
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 4, maxHeight: 260, overflowY: 'auto' }}>
            {(detail?.revisions ?? []).map((r) => (
              <div
                key={r.id}
                data-testid={`fv-revision-${r.rev}`}
                style={{
                  fontSize: 11, color: '#9aa0a6', padding: '4px 8px',
                  background: '#23262c', borderRadius: 4,
                  display: 'flex', gap: 10,
                }}
              >
                <span style={{ color: '#e8eaed' }}>rev {r.rev}</span>
                <span>{r.change_type}</span>
                <span style={{ marginLeft: 'auto' }}>{new Date(r.changed_at).toLocaleString('de-DE')}</span>
              </div>
            ))}
            {(detail?.revisions.length ?? 0) === 0 && (
              <div style={{ fontSize: 12, color: '#6b7280' }}>Keine Revisionen erfasst.</div>
            )}
          </div>
          {/* Properties (Faktischer Datensatz) */}
          {propsAnzahl > 0 && (
            <details style={{ marginTop: 10 }}>
              <summary style={{ fontSize: 11, color: '#9aa0a6', cursor: 'pointer' }}>
                Properties ({propsAnzahl} Felder) — LeanIX-Import-Metadaten / SBOM-Verweise
              </summary>
              <pre style={{
                fontSize: 10.5, color: '#e8eaed', background: '#23262c', padding: 10,
                borderRadius: 6, overflow: 'auto', lineHeight: 1.4, marginTop: 8,
              }}>{JSON.stringify(props, null, 2)}</pre>
            </details>
          )}
          {/* Belegte Relations-Zusammenfassung */}
          <div style={{ marginTop: 10, fontSize: 11, color: '#9aa0a6' }}>
            Beziehungen: {eigeneEdges.length} gesamt
            {' · '}Business: {bizRel.length}{' · '}Tech: {techRel.length}{' · '}Infra: {infraRel.length}
          </div>
        </Sektion>
      </div>
    </div>
  )
}
