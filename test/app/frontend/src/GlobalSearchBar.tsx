// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

/**
 * GlobalSearchBar (v005 Sprint 5) — Suchfeld fest im TopNav mit Live-Ergebnissen.
 *
 * Konzept (t_50ee55f6):
 * - Fest neben dem Workspace-Switcher, ~300px breit, expandiert bei Fokus auf 400px.
 * - Ctrl+K fokussiert das Feld (zusätzlich zur Command Palette Ctrl+Shift+K).
 * - Type-ahead: ab 2 Zeichen, debounce 200ms, GET /api/eam/search?q=... (Limit 10).
 * - Dropdown (absolute): Typ-Icon (23-Typen-Map), Name, Typ-Label + Layer.
 *   Sortiert top-down: Ebene 0 (Infra) → Ebene 1 (EAM) → Ebene 2 (KI).
 * - Keyboard: ↓/↑ bewegen Highlight, Enter → FullView (#/inventory/:type/:id),
 *   Esc → leeren + schließen. Klick auf Treffer → FullView.
 * - Ausßerhalb-Klick → Dropdown schließen. Loading-Spinner, "Keine Treffer".
 * - Keine Full Search Page — nur die Bar mit Dropdown.
 *
 * Props: workspaceId (Suchkontext) + optional onOeffnenNode-Override (für Views,
 * die eine FullView als Slide-Over statt Hash-Route öffnen — z.B. Inventory).
 */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { api, type EamSearchItem } from './api'

// ------------------------------------------------------------------ Icon-Map
// 23 kanonische Typen (konzept_julyve_005 Rev 2, identisch zu CommandPalette/
// Inventory) + Legacy-Slugs; Fallback: generisches Knoten-Icon.

const TYP_ICONS: Record<string, string> = {
  // Ebene 0 (Run Environment)
  RunEnvironment: '🖥️',
  // Ebene 1 (EAM Fact Sheets)
  Objective: '🎯', Application: '🟦', ITComponent: '🧩', Interface: '🟧',
  BusinessCapability: '💼', Process: '⚙️', TechnicalStack: '📚', Provider: '🏢',
  DataObject: '🗄️', ITArchitecture: '🏛️', UserGroup: '👥', Project: '📋',
  // Ebene 2 (TOGAF KI Execution)
  idee: '💡', attribut: '🏷️', konzept: '📐', design: '🎨', prozess: '⚙️',
  entscheidungstabelle: '📊', datenmodell: '🗂️', modul: '🧱', code: '💻', test: '🧪',
  // Legacy (v003-Slugs)
  application: '🟦', it_architecture: '🏛️', run_environment: '🖥️',
  data_object: '🗄️', interface: '🟧', technical_stack: '📚',
}

function typIcon(type: string): string {
  return TYP_ICONS[type] ?? '📦'
}

const TYP_LABELS: Record<string, string> = {
  RunEnvironment: 'Run Environment', Objective: 'Objective', Application: 'Application',
  ITComponent: 'IT Component', Interface: 'Interface', BusinessCapability: 'Business Capability',
  Process: 'Process', TechnicalStack: 'Technical Stack', Provider: 'Provider',
  DataObject: 'Data Object', ITArchitecture: 'IT Architecture', UserGroup: 'User Group',
  Project: 'Project',
}

function typLabel(type: string): string {
  return TYP_LABELS[type] ?? type
}

/** Layer → Display-Label ("Ebene 0 · Infra"). */
function layerLabel(layer: string | null | undefined): string {
  if (layer === 'LAYER_0_INFRA') return 'Ebene 0 · Infra'
  if (layer === 'LAYER_1_EAM') return 'Ebene 1 · EAM'
  if (layer === 'LAYER_2_EXECUTION') return 'Ebene 2 · KI'
  return layer ?? ''
}

// ------------------------------------------------------------------ Komponente

interface GlobalSearchBarProps {
  workspaceId: string
  /**
   * Optional: eigener Öffnen-Handler (z.B. Inventory öffnet FullView als
   * Slide-Over über das 'open-eam-node'-Event statt Hash-Wechsel). Ohne
   * Override navigiert die Bar per Hash → App.tsx rendert FullViewPage.
   */
  onOeffnenNode?: (item: EamSearchItem) => void
}

export default function GlobalSearchBar({ workspaceId, onOeffnenNode }: GlobalSearchBarProps) {
  const [query, setQuery] = useState('')
  const [fokus, setFokus] = useState(false)
  const [treffer, setTreffer] = useState<EamSearchItem[]>([])
  const [busy, setBusy] = useState(false)
  const [selIdx, setSelIdx] = useState(-1)
  const inputRef = useRef<HTMLInputElement>(null)
  const wrapRef = useRef<HTMLDivElement>(null)
  // AbortController-Ref: laufende Requests bei neuen Eingaben abbrechen.
  const abortRef = useRef<AbortController | null>(null)

  const dropdownOffen = fokus && query.trim().length >= 2

  // ---- Ctrl+K: Suchfeld fokussieren (global, zusätzlich zur Palette) ----
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.ctrlKey && !e.shiftKey && !e.altKey && !e.metaKey
          && (e.key === 'K' || e.key === 'k')) {
        e.preventDefault()
        inputRef.current?.focus()
        inputRef.current?.select()
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  // ---- Ausßerhalb-Klick: Dropdown schließen (Input-Fokus behalten) ----
  useEffect(() => {
    const onDown = (e: MouseEvent) => {
      if (wrapRef.current && !wrapRef.current.contains(e.target as Node)) setFokus(false)
    }
    document.addEventListener('mousedown', onDown)
    return () => document.removeEventListener('mousedown', onDown)
  }, [])

  // ---- Type-ahead: ab 2 Zeichen, debounce 200ms, previous request abort ----
  useEffect(() => {
    const q = query.trim()
    if (q.length < 2 || !fokus) {
      setTreffer([])
      setSelIdx(-1)
      setBusy(false)
      abortRef.current?.abort()
      return
    }
    const timer = window.setTimeout(() => {
      abortRef.current?.abort()
      const ctrl = new AbortController()
      abortRef.current = ctrl
      setBusy(true)
      api.eamSearchAbort(workspaceId, q, 10, ctrl.signal)
        .then((r) => {
          if (ctrl.signal.aborted) return
          setTreffer(r.items)
          setSelIdx(-1)
        })
        .catch((err) => {
          // Abort wirft DOMException 'AbortError' — das ist kein Suchfehler.
          if (ctrl.signal.aborted) return
          setTreffer([])
          setSelIdx(-1)
          console.warn('GlobalSearchBar: Suche fehlgeschlagen', err)
        })
        .finally(() => {
          if (!ctrl.signal.aborted) setBusy(false)
        })
    }, 200)
    return () => window.clearTimeout(timer)
  }, [query, workspaceId, fokus])

  // ---- Öffnen eines Treffers ----
  const oeffneTreffer = useCallback((item: EamSearchItem) => {
    setFokus(false)
    setQuery('')
    setTreffer([])
    setSelIdx(-1)
    if (onOeffnenNode) onOeffnenNode(item)
    // FullView-Route: #/inventory/:type/:id — der Hash-Router (App.tsx) parst
    // ausschließlich die ID, das Typ-Segment ist dekorativ.
    // Dogfood F1: Global Search als Herkunft signalisieren ('← Zurück' +
    // history.back() in der FullView), App.tsx lauscht auf dieses Event.
    else {
      try { window.dispatchEvent(new CustomEvent('ki-fullview-herkunft', { detail: 'search' })) } catch { /* egal */ }
      window.location.hash = `#/inventory/${encodeURIComponent(item.node_type)}/${item.id}`
    }
  }, [onOeffnenNode])

  // ---- Keyboard-Navigation im Dropdown ----
  const onKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Escape') {
      e.preventDefault()
      setQuery('')
      setTreffer([])
      setSelIdx(-1)
      setFokus(false)
      inputRef.current?.blur()
      return
    }
    if (!dropdownOffen || treffer.length === 0) return
    if (e.key === 'ArrowDown') {
      e.preventDefault()
      setSelIdx(i => (i + 1) % treffer.length)
    } else if (e.key === 'ArrowUp') {
      e.preventDefault()
      setSelIdx(i => (i <= 0 ? treffer.length - 1 : i - 1))
    } else if (e.key === 'Enter') {
      e.preventDefault()
      const idx = selIdx >= 0 ? selIdx : 0
      const item = treffer[idx]
      if (item) oeffneTreffer(item)
    }
  }

  // ---- Responsive: mobile → Icon-Button reduziert ----
  const [istMobil, setIstMobil] = useState(
    typeof window !== 'undefined' && window.matchMedia('(max-width: 900px)').matches)
  useEffect(() => {
    const mq = window.matchMedia('(max-width: 900px)')
    const onChange = () => setIstMobil(mq.matches)
    mq.addEventListener('change', onChange)
    return () => mq.removeEventListener('change', onChange)
  }, [])

  // Backend liefert bereits Layer-Sortierung (nlevel ASC) — hier nur defensiv
  // nochmal top-down sortieren, falls die API ohne Pfad liefert (NULLS LAST).
  const sortierteTreffer = useMemo(() => {
    const rank = (t: EamSearchItem) =>
      t.layer === 'LAYER_0_INFRA' ? 0 : t.layer === 'LAYER_1_EAM' ? 1 : 2
    return [...treffer].sort((a, b) => rank(a) - rank(b))
  }, [treffer])

  // Mobile: kompakter Icon-Button → Tippen auf Icon expandiert die Bar.
  if (istMobil) {
    return (
      <div ref={wrapRef} style={{ position: 'relative', marginLeft: 'auto' }}>
        <button
          type="button"
          data-testid="global-search-mobile-btn"
          title="Suche öffnen (Ctrl+K)"
          onClick={() => { setIstMobil(false); window.setTimeout(() => inputRef.current?.focus(), 30) }}
          style={{
            background: 'transparent', border: 'none', fontSize: 16,
            cursor: 'pointer', padding: '8px 10px', color: '#9aa0a6',
          }}
        >🔍</button>
      </div>
    )
  }

  return (
    <div
      ref={wrapRef}
      data-testid="global-search-bar"
      style={{ position: 'relative', marginLeft: 'auto' }}
    >
      <div style={{
        display: 'flex', alignItems: 'center', gap: 6,
        width: fokus ? 400 : 300,
        transition: 'width 140ms ease',
        background: '#1e2128',
        border: `1px solid ${fokus ? '#4c8bf5' : '#2a2e35'}`,
        borderRadius: 6, padding: '5px 10px',
      }}>
        <span style={{ fontSize: 13, color: '#6b7280' }}>🔍</span>
        <input
          ref={inputRef}
          data-testid="global-search-input"
          type="text"
          placeholder="Suche… (Ctrl+K)"
          aria-label="Globale EAM-Suche"
          value={query}
          onFocus={() => setFokus(true)}
          onChange={e => setQuery(e.target.value)}
          onKeyDown={onKeyDown}
          style={{
            flex: 1, minWidth: 0, background: 'transparent', border: 'none',
            outline: 'none', color: '#e8eaed', fontSize: 13,
            fontFamily: 'system-ui, sans-serif',
          }}
        />
        {busy && <span data-testid="global-search-spinner" style={{
          width: 12, height: 12, borderRadius: '50%',
          border: '2px solid #3d5175', borderTopColor: '#4c8bf5',
          display: 'inline-block', animation: 'gsbar-spin 0.8s linear infinite',
        }} />}
        {!busy && query && (
          <button
            type="button"
            title="Suche leeren (Esc)"
            onClick={() => { setQuery(''); setTreffer([]); setSelIdx(-1); inputRef.current?.focus() }}
            style={{
              background: 'transparent', border: 'none', color: '#6b7280',
              cursor: 'pointer', fontSize: 12, padding: 0, lineHeight: 1,
            }}
          >✕</button>
        )}
        {!query && (
          <span style={{
            fontSize: 10, color: '#6b7280', border: '1px solid #2a2e35',
            borderRadius: 3, padding: '1px 4px', whiteSpace: 'nowrap',
          }}>Ctrl K</span>
        )}
      </div>

      {/* ---- Dropdown ---- */}
      {dropdownOffen && (
        <div
          data-testid="global-search-dropdown"
          role="listbox"
          style={{
            position: 'absolute', top: 'calc(100% + 4px)', right: 0,
            width: 420, maxHeight: 420, overflowY: 'auto',
            background: '#1e2128', border: '1px solid #3d5175', borderRadius: 8,
            boxShadow: '0 8px 24px rgba(0,0,0,.5)', zIndex: 9000,
            padding: 4,
          }}
        >
          {busy && sortierteTreffer.length === 0 && (
            <div style={{ padding: '14px 12px', color: '#6b7280', fontSize: 13 }}>
              Suche…
            </div>
          )}
          {!busy && sortierteTreffer.length === 0 && (
            <div data-testid="global-search-leer" style={{
              padding: '14px 12px', color: '#6b7280', fontSize: 13,
            }}>Keine Treffer</div>
          )}
          {sortierteTreffer.map((t, i) => (
            <button
              key={t.id}
              type="button"
              role="option"
              aria-selected={i === selIdx}
              data-testid={`global-search-treffer-${i}`}
              onMouseEnter={() => setSelIdx(i)}
              onClick={() => oeffneTreffer(t)}
              style={{
                display: 'flex', alignItems: 'center', gap: 8, width: '100%',
                textAlign: 'left', padding: '8px 10px',
                background: i === selIdx ? '#23262c' : 'transparent',
                border: i === selIdx ? '1px solid #4c8bf5' : '1px solid transparent',
                borderRadius: 6, cursor: 'pointer', color: '#e8eaed', fontSize: 13,
                fontFamily: 'system-ui, sans-serif',
              }}
            >
              <span style={{ fontSize: 16 }}>{typIcon(t.node_type)}</span>
              <span style={{ flex: 1, minWidth: 0, overflow: 'hidden' }}>
                <span style={{ display: 'block', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                  {t.name}
                </span>
                <span style={{ display: 'block', fontSize: 11, color: '#9aa0a6', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                  {typLabel(t.node_type)}
                  {t.layer ? ` · ${layerLabel(t.layer)}` : ''}
                  {t.description ? ` — ${t.description.slice(0, 60)}` : ''}
                </span>
              </span>
              <span style={{ fontSize: 10, color: '#6b7280', whiteSpace: 'nowrap' }}>{t.status}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  )
}
