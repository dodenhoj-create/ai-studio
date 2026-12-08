// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

/**
 * SpaltenPanel (Sprint Table View, t_9aeca3cf) — Field Chooser der Inventory-Tabelle.
 *
 * Slide-over Panel mit ALLEN verfügbaren Spalten, gruppiert nach Kategorie
 * (Grunddaten, Lifecycle, Ownership, Identität). Checkbox pro Feld → Spalte
 * ein/ausblenden. Drag & Drop (native HTML5-DnD, keine Extra-Dependency)
 * ordnet die Spalten um. Eine Spalte ist immer sichtbar + fixiert (Name).
 *
 * Konfiguration persistiert per-Workspace in localStorage
 * (Key: eam_inventory_columns_<workspaceId>).
 */

import { useEffect, useRef, useState } from 'react'

/** Eine Tabellen-Spalte der Inventory-Ansicht. */
export interface SpaltenDef {
  /** Spalten-ID (EamNode-Feld bzw. synthetisch: typ_icon, ownership, layer, id). */
  id: string
  /** Lesbares Label für Panel + Tabellenheader. */
  label: string
  /** Gruppe im Field Chooser. */
  gruppe: string
  /** Server-Sortier-Schlüssel (Backend-Whitelist); undefined = nicht sortierbar. */
  sortKey?: 'name' | 'node_type' | 'lx_state' | 'status' | 'completion_score'
  /** Spalte sichtbar? (undefined = true) */
  visible?: boolean
  /** Filter-Typ der Filter-Row. */
  filterType?: 'none' | 'text' | 'enum'
  /** Enum-Optionen (statisch) für filterType 'enum'. */
  enumOptionen?: string[]
  /** Enum-Filter bedient einen Sidebar-Parameter (server-seitig). */
  sidebarKey?: 'type' | 'lxState' | 'status' | 'layer'
}

/** Alle verfügbaren Spalten, gruppiert (LeanIX Field Chooser-Parität). */
export const SPALTEN_KATEGORIEN = ['Grunddaten', 'Lifecycle', 'Ownership', 'Identität'] as const

/** Default-Sichtbarkeit + Reihenfolge (Task-Vorgabe). */
/** Enum-Optionen der Filter-Dropdowns (Tabellen-Filterzeile). */
export const SPALTEN_ENUMS = {
  node_type: ['Application', 'BusinessCapability', 'DataObject', 'Interface',
    'ITComponent', 'Provider', 'RunEnvironment', 'Objective', 'Process',
    'TechnicalStack', 'ITArchitecture', 'UserGroup', 'Project'],
  status: ['PLAN', 'PHASE_IN', 'ACTIVE', 'PHASE_OUT', 'END_OF_LIFE',
    'BOARD_DRAFT', 'BOARD_PRESENTATION', 'BOARD_APPROVED',
    'BOARD_APPROVED_WITH_CONDITIONS', 'BOARD_REJECTED',
    'BOARD_IMPLEMENTED', 'BOARD_VERIFIED', 'AI_GENERATING', 'AI_REFINED',
    'ET_VALIDATED', 'TEST_PASSED', 'TEST_FAILED', 'DEPLOYED_PRODUCTION'],
  lx_state: ['DRAFT', 'APPROVED', 'REJECTED', 'BROKEN'],
  layer: ['LAYER_0_INFRA', 'LAYER_1_EAM', 'LAYER_2_EXECUTION'],
} as const

/** Default-Sichtbarkeit + Reihenfolge (Task-Vorgabe: Name, Type, Status,
 *  Owner, Business Criticality — AI-Act-Spalten entfallen bis t_b61098f8). */
export const DEFAULT_SPALTEN: SpaltenDef[] = [
  { id: 'typ_icon', label: '', gruppe: 'Grunddaten' },
  { id: 'name', label: 'Name', gruppe: 'Grunddaten', sortKey: 'name', filterType: 'text' },
  { id: 'node_type', label: 'Type', gruppe: 'Grunddaten', sortKey: 'node_type',
    filterType: 'enum', enumOptionen: [...SPALTEN_ENUMS.node_type], sidebarKey: 'type' },
  { id: 'description', label: 'Beschreibung', gruppe: 'Grunddaten', filterType: 'text' },
  { id: 'status', label: 'Lifecycle', gruppe: 'Lifecycle', sortKey: 'status',
    filterType: 'enum', enumOptionen: [...SPALTEN_ENUMS.status], sidebarKey: 'status' },
  { id: 'lx_state', label: 'Quality Seal', gruppe: 'Lifecycle', sortKey: 'lx_state',
    filterType: 'enum', enumOptionen: [...SPALTEN_ENUMS.lx_state], sidebarKey: 'lxState' },
  { id: 'completion_score', label: 'Completion', gruppe: 'Lifecycle',
    sortKey: 'completion_score' },
  { id: 'ownership', label: 'Ownership', gruppe: 'Ownership' },
  { id: 'layer', label: 'Layer', gruppe: 'Identität',
    filterType: 'enum', enumOptionen: [...SPALTEN_ENUMS.layer], sidebarKey: 'layer' },
  { id: 'category', label: 'Category', gruppe: 'Identität', filterType: 'text' },
  { id: 'id', label: 'ID', gruppe: 'Identität' },
]

const LS_PREFIX = 'eam_inventory_columns_'

/** Sichere Column-Liste: bekannte IDs in Klick-Reihenfolge; Name fix sichtbar. */
function normalisiere(rows: SpaltenDef[]): SpaltenDef[] {
  const bekannt = new Map(DEFAULT_SPALTEN.map((s) => [s.id, s]))
  const out: SpaltenDef[] = []
  for (const r of rows || []) {
    const def = bekannt.get(r.id)
    if (def && !out.some((x) => x.id === r.id)) out.push(def)
  }
  for (const d of DEFAULT_SPALTEN) {
    if (!out.some((x) => x.id === d.id)) out.push(d)
  }
  return out
}

/** Gespeicherte Konfiguration laden (per Workspace); Fallback: Default. */
export function ladeSpaltenKonfig(workspaceId: string): SpaltenDef[] {
  try {
    const raw = localStorage.getItem(LS_PREFIX + workspaceId)
    if (raw) {
      const rows = JSON.parse(raw) as SpaltenDef[]
      if (Array.isArray(rows) && rows.length > 0) return normalisiere(rows)
    }
  } catch {
    /* kaputtes JSON → Default */
  }
  return DEFAULT_SPALTEN.map((s) => ({ ...s }))
}

/** Konfiguration persistieren. */
export function speichereSpaltenKonfig(workspaceId: string, rows: SpaltenDef[]): void {
  try {
    localStorage.setItem(LS_PREFIX + workspaceId, JSON.stringify(rows))
  } catch {
    /* localStorage voll/gesperrt → ignorieren (Session bleibt funktional) */
  }
}

export default function SpaltenPanel({
  offen,
  onSchliessen,
  spalten,
  onChange,
  workspaceId,
}: {
  offen: boolean
  onSchliessen: () => void
  spalten: SpaltenDef[]
  onChange: (rows: SpaltenDef[]) => void
  workspaceId: string
}) {
  const [dragId, setDragId] = useState<string | null>(null)
  const [ueberId, setUeberId] = useState<string | null>(null)
  const dragHandleRef = useRef<HTMLDivElement | null>(null)

  // Persistenz bei Änderung (per Workspace, LeanIX-Parität)
  useEffect(() => {
    if (offen) return // erst speichern, wenn das Panel eine Änderung zeigt
    speichereSpaltenKonfig(workspaceId, spalten)
  }, [spalten, workspaceId, offen])

  if (!offen) return null

  const gruppiert = SPALTEN_KATEGORIEN.map((g) => ({
    gruppe: g,
    items: spalten.filter((s) => s.gruppe === g),
  }))

  const toggle = (id: string) => {
    if (id === 'name') return // Name fix sichtbar (Anker-Spalte)
    onChange(spalten.map((s) => (s.id === id ? { ...s, visible: !s.visible } : s)))
  }

  // Native HTML5-DnD: Ziehen in Reihenfolge-Liste des Panels
  const onDropAuf = (zielId: string) => {
    if (!dragId || dragId === zielId) return
    const from = spalten.findIndex((s) => s.id === dragId)
    const to = spalten.findIndex((s) => s.id === zielId)
    if (from < 0 || to < 0) return
    const rows = [...spalten]
    const [gezogen] = rows.splice(from, 1)
    rows.splice(to, 0, gezogen)
    onChange(rows)
    setDragId(null)
    setUeberId(null)
  }

  return (
    <div data-testid="spalten-panel" style={{ position: 'fixed', inset: 0, zIndex: 200 }}>
      {/* Backdrop */}
      <div
        onClick={onSchliessen}
        style={{ position: 'absolute', inset: 0, background: 'rgba(0,0,0,0.45)' }}
      />
      {/* Slide-over rechts */}
      <div
        style={{
          position: 'absolute',
          top: 0,
          right: 0,
          width: 300,
          height: '100%',
          background: '#1e2128',
          borderLeft: '1px solid #2a2e35',
          boxShadow: '-4px 0 24px rgba(0,0,0,0.4)',
          display: 'flex',
          flexDirection: 'column',
          fontFamily: 'system-ui, sans-serif',
        }}
      >
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            padding: '12px 14px',
            borderBottom: '1px solid #2a2e35',
          }}
        >
          <div style={{ fontSize: 13, fontWeight: 700, color: '#e8eaed' }}>
            Spalten konfigurieren
          </div>
          <button
            type="button"
            data-testid="spalten-panel-schliessen"
            onClick={onSchliessen}
            style={{ background: 'none', border: 'none', color: '#9aa0a6', fontSize: 15, cursor: 'pointer' }}
          >
            ✕
          </button>
        </div>

        <div style={{ flex: 1, overflowY: 'auto', padding: '10px 14px 24px' }}>
          <div style={{ fontSize: 11, color: '#6b7280', marginBottom: 12 }}>
            Checkbox = Spalte sichtbar · Ziehen am ≡ = Reihenfolge ändern
          </div>

          {gruppiert.map(({ gruppe, items }) =>
            items.length === 0 ? null : (
              <div key={gruppe} style={{ marginBottom: 16 }}>
                <div
                  style={{
                    fontSize: 10,
                    fontWeight: 700,
                    textTransform: 'uppercase',
                    letterSpacing: '0.06em',
                    color: '#6b7280',
                    marginBottom: 6,
                  }}
                >
                  {gruppe}
                </div>
                {items.map((s) => {
                  const idx = spalten.findIndex((x) => x.id === s.id)
                  return (
                    <div
                      key={s.id}
                      draggable={s.id !== 'name'}
                      onDragStart={() => setDragId(s.id)}
                      onDragOver={(e) => {
                        e.preventDefault()
                        setUeberId(s.id)
                      }}
                      onDragLeave={() => setUeberId((cur) => (cur === s.id ? null : cur))}
                      onDrop={() => onDropAuf(s.id)}
                      onDragEnd={() => {
                        setDragId(null)
                        setUeberId(null)
                      }}
                      data-testid={`spalten-zeile-${s.id}`}
                      style={{
                        display: 'flex',
                        alignItems: 'center',
                        gap: 8,
                        padding: '6px 8px',
                        borderRadius: 6,
                        marginBottom: 2,
                        background: ueberId === s.id && dragId !== s.id ? 'rgba(76,139,245,0.10)' : 'transparent',
                        border: ueberId === s.id && dragId !== s.id ? '1px dashed #4c8bf5' : '1px solid transparent',
                      }}
                    >
                      <span
                        ref={s.id === 'name' ? dragHandleRef : undefined}
                        style={{ color: s.id === 'name' ? '#3a3f47' : '#6b7280', fontSize: 12, cursor: s.id === 'name' ? 'default' : 'grab', userSelect: 'none' }}
                        title={s.id === 'name' ? 'Fixiert' : 'Zum Umordnen ziehen'}
                      >
                        ≡
                      </span>
                      <label style={{ display: 'flex', alignItems: 'center', gap: 8, flex: 1, cursor: 'pointer' }}>
                        <input
                          type="checkbox"
                          data-testid={`spalten-check-${s.id}`}
                          checked={s.visible !== false}
                          disabled={s.id === 'name'}
                          onChange={() => toggle(s.id)}
                        />
                        <span style={{ fontSize: 12.5, color: '#e8eaed' }}>{s.label || s.id}</span>
                      </label>
                      <span style={{ fontSize: 10, color: '#4a4f57', minWidth: 14, textAlign: 'right' }}>
                        {idx + 1}
                      </span>
                    </div>
                  )
                })}
              </div>
            ),
          )}
        </div>

        <div
          style={{
            borderTop: '1px solid #2a2e35',
            padding: '10px 14px',
            display: 'flex',
            gap: 8,
          }}
        >
          <button
            type="button"
            data-testid="spalten-zuruecksetzen"
            onClick={() => onChange(DEFAULT_SPALTEN.map((s) => ({ ...s })))}
            style={{
              flex: 1,
              background: '#23262c',
              border: '1px solid #2a2e35',
              borderRadius: 6,
              color: '#9aa0a6',
              fontSize: 12,
              padding: '7px 0',
              cursor: 'pointer',
            }}
          >
            Zurücksetzen
          </button>
          <button
            type="button"
            data-testid="spalten-uebernehmen"
            onClick={onSchliessen}
            style={{
              flex: 1,
              background: '#4c8bf5',
              border: '1px solid #4c8bf5',
              borderRadius: 6,
              color: '#0e1116',
              fontSize: 12,
              fontWeight: 700,
              padding: '7px 0',
              cursor: 'pointer',
            }}
          >
            Fertig
          </button>
        </div>
      </div>
    </div>
  )
}
