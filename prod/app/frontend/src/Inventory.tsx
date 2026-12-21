// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

/**
 * Inventory (Sprint 2.1) — EAM Inventory Frontend.
 *
 * Hauptkomponente: Tabelle (TanStack Table), Sidebar, FullView, CommandPalette,
 * Layer-Switch, "Set Your Role" Popover, Data Quality Insights Drawer.
 */

import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useIsMobile } from './hooks'
import {
  createColumnHelper,
  flexRender,
  getCoreRowModel,
  getFilteredRowModel,
  getSortedRowModel,
  useReactTable,
  type ColumnFiltersState,
  type SortingState,
} from '@tanstack/react-table'
import { api, type EamNode, type EamInventoryAntwort } from './api'
import InventorySidebar, { type FilterState } from './InventorySidebar'
import FullView from './FullView'
import SpaltenPanel, {
  type SpaltenDef,
  ladeSpaltenKonfig,
  speichereSpaltenKonfig,
} from './SpaltenPanel'
import ViewMenu, { type EamView } from './ViewMenu'

/** Alle 3 Ebenen (t_b3771271: Layer-Wechsler "Alle"-Zustand). */
const LAYER_ALLE = ['LAYER_0_INFRA', 'LAYER_1_EAM', 'LAYER_2_EXECUTION']

/** Lesbares Label für Layer. */
function layerLabel(layer: string): string {
  const map: Record<string, string> = {
    LAYER_0_INFRA: 'Ebene 0',
    LAYER_1_EAM: 'Ebene 1',
    LAYER_2_EXECUTION: 'Ebene 2',
  }
  return map[layer] ?? layer
}

/** Lesbares Label für Quality Seal. */
function sealMeta(state: string): { icon: string; farbe: string; text: string } {
  const map: Record<string, { icon: string; farbe: string; text: string }> = {
    approved: { icon: '✅', farbe: '#22c55e', text: 'Approved' },
    draft: { icon: '📝', farbe: '#3b82f6', text: 'Draft' },
    rejected: { icon: '❌', farbe: '#ef4444', text: 'Rejected' },
    broken: { icon: '🔧', farbe: '#f59e0b', text: 'Broken' },
  }
  return map[state?.toLowerCase()] ?? { icon: '❓', farbe: '#9aa0a6', text: state }
}

/** Type-Icon (alle 23 kanonischen Typen aus konzept_julyve_005 Rev 2 + Legacy). */
function typIcon(type: string): string {
  const map: Record<string, string> = {
    // Ebene 0 (Run Environment)
    RunEnvironment: '🖥️',
    // Ebene 1 (EAM Fact Sheets)
    Objective: '🎯',
    Application: '🟦',
    ITComponent: '🧩',
    Interface: '🟧',
    BusinessCapability: '💼',
    Process: '⚙️',
    TechnicalStack: '📚',
    Provider: '🏢',
    DataObject: '🗄️',
    ITArchitecture: '🏛️',
    UserGroup: '👥',
    Project: '📋',
    // Ebene 2 (TOGAF KI Execution)
    idee: '💡',
    attribut: '🏷️',
    konzept: '📐',
    design: '🎨',
    prozess: '⚙️',
    entscheidungstabelle: '📊',
    datenmodell: '🗂️',
    modul: '🧱',
    code: '💻',
    test: '🧪',
    // Legacy (v003-Slugs)
    application: '🟦',
    it_architecture: '🏛️',
    run_environment: '🖥️',
    data_object: '🗄️',
    interface: '🟧',
    technical_stack: '📚',
  }
  return map[type] ?? '📦'
}

/**
 * Lifecycle-Metadaten (Sprint 1.4, §2.2 polymorph): Farbe + Text je Klasse.
 * Klasse A (Temporal Asset), B (Structural), C (Governance Stage-Gate),
 * D (TOGAF State Machine) — die Klasse leitet sich aus dem Typ ab (Trigger-Mapping).
 */
function lifecycleMeta(type: string, status: string): { text: string; farbe: string; klasse: string } {
  const klasse = (
    ['RunEnvironment', 'Application', 'ITComponent', 'Interface', 'TechnicalStack', 'Provider', 'DataObject'].includes(type) ? 'A'
      : ['Objective', 'BusinessCapability', 'Process', 'UserGroup'].includes(type) ? 'B'
      : ['ITArchitecture', 'Project'].includes(type) ? 'C'
      : 'D'
  )
  const map: Record<string, { farbe: string; text: string }> = {
    // Klasse A (Temporal Asset, 5 Phasen)
    PLAN: { farbe: '#9aa0a6', text: 'Plan' },
    PHASE_IN: { farbe: '#3b82f6', text: 'Phase-In' },
    ACTIVE: { farbe: '#22c55e', text: 'Active' },
    PHASE_OUT: { farbe: '#f59e0b', text: 'Phase-Out' },
    END_OF_LIFE: { farbe: '#ef4444', text: 'End of Life' },
    // Klasse C (Governance Stage-Gate)
    BOARD_DRAFT: { farbe: '#9aa0a6', text: 'Board Draft' },
    BOARD_PRESENTATION: { farbe: '#3b82f6', text: 'Board Presentation' },
    BOARD_APPROVED: { farbe: '#22c55e', text: 'Board Approved' },
    BOARD_APPROVED_WITH_CONDITIONS: { farbe: '#a3e635', text: 'Approved w/ Conditions' },
    BOARD_REJECTED: { farbe: '#ef4444', text: 'Board Rejected' },
    BOARD_IMPLEMENTED: { farbe: '#06b6d4', text: 'Implemented' },
    BOARD_VERIFIED: { farbe: '#22c55e', text: 'Verified' },
    // Klasse D (TOGAF State Machine)
    AI_GENERATING: { farbe: '#8b5cf6', text: 'AI Generating' },
    AI_REFINED: { farbe: '#8b5cf6', text: 'AI Refined' },
    ET_VALIDATED: { farbe: '#3b82f6', text: 'ET Validated' },
    TEST_PASSED: { farbe: '#22c55e', text: 'Test Passed' },
    TEST_FAILED: { farbe: '#ef4444', text: 'Test Failed' },
    DEPLOYED_PRODUCTION: { farbe: '#22c55e', text: 'Deployed Prod' },
  }
  const m = map[status?.toUpperCase()] ?? { farbe: '#9aa0a6', text: status }
  return { ...m, klasse }
}

/** Kurz-ID (erste 8 Zeichen) für Tabellen-Zellen. */
function kurzId(id: string): string {
  return id.slice(0, 8) + '…'
}

// ------------------------------------------------------------------ Set Your Role

const OWNER_ROLLEN = [
  { id: 'business', label: 'Business Owner', icon: '💼', beschreibung: 'Verantwortlich für Geschäftsprozesse und Anforderungen' },
  { id: 'data', label: 'Data Owner', icon: '🗄️', beschreibung: 'Verantwortlich für Datenqualität und Governance' },
  { id: 'it', label: 'IT Owner', icon: '🖥️', beschreibung: 'Verantwortlich für technische Umsetzung und Betrieb' },
  { id: 'ai', label: 'AI Owner', icon: '🤖', beschreibung: 'Verantwortlich für KI-Modelle und AI Governance' },
] as const

function SetYourRolePopover({ offen, onSchliessen, rolle, onRolleWaehlen }: {
  offen: boolean
  onSchliessen: () => void
  rolle: string | null
  onRolleWaehlen: (r: string) => void
}) {
  if (!offen) return null
  return (
    <div
      data-testid="set-your-role-popover"
      style={{
        position: 'absolute',
        top: 48,
        right: 16,
        background: '#1e2128',
        border: '1px solid #2a2e35',
        borderRadius: 8,
        padding: '12px',
        zIndex: 100,
        width: 260,
        boxShadow: '0 4px 20px rgba(0,0,0,0.4)',
        fontFamily: 'system-ui, sans-serif',
      }}
    >
      <div style={{ fontSize: 13, fontWeight: 700, color: '#e8eaed', marginBottom: 8 }}>
        Rolle festlegen
      </div>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
        {OWNER_ROLLEN.map((r) => (
          <button
            key={r.id}
            type="button"
            data-testid={`role-${r.id}`}
            onClick={() => {
              onRolleWaehlen(r.id)
              onSchliessen()
            }}
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: 10,
              padding: '8px 10px',
              background: rolle === r.id ? 'rgba(76,139,245,0.12)' : 'transparent',
              border: rolle === r.id ? '1px solid #4c8bf5' : '1px solid transparent',
              borderRadius: 6,
              color: '#e8eaed',
              fontSize: 13,
              cursor: 'pointer',
              textAlign: 'left',
              fontFamily: 'system-ui, sans-serif',
            }}
          >
            <span style={{ fontSize: 16 }}>{r.icon}</span>
            <div>
              <div style={{ fontWeight: rolle === r.id ? 700 : 400 }}>{r.label}</div>
              <div style={{ fontSize: 11, color: '#9aa0a6' }}>{r.beschreibung}</div>
            </div>
          </button>
        ))}
      </div>
    </div>
  )
}

// ------------------------------------------------------------------ Data Quality Insights

function DataQualityInsights({ offen, onSchliessen, items }: {
  offen: boolean
  onSchliessen: () => void
  items: EamNode[]
}) {
  if (!offen) return null

  // Schnelle Metriken
  const total = items.length
  const ohneBeschreibung = items.filter((i) => !i.description || i.description.trim().length < 10).length
  const ohneOwner = items.filter(
    (i) => !i.business_owner_id && !i.data_owner_id && !i.it_owner_id && !i.ai_owner_id,
  ).length
  const ohneSeal = items.filter((i) => i.lx_state === 'draft' || !i.lx_state).length
  const lowCompletion = items.filter((i) => i.completion_score < 0.5).length

  const metriken = [
    { label: 'Ohne Beschreibung', wert: ohneBeschreibung, icon: '📝' },
    { label: 'Ohne Owner', wert: ohneOwner, icon: '👤' },
    { label: 'Draft / kein Seal', wert: ohneSeal, icon: '🔒' },
    { label: 'Completion < 50%', wert: lowCompletion, icon: '📊' },
  ]

  return (
    <div
      data-testid="data-quality-drawer"
      style={{
        position: 'absolute',
        bottom: 0,
        left: 0,
        right: 0,
        height: 120,
        background: '#1e2128',
        borderTop: '1px solid #2a2e35',
        zIndex: 50,
        display: 'flex',
        alignItems: 'center',
        gap: 16,
        padding: '0 20px',
        fontFamily: 'system-ui, sans-serif',
      }}
    >
      <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
        <span style={{ fontSize: 18 }}>📊</span>
        <div>
          <div style={{ fontSize: 13, fontWeight: 700, color: '#e8eaed' }}>Datenqualität</div>
          <div style={{ fontSize: 11, color: '#9aa0a6' }}>{total} Objekte geladen</div>
        </div>
      </div>
      <div style={{ display: 'flex', gap: 12, flex: 1 }}>
        {metriken.map((m) => (
          <div
            key={m.label}
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: 6,
              background: '#23262c',
              borderRadius: 6,
              padding: '8px 12px',
            }}
          >
            <span style={{ fontSize: 14 }}>{m.icon}</span>
            <div>
              <div style={{ fontSize: 16, fontWeight: 700, color: m.wert > 0 ? '#f59e0b' : '#22c55e' }}>
                {m.wert}
              </div>
              <div style={{ fontSize: 10, color: '#9aa0a6' }}>{m.label}</div>
            </div>
          </div>
        ))}
      </div>
      <button
        type="button"
        onClick={onSchliessen}
        style={{
          background: 'transparent',
          border: 'none',
          color: '#9aa0a6',
          fontSize: 16,
          cursor: 'pointer',
          padding: 4,
        }}
      >
        ✕
      </button>
    </div>
  )
}

// ------------------------------------------------------------------ Inventory

const FS_LAYER_2_TYPEN = [
  'idee', 'attribut', 'konzept', 'design', 'prozess',
  'entscheidungstabelle', 'datenmodell', 'modul', 'code', 'test',
] as const

/** Type-Optionen je Layer (Backend layer_map, eam.py post_node). */
const FS_TYPEN_PRO_LAYER: Record<string, { type: string; icon: string }[]> = {
  LAYER_0_INFRA: [{ type: 'RunEnvironment', icon: '🖥️' }],
  LAYER_1_EAM: (
    ['Objective', 'Application', 'ITComponent', 'Interface', 'BusinessCapability',
      'Process', 'TechnicalStack', 'Provider', 'DataObject', 'ITArchitecture',
      'UserGroup', 'Project']
      .map(t => ({ type: t, icon: typIcon(t) }))
  ),
  LAYER_2_EXECUTION: FS_LAYER_2_TYPEN.map(t => ({ type: t, icon: typIcon(t) })),
}

/** Quality Seal (lx_state) — beim Create fixiert: DB-Default 'DRAFT'
 *  (workspace_schema_template.sql Z.36), kein Create-Parameter. */

/**
 * Dialog/Modal: Neues Fact Sheet anlegen (t_1231b786).
 * POST /api/eam/nodes — Layer/Type-Validierung läuft serverseitig (Backend
 * layer_map), die Dropdowns spiegeln sie nur. Klasse-C-Typen (ITArchitecture,
 * Project) nutzen BOARD_DRAFT-Statustitel stattLifecycle-Phasen (Backend-
 * Trigger akzeptiert sonst 'PLAN' nicht). Quality Seal defaultet auf DRAFT
 * (DB-Default, kein Create-Parameter).
 */
function NeuerFactSheetDialog({ offen, workspaceId, layerFokus, onErstellt, onAbbruch, onFehler }: {
  offen: boolean
  workspaceId: string
  /** Fokussierter Layer aus der Toolbar (t_b3771271) — bestimmt zulässige Typen; null = Ebene 1 Default. */
  layerFokus: string | null
  onErstellt: (node: EamNode) => void
  onAbbruch: () => void
  /** t_1231b786: Fehler → Toast in der Parent-Komponente (zusätzlich zum Inline-Banner). */
  onFehler: (meldung: string) => void
}) {
  const layer = layerFokus === 'LAYER_2_EXECUTION' ? 'LAYER_2_EXECUTION' : layerFokus === 'LAYER_0_INFRA' ? 'LAYER_0_INFRA' : 'LAYER_1_EAM'
  const typen = FS_TYPEN_PRO_LAYER[layer] ?? FS_TYPEN_PRO_LAYER['LAYER_1_EAM']

  const [typ, setTyp] = useState<string>(typen[0]!.type)
  const [name, setName] = useState('')
  const [beschreibung, setBeschreibung] = useState('')
  // LeanIX-Parität: zusätzliche Felder
  const [businessCriticality, setBusinessCriticality] = useState('')
  const [kritisStatus, setKritisStatus] = useState('')
  const [lxAiUsage, setLxAiUsage] = useState('')
  const [rto, setRto] = useState('')
  const [rpo, setRpo] = useState('')
  // Klasse C (ITArchitecture/Project): BOARD*-Status; sonst Lifecycle-Phasen.
  const klasseC = ['ITArchitecture', 'Project'].includes(typ)
  const [status, setStatus] = useState('PLAN')
  const [busy, setBusy] = useState(false)
  const [fehler, setFehler] = useState('')

  // Layer-Wechsel → Typ-Reset (Typ hängt am Layer).
  useEffect(() => {
    setTyp(typen[0]!.type)
  }, [layer]) // eslint-disable-line react-hooks/exhaustive-deps

  const erstellen = async () => {
    if (!name.trim() || busy) return
    setBusy(true)
    setFehler('')
    try {
      const node = await api.eamNodeNeu({
        workspace_id: workspaceId,
        node_type: typ,
        layer,
        name: name.trim(),
        description: beschreibung.trim() || undefined,
        // Klasse-A/B: PLAN; Klasse C: BOARD_DRAFT (Backend-Trigger erzwingt es
        // für Klasse C ohnehin — hier korrekt mitsenden statt 400 zu riskieren).
        status: klasseC ? 'BOARD_DRAFT' : status,
        // LeanIX-Parität: neue Felder (nur wenn gesetzt)
        business_criticality: businessCriticality || undefined,
        kritis_status: kritisStatus || undefined,
        lx_ai_usage: lxAiUsage || undefined,
        rto: rto.trim() || undefined,
        rpo: rpo.trim() || undefined,
      })
      onErstellt(node)
    } catch (e) {
      const meldung = e instanceof Error ? e.message : String(e)
      setFehler(meldung)
      onFehler(meldung) // t_1231b786: Toast "Toast mit Fehlermeldung"
    } finally {
      // Bugfix: busy muss IMMER zurückgesetzt werden, auch bei Erfolg
      // oder wenn onErstellt wirft — sonst Zombie-Save-Button.
      setBusy(false)
    }
  }

  if (!offen) return null

  const inputStyle: React.CSSProperties = {
    width: '100%', background: '#14161a', color: '#e8eaed',
    border: '1px solid #2a2e35', borderRadius: 6, padding: '8px 10px',
    fontSize: 13, fontFamily: 'system-ui, sans-serif', outline: 'none',
  }

  return (
    <div
      data-testid="new-fact-sheet-dialog"
      onClick={() => { if (!busy) onAbbruch() }}
      style={{
        position: 'fixed', inset: 0, background: 'rgba(0,0,0,.6)',
        display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 200,
      }}
    >
      <div
        onClick={e => e.stopPropagation()}
        style={{
          background: '#1e2128', borderRadius: 10, padding: 24,
          width: 460, maxWidth: '90vw', border: '1px solid #2a2e35',
          fontFamily: 'system-ui, sans-serif',
          maxHeight: '90vh', overflowY: 'auto',
        }}
      >
        <h3 style={{ margin: '0 0 4px', fontSize: 16 }}>➕ Neues Objekt</h3>
        <div style={{ fontSize: 12, color: '#9aa0a6', marginBottom: 16 }}>
          {layer === 'LAYER_2_EXECUTION' ? 'Ebene 2 (Execution)' : layer === 'LAYER_0_INFRA' ? 'Ebene 0 (Infrastruktur)' : 'Ebene 1 (EAM)'} — Quality Seal startet als 📝 Draft
        </div>

        <label style={{ display: 'block', marginBottom: 12 }}>
          <span style={{ fontSize: 12, color: '#9aa0a6', display: 'block', marginBottom: 4 }}>
            Type *
          </span>
          <select
            data-testid="new-fact-sheet-type"
            value={typ}
            onChange={e => setTyp(e.target.value)}
            style={{ ...inputStyle, cursor: 'pointer' }}
          >
            {typen.map(t => (
              <option key={t.type} value={t.type}>{t.icon} {t.type}</option>
            ))}
          </select>
        </label>

        <label style={{ display: 'block', marginBottom: 12 }}>
          <span style={{ fontSize: 12, color: '#9aa0a6', display: 'block', marginBottom: 4 }}>
            Name *
          </span>
          <input
            data-testid="new-fact-sheet-name"
            autoFocus
            value={name}
            onChange={e => setName(e.target.value)}
            onKeyDown={e => { if (e.key === 'Enter') void erstellen() }}
            placeholder="z.B. SAP S/4HANA"
            style={inputStyle}
          />
        </label>

        <label style={{ display: 'block', marginBottom: 12 }}>
          <span style={{ fontSize: 12, color: '#9aa0a6', display: 'block', marginBottom: 4 }}>
            Description (optional)
          </span>
          <textarea
            data-testid="new-fact-sheet-description"
            value={beschreibung}
            onChange={e => setBeschreibung(e.target.value)}
            placeholder="Wozu dient dieses Objekt?"
            rows={3}
            style={{ ...inputStyle, resize: 'vertical' }}
          />
        </label>

        <label style={{ display: 'block', marginBottom: 16 }}>
          <span style={{ fontSize: 12, color: '#9aa0a6', display: 'block', marginBottom: 4 }}>
            Lifecycle-Phase *
          </span>
          <select
            data-testid="new-fact-sheet-status"
            value={klasseC ? 'BOARD_DRAFT' : status}
            onChange={e => { if (!klasseC) setStatus(e.target.value) }}
            disabled={klasseC}
            style={{ ...inputStyle, cursor: 'pointer', opacity: klasseC ? 0.6 : 1 }}
          >
            {(klasseC
              ? [{ v: 'BOARD_DRAFT', label: '🏛️ Board Draft' }]
              : [
                  { v: 'PLAN', label: '📅 Plan' },
                  { v: 'PHASE_IN', label: '🔵 Phase-In' },
                  { v: 'ACTIVE', label: '🟢 Active' },
                  { v: 'PHASE_OUT', label: '🟠 Phase-Out' },
                  { v: 'END_OF_LIFE', label: '🔴 End of Life' },
                ]
            ).map(s => (
              <option key={s.v} value={s.v}>{s.label}</option>
            ))}
          </select>
        </label>

        {/* LeanIX-Parität: Business Criticality */}
        <label style={{ display: 'block', marginBottom: 12 }}>
          <span style={{ fontSize: 12, color: '#9aa0a6', display: 'block', marginBottom: 4 }}>
            Business Criticality
          </span>
          <select
            data-testid="new-fact-sheet-criticality"
            value={businessCriticality}
            onChange={e => setBusinessCriticality(e.target.value)}
            style={{ ...inputStyle, cursor: 'pointer' }}
          >
            <option value="">— nicht gesetzt —</option>
            <option value="businessCritical">🔴 Business Critical</option>
            <option value="businessOperational">🟠 Business Operational</option>
            <option value="businessSupportive">🟡 Business Supportive</option>
            <option value="businessAdministrative">⚪ Business Administrative</option>
          </select>
        </label>

        {/* KRITIS Relevanz */}
        <label style={{ display: 'block', marginBottom: 12 }}>
          <span style={{ fontSize: 12, color: '#9aa0a6', display: 'block', marginBottom: 4 }}>
            KRITIS Relevanz
          </span>
          <select
            data-testid="new-fact-sheet-kritis"
            value={kritisStatus}
            onChange={e => setKritisStatus(e.target.value)}
            style={{ ...inputStyle, cursor: 'pointer' }}
          >
            <option value="">— nicht gesetzt —</option>
            <option value="notInKritisScope">✅ Not in KRITIS Scope</option>
            <option value="critical">🔴 Critical</option>
            <option value="high">🟠 High</option>
            <option value="moderate">🟡 Moderate</option>
            <option value="low">🟢 Low</option>
          </select>
        </label>

        {/* AI Usage (LeanIX lxAiUsage) */}
        <label style={{ display: 'block', marginBottom: 12 }}>
          <span style={{ fontSize: 12, color: '#9aa0a6', display: 'block', marginBottom: 4 }}>
            AI Usage
          </span>
          <select
            data-testid="new-fact-sheet-ai-usage"
            value={lxAiUsage}
            onChange={e => setLxAiUsage(e.target.value)}
            style={{ ...inputStyle, cursor: 'pointer' }}
          >
            <option value="">— nicht gesetzt —</option>
            <option value="none">Keine AI</option>
            <option value="aiEnabled">AI Enabled</option>
            <option value="inference">Inference</option>
            <option value="training">Training</option>
            <option value="fine-tuning">Fine-Tuning</option>
            <option value="hosting">Hosting</option>
          </select>
        </label>

        {/* RTO / RPO */}
        <div style={{ display: 'flex', gap: 8, marginBottom: 12 }}>
          <label style={{ flex: 1, display: 'block' }}>
            <span style={{ fontSize: 12, color: '#9aa0a6', display: 'block', marginBottom: 4 }}>
              RTO (Recovery Time)
            </span>
            <input
              data-testid="new-fact-sheet-rto"
              value={rto}
              onChange={e => setRto(e.target.value)}
              placeholder="z.B. 4h"
              style={inputStyle}
            />
          </label>
          <label style={{ flex: 1, display: 'block' }}>
            <span style={{ fontSize: 12, color: '#9aa0a6', display: 'block', marginBottom: 4 }}>
              RPO (Recovery Point)
            </span>
            <input
              data-testid="new-fact-sheet-rpo"
              value={rpo}
              onChange={e => setRpo(e.target.value)}
              placeholder="z.B. 1h"
              style={inputStyle}
            />
          </label>
        </div>

        {fehler && (
          <div data-testid="nfs-fehler" style={{
            background: '#5f1d1d', color: '#fff', padding: '8px 12px',
            borderRadius: 6, marginBottom: 12, fontSize: 12,
          }}>
            {fehler}
          </div>
        )}

        <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end' }}>
          <button
            data-testid="new-fact-sheet-cancel"
            type="button"
            onClick={onAbbruch}
            disabled={busy}
            style={{
              background: '#2a2e35', color: '#e8eaed', border: 'none',
              borderRadius: 6, padding: '8px 16px', cursor: 'pointer',
              fontFamily: 'system-ui, sans-serif', fontSize: 13,
            }}
          >
            Cancel
          </button>
          <button
            data-testid="new-fact-sheet-save"
            type="button"
            onClick={() => void erstellen()}
            disabled={busy || !name.trim()}
            style={{
              background: '#4c8bf5', color: '#fff', border: 'none',
              borderRadius: 6, padding: '8px 16px',
              cursor: busy || !name.trim() ? 'not-allowed' : 'pointer',
              fontFamily: 'system-ui, sans-serif', fontSize: 13, fontWeight: 600,
              opacity: busy || !name.trim() ? 0.5 : 1,
            }}
          >
            {busy ? 'Erstelle…' : 'Save'}
          </button>
        </div>
      </div>
    </div>
  )
}

export default function Inventory({
  workspaceId,
  initialHashQuery,
}: {
  workspaceId: string
  /** Optionaler Start-Filter (#/inventory?…) — App.tsx reicht den Hash-Query durch (Parallel-Task, t_78290a91-Kompatibilitäts-Fix). */
  initialHashQuery?: string
}) {
  const hashQuery = initialHashQuery ?? ''
  const [items, setItems] = useState<EamNode[]>([])
  const [totalCount, setTotalCount] = useState(0)
  const [hasMore, setHasMore] = useState(false)
  const [nextCursor, setNextCursor] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  const [fehler, setFehler] = useState('')

  // t_b64a9b23: Dashboard-Deep-Link `#/inventory?<query>` beim Mount in
  // Filter-State überführen (type/seal/…) + `select=<uuid>` öffnet FullView.
  const [selectNodeId, setSelectNodeId] = useState<string | null>(() => {
    if (!hashQuery) return null
    const q = new URLSearchParams(hashQuery)
    return q.get('select')
  })

  // Filter-State
  const [filter, setFilter] = useState<FilterState>(() => {
    if (!hashQuery) return {}
    const q = new URLSearchParams(hashQuery)
    const f: FilterState = {}
    if (q.get('type')) f.type = q.get('type')!
    if (q.get('seal')) f.lxState = q.get('seal')!
    if (q.get('lxState')) f.lxState = q.get('lxState')!
    if (q.get('status')) f.status = q.get('status')!
    if (q.get('layer')) f.layer = q.get('layer')!
    if (q.get('ai_act_risk')) f.aiActRisk = q.get('ai_act_risk')!
    return f
  })
  // missing_owner ist kein Sidebar-Filter (kein Facet) — eigener State,
  // wird in laden() als API-Param mitgeschickt und als Badge angezeigt.
  const [missingOwner, setMissingOwner] = useState<string | null>(() => {
    if (!hashQuery) return null
    return new URLSearchParams(hashQuery).get('missing_owner')
  })
  // Layer-Switch (t_b3771271): null = "Alle Layer" (kein Server-Layer-Filter);
  // sonst Fokus auf genau eine Ebene (filter.layer serverseitig +laden()).
  const [layerFokus, setLayerFokus] = useState<string | null>(() => {
    // Deep-Link `#/inventory?layer=…` startet fokussiert, sonst "Alle".
    const q = hashQuery ? new URLSearchParams(hashQuery) : null
    return q && q.get('layer') ? q.get('layer')! : null
  })
  // FullView
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null)
  const [fullViewOffen, setFullViewOffen] = useState(false)
  // CommandPalette
  // Set Your Role
  const [roleOffen, setRoleOffen] = useState(false)
  const [aktiveRolle, setAktiveRolle] = useState<string | null>(null)
  // Data Quality Drawer
  const [qualityOffen, setQualityOffen] = useState(false)
  // TopNav
  // Sprint 3.2: Kontextmenü (Rechtsklick) für "Open Blast Radius"
  const [ctxMenu, setCtxMenu] = useState<{ x: number; y: number; nodeId: string; nodeName: string } | null>(null)
  // Table View (t_9aeca3cf): Spalten-Konfig, Sortierung, Spaltenfilter, Suche
  const [spaltenKonfig, setSpaltenKonfig] = useState<SpaltenDef[]>(() => ladeSpaltenKonfig(workspaceId))
  const [sorting, setSorting] = useState<SortingState>([])
  const [columnFilters, setColumnFilters] = useState<ColumnFiltersState>([])
  // Resizable Sidebar (mobile-friendly): Drag-Handle zwischen Filter und Tabelle.
  const [sidebarWidth, setSidebarWidth] = useState(260)
  const isMobile = useIsMobile()
  const [sidebarOffen, setSidebarOffen] = useState(false)
  // B4-Fix: Re-Query-Tick — der "Alle"-Reset-Chip feuert damit auch dann eine
  // frische Abfrage, wenn der Filter-State bereits leer war (sonst tut der
  // Chip optisch nichts, siehe Testbericht B4).
  const [requeryTick, setRequeryTick] = useState(0)
  const [resizing, setResizing] = useState(false)
  const [spaltenPanelOffen, setSpaltenPanelOffen] = useState(false)
  const [viewMenuOffen, setViewMenuOffen] = useState(false)
  const [views, setViews] = useState<EamView[]>([])
  const [exportiere, setExportiere] = useState(false)
  const [suchText, setSuchText] = useState('')

  // t_1231b786: "New Fact Sheet" Dialog + lokaler Toast (App.tsx reicht hier
  // kein onToast durch — Toast lebt deshalb in dieser Komponente).
  const [dialogOffen, setDialogOffen] = useState(false)
  const [toast, setToast] = useState<{ text: string; art: 'ok' | 'fehler' } | null>(null)
  const toastTimer = useRef<number | undefined>(undefined)
  const zeigeToast = (text: string, art: 'ok' | 'fehler') => {
    setToast({ text, art })
    window.clearTimeout(toastTimer.current)
    toastTimer.current = window.setTimeout(() => setToast(null), art === 'ok' ? 4000 : 8000)
  }

  // Daten laden (Server-Sorting/-Suche: sort_by/sort_dir/q, Table View)
  const laden = useCallback(async (cursor?: string, append = false) => {
    setLoading(true)
    try {
      const opts: Parameters<typeof api.eamInventory>[1] = {
        limit: 40,
        cursor,
      }
      if (filter.type) opts.type = filter.type
      // t_b3771271: layerFokus ist die Server-Filter-Quelle für die Toolbar-
      // Toggles (konsistent mit Sidebar/Filter-Row über filter.layer).
      const layerAktiv = filter.layer ?? layerFokus ?? undefined
      if (layerAktiv) opts.layer = layerAktiv
      if (filter.status) opts.status = filter.status
      if (filter.lxState) opts.lxState = filter.lxState
      if (filter.owner) opts.owner = filter.owner
      if (filter.aiActRisk) opts.aiActRisk = filter.aiActRisk
      // t_b64a9b23: Dashboard-CTA-Filter (kein Sidebar-Facet, eigener Param).
      opts.missingOwner = missingOwner ?? undefined
      if (suchText.trim()) opts.q = suchText.trim()
      const erstes = sorting[0]
      if (erstes && typeof erstes.id === 'string') {
        // Sortierbare Spalten serverseitig behandeln (Whitelist im Backend);
        // nicht-sortierbare (Icons etc.) fallen auf id zurück.
        opts.sortBy = erstes.id
        opts.sortDir = erstes.desc ? 'desc' : 'asc'
      }

      const r: EamInventoryAntwort = await api.eamInventory(workspaceId, opts)
      if (append) {
        setItems((prev) => [...prev, ...r.items])
      } else {
        setItems(r.items)
      }
      setTotalCount(r.total_count)
      setHasMore(r.has_more)
      setNextCursor(r.next_cursor)
      setFehler('')
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
    } finally {
      setLoading(false)
    }
  }, [workspaceId, filter, layerFokus, suchText, sorting, missingOwner, requeryTick])

  useEffect(() => {
    setItems([])
    setNextCursor(null)
    void laden()
  }, [laden])

  // Table View: Suche debounced (300ms) — suchText kommt aus dem Suchfeld
  // (sofortige Anzeige), laden() feuert erst nach der Stillstand-Schwelle.
  const [suchEingabe, setSuchEingabe] = useState('')
  useEffect(() => {
    const t = window.setTimeout(() => setSuchText(suchEingabe), 300)
    return () => window.clearTimeout(t)
  }, [suchEingabe])

  // Spalten-Konfig persistiert per Workspace
  useEffect(() => {
    speichereSpaltenKonfig(workspaceId, spaltenKonfig)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [spaltenKonfig, workspaceId])

  /**
   * t_b3771271: Layer-Wechsler (Tab-Tabs-Semantik, kein Multi-Toggle mehr).
   *
   * Klick auf eine Ebene fokussiert sie SERVERSEITIG (filter.layer) und setzt
   * kumulative Filter intelligent zurück, damit die Tabelle wirklich wechselt:
   * - Type-Filter wird gelöscht, wenn er mit der neuen Ebene unvereinbar wäre
   *   (Layer-0 kennt nur RunEnvironment — Layer-1-Typen nie) ODER wenn der
   *   aktuelle Type-Facet-Count auf der neuen Ebene 0 wäre (User sieht sonst
   *   eine leere Tabelle statt des Ebenen-Wechsels).
   * - Erneuter Klick auf die fokussierte Ebene = "Alle Layer" (Filter-Reset,
   *   auch missingOwner/q bleiben unangetastet — die sind keine Ebenen-Facet).
   * laden() feuert über die Filter-Änderung automatisch neu.
   */
  const layerFokusToggle = (l: string) => {
    if (layerFokus === l) {
      // Gleiche Ebene nochmal → zurück auf "Alle Layer".
      setLayerFokus(null)
      const next: FilterState = { ...filter }
      delete next.layer
      setFilter(next)
      return
    }
    setLayerFokus(l)
    const next: FilterState = { layer: l, status: filter.status, lxState: filter.lxState, owner: filter.owner, aiActRisk: filter.aiActRisk }
    // Type-Filter intelligent zurücksetzen:
    // 1) Layer 0 trägt nur RunEnvironment — jeder andere Type-Filter wäre leer.
    // 2) Type-Filter, dessen Facet-Count auf der neuen Ebene 0 ist, ebenfalls
    //    löschen (sonst erscheint die Tabelle leer wie im reporteden Bug).
    if (filter.type) {
      if (l === 'LAYER_0_INFRA') {
        if (filter.type !== 'RunEnvironment') delete next.type
      } else if (l === 'LAYER_1_EAM') {
        if (filter.type === 'RunEnvironment') delete next.type
      } else if (filter.type !== undefined) {
        // Layer 2: KI-Execution-Typen — EAM-Typen sind hier leer.
        if (!['idee','attribut','konzept','design','prozess','entscheidungstabelle','datenmodell','modul','code','test'].includes(filter.type)) delete next.type
      }
    }
    setFilter(next)
  }

  // t_b3771271: Der Layer-Wechsler steuert jetzt den SERVERSEITIGEN Filter
  // (filter.layer) — dieselbe Quelle wie Sidebar/Filter-Row. Kein kumulativer
  // Client-Filter mehr: items kommen bereits layer-gefiltert aus der API.
  const gefilterteItems = items

  // ------------------------------------------------------------------ TanStack Table
  // Table View (t_9aeca3cf): Spalten kommen aus der konfigurierbaren Liste
  // (SpaltenPanel, localStorage-persistiert), Sortierung clientseitig über
  // getSortedRowModel + serverseitig vorab via sort_by (siehe laden()).
  const columnHelper = createColumnHelper<EamNode>()

  const alleSpaltenDefs = useMemo(() => {
    // Typ über die accessors selbst: Record ohne explizite Def-Klasse.
    const defs = {
      typ_icon: columnHelper.accessor('node_type', {
        id: 'typ_icon',
        enableSorting: false,
        header: '',
        cell: (info) => (
          <span style={{ fontSize: 16 }} title={info.getValue()}>
            {typIcon(info.getValue())}
          </span>
        ),
        size: 40,
      }),
      name: columnHelper.accessor('name', {
        header: 'Name',
        cell: (info) => (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
            <span style={{ fontWeight: 600, fontSize: 13, color: '#e8eaed' }}>
              {info.getValue()}
            </span>
            {info.row.original.category && (
              <span style={{ fontSize: 10, color: '#9aa0a6' }}>{info.row.original.category}</span>
            )}
          </div>
        ),
      }),
      node_type: columnHelper.accessor('node_type', {
        header: 'Type',
        cell: (info) => (
          <span style={{ fontSize: 12, color: '#9aa0a6' }}>{info.getValue()}</span>
        ),
      }),
      description: columnHelper.accessor('description', {
        header: 'Beschreibung',
        enableSorting: false,
        cell: (info) => (
          <span
            style={{
              fontSize: 12,
              color: '#9aa0a6',
              overflow: 'hidden',
              textOverflow: 'ellipsis',
              whiteSpace: 'nowrap',
              maxWidth: 300,
              display: 'inline-block',
            }}
            title={info.getValue() ?? ''}
          >
            {info.getValue() ?? '—'}
          </span>
        ),
      }),
      status: columnHelper.accessor('status', {
        id: 'status',
        header: 'Lifecycle',
        cell: (info) => {
          const row = info.row.original
          const m = lifecycleMeta(row.node_type, info.getValue())
          return (
            <span
              data-testid={`lifecycle-badge-${row.id}`}
              title={`Klasse ${m.klasse}: ${m.text}`}
              style={{
                fontSize: 11,
                color: m.farbe,
                background: `${m.farbe}18`,
                border: `1px solid ${m.farbe}`,
                borderRadius: 4,
                padding: '2px 6px',
                whiteSpace: 'nowrap',
              }}
            >
              {m.klasse}·{m.text}
            </span>
          )
        },
      }),
      lx_state: columnHelper.accessor('lx_state', {
        id: 'quality_seal',
        header: 'Quality Seal',
        cell: (info) => {
          const s = sealMeta(info.getValue())
          return (
            <span
              style={{
                fontSize: 11,
                color: s.farbe,
                background: `${s.farbe}18`,
                border: `1px solid ${s.farbe}`,
                borderRadius: 4,
                padding: '2px 6px',
                whiteSpace: 'nowrap',
              }}
            >
              {s.icon} {s.text}
            </span>
          )
        },
      }),
      completion_score: columnHelper.accessor('completion_score', {
        header: 'Completion',
        cell: (info) => {
          const pct = Math.round(info.getValue() * 100)
          return (
            <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
              <div
                style={{
                  width: 60,
                  height: 6,
                  background: '#23262c',
                  borderRadius: 3,
                  overflow: 'hidden',
                }}
              >
                <div
                  style={{
                    width: `${pct}%`,
                    height: '100%',
                    background: pct >= 80 ? '#22c55e' : pct >= 50 ? '#f59e0b' : '#ef4444',
                    borderRadius: 3,
                  }}
                />
              </div>
              <span style={{ fontSize: 11, color: '#9aa0a6', minWidth: 32 }}>{pct}%</span>
            </div>
          )
        },
      }),
      ownership: columnHelper.accessor(
        (row) => ({
          business: row.business_owner_id,
          data: row.data_owner_id,
          it: row.it_owner_id,
          ai: row.ai_owner_id,
        }),
        {
          id: 'ownership',
          header: 'Ownership',
          enableSorting: false,
          cell: (info) => {
            const o = info.getValue()
            const badges = [
              { key: 'B', hat: !!o.business, label: 'Business Owner' },
              { key: 'D', hat: !!o.data, label: 'Data Owner' },
              { key: 'I', hat: !!o.it, label: 'IT Owner' },
              { key: 'A', hat: !!o.ai, label: 'AI Owner' },
            ]
            return (
              <div style={{ display: 'flex', gap: 4 }}>
                {badges.map((b) => (
                  <span
                    key={b.key}
                    title={b.label}
                    style={{
                      fontSize: 9,
                      fontWeight: 700,
                      width: 16,
                      height: 16,
                      borderRadius: '50%',
                      display: 'inline-flex',
                      alignItems: 'center',
                      justifyContent: 'center',
                      background: b.hat ? 'rgba(76,139,245,0.2)' : 'rgba(154,160,166,0.12)',
                      color: b.hat ? '#4c8bf5' : '#6b7280',
                      border: `1px solid ${b.hat ? '#4c8bf5' : '#2a2e35'}`,
                    }}
                  >
                    {b.key}
                  </span>
                ))}
              </div>
            )
          },
        },
      ),
      layer: columnHelper.accessor('layer', {
        header: 'Layer',
        cell: (info) => (
          <span style={{ fontSize: 11, color: '#9aa0a6' }}>{layerLabel(info.getValue())}</span>
        ),
      }),
      category: columnHelper.accessor('category', {
        header: 'Category',
        cell: (info) => (
          <span style={{ fontSize: 11, color: '#9aa0a6' }}>{info.getValue() ?? '—'}</span>
        ),
      }),
      id: columnHelper.accessor('id', {
        header: 'ID',
        enableSorting: false,
        cell: (info) => (
          <span style={{ fontSize: 10, color: '#6b7280', fontFamily: 'monospace' }}>
            {kurzId(info.getValue())}
          </span>
        ),
      }),
    }
    return defs as unknown as Record<string, typeof defs.name>
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [columnHelper])

  // Sichtbare Spalten in gewählter Reihenfolge (SpaltenPanel-Konfig)
  const sichtbareDefs = useMemo(() => {
    type Def = (typeof alleSpaltenDefs)[string]
    const out: Def[] = []
    const defsIndex: Record<string, Def> = alleSpaltenDefs as unknown as Record<string, Def>
    for (const s of spaltenKonfig) {
      if (s.visible === false) continue
      const def = defsIndex[s.id]
      if (def) out.push(def)
    }
    return out
  }, [spaltenKonfig, alleSpaltenDefs])

  const table = useReactTable({
    data: gefilterteItems,
    columns: sichtbareDefs,
    state: { sorting, columnFilters },
    onSortingChange: setSorting,
    onColumnFiltersChange: setColumnFilters,
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
    getFilteredRowModel: getFilteredRowModel(),
  })

  /** Klick auf Spaltenheader: Sortierung toggeln (asc → desc → aus). */
  const sortiere = (spaltenId: string) => {
    const def = spaltenKonfig.find((s) => s.id === spaltenId)
    if (!def?.sortKey) return // nicht sortierbar
    setSorting((prev) => {
      const cur = prev[0]
      if (!cur || cur.id !== spaltenId) return [{ id: spaltenId, desc: false }]
      if (!cur.desc) return [{ id: spaltenId, desc: true }]
      return [] // Sortierung aus
    })
  }

  /** Aktive Filter als Sidebar-Filter übernehmen (Server) — die Filter-Zeile
   *  schreibt in `filter` (serverseitige Auswahl) ODER columnFilters (client). */
  const spaltenFilterWert = (id: string): string | undefined => {
    // Server-Filter haben Vorrang in der Anzeige
    if (id === 'node_type') return filter.type
    if (id === 'lx_state') return filter.lxState
    if (id === 'status') return filter.status
    if (id === 'layer') return filter.layer
    const cf = columnFilters.find((f) => f.id === id)
    return cf ? String(cf.value) : undefined
  }

  const setzeSpaltenFilter = (id: string, wert: string | undefined) => {
    // Server-Filter-Spalten an die Sidebar koppeln (Backend filtert korrekt);
    // reine Client-Spalten (description/category) über columnFilters.
    if (id === 'node_type' || id === 'lx_state' || id === 'status' || id === 'layer') {
      const key =
        id === 'node_type' ? 'type'
          : id === 'lx_state' ? 'lxState'
          : id === 'status' ? 'status'
          : 'layer'
      const next: FilterState = { ...filter }
      if (wert) next[key] = wert
      else delete next[key]
      setFilter(next)
      return
    }
    setColumnFilters((prev) => {
      const ohne = prev.filter((f) => f.id !== id)
      return wert ? [...ohne, { id, value: wert }] : ohne
    })
  }


  // Sprint 2.2: 'open-eam-node' Window-Event — die globale Command Palette
  // (App.tsx) öffnet mit diesem Event die FullView für den gewählten Knoten.
  useEffect(() => {
    const onOpenNode = (e: Event) => {
      const detail = (e as CustomEvent).detail as { node_id?: string } | undefined
      if (!detail?.node_id) return
      setSelectedNodeId(detail.node_id)
      setFullViewOffen(true)
    }
    window.addEventListener('open-eam-node', onOpenNode)
    return () => window.removeEventListener('open-eam-node', onOpenNode)
  }, [])

  // t_b64a9b23: `#/inventory?select=<uuid>` — Deep-Link öffnet die FullView
  // für den gewählten Knoten (nach dem ersten Laden), ohne Seitenwechsel.
  useEffect(() => {
    if (!selectNodeId) return
    setSelectedNodeId(selectNodeId)
    setFullViewOffen(true)
    setSelectNodeId(null)  // FullView schließt nicht wieder neu auf
  }, [selectNodeId])

  // Command Palette: Ctrl+Shift+K wird GLOBAL in App.tsx behandelt (Sprint 2.2)
  // — hier kein zweiter Handler (Doppel-Toggle). Der Search-Button unten oeffnet
  // die globale Palette via CustomEvent 'open-command-palette'.
  useEffect(() => {
    const btn = () => { window.dispatchEvent(new CustomEvent('open-command-palette')) }
    const el = document.querySelector('[data-testid="open-command-palette"]')
    if (el) el.addEventListener('click', btn)
    return () => { if (el) el.removeEventListener('click', btn) }
  }, [])

  const zeileKlick = (node: EamNode) => {
    setSelectedNodeId(node.id)
    setFullViewOffen(true)
  }

  // -------------------------------------------------- Table View (t_9aeca3cf)

  /** View aus dem Menü laden: Spalten/Filter/Sort in einem Rutsch übernehmen. */
  const viewLaden = (v: EamView) => {
    try {
      const cols = (v.columns || []) as unknown as SpaltenDef[]
      if (cols.length > 0) setSpaltenKonfig(cols)
      const f = (v.filters || {}) as FilterState
      setFilter({
        type: typeof f.type === 'string' ? f.type : undefined,
        layer: typeof f.layer === 'string' ? f.layer : undefined,
        status: typeof f.status === 'string' ? f.status : undefined,
        lxState: typeof f.lxState === 'string' ? f.lxState : undefined,
        owner: typeof f.owner === 'string' ? f.owner : undefined,
        aiActRisk: typeof f.aiActRisk === 'string' ? f.aiActRisk : undefined,
      })
      const qs = (v.filters && typeof (v.filters as Record<string, unknown>).q === 'string')
        ? (v.filters as Record<string, unknown>).q as string
        : undefined
      setSuchEingabe(typeof qs === 'string' ? qs : '')
      setSorting((v.sort_state || []) as unknown as SortingState)
      setSpaltenPanelOffen(false)
      setViewMenuOffen(false)
    } catch (e) {
      setFehler(`View "${v.name}" konnte nicht geladen werden: ${
        e instanceof Error ? e.message : String(e)}`)
    }
  }

  /** Currently-aktiver Tabellen-State serialisieren (View speichern). */
  const aktuellerViewState = () => ({
    columns: spaltenKonfig as unknown as Record<string, unknown>[],
    filters: {
      ...filter,
      q: suchText || undefined,
    } as Record<string, unknown>,
    sort_state: sorting as unknown as Record<string, unknown>[],
  })

  /** CSV-Export mit den aktuell sichtbaren Spalten + aktiven Filtern. */
  const exportCsv = async () => {
    setExportiere(true)
    try {
      const f = filter
      await api.eamInventoryExportCsv(workspaceId, {
        columns: sichtbareSpaltenKeys(),
        type: f.type,
        layer: f.layer,
        status: f.status,
        lxState: f.lxState,
        owner: f.owner,
        missingOwner: missingOwner ?? undefined,
        q: suchText.trim() || undefined,
        sortBy: (sorting[0]?.id as string) || undefined,
        sortDir: sorting[0]?.desc ? 'desc' : 'asc',
      })
    } catch (e) {
      setFehler(`Export fehlgeschlagen: ${e instanceof Error ? e.message : String(e)}`)
    } finally {
      setExportiere(false)
    }
  }

  /** CSV-Spalten-Keys in Reihenfolge (Whitelist des Backend-Exports). */
  const sichtbareSpaltenKeys = (): string[] => {
    const mapping: Record<string, string> = {
      name: 'name',
      node_type: 'node_type',
      description: 'description',
      status: 'status',
      lx_state: 'lx_state',
      completion_score: 'completion_score',
      ownership: 'owner_ids',
      layer: 'layer',
      category: 'category',
      id: 'id',
      // typ_icon ist rein visuell — kein CSV-Gegenstück
    }
    const out: string[] = []
    for (const s of spaltenKonfig) {
      if (s.visible === false) continue
      const key = mapping[s.id]
      if (key) out.push(key)
    }
    return out.length > 0 ? out : ['name', 'node_type', 'lx_state', 'status', 'completion_score']
  }

  const neuerFactSheet = () => {
    setDialogOffen(true)
  }

  /** t_1231b786: Dialog-Save → Tabelle aktualisieren + Toast. */
  const factSheetErstellt = (node: EamNode) => {
    setDialogOffen(false)
    zeigeToast(`Objekt erstellt: ${node.name}`, 'ok')
    // Liste neu laden (neuer Eintrag erscheint je nach Sortierung/Filter oben)
    void laden()
  }

  return (
    <div
      data-testid="inventory-view"
      style={{
        display: 'flex',
        flexDirection: 'column',
        width: '100%',
        height: '100%',
        background: '#14161a',
        color: '#e8eaed',
        fontFamily: 'system-ui, sans-serif',
      }}
    >
      {/* Header */}
      <div
        className="app-header"
        style={{
          display: 'flex',
          alignItems: 'center',
          gap: 10,
          padding: '10px 16px',
          borderBottom: '1px solid #2a2e35',
        }}
      >
        <span style={{ fontSize: 17, fontWeight: 700 }}>🌳 KI-Entwicklung</span>
        <span style={{ fontSize: 12, color: '#6b7280' }}>EAM-Inventar</span>
        {isMobile && (
          <button
            type="button"
            data-testid="mobile-filter-toggle"
            onClick={() => setSidebarOffen(o => !o)}
            style={{
              background: sidebarOffen ? 'rgba(76,139,245,0.12)' : '#2a3b52',
              border: '1px solid #3d5175', borderRadius: 6,
              padding: '6px 10px', color: '#e8eaed', fontSize: 12,
              cursor: 'pointer', fontFamily: 'system-ui, sans-serif',
            }}
          >🎛 Filter</button>
        )}
        <span style={{ marginLeft: 'auto', display: 'flex', alignItems: 'center', gap: 8 }}>
          <button
            type="button"
            data-testid="set-role-btn"
            onClick={() => setRoleOffen(true)}
            style={{
              background: aktiveRolle ? 'rgba(76,139,245,0.12)' : '#2a3b52',
              border: aktiveRolle ? '1px solid #4c8bf5' : '1px solid #3d5175',
              borderRadius: 6,
              padding: '6px 12px',
              color: aktiveRolle ? '#4c8bf5' : '#e8eaed',
              fontSize: 12,
              cursor: 'pointer',
              fontFamily: 'system-ui, sans-serif',
            }}
          >
            {aktiveRolle ? `👤 ${aktiveRolle}` : '👤 Rolle festlegen'}
          </button>
          <button
            type="button"
            data-testid="new-fact-sheet-btn"
            onClick={neuerFactSheet}
            style={{
              background: '#4c8bf5',
              border: '1px solid #4c8bf5',
              borderRadius: 6,
              padding: '6px 12px',
              color: '#0e1116',
              fontSize: 12,
              fontWeight: 700,
              cursor: 'pointer',
              fontFamily: 'system-ui, sans-serif',
            }}
          >
            + Neues Objekt
          </button>
        </span>
        <SetYourRolePopover
          offen={roleOffen}
          onSchliessen={() => setRoleOffen(false)}
          rolle={aktiveRolle}
          onRolleWaehlen={setAktiveRolle}
        />
      </div>

      {/* TopNav */}

      {/* Toolbar (Layer-Switch + Quality Toggle + Suche) */}
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          gap: 12,
          padding: '8px 16px',
          borderBottom: '1px solid #2a2e35',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
          <span style={{ fontSize: 11, color: '#9aa0a6', fontWeight: 600 }}>Layer:</span>
          {LAYER_ALLE.map((l) => {
            const aktiv = layerFokus === null || layerFokus === l // "Alle": alle hervorgehoben
            return (
              <button
                key={l}
                type="button"
                data-testid={`layer-toggle-${l}`}
                aria-pressed={aktiv}
                title={layerFokus === l ? 'Erneut klicken: alle Layer zeigen' : `Nur ${layerLabel(l)} zeigen`}
                onClick={() => layerFokusToggle(l)}
                style={{
                  background: aktiv ? 'rgba(76,139,245,0.12)' : 'transparent',
                  border: aktiv ? '1px solid #4c8bf5' : '1px solid #2a2e35',
                  borderRadius: 4,
                  color: aktiv ? '#4c8bf5' : '#9aa0a6',
                  fontSize: 11,
                  padding: '3px 8px',
                  cursor: 'pointer',
                  fontFamily: 'system-ui, sans-serif',
                }}
              >
                {layerLabel(l)}
              </button>
            )
          })}
          <button
            type="button"
            data-testid="layer-reset-alle"
            title="Alles zeigen — alle Filter zurücksetzen"
            onClick={() => {
              // B4-Fix: "Alle" setzt ALLE Facetten-Filter zurück (Type, Layer,
              // Status, Seal, Owner, AI-Act-Risk, Hierarchy, Missing-Owner und
              // den Layer-Fokus) — nicht nur den Layer wie bisher. Der
              // Re-Query-Tick garantiert eine frische Abfrage selbst dann,
              // wenn der State schon leer war.
              setLayerFokus(null)
              setFilter({})
              setMissingOwner(null)
              setRequeryTick((t) => t + 1)
            }}
            style={{
              background: filter.type || filter.status || filter.lxState || filter.owner || filter.aiActRisk || filter.layer
                ? 'rgba(76,139,245,0.12)'
                : 'transparent',
              border: filter.type || filter.status || filter.lxState || filter.owner || filter.aiActRisk || filter.layer
                ? '1px solid #4c8bf5'
                : '1px solid #2a2e35',
              borderRadius: 4,
              color: '#4c8bf5',
              fontSize: 11,
              padding: '3px 8px',
              cursor: 'pointer',
              fontFamily: 'system-ui, sans-serif',
            }}
          >
            Alle
          </button>
        </div>

        <button
          type="button"
          data-testid="quality-insights-toggle"
          onClick={() => setQualityOffen(!qualityOffen)}
          style={{
            background: qualityOffen ? 'rgba(76,139,245,0.12)' : 'transparent',
            border: qualityOffen ? '1px solid #4c8bf5' : '1px solid #2a2e35',
            borderRadius: 4,
            color: qualityOffen ? '#4c8bf5' : '#9aa0a6',
            fontSize: 11,
            padding: '3px 8px',
            cursor: 'pointer',
            fontFamily: 'system-ui, sans-serif',
          }}
        >
          📊 Datenqualität
        </button>

        <div style={{ marginLeft: 'auto', display: 'flex', alignItems: 'center', gap: 8 }}>
          {/* t_b64a9b23: missing_owner Deep-Link-Badge — zeigt den aktiven
              CTA-Filter und lässt ihn per Klick entfernen (X). */}
          {missingOwner && (
            <span
              data-testid="inventory-missing-owner-badge"
              onClick={() => setMissingOwner(null)}
              title="CSV-Export: gleicher Filter."
              style={{
                display: 'inline-flex', alignItems: 'center', gap: 5,
                fontSize: 11, color: '#f59e0b',
                background: 'rgba(245,158,11,0.12)', border: '1px solid #f59e0b',
                borderRadius: 6, padding: '3px 8px', cursor: 'pointer',
                whiteSpace: 'nowrap',
              }}
            >
              ohne {missingOwner === 'any' ? 'Owner' : { ao: 'AI-Owner', bo: 'Business-Owner', do: 'Data-Owner', it: 'IT-Owner' }[missingOwner] ?? missingOwner} ×
            </span>
          )}
          {/* Table View: Volltext-Suche (debounced, serverseitig) */}
          <input
            type="text"
            data-testid="inventory-suche"
            placeholder="Suche in Name/Beschreibung…"
            value={suchEingabe}
            onChange={(e) => setSuchEingabe(e.target.value)}
            style={{
              background: '#23262c',
              border: '1px solid #2a2e35',
              borderRadius: 6,
              color: '#e8eaed',
              fontSize: 12,
              padding: '5px 10px',
              width: 210,
              outline: 'none',
              fontFamily: 'system-ui, sans-serif',
            }}
          />
          {/* Field Chooser (Auge-Icon) */}
          <button
            type="button"
            data-testid="spalten-konfig-btn"
            title="Spalten konfigurieren (Anzeige + Reihenfolge)"
            onClick={() => setSpaltenPanelOffen(true)}
            style={{
              background: spaltenPanelOffen ? 'rgba(76,139,245,0.12)' : '#23262c',
              border: spaltenPanelOffen ? '1px solid #4c8bf5' : '1px solid #2a2e35',
              borderRadius: 6,
              color: spaltenPanelOffen ? '#4c8bf5' : '#9aa0a6',
              fontSize: 13,
              padding: '5px 10px',
              cursor: 'pointer',
              fontFamily: 'system-ui, sans-serif',
            }}
          >
            👁 Spalten
          </button>
          {/* Gespeicherte Views */}
          <div style={{ position: 'relative' }}>
            <button
              type="button"
              data-testid="views-btn"
              title="Ansichten laden / speichern"
              onClick={() => setViewMenuOffen(!viewMenuOffen)}
              style={{
                background: viewMenuOffen ? 'rgba(76,139,245,0.12)' : '#23262c',
                border: viewMenuOffen ? '1px solid #4c8bf5' : '1px solid #2a2e35',
                borderRadius: 6,
                color: viewMenuOffen ? '#4c8bf5' : '#9aa0a6',
                fontSize: 12,
                padding: '5px 10px',
                cursor: 'pointer',
                fontFamily: 'system-ui, sans-serif',
              }}
            >
              ☰ Ansichten
            </button>
            <ViewMenu
              offen={viewMenuOffen}
              onSchliessen={() => setViewMenuOffen(false)}
              workspaceId={workspaceId}
              onViewLaden={viewLaden}
              aktuellerState={aktuellerViewState()}
              views={views}
              onViewsGeaendert={setViews}
            />
          </div>
          {/* CSV-Export */}
          <button
            type="button"
            data-testid="export-csv-btn"
            title="Tabellenansicht als CSV exportieren (sichtbare Spalten + Filter)"
            onClick={() => void exportCsv()}
            disabled={exportiere}
            style={{
              background: '#23262c',
              border: '1px solid #2a2e35',
              borderRadius: 6,
              color: exportiere ? '#6b7280' : '#9aa0a6',
              fontSize: 12,
              padding: '5px 10px',
              cursor: exportiere ? 'wait' : 'pointer',
              fontFamily: 'system-ui, sans-serif',
            }}
          >
            {exportiere ? '⏳ Export…' : '⬇ Export'}
          </button>
          <button
            type="button"
            data-testid="open-command-palette"
            onClick={() => window.dispatchEvent(new CustomEvent('open-command-palette'))}
            style={{
              background: '#23262c',
              border: '1px solid #2a2e35',
              borderRadius: 6,
              color: '#9aa0a6',
              fontSize: 12,
              padding: '5px 12px',
              cursor: 'pointer',
              fontFamily: 'system-ui, sans-serif',
            }}
          >
            🔍 Suche… <kbd style={{ fontSize: 10, color: '#6b7280' }}>Ctrl+Shift+K</kbd>
          </button>
          <span data-testid="inventory-count" style={{ fontSize: 12, color: '#9aa0a6' }}>
            {gefilterteItems.length} / {totalCount} Objekte
          </span>
        </div>
      </div>

      {/* Hauptbereich: Sidebar + Tabelle */}
      <div style={{ display: 'flex', flex: 1, minHeight: 0 }}>
        {(!isMobile || sidebarOffen) && (
          <InventorySidebar
            filter={filter}
            width={isMobile ? 240 : sidebarWidth}
            onFilterChange={(f) => {
              // t_b3771271: Sidebar-Layer-Facet und Toolbar-Wechsler sind dieselbe
              // Quelle (serverseitiger layer-Filter) — layerFokus mitführen.
              setLayerFokus(f.layer ?? null)
              setFilter(f)
            }}
            workspaceId={workspaceId}
          />
        )}

        {/* Resizable Drag-Handle — Sidebar Breite anpassbar (nur Desktop) */}
        {!isMobile && (
        <div
          data-testid="sidebar-resize-handle"
          onMouseDown={(e) => {
            e.preventDefault()
            setResizing(true)
            const startX = e.clientX
            const startWidth = sidebarWidth
            const onMove = (ev: MouseEvent) => {
              const delta = ev.clientX - startX
              setSidebarWidth(Math.max(180, Math.min(500, startWidth + delta)))
            }
            const onUp = () => {
              setResizing(false)
              document.removeEventListener('mousemove', onMove)
              document.removeEventListener('mouseup', onUp)
            }
            document.addEventListener('mousemove', onMove)
            document.addEventListener('mouseup', onUp)
          }}
          onTouchStart={(e) => {
            e.preventDefault()
            setResizing(true)
            const startX = e.touches[0].clientX
            const startWidth = sidebarWidth
            const onMove = (ev: TouchEvent) => {
              const delta = ev.touches[0].clientX - startX
              setSidebarWidth(Math.max(180, Math.min(500, startWidth + delta)))
            }
            const onEnd = () => {
              setResizing(false)
              document.removeEventListener('touchmove', onMove)
              document.removeEventListener('touchend', onEnd)
            }
            document.addEventListener('touchmove', onMove)
            document.addEventListener('touchend', onEnd)
          }}
          style={{
            width: 6,
            cursor: 'col-resize',
            background: resizing ? '#4c8bf5' : '#2a2e35',
            flexShrink: 0,
            transition: 'background 0.15s',
            height: '100%',
            touchAction: 'none',
          }}
        />
        )}

        {/* Tabelle */}
        <div style={{ flex: 1, minWidth: 0, overflow: 'auto', padding: 12 }}>
          {fehler && (
            <div
              style={{
                background: '#5f1d1d',
                color: '#fff',
                padding: '8px 14px',
                borderRadius: 6,
                fontSize: 13,
                marginBottom: 12,
              }}
            >
              {fehler}
            </div>
          )}

          <table
            data-testid="inventory-table"
            style={{
              width: '100%',
              borderCollapse: 'collapse',
              fontSize: 13,
            }}
          >
            <thead>
              {table.getHeaderGroups().map((hg) => (
                <tr key={hg.id}>
                  {hg.headers.map((h) => {
                    const colDef = spaltenKonfig.find((s) => s.id === h.column.id)
                    const sortierbar = !!colDef?.sortKey
                    const sortDir = sorting.find((s) => s.id === h.column.id)
                    return (
                      <th
                        key={h.id}
                        data-testid={`th-${h.column.id}`}
                        onClick={sortierbar ? () => sortiere(h.column.id) : undefined}
                        title={sortierbar ? 'Sortieren' : undefined}
                        style={{
                          textAlign: 'left',
                          padding: '8px 6px',
                          borderBottom: '1px solid #2a2e35',
                          color: sortDir ? '#4c8bf5' : '#9aa0a6',
                          fontSize: 11,
                          fontWeight: 700,
                          textTransform: 'uppercase',
                          letterSpacing: '0.05em',
                          cursor: sortierbar ? 'pointer' : 'default',
                          userSelect: 'none',
                        }}
                      >
                        {h.isPlaceholder ? null : flexRender(h.column.columnDef.header, h.getContext())}
                        {sortierbar && (sortDir
                          ? (sortDir.desc ? ' ▼' : ' ▲')
                          : ' ↕')}
                      </th>
                    )
                  })}
                </tr>
              ))}
              {/* Filter-Row (LeanIX-Parität): pro Spalte Text/Dropdown —
                  Server-Spalten koppeln an die Sidebar (Backend-WHERE), reine
                  Client-Spalten über TanStack columnFilters. */}
              <tr data-testid="filter-row">
                {table.getHeaderGroups()[0]?.headers.map((h) => {
                  const colDef = spaltenKonfig.find((s) => s.id === h.column.id)
                  const wert = spaltenFilterWert(h.column.id)
                  if (!colDef?.filterType) {
                    return <td key={`f-${h.id}`} style={{ padding: '3px 6px', borderBottom: '1px solid #2a2e35' }} />
                  }
                  const stil: React.CSSProperties = {
                    width: '100%',
                    background: '#1b1e24',
                    border: wert ? '1px solid #4c8bf5' : '1px solid #2a2e35',
                    borderRadius: 4,
                    color: '#e8eaed',
                    fontSize: 10,
                    padding: '3px 5px',
                    outline: 'none',
                  }
                  return (
                    <td key={`f-${h.id}`} style={{ padding: '3px 6px', borderBottom: '1px solid #2a2e35' }}>
                      {colDef.filterType === 'text' ? (
                        <input
                          type="text"
                          data-testid={`filter-${h.column.id}`}
                          placeholder="Filter…"
                          value={wert ?? ''}
                          onChange={(e) => setzeSpaltenFilter(h.column.id, e.target.value || undefined)}
                          style={stil}
                        />
                      ) : (
                        <select
                          data-testid={`filter-${h.column.id}`}
                          value={wert ?? ''}
                          onChange={(e) => setzeSpaltenFilter(h.column.id, e.target.value || undefined)}
                          style={stil}
                        >
                          <option value="">Alle</option>
                          {(colDef.enumOptionen ?? []).map((o) => (
                            <option key={o} value={o}>{o}</option>
                          ))}
                        </select>
                      )}
                    </td>
                  )
                })}
              </tr>
            </thead>
            <tbody>
              {table.getRowModel().rows.map((row) => {
                const node = row.original
                return (
                  <tr
                    key={row.id}
                    data-testid={`inventory-row-${node.id}`}
                    onClick={() => zeileKlick(node)}
                    onContextMenu={(e) => {
                      // Sprint 3.2: Rechtsklick → "Open Blast Radius"
                      e.preventDefault()
                      setCtxMenu({ x: e.clientX, y: e.clientY, nodeId: node.id, nodeName: node.name })
                    }}
                    style={{
                      cursor: 'pointer',
                      borderBottom: '1px solid #23262c',
                      transition: 'background 0.1s',
                    }}
                    onMouseEnter={(e) => {
                      e.currentTarget.style.background = '#23262c'
                    }}
                    onMouseLeave={(e) => {
                      e.currentTarget.style.background = 'transparent'
                    }}
                  >
                    {row.getVisibleCells().map((cell) => (
                      <td key={cell.id} style={{ padding: '8px 6px', verticalAlign: 'top' }}>
                        {flexRender(cell.column.columnDef.cell, cell.getContext())}
                      </td>
                    ))}
                  </tr>
                )
              })}
            </tbody>
          </table>

          {loading && items.length === 0 && (
            <div style={{ padding: 28, color: '#9aa0a6', fontSize: 14, textAlign: 'center' }}>
              Lade Inventory…
            </div>
          )}
          {!loading && items.length === 0 && !fehler && (
            <div style={{ padding: 28, color: '#9aa0a6', fontSize: 14, textAlign: 'center' }}>
              Keine Objekte gefunden.
            </div>
          )}

          {hasMore && (
            <button
              type="button"
              data-testid="load-more"
              onClick={() => void laden(nextCursor ?? undefined, true)}
              disabled={loading}
              style={{
                width: '100%',
                marginTop: 12,
                padding: '8px',
                background: '#23262c',
                border: '1px solid #2a2e35',
                borderRadius: 6,
                color: '#4c8bf5',
                fontSize: 13,
                cursor: 'pointer',
                fontFamily: 'system-ui, sans-serif',
                opacity: loading ? 0.5 : 1,
              }}
            >
              {loading ? 'Lade…' : 'Mehr laden'}
            </button>
          )}
        </div>
      </div>

      {/* t_1231b786: New Fact Sheet Dialog */}
      <NeuerFactSheetDialog
        offen={dialogOffen}
        workspaceId={workspaceId}
        layerFokus={layerFokus}
        onErstellt={factSheetErstellt}
        onAbbruch={() => setDialogOffen(false)}
        onFehler={(m) => zeigeToast(m, 'fehler')}
      />

      {/* t_1231b786: Toast (ok/fehler) */}
      {toast && (
        <div
          data-testid="inventory-toast"
          style={{
            position: 'fixed', bottom: 24, right: 24, zIndex: 300,
            background: toast.art === 'ok' ? '#1d3a24' : '#5f1d1d',
            color: '#fff',
            border: `1px solid ${toast.art === 'ok' ? '#22c55e' : '#ef4444'}`,
            borderRadius: 8, padding: '10px 16px', fontSize: 13,
            boxShadow: '0 8px 24px rgba(0,0,0,.5)',
            fontFamily: 'system-ui, sans-serif', maxWidth: 360,
          }}
        >
          {toast.art === 'ok' ? '✅ ' : '❌ '}{toast.text}
        </div>
      )}

      {/* Data Quality Insights Drawer */}
      <DataQualityInsights
        offen={qualityOffen}
        onSchliessen={() => setQualityOffen(false)}
        items={items}
      />

      {/* FullView Slide-Over */}
      <FullView
        nodeId={selectedNodeId}
        workspaceId={workspaceId}
        offen={fullViewOffen}
        onSchliessen={() => setFullViewOffen(false)}
        onBridgeOeffnen={(eamOid) => {
          setFullViewOffen(false)
          window.location.hash = `#/bridge/${eamOid}`
        }}
        onGeloescht={() => {
          // t_2a4387b4: Tabelle nach Soft-Delete aktualisieren (first page
          // neu laden; Pager/Filter-Counts stimmen danach wieder).
          setItems((prev) => prev.filter((it) => it.id !== selectedNodeId))
          setTotalCount((tc) => Math.max(0, tc - 1))
          void laden()
        }}
      />

      {/* Table View: Field Chooser (Sichtbarkeit + DnD-Reihenfolge) */}
      <SpaltenPanel
        offen={spaltenPanelOffen}
        onSchliessen={() => setSpaltenPanelOffen(false)}
        spalten={spaltenKonfig}
        onChange={setSpaltenKonfig}
        workspaceId={workspaceId}
      />

      {/* Command Palette (Sprint 2.2): GLOBAL in App.tsx gemountet — hier nur
           der 'open-eam-node'-Listener oben. */}

      {/* Sprint 3.2: Kontextmenü "Open Blast Radius" (Rechtsklick) */}
      {ctxMenu && (
        <>
          <div
            style={{ position: 'fixed', inset: 0, zIndex: 1499 }}
            onClick={() => setCtxMenu(null)}
            onContextMenu={(e) => { e.preventDefault(); setCtxMenu(null) }}
          />
          <div
            style={{
              position: 'fixed', top: ctxMenu.y, left: ctxMenu.x, zIndex: 1500,
              background: '#1e2128', border: '1px solid #2a2e35', borderRadius: 8,
              boxShadow: '0 8px 24px rgba(0,0,0,.5)', minWidth: 200,
              padding: '4px 0', fontFamily: 'system-ui, sans-serif',
            }}
          >
            <div style={{
              padding: '6px 12px', fontSize: 11, color: '#6b7280',
              borderBottom: '1px solid #2a2e35', marginBottom: 2,
              overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', maxWidth: 280,
            }}>{ctxMenu.nodeName}</div>
            <button
              type="button"
              onClick={() => {
                // Diagrams-Route öffnen + Blast-Radius-Event feuern (Diagrams hört darauf)
                window.dispatchEvent(new CustomEvent('open-blast-radius', { detail: { node_id: ctxMenu.nodeId } }))
                window.location.hash = '#/diagrams'
                setCtxMenu(null)
              }}
              style={{
                width: '100%', background: 'none', border: 'none', color: '#e8eaed',
                padding: '8px 12px', textAlign: 'left', cursor: 'pointer',
                fontSize: 13, fontFamily: 'system-ui, sans-serif',
                display: 'flex', alignItems: 'center', gap: 8,
              }}
              onMouseEnter={(e) => { e.currentTarget.style.background = '#23262c' }}
              onMouseLeave={(e) => { e.currentTarget.style.background = 'transparent' }}
            >💥 Blast Radius öffnen</button>
            <button
              type="button"
              onClick={() => {
                setSelectedNodeId(ctxMenu.nodeId)
                setFullViewOffen(true)
                setCtxMenu(null)
              }}
              style={{
                width: '100%', background: 'none', border: 'none', color: '#e8eaed',
                padding: '8px 12px', textAlign: 'left', cursor: 'pointer',
                fontSize: 13, fontFamily: 'system-ui, sans-serif',
                display: 'flex', alignItems: 'center', gap: 8,
              }}
              onMouseEnter={(e) => { e.currentTarget.style.background = '#23262c' }}
              onMouseLeave={(e) => { e.currentTarget.style.background = 'transparent' }}
            >📋 Objekt öffnen</button>
          </div>
        </>
      )}
    </div>
  )
}
