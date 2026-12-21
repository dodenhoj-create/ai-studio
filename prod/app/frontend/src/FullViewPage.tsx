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
import { api, type EamNodeDetail, type EamNodeUpdate, type EamRevisionPatchFeld } from './api'
import { PublicVorlagenKopierenButton, pubVorlagenKontext, wechselZuZielWorkspace, type PubVorlagenKontext } from './PublicVorlagen'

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

/** ai_act_meta-Key als sicherer String (unknown → string). */
function metaText(meta: Record<string, unknown> | null | undefined, key: string): string {
  if (!meta) return ''
  const v = meta[key]
  if (v === undefined || v === null) return ''
  if (typeof v === 'string') return v
  return String(v)
}

/** Bekannte Enum-Werte lesbar anzeigen (LeanIX-Keys, AI-Act-Keys). */
const FELD_WERT_LABELS: Record<string, string> = {
  // business_criticality
  businessCritical: 'Business Critical', businessOperational: 'Business Operational',
  businessSupportive: 'Business Supportive', businessAdministrative: 'Business Administrative',
  // kritis_status
  notInKritisScope: 'Not in KRITIS Scope', critical: 'Critical', high: 'High',
  moderate: 'Moderate', low: 'Low',
  // lx_ai_usage
  aiEnabled: 'AI Enabled', inference: 'Inference', training: 'Training',
  'fine-tuning': 'Fine-Tuning', hosting: 'Hosting',
  // lx_ai_risk / ai_act_meta.risk_class
  minimal: 'Minimal', limited: 'Limited',
  // ai_act_meta.risk_class
  unacceptable: 'Unacceptable (Art. 5)',
  // ai_act_meta.conformity_status / fria_status
  not_started: 'Not started', in_progress: 'In progress', completed: 'Completed',
  not_applicable: 'Not applicable', required: 'Required', not_required: 'Not required',
  // pii_classification
  personal: 'Personenbezogen', special_category: 'Besondere Kategorie',
}

function feldWertLesbar(wert: string | null | undefined): string {
  if (!wert) return '—'
  return FELD_WERT_LABELS[wert] ?? wert
}

/** Felder, die im Edit-Modus über die Feld-Drafts editierbar sind
 *  (Sektion 1: Overview, Sektion 3: lx_state, Sektion 8: Compliance).
 *  Beschreibung + ai_act_meta-Fragmente werden separat gehandhabt. */
const FELD_KEYS = [
  'business_criticality', 'kritis_status', 'lx_ai_usage', 'rto', 'rpo',
  'lx_state', 'lx_ai_risk', 'personal_data_processing', 'pii_classification',
] as const

/** Relationen nach Edge-Typ gruppieren für die Sektions-Darstellung. */
function edgesInSektion(edges: EamNodeDetail['edges'], patterns: string[]): EamNodeDetail['edges'] {
  return edges.filter(e =>
    patterns.some(p => e.edge_type.toLowerCase().includes(p.toLowerCase())))
}

// ------------------------------------------------------------------ Herkunft (F1)

/** Dogfood F1: woher kam der User in die FullView? Steuert den Zurück-Link. */
type FullViewHerkunft = 'inventory' | 'landscape' | 'search' | ''

const ZURUECK_LABEL: Record<FullViewHerkunft, string> = {
  inventory: '← Inventory',
  landscape: '← Landscape',
  search: '← Zurück',
  // Herkunft unklar → Fallback wie das Hash-Ziel '#/landscape'.
  '': '← Landscape',
}

/** Hash-Ziel des Zurück-Links (search: nur Fallback, Klick geht via History). */
function zurueckZiel(h: FullViewHerkunft): string {
  if (h === 'inventory') return '#/inventory'
  return '#/landscape'
}

/** Dynamischer Zurück-Link über der FullView (F1: kontextabhängig). */
function ZurueckLink({ herkunft }: { herkunft: FullViewHerkunft }) {
  const istSuch = herkunft === 'search'
  return (
    <a
      href={istSuch ? zurueckZiel('search') : zurueckZiel(herkunft)}
      data-testid="fullview-zurueck"
      data-herkunft={herkunft || 'unbekannt'}
      onClick={(e) => {
        // Aus Global Search (Command Palette): zurück zur vorherigen Seite
        // über die History (dort stand der Such-View) — sonst Fallback-Hash.
        if (!istSuch) return
        e.preventDefault()
        if (window.history.length > 1) window.history.back()
        else window.location.hash = '#/inventory'
      }}
      style={{ color: '#9aa0a6', textDecoration: 'none', fontSize: 13, whiteSpace: 'nowrap' }}
    >{ZURUECK_LABEL[herkunft]}</a>
  )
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

/** Gemeinsames Styling für Edit-Inputs im Feld-Edit-Modus. */
const EDIT_INPUT: React.CSSProperties = {
  width: '100%', fontSize: 12, fontFamily: 'system-ui, sans-serif',
  background: '#1e2128', color: '#e8eaed',
  border: '1px solid #3d5175', borderRadius: 6, padding: '4px 8px',
}
/** Label über einem Edit-Feld. */
const EDIT_LABEL: React.CSSProperties = {
  fontSize: 11, fontWeight: 700, color: '#9aa0a6', margin: '8px 0 3px',
}

// ------------------------------------------------------------------ Audit-Trail-Meta

/** Feldname lesbar (Deutsch) für die Änderungshistorie. */
function revisionFeldLabel(feld: string): string {
  const map: Record<string, string> = {
    name: 'Name', description: 'Beschreibung', category: 'Kategorie',
    status: 'Status', lx_state: 'Quality Seal', na_fields: 'N/A-Felder',
    lx_milestones: 'Milestones', completion_score: 'Completion Score',
    business_criticality: 'Business Criticality',
    application_type: 'Application Type', kritis_status: 'KRITIS-Status',
    personal_data_processing: 'Personenbezogene Daten',
    rto: 'RTO', rpo: 'RPO',
    lx_ai_usage: 'AI Usage', lx_ai_risk: 'AI Risiko', lx_ai_type: 'AI Typ',
    ai_act_meta: 'AI Act Meta', pii_classification: 'PII-Klassifikation',
    properties: 'Properties',
  }
  if (map[feld]) return map[feld]
  const idx = feld.indexOf('.')
  if (idx > 0) {
    const basis = map[feld.slice(0, idx)] ?? feld.slice(0, idx)
    return `${basis}: ${feld.slice(idx + 1)}`
  }
  return feld
}

/** Säulen-Badge-Farben für den Audit-Trail. */
function sauleMeta(saeule: string): { farbe: string } {
  const map: Record<string, string> = {
    Business: '#3b82f6', Data: '#06b6d4', IT: '#f59e0b', AI: '#8b5cf6',
    Lifecycle: '#22c55e', Grunddaten: '#9aa0a6',
  }
  return { farbe: map[saeule] ?? '#9aa0a6' }
}

/** change_type-Badge (UPDATE / INSERT / DELETE). */
function revisionTypMeta(t: string): { text: string; farbe: string } {
  if (t === 'UPDATE') return { text: 'Update', farbe: '#3b82f6' }
  if (t === 'INSERT') return { text: 'Neu', farbe: '#22c55e' }
  if (t === 'DELETE') return { text: 'Gelöscht', farbe: '#ef4444' }
  return { text: t, farbe: '#9aa0a6' }
}

// ------------------------------------------------------------------ Hauptkomponente

export default function FullViewPage({ nodeId, workspaceId, herkunft = '' }: {
  nodeId: string
  workspaceId: string
  /** Dogfood F1: Herkunft ('inventory' | 'landscape' | 'search') für den Zurück-Link. */
  herkunft?: FullViewHerkunft
}) {
  const [detail, setDetail] = useState<EamNodeDetail | null>(null)
  // t_e6bb502e (v009 §4.2): Public-Vorlagen-Kontext — ist DIESER Knoten Teil
  // des Tier-'public'-Workspaces, zeigt der Header den Per-Knoten-Clone-
  // Button (Teilbaum-Deep-Clone + Weiterleitung ins eigene AI Studio).
  const [pubKontext, setPubKontext] = useState<PubVorlagenKontext | null>(null)
  useEffect(() => {
    let aktiv = true
    void pubVorlagenKontext().then((k) => { if (aktiv) setPubKontext(k) })
    return () => { aktiv = false }
  }, [])
  const [loading, setLoading] = useState(false)
  const [fehler, setFehler] = useState('')
  // Quality-Seal-Umschaltung (optimistisch, rev-basiert)
  const [sealBusy, setSealBusy] = useState(false)
  const [sealMeldung, setSealMeldung] = useState('')
  // Aktive Sektion (Scroll-Sync in der Sektionsnavi)
  const [aktiveSektion, setAktiveSektion] = useState(1)
  // Edit-Modus Sektion 2 (Ownership & RACI): pillar → gewählte User-UUID
  // ('' = nicht zugewiesen; Vorauswahl = aktueller Zustand des Knotens)
  const [editModus, setEditModus] = useState(false)
  const [ownerDrafts, setOwnerDrafts] = useState<Record<string, string>>({})
  // Edit-Modus Felder (Sektionen 1/3/8): Feldname → Draft-String ('' = leer).
  // Beschreibung + ai_act_meta-Fragmente als ai_meta_risk_class/ai_meta_fria_status.
  const [feldDrafts, setFeldDrafts] = useState<Record<string, string>>({})
  const [feldSpeichere, setFeldSpeichere] = useState(false)
  const [feldMeldung, setFeldMeldung] = useState('')
  // B7-Muster: Owner-UUID → Anzeigename (View-Modus) + wählbare Optionen
  const [ownerNamen, setOwnerNamen] = useState<Record<string, string>>({})
  const [ownerOptionen, setOwnerOptionen] = useState<{ id: string; name: string }[]>([])
  const [ownerSpeichere, setOwnerSpeichere] = useState(false)
  const [ownerMeldung, setOwnerMeldung] = useState('')
  // Audit-Trail (t_auditrail): aufgeklappte Revisionen (rev → offen)
  const [revisionOffen, setRevisionOffen] = useState<Record<number, boolean>>({})

  const laden = useCallback(async () => {
    setLoading(true)
    setFehler('')
    try {
      // Owner-Metadaten (Namen + Optionen) parallel lesen — ein Fehlversuch
      // beeinträchtigt die Seite nicht (Fallback: gekürzte UUID-Anzeige).
      const [d, o] = await Promise.all([
        api.eamInventoryNode(nodeId, workspaceId),
        api.eamOwnerships(nodeId, workspaceId).catch(() => null),
      ])
      setDetail(d)
      setOwnerNamen(o?.owner_names ?? {})
      setOwnerOptionen(o?.owner_options ?? [])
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
      }}>Lade Objekt…</div>
    )
  }

  if (fehler && !detail) {
    return (
      <div style={{
        padding: 40, background: '#14161a', color: '#f87171',
        fontFamily: 'system-ui, sans-serif', fontSize: 14,
      }}>
        {fehler}
        <div><ZurueckLink herkunft={herkunft} /></div>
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

  // ---- Edit-Modus (Sektionen 1/2/3/8): Toggle + Speichern ---------------
  const editUmschalten = () => {
    if (!editModus) {
      // Beim Öffnen alle Drafts auf den aktuellen Zustand setzen.
      const d: Record<string, string> = {}
      for (const o of ownerSaeulen) d[o.pillar] = o.id ?? ''
      setOwnerDrafts(d)
      setOwnerMeldung('')
      const f: Record<string, string> = { description: node.description ?? '' }
      for (const k of FELD_KEYS) {
        const raw = (node as unknown as Record<string, unknown>)[k]
        f[k] = raw === undefined || raw === null || raw === '' ? '' : String(raw)
      }
      if (!f.pii_classification) f.pii_classification = 'none'
      f.ai_meta_risk_class = metaText(node.ai_act_meta, 'risk_class')
      f.ai_meta_fria_status = metaText(node.ai_act_meta, 'fria_status')
      setFeldDrafts(f)
      setFeldMeldung('')
    } else {
      setOwnerDrafts({})
      setFeldDrafts({})
    }
    setEditModus(m => !m)
  }

  const ownerSpeichern = async () => {
    const geaendert = ownerSaeulen
      .map(o => ({ pillar: o.pillar, alt: o.id ?? '', neu: ownerDrafts[o.pillar] ?? '' }))
      .filter(x => x.neu && x.neu !== x.alt)
    if (geaendert.length === 0) {
      setOwnerMeldung('Keine Änderung — nichts gespeichert')
      return
    }
    setOwnerSpeichere(true)
    setOwnerMeldung('')
    try {
      // POST /api/eam/ownerships je geändertem Pillar (Upsert im Backend).
      for (const g of geaendert) {
        await api.eamOwnerSetzen(workspaceId, nodeId, g.pillar, g.neu)
      }
      setOwnerMeldung(
        `Owner gespeichert: ${geaendert.map(g => g.pillar.replace('_OWNER', '')).join(', ')}`)
      setEditModus(false)
      setOwnerDrafts({})
      await laden()
    } catch (e) {
      setOwnerMeldung(`Fehler: ${e instanceof Error ? e.message : String(e)}`)
    } finally {
      setOwnerSpeichere(false)
    }
  }

  /** Feld-Edits (Sektionen 1/3/8) über PATCH /api/eam/nodes speichern:
   *  nur geänderte Felder im Payload (Backend: None = Feld anfassen lassen),
   *  rev für Optimistic Concurrency, danach Auto-Reload. */
  const feldSpeichern = async () => {
    const patch: EamNodeUpdate = { rev: node.rev }
    const neue: string[] = []
    // Beschreibung: Änderung vergleichen (auch Leerung zulassen).
    if ((feldDrafts.description ?? '') !== (node.description ?? '')) {
      patch.description = feldDrafts.description ?? ''
      neue.push(revisionFeldLabel('description'))
    }
    // Einfache Felder: nur schreiben, wenn Draft gesetzt und ≠ Alt-Wert.
    for (const k of FELD_KEYS) {
      const draft = feldDrafts[k] ?? ''
      const alt = (node as unknown as Record<string, unknown>)[k]
      const altStr = alt === undefined || alt === null || alt === '' ? '' : String(alt)
      if (draft === '' || draft === altStr) continue
      ;(patch as unknown as Record<string, unknown>)[k] = draft
      neue.push(revisionFeldLabel(k))
    }
    // AI-Act-Meta: Partial-Update — Backend merged über den Alt-Stand.
    type AiActMetaPatch = NonNullable<EamNodeUpdate['ai_act_meta']>
    const metaPatch: AiActMetaPatch = {}
    if (feldDrafts.ai_meta_risk_class
        && feldDrafts.ai_meta_risk_class !== metaText(node.ai_act_meta, 'risk_class')) {
      // Werte kommen aus den vordefinierten Select-Optionen.
      metaPatch.risk_class = feldDrafts.ai_meta_risk_class as AiActMetaPatch['risk_class']
    }
    if (feldDrafts.ai_meta_fria_status
        && feldDrafts.ai_meta_fria_status !== metaText(node.ai_act_meta, 'fria_status')) {
      metaPatch.fria_status = feldDrafts.ai_meta_fria_status as AiActMetaPatch['fria_status']
    }
    if (metaPatch.risk_class) neue.push('AI Act Risiko (Meta)')
    if (metaPatch.fria_status) neue.push('FRIA-Status (Meta)')
    if (Object.keys(metaPatch).length > 0) patch.ai_act_meta = metaPatch

    if (Object.keys(patch).length === 1) {
      setFeldMeldung('Keine Änderung — nichts gespeichert')
      return
    }
    setFeldSpeichere(true)
    setFeldMeldung('')
    try {
      await api.eamNodeUpdate(node.id, workspaceId, patch)
      setFeldMeldung(`Gespeichert: ${neue.join(', ')}`)
      setEditModus(false)
      setOwnerDrafts({})
      setFeldDrafts({})
      await laden()
    } catch (e) {
      setFeldMeldung(`Fehler: ${e instanceof Error ? e.message : String(e)}`)
    } finally {
      setFeldSpeichere(false)
    }
  }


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
        <ZurueckLink herkunft={herkunft} />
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
        {/* t_e6bb502e (v009 §4.2): Per-Knoten-Clone-Button — Knoten im
            Public Workspace: Teilbaum in den eigenen Workspace kopieren. */}
        {pubKontext?.publicWsId && workspaceId === pubKontext.publicWsId && (
          <PublicVorlagenKopierenButton
            nodeId={node.id}
            zielWsId={pubKontext.zielWsId}
            onKopiert={(r) => {
              // Konzept §4.2 Schritt 3: Weiterleitung ins eigene ⚡ AI
              // Studio mit der frischen Kopie.
              if (r.ziel_wurzel_id) {
                wechselZuZielWorkspace(String(pubKontext.zielWsId), r.ziel_wurzel_id)
              }
            }}
          />
        )}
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
              title={`${o.label} Owner: ${o.id ? (ownerNamen[o.id] ?? o.id) : 'nicht zugewiesen'}`}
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
        {/* Bearbeiten-Button — Edit-Modus (Sektionen 1/2/3/8). */}
        <button
          type="button"
          data-testid="fullview-edit-btn"
          disabled={ownerSpeichere || feldSpeichere}
          onClick={editUmschalten}
          title="Objekt bearbeiten (Beschreibung, Criticality, KRITIS, AI Usage, RTO/RPO, Lifecycle, Compliance, Owner)"
          style={{
            fontSize: 12, fontWeight: 700, color: editModus ? '#f59e0b' : '#4c8bf5',
            background: editModus ? 'rgba(245,158,11,.12)' : 'rgba(76,139,245,.12)',
            border: `1px solid ${editModus ? '#f59e0b' : '#4c8bf5'}`,
            borderRadius: 6, padding: '6px 12px',
            cursor: (ownerSpeichere || feldSpeichere) ? 'wait' : 'pointer',
            fontFamily: 'system-ui, sans-serif', whiteSpace: 'nowrap',
          }}
        >
          {editModus ? '✕ Schließen' : '✏️ Bearbeiten'}
        </button>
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
        {/* Globale Speichern-Leiste des Edit-Modus (Felder Sektionen 1/3/8;
            Owner in Sektion 2 haben den eigenen Speichern-Button). */}
        {editModus && (
          <div
            data-testid="fv-edit-leiste"
            style={{
              display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap',
              background: 'rgba(76,139,245,0.08)', border: '1px solid #3d5175',
              borderRadius: 8, padding: '10px 14px', marginBottom: 14,
            }}
          >
            <button
              type="button"
              data-testid="fv-feld-save"
              disabled={feldSpeichere || ownerSpeichere}
              onClick={feldSpeichern}
              style={{
                fontSize: 12, fontWeight: 700, color: '#0e1116', background: '#4c8bf5',
                border: '1px solid #4c8bf5', borderRadius: 6, padding: '6px 14px',
                cursor: feldSpeichere ? 'wait' : 'pointer', fontFamily: 'system-ui, sans-serif',
              }}
            >{feldSpeichere ? 'Speichere…' : '💾 Speichern'}</button>
            <span style={{ fontSize: 11, color: '#9aa0a6' }}>
              Felder in den Sektionen 1, 3 und 8 ändern — Owner in Sektion 2
              (dort eigener Speichern-Button). Danach hier speichern.
            </span>
            {feldMeldung && (
              <span
                data-testid="fv-feld-meldung"
                style={{ fontSize: 11, color: feldMeldung.startsWith('Fehler') ? '#f87171' : '#22c55e' }}
              >{feldMeldung}</span>
            )}
          </div>
        )}
        {/* ---- 1. Overview ---- */}
        <Sektion nr={1} titel="Overview" anchor={1}>
          {editModus ? (
            <div>
              <div style={EDIT_LABEL}>Beschreibung</div>
              <textarea
                data-testid="fv-edit-description"
                rows={4}
                value={feldDrafts.description ?? ''}
                disabled={feldSpeichere}
                onChange={(e) => setFeldDrafts(s => ({ ...s, description: e.target.value }))}
                style={{ ...EDIT_INPUT, fontSize: 13, resize: 'vertical' }}
              />
              <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
                <div style={{ flex: 1, minWidth: 190 }}>
                  <div style={EDIT_LABEL}>Business Criticality</div>
                  <select
                    data-testid="fv-edit-business_criticality"
                    value={feldDrafts.business_criticality ?? ''}
                    disabled={feldSpeichere}
                    onChange={(e) => setFeldDrafts(s => ({ ...s, business_criticality: e.target.value }))}
                    style={EDIT_INPUT}
                  >
                    <option value="">— nicht gesetzt —</option>
                    <option value="businessCritical">Business Critical</option>
                    <option value="businessOperational">Business Operational</option>
                    <option value="businessSupportive">Business Supportive</option>
                    <option value="businessAdministrative">Business Administrative</option>
                  </select>
                </div>
                <div style={{ flex: 1, minWidth: 190 }}>
                  <div style={EDIT_LABEL}>KRITIS Relevanz</div>
                  <select
                    data-testid="fv-edit-kritis_status"
                    value={feldDrafts.kritis_status ?? ''}
                    disabled={feldSpeichere}
                    onChange={(e) => setFeldDrafts(s => ({ ...s, kritis_status: e.target.value }))}
                    style={EDIT_INPUT}
                  >
                    <option value="">— nicht gesetzt —</option>
                    <option value="notInKritisScope">Not in KRITIS Scope</option>
                    <option value="critical">Critical</option>
                    <option value="high">High</option>
                    <option value="moderate">Moderate</option>
                    <option value="low">Low</option>
                  </select>
                </div>
                <div style={{ flex: 1, minWidth: 170 }}>
                  <div style={EDIT_LABEL}>AI Usage (LeanIX)</div>
                  <select
                    data-testid="fv-edit-lx_ai_usage"
                    value={feldDrafts.lx_ai_usage ?? ''}
                    disabled={feldSpeichere}
                    onChange={(e) => setFeldDrafts(s => ({ ...s, lx_ai_usage: e.target.value }))}
                    style={EDIT_INPUT}
                  >
                    <option value="">— nicht gesetzt —</option>
                    <option value="none">Keine AI</option>
                    <option value="aiEnabled">AI Enabled</option>
                    <option value="inference">Inference</option>
                    <option value="training">Training</option>
                    <option value="fine-tuning">Fine-Tuning</option>
                    <option value="hosting">Hosting</option>
                  </select>
                </div>
              </div>
              <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
                <div style={{ flex: 1, minWidth: 120 }}>
                  <div style={EDIT_LABEL}>RTO (Recovery Time)</div>
                  <input
                    data-testid="fv-edit-rto"
                    value={feldDrafts.rto ?? ''}
                    disabled={feldSpeichere}
                    placeholder="z.B. 4h"
                    onChange={(e) => setFeldDrafts(s => ({ ...s, rto: e.target.value }))}
                    style={EDIT_INPUT}
                  />
                </div>
                <div style={{ flex: 1, minWidth: 120 }}>
                  <div style={EDIT_LABEL}>RPO (Recovery Point)</div>
                  <input
                    data-testid="fv-edit-rpo"
                    value={feldDrafts.rpo ?? ''}
                    disabled={feldSpeichere}
                    placeholder="z.B. 1h"
                    onChange={(e) => setFeldDrafts(s => ({ ...s, rpo: e.target.value }))}
                    style={EDIT_INPUT}
                  />
                </div>
              </div>
            </div>
          ) : (
            <>
              <div style={{ fontSize: 13, lineHeight: 1.6, color: '#e8eaed', marginBottom: 10 }}>
                {node.description || <span style={{ color: '#6b7280' }}>Keine Beschreibung erfasst.</span>}
              </div>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 4, marginBottom: 10 }}>
                <div style={ZEILE}>
                  <span>Business Criticality</span>
                  <span>{feldWertLesbar(node.business_criticality)}</span>
                </div>
                <div style={ZEILE}>
                  <span>KRITIS Relevanz</span>
                  <span>{feldWertLesbar(node.kritis_status)}</span>
                </div>
                <div style={ZEILE}>
                  <span>AI Usage</span>
                  <span>{node.lx_ai_usage === 'none' ? 'Keine AI' : feldWertLesbar(node.lx_ai_usage)}</span>
                </div>
                <div style={ZEILE}>
                  <span>RTO</span>
                  <span>{node.rto || '—'}</span>
                </div>
                <div style={ZEILE}>
                  <span>RPO</span>
                  <span>{node.rpo || '—'}</span>
                </div>
              </div>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                <span style={CHIP}>Kategorie: {node.category ?? '—'}</span>
                <span style={CHIP}>Layer: {layerLabel(node.layer)}</span>
                <span style={CHIP}>Type: {node.node_type}</span>
                <span style={CHIP}>Completion: {completionPct}%</span>
                <span style={CHIP}>Erstellt: {new Date(node.created_at).toLocaleDateString('de-DE')}</span>
                <span style={CHIP}>Aktualisiert: {new Date(node.updated_at).toLocaleDateString('de-DE')}</span>
              </div>
            </>
          )}
        </Sektion>

        {/* ---- 2. Ownership & RACI ---- */}
        <Sektion nr={2} titel="Ownership & RACI" anchor={2}>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(2, 1fr)', gap: 8 }}>
            {ownerSaeulen.map((o) => {
              const assign = ownerships.find(x => x.pillar === o.pillar)
              const draftWert = ownerDrafts[o.pillar] ?? o.id ?? ''
              const aktuellerName = o.id ? (ownerNamen[o.id] ?? `${o.id.slice(0, 12)}…`) : null
              // Edit-Select-Optionen: Backend-Optionen; der aktuelle Owner ist
              // (API-Fall) sicherheitshalber immer als Option enthalten.
              const optionen = ownerOptionen.some(u => u.id === draftWert) || !o.id
                ? ownerOptionen
                : [{ id: o.id as string, name: aktuellerName ?? draftWert.slice(0, 12) }, ...ownerOptionen]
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
                  {editModus ? (
                    <select
                      data-testid={`fv-owner-select-${o.pillar}`}
                      value={draftWert}
                      disabled={ownerSpeichere}
                      onChange={(e) => {
                        const wert = e.target.value
                        setOwnerDrafts(z => ({ ...z, [o.pillar]: wert }))
                      }}
                      style={{
                        width: '100%', fontSize: 12, fontFamily: 'system-ui, sans-serif',
                        background: '#1e2128', color: '#e8eaed',
                        border: '1px solid #3d5175', borderRadius: 6, padding: '4px 8px',
                      }}
                    >
                      {!o.id && (
                        <option value="" disabled>nicht zugewiesen</option>
                      )}
                      {optionen.map((u) => (
                        <option key={u.id} value={u.id}>{u.name}</option>
                      ))}
                    </select>
                  ) : (
                    <div
                      data-testid={`fv-owner-name-${o.pillar}`}
                      title={o.id ?? 'nicht zugewiesen'}
                      style={{ fontSize: 11, color: o.id ? '#4c8bf5' : '#6b7280' }}
                    >
                      {o.id ? aktuellerName : '— nicht zugewiesen'}
                    </div>
                  )}
                  <div style={{ fontSize: 10, color: '#9aa0a6', marginTop: 4 }}>
                    Signoff: {assign?.signoff_state ?? '—'}
                    {assign?.is_inherited ? ' · inherited' : ''}
                  </div>
                </div>
              )
            })}
          </div>
          {editModus && (
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginTop: 10, flexWrap: 'wrap' }}>
              <button
                type="button"
                data-testid="fv-owner-save"
                disabled={ownerSpeichere}
                onClick={ownerSpeichern}
                style={{
                  fontSize: 12, fontWeight: 700, color: '#0e1116', background: '#4c8bf5',
                  border: '1px solid #4c8bf5', borderRadius: 6, padding: '6px 14px',
                  cursor: ownerSpeichere ? 'wait' : 'pointer', fontFamily: 'system-ui, sans-serif',
                }}
              >💾 Speichern</button>
              <span
                data-testid="fv-owner-hinweis"
                style={{ fontSize: 11, color: '#9aa0a6' }}
              >
                Owner in den Dropdowns wählen und speichern.
              </span>
            </div>
          )}
          {ownerMeldung && (
            <div
              data-testid="fv-owner-meldung"
              style={{ fontSize: 11, marginTop: 8, color: ownerMeldung.startsWith('Fehler') ? '#f87171' : '#22c55e' }}
            >
              {ownerMeldung}
            </div>
          )}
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
          {editModus ? (
            <div style={{ maxWidth: 320, marginBottom: 12 }}>
              <div style={EDIT_LABEL}>Quality Seal (lx_state)</div>
              <select
                data-testid="fv-edit-lx_state"
                value={feldDrafts.lx_state ?? ''}
                disabled={feldSpeichere}
                onChange={(e) => setFeldDrafts(s => ({ ...s, lx_state: e.target.value }))}
                style={EDIT_INPUT}
              >
                <option value="DRAFT">Draft</option>
                <option value="APPROVED">Approved</option>
                <option value="BROKEN">Broken</option>
                <option value="REJECTED">Rejected</option>
              </select>
            </div>
          ) : (
            <div style={{ ...ZEILE, marginBottom: 12 }}>
              <span>Quality Seal ({node.lx_state})</span>
              <span style={{ color: seal.farbe, fontWeight: 700 }}>{seal.icon} {seal.text}</span>
            </div>
          )}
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
          {/* AI-Act-/PII-Status (View): Meta aus ai_act_meta, Spalten aus M1x */}
          <div style={ZEILE}>
            <span>AI Act Risiko-Klasse (Triage)</span>
            <span>{feldWertLesbar(metaText(node.ai_act_meta, 'risk_class'))}</span>
          </div>
          <div style={ZEILE}>
            <span>FRIA-Status (Triage)</span>
            <span>{feldWertLesbar(metaText(node.ai_act_meta, 'fria_status'))}</span>
          </div>
          <div style={ZEILE}>
            <span>AI Risiko (LeanIX)</span>
            <span>{feldWertLesbar(node.lx_ai_risk)}</span>
          </div>
          <div style={ZEILE}>
            <span>PII-Klassifikation</span>
            <span>{node.pii_classification === 'none' ? 'Keine' : feldWertLesbar(node.pii_classification)}</span>
          </div>
          <div style={ZEILE}>
            <span>Personenbezogene Daten verarbeitet</span>
            <span>{node.personal_data_processing || '—'}</span>
          </div>
          {editModus && (
            <div style={{ marginTop: 10, display: 'grid', gridTemplateColumns: 'repeat(2, 1fr)', gap: 10 }}>
              <div>
                <div style={EDIT_LABEL}>AI Act Risiko-Klasse (ai_act_meta)</div>
                <select
                  data-testid="fv-edit-ai_meta_risk_class"
                  value={feldDrafts.ai_meta_risk_class ?? ''}
                  disabled={feldSpeichere}
                  onChange={(e) => setFeldDrafts(s => ({ ...s, ai_meta_risk_class: e.target.value }))}
                  style={EDIT_INPUT}
                >
                  <option value="">— nicht getriagt —</option>
                  <option value="unacceptable">Unacceptable (Art. 5)</option>
                  <option value="high">High</option>
                  <option value="limited">Limited</option>
                  <option value="minimal">Minimal</option>
                </select>
              </div>
              <div>
                <div style={EDIT_LABEL}>FRIA-Status (ai_act_meta)</div>
                <select
                  data-testid="fv-edit-ai_meta_fria_status"
                  value={feldDrafts.ai_meta_fria_status ?? ''}
                  disabled={feldSpeichere}
                  onChange={(e) => setFeldDrafts(s => ({ ...s, ai_meta_fria_status: e.target.value }))}
                  style={EDIT_INPUT}
                >
                  <option value="">— nicht gesetzt —</option>
                  <option value="required">Required</option>
                  <option value="in_progress">In progress</option>
                  <option value="completed">Completed</option>
                  <option value="not_required">Not required</option>
                </select>
              </div>
              <div>
                <div style={EDIT_LABEL}>AI Risiko (LeanIX)</div>
                <select
                  data-testid="fv-edit-lx_ai_risk"
                  value={feldDrafts.lx_ai_risk ?? ''}
                  disabled={feldSpeichere}
                  onChange={(e) => setFeldDrafts(s => ({ ...s, lx_ai_risk: e.target.value }))}
                  style={EDIT_INPUT}
                >
                  <option value="">— nicht gesetzt —</option>
                  <option value="none">Keine</option>
                  <option value="minimal">Minimal</option>
                  <option value="limited">Limited</option>
                  <option value="high">High</option>
                </select>
              </div>
              <div>
                <div style={EDIT_LABEL}>PII-Klassifikation</div>
                <select
                  data-testid="fv-edit-pii_classification"
                  value={feldDrafts.pii_classification ?? 'none'}
                  disabled={feldSpeichere}
                  onChange={(e) => setFeldDrafts(s => ({ ...s, pii_classification: e.target.value }))}
                  style={EDIT_INPUT}
                >
                  <option value="none">Keine</option>
                  <option value="personal">Personenbezogen</option>
                  <option value="special_category">Besondere Kategorie</option>
                </select>
              </div>
              <div style={{ gridColumn: '1 / -1' }}>
                <div style={EDIT_LABEL}>Personenbezogene Daten verarbeitet</div>
                <input
                  data-testid="fv-edit-personal_data_processing"
                  value={feldDrafts.personal_data_processing ?? ''}
                  disabled={feldSpeichere}
                  placeholder="z.B. DSGVO Art. 5, 9 — kurz beschreiben"
                  onChange={(e) => setFeldDrafts(s => ({ ...s, personal_data_processing: e.target.value }))}
                  style={EDIT_INPUT}
                />
              </div>
            </div>
          )}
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
            Änderungshistorie ({detail?.revisions.length ?? 0} Revisionen, letzte 20) — Audit-Trail
            {' '}(Klick auf eine Revision zeigt die geänderten Felder):
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 4, maxHeight: 320, overflowY: 'auto' }}>
            {(detail?.revisions ?? []).map((r) => {
              const typ = revisionTypMeta(r.change_type)
              const offen = !!revisionOffen[r.rev]
              // Audit-Trail patch: Backend liefert Array ODER (Alt-Pfad) den
              // jsonb als JSON-String — beides parsen.
              const patchFelder: EamRevisionPatchFeld[] = (() => {
                try {
                  if (Array.isArray(r.patch)) return r.patch
                  if (typeof r.patch === 'string') return JSON.parse(r.patch) as EamRevisionPatchFeld[]
                } catch { /* Altbestand */ }
                return []
              })()
              // User-Name statt UUID: Auflösung über die geladenen User-Optionen
              // (Workspace-Members ∪ User-Verzeichnis) → Fallback kurze UUID.
              const changedName = r.changed_by
                ? (ownerNamen[r.changed_by]
                  ?? ownerOptionen.find((o) => o.id === r.changed_by)?.name
                  ?? r.changed_by.slice(0, 8))
                : 'System'
              return (
                <div
                  key={r.id}
                  data-testid={`fv-revision-${r.rev}`}
                  style={{
                    background: '#23262c', borderRadius: 6,
                    border: '1px solid #2a2e35', overflow: 'hidden',
                    // Flex-Item im Scroll-Container: NICHT schrumpfen lassen
                    // (sonst stauchen sich die Karten statt zu scrollen).
                    flex: '0 0 auto',
                  }}
                >
                  <button
                    type="button"
                    data-testid={`fv-revision-toggle-${r.rev}`}
                    aria-expanded={offen}
                    onClick={() => setRevisionOffen((s) => ({ ...s, [r.rev]: !s[r.rev] }))}
                    style={{
                      width: '100%', display: 'flex', alignItems: 'center', gap: 8,
                      flexWrap: 'wrap', padding: '6px 10px', cursor: 'pointer',
                      background: 'transparent', border: 'none', textAlign: 'left',
                      fontSize: 12, color: '#e8eaed', fontFamily: 'inherit',
                    }}
                  >
                    <span style={{ color: '#9aa0a6', fontSize: 11 }}>{offen ? '▾' : '▸'}</span>
                    <span style={{ color: '#e8eaed', fontWeight: 700 }}>rev {r.rev}</span>
                    <span style={{
                      fontSize: 11, color: typ.farbe, fontWeight: 700,
                      border: `1px solid ${typ.farbe}`, borderRadius: 4, padding: '1px 7px',
                    }}>{typ.text}</span>
                    <span style={{ fontSize: 11 }}>{changedName}</span>
                    <span style={{ marginLeft: 'auto', fontSize: 11, color: '#9aa0a6' }}>
                      {new Date(r.changed_at).toLocaleDateString('de-DE', { day: '2-digit', month: '2-digit' })}
                    </span>
                  </button>
                  {offen && (
                    <div style={{
                      borderTop: '1px solid #2a2e35', padding: '8px 10px',
                      display: 'flex', flexDirection: 'column', gap: 4,
                    }}>
                      {r.change_type === 'INSERT' && (
                        <div style={{ fontSize: 12, color: '#22c55e' }}>Objekt angelegt.</div>
                      )}
                      {r.change_type === 'DELETE' && (
                        <div style={{ fontSize: 12, color: '#ef4444' }}>Objekt gelöscht (Soft-Delete).</div>
                      )}
                      {patchFelder.map((p, i) => {
                        const sm = sauleMeta(p.saeule ?? '')
                        return (
                          <div
                            key={`${p.feld}-${i}`}
                            data-testid={`fv-revision-feld-${r.rev}-${i}`}
                            style={{
                              fontSize: 12, display: 'flex', alignItems: 'baseline',
                              gap: 8, flexWrap: 'wrap',
                            }}
                          >
                            <span style={{ color: '#9aa0a6', minWidth: 100 }}>
                              {revisionFeldLabel(p.feld)}
                            </span>
                            <span style={{ color: '#ef4444', wordBreak: 'break-all' }}>{p.alt || '—'}</span>
                            <span style={{ color: '#9aa0a6' }}>→</span>
                            <span style={{ color: '#22c55e', wordBreak: 'break-all' }}>{p.neu || '—'}</span>
                            {p.saeule && (
                              <span
                                data-testid={`fv-revision-saeule-${r.rev}-${i}`}
                                style={{
                                  fontSize: 10, color: sm.farbe, fontWeight: 700,
                                  border: `1px solid ${sm.farbe}`, borderRadius: 4,
                                  padding: '0 6px', marginLeft: 'auto',
                                }}
                              >{p.saeule}</span>
                            )}
                          </div>
                        )
                      })}
                      {r.change_type === 'UPDATE' && patchFelder.length === 0 && (
                        <div style={{ fontSize: 12, color: '#6b7280' }}>
                          Keine Feld-Details erfasst{r.patch === null ? ' (Altbestand)' : ''}.
                        </div>
                      )}
                      <div style={{ fontSize: 10.5, color: '#6b7280', marginTop: 2 }}>
                        {new Date(r.changed_at).toLocaleString('de-DE')}
                      </div>
                    </div>
                  )}
                </div>
              )
            })}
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
