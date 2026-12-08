// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

/**
 * EAM Reports (Sprint 3.1) — 28+ LeanIX-Standard-Reports mit Apache ECharts.
 *
 * Route: #/reports (Katalog) und #/reports/<report_id> (einzelner Report)
 * Backend: /api/eam/reports (Katalog) und /api/eam/reports/{id} (Daten)
 */

import { useCallback, useEffect, useMemo, useState } from 'react'
import ReactECharts from 'echarts-for-react'
import {  } from './hooks'

// ------------------------------------------------------------------ Typen

interface ReportKatalogEintrag {
  id: string
  label: string
  kategorie: string
  beschreibung: string
  icon: string
  chart_typ: string
}

interface ReportKatalog {
  kategorien: Record<string, ReportKatalogEintrag[]>
  total: number
}

interface ReportData {
  report_id: string
  label: string
  kategorie: string
  chart_typ: string
  data: Record<string, unknown>
  filters: Record<string, unknown>
}

// ------------------------------------------------------------------ Konstanten

const WORKSPACE_ID = '00000000-0000-0000-0000-000000000001'

// Farb-Palette für ECharts (Dark Theme)
const ECHARTS_COLORS = [
  '#4c8bf5', '#22c55e', '#f59e0b', '#ef4444', '#a855f7',
  '#06b6d4', '#f97316', '#ec4899', '#84cc16', '#6366f1',
]

// ------------------------------------------------------------------ Filter-Header

function FilterHeader({ onFilterChange }: {
  onFilterChange: (filters: Record<string, string>) => void
}) {
  const [timeTravel, setTimeTravel] = useState('current')
  const [userGroup, setUserGroup] = useState('')
  const [businessCapability, setBusinessCapability] = useState('')
  const [lifecycle, setLifecycle] = useState('')

  const emit = useCallback(() => {
    const f: Record<string, string> = {}
    if (timeTravel !== 'current') f.time_travel = timeTravel
    if (userGroup) f.user_group = userGroup
    if (businessCapability) f.business_capability = businessCapability
    if (lifecycle) f.lifecycle = lifecycle
    onFilterChange(f)
  }, [timeTravel, userGroup, businessCapability, lifecycle, onFilterChange])

  useEffect(() => { emit() }, [emit])

  return (
    <div style={{
      display: 'flex', gap: 12, padding: '10px 16px', flexWrap: 'wrap',
      background: '#1a1d23', borderBottom: '1px solid #2a2e35',
      fontFamily: 'system-ui, sans-serif', fontSize: 12,
    }}>
      <label style={{ color: '#9aa0a6', display: 'flex', alignItems: 'center', gap: 4 }}>
        Time-Travel:
        <select
          value={timeTravel}
          onChange={e => setTimeTravel(e.target.value)}
          style={SELECT_STYLE}
        >
          <option value="current">Current</option>
          <option value="2025-01-01">2025-Q1</option>
          <option value="2025-07-01">2025-Q3</option>
          <option value="2026-01-01">2026-Q1</option>
        </select>
      </label>
      <label style={{ color: '#9aa0a6', display: 'flex', alignItems: 'center', gap: 4 }}>
        User Group:
        <input
          type="text"
          value={userGroup}
          onChange={e => setUserGroup(e.target.value)}
          placeholder="Alle"
          style={INPUT_STYLE}
        />
      </label>
      <label style={{ color: '#9aa0a6', display: 'flex', alignItems: 'center', gap: 4 }}>
        Capability:
        <input
          type="text"
          value={businessCapability}
          onChange={e => setBusinessCapability(e.target.value)}
          placeholder="Alle"
          style={INPUT_STYLE}
        />
      </label>
      <label style={{ color: '#9aa0a6', display: 'flex', alignItems: 'center', gap: 4 }}>
        Lifecycle:
        <select
          value={lifecycle}
          onChange={e => setLifecycle(e.target.value)}
          style={SELECT_STYLE}
        >
          <option value="">Alle</option>
          <option value="PLAN">Plan</option>
          <option value="ACTIVE">Active</option>
          <option value="PHASE_OUT">Phase Out</option>
          <option value="RETIRED">Retired</option>
        </select>
      </label>
    </div>
  )
}

const SELECT_STYLE: React.CSSProperties = {
  background: '#23262c', color: '#e8eaed', border: '1px solid #2a2e35',
  borderRadius: 4, padding: '4px 8px', fontSize: 12,
}

const INPUT_STYLE: React.CSSProperties = {
  background: '#23262c', color: '#e8eaed', border: '1px solid #2a2e35',
  borderRadius: 4, padding: '4px 8px', fontSize: 12, width: 100,
}

// ------------------------------------------------------------------ Report-Karte

function ReportKarte({ eintrag, onClick }: {
  eintrag: ReportKatalogEintrag
  onClick: () => void
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      data-testid={`report-karte-${eintrag.id}`}
      style={{
        display: 'flex', flexDirection: 'column', alignItems: 'flex-start',
        gap: 6, padding: '14px 16px',
        background: '#1e2128', border: '1px solid #2a2e35', borderRadius: 8,
        cursor: 'pointer', textAlign: 'left', width: '100%',
        fontFamily: 'system-ui, sans-serif',
      }}
    >
      <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
        <span style={{ fontSize: 20 }}>{eintrag.icon}</span>
        <span style={{ fontSize: 13, fontWeight: 700, color: '#e8eaed' }}>
          {eintrag.label}
        </span>
      </div>
      <div style={{ fontSize: 11, color: '#9aa0a6', lineHeight: 1.4 }}>
        {eintrag.beschreibung}
      </div>
      <div style={{
        fontSize: 10, color: '#6b7280', textTransform: 'uppercase',
        letterSpacing: 0.5, marginTop: 'auto',
      }}>
        {eintrag.kategorie} · {eintrag.chart_typ}
      </div>
    </button>
  )
}

// ------------------------------------------------------------------ Report-Viewer

function ReportViewer({ reportId, workspaceId, onBack }: {
  reportId: string
  /** B2-Fix: echter aktiver Workspace statt hartcodiertem Platzhalter. */
  workspaceId?: string
  onBack: () => void
}) {
  const [data, setData] = useState<ReportData | null>(null)
  const [loading, setLoading] = useState(true)
  const [fehler, setFehler] = useState('')
  const [filters, setFilters] = useState<Record<string, string>>({})

  // Filters als serialisierter Key in den Laden-Callback-Deps — sonst triggert
  // jedes setFilters({}) mit neuer Objekt-Identität einen Refetch (Fetch-Loop,
  // weil der Loading-Early-Return den FilterHeader unmountet, dessen Mount-Effect
  // beim Remount wieder emittet und so einen 8ms-Zyklus erzeugt).
  const filterKey = useMemo(() => JSON.stringify(filters), [filters])

  const laden = useCallback(async () => {
    setLoading(true)
    setFehler('')
    try {
      const params = new URLSearchParams({ workspace_id: workspaceId || WORKSPACE_ID })
      Object.entries(filters).forEach(([k, v]) => params.set(k, v))
      const res = await fetch(
        `/api/eam/reports/${reportId}?${params}`,
        { headers: { Authorization: `Bearer ${localStorage.getItem('ki-dev-token') ?? ''}` } }
      )
      if (!res.ok) throw new Error(await res.text())
      const json = await res.json()
      setData(json)
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
    } finally {
      setLoading(false)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [reportId, filterKey])

  useEffect(() => { void laden() }, [laden])

  const option = useMemo(() => {
    if (!data) return {}
    const d = data.data as Record<string, unknown>
    const typ = data.chart_typ

    const base = {
      backgroundColor: 'transparent',
      color: ECHARTS_COLORS,
      textStyle: { color: '#e8eaed' },
      tooltip: { trigger: 'item' as const },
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
          title: { text: data.label, textStyle: { color: '#e8eaed', fontSize: 14 } },
          xAxis: { type: 'category', data: xLabels, axisLabel: { color: '#9aa0a6' } },
          yAxis: { type: 'category', data: yLabels, axisLabel: { color: '#9aa0a6' } },
          visualMap: {
            min: 0, max: 100, calculable: true,
            inRange: { color: ['#1e2128', '#4c8bf5', '#22c55e'] },
            textStyle: { color: '#9aa0a6' },
          },
          series: [{
            type: 'heatmap',
            data: heatData,
            label: { show: true, color: '#e8eaed', fontSize: 10 },
            emphasis: { itemStyle: { shadowBlur: 10, shadowColor: 'rgba(0,0,0,0.5)' } },
          }],
        }
      }

      case 'scatter': {
        const points = (d.points as { name: string; value: [number, number, number]; status?: string }[]) ?? []
        return {
          ...base,
          title: { text: data.label, textStyle: { color: '#e8eaed', fontSize: 14 } },
          xAxis: { name: 'Business Value', axisLabel: { color: '#9aa0a6' }, nameTextStyle: { color: '#9aa0a6' } },
          yAxis: { name: 'Technical Fit', axisLabel: { color: '#9aa0a6' }, nameTextStyle: { color: '#9aa0a6' } },
          series: [{
            type: 'scatter',
            symbolSize: (val: number[]) => val[2] * 15,
            data: points.map(p => ({ name: p.name, value: p.value })),
            itemStyle: { opacity: 0.8 },
            label: { show: true, formatter: '{b}', position: 'top', color: '#9aa0a6', fontSize: 10 },
          }],
        }
      }

      case 'radar': {
        const indicators = (d.indicators as { name: string; max: number }[]) ?? []
        const series = (d.series as { name: string; value: number[] }[]) ?? []
        return {
          ...base,
          title: { text: data.label, textStyle: { color: '#e8eaed', fontSize: 14 } },
          radar: {
            indicator: indicators,
            axisName: { color: '#9aa0a6' },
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
          title: { text: data.label, textStyle: { color: '#e8eaed', fontSize: 14 } },
          xAxis: { type: 'category', data: categories, axisLabel: { color: '#9aa0a6', rotate: 30 } },
          yAxis: { type: 'value', axisLabel: { color: '#9aa0a6' } },
          series: [{
            type: 'bar',
            data: values,
            itemStyle: { borderRadius: [4, 4, 0, 0] },
          }],
        }
      }

      case 'pie': {
        const dist = (d.status_distribution as Record<string, number>) ??
                     (d.type_distribution as Record<string, number>) ?? {}
        const pieData = Object.entries(dist).map(([name, value]) => ({ name, value }))
        return {
          ...base,
          title: { text: data.label, textStyle: { color: '#e8eaed', fontSize: 14 } },
          series: [{
            type: 'pie',
            radius: ['40%', '70%'],
            data: pieData,
            label: { color: '#e8eaed' },
            itemStyle: { borderColor: '#14161a', borderWidth: 2 },
          }],
        }
      }

      case 'treemap': {
        const treeData = (d.data as { name: string; value: number; path: string[] }[]) ?? []
        return {
          ...base,
          title: { text: data.label, textStyle: { color: '#e8eaed', fontSize: 14 } },
          series: [{
            type: 'treemap',
            data: treeData.map(t => ({ name: t.name, value: t.value })),
            label: { color: '#e8eaed' },
            breadcrumb: { show: false },
          }],
        }
      }

      case 'graph': {
        const nodes = (d.nodes as { id: string; name: string; type: string }[]) ?? []
        const links = (d.links as { source: string; target: string }[]) ?? []
        return {
          ...base,
          title: { text: data.label, textStyle: { color: '#e8eaed', fontSize: 14 } },
          series: [{
            type: 'graph',
            layout: 'circular',
            circular: { rotateLabel: true },
            data: nodes.map(n => ({ id: n.id, name: n.name, symbolSize: 30 })),
            links: links,
            label: { show: true, color: '#9aa0a6', fontSize: 10 },
            lineStyle: { color: '#4c8bf5', opacity: 0.5 },
            itemStyle: { color: '#4c8bf5' },
          }],
        }
      }

      case 'gantt': {
        // Gantt als einfache Bar-Chart mit Zeitachse
        const categories = (d.categories as string[]) ?? []
        const values = (d.values as number[]) ?? []
        return {
          ...base,
          title: { text: `${data.label} (Timeline)`, textStyle: { color: '#e8eaed', fontSize: 14 } },
          xAxis: { type: 'category', data: categories, axisLabel: { color: '#9aa0a6', rotate: 30 } },
          yAxis: { type: 'value', name: 'Tage', axisLabel: { color: '#9aa0a6' } },
          series: [{
            type: 'bar',
            data: values,
            itemStyle: { color: '#4c8bf5', borderRadius: [4, 4, 0, 0] },
          }],
        }
      }

      case 'table':
      default: {
        // Summary-Tabelle für nicht implementierte Chart-Typen
        const stats = (d.stats as Record<string, number>) ?? {}
        const statusDist = (d.status_distribution as Record<string, number>) ?? {}
        const typeDist = (d.type_distribution as Record<string, number>) ?? {}
        return {
          ...base,
          title: { text: data.label, textStyle: { color: '#e8eaed', fontSize: 14 } },
          // Für Table-Rendering: wir machen ein einfaches Bar-Chart der Statistiken
          xAxis: { type: 'category', data: Object.keys(stats), axisLabel: { color: '#9aa0a6' } },
          yAxis: { type: 'value', axisLabel: { color: '#9aa0a6' } },
          series: [{
            type: 'bar',
            data: Object.values(stats),
            itemStyle: { borderRadius: [4, 4, 0, 0] },
          }],
          // Zusätzliche Daten für die HTML-Tabelle
          _tableData: { stats, statusDist, typeDist },
        }
      }
    }
  }, [data])

  if (!data && loading) return <div style={{ padding: 28, color: '#9aa0a6' }}>Lade Report…</div>
  if (fehler) return <div style={{ padding: 28, color: '#ef4444' }}>Fehler: {fehler}</div>
  if (!data) return <div style={{ padding: 28, color: '#9aa0a6' }}>Keine Daten</div>

  const tableData = (option as Record<string, unknown>)._tableData as
    { stats: Record<string, number>; statusDist: Record<string, number>; typeDist: Record<string, number> } | undefined

  return (
    <div style={{ display: 'flex', flexDirection: 'column', height: '100%', overflow: 'hidden' }}>
      {/* Header */}
      <div style={{
        display: 'flex', alignItems: 'center', gap: 10, padding: '10px 16px',
        borderBottom: '1px solid #2a2e35', background: '#1a1d23',
      }}>
        <button
          type="button"
          onClick={onBack}
          style={{
            background: '#23262c', color: '#e8eaed', border: '1px solid #2a2e35',
            borderRadius: 6, padding: '5px 10px', fontSize: 12, cursor: 'pointer',
          }}
        >
          ← Zurück
        </button>
        <span style={{ fontSize: 14, fontWeight: 700, color: '#e8eaed' }}>
          {data.label}
        </span>
        <span style={{ fontSize: 11, color: '#6b7280' }}>
          {data.kategorie} · {data.chart_typ}
        </span>
        <span style={{ marginLeft: 'auto', display: 'flex', gap: 6 }}>
          <button
            type="button"
            title="Als PNG exportieren"
            style={{
              background: '#23262c', color: '#9aa0a6', border: '1px solid #2a2e35',
              borderRadius: 4, padding: '3px 8px', fontSize: 11, cursor: 'pointer',
            }}
            onClick={() => {
              const chart = document.querySelector('.echarts-for-react canvas') as HTMLCanvasElement | null
              if (!chart) return
              const link = document.createElement('a')
              link.download = `report-${data.report_id}.png`
              link.href = chart.toDataURL('image/png')
              link.click()
            }}
          >📥 PNG</button>
        </span>
      </div>

      <FilterHeader onFilterChange={setFilters} />

      {/* Chart */}
      <div style={{ flex: 1, minHeight: 0, padding: 16, overflow: 'auto' }}>
        {data.chart_typ === 'table' || !(option as any).series?.length ? (
          <div style={{ color: '#e8eaed', fontSize: 13 }}>
            <h3 style={{ marginTop: 0 }}>Zusammenfassung</h3>
            {tableData && (
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 20 }}>
                <div>
                  <h4 style={{ color: '#9aa0a6', fontSize: 12 }}>Statistiken</h4>
                  <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 12 }}>
                    <tbody>
                      {Object.entries(tableData.stats).map(([k, v]) => (
                        <tr key={k} style={{ borderBottom: '1px solid #2a2e35' }}>
                          <td style={{ padding: '6px 8px', color: '#9aa0a6' }}>{k}</td>
                          <td style={{ padding: '6px 8px', textAlign: 'right' }}>{v}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <div>
                  <h4 style={{ color: '#9aa0a6', fontSize: 12 }}>Status-Verteilung</h4>
                  <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 12 }}>
                    <tbody>
                      {Object.entries(tableData.statusDist).map(([k, v]) => (
                        <tr key={k} style={{ borderBottom: '1px solid #2a2e35' }}>
                          <td style={{ padding: '6px 8px', color: '#9aa0a6' }}>{k}</td>
                          <td style={{ padding: '6px 8px', textAlign: 'right' }}>{v}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </div>
        ) : (((option as any).series?.[0]?.data?.length ?? (option as any).series?.[0]?.value?.length ?? 0) === 0) ? (
          // B2-Fix: leere Report-Daten → sichtbarer Empty-State statt weißen
          // Canvas (BC-Map-Report zeigte bei falschem Workspace 0% bemalt).
          <div
            data-testid="report-empty-state"
            style={{
              display: 'flex', flexDirection: 'column', alignItems: 'center',
              justifyContent: 'center', gap: 8, height: '100%', minHeight: 300,
              color: '#9aa0a6', fontSize: 13,
            }}
          >
            <span style={{ fontSize: 34 }}>📭</span>
            <span style={{ fontWeight: 600, color: '#e8eaed' }}>Keine Daten für diesen Report</span>
            <span style={{ fontSize: 12, maxWidth: 420, textAlign: 'center', lineHeight: 1.5 }}>
              Es liegen keine passenden Objekte im aktiven Workspace vor
              (Filter: Lifecycle, Capability oder Time-Travel prüfen).
            </span>
          </div>
        ) : (
          <ReactECharts
            option={option}
            style={{ height: '100%', width: '100%', minHeight: 400 }}
            theme="dark"
            notMerge
          />
        )}
      </div>
    </div>
  )
}

// ------------------------------------------------------------------ Haupt-Komponente

export default function Reports({ workspaceId }: { workspaceId?: string }) {
  const [katalog, setKatalog] = useState<ReportKatalog | null>(null)
  const [loading, setLoading] = useState(true)
  const [fehler, setFehler] = useState('')
  const [aktiverReport, setAktiverReport] = useState<string | null>(null)
  const [suchbegriff, setSuchbegriff] = useState('')

  // Hash-Routing: #/reports/<id> → direkt den Report öffnen.
  // Hört auch auf hashchange, damit Navigation zwischen Katalog und Detail
  // ohne Komplett-Reload funktioniert (App.tsx rendert Reports nur einmal).
  useEffect(() => {
    const ausHashLesen = () => {
      const m = window.location.hash.match(/^#\/reports\/([a-z-]+)$/)
      setAktiverReport(m ? m[1] : null)
    }
    ausHashLesen()
    window.addEventListener('hashchange', ausHashLesen)
    return () => window.removeEventListener('hashchange', ausHashLesen)
  }, [])

  const laden = useCallback(async () => {
    setLoading(true)
    setFehler('')
    try {
      const res = await fetch('/api/eam/reports', {
        headers: { Authorization: `Bearer ${localStorage.getItem('ki-dev-token') ?? ''}` }
      })
      if (!res.ok) throw new Error(await res.text())
      setKatalog(await res.json())
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => { void laden() }, [laden])

  // Filterung VOR dem Early-Return (aktiverReport) — sonst rendert der
  // Viewer-Zweig weniger Hooks als der Katalog-Zweig → React-Fehler #300.
  const gefilterteKategorien = useMemo(() => {
    if (!katalog || !suchbegriff) return katalog?.kategorien ?? {}
    const result: Record<string, ReportKatalogEintrag[]> = {}
    const lower = suchbegriff.toLowerCase()
    Object.entries(katalog.kategorien).forEach(([kat, eintraege]) => {
      const gefiltert = eintraege.filter(e =>
        e.label.toLowerCase().includes(lower) ||
        e.beschreibung.toLowerCase().includes(lower) ||
        e.kategorie.toLowerCase().includes(lower)
      )
      if (gefiltert.length) result[kat] = gefiltert
    })
    return result
  }, [katalog, suchbegriff])

  // Wenn ein Report aktiv ist, Viewer anzeigen
  if (aktiverReport) {
    return (
      <div style={{
        display: 'flex', flexDirection: 'column', width: '100%', height: '100%',
        background: '#14161a', color: '#e8eaed',
      }}>
        <ReportViewer reportId={aktiverReport} workspaceId={workspaceId} onBack={() => {
          setAktiverReport(null)
          window.location.hash = '#/reports'
        }} />
      </div>
    )
  }

  // Katalog-Ansicht (gefilterteKategorien ist oben berechnet — vor dem Early-Return)

  return (
    <div style={{
      display: 'flex', flexDirection: 'column', width: '100%', height: '100%',
      background: '#14161a', color: '#e8eaed',
    }}>

      <div style={{
        display: 'flex', alignItems: 'center', gap: 10, padding: '12px 16px',
        borderBottom: '1px solid #2a2e35',
      }}>
        <span style={{ fontSize: 16, fontWeight: 700 }}>📈 EAM Reports</span>
        <span style={{ fontSize: 12, color: '#6b7280' }}>
          {katalog?.total ?? 0} Reports verfügbar
        </span>
        <input
          type="text"
          placeholder="🔍 Reports filtern (lokal)"
          value={suchbegriff}
          onChange={e => setSuchbegriff(e.target.value)}
          style={{
            marginLeft: 'auto',
            background: '#23262c', color: '#e8eaed', border: '1px solid #2a2e35',
            borderRadius: 6, padding: '6px 12px', fontSize: 12, width: 220,
          }}
        />
      </div>

      <FilterHeader onFilterChange={() => {}} />

      {loading && <div style={{ padding: 28, color: '#9aa0a6' }}>Lade Report-Katalog…</div>}
      {fehler && <div style={{ padding: 28, color: '#ef4444' }}>Fehler: {fehler}</div>}

      {!loading && !fehler && katalog && (
        <div style={{ flex: 1, overflow: 'auto', padding: 16 }}>
          {/* Personal Section */}
          <div style={{ marginBottom: 24 }}>
            <h3 style={{ fontSize: 13, color: '#9aa0a6', marginBottom: 8 }}>
              Personal Section
            </h3>
            <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap' }}>
              {['Shared with Me', 'Recently Used', 'My Reports', 'Favorites'].map(label => (
                <div
                  key={label}
                  style={{
                    background: '#1e2128', border: '1px solid #2a2e35', borderRadius: 8,
                    padding: '14px 16px', minWidth: 140, textAlign: 'center',
                    fontSize: 12, color: '#9aa0a6',
                  }}
                >
                  {label}
                  <div style={{ fontSize: 20, marginTop: 4, color: '#4c8bf5' }}>0</div>
                </div>
              ))}
            </div>
          </div>

          {/* Report-Kategorien */}
          {Object.entries(gefilterteKategorien).map(([kategorie, eintraege]) => (
            <div key={kategorie} style={{ marginBottom: 24 }}>
              <h3 style={{ fontSize: 13, color: '#9aa0a6', marginBottom: 8 }}>
                {kategorie} ({eintraege.length})
              </h3>
              <div style={{
                display: 'grid',
                gridTemplateColumns: 'repeat(auto-fill, minmax(240px, 1fr))',
                gap: 12,
              }}>
                {eintraege.map(e => (
                  <ReportKarte
                    key={e.id}
                    eintrag={e}
                    onClick={() => {
                      setAktiverReport(e.id)
                      window.location.hash = `#/reports/${e.id}`
                    }}
                  />
                ))}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
