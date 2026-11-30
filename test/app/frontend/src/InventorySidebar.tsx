// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

/**
 * InventorySidebar (Sprint 2.1) — Filter-Facetten für das EAM Inventory.
 *
 * Zeigt Facetten (Type, Layer, Quality Seal, Owner, Hierarchy Level) mit
 * Trefferzahlen in Echtzeit. Klick auf einen Wert toggelt den Filter.
 */

import { useEffect, useState } from 'react'
import { api, type EamFacets } from './api'

export interface FilterState {
  type?: string
  layer?: string
  status?: string
  lxState?: string
  owner?: string
  hierarchyLevel?: string
  aiActRisk?: string
}

interface FacetGruppe {
  key: keyof FilterState
  label: string
  icon: string
  items: { value: string; count: number }[]
}

/** Trefferzahlen aus EamFacets in eine sortierte Liste überführen. */
function facettenZuListe(rec: Record<string, number>): { value: string; count: number }[] {
  return Object.entries(rec)
    .map(([value, count]) => ({ value, count }))
    .sort((a, b) => b.count - a.count)
}

/** Lesbares Label für Quality-Seal-State. */
function sealLabel(state: string): string {
  const map: Record<string, string> = {
    approved: '✅ Approved',
    draft: '📝 Draft',
    rejected: '❌ Rejected',
    broken: '🔧 Broken',
  }
  return map[state] ?? state
}

/** Lesbares Label für Layer. */
function layerLabel(layer: string): string {
  const map: Record<string, string> = {
    LAYER_0_INFRA: 'Ebene 0: Infrastruktur',
    LAYER_1_EAM: 'Ebene 1: EAM',
    LAYER_2_EXECUTION: 'Ebene 2: Execution',
  }
  return map[layer] ?? layer
}

export default function InventorySidebar({ filter, onFilterChange, workspaceId, width = 260 }: {
  filter: FilterState
  onFilterChange: (f: FilterState) => void
  workspaceId: string
  width?: number
}) {
  const [facets, setFacets] = useState<EamFacets | null>(null)
  const [loading, setLoading] = useState(false)
  const [fehler, setFehler] = useState('')

  useEffect(() => {
    let aktiv = true
    setLoading(true)
    api.eamFacets(workspaceId)
      .then((f) => { if (aktiv) { setFacets(f); setFehler('') } })
      .catch((e) => { if (aktiv) setFehler(e instanceof Error ? e.message : String(e)) })
      .finally(() => { if (aktiv) setLoading(false) })
    return () => { aktiv = false }
  }, [workspaceId])

  const gruppen: FacetGruppe[] = facets
    ? [
        {
          key: 'type',
          label: 'Type',
          icon: '🏷️',
          items: facettenZuListe(facets.by_type),
        },
        {
          key: 'layer',
          label: 'Layer',
          icon: '📚',
          items: facettenZuListe(facets.by_layer),
        },
        {
          key: 'lxState',
          label: 'Quality Seal',
          icon: '🔒',
          items: facettenZuListe(facets.by_quality_seal),
        },
        {
          key: 'owner',
          label: 'Owner',
          icon: '👤',
          items: facettenZuListe(facets.by_owner),
        },
        {
          key: 'aiActRisk',
          label: 'AI Act Risiko',
          icon: '🛡️',
          items: facets.by_ai_act_risk ? facettenZuListe(facets.by_ai_act_risk) : [],
        },
        {
          key: 'hierarchyLevel',
          label: 'Hierarchy Level',
          icon: '🌳',
          items: [
            { value: '0', count: facets.by_layer['LAYER_0_INFRA'] ?? 0 },
            { value: '1', count: facets.by_layer['LAYER_1_EAM'] ?? 0 },
            { value: '2', count: facets.by_layer['LAYER_2_EXECUTION'] ?? 0 },
          ],
        },
      ]
    : []

  const toggle = (key: keyof FilterState, value: string) => {
    const current = filter[key]
    if (current === value) {
      const next = { ...filter }
      delete next[key]
      onFilterChange(next)
    } else {
      onFilterChange({ ...filter, [key]: value })
    }
  }

  const istAktiv = (key: keyof FilterState, value: string) => filter[key] === value

  const labelFuer = (key: keyof FilterState, value: string): string => {
    if (key === 'lxState') return sealLabel(value)
    if (key === 'owner') {
      // B7-Fix: Owner-UUID mit Namen anzeigen (Backend resolves via by_owner_names);
      // ohne Mapping (alter Server) fällt es auf die UUID zurück.
      return facets?.by_owner_names?.[value] ?? value
    }
    if (key === 'layer') return layerLabel(value)
    return value
  }

  return (
    <div
      className="inventory-sidebar"
      style={{
        width,
        minWidth: 180,
        height: '100%',
        overflowY: 'auto',
        borderRight: '1px solid #2a2e35',
        background: '#14161a',
        padding: '12px 12px 24px',
        fontFamily: 'system-ui, sans-serif',
        userSelect: 'none',
      }}
    >
      <div style={{ fontSize: 13, fontWeight: 700, color: '#e8eaed', marginBottom: 16 }}>
        Filter
      </div>

      {loading && (
        <div style={{ fontSize: 12, color: '#9aa0a6', marginBottom: 8 }}>Lade Facetten…</div>
      )}
      {fehler && (
        <div style={{ fontSize: 12, color: '#f87171', marginBottom: 8 }}>{fehler}</div>
      )}

      {gruppen.map((g) => (
        <div key={g.key} style={{ marginBottom: 20 }}>
          <div
            style={{
              fontSize: 11,
              fontWeight: 700,
              color: '#9aa0a6',
              textTransform: 'uppercase',
              letterSpacing: '0.05em',
              marginBottom: 6,
              display: 'flex',
              alignItems: 'center',
              gap: 4,
            }}
          >
            <span>{g.icon}</span>
            <span>{g.label}</span>
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
            {g.items.map((item) => {
              const aktiv = istAktiv(g.key, item.value)
              return (
                <button
                  key={item.value}
                  type="button"
                  data-testid={`filter-${g.key}-${item.value}`}
                  aria-pressed={aktiv}
                  onClick={() => toggle(g.key, item.value)}
                  style={{
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'center',
                    padding: '5px 8px',
                    background: aktiv ? '#23262c' : 'transparent',
                    border: 'none',
                    borderRadius: 4,
                    color: aktiv ? '#4c8bf5' : '#e8eaed',
                    fontSize: 12,
                    cursor: 'pointer',
                    fontFamily: 'system-ui, sans-serif',
                    textAlign: 'left',
                  }}
                >
                  <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                    {labelFuer(g.key, item.value)}
                  </span>
                  <span
                    style={{
                      fontSize: 10,
                      color: aktiv ? '#4c8bf5' : '#9aa0a6',
                      background: aktiv ? 'rgba(76,139,245,0.15)' : 'rgba(154,160,166,0.12)',
                      borderRadius: 10,
                      padding: '1px 6px',
                      marginLeft: 6,
                      fontWeight: aktiv ? 700 : 400,
                    }}
                  >
                    {item.count}
                  </span>
                </button>
              )
            })}
            {g.items.length === 0 && !loading && (
              <div style={{ fontSize: 11, color: '#6b7280', padding: '4px 8px' }}>
                keine Einträge
              </div>
            )}
          </div>
        </div>
      ))}

      {/* Zurücksetzen */}
      {Object.keys(filter).length > 0 && (
        <button
          type="button"
          data-testid="filter-reset"
          onClick={() => onFilterChange({})}
          style={{
            width: '100%',
            marginTop: 8,
            padding: '6px 10px',
            background: '#23262c',
            border: '1px solid #2a2e35',
            borderRadius: 6,
            color: '#9aa0a6',
            fontSize: 12,
            cursor: 'pointer',
            fontFamily: 'system-ui, sans-serif',
          }}
        >
          Filter zurücksetzen
        </button>
      )}
    </div>
  )
}
