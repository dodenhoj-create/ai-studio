// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

/**
 * FullView (Sprint 2.1) — Detailansicht eines EAM-Knotens als Slide-Over Drawer.
 *
 * Zeigt: Name, Type, Layer, Status, Quality Seal, Completion %, Beschreibung,
 * Ownership (4 Säulen), Edges (Beziehungen), Revisions (Audit-Trail).
 */

import { useEffect, useState } from 'react'
import { api, type EamNodeDetail } from './api'
import AiActEditor from './AiActEditor'

/** Lesbares Label für den Quality-Seal-State. */
function sealLabel(state: string): { icon: string; text: string; farbe: string } {
  const map: Record<string, { icon: string; text: string; farbe: string }> = {
    approved: { icon: '✅', text: 'Approved', farbe: '#22c55e' },
    draft: { icon: '📝', text: 'Draft', farbe: '#3b82f6' },
    rejected: { icon: '❌', text: 'Rejected', farbe: '#ef4444' },
    broken: { icon: '🔧', text: 'Broken', farbe: '#f59e0b' },
  }
  return map[state?.toLowerCase()] ?? { icon: '❓', text: state, farbe: '#9aa0a6' }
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

/** Lifecycle-Metadaten (Sprint 1.4, §2.2 polymorph) — Farbe + Klasse je Typ. */
function lifecycleMeta(type: string, status: string): { text: string; farbe: string; klasse: string } {
  const klasse = (
    ['RunEnvironment', 'Application', 'ITComponent', 'Interface', 'TechnicalStack', 'Provider', 'DataObject'].includes(type) ? 'A'
      : ['Objective', 'BusinessCapability', 'Process', 'UserGroup'].includes(type) ? 'B'
      : ['ITArchitecture', 'Project'].includes(type) ? 'C'
      : 'D'
  )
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
  const m = map[status?.toUpperCase()] ?? { farbe: '#9aa0a6', text: status }
  return { ...m, klasse }
}

export default function FullView({ nodeId, workspaceId, offen, onSchliessen, onBridgeOeffnen, onGeloescht }: {
  nodeId: string | null
  workspaceId: string
  offen: boolean
  onSchliessen: () => void
  /** Sprint 4.1: Split-Screen Bridge Mode öffnen (Top-Down). */
  onBridgeOeffnen?: (eamOid: string) => void
  /** t_2a4387b4: nach erfolgreichem Löschen (Inventory-Reload durch die Eltern-Komponente). */
  onGeloescht?: (nodeId: string) => void
}) {
  const [detail, setDetail] = useState<EamNodeDetail | null>(null)
  const [loading, setLoading] = useState(false)
  const [fehler, setFehler] = useState('')
  const [reloadTick, setReloadTick] = useState(0)
  /** Bestätigungs-Dialog "wirklich löschen?" (t_2a4387b4). */
  const [loeschDialog, setLoeschDialog] = useState(false)
  const [loeschenLaeuft, setLoeschenLaeuft] = useState(false)
  /** Edit-Modus Name/Beschreibung (t_5794b188): Inline-Formular im Drawer. */
  const [editModus, setEditModus] = useState(false)
  const [editName, setEditName] = useState('')
  const [editBeschreibung, setEditBeschreibung] = useState('')
  // LeanIX-Parität: neue Felder
  const [editBusinessCriticality, setEditBusinessCriticality] = useState('')
  const [editKritisStatus, setEditKritisStatus] = useState('')
  const [editLxAiUsage, setEditLxAiUsage] = useState('')
  const [editRto, setEditRto] = useState('')
  const [editRpo, setEditRpo] = useState('')
  const [speichere, setSpeichere] = useState(false)
  /** Toast-Meldung (FullView lokal, kein App-Kanal nötig). */
  const [toast, setToast] = useState<{ text: string; art: 'ok' | 'info' | 'fehler' } | null>(null)

  const ladeDetail = () => { setReloadTick((t) => t + 1) }

  useEffect(() => {
    if (!offen || !nodeId) {
      setDetail(null)
      return
    }
    let aktiv = true
    setLoading(true)
    setFehler('')
    // t_5794b188: Node-Wechsel → Edit-Formular resetten, sonst zeigen die
    // Felder die Werte des vorherigen Fact Sheets.
    setEditModus(false)
    api.eamInventoryNode(nodeId, workspaceId)
      .then((d) => {
        if (aktiv) {
          setDetail(d)
          // LeanIX-Parität: Edit-Felder aus Node befüllen
          const n = d.node
          setEditBusinessCriticality(n?.business_criticality || '')
          setEditKritisStatus(n?.kritis_status || '')
          setEditLxAiUsage(n?.lx_ai_usage || '')
          setEditRto(n?.rto || '')
          setEditRpo(n?.rpo || '')
        }
      })
      .catch((e) => { if (aktiv) setFehler(e instanceof Error ? e.message : String(e)) })
      .finally(() => { if (aktiv) setLoading(false) })
    return () => { aktiv = false }
  }, [offen, nodeId, workspaceId, reloadTick])

  // Toast nach 4s automatisch ausblenden
  useEffect(() => {
    if (!toast) return
    const t = setTimeout(() => setToast(null), 4000)
    return () => clearTimeout(t)
  }, [toast])

  // ESC schließt den Drawer (wenn der Löschen-Dialog offen ist, schließt ESC
  // stattdessen den Dialog — t_2a4387b4)
  useEffect(() => {
    if (!offen) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return
      if (loeschDialog) {
        setLoeschDialog(false)
        return
      }
      onSchliessen()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [offen, onSchliessen, loeschDialog])

  // t_5794b188: Name/Beschreibung speichern (rev-basierte optimistic
  // concurrency). Felder per REST aus den Detail-Daten vorbelegen, damit der
  // Anwender nichts überschreibt, das zwischenzeitlich geändert wurde.
  const bearbeitenStarten = () => {
    if (!node) return
    setEditName(node.name)
    setEditBeschreibung(node.description ?? '')
    setEditModus(true)
  }

  const editsVerwerfen = () => setEditModus(false)

  const speichereEdits = async () => {
    if (!node) return
    const neuerName = editName.trim()
    if (!neuerName) {
      setToast({ text: 'Name darf nicht leer sein.', art: 'fehler' })
      return
    }
    setSpeichere(true)
    try {
      await api.eamNodeUpdate(node.id, workspaceId, {
        rev: node.rev,
        name: neuerName,
        description: editBeschreibung.trim(),
        // LeanIX-Parität: neue Felder (nur wenn gesetzt)
        business_criticality: editBusinessCriticality || undefined,
        kritis_status: editKritisStatus || undefined,
        lx_ai_usage: editLxAiUsage || undefined,
        rto: editRto.trim() || undefined,
        rpo: editRpo.trim() || undefined,
      })
      setToast({ text: 'Fact Sheet gespeichert.', art: 'ok' })
      setEditModus(false)
      ladeDetail()
    } catch (e) {
      setToast({ text: e instanceof Error ? e.message : String(e), art: 'fehler' })
    } finally {
      setSpeichere(false)
    }
  }

  if (!offen) return null

  const node = detail?.node
  const seal = node ? sealLabel(node.lx_state) : null
  const completion = node ? Math.round(node.completion_score * 100) : null

  return (
    <>
      {/* Backdrop */}
      <div
        data-testid="fullview-backdrop"
        onClick={onSchliessen}
        style={{
          position: 'fixed',
          inset: 0,
          background: 'rgba(0,0,0,0.4)',
          zIndex: 1000,
          transition: 'opacity 0.2s',
        }}
      />
      {/* Toast (Speichern/Validierung, t_b61098f8) */}
      {toast && (
        <div
          data-testid="fullview-toast"
          style={{
            position: 'fixed', bottom: 18, right: 18, zIndex: 1002,
            maxWidth: 420, padding: '10px 14px', borderRadius: 8,
            fontSize: 12, color: '#fff',
            background: toast.art === 'fehler' ? '#7f1d1d'
              : toast.art === 'ok' ? '#14532d' : '#1e3a5f',
            border: `1px solid ${toast.art === 'fehler' ? '#ef4444'
              : toast.art === 'ok' ? '#22c55e' : '#4c8bf5'}`,
            boxShadow: '0 4px 16px rgba(0,0,0,0.5)',
          }}
        >
          {toast.text}
        </div>
      )}

      {/* t_2a4387b4: Bestätigungs-Dialog "wirklich löschen?" — Overlay über
          dem Drawer (zIndex 1003), bewusst KEIN window.confirm (Testbarkeit +
          konsistentes Dark-Theme). */}
      {loeschDialog && node && (
        <div
          data-testid="fullview-delete-dialog"
          style={{
            position: 'fixed', inset: 0, zIndex: 1003,
            background: 'rgba(0,0,0,0.5)',
            display: 'flex', alignItems: 'center', justifyContent: 'center',
          }}
          onClick={() => { if (!loeschenLaeuft) setLoeschDialog(false) }}
        >
          <div
            style={{
              background: '#1e2128', border: '1px solid #ef4444',
              borderRadius: 10, padding: '20px 22px', maxWidth: 360, width: '90%',
              boxShadow: '0 8px 32px rgba(0,0,0,0.6)',
              fontFamily: 'system-ui, sans-serif',
            }}
            onClick={(e) => e.stopPropagation()}
          >
            <div style={{ fontSize: 15, fontWeight: 700, color: '#e8eaed', marginBottom: 8 }}>
              Fact Sheet „{node.name}" wirklich löschen?
            </div>
            <div style={{ fontSize: 12, color: '#9aa0a6', lineHeight: 1.5, marginBottom: 16 }}>
              Das Fact Sheet wird entfernt (Soft-Delete) und verschwindet aus dem
              Inventory. Beziehungen zu anderen Fact Sheets werden mitgelöscht.
            </div>
            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8 }}>
              <button
                type="button"
                data-testid="fullview-delete-cancel"
                disabled={loeschenLaeuft}
                onClick={() => setLoeschDialog(false)}
                style={{
                  fontSize: 12, padding: '6px 14px', cursor: 'pointer',
                  color: '#e8eaed', background: '#23262c',
                  border: '1px solid #3d5175', borderRadius: 6,
                  fontFamily: 'system-ui, sans-serif',
                }}
              >
                Abbrechen
              </button>
              <button
                type="button"
                data-testid="fullview-delete-confirm"
                disabled={loeschenLaeuft}
                onClick={async () => {
                  setLoeschenLaeuft(true)
                  try {
                    await api.eamNodeLoeschen(node.id, workspaceId)
                    setLoeschDialog(false)
                    setToast({ text: `Fact Sheet „${node.name}" gelöscht`, art: 'ok' })
                    onGeloescht?.(node.id)
                    // Drawer nach kurzer Toast-Sichtbarkeit schließen.
                    setTimeout(() => onSchliessen(), 1200)
                  } catch (e) {
                    setLoeschDialog(false)
                    setToast({
                      text: e instanceof Error ? e.message : String(e),
                      art: 'fehler',
                    })
                  } finally {
                    setLoeschenLaeuft(false)
                  }
                }}
                style={{
                  fontSize: 12, padding: '6px 14px', cursor: loeschenLaeuft ? 'wait' : 'pointer',
                  color: '#fff', background: '#b91c1c',
                  border: '1px solid #ef4444', borderRadius: 6, fontWeight: 700,
                  fontFamily: 'system-ui, sans-serif',
                  opacity: loeschenLaeuft ? 0.6 : 1,
                }}
              >
                {loeschenLaeuft ? 'Lösche…' : 'Löschen'}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Drawer */}
      <div
        data-testid="fullview-drawer"
        style={{
          position: 'fixed',
          top: 0,
          right: 0,
          width: 480,
          maxWidth: '90vw',
          height: '100vh',
          background: '#1e2128',
          borderLeft: '1px solid #2a2e35',
          zIndex: 1001,
          display: 'flex',
          flexDirection: 'column',
          fontFamily: 'system-ui, sans-serif',
          boxShadow: '-4px 0 24px rgba(0,0,0,0.4)',
        }}
      >
        {/* Header */}
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: 10,
            padding: '14px 20px',
            borderBottom: '1px solid #2a2e35',
          }}
        >
          <button
            type="button"
            data-testid="fullview-close"
            onClick={onSchliessen}
            style={{
              background: 'transparent',
              border: 'none',
              color: '#9aa0a6',
              fontSize: 18,
              cursor: 'pointer',
              padding: '2px 6px',
            }}
          >
            ✕
          </button>
          <span style={{ fontSize: 15, fontWeight: 700, color: '#e8eaed', flex: 1 }}>
            {editModus ? (
              <input
                data-testid="fullview-edit-name"
                value={editName}
                onChange={(e) => setEditName(e.target.value)}
                style={{
                  width: '100%',
                  background: '#23262c',
                  border: '1px solid #4c8bf5',
                  borderRadius: 4,
                  color: '#e8eaed',
                  fontSize: 14,
                  fontWeight: 700,
                  padding: '4px 8px',
                  fontFamily: 'system-ui, sans-serif',
                }}
              />
            ) : (
              node ? `${node.name}` : 'Lade…'
            )}
          </span>
          {node && (
            <span
              style={{
                fontSize: 10,
                color: '#9aa0a6',
                border: '1px solid #3d5175',
                borderRadius: 4,
                padding: '1px 6px',
              }}
            >
              {node.node_type}
            </span>
          )}
          {/* t_5794b188: Bearbeiten-Button — öffnet den Edit-Modus für
              Name/Beschreibung (Inline-Formular unterhalb des Headers). */}
          {node && (
            <button
              type="button"
              data-testid="fullview-edit-btn"
              onClick={() => (editModus ? setEditModus(false) : bearbeitenStarten())}
              title="Name und Beschreibung bearbeiten"
              style={{
                fontSize: 10,
                color: '#4c8bf5',
                fontWeight: 700,
                background: 'rgba(76,139,245,.15)',
                border: '1px solid #4c8bf5',
                borderRadius: 6,
                padding: '4px 8px',
                cursor: 'pointer',
                fontFamily: 'system-ui, sans-serif',
                whiteSpace: 'nowrap',
              }}
            >
              {editModus ? '✕ Schließen' : '✏️ Bearbeiten'}
            </button>
          )}
          {/* t_2a4387b4: Löschen-Button (Soft-Delete, RBAC Admin/Owner —
              Backend lehnt 403 ab; Button hier bewusst immer sichtbar, damit
              Owner-Nicht-Admins die Aktion ebenfalls erreichen). */}
          {node && (
            <button
              type="button"
              data-testid="fullview-delete-btn"
              onClick={() => setLoeschDialog(true)}
              title="Fact Sheet löschen (Soft-Delete, kann via Admin wiederhergestellt werden)"
              style={{
                fontSize: 10,
                color: '#f87171',
                fontWeight: 700,
                background: 'rgba(239,68,68,.12)',
                border: '1px solid #ef4444',
                borderRadius: 6,
                padding: '4px 8px',
                cursor: 'pointer',
                fontFamily: 'system-ui, sans-serif',
                whiteSpace: 'nowrap',
              }}
            >
              🗑 Löschen
            </button>
          )}
          {/* Sprint 4.1: Top-Down für Application/ITArchitecture auf Ebene 1.
              v005-rev2: Der Button initialisiert per 🚀 ein KI-Studio-Projekt
              (bridge/initialize-project) und öffnet danach die Bridge-View. */}
          {node && ['Application', 'ITArchitecture', 'application', 'it_architecture'].includes(node.node_type)
            && onBridgeOeffnen && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
              <button
                type="button"
                data-testid="open-in-ki-studio-btn"
                onClick={async () => {
                  // v005-TopDown: erst Projekt initialisieren (erzeugt die
                  // idee mit vererbten Attributen), dann Bridge öffnen.
                  // Bereits verknüpfte Application: kein zweites Projekt —
                  // initialize liefert 409 nur bei anderem Knoten; hier
                  // tolerieren wir beide Fälle und öffnen die Bridge.
                  try {
                    await api.bridgeInitialize({
                      workspace_id: workspaceId, node_id: node.id,
                    })
                  } catch (e) {
                    console.warn('bridge initialize:', e)
                  }
                  // Hash erst NACH dem Initialize setzen, damit zurBridgeOeffnen
                  // den frischen linked_idee_oid aus dem Inventory liest.
                  onBridgeOeffnen(node.id)
                }}
                title="KI-Studio-Projekt aus dieser Application initialisieren + Split-Screen Bridge öffnen"
                style={{
                  fontSize: 10,
                  color: '#4c8bf5',
                  fontWeight: 700,
                  background: 'rgba(76,139,245,.15)',
                  border: '1px solid #4c8bf5',
                  borderRadius: 6,
                  padding: '4px 8px',
                  cursor: 'pointer',
                  fontFamily: 'system-ui, sans-serif',
                  whiteSpace: 'nowrap',
                }}
              >
                🚀 In KI-Entwicklung öffnen
              </button>
            </div>
          )}
        </div>

        {/* t_5794b188: Edit-Formular Name/Beschreibung (unterhalb des Headers,
            über dem Body — Speichern/Abbrechen direkt sichtbar). */}
        {editModus && node && (
          <div
            data-testid="fullview-edit-form"
            style={{
              padding: '12px 20px',
              borderTop: '1px solid #2a2e35',
              borderBottom: '1px solid #2a2e35',
              background: '#1a1d23',
            }}
          >
            <div style={{ fontSize: 11, fontWeight: 700, color: '#9aa0a6', marginBottom: 6 }}>
              Beschreibung
            </div>
            <textarea
              data-testid="fullview-edit-beschreibung"
              rows={4}
              value={editBeschreibung}
              onChange={(e) => setEditBeschreibung(e.target.value)}
              style={{
                width: '100%',
                background: '#23262c',
                border: '1px solid #2a2e35',
                borderRadius: 4,
                color: '#e8eaed',
                fontSize: 13,
                padding: '6px 8px',
                fontFamily: 'system-ui, sans-serif',
                resize: 'vertical',
              }}
            />

            {/* LeanIX-Parität: Business Criticality */}
            <div style={{ fontSize: 11, fontWeight: 700, color: '#9aa0a6', marginBottom: 6, marginTop: 10 }}>
              Business Criticality
            </div>
            <select
              data-testid="fullview-edit-criticality"
              value={editBusinessCriticality}
              onChange={(e) => setEditBusinessCriticality(e.target.value)}
              style={{ width: '100%', background: '#23262c', border: '1px solid #2a2e35', borderRadius: 4, color: '#e8eaed', fontSize: 13, padding: '6px 8px', cursor: 'pointer' }}
            >
              <option value="">— nicht gesetzt —</option>
              <option value="businessCritical">🔴 Business Critical</option>
              <option value="businessOperational">🟠 Business Operational</option>
              <option value="businessSupportive">🟡 Business Supportive</option>
              <option value="businessAdministrative">⚪ Business Administrative</option>
            </select>

            {/* KRITIS Relevanz */}
            <div style={{ fontSize: 11, fontWeight: 700, color: '#9aa0a6', marginBottom: 6, marginTop: 10 }}>
              KRITIS Relevanz
            </div>
            <select
              data-testid="fullview-edit-kritis"
              value={editKritisStatus}
              onChange={(e) => setEditKritisStatus(e.target.value)}
              style={{ width: '100%', background: '#23262c', border: '1px solid #2a2e35', borderRadius: 4, color: '#e8eaed', fontSize: 13, padding: '6px 8px', cursor: 'pointer' }}
            >
              <option value="">— nicht gesetzt —</option>
              <option value="notInKritisScope">✅ Not in KRITIS Scope</option>
              <option value="critical">🔴 Critical</option>
              <option value="high">🟠 High</option>
              <option value="moderate">🟡 Moderate</option>
              <option value="low">🟢 Low</option>
            </select>

            {/* AI Usage */}
            <div style={{ fontSize: 11, fontWeight: 700, color: '#9aa0a6', marginBottom: 6, marginTop: 10 }}>
              AI Usage
            </div>
            <select
              data-testid="fullview-edit-ai-usage"
              value={editLxAiUsage}
              onChange={(e) => setEditLxAiUsage(e.target.value)}
              style={{ width: '100%', background: '#23262c', border: '1px solid #2a2e35', borderRadius: 4, color: '#e8eaed', fontSize: 13, padding: '6px 8px', cursor: 'pointer' }}
            >
              <option value="">— nicht gesetzt —</option>
              <option value="none">Keine AI</option>
              <option value="aiEnabled">AI Enabled</option>
              <option value="inference">Inference</option>
              <option value="training">Training</option>
              <option value="fine-tuning">Fine-Tuning</option>
              <option value="hosting">Hosting</option>
            </select>

            {/* RTO / RPO */}
            <div style={{ display: 'flex', gap: 8, marginTop: 10 }}>
              <div style={{ flex: 1 }}>
                <div style={{ fontSize: 11, fontWeight: 700, color: '#9aa0a6', marginBottom: 6 }}>
                  RTO (Recovery Time)
                </div>
                <input
                  data-testid="fullview-edit-rto"
                  value={editRto}
                  onChange={(e) => setEditRto(e.target.value)}
                  placeholder="z.B. 4h"
                  style={{ width: '100%', background: '#23262c', border: '1px solid #2a2e35', borderRadius: 4, color: '#e8eaed', fontSize: 13, padding: '6px 8px' }}
                />
              </div>
              <div style={{ flex: 1 }}>
                <div style={{ fontSize: 11, fontWeight: 700, color: '#9aa0a6', marginBottom: 6 }}>
                  RPO (Recovery Point)
                </div>
                <input
                  data-testid="fullview-edit-rpo"
                  value={editRpo}
                  onChange={(e) => setEditRpo(e.target.value)}
                  placeholder="z.B. 1h"
                  style={{ width: '100%', background: '#23262c', border: '1px solid #2a2e35', borderRadius: 4, color: '#e8eaed', fontSize: 13, padding: '6px 8px' }}
                />
              </div>
            </div>

            <div style={{ display: 'flex', gap: 8, marginTop: 10 }}>
              <button
                type="button"
                data-testid="fullview-edit-speichern"
                onClick={speichereEdits}
                disabled={speichere}
                style={{
                  fontSize: 12, fontWeight: 700, cursor: speichere ? 'wait' : 'pointer',
                  color: '#fff', background: speichere ? '#3d5175' : '#4c8bf5',
                  border: 'none', borderRadius: 6, padding: '6px 14px',
                  fontFamily: 'system-ui, sans-serif',
                }}
              >
                {speichere ? 'Speichere…' : '💾 Speichern'}
              </button>
              <button
                type="button"
                data-testid="fullview-edit-abbrechen"
                onClick={editsVerwerfen}
                disabled={speichere}
                style={{
                  fontSize: 12, cursor: speichere ? 'wait' : 'pointer',
                  color: '#9aa0a6', background: 'transparent',
                  border: '1px solid #2a2e35', borderRadius: 6, padding: '6px 14px',
                  fontFamily: 'system-ui, sans-serif',
                }}
              >
                Abbrechen
              </button>
            </div>
          </div>
        )}

        {/* Body */}
        <div style={{ flex: 1, overflowY: 'auto', padding: '16px 20px' }}>
          {loading && (
            <div style={{ color: '#9aa0a6', fontSize: 13 }}>Lade Details…</div>
          )}
          {fehler && (
            <div style={{ color: '#f87171', fontSize: 13, marginBottom: 12 }}>{fehler}</div>
          )}

          {node && (
            <>
              {/* Meta-Zeile */}
              <div
                style={{
                  display: 'flex',
                  gap: 8,
                  flexWrap: 'wrap',
                  marginBottom: 16,
                }}
              >
                <span
                  style={{
                    fontSize: 11,
                    color: '#4c8bf5',
                    background: 'rgba(76,139,245,0.12)',
                    border: '1px solid #4c8bf5',
                    borderRadius: 4,
                    padding: '2px 8px',
                  }}
                >
                  {layerLabel(node.layer)}
                </span>
                {seal && (
                  <span
                    style={{
                      fontSize: 11,
                      color: seal.farbe,
                      background: `${seal.farbe}18`,
                      border: `1px solid ${seal.farbe}`,
                      borderRadius: 4,
                      padding: '2px 8px',
                    }}
                  >
                    {seal.icon} {seal.text}
                  </span>
                )}
                <span
                  style={{
                    fontSize: 11,
                    color: (() => {
                      const m = lifecycleMeta(node.node_type, node.status)
                      return m.farbe
                    })(),
                    background: 'rgba(154,160,166,0.12)',
                    border: '1px solid ' + lifecycleMeta(node.node_type, node.status).farbe,
                    borderRadius: 4,
                    padding: '2px 8px',
                  }}
                >
                  {(() => {
                    const m = lifecycleMeta(node.node_type, node.status)
                    return `${m.klasse}·${m.text}`
                  })()}
                </span>
                {completion !== null && (
                  <span
                    style={{
                      fontSize: 11,
                      color: '#9aa0a6',
                      background: 'rgba(154,160,166,0.12)',
                      border: '1px solid rgba(154,160,166,0.35)',
                      borderRadius: 4,
                      padding: '2px 8px',
                    }}
                  >
                    {completion}% vollständig
                  </span>
                )}
              </div>

              {/* Beschreibung */}
              {node.description && (
                <div style={{ marginBottom: 20 }}>
                  <div
                    style={{
                      fontSize: 11,
                      fontWeight: 700,
                      color: '#9aa0a6',
                      textTransform: 'uppercase',
                      letterSpacing: '0.05em',
                      marginBottom: 6,
                    }}
                  >
                    Beschreibung
                  </div>
                  <div style={{ fontSize: 13, color: '#e8eaed', lineHeight: 1.5 }}>
                    {node.description}
                  </div>
                </div>
              )}

              {/* Ownership */}
              <div style={{ marginBottom: 20 }}>
                <div
                  style={{
                    fontSize: 11,
                    fontWeight: 700,
                    color: '#9aa0a6',
                    textTransform: 'uppercase',
                    letterSpacing: '0.05em',
                    marginBottom: 6,
                  }}
                >
                  Ownership
                </div>
                <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                  {([
                    ['Business Owner', node.business_owner_id],
                    ['Data Owner', node.data_owner_id],
                    ['IT Owner', node.it_owner_id],
                    ['AI Owner', node.ai_owner_id],
                  ] as [string, string | null][]).map(([label, ownerId]) => (
                    <div
                      key={label}
                      style={{
                        display: 'flex',
                        justifyContent: 'space-between',
                        alignItems: 'center',
                        padding: '6px 10px',
                        background: '#23262c',
                        borderRadius: 6,
                        fontSize: 12,
                      }}
                    >
                      <span style={{ color: '#e8eaed' }}>{label}</span>
                      <span style={{ color: ownerId ? '#4c8bf5' : '#6b7280' }}>
                        {ownerId ? ownerId.slice(0, 8) + '…' : '—'}
                      </span>
                    </div>
                  ))}
                </div>
              </div>

              {/* Edges */}
              {detail && detail.edges.length > 0 && (
                <div style={{ marginBottom: 20 }}>
                  <div
                    style={{
                      fontSize: 11,
                      fontWeight: 700,
                      color: '#9aa0a6',
                      textTransform: 'uppercase',
                      letterSpacing: '0.05em',
                      marginBottom: 6,
                    }}
                  >
                    Beziehungen ({detail.edges.length})
                  </div>
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                    {detail.edges.map((e) => (
                      <div
                        key={e.id}
                        style={{
                          fontSize: 12,
                          color: '#e8eaed',
                          padding: '4px 8px',
                          background: '#23262c',
                          borderRadius: 4,
                        }}
                      >
                        {e.source_id === node.id ? '→' : '←'} {e.edge_type}{' '}
                        <span style={{ color: '#9aa0a6' }}>
                          ({e.source_id === node.id ? e.target_type : e.source_type})
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* Revisions */}
              {detail && detail.revisions.length > 0 && (
                <div style={{ marginBottom: 20 }}>
                  <div
                    style={{
                      fontSize: 11,
                      fontWeight: 700,
                      color: '#9aa0a6',
                      textTransform: 'uppercase',
                      letterSpacing: '0.05em',
                      marginBottom: 6,
                    }}
                  >
                    Änderungshistorie (letzte {Math.min(detail.revisions.length, 20)})
                  </div>
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                    {detail.revisions.map((r) => (
                      <div
                        key={r.id}
                        style={{
                          fontSize: 11,
                          color: '#9aa0a6',
                          padding: '4px 8px',
                          background: '#23262c',
                          borderRadius: 4,
                        }}
                      >
                        <span style={{ color: '#e8eaed' }}>rev {r.rev}</span>{' '}
                        {r.change_type} · {new Date(r.changed_at).toLocaleString('de-DE')}
                        {r.changed_by && ` · ${r.changed_by.slice(0, 8)}…`}
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* EU AI Act (t_b61098f8): Compliance-Sektion mit Editoren */}
              {node && (
                <div style={{ marginBottom: 20 }}>
                  <div
                    style={{
                      fontSize: 11,
                      fontWeight: 700,
                      color: '#9aa0a6',
                      textTransform: 'uppercase',
                      letterSpacing: '0.05em',
                      marginBottom: 6,
                    }}
                  >
                    🛡️ EU AI Act
                  </div>
                  <AiActEditor
                    node={node}
                    workspaceId={workspaceId}
                    onGespeichert={ladeDetail}
                    onToast={(text, art) => setToast({ text, art: art ?? 'info' })}
                  />
                </div>
              )}

              {/* Properties */}
              {Object.keys(node.properties).length > 0 && (
                <div>
                  <div
                    style={{
                      fontSize: 11,
                      fontWeight: 700,
                      color: '#9aa0a6',
                      textTransform: 'uppercase',
                      letterSpacing: '0.05em',
                      marginBottom: 6,
                    }}
                  >
                    Eigenschaften
                  </div>
                  <pre
                    style={{
                      fontSize: 11,
                      color: '#e8eaed',
                      background: '#23262c',
                      padding: 10,
                      borderRadius: 6,
                      overflow: 'auto',
                      lineHeight: 1.4,
                    }}
                  >
                    {JSON.stringify(node.properties, null, 2)}
                  </pre>
                </div>
              )}
            </>
          )}
        </div>
      </div>
    </>
  )
}
