// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

/**
 * ComplianceCheckApp (Phase 2 'Secure by Design', Konzept v009 Kapitel 5,
 * Menuepunkt 2 "Compliance-Check pro App") — prueft eine bestehende App
 * gegen das aktuelle Rule-Set (3-Tier: Legal Floor / Industry Preset /
 * Company Rules). Nicht-blockierend: zeigt nur Status, stoppt nichts.
 *
 * Live-Daten (alle JWT-geschuetzt):
 * - POST /api/compliance/pre-check   → PII-Klassifizierung der App-Beschreibung
 * - POST /api/compliance/ai-act-triage → Use-Case-Risiko + Massnahmen
 * - GET  /api/compliance/audit-log   → Audit-Kette (ISO 27001/WORM)
 * - GET  /api/compliance/kms-status  → KMS-/Rotations-Status (Saeule 1/7)
 * - POST /api/compliance/rls-preview → RLS-SQL-Policy-Preview (Saeule 6)
 * - POST /api/compliance/migrate     → Data-Migration-Agent (Saeule 7):
 *   erst Dry-Run (Plan), echte Migration nur nach Bestaetigung; danach
 *   Polling von GET /api/compliance/migrate/:id (Progress, Auto-Rollback).
 * - GET  /api/compliance/sbom        → CycloneDX-SBOM fuer den Export.
 *
 * Aktionen: "App aktualisieren" (startet Migration falls noetig,
 * Dry-Run zuerst), "Ignorieren" (bewusste Akzeptanz, protokolliert),
 * "Export" (JSON-Report inkl. SBOM — PDF folgt in Phase 3).
 *
 * Route: #/compliance-check (AppShell, Compliance-Untermenue).
 */
import { useEffect, useMemo, useRef, useState } from 'react'

import {
  api, type EamNode, type AiActTriageResult, type KmsStatus,
  type MigrationPlanAntwort, type MigrationStatusAntwort, type SbomAntwort,
} from './api'
import {
  bewerteApp, appSlug, ignoriereRegel, kuerzeUuid, ladeIgnorierte, ladeStandards,
  statusChipStyle, statusIcon, REGLER_MAP,
  type AppBewertung, type IgnorierteRegeln, type LiveCheckDaten, type PiiFeldInfo,
} from './complianceShared'

/** componentName string — Verifikation grept 'ComplianceCheckApp' aus dist. */
const COMPONENT_KENNER = 'ComplianceCheckApp'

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

const BUTTON_NEUTRAL: React.CSSProperties = {
  ...BUTTON, background: '#3a3f47',
}

const HINWEIS = {
  fontSize: 11.5,
  color: '#8a919c',
  lineHeight: 1.5,
} as const

const SELECT = {
  width: '100%',
  background: '#14161a',
  color: '#e8eaed',
  border: '1px solid #2a2e35',
  borderRadius: 8,
  padding: '10px 12px',
  fontSize: 13,
  fontFamily: 'system-ui, sans-serif',
} as const

const PRE_BLOCK = {
  background: '#0e1013',
  color: '#c8d6ea',
  border: '1px solid #2a2e35',
  borderRadius: 8,
  padding: '10px 12px',
  fontSize: 11.5,
  fontFamily: 'ui-monospace, Menlo, Consolas, monospace',
  overflowX: 'auto',
  whiteSpace: 'pre-wrap',
  wordBreak: 'break-word',
  maxHeight: 320,
  margin: 0,
} as const

// ------------------------------------------------------------------ Komponente

export default function ComplianceCheckApp({ workspaceId, actorId }: {
  workspaceId: string
  /** Auth-UUID fuer die Ignorier-Protokollierung (pseudonymisiert). */
  actorId?: string | null
}) {
  // ------- App-Liste (EAM Inventory: node_type = Application)
  const [apps, setApps] = useState<EamNode[] | null>(null)
  const [appsFehler, setAppsFehler] = useState<string | null>(null)
  const [ausgewaehlt, setAusgewaehlt] = useState<EamNode | null>(null)

  // ------- Live-Check-Daten
  const [live, setLive] = useState<LiveCheckDaten>({
    piiFelder: null, triage: null, auditAnzahl: null, kms: null, rlsWarnungen: null,
  })
  const [rlsSql, setRlsSql] = useState<string | null>(null)
  const [pruefeLaeuft, setPruefeLaeuft] = useState(false)
  const [pruefFehler, setPruefFehler] = useState<string | null>(null)
  const pruefSeqRef = useRef(0)

  // ------- Rule-Set + Ignorierte (aus dem Standards-Editor)
  const config = useMemo(() => ladeStandards(workspaceId), [workspaceId])
  const [ignorierte, setIgnorierte] = useState<IgnorierteRegeln>(() => ladeIgnorierte(workspaceId))
  const [ignorierHinweis, setIgnorierHinweis] = useState<string | null>(null)

  // ------- Migration (Saeule 7)
  const [migratePlan, setMigratePlan] = useState<MigrationPlanAntwort | null>(null)
  const [migrateStatus, setMigrateStatus] = useState<MigrationStatusAntwort | null>(null)
  const [migrateLaeuftId, setMigrateLaeuftId] = useState<string | null>(null)
  const [migrateHinweis, setMigrateHinweis] = useState<string | null>(null)
  const [migrateFehler, setMigrateFehler] = useState<string | null>(null)
  const [migrateBusy, setMigrateBusy] = useState(false)

  // ------- Export
  const [exportHinweis, setExportHinweis] = useState<string | null>(null)

  // ---------------- Apps laden
  const ladeApps = async () => {
    setAppsFehler(null)
    try {
      const d = await api.eamInventory(workspaceId, { type: 'Application', limit: 200 })
      setApps(d.items)
    } catch (e) {
      setAppsFehler(e instanceof Error ? e.message : String(e))
    }
  }
  useEffect(() => { void ladeApps() }, [workspaceId]) // eslint-disable-line react-hooks/exhaustive-deps

  // ---------------- Pruefungen fuer die gewaehlte App (live)
  const appPruefen = async (app: EamNode) => {
    const seq = ++pruefSeqRef.current
    setAusgewaehlt(app)
    setPruefFehler(null)
    setMigratePlan(null)
    setMigrateStatus(null)
    setMigrateLaeuftId(null)
    setMigrateHinweis(null)
    setMigrateFehler(null)
    setExportHinweis(null)
    setIgnorierHinweis(null)
    setPruefeLaeuft(true)
    // Kein Fehler-Abbruch: alleSettled laesst teilweise Ausfaelle zu.
    const beschreibung = `${app.name}. ${app.description ?? 'App ohne Beschreibung im Inventory.'}`.trim()
    const [preErg, triageErg, auditErg, kmsErg] = await Promise.allSettled([
      api.compliancePreCheck(beschreibung, workspaceId),
      api.complianceAiActTriage(beschreibung, workspaceId),
      api.complianceAuditLog(workspaceId, 200),
      api.complianceKmsStatus(workspaceId),
    ])
    if (seq !== pruefSeqRef.current) return // neuere Auswahl ueberholt diesen Lauf

    const pii: PiiFeldInfo[] | null = preErg.status === 'fulfilled'
      ? preErg.value.fields : null
    const triage: AiActTriageResult | null = triageErg.status === 'fulfilled' ? triageErg.value : null
    const auditAnzahl = auditErg.status === 'fulfilled' ? auditErg.value.count : null
    const kms: KmsStatus | null = kmsErg.status === 'fulfilled' ? kmsErg.value : null

    // RLS-Preview (Saeule 6): Datenmodell-Knoten wie Ebene-2-Artefakte —
    // der Generator liest node["data"]["entitaeten"] (node_data-Helper).
    let rlsWarnungen: number | null = null
    let rlsSqlNeu: string | null = null
    try {
      const attribut = ([
        { name: 'id' }, { name: 'tenant_id', tenant: true },
        ...(pii ?? []).map(f => ({
          name: f.field,
          ...(f.classification === 'personal' ? { pii: true } : {}),
          ...(f.classification === 'special_category' ? { pii: true, special_category: true } : {}),
          ...(f.classification === 'secret' ? { secret: true } : {}),
        })),
      ])
      const rls = await api.complianceRlsPreview(
        {
          id: appSlug(app.name),
          title: app.name,
          data: { entitaeten: [{ name: appSlug(app.name), attribute: attribut }] },
        },
        workspaceId, 'tenant_isolation')
      rlsWarnungen = Array.isArray(rls.warnings) ? rls.warnings.length : 0
      // sql ist ein Datei-Mapping: {"src/db/rls_policies.sql": "<SQL>"}.
      rlsSqlNeu = Object.values(rls.sql ?? {})[0] ?? null
      if (rlsSqlNeu !== null && rlsSqlNeu.trim() === '') rlsSqlNeu = null
    } catch { /* RLS-Preview schlaegt fehl → Regel 'unbekannt' */ }

    if (seq !== pruefSeqRef.current) return
    setLive({ piiFelder: pii, triage, auditAnzahl, kms, rlsWarnungen })
    setRlsSql(rlsSqlNeu)
    setPruefeLaeuft(false)

    // Teilweise Fehler (z.B. 404/500) ehrlich als Warnhinweis anzeigen.
    const fehlerTeile: string[] = []
    if (preErg.status === 'rejected') fehlerTeile.push(`Pre-Check: ${fehleraus(preErg.reason)}`)
    if (triageErg.status === 'rejected') fehlerTeile.push(`Triage: ${fehleraus(triageErg.reason)}`)
    if (auditErg.status === 'rejected') fehlerTeile.push(`Audit-Log: ${fehleraus(auditErg.reason)}`)
    if (kmsErg.status === 'rejected') fehlerTeile.push(`KMS: ${fehleraus(kmsErg.reason)}`)
    if (fehlerTeile.length > 0) setPruefFehler(fehlerTeile.join(' · '))
  }

  // ---------------- Bewertung (live) — Memo ueber Auswahl + Live-Daten
  const bewertung: AppBewertung | null = useMemo(() => {
    if (!ausgewaehlt) return null
    const liveGeladen = live.piiFelder !== null || live.triage !== null
      || live.auditAnzahl !== null || live.kms !== null
    return bewerteApp(
      ausgewaehlt, config, liveGeladen ? live : null, ignorierte)
  }, [ausgewaehlt, config, live, ignorierte])

  // ---------------- Migration-Status-Polling (Saeule 7)
  useEffect(() => {
    if (!migrateLaeuftId) return
    let timer = 0
    const poll = async () => {
      try {
        const s = await api.complianceMigrateStatus(migrateLaeuftId)
        setMigrateStatus(s)
        if (s.status !== 'planned' && s.status !== 'running') {
          window.clearInterval(timer)
          setMigrateLaeuftId(null)
          setMigrateHinweis(s.status === 'completed'
            ? '✅ Migration abgeschlossen — alte Klartext-Spalten gedropt, Audit-Log protokolliert.'
            : `⚠️ Migration endete mit Status "${s.status}" — Auto-Rollback auf neue Spalten nur bei Fehler.`)
        }
      } catch { /* naechster Tick probiert es erneut */ }
    }
    void poll()
    timer = window.setInterval(() => { void poll() }, 2000)
    return () => window.clearInterval(timer)
  }, [migrateLaeuftId])

  // ---------------- Aktion: App aktualisieren (Data-Migration-Agent)
  const appAktualisieren = async () => {
    if (!ausgewaehlt) return
    setMigrateFehler(null)
    setMigrateHinweis(null)
    setMigratePlan(null)
    const piiFelder = live.piiFelder ?? []
    if (piiFelder.length === 0) {
      setMigrateHinweis('Keine Data-Migration nötig — keine PII-Felder in der App-Beschreibung erkannt.')
      return
    }
    setMigrateBusy(true)
    try {
      const plan = await api.complianceMigrate({
        workspace_id: workspaceId,
        app_id: appSlug(ausgewaehlt.name),
        table_name: appSlug(ausgewaehlt.name),
        fields: piiFelder.map(f => f.field),
        dry_run: true, // Konzept Saeule 7: Erst der Plan, nichts aendern.
      })
      setMigratePlan(plan)
      setMigrateHinweis('Dry-Run-Plan erstellt — nichts geändert. Neue verschlüsselte Spalten + Re-Encryption in Batches (1000/Batch).')
    } catch (e) {
      setMigrateFehler(e instanceof Error ? e.message : String(e))
    } finally {
      setMigrateBusy(false)
    }
  }

  const migrationEchStarten = async () => {
    if (!ausgewaehlt) return
    const piiFelder = live.piiFelder ?? []
    setMigrateFehler(null)
    setMigrateBusy(true)
    try {
      const start = await api.complianceMigrate({
        workspace_id: workspaceId,
        app_id: appSlug(ausgewaehlt.name),
        table_name: appSlug(ausgewaehlt.name),
        fields: piiFelder.map(f => f.field),
        dry_run: false,
      })
      setMigrateLaeuftId(start.migration_id)
      setMigrateHinweis('Migration läuft im Hintergrund (Batch-1000). Status-Poll alle 2 s; Auto-Rollback bei Fehler nur auf NEUE Spalten.')
    } catch (e) {
      setMigrateFehler(e instanceof Error ? e.message : String(e))
    } finally {
      setMigrateBusy(false)
    }
  }

  // ---------------- Aktion: Ignorieren (bewusste Akzeptanz)
  const ignorieren = () => {
    if (!ausgewaehlt || !bewertung) return
    const alle = [...bewertung.t1, ...bewertung.t2, ...bewertung.t3]
    const luecken = alle
      .filter(b => !b.ignoriert && (b.erg.status === 'warn' || b.erg.status === 'krit'))
      .map(b => b.regel.id)
    if (luecken.length === 0) {
      setIgnorierHinweis('Keine Lücken zu ignorieren — alle prüfbaren Regeln sind grün.')
      return
    }
    setIgnorierte(ignoriereRegel(workspaceId, ausgewaehlt.id, luecken, actorId ?? null))
    setIgnorierHinweis(`Bewusste Akzeptanz protokolliert (${luecken.length} Regel(n)) — Actor pseudonymisiert, nie Klarnamen.`)
  }

  // ---------------- Aktion: Export (JSON inkl. SBOM; PDF folgt Phase 3)
  const exportieren = async () => {
    if (!ausgewaehlt || !bewertung) return
    try {
      let sbom: SbomAntwort | null = null
      try {
        sbom = await api.complianceSbom(appSlug(ausgewaehlt.name))
      } catch { /* SBOM nicht verfügbar → Export ohne SBOM */ }
      const payload = {
        quelle: 'Julyve AI Studio — Compliance-Check (Phase 2, Secure by Design v1.1)',
        erstellt: new Date().toISOString(),
        workspace_id: workspaceId,
        app: {
          id: ausgewaehlt.id, name: ausgewaehlt.name,
          status: ausgewaehlt.status, ai_act_risk: ausgewaehlt.ai_act_risk,
          description: ausgewaehlt.description,
        },
        ruleset: { preset: config.preset, tier3_bausteine: config.rules },
        piifelder: live.piiFelder ?? [],
        bewertung: {
          gesamt: bewertung.gesamtText, status: bewertung.gesamt,
          regeln: [...bewertung.t1, ...bewertung.t2, ...bewertung.t3].map(b => ({
            id: b.regel.id, tier: b.regel.tier, label: b.regel.label,
            status: b.erg.status, hinweis: b.erg.hinweis, ignoriert: b.ignoriert,
          })),
        },
        sbom: sbom?.bom ?? null,
        hinweis_dsgvo: 'DSGVO Tech-Controls aktiv — NIEMALS "DSGVO-konform" (Haftungsrisiko).',
      }
      const blob = new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' })
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = `compliance-check-${appSlug(ausgewaehlt.name)}.json`
      a.click()
      URL.revokeObjectURL(url)
      setExportHinweis(`Export erstellt${sbom?.bom?.components ? ` (inkl. SBOM: ${sbom.bom.components.length} Komponenten)` : ''}.`)
    } catch (e) {
      setExportHinweis(`Export fehlgeschlagen: ${e instanceof Error ? e.message : String(e)}`)
    }
  }

  // ---------------------------------------------------------------- Render

  return (
    <div style={PAGE} data-testid={`${COMPONENT_KENNER}-root`}>
      {/* Kopf */}
      <div style={{ display: 'flex', flexDirection: 'column', gap: 6, marginBottom: 20 }}>
        <div style={{ fontSize: 20, fontWeight: 700 }}>📋 Compliance-Check</div>
        <div style={HINWEIS}>
          Prüft eine bestehende App gegen das aktuelle Rule-Set (Tier 1–3).
          Nicht-blockierend: zeigt nur Status, stoppt nichts.
        </div>
      </div>

      {/* ---------------- App-Auswahl ---------------- */}
      <div style={KARTE}>
        <div style={{ fontSize: 14.5, fontWeight: 700, marginBottom: 4 }}>App-Auswahl</div>
        <div style={{ ...HINWEIS, marginBottom: 10 }}>
          Alle Apps im Workspace (Inventory, node_type=Application). Auswahl startet die Live-Prüfung.
        </div>
        {appsFehler && <div style={{ color: '#ff8a8a', fontSize: 12.5, marginBottom: 8 }}>⚠️ {appsFehler}</div>}
        {apps !== null && apps.length === 0 && (
          <div style={{
            background: '#14161a', border: '1px dashed #2a2e35', borderRadius: 8,
            padding: '12px 14px', color: '#8a919c', fontSize: 12.5,
          }}>
            Keine Apps im Workspace — lege zuerst eine Application im Inventory an.
          </div>
        )}
        {apps && apps.length > 0 && (
          <select
            data-testid="check-app-select"
            value={ausgewaehlt?.id ?? ''}
            onChange={e => {
              const app = apps.find(a => a.id === e.target.value) ?? null
              if (app) void appPruefen(app)
            }}
            style={SELECT}
          >
            <option value="">— App wählen —</option>
            {apps.map(a => (
              <option key={a.id} value={a.id}>
                {a.name} ({a.status}{a.ai_act_risk ? `, AI-Risiko: ${a.ai_act_risk}` : ''})
              </option>
            ))}
          </select>
        )}
        {pruefeLaeuft && <div style={{ ...HINWEIS, marginTop: 8 }}>🔍 Prüfe gegen Tier 1–3 …</div>}
        {pruefFehler && (
          <div style={{ color: '#ffb567', fontSize: 12, marginTop: 8 }} data-testid="check-live-fehler">
            Teilweise nicht geladen: {pruefFehler}
          </div>
        )}
      </div>

      {/* ---------------- Ergebnis (3 Sektionen + Gesamtbewertung) ---------------- */}
      {ausgewaehlt && bewertung && (
        <>
          <div style={KARTE} data-testid="check-gesamtbewertung">
            <div style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
              <div style={{ fontSize: 16, fontWeight: 700 }}>
                {statusIcon(bewertung.gesamt)} Gesamtbewertung: {bewertung.gesamtText} compliant
              </div>
              {bewertung.lueckenAnzahl > 0 && (
                <span style={statusChipStyle(bewertung.gesamt)}>
                  {bewertung.lueckenAnzahl} Lücke(n)
                </span>
              )}
              <div style={{ flex: 1, minWidth: 240 }}>
                <div style={{
                  background: '#14161a', border: '1px solid #2a2e35',
                  borderRadius: 999, height: 14, overflow: 'hidden',
                }}>
                  <div data-testid="check-progress-bar" style={{
                    height: '100%',
                    width: `${bewertung.pruefbarAnzahl > 0
                      ? Math.round(100 * bewertung.okAnzahl / bewertung.pruefbarAnzahl) : 0}%`,
                    background: bewertung.lueckenAnzahl === 0 && bewertung.pruefbarAnzahl > 0
                      ? '#2c8b57' : '#b58a3a',
                    transition: 'width 0.4s ease',
                  }} />
                </div>
                <div style={{ ...HINWEIS, marginTop: 5 }}>
                  {bewertung.pruefbarAnzahl} Regel(n) automatisch prüfbar ({bewertung.lueckenAnzahl} Lücke(n)),
                  Rest: Bausteine ohne automatisierten Prüfweg (Phase 3).
                </div>
              </div>
            </div>
            <div style={{ ...HINWEIS, marginTop: 10 }}>
              App: <b style={{ color: '#b7bdc7' }}>{ausgewaehlt.name}</b>
              {' · '}Preset: {config.preset}
              {' · '}Rule-Set-Tier 3: {config.rules.length} Baustein(e)
            </div>
          </div>

          {/* ---- Tier 1 / 2 / 3 */}
          {([['Tier 1 — Legal Floor', bewertung.t1, 'check-tier1'],
             ['Tier 2 — Industry Preset', bewertung.t2, 'check-tier2'],
             ['Tier 3 — Company Rules', bewertung.t3, 'check-tier3']] as const).map(([titel, liste, testid]) => (
            <div key={testid} style={KARTE} data-testid={testid}>
              <div style={{ fontSize: 14.5, fontWeight: 700, marginBottom: 10 }}>{titel}</div>
              {liste.length === 0 && (
                <div style={{ ...HINWEIS }}>
                  Keine Regeln in diesem Tier (Preset custom → nur Tier 1 + Tier 3).
                </div>
              )}
              {liste.map(b => (
                <div key={b.regel.id} style={{
                  display: 'flex', gap: 10, alignItems: 'flex-start',
                  borderTop: '1px solid #23262c', padding: '9px 2px',
                }} data-testid={`check-regel-${b.regel.id}`}>
                  <span style={{ fontSize: 15, lineHeight: '20px' }}>
                    {b.ignoriert ? '🙈' : statusIcon(b.erg.status)}
                  </span>
                  <div style={{ flex: 1 }}>
                    <div style={{ fontSize: 12.8, fontWeight: 600, color: b.erg.status === 'unbekannt' ? '#9aa0a6' : '#e8eaed' }}>
                      {b.regel.label}{' '}
                      <span style={statusChipStyle(b.erg.status)}>
                        {b.erg.status === 'unbekannt' ? 'ungeprüft' : b.erg.status}
                      </span>
                    </div>
                    <div style={{ ...HINWEIS, marginTop: 2 }}>{b.erg.hinweis}</div>
                    <div style={{ ...HINWEIS, marginTop: 1, color: '#5a6270' }}>{b.regel.desc}</div>
                  </div>
                </div>
              ))}
            </div>
          ))}

          {/* ---- Live-Details: PII-Felder (pre-check) */}
          {live.piiFelder !== null && (
            <div style={KARTE} data-testid="check-pii-felder">
              <div style={{ fontSize: 14.5, fontWeight: 700, marginBottom: 6 }}>PII-Klassifizierung (POST /pre-check)</div>
              {live.piiFelder.length === 0 ? (
                <div style={HINWEIS}>Keine PII-Schlüsselwörter in Name/Beschreibung erkannt.</div>
              ) : (
                <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                  {live.piiFelder.map(f => (
                    <span key={f.field} style={statusChipStyle(
                      f.classification === 'special_category' || f.classification === 'secret' ? 'krit'
                        : f.classification === 'personal' ? 'warn' : 'unbekannt')}>
                      {f.field}: {f.term}
                    </span>
                  ))}
                </div>
              )}
            </div>
          )}

          {/* ---- Live-Details: RLS-Preview (Saeule 6) */}
          {rlsSql !== null && (
            <div style={KARTE} data-testid="check-rls-preview">
              <div style={{ fontSize: 14.5, fontWeight: 700, marginBottom: 6 }}>
                Row-Level-Security-Preview (POST /rls-preview)
              </div>
              <div style={{ ...HINWEIS, marginBottom: 8 }}>
                Policies werden NICHT erstellt — nur Preview; SET LOCAL (nicht SET)
                wegen Connection-Pooling. Tenant-Isolation: Nutzer A sieht nie Daten von Nutzer B.
              </div>
              <pre style={PRE_BLOCK}>{rlsSql}</pre>
            </div>
          )}

          {/* ---- Live-Details: KMS-Status */}
          {live.kms !== null && (
            <div style={KARTE} data-testid="kms-status-card">
              <div style={{ fontSize: 14.5, fontWeight: 700, marginBottom: 6 }}>🔐 KMS-Status (GET /kms-status)</div>
              {live.kms.available === false ? (
                <div style={{ color: '#ff8a8a', fontSize: 12.5 }}>
                  KMS nicht erreichbar: {live.kms.error ?? 'unbekannter Fehler'}
                </div>
              ) : (
                <div style={{ display: 'flex', gap: 16, flexWrap: 'wrap', fontSize: 12.5 }}>
                  <span>Algorithmus: <b>{live.kms.algorithm ?? '—'}</b></span>
                  <span>Aktive KEK-Version: <b>{String(live.kms.active_version ?? '—')}</b></span>
                  <span>Rotation: alle <b>{live.kms.rotation_days ?? '—'} Tage</b></span>
                  <span style={{
                    ...statusChipStyle(live.kms.rotation_due ? 'warn' : 'ok'),
                    ...{},
                  }} data-testid="kms-rotation-due">
                    Rotation {live.kms.rotation_due ? 'fällig' : 'im Intervall'}
                  </span>
                  <span>Worker: <b>{live.kms.worker_running ? 'läuft' : 'inaktiv'}</b></span>
                  <span>DEK-Owner: <b>{String(live.kms.dek_owners ?? '—')}</b></span>
                  <span style={{ color: '#5a6270' }}>{live.kms.note ?? ''}</span>
                </div>
              )}
            </div>
          )}

          {/* ---- Live-Details: AI-Act-Triage (Saeule 1/2B) */}
          {live.triage !== null && (
            <div style={KARTE} data-testid="check-triage-details">
              <div style={{ fontSize: 14.5, fontWeight: 700, marginBottom: 6 }}>🤖 EU-AI-Act-Triage (POST /ai-act-triage)</div>
              <div style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap' }}>
                <span style={{
                  ...statusChipStyle(
                    live.triage.risk_category === 'unacceptable' ? 'krit'
                      : live.triage.risk_category === 'high_risk' ? 'warn' : 'ok'),
                }}>
                  Use Case = {live.triage.risk_category}
                </span>
                <span style={{ fontSize: 12.5 }}>
                  {live.triage.category_label ?? live.triage.category}
                  {live.triage.annex_reference ? ` · ${live.triage.annex_reference}` : ''}
                </span>
              </div>
              <div style={{ ...HINWEIS, marginTop: 8 }}>{live.triage.hint}</div>
              <ul style={{ margin: '8px 0 0', paddingLeft: 20, fontSize: 12.5, color: '#b7bdc7' }}>
                {live.triage.measures.map(m => <li key={m}>{m}</li>)}
              </ul>
            </div>
          )}

          {/* ---------------- Aktions-Buttons ---------------- */}
          <div style={{ ...KARTE, display: 'flex', gap: 12, alignItems: 'flex-start', flexWrap: 'wrap', marginBottom: 0 }} data-testid="check-aktionen">
            <div>
              <button type="button" data-testid="check-app-aktualisieren"
                onClick={appAktualisieren} disabled={migrateBusy}
                style={{ ...BUTTON, opacity: migrateBusy ? 0.6 : 1 }}>
                {migrateBusy ? 'Migration …' : '🔄 App aktualisieren*'}
              </button>
              <div style={{ ...HINWEIS, marginTop: 4 }}>
                * Startet den Data-Migration-Agent (Dry-Run zuerst) falls PII-Felder nachträglich verschlüsselt werden müssen.
              </div>
            </div>
            <div>
              <button type="button" data-testid="check-app-ignorieren"
                onClick={ignorieren} style={BUTTON_NEUTRAL}>
                🙈 Ignorieren
              </button>
              <div style={{ ...HINWEIS, marginTop: 4 }}>
                Protokolliert bewusste Akzeptanz der Lücken (Actor pseudonymisiert).
              </div>
            </div>
            <div>
              <button type="button" data-testid="check-app-export"
                onClick={exportieren} style={BUTTON_NEUTRAL}>
                💾 Export
              </button>
              <div style={{ ...HINWEIS, marginTop: 4 }}>
                JSON-Report inkl. CycloneDX-SBOM (PDF folgt in Phase 3).
              </div>
            </div>
          </div>

          {/* ---------------- Hinweise / Fehler der Aktionen ---------------- */}
          <div style={{ display: 'flex', flexDirection: 'column', gap: 8, marginTop: 12 }} data-testid="check-aktionen-feedback">
            {migrateHinweis && (
              <div style={{
                background: '#1e3a5f', color: '#7ab5ff', border: '1px solid #2b4a8c',
                borderRadius: 8, padding: '9px 12px', fontSize: 12.5,
              }} data-testid="check-migrate-hinweis">{migrateHinweis}</div>
            )}
            {migrateFehler && (
              <div style={{
                background: '#5f1d1d', color: '#ff8a8a', border: '1px solid #7a2c2c',
                borderRadius: 8, padding: '9px 12px', fontSize: 12.5,
              }} data-testid="check-migrate-fehler">{migrateFehler}</div>
            )}
            {ignorierHinweis && (
              <div style={{
                background: '#1e3323', color: '#8fe3a1', border: '1px solid #2c5537',
                borderRadius: 8, padding: '9px 12px', fontSize: 12.5,
              }} data-testid="check-ignorier-hinweis">{ignorierHinweis}</div>
            )}
            {exportHinweis && (
              <div style={{
                background: '#1e3323', color: '#8fe3a1', border: '1px solid #2c5537',
                borderRadius: 8, padding: '9px 12px', fontSize: 12.5,
              }} data-testid="check-export-hinweis">{exportHinweis}</div>
            )}
          </div>

          {/* ---------------- Dry-Run-Plan + Migrations-Status ---------------- */}
          {migratePlan && (
            <div style={KARTE} data-testid="check-migrate-plan">
              <div style={{ fontSize: 14.5, fontWeight: 700, marginBottom: 6 }}>
                Data-Migration-Plan {migratePlan.dry_run ? '(Dry-Run — nichts geändert)' : ''}
              </div>
              <div style={{ fontSize: 12.5, marginBottom: 8 }}>
                Migration <code>{migratePlan.migration_id}</code> · Tabelle <code>{migratePlan.table_name}</code>
                {' '}· Felder: {migratePlan.fields.join(', ')}
                {migratePlan.estimated_time?.estimated_minutes != null
                  ? ` · ~${migratePlan.estimated_time.estimated_minutes} Min (${migratePlan.estimated_time.row_count ?? 0} Zeilen)`
                  : ''}
              </div>
              {migratePlan.steps.length > 0 && (
                <ol style={{ margin: '0 0 10px', paddingLeft: 20, fontSize: 12.5, color: '#b7bdc7' }}>
                  {migratePlan.steps.map((schritt, i) => {
                    const text = typeof schritt === 'string' ? schritt : JSON.stringify(schritt)
                    return <li key={i}>{text}</li>
                  })}
                </ol>
              )}
              {migratePlan.dry_run && (
                <button type="button" data-testid="check-migrate-echt-starten"
                  onClick={migrationEchStarten} disabled={migrateBusy}
                  style={{ ...BUTTON, background: '#8a5a1e', opacity: migrateBusy ? 0.6 : 1 }}>
                  {migrateBusy ? 'Starte …' : '🚀 Migration jetzt starten (echt)'}
                </button>
              )}
            </div>
          )}
          {(migrateStatus || migrateLaeuftId) && (
            <div style={KARTE} data-testid="check-migrate-status">
              <div style={{ fontSize: 14.5, fontWeight: 700, marginBottom: 6 }}>
                Migrations-Status {migrateStatus?.migration_id ? `· ${migrateStatus.migration_id}` : ''}
              </div>
              {migrateStatus === null ? (
                <div style={HINWEIS}>Warte auf ersten Status …</div>
              ) : (
                <>
                  <div style={{ display: 'flex', gap: 14, flexWrap: 'wrap', fontSize: 12.5, marginBottom: 8 }}>
                    <span style={statusChipStyle(
                      migrateStatus.status === 'completed' ? 'ok'
                        : migrateStatus.status === 'failed' ? 'krit' : 'warn')}>
                      {migrateStatus.status}
                    </span>
                    <span>{migrateStatus.rows_done}/{migrateStatus.rows_total} Zeilen ({migrateStatus.batches_done} Batches)</span>
                    {migrateStatus.estimated_remaining_seconds != null && (
                      <span>~{Math.round(migrateStatus.estimated_remaining_seconds)} s verbleibend</span>
                    )}
                    {migrateStatus.rolled_back_steps.length > 0 && (
                      <span style={{ color: '#ffb567' }}>Rollback: {migrateStatus.rolled_back_steps.length} Schritt(e)</span>
                    )}
                    <span style={{ color: '#5a6270' }}>{kuerzeUuid(actorId ?? null)}</span>
                  </div>
                  <div style={{
                    background: '#14161a', border: '1px solid #2a2e35',
                    borderRadius: 999, height: 14, overflow: 'hidden',
                  }}>
                    <div style={{
                      height: '100%', width: `${Math.round(migrateStatus.progress)}%`,
                      background: migrateStatus.status === 'failed' ? '#8a2f2f' : '#2c8b57',
                      transition: 'width 0.5s ease',
                    }} />
                  </div>
                  {migrateStatus.errors.length > 0 && (
                    <div style={{ marginTop: 8, color: '#ff8a8a', fontSize: 12.3 }}>
                      Fehler: {migrateStatus.errors.join(' · ')}
                    </div>
                  )}
                </>
              )}
            </div>
          )}

          {/* ---------------- Ignorierte Regeln (Transparenz) ---------------- */}
          {ignorierte[ausgewaehlt.id]?.regeln.length ? (
            <div style={{ ...KARTE, background: '#14161a' }} data-testid="check-ignorierte-liste">
              <div style={{ fontSize: 13, fontWeight: 700, marginBottom: 4 }}>
                🙈 Bewusst akzeptierte Regeln ({ignorierte[ausgewaehlt.id].regeln.length})
              </div>
              <div style={HINWEIS}>
                {ignorierte[ausgewaehlt.id].regeln
                  .map(id => REGLER_MAP[id]?.label ?? id).join(' · ')}
                {' '}— protokolliert {new Date(ignorierte[ausgewaehlt.id].ts).toLocaleString('de-DE')}
              </div>
            </div>
          ) : null}
        </>
      )}
    </div>
  )
}

/** Kompakter Fehler aus Promise.allSettled-Rejections. */
function fehleraus(reason: unknown): string {
  const msg = reason instanceof Error ? reason.message : String(reason ?? 'unbekannt')
  return msg.length > 80 ? `${msg.slice(0, 80)}…` : msg
}
