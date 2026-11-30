// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

/**
 * Dashboards (Sprint 2.1) — LeanIX-Parität Dashboards.
 *
 * Route: #/dashboards. Unter-Tabs: All Dashboards | Predefined | User-Defined |
 * Shared with Me. Vordefinierte Dashboards (AHD Executive, GEHE Application &
 * Dataflow, CIO FinOps, EU AI Act & GRC, Architecture Board & AI Delivery)
 * als Bento-Grid mit Drag-&-Drop-Widgets: My To-Dos, Quality Seal Breakdown,
 * Lifecycle-Verteilung, Latest Updates, Quick Links.
 *
 * Datenquelle: /api/eam/dashboards (Katalog) + /api/eam/dashboards/{key}/data
 * (datengetrieben aus architecture_nodes — keine Mock-Daten).
 */

import { useCallback, useEffect, useMemo, useRef, useState } from 'react'

import { api, authHeader, type AuthUser } from './api'
import {
  DonutWidget, StackedBarWidget, HeatmapWidget, FunnelWidget, ReportWidget,
  bentoGridStyle, bentoPlacement, useBentoColumns, type BentoSize,
} from './chart-widgets'

// ------------------------------------------------------------------ Typen

interface DashboardMeta {
  id: string
  name: string
  beschreibung: string
  icon: string
  widgets: string[]
}

interface DashboardsKatalog {
  predefined: DashboardMeta[]
  user_defined: DashboardMeta[]
  shared_with_me: DashboardMeta[]
}

interface DashboardKpis {
  total_nodes: number
  seals_approved: number
  with_owner: number
  owner_coverage: number
  avg_completion: number
  /** Phase 1 (t_43a1c491): Apps-Gesamtzahl + Apps ohne AI-Owner. */
  apps?: number
  apps_without_ao?: number
}

interface DashboardData {
  dashboard: DashboardMeta
  workspace_id: string
  kpis: DashboardKpis
  widgets: {
    my_todos: {
      id: string
      name: string
      node_type: string
      lx_state: string
      status: string
      completion_score: number
    }[]
    quality_seal_breakdown: { state: string; count: number }[]
    lifecycle_distribution: {
      klasse: string
      count: number
      states: Record<string, number>
    }[]
    latest_updates: {
      node_id: string
      name: string
      node_type: string
      change_type: string
      changed_at: string
    }[]
    quick_links: { label: string; icon: string; hash: string }[]
    /* EU AI Act & GRC (t_b61098f8) */
    ai_act_risk_heatmap?: { risiko: string; count: number; farbe: string }[]
    ai_act_conformity?: Record<string, number>
    ai_act_fria?: Record<string, number>
    ai_act_artikel?: {
      art5: { geprueft: number; verstoesse: number }
      art6: { geprueft: number; indikatoren: number }
      art50: { geprueft: number; pflichten: number }
      annexiii: { treffer: number }
      apps?: number
      /* Phase 1 (t_43a1c491): globale Triage-Zähler (stats/ai-act-Logik). */
      unclassified?: number
      classified?: number
      total_apps?: number
    }
    ai_act_owner_coverage?: { relevant: number; mit_owner: number; prozent: number }
    /* Phase 1 (t_43a1c491): globaler Triage-Zähler + Owner-Gap-Liste. */
    ai_act_triage?: {
      total_apps: number
      classified: number
      unclassified: number
      ai_owner_count: number
      ai_owner_missing: number
      risk_distribution: Record<string, number>
    }
    ai_act_owner_gaps?: {
      node_id: string
      workspace_id: string
      name: string
      risk_class: string
      has_it_owner: boolean
    }[]
  }
}

// ------------------------------------------------------------------ Farben

const SEAL_FARBE: Record<string, string> = {
  APPROVED: '#22c55e',
  DRAFT: '#3b82f6',
  REJECTED: '#ef4444',
  BROKEN: '#f59e0b',
}

const SEAL_ICON: Record<string, string> = {
  APPROVED: '✅',
  DRAFT: '📝',
  REJECTED: '❌',
  BROKEN: '🔧',
}

/* LIFECYCLE_FARBE/KLASSE_TITEL entfallen in Phase 2: die Lifecycle-Verteilung
   rendert jetzt als ECharts-StackedBar (Farb-Palette aus chart-widgets). */

// ------------------------------------------------------------------ Dashboard → Inventory Deep-Links (t_b64a9b23)

/**
 * Query-String an `#/inventory` anhängen (Kontext-Links + CTA-Buttons).
 * Ein leeres Query liefert exakt `#/inventory` — kein trailing `?`.
 */
function onHashInventory(query?: string): string {
  return query ? `#/inventory?${query}` : '#/inventory'
}

/** Actionable-Empty-State-CTA (klickbarer Button statt „Keine Daten“, Konzept §11). */
function EmptyStateCta({ hash, testid, kind }: {
  hash: string
  testid: string
  kind: React.ReactNode
}) {
  return (
    <div style={{ fontSize: 12, color: '#6b7280', display: 'flex', flexDirection: 'column', gap: 8, alignItems: 'flex-start' }}>
      <a
        href={hash}
        data-testid={testid}
        style={{
          fontSize: 12, color: '#e8eaed', background: '#23262c',
          border: '1px solid #3d5175', borderRadius: 6,
          padding: '6px 10px', textDecoration: 'none', cursor: 'pointer',
          display: 'inline-flex', alignItems: 'center', gap: 6,
          transition: 'border-color 0.1s',
        }}
        onMouseEnter={(e) => { e.currentTarget.style.borderColor = '#4c8bf5' }}
        onMouseLeave={(e) => { e.currentTarget.style.borderColor = '#3d5175' }}
      >
        {kind}
      </a>
    </div>
  )
}

/* „346 Apps ungeprüft (Grauzone)“ — dominanter oranger Balken (Konzept §5.1). */
const GRAUZONE_STYLE: React.CSSProperties = {
  height: 10, background: '#23262c', borderRadius: 3, overflow: 'hidden',
}
const GRAUZONE_BALKEN: React.CSSProperties = {
  height: '100%', background: '#f59e0b', borderRadius: 3, opacity: 0.85,
}

/** Widget-Reihenfolge + Titel + Bento-Größe (Phase 2, Konzept §Phase 2.3). */
const WIDGET_META: Record<string, { titel: string; icon: string; size: BentoSize }> = {
  'my-todos': { titel: 'My To-Dos', icon: '✅', size: 'S' },
  'quality-seal-breakdown': { titel: 'Quality Seal Breakdown', icon: '🔒', size: 'S' },
  'lifecycle-distribution': { titel: 'Lifecycle-Verteilung', icon: '🔄', size: 'S' },
  'latest-updates': { titel: 'Latest Updates', icon: '🕘', size: 'M' },
  'quick-links': { titel: 'Quick Links', icon: '🔗', size: 'XS' },
  /* EU AI Act & GRC (t_b61098f8) */
  'ai-act-risk-heatmap': { titel: 'Risiko-Heatmap', icon: '🛡️', size: 'S' },
  'ai-act-conformity': { titel: 'Conformity-Status', icon: '✅', size: 'XS' },
  'ai-act-fria': { titel: 'FRIA-Coverage', icon: '⚖️', size: 'XS' },
  'ai-act-artikel': { titel: 'Art 5 / 6 / 50 & Annex III', icon: '📜', size: 'M' },
  'ai-act-owner-coverage': { titel: 'Owner-Coverage (AI-Act-relevant)', icon: '👤', size: 'XS' },
  /* Dashboard Phase 1 (t_43a1c491): Triage-Funnel + Pyramide + Owner-Gap. */
  'ai-act-triage-funnel': { titel: 'AI System Discovery & Triage', icon: '🧪', size: 'S' },
  'ai-act-risk-pyramid': { titel: 'EU AI Act Risiko-Pyramide', icon: '🔺', size: 'S' },
  'ai-act-owner-gap': { titel: 'AI Ownership Gap', icon: '🤖', size: 'L' },
  /* Dashboard Phase 2: Report-als-Widget-Brücke (eam_reports.py, 28+ Reports). */
  'report-app-portfolio-time': { titel: 'Portfolio (TIME Bubble)', icon: '🫧', size: 'M' },
  'report-bc-map': { titel: 'Business Capability Map', icon: '🗺️', size: 'M' },
  'report-app-landscape': { titel: 'Application Landscape', icon: '🗺️', size: 'L' },
}

/** LeanIX-Parität: Typ-Icon (23 kanonische Typen). */
function typIcon(type: string): string {
  const map: Record<string, string> = {
    RunEnvironment: '🖥️', Objective: '🎯', Application: '🟦', ITComponent: '🧩',
    Interface: '🟧', BusinessCapability: '💼', Process: '⚙️', TechnicalStack: '📚',
    Provider: '🏢', DataObject: '🗄️', ITArchitecture: '🏛️', UserGroup: '👥',
    Project: '📋', idee: '💡', konzept: '📐', design: '🎨', prozess: '⚙️',
    entscheidungstabelle: '📊', datenmodell: '🗂️', modul: '🧱', code: '💻',
    test: '🧪', attribut: '🏷️',
  }
  return map[type] ?? '📦'
}

// ------------------------------------------------------------------ Styles

const WIDGET_CARD: React.CSSProperties = {
  background: '#1e2128',
  border: '1px solid #2a2e35',
  borderRadius: 10,
  padding: '14px 16px',
  overflow: 'hidden',
  display: 'flex',
  flexDirection: 'column',
}

const TAB_AKTIV: React.CSSProperties = {
  background: '#23262c',
  color: '#4c8bf5',
  border: '1px solid #3d5175',
  borderBottom: '2px solid #4c8bf5',
}

const TAB_INAKTIV: React.CSSProperties = {
  background: 'transparent',
  color: '#9aa0a6',
  border: '1px solid transparent',
  borderBottom: '2px solid transparent',
}

// ------------------------------------------------------------------ Drag & Drop DnD-Helper

/** Widget-Reihenfolge per HTML5-Drag&Drop ändern (Quell-/Ziel-Kindex). */
function moveWidget(list: string[], from: number, to: number): string[] {
  const next = [...list]
  const [item] = next.splice(from, 1)
  next.splice(to, 0, item)
  return next
}

// ------------------------------------------------------------------ Layout-Persistenz (t_78290a91)

/** Gespeichertes Layout: Widget-Reihenfolge + optionale Span-Groessen (Phase 2). */
interface DashboardLayout {
  widgetReihenfolge: string[]
  spanGroessen?: Record<string, number>
}

/** localStorage-Key pro Workspace + Dashboard (F5/Tab-übergreifend im Browser). */
function layoutLSKey(workspaceId: string, key: string): string {
  return `dash-layout-${workspaceId}-${key}`
}

/**
 * Layout aus localStorage laden. Liefert eine gegen die aktuellen Widgets
 * validierte Reihenfolge (unbekannte IDs raus, deduped, fehlende ans Ende)
 * oder null — dann gilt die Default-Reihenfolge des Dashboards.
 */
function layoutAusLS(
  workspaceId: string,
  key: string,
  verfuegbar: string[],
): string[] | null {
  try {
    const raw = localStorage.getItem(layoutLSKey(workspaceId, key))
    if (!raw) return null
    const l = JSON.parse(raw) as DashboardLayout
    if (!Array.isArray(l?.widgetReihenfolge)) return null
    const bekannt = new Set<string>(verfuegbar)
    const gefiltert = [...new Set(l.widgetReihenfolge.filter(
      w => typeof w === 'string' && bekannt.has(w),
    ))]
    // Keine einzige gueltige Widget-ID uebrig (Katalog geaendert) → Default
    if (gefiltert.length === 0) return null
    // Neue Widgets (noch nie gezogen) ans Ende haengen
    const rest = verfuegbar.filter(w => !gefiltert.includes(w))
    return [...gefiltert, ...rest]
  } catch {
    return null  // kaputtes JSON → Default-Reihenfolge
  }
}

/** Layout in localStorage schreiben (Quota/Privacy-Mode still vertragen). */
function layoutZuLS(
  workspaceId: string,
  key: string,
  reihenfolge: string[],
  spanGroessen?: Record<string, number>,
): void {
  try {
    const l: DashboardLayout = { widgetReihenfolge: reihenfolge }
    if (spanGroessen && Object.keys(spanGroessen).length > 0) {
      l.spanGroessen = spanGroessen
    }
    localStorage.setItem(layoutLSKey(workspaceId, key), JSON.stringify(l))
  } catch {
    // localStorage nicht verfuegbar — Layout bleibt Session-only
  }
}

/** Span-Groessen aus WIDGET_META ableiten (self-contained JSON, Phase-2-Basis).
 * Basis = colSpan der Bento-Größe (XS=3 … XL=12) — kompatibel mit dem
 * Phase-1-Format (Integer-Map), nur jetzt auf dem 12er-Raster. */
function spanMap(reihenfolge: string[]): Record<string, number> {
  const out: Record<string, number> = {}
  for (const w of reihenfolge) {
    out[w] = { XS: 3, S: 4, M: 6, L: 8, XL: 12 }[WIDGET_META[w]?.size ?? 'S']
  }
  return out
}

/** Backend-Persistenz-Zustand pro Workspace+Dashboard (Doppel-Drop-Dedupe). */
const layoutBackendLetzte = new Map<string, string>()

/**
 * Backend-Write (best-effort, t_78290a91): PUT /dashboards/{key}/layout —
 * Migration 0014, RLS bindet an User+Workspace. Fehler landen NICHT im
 * Fehlerbanner (localStorage ist der maßgebliche Sofort-Fix); das Backend
 * macht die geräte-/teamübergreifende Persistenz (Phase 1 optional).
 */
async function persistiereLayoutBackend(
  workspaceId: string,
  key: string,
  reihenfolge: string[],
  spanGroessen?: Record<string, number>,
): Promise<void> {
  const sig = JSON.stringify({ reihenfolge, spanGroessen: spanGroessen ?? {} })
  const sigKey = layoutLSKey(workspaceId, key)
  if (layoutBackendLetzte.get(sigKey) === sig) return  // Doppel-Drop: skip
  layoutBackendLetzte.set(sigKey, sig)
  try {
    await fetch(`/api/eam/dashboards/${encodeURIComponent(key)}/layout?workspace_id=${encodeURIComponent(workspaceId)}`, {
      headers: { 'Content-Type': 'application/json', ...authHeader() },
      method: 'PUT',
      body: JSON.stringify({ widgetReihenfolge: reihenfolge, spanGroessen: spanGroessen ?? {} }),
    })
  } catch {
    // Netzwerk-/Deploy-Lücke: egal — localStorage bleibt Quelle der Wahrheit (Phase 1)
  }
}

// ------------------------------------------------------------------ Widgets

function WidgetRahmen({ titel, icon, testid, kindex, onDragStartWidget, onDropWidget, dragOver, onDragOverWidget, onDragLeaveWidget, kind, bentoColumns }: {
  titel: string
  icon: string
  testid: string
  kindex: number
  onDragStartWidget: (i: number) => void
  onDropWidget: (i: number) => void
  dragOver: number | null
  onDragOverWidget: (e: React.DragEvent, i: number) => void
  onDragLeaveWidget: () => void
  /** Phase 2: aktuelle Breakpoint-Spaltenzahl (12/8/6/1) für das Placement. */
  bentoColumns: number
  kind: React.ReactNode
}) {
  return (
    <div
      data-testid={testid}
      draggable
      onDragStart={() => onDragStartWidget(kindex)}
      onDragOver={(e) => onDragOverWidget(e, kindex)}
      onDragLeave={onDragLeaveWidget}
      onDrop={(e) => { e.preventDefault(); onDropWidget(kindex) }}
      style={{
        ...WIDGET_CARD,
        ...bentoPlacement(
          WIDGET_META[testid.replace('widget-', '')]?.size ?? 'S',
          bentoColumns,
        ),
        outline: dragOver === kindex ? '2px dashed #4c8bf5' : 'none',
        cursor: 'grab',
      }}
    >
      <div style={{
        fontSize: 12, fontWeight: 700, color: '#9aa0a6',
        textTransform: 'uppercase', letterSpacing: '0.05em',
        marginBottom: 10, display: 'flex', alignItems: 'center', gap: 6,
      }}>
        <span>{icon}</span>
        <span>{titel}</span>
        <span title="Ziehen zum Umsortieren" style={{ marginLeft: 'auto', color: '#6b7280', cursor: 'grab' }}>⠿</span>
      </div>
      {kind}
    </div>
  )
}

// ------------------------------------------------------------------ Widget-Inhalte

function MyTodosWidget({ items, onOeffnen, appsOhneAiOwner }: {
  items: DashboardData['widgets']['my_todos']
  onOeffnen: (link: string) => void
  /** Phase 1 (t_43a1c491): echte Zahl statt hardcodierter 346. */
  appsOhneAiOwner?: number
}) {
  if (items.length === 0) {
    return (
      <div style={{ display: 'flex', flexDirection: 'column', gap: 6, alignItems: 'flex-start' }}>
        <div style={{ fontSize: 12, color: '#6b7280' }}>Keine offenen To-Dos 🎉</div>
        <EmptyStateCta
          hash={onHashInventory('type=Application&missing_owner=ao')}
          testid="dashboard-todo-cta-unassigned"
          kind={<>🔍 Unassigned Apps prüfen ({appsOhneAiOwner ?? 346} ohne AI-Owner)</>}
        />
      </div>
    )
  }
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 4, overflow: 'hidden' }}>
      {items.slice(0, 6).map((t) => (
        <div
          key={t.id}
          onClick={() => onOeffnen(onHashInventory(`seal=${t.lx_state?.toUpperCase() ?? 'BROKEN'}`))}
          data-testid={`dashboard-todo-${t.id}`}
          style={{
            display: 'flex', alignItems: 'center', gap: 8, fontSize: 12,
            padding: '5px 8px', borderRadius: 6, cursor: 'pointer',
            background: '#23262c',
          }}
        >
          <span>{typIcon(t.node_type)}</span>
          <span style={{ flex: 1, color: '#e8eaed', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
            {t.name}
          </span>
          <span
            style={{
              fontSize: 10, color: SEAL_FARBE[t.lx_state?.toUpperCase()] ?? '#9aa0a6',
              border: `1px solid ${SEAL_FARBE[t.lx_state?.toUpperCase()] ?? '#9aa0a6'}`,
              borderRadius: 4, padding: '1px 5px', whiteSpace: 'nowrap',
            }}
          >
            {SEAL_ICON[t.lx_state?.toUpperCase()] ?? '❓'} {t.lx_state}
          </span>
        </div>
      ))}
    </div>
  )
}

function SealBreakdownWidget({ rows, total }: {
  rows: DashboardData['widgets']['quality_seal_breakdown']
  total: number
}) {
  if (rows.length === 0) return <div style={{ fontSize: 12, color: '#6b7280' }}>Keine Daten</div>
  /* Phase 2: Nested Donut statt CSS-Balken (Konzept §Phase 2.1). */
  return (
    <DonutWidget
      titel="Fact Sheets"
      testid="seal-breakdown-chart"
      data={rows.map(r => ({
        name: `${SEAL_ICON[r.state?.toUpperCase()] ?? '❓'} ${r.state}`,
        value: r.count,
        farbe: SEAL_FARBE[r.state?.toUpperCase()] ?? '#9aa0a6',
      }))}
      gesamt={total}
    />
  )
}

function LifecycleWidget({ rows }: {
  rows: DashboardData['widgets']['lifecycle_distribution']
}) {
  if (rows.length === 0) return <div style={{ fontSize: 12, color: '#6b7280' }}>Keine Daten</div>
  /* Phase 2: 100% Stacked Horizontal Bar statt CSS-Balken (Konzept §Phase 2.1). */
  return (
    <StackedBarWidget
      titel="Lifecycle"
      testid="lifecycle-chart"
      data={rows.map(k => ({ kategorie: `Klasse ${k.klasse}`, werte: k.states }))}
    />
  )
}

function LatestUpdatesWidget({ rows, onOeffnen }: {
  rows: DashboardData['widgets']['latest_updates']
  onOeffnen: (id: string) => void
}) {
  if (rows.length === 0) {
    return <div style={{ fontSize: 12, color: '#6b7280' }}>Keine Änderungen erfasst</div>
  }
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 4, maxHeight: 220, overflowY: 'auto' }}>
      {rows.map((u, i) => (
        <div
          key={`${u.node_id}-${i}`}
          data-testid={`dashboard-update-${u.node_id}`}
          onClick={() => onOeffnen(u.node_id)}
          style={{
            display: 'flex', alignItems: 'center', gap: 8, fontSize: 12,
            padding: '5px 8px', borderRadius: 6, cursor: 'pointer',
            background: '#23262c',
          }}
        >
          <span>{typIcon(u.node_type)}</span>
          <span style={{ flex: 1, color: '#e8eaed', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
            {u.name}
          </span>
          <span style={{ color: '#6b7280', fontSize: 11, whiteSpace: 'nowrap' }}>
            {u.change_type}
          </span>
          <span style={{ color: '#6b7280', fontSize: 10, whiteSpace: 'nowrap' }}>
            {new Date(u.changed_at).toLocaleString('de-DE', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' })}
          </span>
        </div>
      ))}
    </div>
  )
}

function QuickLinksWidget({ links }: { links: DashboardData['widgets']['quick_links'] }) {
  return (
    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
      {links.map((l) => (
        <a
          key={l.label}
          href={l.hash}
          data-testid={`dashboard-quick-${l.hash.replace(/[^a-z]/g, '')}`}
          style={{
            display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 12,
            color: '#e8eaed', background: '#23262c', border: '1px solid #2a2e35',
            borderRadius: 6, padding: '5px 10px', textDecoration: 'none',
          }}
        >
          <span>{l.icon}</span>
          <span>{l.label}</span>
        </a>
      ))}
    </div>
  )
}

// ------------------------------------------------------------------ EU AI Act Widgets (t_b61098f8)

const STATUS_FARBE_AI: Record<string, string> = {
  'not-started': '#ef4444',
  'in-progress': '#f59e0b',
  'completed': '#22c55e',
  'not-applicable': '#6b7280',
  'required': '#f59e0b',
  'not-required': '#22c55e',
  'unclear': '#a855f7',
}

function RisikoHeatmapWidget({ rows }: {
  rows: NonNullable<DashboardData['widgets']['ai_act_risk_heatmap']>
}) {
  const gesamt = rows.reduce((s, r) => s + r.count, 0)
  if (gesamt === 0) {
    return (
      <div style={{ fontSize: 12, color: '#6b7280', display: 'flex', flexDirection: 'column', gap: 6, alignItems: 'flex-start' }}>
        <div>Keine Risiko-Klassifizierungen — Grauzone unklar</div>
        <EmptyStateCta
          hash={onHashInventory('type=Application&missing_owner=ao')}
          testid="dashboard-aiact-heatmap-cta-triage"
          kind={<>📋 TIME-Assessment Survey an Business Owner senden</>}
        />
      </div>
    )
  }
  /* Phase 2: ECharts Heatmap (Risiko × Anzahl) statt CSS-Balken (§Phase 2.1).
     1-Spalten-Matrix: y = Risiko-Klassen, Zellwert = Anzahl, Farbe pro
     Klasse via visueller Skala; Klassen-Farben kommen aus dem Backend. */
  const farbSkala = rows.map(r => r.farbe)
  return (
    <div data-testid="aiact-risk-heatmap">
      <HeatmapWidget
        titel="Risiko"
        xLabels={['Anwendungen']}
        yLabels={rows.map(r => r.risiko)}
        zellen={rows.map((r, y) => ({ x: 0, y, value: r.count }))}
        farbSkala={farbSkala.length > 1 ? farbSkala : undefined}
      />
    </div>
  )
}

function StatusVerteiltWidget({ data, testid, unclassifizierteApps }: {
  data: Record<string, number>
  testid: string
  /** Phase 1 (t_43a1c491): echte Apps-Zahl für den Triage-CTA (vom Backend). */
  unclassifizierteApps?: number
}) {
  const eintraege = Object.entries(data)
  if (eintraege.length === 0) {
    return (
      <div style={{ fontSize: 12, color: '#6b7280', display: 'flex', flexDirection: 'column', gap: 6, alignItems: 'flex-start' }}>
        <div>Keine Daten</div>
        <EmptyStateCta
          hash={onHashInventory('type=Application')}
          testid={`dashboard-${testid}-cta-triage`}
          kind={<>✨ KI-Auto-Triage für {unclassifizierteApps ?? 346} Apps starten</>}
        />
      </div>
    )
  }
  /* Phase 2: Donut-Chart (Status-Verteilung) statt CSS-Balken (§Phase 2.1).
     Klick-CTA bleibt beim Empty-State oben erhalten. */
  return (
    <div data-testid={testid}>
      <DonutWidget
        titel={testid === 'aiact-fria' ? 'FRIA' : 'Status'}
        data={eintraege.sort((a, b) => b[1] - a[1]).map(([state, count]) => ({
          name: state,
          value: count,
          farbe: STATUS_FARBE_AI[state] ?? '#9aa0a6',
        }))}
      />
    </div>
  )
}

function AiActArtikelWidget({ data }: {
  data: NonNullable<DashboardData['widgets']['ai_act_artikel']>
}) {
  /* Phase 1 (t_43a1c491): Globale Triage-Zähler, wenn das Backend sie liefert —
     „0 yes" wird zur „346 Apps ungeprüft"-Aussage mit KI-Triage-CTA. */
  const globalApps = data.total_apps ?? 0
  const unclassified = data.unclassified ?? 0
  const zeigeGrauzone = globalApps > 0 && unclassified > 0
  const reihen: [string, string, number, string][] = [
    ['Art. 5 — Verbotene Praktiken',
      zeigeGrauzone
        ? `${unclassified} Apps ungeprüft`
        : `${data.art5.verstoesse}${data.art5.geprueft ? `/${data.art5.geprueft}` : ''} yes`,
      zeigeGrauzone ? unclassified : data.art5.verstoesse, '#ef4444'],
    ['Art. 6 — High-Risk-Kriterien',
      zeigeGrauzone
        ? `${unclassified} Apps ungeprüft`
        : `${data.art6.indikatoren}${data.art6.geprueft ? `/${data.art6.geprueft}` : ''} yes`,
      zeigeGrauzone ? unclassified : data.art6.indikatoren, '#f59e0b'],
    ['Art. 50 — Transparenz-Pflichten',
      zeigeGrauzone
        ? `${unclassified} Apps ungeprüft`
        : `${data.art50.pflichten}${data.art50.geprueft ? `/${data.art50.geprueft}` : ''} yes`,
      zeigeGrauzone ? unclassified : data.art50.pflichten, '#3b82f6'],
    ['Annex III Kategorien',
      zeigeGrauzone ? `${unclassified} Apps ungeprüft` : `${data.annexiii.treffer} applicable`,
      zeigeGrauzone ? unclassified : data.annexiii.treffer, '#a855f7'],
  ]
  return (
    <div data-testid="aiact-artikel" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
      {zeigeGrauzone && (
        <a
          href={onHashInventory('type=Application&missing_owner=ao')}
          data-testid="aiact-artikel-cta-triage"
          style={{
            fontSize: 12, color: '#e8eaed', background: '#23262c',
            border: '1px solid #3d5175', borderRadius: 6,
            padding: '6px 10px', textDecoration: 'none', cursor: 'pointer',
            display: 'inline-flex', alignItems: 'center', gap: 6, alignSelf: 'flex-start',
          }}
        >
          ✨ KI-Auto-Triage für {unclassified} Apps starten
        </a>
      )}
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10 }}>
        {reihen.map(([titel, wert, count, farbe]) => (
          <div key={titel} style={{
            background: '#23262c', borderRadius: 8, padding: '10px 12px',
            border: '1px solid #2a2e35',
          }}>
            <div style={{ fontSize: 11, color: '#9aa0a6', marginBottom: 4 }}>{titel}</div>
            <div style={{ fontSize: 18, fontWeight: 700, color: count > 0 ? farbe : '#6b7280' }}>
              {wert}
            </div>
          </div>
        ))}
      </div>
      {/* Konzept §5.1: „346 Apps ungeprüft (Grauzone)“ als dominanter oranger
          Balken — nicht als „0“. Klick → gefiltertes Inventory. Zahl global
          (stats/ai-act), wenn geliefert; sonst per-Workspace-Fallback. */}
      <a
        href={onHashInventory('type=Application&missing_owner=ao')}
        data-testid="aiact-artikel-grauzone"
        title="Klick: ungeprüfte Applications im Inventory öffnen"
        style={{ display: 'block', textDecoration: 'none' }}
      >
        <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 12, marginBottom: 3 }}>
          <span style={{ color: '#f59e0b', fontWeight: 700 }}>⚪ Unclassified (Grauzone)</span>
          <span style={{ color: '#9aa0a6' }}>
            {zeigtGrauzoneZahl(data)}
          </span>
        </div>
        <div style={GRAUZONE_STYLE}>
          <div style={{ ...GRAUZONE_BALKEN, width: '100%' }} />
        </div>
      </a>
    </div>
  )
}

/** Zahl für den Grauzonen-Balken: global (Phase 1) oder per-Workspace-Fallback. */
function zeigtGrauzoneZahl(data: NonNullable<DashboardData['widgets']['ai_act_artikel']>): string {
  if (data.unclassified != null) return String(data.unclassified)
  return String(data.apps ?? 0)
}

function OwnerCoverageWidget({ data }: {
  data: NonNullable<DashboardData['widgets']['ai_act_owner_coverage']>
}) {
  if (data.relevant === 0) {
    return (
      <div style={{ fontSize: 12, color: '#6b7280', display: 'flex', flexDirection: 'column', gap: 6, alignItems: 'flex-start' }}>
        <div>Keine AI-Act-relevanten Knoten — Risiko/Status noch nicht gesetzt</div>
        <EmptyStateCta
          hash={onHashInventory('type=Application&edit_mode=inline')}
          testid="dashboard-aiact-coverage-cta-klassifizierung"
          kind={<>➕ Risiko-Klassifizierung öffnen</>}
        />
      </div>
    )
  }
  return (
    <div data-testid="aiact-owner-coverage" style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
      <div style={{ fontSize: 22, fontWeight: 700, color: '#a855f7' }}>
        {data.prozent}%
      </div>
      <div style={{ fontSize: 12, color: '#9aa0a6' }}>
        {data.mit_owner} von {data.relevant} AI-Act-relevanten Fact Sheets mit Owner
      </div>
      <div style={{ height: 6, background: '#23262c', borderRadius: 3, overflow: 'hidden' }}>
        <div style={{
          width: `${Math.min(100, Math.round(data.prozent))}%`, height: '100%',
          background: '#a855f7', borderRadius: 3,
        }} />
      </div>
    </div>
  )
}

// ------------------------------------------------------ Dashboard Phase 1 (t_43a1c491)

/** Risiko-Klasse → Farbe (Konzept-Vokabular aus stats/ai-act). */
const PHASE1_RISIKO_FARBE: Record<string, string> = {
  unacceptable: '#ef4444',
  high: '#f59e0b',
  limited: '#3b82f6',
  minimal: '#22c55e',
  unclassified: '#f59e0b',
}
/** Risiko-Klasse → Klartext-Label. */
const PHASE1_RISIKO_LABEL: Record<string, string> = {
  unacceptable: '🔴 Verboten (Art. 5)',
  high: '🟠 High-Risk (Art. 6 / Annex III)',
  limited: '🔵 Transparenzpflicht (Art. 50)',
  minimal: '🟢 Minimal Risk',
  unclassified: '⚪ Unclassified (Grauzone)',
}

/**
 * Triage-Funnel (Konzept §5.1): ECharts Funnel — Gesamt / ungeprüft / geprüft,
 * mit dem KI-Auto-Triage-CTA. Phase 2: Funnel-Chart statt CSS-Balken.
 */
function TriageFunnelWidget({ data }: {
  data: NonNullable<DashboardData['widgets']['ai_act_triage']>
}) {
  if (data.total_apps === 0) {
    return <div style={{ fontSize: 12, color: '#6b7280' }}>Keine Applications im System</div>
  }
  const geprueft = data.classified
  const ungeprueft = data.unclassified
  return (
    <div data-testid="aiact-triage-funnel" style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
      <FunnelWidget
        titel="Triage"
        testid="aiact-triage-funnel-chart"
        stufen={[
          { name: `Gesamt-Apps`, value: data.total_apps, farbe: '#4c8bf5' },
          { name: `Ungeprüft — Grauzone`, value: ungeprueft, farbe: '#f59e0b' },
          { name: `KI-Relevanz geprüft`, value: geprueft, farbe: '#22c55e' },
        ]}
      />
      <a
        href={onHashInventory('type=Application&missing_owner=ao')}
        data-testid="aiact-funnel-cta-triage"
        style={{
          fontSize: 12, color: '#e8eaed', background: '#23262c',
          border: '1px solid #3d5175', borderRadius: 6,
          padding: '6px 10px', textDecoration: 'none', cursor: 'pointer',
          display: 'inline-flex', alignItems: 'center', gap: 6, alignSelf: 'flex-start',
        }}
      >
        ✨ KI-Auto-Triage für {ungeprueft} Apps starten
      </a>
    </div>
  )
}

/**
 * Risiko-Pyramide (Konzept §5.1): ECharts Funnel im Pyramiden-Modus
 * (sortierModus='none' — fixe Rangfolge unacceptable → unclassified).
 * Unclassified bleibt eigenes (dominantes) Segment — NICHT „0 High-Risk".
 */
function RisikoPyramideWidget({ data }: {
  data: NonNullable<DashboardData['widgets']['ai_act_triage']>
}) {
  if (data.total_apps === 0) {
    return <div style={{ fontSize: 12, color: '#6b7280' }}>Keine Applications im System</div>
  }
  const reihenfolge: string[] = ['unacceptable', 'high', 'limited', 'minimal', 'unclassified']
  const stufen = reihenfolge.map(k => ({ k, count: data.risk_distribution[k] ?? 0 }))
    .filter(r => r.count > 0 || r.k === 'unclassified' || r.k === 'high')
    .map(r => ({
      name: PHASE1_RISIKO_LABEL[r.k] ?? r.k,
      value: r.count,
      farbe: PHASE1_RISIKO_FARBE[r.k] ?? '#9aa0a6',
    }))
  return (
    <div data-testid="aiact-risk-pyramid">
      <FunnelWidget
        titel="Risiko-Pyramide"
        testid="aiact-risk-pyramid-chart"
        sortierModus="none"
        stufen={stufen}
      />
      <a
        href={onHashInventory('type=Application&missing_owner=ao')}
        data-testid="aiact-pyramide-cta-inventory"
        style={{
          fontSize: 12, color: '#e8eaed', background: '#23262c',
          border: '1px solid #3d5175', borderRadius: 6,
          padding: '6px 10px', textDecoration: 'none', cursor: 'pointer',
          display: 'inline-flex', alignItems: 'center', gap: 6,
          marginTop: 6,
        }}
      >
        🔍 Gefiltertes Inventory öffnen
      </a>
    </div>
  )
}

/**
 * Owner-Gap (Konzept §5.1): Gauge „X / Y (Z%)" + Top-50-Apps ohne AI-Owner
 * mit Inline-Buttons [👤 Übernehmen] / [🔄 IT-Owner = AI-Owner setzen].
 * Buttons = echte Write-Pfade (POST /api/eam/nodes/{id}/owners, AI_OWNER).
 * 409 (Owner bereits vergeben) wird als „schon erledigt" behandelt.
 */
function OwnerGapWidget({ data, triage, currentUser }: {
  data: NonNullable<DashboardData['widgets']['ai_act_owner_gaps']>
  triage?: DashboardData['widgets']['ai_act_triage']
  currentUser: AuthUser | null
}) {
  // Lokaler Zuweisungs-Status (pro node_id: 'me' | 'it' | 'error:msg') —
  // Server-Mutation läuft über api.eamNodeOwnerSetzen (POST /owners).
  const [zuweisung, setZuweisung] = useState<Record<string, string>>({})
  const [fehler, setFehler] = useState('')

  async function weiseZu(nodeId: string, workspaceId: string, ownerUserId: string, modus: string) {
    setFehler('')
    try {
      await api.eamNodeOwnerSetzen(nodeId, workspaceId, ownerUserId, 'AI_OWNER')
      setZuweisung(prev => ({ ...prev, [nodeId]: modus }))
    } catch (e) {
      const msg = e instanceof Error ? e.message : String(e)
      if (msg.startsWith('409')) {
        // Owner für AI_OWNER bereits vergeben → als Erfolg werten.
        setZuweisung(prev => ({ ...prev, [nodeId]: 'schon' }))
      } else {
        setFehler(msg)
      }
    }
  }

  if (data.length === 0) {
    return (
      <div data-testid="aiact-owner-gap" style={{ fontSize: 12, color: '#6b7280' }}>
        🎉 Alle Applications haben einen AI-Owner
      </div>
    )
  }
  const prozent = triage && triage.total_apps > 0
    ? Math.round((triage.ai_owner_count / triage.total_apps) * 1000) / 10
    : null
  return (
    <div data-testid="aiact-owner-gap" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
      {/* Gauge: 8 / 354 (2.3%) */}
      {triage && (
        <div style={{ display: 'flex', alignItems: 'baseline', gap: 10 }}>
          <div style={{ fontSize: 22, fontWeight: 700, color: '#a855f7' }}>{prozent}%</div>
          <div style={{ fontSize: 12, color: '#9aa0a6' }}>
            {triage.ai_owner_count} / {triage.total_apps} Apps mit AI-Owner —
            {' '}{triage.ai_owner_missing} offen
          </div>
          <div style={{ flex: 1, height: 6, background: '#23262c', borderRadius: 3, overflow: 'hidden' }}>
            <div style={{
              width: `${Math.min(100, prozent ?? 0)}%`, height: '100%',
              background: '#a855f7', borderRadius: 3,
            }} />
          </div>
        </div>
      )}
      <a
        href={onHashInventory('type=Application&missing_owner=ao')}
        data-testid="aiact-owner-gap-cta-inventory"
        title="Gefiltertes Inventory: Applications ohne AI-Owner"
        style={{
          fontSize: 12, color: '#e8eaed', background: '#23262c',
          border: '1px solid #3d5175', borderRadius: 6,
          padding: '6px 10px', textDecoration: 'none', cursor: 'pointer',
          display: 'inline-flex', alignItems: 'center', gap: 6, alignSelf: 'flex-start',
        }}
      >
        🔍 Alle {triage?.ai_owner_missing ?? data.length} Apps ohne AI-Owner im Inventory prüfen
      </a>
      {fehler && (
        <div style={{ fontSize: 11, color: '#ef4444', background: '#3a1a1a', borderRadius: 6, padding: '4px 8px' }}>
          {fehler}
        </div>
      )}
      {/* Top-50-Liste */}
      <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
        {data.slice(0, 50).map((g) => (
          <div key={g.node_id}
            data-testid={`aiact-owner-gap-row-${g.node_id}`}
            style={{
              display: 'flex', alignItems: 'center', gap: 8, fontSize: 12,
              background: '#1c1e23', borderRadius: 6, padding: '6px 10px',
              border: '1px solid #2a2e35',
            }}>
            <a href={onHashInventory()}
              title="Full View öffnen"
              style={{ color: '#e8eaed', textDecoration: 'none', fontWeight: 600, flex: 1 }}>
              {g.name}
            </a>
            <span style={{
              fontSize: 10, color: '#9aa0a6', border: '1px solid #2a2e35',
              borderRadius: 4, padding: '1px 6px',
            }}>
              {g.risk_class}
            </span>
            {zuweisung[g.node_id] ? (
              <span style={{ fontSize: 11, color: '#22c55e' }}>
                {zuweisung[g.node_id] === 'me' ? '👤 AI-Owner: ich' :
                 zuweisung[g.node_id] === 'it' ? '🔄 AI-Owner: IT-Owner übernommen' :
                 zuweisung[g.node_id] === 'schon' ? 'ℹ️ AI-Owner bereits vergeben' : zuweisung[g.node_id]}
              </span>
            ) : (
              <>
                {currentUser && (
                  <button
                    type="button"
                    data-testid={`aiact-owner-gap-uebernehmen-${g.node_id}`}
                    onClick={() => void weiseZu(g.node_id, g.workspace_id, currentUser.id, 'me')}
                    style={{
                      fontSize: 11, padding: '2px 8px', borderRadius: 5, cursor: 'pointer',
                      background: '#23262c', color: '#e8eaed', border: '1px solid #3d5175',
                    }}
                  >
                    👤 Übernehmen
                  </button>
                )}
                {g.has_it_owner && (
                  <button
                    type="button"
                    data-testid={`aiact-owner-gap-itowner-${g.node_id}`}
                    title="IT-Owner als kommissarischen AI-Owner eintragen"
                    onClick={() => void weiseZu(g.node_id, g.workspace_id, '@IT_OWNER', 'it')}
                    style={{
                      fontSize: 11, padding: '2px 8px', borderRadius: 5, cursor: 'pointer',
                      background: '#23262c', color: '#e8eaed', border: '1px solid #2a2e35',
                    }}
                  >
                    🔄 IT-Owner = AI-Owner
                  </button>
                )}
              </>
            )}
          </div>
        ))}
        {data.length > 50 && (
          <div style={{ fontSize: 11, color: '#6b7280' }}>
            +{data.length - 50} weitere — vollständige Liste im Inventory
          </div>
        )}
      </div>
    </div>
  )
}

// ------------------------------------------------------------------ Haupt-View

type UnterTab = 'all' | 'predefined' | 'user' | 'shared'

export default function Dashboards({ workspaceId }: { workspaceId: string }) {
  const [katalog, setKatalog] = useState<DashboardsKatalog | null>(null)
  const [untermenue, setUntermenue] = useState<UnterTab>('all')
  const [aktivesDashboard, setAktivesDashboard] = useState<string | null>(null)
  const [daten, setDaten] = useState<DashboardData | null>(null)
  const [loadingDaten, setLoadingDaten] = useState(false)
  const [fehler, setFehler] = useState('')
  // Drag-&-Drop: Widget-Reihenfolge (pro Dashboard-Key persistiert im State)
  const [widgetReihenfolge, setWidgetReihenfolge] = useState<Record<string, string[]>>({})
  const dragFromRef = useRef<number | null>(null)
  const [dragOverIdx, setDragOverIdx] = useState<number | null>(null)
  /* Phase 1 (t_43a1c491): aktueller User für „👤 Übernehmen" im Owner-Gap. */
  const [aktuellerUser, setAktuellerUser] = useState<AuthUser | null>(null)

  useEffect(() => {
    let aktiv = true
    api.authMe()
      .then((r) => { if (aktiv) setAktuellerUser(r.user) })
      .catch(() => { /* nicht eingeloggt → Übernehmen-Button bleibt aus */ })
    return () => { aktiv = false }
  }, [])

  // Katalog laden
  useEffect(() => {
    let aktiv = true
    fetch('/api/eam/dashboards', { headers: { 'Content-Type': 'application/json', ...authHeader() } })
      .then(r => { if (!r.ok) throw new Error(`${r.status}`); return r.json() })
      .then((k: DashboardsKatalog) => { if (aktiv) setKatalog(k) })
      .catch((e) => { if (aktiv) setFehler(e instanceof Error ? e.message : String(e)) })
    return () => { aktiv = false }
  }, [])

  // Widget-Daten laden
  const ladeDaten = useCallback(async (key: string) => {
    setLoadingDaten(true)
    setFehler('')
    try {
      const r = await fetch(`/api/eam/dashboards/${key}/data?workspace_id=${encodeURIComponent(workspaceId)}`, { headers: authHeader() })
      if (!r.ok) throw new Error(await r.text())
      const d: DashboardData = await r.json()
      setDaten(d)
      setWidgetReihenfolge(prev => {
        if (prev[key]) return prev
        // Persistenz (t_78290a91): localStorage-Layout gewinnt ueber Default;
        // ungültige/gefilterte Reihenfolge → Default (d.dashboard.widgets).
        const geladen = layoutAusLS(workspaceId, key, d.dashboard.widgets)
        return { ...prev, [key]: geladen ?? [...d.dashboard.widgets] }
      })
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
      setDaten(null)
    } finally {
      setLoadingDaten(false)
    }
  }, [workspaceId])

  useEffect(() => {
    if (!aktivesDashboard) return
    void ladeDaten(aktivesDashboard)
  }, [aktivesDashboard, ladeDaten])

  // Browsertitel
  useEffect(() => {
    document.title = aktivesDashboard ? 'Dashboards' : 'Dashboards'
  }, [aktivesDashboard])

  const liste = useMemo(() => {
    if (!katalog) return [] as DashboardMeta[]
    if (untermenue === 'predefined') return katalog.predefined
    if (untermenue === 'user') return katalog.user_defined
    if (untermenue === 'shared') return katalog.shared_with_me
    return [...katalog.predefined, ...katalog.user_defined, ...katalog.shared_with_me]
  }, [katalog, untermenue])

  /* Phase 2: Bento-Spaltenzahl (Hook muss vor den Early-Returns laufen,
     sonst kippt die Hook-Reihenfolge beim Ansicht-Wechsel — React #310). */
  const bentoColumns = useBentoColumns()

  // ---------------- Dashboard-Katalog-Ansicht
  if (!aktivesDashboard) {
    return (
      <div
        data-testid="dashboards-view"
        style={{
          display: 'flex', flexDirection: 'column', width: '100%', height: '100%',
          background: '#14161a', color: '#e8eaed', fontFamily: 'system-ui, sans-serif',
        }}
      >

        {/* Header + Unter-Tabs */}
        <div style={{
          display: 'flex', alignItems: 'center', gap: 14, padding: '12px 20px',
          borderBottom: '1px solid #2a2e35',
        }}>
          <span style={{ fontSize: 16, fontWeight: 700 }}>📊 Dashboards</span>
          <div style={{ display: 'flex', gap: 4 }}>
            {([
              ['all', 'All Dashboards'],
              ['predefined', 'Predefined'],
              ['user', 'User-Defined'],
              ['shared', 'Shared with Me'],
            ] as [UnterTab, string][]).map(([tab, label]) => (
              <button
                key={tab}
                type="button"
                data-testid={`dashboards-tab-${tab}`}
                onClick={() => setUntermenue(tab)}
                style={{
                  fontSize: 12, padding: '5px 12px', borderRadius: 6, cursor: 'pointer',
                  fontFamily: 'system-ui, sans-serif', fontWeight: untermenue === tab ? 700 : 400,
                  ...(untermenue === tab ? TAB_AKTIV : TAB_INAKTIV),
                }}
              >
                {label}
              </button>
            ))}
          </div>
          <span style={{ marginLeft: 'auto', fontSize: 12, color: '#9aa0a6' }}>
            {liste.length} Dashboards
          </span>
          <button
            type="button"
            onClick={() => window.location.hash = '#/ai-studio'}
            data-testid="dashboard-ai-studio"
            title="AI Studio öffnen — grafische Entwicklung & Kanban Board"
            style={{
              fontSize: 12, padding: '5px 12px', borderRadius: 6, cursor: 'pointer',
              fontFamily: 'system-ui, sans-serif', fontWeight: 600,
              background: '#4c8bf5', color: '#fff', border: 'none',
            }}
          >⚡ AI Studio öffnen</button>
        </div>

        {fehler && (
          <div style={{ background: '#5f1d1d', color: '#fff', padding: '8px 14px', fontSize: 13 }}>
            {fehler}
          </div>
        )}

        {/* Katalog-Grid */}
        <div style={{
          flex: 1, overflow: 'auto', padding: '20px 28px',
          display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(320px, 1fr))', gap: 16,
        }}>
          {liste.map((d) => (
            <div
              key={d.id}
              data-testid={`dashboard-karte-${d.id}`}
              onClick={() => setAktivesDashboard(d.id)}
              style={{
                background: '#1e2128', border: '1px solid #2a2e35', borderRadius: 10,
                padding: '16px 18px', cursor: 'pointer', display: 'flex',
                flexDirection: 'column', gap: 8, transition: 'border-color 0.1s',
              }}
              onMouseEnter={(e) => { e.currentTarget.style.borderColor = '#3d5175' }}
              onMouseLeave={(e) => { e.currentTarget.style.borderColor = '#2a2e35' }}
            >
              <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <span style={{ fontSize: 20 }}>{d.icon}</span>
                <span style={{ fontSize: 15, fontWeight: 700 }}>{d.name}</span>
              </div>
              <div style={{ fontSize: 12, color: '#9aa0a6', lineHeight: 1.4 }}>{d.beschreibung}</div>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4, marginTop: 'auto' }}>
                {d.widgets.map((w) => (
                  <span
                    key={w}
                    style={{
                      fontSize: 10, color: '#9aa0a6',
                      background: 'rgba(154,160,166,0.12)',
                      border: '1px solid rgba(154,160,166,0.35)',
                      borderRadius: 4, padding: '1px 6px',
                    }}
                  >
                    {WIDGET_META[w]?.icon ?? '🧩'} {WIDGET_META[w]?.titel ?? w}
                  </span>
                ))}
              </div>
            </div>
          ))}
          {liste.length === 0 && !katalog && (
            <div style={{ padding: 28, color: '#9aa0a6' }}>Lade Dashboards…</div>
          )}
          {liste.length === 0 && katalog && (
            <div style={{ padding: 28, color: '#6b7280' }}>
              {untermenue === 'user' && 'Noch keine User-Defined Dashboards — über „+ New Dashboard“ anlegen (Sprint-Roadmap).'}
              {untermenue === 'shared' && 'Ein weiterer Nutzer hat noch kein Dashboard mit Ihnen geteilt.'}
            </div>
          )}
        </div>
      </div>
    )
  }

  // ---------------- Dashboard-Detail (Bento-Grid, 12 Spalten, Phase 2)
  const key = aktivesDashboard
  const reihenfolge = widgetReihenfolge[key] ?? daten?.dashboard.widgets ?? []
  const widgets = daten?.widgets

  const werte: Record<string, React.ReactNode> = widgets ? {
    'my-todos': <MyTodosWidget items={widgets.my_todos} onOeffnen={(link) => { window.location.hash = link }}
      appsOhneAiOwner={widgets.ai_act_triage?.ai_owner_missing ?? daten!.kpis.apps_without_ao} />,
    'quality-seal-breakdown': <SealBreakdownWidget rows={widgets.quality_seal_breakdown} total={daten!.kpis.total_nodes} />,
    'lifecycle-distribution': <LifecycleWidget rows={widgets.lifecycle_distribution} />,
    'latest-updates': <LatestUpdatesWidget rows={widgets.latest_updates} onOeffnen={(nodeId) => { window.location.hash = `#/inventory?select=${encodeURIComponent(nodeId)}` }} />,
    'quick-links': <QuickLinksWidget links={widgets.quick_links} />,
    'ai-act-risk-heatmap': widgets.ai_act_risk_heatmap
      ? <RisikoHeatmapWidget rows={widgets.ai_act_risk_heatmap} /> : null,
    'ai-act-conformity': widgets.ai_act_conformity
      ? <StatusVerteiltWidget data={widgets.ai_act_conformity} testid="aiact-conformity"
          unclassifizierteApps={widgets.ai_act_triage?.unclassified} /> : null,
    'ai-act-fria': widgets.ai_act_fria
      ? <StatusVerteiltWidget data={widgets.ai_act_fria} testid="aiact-fria"
          unclassifizierteApps={widgets.ai_act_triage?.unclassified} /> : null,
    'ai-act-artikel': widgets.ai_act_artikel
      ? <AiActArtikelWidget data={widgets.ai_act_artikel} /> : null,
    'ai-act-owner-coverage': widgets.ai_act_owner_coverage
      ? <OwnerCoverageWidget data={widgets.ai_act_owner_coverage} /> : null,
    /* Dashboard Phase 1 (t_43a1c491): Funnel / Pyramide / Owner-Gap. */
    'ai-act-triage-funnel': widgets.ai_act_triage
      ? <TriageFunnelWidget data={widgets.ai_act_triage} /> : null,
    'ai-act-risk-pyramid': widgets.ai_act_triage
      ? <RisikoPyramideWidget data={widgets.ai_act_triage} /> : null,
    'ai-act-owner-gap': widgets.ai_act_owner_gaps
      ? <OwnerGapWidget data={widgets.ai_act_owner_gaps}
          triage={widgets.ai_act_triage ?? undefined} currentUser={aktuellerUser} /> : null,
    /* Dashboard Phase 2: eingebettete Backend-Reports (Report-als-Widget). */
    'report-app-portfolio-time':
      <ReportWidget reportId="app-portfolio-time" workspaceId={workspaceId} compact
        testid="report-widget-app-portfolio-time" />,
    'report-bc-map':
      <ReportWidget reportId="bc-map" workspaceId={workspaceId} compact
        testid="report-widget-bc-map" />,
    'report-app-landscape':
      <ReportWidget reportId="app-landscape" workspaceId={workspaceId} compact
        testid="report-widget-app-landscape" />,
  } : {}

  return (
    <div
      data-testid="dashboards-detail-view"
      style={{
        display: 'flex', flexDirection: 'column', width: '100%', height: '100%',
        background: '#14161a', color: '#e8eaed', fontFamily: 'system-ui, sans-serif',
      }}
    >

      {/* Kopf: Dashboard-Name + zurück + KPI-Zeile */}
      <div style={{
        display: 'flex', alignItems: 'center', gap: 12, padding: '12px 20px',
        borderBottom: '1px solid #2a2e35', flexWrap: 'wrap',
      }}>
        <button
          type="button"
          onClick={() => { setAktivesDashboard(null); setDaten(null) }}
          style={{
            background: '#23262c', color: '#e8eaed', border: '1px solid #2a2e35',
            borderRadius: 6, padding: '5px 10px', fontSize: 12, cursor: 'pointer',
          }}
        >← Katalog</button>
        <span style={{ fontSize: 16, fontWeight: 700 }}>
          {daten ? `${daten.dashboard.icon} ${daten.dashboard.name}` : 'Lade…'}
        </span>
        {daten && (
          <>
            <span data-testid="dashboard-kpi-total" style={{
              fontSize: 11, color: '#4c8bf5', background: 'rgba(76,139,245,0.12)',
              border: '1px solid #4c8bf5', borderRadius: 4, padding: '2px 8px',
            }}>
              {daten.kpis.total_nodes} Fact Sheets
            </span>
            <span data-testid="dashboard-kpi-seals" style={{
              fontSize: 11, color: '#22c55e', background: 'rgba(34,197,94,0.12)',
              border: '1px solid #22c55e', borderRadius: 4, padding: '2px 8px',
            }}>
              {daten.kpis.seals_approved} Approved Seals
            </span>
            <span data-testid="dashboard-kpi-owner" style={{
              fontSize: 11, color: '#a855f7', background: 'rgba(168,85,247,0.12)',
              border: '1px solid #a855f7', borderRadius: 4, padding: '2px 8px',
            }}>
              Owner-Abdeckung {daten.kpis.owner_coverage}%
            </span>
            <span data-testid="dashboard-kpi-completion" style={{
              fontSize: 11, color: '#f59e0b', background: 'rgba(245,158,11,0.12)',
              border: '1px solid #f59e0b', borderRadius: 4, padding: '2px 8px',
            }}>
              ⌀ Completion {daten.kpis.avg_completion}%
            </span>
          </>
        )}
        <span style={{ marginLeft: 'auto', fontSize: 11, color: '#6b7280' }}>
          Widgets per Drag-&-Drop umsortieren
        </span>
      </div>

      {fehler && (
        <div style={{ background: '#5f1d1d', color: '#fff', padding: '8px 14px', fontSize: 13 }}>{fehler}</div>
      )}

      {/* Bento-Grid mit Drag-&-Drop — Phase 2: 12 Spalten, Breakpoints
          >=1440px=12, 1024–1439=8, 768–1023=6, <768px=1 (chart-widgets). */}
      <div style={bentoGridStyle(bentoColumns)}>
        {reihenfolge.map((w, i) => {
          const meta = WIDGET_META[w] ?? { titel: w, icon: '🧩', size: 'S' as BentoSize }
          return (
            <WidgetRahmen
              key={w}
              titel={meta.titel}
              icon={meta.icon}
              testid={`widget-${w}`}
              kindex={i}
              bentoColumns={bentoColumns}
              onDragStartWidget={(idx) => { dragFromRef.current = idx }}
              onDropWidget={(idx) => {
                const from = dragFromRef.current
                setDragOverIdx(null)
                dragFromRef.current = null
                if (from === null || from === idx) return
                // Persistenz (t_78290a91): Sofort-Fix localStorage; Backend-
                // Parallel-Write best-effort (Migration 0014, RLS pro User).
                const naechste = moveWidget(reihenfolge, from, idx)
                layoutZuLS(workspaceId, key, naechste, spanMap(naechste))
                void persistiereLayoutBackend(workspaceId, key, naechste, spanMap(naechste))
                setWidgetReihenfolge((prev) => ({ ...prev, [key]: naechste }))
              }}
              dragOver={dragOverIdx}
              onDragOverWidget={(e, idx) => { e.preventDefault(); setDragOverIdx(idx) }}
              onDragLeaveWidget={() => setDragOverIdx(null)}
              kind={werte[w] ?? null}
            />
          )
        })}
        {loadingDaten && !daten && (
          <div style={{ padding: 28, color: '#9aa0a6' }}>Lade Widgets…</div>
        )}
      </div>
    </div>
  )
}
