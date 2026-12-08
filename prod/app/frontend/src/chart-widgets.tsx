// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

/**
 * Chart-Widgets (Dashboard Phase 2, Konzept 11 §7) — ECharts-basierte,
 * wiederverwendbare Dashboard-Visualisierungen.
 *
 * Ersetzt die CSS-Balken der Phase-1-Widgets durch echte Apache-ECharts-
 * Canvas-Charts (Donut, StackedBar, Heatmap, Funnel) plus die Report-als-
 * Widget-Brücke (<ReportWidget />) für die 28+ Reports aus eam_reports.py.
 *
 * Dark-Mode-Theme: background transparent auf #1e2128-Karten, Text #e8eaed,
 * Axis #3a3f47 — identisch zur Reports-Seite (Reports.tsx).
 */

import { useCallback, useEffect, useMemo, useState } from 'react'
import ReactECharts from 'echarts-for-react'

import { authHeader } from './api'

// ------------------------------------------------------------------ Theme

/** Dark-Mode-Palette (Konzept §7.1). */
export const ECHARTS_DARK_COLORS = [
  '#4c8bf5', '#22c55e', '#f59e0b', '#ef4444', '#a855f7',
  '#06b6d4', '#f97316', '#ec4899', '#84cc16', '#6366f1',
]

/** Gemeinsames Basis-Theme für alle Dashboard-Charts (Dark-Mode). */
const CHART_BASE = {
  backgroundColor: 'transparent',
  color: ECHARTS_DARK_COLORS,
  textStyle: { color: '#e8eaed' },
  tooltip: {
    trigger: 'item' as const,
    backgroundColor: '#23262c',
    borderColor: '#3a3f47',
    textStyle: { color: '#e8eaed', fontSize: 12 },
  },
}

const AXIS_STYLE = {
  axisLine: { lineStyle: { color: '#3a3f47' } },
  axisLabel: { color: '#9aa0a6', fontSize: 10 },
  splitLine: { lineStyle: { color: '#2a2e35' } },
}

/** Responsive Chart-Höhe: 280px Desktop, 200px Mobile (<768px). */
function useChartHeight(desktop = 280, mobile = 200): number {
  const [height, setHeight] = useState(() =>
    typeof window !== 'undefined' && window.innerWidth < 768 ? mobile : desktop,
  )
  useEffect(() => {
    const onResize = () =>
      setHeight(window.innerWidth < 768 ? mobile : desktop)
    window.addEventListener('resize', onResize)
    return () => window.removeEventListener('resize', onResize)
  }, [desktop, mobile])
  return height
}

// ------------------------------------------------------------------ Props-Typen

export interface DonutSegment {
  name: string
  value: number
  farbe?: string
}

export interface StackedBarKategorie {
  /** Zeilenlabel (z.B. Lifecycle-Klasse A/B/C/D). */
  kategorie: string
  /** Serien: State-Name → Wert. */
  werte: Record<string, number>
}

export interface HeatmapZelle {
  x: number
  y: number
  value: number
}

export interface FunnelStufe {
  name: string
  value: number
  farbe?: string
}

// ------------------------------------------------------------------ a) DonutWidget

/**
 * Nested Donut (innerer Ring: Anteil am Gesamt, äusserer Ring: Segmente).
 * Ersetzt SealBreakdownWidget CSS-Balken.
 */
export function DonutWidget({ titel, data, gesamt, testid }: {
  titel: string
  data: DonutSegment[]
  gesamt?: number
  testid?: string
}) {
  const height = useChartHeight()
  const total = gesamt ?? data.reduce((s, d) => s + d.value, 0)
  const option = useMemo(() => ({
    ...CHART_BASE,
    tooltip: {
      ...CHART_BASE.tooltip,
      formatter: (p: { name: string; value: number; percent: number }) =>
        `${p.name}: ${p.value} (${p.percent}%)`,
    },
    legend: {
      orient: 'vertical' as const,
      right: 4, top: 'middle',
      textStyle: { color: '#9aa0a6', fontSize: 11 },
      itemWidth: 10, itemHeight: 10,
    },
    series: [
      {
        type: 'pie' as const,
        radius: ['42%', '62%'],
        center: ['38%', '50%'],
        label: { show: false },
        itemStyle: { borderColor: '#1e2128', borderWidth: 2 },
        emphasis: { label: { show: true, color: '#e8eaed', fontSize: 11 } },
        data: data.map(d => ({
          name: d.name,
          value: d.value,
          ...(d.farbe ? { itemStyle: { color: d.farbe } } : {}),
        })),
      },
      {
        /* Innerer Ring: Gesamtzahl als Anker (Kontrast zum äusseren Ring). */
        type: 'pie' as const,
        radius: ['0%', '30%'],
        center: ['38%', '50%'],
        label: {
          show: true, position: 'center' as const,
          formatter: `${total}\n${titel}`,
          color: '#e8eaed', fontSize: 16, fontWeight: 700,
        },
        itemStyle: { color: '#23262c' },
        silent: true,
        data: [{ value: 1, name: '' }],
      },
    ],
  }), [data, total, titel])
  return (
    <ReactECharts
      data-testid={testid}
      option={option}
      style={{ height, width: '100%' }}
      notMerge
      lazyUpdate
    />
  )
}

// ------------------------------------------------------------------ b) StackedBarWidget

/**
 * 100% Stacked Horizontal Bar (pro Kategorie eine Zeile, Serien gestapelt).
 * Ersetzt LifecycleWidget CSS-Balken.
 */
export function StackedBarWidget({ data, serienFarben, testid }: {
  titel: string
  data: StackedBarKategorie[]
  /** Feste Farbzuteilung pro Serien-Name (z.B. SEAL_FARBE). */
  serienFarben?: Record<string, string>
  testid?: string
}) {
  const height = useChartHeight()
  const option = useMemo(() => {
    const kategorien = data.map(d => d.kategorie)
    /* Serien-Namen = Vereinigung aller State-Keys, stabil sortiert. */
    const serienNamen = [...new Set(data.flatMap(d => Object.keys(d.werte)))].sort()
    const totals = data.map(d =>
      Object.values(d.werte).reduce((s, v) => s + v, 0))
    return {
      ...CHART_BASE,
      tooltip: {
        ...CHART_BASE.tooltip,
        trigger: 'axis' as const,
        axisPointer: { type: 'shadow' as const },
        formatter: (params: { seriesName: string; name: string; value: number; dataIndex: number }[]) =>
          `${params[0]?.name ?? ''}<br/>` + params
            .filter(p => p.value > 0)
            .map(p => {
              const t = totals[p.dataIndex] || 1
              return `${p.seriesName}: ${p.value} (${Math.round((p.value / t) * 100)}%)`
            }).join('<br/>'),
      },
      legend: {
        bottom: 0, textStyle: { color: '#9aa0a6', fontSize: 10 },
        itemWidth: 10, itemHeight: 10,
      },
      grid: { left: 4, right: 8, top: 8, bottom: 26, containLabel: true },
      xAxis: {
        type: 'value' as const, max: 100,
        ...AXIS_STYLE,
        axisLabel: { ...AXIS_STYLE.axisLabel, formatter: '{value}%' },
      },
      yAxis: {
        type: 'category' as const, data: kategorien,
        ...AXIS_STYLE,
      },
      series: serienNamen.map(name => ({
        name,
        type: 'bar' as const,
        stack: 'gesamt',
        barMaxWidth: 22,
        itemStyle: {
          color: serienFarben?.[name],
          borderRadius: 2,
        },
        emphasis: { focus: 'series' as const },
        data: data.map((d, i) => {
          const t = totals[i] || 1
          return Math.round(((d.werte[name] ?? 0) / t) * 1000) / 10
        }),
      })),
    }
  }, [data, serienFarben])
  return (
    <ReactECharts
      data-testid={testid}
      option={option}
      style={{ height, width: '100%' }}
      notMerge
      lazyUpdate
    />
  )
}

// ------------------------------------------------------------------ c) HeatmapWidget

/**
 * ECharts Heatmap (für RisikoHeatmapWidget — Risiko-Klasse × Status o.ä.).
 * xLabels/yLabels + Zellen (x,y,value) — visualMap-Farbverlauf Dark-kompatibel.
 */
export function HeatmapWidget({ xLabels, yLabels, zellen, farbSkala, testid }: {
  titel: string
  xLabels: string[]
  yLabels: string[]
  zellen: HeatmapZelle[]
  /** visualMap inRange-Farben (Default: dunkel → blau → rot). */
  farbSkala?: string[]
  testid?: string
}) {
  const height = useChartHeight()
  const option = useMemo(() => {
    const maxV = Math.max(1, ...zellen.map(z => z.value))
    return {
      ...CHART_BASE,
      grid: { left: 4, right: 8, top: 8, bottom: 40, containLabel: true },
      xAxis: { type: 'category' as const, data: xLabels, ...AXIS_STYLE },
      yAxis: { type: 'category' as const, data: yLabels, ...AXIS_STYLE },
      visualMap: {
        min: 0, max: maxV, calculable: true,
        orient: 'horizontal' as const, left: 'center', bottom: 0,
        inRange: { color: farbSkala ?? ['#23262c', '#4c8bf5', '#f59e0b', '#ef4444'] },
        textStyle: { color: '#9aa0a6', fontSize: 10 },
        itemWidth: 10,
      },
      series: [{
        type: 'heatmap' as const,
        data: zellen.map(z => [z.x, z.y, z.value]),
        label: { show: true, color: '#e8eaed', fontSize: 10 },
        itemStyle: { borderColor: '#1e2128', borderWidth: 1 },
        emphasis: { itemStyle: { shadowBlur: 8, shadowColor: 'rgba(0,0,0,0.6)' } },
      }],
    }
  }, [xLabels, yLabels, zellen, farbSkala])
  return (
    <ReactECharts
      data-testid={testid}
      option={option}
      style={{ height, width: '100%' }}
      notMerge
      lazyUpdate
    />
  )
}

// ------------------------------------------------------------------ d) FunnelWidget

/**
 * ECharts Funnel (für TriageFunnelWidget und RisikoPyramideWidget).
 * sort: 'none' behält die übergebene Reihenfolge (Pyramide = Risiko-Ranking,
 * Funnel = Prozess-Stufen).
 */
export function FunnelWidget({ stufen, sortierModus, testid }: {
  titel: string
  stufen: FunnelStufe[]
  /** 'descending' = klassischer Funnel, 'none' = fixe Reihenfolge (Pyramide). */
  sortierModus?: 'descending' | 'none'
  testid?: string
}) {
  const height = useChartHeight()
  const option = useMemo(() => ({
    ...CHART_BASE,
    tooltip: {
      ...CHART_BASE.tooltip,
      formatter: (p: { name: string; value: number; percent: number }) =>
        `${p.name}: ${p.value} (${p.percent}%)`,
    },
    series: [{
      type: 'funnel' as const,
      sort: sortierModus ?? 'descending',
      left: '8%', right: '8%', top: 4, bottom: 4,
      minSize: '18%', maxSize: '100%',
      gap: 3,
      label: {
        show: true, position: 'inside' as const,
        color: '#e8eaed', fontSize: 11,
        formatter: '{b}: {c}',
      },
      itemStyle: { borderColor: '#1e2128', borderWidth: 1 },
      emphasis: { label: { fontSize: 12, fontWeight: 700 } },
      data: stufen.map(s => ({
        name: s.name,
        value: s.value,
        ...(s.farbe ? { itemStyle: { color: s.farbe } } : {}),
      })),
    }],
  }), [stufen, sortierModus])
  return (
    <ReactECharts
      data-testid={testid}
      option={option}
      style={{ height, width: '100%' }}
      notMerge
      lazyUpdate
    />
  )
}

// ------------------------------------------------------------------ Report → ECharts-Option (aus Reports.tsx extrahiert)

interface ReportData {
  report_id: string
  label: string
  kategorie: string
  chart_typ: string
  data: Record<string, unknown>
}

/** chart_typ + data → ECharts-Option (deckungsgleich mit Reports.tsx). */
export function reportZuOption(data: ReportData, compact: boolean): Record<string, unknown> {
  const d = data.data
  const typ = data.chart_typ
  const base = {
    ...CHART_BASE,
    title: compact ? undefined : {
      text: data.label, textStyle: { color: '#e8eaed', fontSize: 14 },
    },
  }

  switch (typ) {
    case 'heatmap': {
      const xLabels = (d.x_labels as string[]) ?? []
      const yLabels = (d.y_labels as string[]) ?? []
      const matrix = (d.matrix as number[][]) ?? []
      const heatData: [number, number, number][] = []
      matrix.forEach((row, y) => row.forEach((val, x) => heatData.push([x, y, val])))
      return {
        ...base,
        grid: { left: 4, right: 8, top: 8, bottom: compact ? 34 : 8, containLabel: true },
        xAxis: { type: 'category', data: xLabels, ...AXIS_STYLE },
        yAxis: { type: 'category', data: yLabels, ...AXIS_STYLE },
        visualMap: {
          min: 0, max: 100, calculable: !compact,
          orient: 'horizontal', left: 'center', bottom: 0,
          inRange: { color: ['#1e2128', '#4c8bf5', '#22c55e'] },
          textStyle: { color: '#9aa0a6', fontSize: 10 },
        },
        series: [{
          type: 'heatmap', data: heatData,
          label: { show: !compact, color: '#e8eaed', fontSize: 10 },
          emphasis: { itemStyle: { shadowBlur: 10, shadowColor: 'rgba(0,0,0,0.5)' } },
        }],
      }
    }
    case 'scatter': {
      const points = (d.points as { name: string; value: [number, number, number] }[]) ?? []
      return {
        ...base,
        grid: { left: 4, right: 8, top: 8, bottom: 8, containLabel: true },
        xAxis: { name: compact ? '' : 'Business Value', ...AXIS_STYLE, nameTextStyle: { color: '#9aa0a6' } },
        yAxis: { name: compact ? '' : 'Technical Fit', ...AXIS_STYLE, nameTextStyle: { color: '#9aa0a6' } },
        series: [{
          type: 'scatter',
          symbolSize: (val: number[]) => Math.max(6, val[2] * (compact ? 8 : 15)),
          data: points.map(p => ({ name: p.name, value: p.value })),
          itemStyle: { opacity: 0.8 },
          label: compact ? { show: false } : {
            show: true, formatter: '{b}', position: 'top', color: '#9aa0a6', fontSize: 10,
          },
        }],
      }
    }
    case 'radar': {
      const indicators = (d.indicators as { name: string; max: number }[]) ?? []
      const series = (d.series as { name: string; value: number[] }[]) ?? []
      return {
        ...base,
        legend: compact ? { show: false } : {
          bottom: 0, textStyle: { color: '#9aa0a6', fontSize: 10 },
        },
        radar: {
          indicator: indicators,
          axisName: { color: '#9aa0a6', fontSize: 10 },
          splitLine: { lineStyle: { color: '#2a2e35' } },
          splitArea: { show: false },
        },
        series: [{
          type: 'radar',
          data: series.map(s => ({ name: s.name, value: s.value })),
          areaStyle: { opacity: 0.1 },
        }],
      }
    }
    case 'bar': {
      const categories = (d.categories as string[]) ?? []
      const values = (d.values as number[]) ?? []
      return {
        ...base,
        grid: { left: 4, right: 8, top: 8, bottom: 8, containLabel: true },
        xAxis: {
          type: 'category', data: categories,
          axisLine: AXIS_STYLE.axisLine, splitLine: { show: false },
          axisLabel: { ...AXIS_STYLE.axisLabel, rotate: compact ? 40 : 30 },
        },
        yAxis: { type: 'value', ...AXIS_STYLE },
        series: [{ type: 'bar', data: values, itemStyle: { borderRadius: [4, 4, 0, 0] } }],
      }
    }
    case 'pie': {
      const dist = (d.status_distribution as Record<string, number>) ??
                   (d.type_distribution as Record<string, number>) ?? {}
      return {
        ...base,
        legend: {
          orient: 'vertical', right: 4, top: 'middle',
          textStyle: { color: '#9aa0a6', fontSize: 10 },
          itemWidth: 10, itemHeight: 10,
        },
        series: [{
          type: 'pie', radius: ['40%', '68%'], center: ['38%', '50%'],
          data: Object.entries(dist).map(([name, value]) => ({ name, value })),
          label: { show: !compact, color: '#e8eaed', fontSize: 10 },
          itemStyle: { borderColor: '#1e2128', borderWidth: 2 },
        }],
      }
    }
    case 'treemap': {
      const treeData = (d.data as { name: string; value: number }[]) ?? []
      return {
        ...base,
        series: [{
          type: 'treemap',
          data: treeData.map(t => ({ name: t.name, value: t.value })),
          label: { color: '#e8eaed', fontSize: compact ? 9 : 11 },
          breadcrumb: { show: false },
          itemStyle: { borderColor: '#14161a' },
        }],
      }
    }
    case 'graph': {
      const nodes = (d.nodes as { id: string; name: string }[]) ?? []
      const links = (d.links as { source: string; target: string }[]) ?? []
      return {
        ...base,
        series: [{
          type: 'graph', layout: 'circular', circular: { rotateLabel: true },
          data: nodes.map(n => ({ id: n.id, name: n.name, symbolSize: compact ? 18 : 30 })),
          links,
          label: { show: !compact, color: '#9aa0a6', fontSize: 10 },
          lineStyle: { color: '#4c8bf5', opacity: 0.5 },
          itemStyle: { color: '#4c8bf5' },
        }],
      }
    }
    case 'gantt': {
      const categories = (d.categories as string[]) ?? []
      const values = (d.values as number[]) ?? []
      return {
        ...base,
        grid: { left: 4, right: 8, top: 8, bottom: 8, containLabel: true },
        xAxis: {
          type: 'category', data: categories,
          axisLine: AXIS_STYLE.axisLine, splitLine: { show: false },
          axisLabel: { ...AXIS_STYLE.axisLabel, rotate: 30 },
        },
        yAxis: { type: 'value', name: compact ? '' : 'Tage', ...AXIS_STYLE },
        series: [{
          type: 'bar', data: values,
          itemStyle: { color: '#4c8bf5', borderRadius: [4, 4, 0, 0] },
        }],
      }
    }
    case 'table':
    default: {
      const stats = (d.stats as Record<string, number>) ?? {}
      return {
        ...base,
        grid: { left: 4, right: 8, top: 8, bottom: 8, containLabel: true },
        xAxis: {
          type: 'category', data: Object.keys(stats),
          axisLine: AXIS_STYLE.axisLine, splitLine: { show: false },
          axisLabel: { ...AXIS_STYLE.axisLabel, rotate: 30 },
        },
        yAxis: { type: 'value', ...AXIS_STYLE },
        series: [{ type: 'bar', data: Object.values(stats), itemStyle: { borderRadius: [4, 4, 0, 0] } }],
      }
    }
  }
}

// ------------------------------------------------------------------ ReportWidget (Report-als-Widget-Brücke)

/**
 * Report-als-Widget-Brücke (Konzept §7.1): lädt /api/eam/reports/{id} und
 * rendert den Report als kompaktes ECharts im Dashboard — ohne doppelten
 * Code (Option-Mapping teilt sich reportZuOption mit der Reports-Seite).
 */
export function ReportWidget({ reportId, workspaceId, compact = true, testid }: {
  reportId: string
  workspaceId: string
  compact?: boolean
  testid?: string
}) {
  const [data, setData] = useState<ReportData | null>(null)
  const [fehler, setFehler] = useState('')
  const [loading, setLoading] = useState(true)
  const height = useChartHeight()

  const laden = useCallback(async () => {
    setLoading(true)
    setFehler('')
    try {
      const params = new URLSearchParams({ workspace_id: workspaceId })
      const res = await fetch(`/api/eam/reports/${encodeURIComponent(reportId)}?${params}`, {
        headers: { 'Content-Type': 'application/json', ...authHeader() },
      })
      if (!res.ok) throw new Error(`${res.status}`)
      setData(await res.json())
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
    } finally {
      setLoading(false)
    }
  }, [reportId, workspaceId])

  useEffect(() => { void laden() }, [laden])

  if (loading && !data) {
    return <div style={{ fontSize: 12, color: '#6b7280' }}>Lade Report…</div>
  }
  if (fehler) {
    return (
      <div style={{ fontSize: 12, color: '#ef4444', display: 'flex', flexDirection: 'column', gap: 6 }}>
        <span>Report nicht ladbar ({fehler})</span>
        <a href={`#/reports/${reportId}`}
          data-testid={testid ? `${testid}-link` : undefined}
          style={{ fontSize: 12, color: '#4c8bf5', textDecoration: 'none' }}>
          → Im Report-Katalog öffnen
        </a>
      </div>
    )
  }
  if (!data) return <div style={{ fontSize: 12, color: '#6b7280' }}>Keine Daten</div>

  const option = reportZuOption(data, compact)
  return (
    <div data-testid={testid} style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
      <ReactECharts
        option={option}
        style={{ height, width: '100%' }}
        notMerge
        lazyUpdate
      />
      <a
        href={`#/reports/${reportId}`}
        data-testid={testid ? `${testid}-fullview` : undefined}
        style={{
          fontSize: 11, color: '#4c8bf5', textDecoration: 'none',
          alignSelf: 'flex-end',
        }}
      >
        Vollansicht ↗
      </a>
    </div>
  )
}

// ------------------------------------------------------------------ 12-Spalten Bento-Grid (Phase 2)

/** Die 5 Standardgrößen (Konzept §Phase 2.3): Span × Row auf dem 12er-Grid. */
export type BentoSize = 'XS' | 'S' | 'M' | 'L' | 'XL'

export interface BentoSizeDef {
  colSpan: number
  rowSpan: number
}

export const BENTO_SIZES: Record<BentoSize, BentoSizeDef> = {
  XS: { colSpan: 3, rowSpan: 1 },
  S: { colSpan: 4, rowSpan: 2 },
  M: { colSpan: 6, rowSpan: 2 },
  L: { colSpan: 8, rowSpan: 3 },
  XL: { colSpan: 12, rowSpan: 3 },
}

/**
 * Aktuelle Spaltenzahl des Bento-Grids (Responsive Breakpoints,
 * Konzept Phase 2.3): >=1440px = 12, 1024–1439px = 8, <768px = 1,
 * 768–1023px = 6 (Übergang).
 */
export function useBentoColumns(): number {
  const berechne = () => {
    if (typeof window === 'undefined') return 12
    const w = window.innerWidth
    if (w >= 1440) return 12
    if (w >= 1024) return 8
    if (w >= 768) return 6
    return 1
  }
  const [cols, setCols] = useState(berechne)
  useEffect(() => {
    const onResize = () => setCols(berechne())
    window.addEventListener('resize', onResize)
    return () => window.removeEventListener('resize', onResize)
  }, [])
  return cols
}

/**
 * Grid-Placement für ein Widget: col-span/row-span an die aktuelle
 * Breakpoint-Spaltenzahl angepasst (Widget nie breiter als das Grid).
 */
export function bentoPlacement(size: BentoSize, columns: number): React.CSSProperties {
  const def = BENTO_SIZES[size]
  const span = Math.min(def.colSpan, columns)
  return {
    gridColumn: `span ${span}`,
    gridRow: `span ${columns === 1 ? 1 : def.rowSpan}`,
    minHeight: columns === 1 ? 0 : def.rowSpan * 150,
  }
}

/** CSS für den Grid-Container (inline-style-tauglich). */
export function bentoGridStyle(columns: number): React.CSSProperties {
  return {
    flex: 1,
    overflow: 'auto',
    padding: '18px 24px',
    display: 'grid',
    gridTemplateColumns: `repeat(${columns}, 1fr)`,
    gridAutoRows: 150,
    gridAutoFlow: 'dense',
    gap: 14,
    alignContent: 'start',
  }
}
