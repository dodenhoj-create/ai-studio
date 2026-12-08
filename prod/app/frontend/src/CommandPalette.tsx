// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

/**
 * CommandPalette (Sprint 2.2, v005 §9.2) - Globales Spotlight-Modal (Ctrl+Shift+K).
 *
 * Instant Hybrid Search ueber:
 *   - EAM Fact Sheets (/api/eam/search)
 *   - KI-Entwicklungsobjekte (/api/objekte - clientseitig gefiltert)
 *   - Reports (Katalog-Client-Filter)
 *   - Diagramme (statischer Katalog)
 * Quick Actions ("> ..." Prefix): new app, approve seal, blast radius, switch to studio.
 * Direct AI Prompting ("?" Prefix): Frage an den EA & AI Assistant (/api/more/assistant),
 * Antwort direkt im Modal.
 */

import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  api, authHeader, type EamSearchAntwort, type EamSearchItem, type Objekt,
  type ReportKatalogEintrag,
} from './api'

// ------------------------------------------------------------------ Typen

type TrefferArt = 'eam' | 'objekt' | 'report' | 'diagramm' | 'aktion' | 'ai'

interface PaletteTreffer {
  art: TrefferArt
  id: string
  titel: string
  untertitel: string
  icon: string
  /** Aktion beim Enter/Klick. */
  ausfuehren: () => void
}

interface PaletteAktion {
  id: string
  titel: string
  icon: string
  /** Fuehrt die Aktion ueber den Hash aus (Zieltabelle in App.tsx). */
  hash: string
  keyword: string
}

// ------------------------------------------------------------------ Konstanten

/** Quick Actions ("> ..." Prefix, §9.2). */
const QUICK_ACTIONS: PaletteAktion[] = [
  { id: 'new-app', titel: 'new app - Neuen Fact Sheet anlegen (Inventory)', icon: '🟦', hash: '#/inventory', keyword: 'new app' },
  { id: 'approve-seal', titel: 'approve seal - Quality-Seal-Verwaltung', icon: '✅', hash: '#/inventory', keyword: 'approve seal' },
  { id: 'blast-radius', titel: 'blast radius - Abhaengigkeits-Analyse', icon: '💥', hash: '#/diagrams', keyword: 'blast radius' },
  { id: 'switch-to-studio', titel: 'switch to studio - KI-Studio oeffnen', icon: '⚡', hash: '#', keyword: 'switch to studio' },
]

// Diagramm-Katalog (deckungsgleich mit Diagrams.tsx DIAGRAM_META)
const DIAGRAM_TREFFER: { id: string; titel: string; beschreibung: string; icon: string }[] = [
  { id: 'dataflow', titel: 'Data Flow Diagram', beschreibung: 'Schnittstellen-Datenfluss (Hybrid)', icon: '📊' },
  { id: 'freedraw', titel: 'Free Draw', beschreibung: 'Freies Zeichnen mit Fact-Sheet-Bindung', icon: '✏️' },
  { id: 'lucidchart', titel: 'Lucidchart Import', beschreibung: '.vsdx-Diagramm-Import', icon: '📥' },
  { id: 'hld', titel: 'HLD Blueprint', beschreibung: 'High-Level Design (Schichten)', icon: '🏛️' },
  { id: 'phoenix', titel: 'HLD Phoenix', beschreibung: 'As-Is vs. To-Be Vergleich', icon: '🔥' },
]

// ------------------------------------------------------------------ Props

export interface CommandPaletteProps {
  workspaceId: string
  offen: boolean
  onSchliessen: () => void
  /** EAM Fact Sheet oeffnen (FullView). */
  onOeffnenNode: (nodeId: string) => void
  /** Navigation (Hash-Wechsel). */
  onNavigate: (hash: string) => void
}

// ------------------------------------------------------------------ Datenhooks

/** KI-Objekte laden (einmal pro Oeffnen, clientseitig gefiltert). */
function nutzeObjekte(offen: boolean): Objekt[] {
  const [objekte, setObjekte] = useState<Objekt[]>([])
  useEffect(() => {
    if (!offen) return
    let aktiv = true
    fetch('/api/objekte', { headers: { ...authHeader() } })
      .then(r => (r.ok ? r.json() : []))
      .then((o: Objekt[]) => { if (aktiv) setObjekte(o) })
      .catch(() => { /* Palette funktioniert auch ohne KI-Objekte weiter */ })
    return () => { aktiv = false }
  }, [offen])
  return objekte
}

/** Report-Katalog laden (einmal pro Oeffnen). */
function nutzeReports(offen: boolean): ReportKatalogEintrag[] {
  const [reports, setReports] = useState<ReportKatalogEintrag[]>([])
  useEffect(() => {
    if (!offen) return
    let aktiv = true
    fetch('/api/eam/reports', { headers: authHeader() })
      .then(r => (r.ok ? r.json() : null))
      .then((k) => {
        if (!aktiv || !k?.kategorien) return
        const alle: ReportKatalogEintrag[] = []
        Object.values(k.kategorien as Record<string, ReportKatalogEintrag[]>).forEach(list => alle.push(...list))
        setReports(alle)
      })
      .catch(() => { /* optional */ })
    return () => { aktiv = false }
  }, [offen])
  return reports
}

/** AI-Antwort im Modal (Direct Prompting, "?" Prefix). */
function nutzeAiAntwort(): {
  aiFrage: string
  aiAntwort: string | null
  aiBusy: boolean
  aiFehler: string
  stelleFrage: (q: string) => void
} {
  const [aiFrage, setAiFrage] = useState('')
  const [aiAntwort, setAiAntwort] = useState<string | null>(null)
  const [aiBusy, setAiBusy] = useState(false)
  const [aiFehler, setAiFehler] = useState('')

  const stelleFrage = useCallback((q: string) => {
    if (!q) return
    setAiFrage(q)
    setAiAntwort(null)
    setAiBusy(true)
    setAiFehler('')
    fetch('/api/more/assistant', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...authHeader() },
      body: JSON.stringify({ query: q, kontext: 'command-palette' }),
    })
      .then(async r => {
        if (!r.ok) throw new Error(`${r.status}: ${await r.text()}`)
        return r.json()
      })
      .then((a: { antwort: string }) => { setAiAntwort(a.antwort); setAiBusy(false) })
      .catch((e) => { setAiFehler(e instanceof Error ? e.message : String(e)); setAiBusy(false) })
  }, [])

  return { aiFrage, aiAntwort, aiBusy, aiFehler, stelleFrage }
}

// ------------------------------------------------------------------ Hauptkomponente

export default function CommandPalette({ workspaceId, offen, onSchliessen, onOeffnenNode, onNavigate }: CommandPaletteProps) {
  const [query, setQuery] = useState('')
  const [selectedIdx, setSelectedIdx] = useState(0)
  const [eamTreffer, setEamTreffer] = useState<EamSearchItem[]>([])
  const [eamBusy, setEamBusy] = useState(false)
  const inputRef = useRef<HTMLInputElement>(null)

  const objekte = nutzeObjekte(offen)
  const reports = nutzeReports(offen)
  const ai = nutzeAiAntwort()

  // Fokus beim Oeffnen + Input-Reset
  useEffect(() => {
    if (offen) {
      setQuery('')
      setSelectedIdx(0)
      setEamTreffer([])
      const t = window.setTimeout(() => inputRef.current?.focus(), 30)
      return () => window.clearTimeout(t)
    }
  }, [offen])

  // EAM-Suche (debounced, nur wenn kein > / ? Prefix)
  useEffect(() => {
    if (!offen) return
    const istAi = query.trim().startsWith('?')
    const istAktion = query.trim().startsWith('>')
    if (istAi || istAktion || query.trim().length < 2) {
      setEamTreffer([])
      return
    }
    const timer = window.setTimeout(() => {
      setEamBusy(true)
      api.eamSearch(workspaceId, query.trim(), 8)
        .then((r: EamSearchAntwort) => { setEamTreffer(r.items) })
        .catch(() => { setEamTreffer([]) })
        .finally(() => setEamBusy(false))
    }, 150)
    return () => window.clearTimeout(timer)
  }, [query, workspaceId, offen])

  // ---------------- Trefferliste (alle Suchquellen + Aktionen) ----------------

  const treffer = useMemo<PaletteTreffer[]>(() => {
    const q = query.trim()
    // -------- Aktionen-Modus ("> ...")
    if (q.startsWith('>')) {
      const rest = q.slice(1).trim().toLowerCase()
      const gefiltert = QUICK_ACTIONS.filter(a =>
        !rest || a.keyword.includes(rest) || a.titel.toLowerCase().includes(rest))
      return gefiltert.map(a => ({
        art: 'aktion' as TrefferArt,
        id: a.id,
        titel: `> ${a.titel}`,
        untertitel: 'Quick Action',
        icon: a.icon,
        ausfuehren: () => onNavigate(a.hash),
      }))
    }

    // -------- AI-Modus ("? ...") - die Frage laeuft ueber Enter (AI-Panel), hier keine Treffer
    if (q.startsWith('?')) return []

    // -------- Hybrid-Search
    const out: PaletteTreffer[] = []
    const lower = q.toLowerCase()

    // Quick Actions zeigen (ungefiltert oder gefiltert)
    const aktionen = QUICK_ACTIONS.filter(a =>
      !lower || a.keyword.includes(lower) || a.titel.toLowerCase().includes(lower))
    aktionen.slice(0, 4).forEach(a => out.push({
      art: 'aktion', id: a.id, titel: `> ${a.titel}`, untertitel: 'Quick Action',
      icon: a.icon, ausfuehren: () => onNavigate(a.hash),
    }))

    // EAM Fact Sheets
    eamTreffer.forEach((n) => out.push({
      art: 'eam', id: n.id, titel: n.name,
      untertitel: `EAM · ${n.node_type}`,
      icon: typIconPalette(n.node_type),
      ausfuehren: () => onOeffnenNode(n.id),
    }))

    // KI-Entwicklungsobjekte (clientseitig)
    objekte
      .filter(o => lower && (o.title.toLowerCase().includes(lower) || o.beschreibung.toLowerCase().includes(lower)))
      .slice(0, 4)
      .forEach(o => out.push({
        art: 'objekt', id: o.id, titel: o.title,
        untertitel: `KI-Studio · ${o.type} · ${o.status}`,
        icon: typIconPalette(o.type),
        ausfuehren: () => onNavigate(`#/projekt/${o.id}`),
      }))

    // Reports
    reports
      .filter(r => lower && (r.label.toLowerCase().includes(lower) || r.beschreibung.toLowerCase().includes(lower)))
      .slice(0, 3)
      .forEach(r => out.push({
        art: 'report', id: r.id, titel: r.label,
        untertitel: `Report · ${r.kategorie}`,
        icon: r.icon || '📈',
        ausfuehren: () => onNavigate(`#/reports/${r.id}`),
      }))

    // Diagramme
    DIAGRAM_TREFFER
      .filter(d => lower && (d.titel.toLowerCase().includes(lower) || d.beschreibung.toLowerCase().includes(lower)))
      .slice(0, 2)
      .forEach(d => out.push({
        art: 'diagramm', id: d.id, titel: d.titel,
        untertitel: `Diagramm · ${d.beschreibung}`,
        icon: d.icon,
        ausfuehren: () => onNavigate('#/diagrams'),
      }))

    // AI-Prompt-Zeile als letzter Eintrag (Enter/Klick schickt die Frage)
    if (lower.length >= 2) {
      out.push({
        art: 'ai', id: 'ai-ask', titel: `→ "${q}" an den EA & AI Assistant stellen`,
        untertitel: 'Assistant antwortet direkt hier im Modal (Alternative: ? Prefix)',
        icon: '✨',
        ausfuehren: () => ai.stelleFrage(q),
      })
    }
    return out
  }, [query, eamTreffer, objekte, reports, onNavigate, onOeffnenNode, ai])

  // Auswahl-Reset bei Query-Wechsel
  useEffect(() => { setSelectedIdx(0) }, [query])

  // ESC global behandeln (Window-Listener) — funktioniert unabhängig vom
  // Fokus (Playwright/IME/Tab-Wechsel können den Input-Fokus verlieren).
  useEffect(() => {
    if (!offen) return
    const onWinKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.stopPropagation()
        onSchliessen()
      }
    }
    window.addEventListener('keydown', onWinKey, true)
    return () => window.removeEventListener('keydown', onWinKey, true)
  }, [offen, onSchliessen])

  const oeffnen = useCallback((t: PaletteTreffer) => {
    if (t.art === 'ai') {
      ai.stelleFrage(query.trim())
      return
    }
    t.ausfuehren()
    onSchliessen()
  }, [ai, query, onSchliessen])

  const onKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Escape') {
      onSchliessen()
      return
    }
    if (e.key === 'ArrowDown') {
      e.preventDefault()
      setSelectedIdx(i => Math.min(i + 1, Math.max(treffer.length - 1, 0)))
    }
    if (e.key === 'ArrowUp') {
      e.preventDefault()
      setSelectedIdx(i => Math.max(i - 1, 0))
    }
    if (e.key === 'Enter') {
      const q = query.trim()
      // Frage absetzen - auch wenn die Trefferliste leer ist (AI-Modus)
      if (q.startsWith('?')) {
        ai.stelleFrage(q.slice(1).trim())
        return
      }
      if (treffer[selectedIdx]) oeffnen(treffer[selectedIdx])
    }
  }

  if (!offen) return null

  const istAiModus = query.trim().startsWith('?')

  return (
    <div
      data-testid="command-palette"
      style={{
        position: 'fixed', inset: 0, zIndex: 2000,
        display: 'flex', alignItems: 'flex-start', justifyContent: 'center',
        paddingTop: '10vh', background: 'rgba(0,0,0,0.5)',
        fontFamily: 'system-ui, sans-serif',
      }}
      onClick={(e) => { if (e.target === e.currentTarget) onSchliessen() }}
    >
      <div
        style={{
          width: 640, maxWidth: '90vw', background: '#1e2128',
          border: '1px solid #2a2e35', borderRadius: 12, overflow: 'hidden',
          boxShadow: '0 8px 40px rgba(0,0,0,0.5)',
        }}
      >
        {/* Input */}
        <div style={{ padding: '14px 18px', borderBottom: '1px solid #2a2e35', display: 'flex', alignItems: 'center', gap: 10 }}>
          <span style={{ fontSize: 14, color: '#6b7280' }}>{istAiModus ? '✨' : '🔍'}</span>
          <input
            ref={inputRef}
            data-testid="command-palette-input"
            type="text"
            placeholder="Suche…  ( > Aktionen  ·  ? Assistant fragen )"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={onKeyDown}
            style={{
              flex: 1, background: 'transparent', border: 'none', color: '#e8eaed',
              fontSize: 15, outline: 'none', fontFamily: 'system-ui, sans-serif',
            }}
          />
        </div>

        {/* AI-Antworten (Direct Prompting, "?" Prefix) */}
        {istAiModus && (
          <div data-testid="palette-ai" style={{ borderBottom: '1px solid #2a2e35', padding: '12px 18px' }}>
            {!ai.aiBusy && !ai.aiAntwort && !ai.aiFehler && (
              <div style={{ fontSize: 12, color: '#9aa0a6' }}>
                Frage absetzen mit ↵ - der EA &amp; AI Assistant antwortet hier im Modal.
              </div>
            )}
            {ai.aiBusy && <div style={{ fontSize: 12, color: '#9aa0a6' }}>Assistant denkt…</div>}
            {ai.aiFehler && <div style={{ fontSize: 12, color: '#f87171' }}>Fehler: {ai.aiFehler}</div>}
            {ai.aiAntwort && (
              <div style={{ fontSize: 13, color: '#e8eaed', lineHeight: 1.5, whiteSpace: 'pre-wrap', maxHeight: '40vh', overflowY: 'auto' }}>
                <div style={{ fontSize: 10, color: '#8b5cf6', marginBottom: 6, textTransform: 'uppercase', letterSpacing: '0.05em' }}>
                  EA &amp; AI Assistant - zu „{ai.aiFrage}“
                </div>
                {ai.aiAntwort}
              </div>
            )}
          </div>
        )}

        {/* Kein Treffer */}
        {!istAiModus && query.trim().length >= 2 && !eamBusy && treffer.length === 0 && (
          <div style={{ padding: '10px 18px', fontSize: 13, color: '#9aa0a6' }}>
            Keine Treffer für „{query}“
          </div>
        )}

        {/* Ergebnisse */}
        {treffer.length > 0 && (
          <div style={{ maxHeight: '48vh', overflowY: 'auto' }}>
            {treffer.map((t, idx) => (
              <div
                key={`${t.art}-${t.id}`}
                data-testid={`palette-treffer-${t.art}-${t.id}`}
                onClick={() => oeffnen(t)}
                onMouseEnter={() => setSelectedIdx(idx)}
                style={{
                  padding: '9px 18px', cursor: 'pointer',
                  background: idx === selectedIdx ? '#23262c' : 'transparent',
                  borderLeft: idx === selectedIdx ? '2px solid #4c8bf5' : '2px solid transparent',
                  display: 'flex', alignItems: 'center', gap: 10,
                }}
              >
                <span style={{ fontSize: 14 }}>{t.icon}</span>
                <div style={{ flex: 1, minWidth: 0 }}>
                  <div style={{ fontSize: 13, color: '#e8eaed', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                    {t.titel}
                  </div>
                  <div style={{ fontSize: 11, color: '#9aa0a6', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                    {t.untertitel}
                  </div>
                </div>
                <span
                  style={{
                    fontSize: 10, color: farbeArt(t.art),
                    background: `${farbeArt(t.art)}18`, borderRadius: 4, padding: '1px 6px',
                  }}
                >
                  {labelArt(t.art)}
                </span>
              </div>
            ))}
          </div>
        )}

        {/* Footer */}
        <div
          style={{
            padding: '8px 18px', borderTop: '1px solid #2a2e35', fontSize: 11,
            color: '#6b7280', display: 'flex', gap: 12,
          }}
        >
          <span>↑↓ navigieren</span>
          <span>↵ oeffnen</span>
          <span>&gt; Quick-Actions</span>
          <span>? Assistant fragen</span>
          <span>esc schließen</span>
        </div>
      </div>
    </div>
  )
}

// ------------------------------------------------------------------ Helfer

function typIconPalette(type: string): string {
  const map: Record<string, string> = {
    RunEnvironment: '🖥️', Objective: '🎯', Application: '🟦', ITComponent: '🧩',
    Interface: '🟧', BusinessCapability: '💼', Process: '⚙️', TechnicalStack: '📚',
    Provider: '🏢', DataObject: '🗄️', ITArchitecture: '🏛️', UserGroup: '👥',
    Project: '📋', idee: '💡', konzept: '📐', design: '🎨',
    modul: '🧱', code: '💻', test: '🧪', attribut: '🏷️', prozess: '⚙️',
    entscheidungstabelle: '📊', datenmodell: '🗂️',
  }
  return map[type] ?? '📦'
}

function labelArt(art: TrefferArt): string {
  switch (art) {
    case 'eam': return 'EAM'
    case 'objekt': return 'KI-Studio'
    case 'report': return 'Report'
    case 'diagramm': return 'Diagramm'
    case 'aktion': return 'Aktion'
    case 'ai': return 'AI'
  }
}

function farbeArt(art: TrefferArt): string {
  switch (art) {
    case 'eam': return '#4c8bf5'
    case 'objekt': return '#8b5cf6'
    case 'report': return '#22c55e'
    case 'diagramm': return '#06b6d4'
    case 'aktion': return '#f59e0b'
    case 'ai': return '#ec4899'
  }
}
