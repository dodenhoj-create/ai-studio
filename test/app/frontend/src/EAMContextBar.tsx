// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

import { useEffect, useState } from 'react'
import { api, type DriftStatusAntwort, type EamGuardrails } from './api'

interface Props {
  projektId: string
  onSyncToEam?: () => void
}

/** EAM Context Bar (konzept_julyve_005 §3.6.C) — zeigt verknüpfte Application,
 *  RunEnvironment, Live-Drift-Status und die 4 Owner am oberen Rand des KI-Studios.
 */
export default function EAMContextBar({ projektId, onSyncToEam }: Props) {
  const [driftStatus, setDriftStatus] = useState<DriftStatusAntwort | null>(null)
  const [guardrails, setGuardrails] = useState<EamGuardrails | null>(null)
  const [eamObjekt, setEamObjekt] = useState<{ id: string; type: string; title: string } | null>(null)
  const [, setLaden] = useState(true)
  const [fehler, setFehler] = useState('')

  useEffect(() => {
    let aktiv = true
    void (async () => {
      try {
        const status = await api.driftStatus(projektId)
        if (!aktiv) return
        setDriftStatus(status)
        if (status.eam_kontext) {
          setEamObjekt(status.eam_kontext)
          try {
            const g = await api.eamGuardrails(status.eam_kontext.id)
            if (aktiv) setGuardrails(g.guardrails)
          } catch { /* Guardrails nicht kritisch */ }
        }
      } catch (e) {
        if (aktiv) setFehler(e instanceof Error ? e.message : String(e))
      } finally {
        if (aktiv) setLaden(false)
      }
    })()
    return () => { aktiv = false }
  }, [projektId])

  const driftFarbe = driftStatus?.drift === 'VIOLATION' ? '#ef4444'
    : driftStatus?.drift === 'WARNING' ? '#f59e0b' : '#22c55e'
  const driftIcon = driftStatus?.drift === 'VIOLATION' ? '🛡️❌'
    : driftStatus?.drift === 'WARNING' ? '🛡️⚠️' : '🛡️✅'

  return (
    <div style={{
      display: 'flex', alignItems: 'center', gap: 12, padding: '6px 12px',
      background: '#1a1d23', borderBottom: '1px solid #2a2e35',
      fontFamily: 'system-ui, sans-serif', fontSize: 12, color: '#e8eaed',
      flexWrap: 'wrap',
    }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
        <span style={{ color: '#6b7280' }}>🔗</span>
        {eamObjekt ? (
          <>
            <span style={{ color: '#4c8bf5', fontWeight: 600 }}>
              {eamObjekt.type === 'application' ? '🟦' : '🏛️'} {eamObjekt.title}
            </span>
            <span style={{ color: '#6b7280', fontSize: 10 }}>({eamObjekt.type})</span>
          </>
        ) : (
          <span style={{ color: '#6b7280', fontStyle: 'italic' }}>Keine EAM-Verknüpfung</span>
        )}
      </div>
      {guardrails?.run_env && (
        <div style={{ display: 'flex', alignItems: 'center', gap: 4 }}>
          <span style={{ color: '#6b7280' }}>🖥️</span>
          <span>{guardrails.run_env}</span>
        </div>
      )}
      <div style={{
        display: 'flex', alignItems: 'center', gap: 4,
        color: driftFarbe, fontWeight: 600,
      }}>
        {driftIcon}
        <span>Drift: {driftStatus?.drift ?? '…'}</span>
        {driftStatus && driftStatus.anzahl_violations > 0 && (
          <span style={{
            background: '#ef4444', color: '#fff', borderRadius: 4,
            padding: '0 4px', fontSize: 10,
          }}>
            {driftStatus.anzahl_violations}
          </span>
        )}
      </div>
      {guardrails?.owners && (
        <div style={{ display: 'flex', gap: 8, marginLeft: 'auto', alignItems: 'center' }}>
          {(['business', 'data', 'it', 'ai'] as const).map((rolle) => {
            const name = guardrails.owners[rolle]
            const label = { business: 'BO', data: 'DO', it: 'IO', ai: 'AO' }[rolle]
            return (
              <span
                key={rolle}
                title={`${label}: ${name ?? 'nicht zugewiesen'}`}
                style={{
                  fontSize: 10, color: name ? '#e8eaed' : '#6b7280',
                  border: `1px solid ${name ? '#3d5175' : '#2a2e35'}`,
                  borderRadius: 4, padding: '1px 4px',
                }}
              >
                {label}: {name ?? '—'}
              </span>
            )
          })}
        </div>
      )}
      {onSyncToEam && (
        <button
          onClick={onSyncToEam}
          title="Schema / Interface nach Ebene 1 synchronisieren"
          style={{
            background: '#2a3b52', color: '#e8eaed', border: '1px solid #3d5175',
            borderRadius: 6, padding: '3px 8px', fontSize: 11, cursor: 'pointer',
            fontFamily: 'system-ui, sans-serif',
          }}
        >
          🔄 Sync to EAM
        </button>
      )}
      {fehler && (
        <span style={{ color: '#ef4444', fontSize: 10 }} title={fehler}>⚠️</span>
      )}
    </div>
  )
}
