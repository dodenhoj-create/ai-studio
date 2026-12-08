// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

/**
 * WorkspaceAudit (Phase 2 'Secure by Design', Konzept v009 Kapitel 5,
 * Menuepunkt 3 "Workspace-Audit Heatmap") — Uebersicht ALLER Apps des
 * Workspaces als Heatmap: Zeilen = Apps, Spalten = Tier 1/2/3/Gesamt,
 * Zellen = ✅ passend / ⚠️ Warnung / ❌ kritisch / ⚪ nicht automatisch
 * pruefbar. Sortierbar nach "meiste Luecken". Gesamtzeile unten:
 * "X Apps, Y% compliant". "Export CSV" als Download.
 *
 * Bewertungsgrundlage (meta-Modus, kein Request pro App): App-Metadaten
 * aus dem EAM-Inventory (ai_act_risk, kritis_status, Beschreibung) +
 * workspace-weite Live-Daten GET /api/compliance/audit-log und
 * GET /api/compliance/kms-status. Detailpruefung pro App via
 * #/compliance-check (live-Modus).
 * Nicht-blockierend: nur Uebersicht, bricht nichts, blockiert nichts.
 *
 * Route: #/workspace-audit (AppShell, Compliance-Untermenue).
 */
import { useEffect, useMemo, useState } from 'react'

import { api, type EamNode, type KmsStatus } from './api'
import {
  bewerteApp, csvEscapen, ladeIgnorierte, ladeStandards, schlechtesterStatus,
  statusChipStyle, statusIcon,
  type AppBewertung, type ComplianceStandardsConfig, type IgnorierteRegeln,
  type RegelBewertung,
} from './complianceShared'

/** componentName string — Verifikation grept 'WorkspaceAudit' aus dist. */
const COMPONENT_KENNER = 'WorkspaceAudit'

// ------------------------------------------------------------------ Styles

const PAGE = {
  padding: '24px 28px 48px',
  fontFamily: 'system-ui, sans-serif',
  fontSize: 13.5,
  color: '#e8eaed',
  maxWidth: 1180,
  margin: '0 auto',
} as const

const KARTE = {
  background: '#1b1e25',
  border: '1px solid #2a2e35',
  borderRadius: 10,
  padding: 18,
  marginBottom: 20,
} as const

const BUTTON = {
  background: '#2b4a8c',
  color: '#fff',
  border: 'none',
  borderRadius: 7,
  padding: '8px 18px',
  fontSize: 13,
  fontWeight: 600,
  cursor: 'pointer',
  fontFamily: 'system-ui, sans-serif',
  flexShrink: 0,
} as const

const BUTTON_NEUTRAL: React.CSSProperties = { ...BUTTON, background: '#3a3f47' }

const HINWEIS = {
  fontSize: 11.5,
  color: '#8a919c',
  lineHeight: 1.5,
} as const

const TABELLE = {
  width: '100%',
  borderCollapse: 'collapse',
  fontSize: 12.5,
} as const

type SortModus = 'luecken' | 'name'

// ------------------------------------------------------------------ Komponente

export default function WorkspaceAudit({ workspaceId }: { workspaceId: string }) {
  const [apps, setApps] = useState<EamNode[] | null>(null)
  const [auditAnzahl, setAuditAnzahl] = useState<number | null>(null)
  const [kms, setKms] = useState<KmsStatus | null>(null)
  const [ignorierte, setIgnorierte] = useState<IgnorierteRegeln>({})
  const [laeuft, setLaeuft] = useState(true)
  const [fehler, setFehler] = useState<string | null>(null)
  const [sortModus, setSortModus] = useState<SortModus>('luecken')
  const [csvHinweis, setCsvHinweis] = useState<string | null>(null)

  const config: ComplianceStandardsConfig = useMemo(
    () => ladeStandards(workspaceId), [workspaceId])

  // ---------------- Workspace-Daten laden (3 Requests, workspace-weit)
  const laden = async () => {
    setLaeuft(true)
    setFehler(null)
    const ergebnisse = await Promise.allSettled([
      api.eamInventory(workspaceId, { type: 'Application', limit: 200 }),
      api.complianceAuditLog(workspaceId, 200),
      api.complianceKmsStatus(workspaceId),
    ])
    const teileFehler: string[] = []
    if (ergebnisse[0].status === 'fulfilled') {
      setApps(ergebnisse[0].value.items)
    } else {
      setApps(null)
      teileFehler.push(`Inventory: ${String((ergebnisse[0].reason as Error | undefined)?.message ?? ergebnisse[0].reason)}`)
    }
    setAuditAnzahl(ergebnisse[1].status === 'fulfilled' ? ergebnisse[1].value.count : null)
    if (ergebnisse[1].status === 'rejected') {
      teileFehler.push(`Audit-Log: ${String((ergebnisse[1].reason as Error | undefined)?.message ?? ergebnisse[1].reason)}`)
    }
    setKms(ergebnisse[2].status === 'fulfilled' ? ergebnisse[2].value : null)
    if (ergebnisse[2].status === 'rejected') {
      teileFehler.push(`KMS: ${String((ergebnisse[2].reason as Error | undefined)?.message ?? ergebnisse[2].reason)}`)
    }
    setIgnorierte(ladeIgnorierte(workspaceId))
    setFehler(teileFehler.length > 0 ? teileFehler.join(' · ') : null)
    setLaeuft(false)
  }

  useEffect(() => { void laden() }, [workspaceId]) // eslint-disable-line react-hooks/exhaustive-deps

  // ---------------- Bewertung aller Apps (meta-Modus)
  const bewertungen: Array<{ app: EamNode; b: AppBewertung }> = useMemo(() => {
    if (!apps) return []
    return apps.map(app => ({
      app,
      b: bewerteApp(app, config, { piiFelder: null, triage: null, auditAnzahl, kms, rlsWarnungen: null }, ignorierte),
    }))
  }, [apps, config, auditAnzahl, kms, ignorierte])

  const sortiert = useMemo(() => {
    const liste = [...bewertungen]
    if (sortModus === 'luecken') {
      liste.sort((a, z) => z.b.lueckenAnzahl - a.b.lueckenAnzahl || a.app.name.localeCompare(z.app.name))
    } else {
      liste.sort((a, z) => a.app.name.localeCompare(z.app.name))
    }
    return liste
  }, [bewertungen, sortModus])

  // ---------------- Gesamtzeile (X Apps, Y% compliant + Spaltenzaehler)
  const kennzahlen = useMemo(() => {
    const appsAnzahl = bewertungen.length
    let voll = 0
    const spaltenOk = { t1: 0, t2: 0, t3: 0, gesamt: 0 }
    const spaltenPruefbar = { t1: 0, t2: 0, t3: 0, gesamt: 0 }
    for (const { b } of bewertungen) {
      if (b.gesamt === 'ok' && b.pruefbarAnzahl > 0) voll += 1
      const tierListen: Array<['t1' | 't2' | 't3', RegelBewertung[]]> = [
        ['t1', b.t1], ['t2', b.t2], ['t3', b.t3],
      ]
      for (const [key, liste] of tierListen) {
        const pruefbar = liste.filter(x => x.erg.status !== 'unbekannt')
        if (pruefbar.length > 0) {
          spaltenPruefbar[key] += 1
          if (pruefbar.every(x => x.erg.status === 'ok')) spaltenOk[key] += 1
        }
      }
      if (b.pruefbarAnzahl > 0) {
        spaltenPruefbar.gesamt += 1
        if (b.gesamt === 'ok') spaltenOk.gesamt += 1
      }
    }
    return {
      appsAnzahl, voll,
      prozent: appsAnzahl > 0 ? Math.round((100 * voll) / appsAnzahl) : 0,
      spaltenOk, spaltenPruefbar,
    }
  }, [bewertungen])

  // ---------------- Export CSV
  const exportCsv = () => {
    const kopf = ['App', 'Status', 'Tier 1', 'Tier 2', 'Tier 3', 'Gesamt', 'Luecken', 'Preset', 'AI-Act-Risiko', 'KRITIS']
    const zeilen = sortiert.map(({ app, b }) => [
      app.name,
      app.status,
      tierZellenText(b.t1),
      tierZellenText(b.t2),
      tierZellenText(b.t3),
      `${b.gesamtText} (${b.gesamt})`,
      String(b.lueckenAnzahl),
      config.preset,
      app.ai_act_risk ?? '',
      app.kritis_status ?? '',
    ])
    const csv = [kopf, ...zeilen].map(zeile => zeile.map(csvEscapen).join(';')).join('\n')
    // BOM damit Excel Umlaute korrekt liest.
    const blob = new Blob([`\uFEFF${csv}`], { type: 'text/csv;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `workspace-audit-${workspaceId.slice(0, 8)}.csv`
    a.click()
    URL.revokeObjectURL(url)
    setCsvHinweis(`CSV exportiert (${sortiert.length} Apps, Preset ${config.preset}).`)
  }

  // ---------------------------------------------------------------- Render

  return (
    <div style={PAGE} data-testid={`${COMPONENT_KENNER}-root`}>
      {/* Kopf */}
      <div style={{ display: 'flex', flexDirection: 'column', gap: 6, marginBottom: 20 }}>
        <div style={{ fontSize: 20, fontWeight: 700 }}>📊 Workspace-Audit</div>
        <div style={HINWEIS}>
          Heatmap aller Apps im Workspace gegen das aktive Rule-Set
          (Preset {config.preset}, Tier 3: {config.rules.length} Baustein(e)).
          Nicht-blockierend — nur Übersicht. Detailprüfung pro App: #/compliance-check.
        </div>
      </div>

      {/* Steuerung */}
      <div style={{ display: 'flex', gap: 10, alignItems: 'center', marginBottom: 14, flexWrap: 'wrap' }}>
        <button type="button" data-testid="audit-sort-btn" onClick={() => setSortModus(m => m === 'luecken' ? 'name' : 'luecken')} style={BUTTON}>
          🔽 Sortieren: {sortModus === 'luecken' ? 'Meiste Lücken' : 'Name'} (wechseln)
        </button>
        <button type="button" data-testid="audit-csv-btn" onClick={exportCsv} style={BUTTON_NEUTRAL} disabled={bewertungen.length === 0}>
          📄 Export CSV
        </button>
        <button type="button" data-testid="audit-reload-btn" onClick={() => { void laden() }} style={BUTTON_NEUTRAL}>
          🔄 Neu laden
        </button>
        {csvHinweis && <span style={{ color: '#8fe3a1', fontSize: 12 }} data-testid="audit-csv-hinweis">{csvHinweis}</span>}
      </div>

      {laeuft && <div style={{ ...KARTE, ...HINWEIS }}>Lade Workspace-Daten …</div>}
      {fehler && (
        <div style={{ ...KARTE, color: '#ffb567', fontSize: 12.5 }} data-testid="audit-fehler">
          ⚠️ Teilweise nicht geladen: {fehler}
        </div>
      )}

      {/* Heatmap */}
      <div style={KARTE} data-testid="audit-heatmap">
        {apps !== null && apps.length === 0 && (
          <div style={{
            background: '#14161a', border: '1px dashed #2a2e35', borderRadius: 8,
            padding: '14px', color: '#8a919c', fontSize: 12.5,
          }}>
            Keine Applications im Workspace — lege zuerst Apps im Inventory an,
            dann erscheinen sie hier als Zeilen.
          </div>
        )}
        {bewertungen.length > 0 && (
          <div style={{ border: '1px solid #2a2e35', borderRadius: 8, overflowX: 'auto' }}>
            <table style={TABELLE} data-testid="audit-table">
              <thead>
                <tr style={{ background: '#14161a' }}>
                  <th style={{ textAlign: 'left', padding: '8px 12px', color: '#8a919c', minWidth: 220 }}>App</th>
                  <th style={{ padding: '8px 10px', color: '#8a919c' }} title="Legal Floor: DSGVO, EU AI Act, ISO 27001">Tier 1</th>
                  <th style={{ padding: '8px 10px', color: '#8a919c' }} title={`Industry Preset: ${config.preset}`}>Tier 2</th>
                  <th style={{ padding: '8px 10px', color: '#8a919c' }} title="Company Rules (Bausteine)">Tier 3</th>
                  <th style={{ padding: '8px 10px', color: '#8a919c' }}>Gesamt</th>
                </tr>
              </thead>
              <tbody>
                {sortiert.map(({ app, b }) => (
                  <tr key={app.id} data-testid={`audit-row-${app.id}`} style={{ borderTop: '1px solid #2a2e35' }}>
                    <td style={{ padding: '8px 12px' }}>
                      <div style={{ fontWeight: 600 }}>{app.name}</div>
                      <div style={{ ...HINWEIS }}>{app.status}
                        {app.ai_act_risk ? ` · AI-Risiko: ${app.ai_act_risk}` : ' · ohne AI-Act-Triage'}
                      </div>
                    </td>
                    <td style={{ textAlign: 'center', padding: '8px 10px' }} data-testid={`audit-cell-t1-${app.id}`} title={tierTooltip(b.t1)}>
                      <span style={{ fontSize: 14 }}>{statusIcon(schlechtesterStatus(b.t1.map(z => z.erg.status)))}</span>
                      {' '}<span style={HINWEIS}>{tierZaehlerText(b.t1)}</span>
                    </td>
                    <td style={{ textAlign: 'center', padding: '8px 10px' }} data-testid={`audit-cell-t2-${app.id}`} title={tierTooltip(b.t2)}>
                      <span style={{ fontSize: 14 }}>{statusIcon(schlechtesterStatus(b.t2.map(z => z.erg.status)))}</span>
                      {' '}<span style={HINWEIS}>{tierZaehlerText(b.t2)}</span>
                    </td>
                    <td style={{ textAlign: 'center', padding: '8px 10px' }} data-testid={`audit-cell-t3-${app.id}`} title={tierTooltip(b.t3)}>
                      <span style={{ fontSize: 14 }}>{statusIcon(schlechtesterStatus(b.t3.map(z => z.erg.status)))}</span>
                      {' '}<span style={HINWEIS}>{tierZaehlerText(b.t3)}</span>
                    </td>
                    <td style={{ textAlign: 'center', padding: '8px 10px' }} data-testid={`audit-cell-gesamt-${app.id}`}>
                      <span style={{ fontSize: 14 }}>{statusIcon(b.gesamt)}</span>
                      {' '}<b>{b.gesamtText}</b>
                      {b.lueckenAnzahl > 0 && (
                        <span style={statusChipStyle('warn')}> {b.lueckenAnzahl} Lücke(n)</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
              <tfoot>
                <tr style={{ borderTop: '2px solid #2a2e35', background: '#14161a' }}>
                  <td style={{ padding: '9px 12px', fontWeight: 700 }} data-testid="audit-footer">
                    Gesamt: {kennzahlen.appsAnzahl} Apps, {kennzahlen.prozent}% compliant
                  </td>
                  <td style={{ textAlign: 'center', padding: '9px 10px', color: '#8fe3a1', fontWeight: 600 }}>
                    {kennzahlen.spaltenOk.t1}/{kennzahlen.spaltenPruefbar.t1}
                  </td>
                  <td style={{ textAlign: 'center', padding: '9px 10px', color: '#8fe3a1', fontWeight: 600 }}>
                    {kennzahlen.spaltenOk.t2}/{kennzahlen.spaltenPruefbar.t2}
                  </td>
                  <td style={{ textAlign: 'center', padding: '9px 10px', color: '#8fe3a1', fontWeight: 600 }}>
                    {kennzahlen.spaltenOk.t3}/{kennzahlen.spaltenPruefbar.t3}
                  </td>
                  <td style={{ textAlign: 'center', padding: '9px 10px', color: '#8fe3a1', fontWeight: 600 }}>
                    {kennzahlen.voll}/{kennzahlen.appsAnzahl}
                  </td>
                </tr>
              </tfoot>
            </table>
          </div>
        )}
      </div>

      {/* Legende + Grundlagen */}
      <div style={KARTE} data-testid="audit-legende">
        <div style={{ fontSize: 13, fontWeight: 700, marginBottom: 6 }}>Legende &amp; Bewertungsgrundlage</div>
        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginBottom: 8 }} data-testid="audit-legend-chips">
          <span style={statusChipStyle('ok')}>✅ passend</span>
          <span style={statusChipStyle('warn')}>⚠️ Warnung</span>
          <span style={statusChipStyle('krit')}>❌ kritisch</span>
          <span style={statusChipStyle('unbekannt')}>⚪ nicht automatisiert prüfbar</span>
        </div>
        <div style={HINWEIS}>
          Bewertung (heatmap-effizient, kein Request pro App): Tier-1-DSGVO aus
          Beschreibungs-Heuristik, EU-AI-Act aus dem Inventory-Spiegelfeld
          ai_act_risk, ISO 27001/WORM + Tier-3-Logging-/Verschlüsselungs-Bausteine
          aus workspace-weitem GET /audit-log und GET /kms-status. Ignorierte
          Regeln (bewusste Akzeptanz) zählen als erfüllt und sind im
          Compliance-Check protokolliert. Audit-Log und Audit-Tabelle
          enthalten nur pseudonymisierte UUIDs, nie Klarnamen (Säule 4).
        </div>
      </div>
    </div>
  )
}

// ------------------------------------------------------------------ Helfer

/** Zell-Text: "3/4" (ok/geprüft) oder '–' wenn nichts prüfbar ist. */
function tierZaehlerText(liste: RegelBewertung[]): string {
  const pruefbar = liste.filter(z => z.erg.status !== 'unbekannt')
  if (pruefbar.length === 0) return '–'
  return `${pruefbar.filter(z => z.erg.status === 'ok').length}/${pruefbar.length}`
}

/** Tooltip-Text einer Tier-Zelle: alle Regeln mit Status. */
function tierTooltip(liste: RegelBewertung[]): string {
  if (liste.length === 0) return 'Keine Regeln in diesem Tier'
  return liste.map(z => `${z.ignoriert ? '🙈' : statusIcon(z.erg.status)} ${z.regel.label}: ${z.erg.status === 'unbekannt' ? 'ungeprüft' : z.erg.status}`).join('\n')
}

/** Kurztext einer Tier-Spalte fuer den CSV-Export. */
function tierZellenText(liste: RegelBewertung[]): string {
  const status = schlechtesterStatus(liste.map(z => z.erg.status))
  return `${status} (${tierZaehlerText(liste)})`
}
