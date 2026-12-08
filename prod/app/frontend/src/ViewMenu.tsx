// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

/**
 * ViewMenu (Sprint Table View, t_9aeca3cf) — Gespeicherte Inventory-Views.
 *
 * Dropdown im Table-Header: Views laden / als View speichern (Eingabe des
 * Namens) / View löschen. Views kommen von GET /api/eam/views (pro User +
 * Workspace, Migration 0011) — Spalten/Filter/Sort in einem Rutsch.
 */

import { useEffect, useState } from 'react'
import { api } from './api'

/** Eine gespeicherte View (Serverformat, Migration 0011). */
export interface EamView {
  id: string
  name: string
  columns: Record<string, unknown>[]
  filters: Record<string, unknown>
  sort_state: Record<string, unknown>[]
  /** Volltext-Suchbegriff zum Zeitpunkt des Speicherns (Table-Filter). */
  q?: string
  created_at: string
  updated_at: string
}

/** Zufälliger, kollisionsarmer Farbton für View-Blips (LeanIX-Tag-Parität). */
function farbeFuerName(name: string): string {
  let h = 0
  for (let i = 0; i < name.length; i++) h = (h * 31 + name.charCodeAt(i)) >>> 0
  return `hsl(${h % 360} 55% 55%)`
}

export default function ViewMenu({
  offen,
  onSchliessen,
  workspaceId,
  onViewLaden,
  aktuellerState,
  views,
  onViewsGeaendert,
}: {
  offen: boolean
  onSchliessen: () => void
  workspaceId: string
  /** Klick auf eine View → Konfiguration an die Tabelle übergeben. */
  onViewLaden: (v: EamView) => void
  /** Derzeit aktiver Tabellen-State (wird beim Speichern serialisiert). */
  aktuellerState: { columns: Record<string, unknown>[]; filters: Record<string, unknown>; sort_state: Record<string, unknown>[] }
  views: EamView[]
  onViewsGeaendert: (views: EamView[]) => void
}) {
  const [neuName, setNeuName] = useState('')
  const [fehler, setFehler] = useState('')
  const [speichere, setSpeichere] = useState(false)

  // Views nachladen, wenn das Menü öffnet
  useEffect(() => {
    if (!offen) return
    let aktiv = true
    setFehler('')
    api.eamViewsList(workspaceId)
      .then((r) => {
        if (aktiv) onViewsGeaendert(r.views as EamView[])
      })
      .catch((e) => {
        if (aktiv) setFehler(e instanceof Error ? e.message : String(e))
      })
    return () => {
      aktiv = false
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [offen, workspaceId])

  if (!offen) return null

  const speichern = async () => {
    const name = neuName.trim()
    if (!name) {
      setFehler('Bitte einen View-Namen eingeben.')
      return
    }
    setSpeichere(true)
    setFehler('')
    try {
      await api.eamViewSpeichern(workspaceId, {
        name,
        columns: aktuellerState.columns,
        filters: aktuellerState.filters,
        sort_state: aktuellerState.sort_state,
      })
      const r = await api.eamViewsList(workspaceId)
      onViewsGeaendert(r.views as EamView[])
      setNeuName('')
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
    } finally {
      setSpeichere(false)
    }
  }

  const loeschen = async (v: EamView) => {
    setFehler('')
    try {
      await api.eamViewLoeschen(workspaceId, v.id)
      onViewsGeaendert(views.filter((x) => x.id !== v.id))
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
    }
  }

  return (
    <div data-testid="view-menu-popover" style={{ position: 'absolute', top: 44, right: 12, zIndex: 150 }}>
      <div
        style={{
          width: 280,
          background: '#1e2128',
          border: '1px solid #2a2e35',
          borderRadius: 8,
          boxShadow: '0 8px 24px rgba(0,0,0,0.5)',
          padding: 10,
          fontFamily: 'system-ui, sans-serif',
        }}
      >
        <div style={{ fontSize: 12, fontWeight: 700, color: '#e8eaed', marginBottom: 8 }}>
          Gespeicherte Views
        </div>

        {fehler && (
          <div style={{ fontSize: 11, color: '#f87171', marginBottom: 6 }} data-testid="view-menu-fehler">
            {fehler}
          </div>
        )}

        {views.length === 0 ? (
          <div style={{ fontSize: 11, color: '#6b7280', marginBottom: 8 }}>
            Noch keine Views gespeichert.
          </div>
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 2, marginBottom: 8, maxHeight: 220, overflowY: 'auto' }}>
            {views.map((v) => (
              <div
                key={v.id}
                style={{ display: 'flex', alignItems: 'center', gap: 6 }}
              >
                <span
                  aria-hidden
                  style={{
                    width: 8,
                    height: 8,
                    borderRadius: 2,
                    background: farbeFuerName(v.name),
                    flexShrink: 0,
                  }}
                />
                <button
                  type="button"
                  data-testid={`view-laden-${v.name}`}
                  title={`Spalten/Filter/Sort von "${v.name}" laden`}
                  onClick={() => {
                    onViewLaden(v)
                    onSchliessen()
                  }}
                  style={{
                    flex: 1,
                    textAlign: 'left',
                    background: 'transparent',
                    border: 'none',
                    color: '#e8eaed',
                    fontSize: 12,
                    padding: '5px 4px',
                    cursor: 'pointer',
                    borderRadius: 4,
                    overflow: 'hidden',
                    textOverflow: 'ellipsis',
                    whiteSpace: 'nowrap',
                  }}
                  onMouseEnter={(e) => {
                    e.currentTarget.style.background = '#23262c'
                  }}
                  onMouseLeave={(e) => {
                    e.currentTarget.style.background = 'transparent'
                  }}
                >
                  {v.name}
                </button>
                <button
                  type="button"
                  data-testid={`view-loeschen-${v.name}`}
                  title="View löschen"
                  onClick={() => void loeschen(v)}
                  style={{
                    background: 'transparent',
                    border: 'none',
                    color: '#6b7280',
                    fontSize: 12,
                    cursor: 'pointer',
                    padding: '4px 6px',
                  }}
                  onMouseEnter={(e) => {
                    e.currentTarget.style.color = '#f87171'
                  }}
                  onMouseLeave={(e) => {
                    e.currentTarget.style.color = '#6b7280'
                  }}
                >
                  🗑
                </button>
              </div>
            ))}
          </div>
        )}

        <div
          style={{
            borderTop: '1px solid #2a2e35',
            paddingTop: 8,
            display: 'flex',
            gap: 6,
          }}
        >
          <input
            type="text"
            data-testid="view-name-input"
            placeholder="View-Name…"
            value={neuName}
            onChange={(e) => setNeuName(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter') void speichern()
            }}
            style={{
              flex: 1,
              background: '#14161a',
              border: '1px solid #2a2e35',
              borderRadius: 6,
              color: '#e8eaed',
              fontSize: 12,
              padding: '6px 8px',
              outline: 'none',
            }}
          />
          <button
            type="button"
            data-testid="view-speichern-btn"
            disabled={speichere}
            onClick={() => void speichern()}
            style={{
              background: '#4c8bf5',
              border: '1px solid #4c8bf5',
              borderRadius: 6,
              color: '#0e1116',
              fontSize: 12,
              fontWeight: 700,
              padding: '6px 10px',
              cursor: speichere ? 'wait' : 'pointer',
              opacity: speichere ? 0.6 : 1,
            }}
          >
            {speichere ? '…' : 'Speichern'}
          </button>
        </div>
      </div>
    </div>
  )
}
