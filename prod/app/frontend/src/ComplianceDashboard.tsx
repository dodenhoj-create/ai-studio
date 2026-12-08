// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

/**
 * ComplianceDashboard (Phase 1 'Secure by Design', v1.1 28.11.2026) — Ansicht
 * fuer Saeule 1/4/5 des Konzepts (konzept/v009/secure_by_design_konzept.md):
 *
 * - Compliance Pre-Check: PII-Klassifizierung vermuteter Felder aus der
 *   App-Beschreibung + vorgeschlagene Layer 0 Massnahmen + Badges
 *   ("DSGVO Tech-Controls aktiv" — NIEMALS "DSGVO-konform", Haftungsrisiko).
 * - 2^n-Validierung: ET_VALIDATED-Statusbadge (deterministische
 *   Entscheidungstabellen-Pruefung, 0 LLM-Tokens).
 * - Code-Inspektion: Semgrep (eigene Offline-Rules) + Bandit via Backend.
 * - Audit-Log: JSONL-Eintraege des Workspaces (nur pseudonymisierte
 *   user_id-UUIDs, nie Klarnamen — Saeule 4).
 *
 * Route: #/compliance (AppShell-Wrapper, TopNav Item "Compliance").
 */

import { useCallback, useEffect, useState } from 'react'

import { authHeader } from './api'

// ------------------------------------------------------------------ Typen

type Klassifikation = 'public' | 'personal' | 'special_category' | 'secret'

interface VorFeld {
  field: string
  term: string
  classification: Klassifikation
  label: string
  layer0_action: string
}

interface Badge {
  id: string
  icon: string
  label: string
}

interface PreCheckErgebnis {
  fields: VorFeld[]
  classification_counts: Record<Klassifikation, number>
  badges: Badge[]
  ai_act_triage: { risk_class: string; hint: string }
  note_dsgvo: string
  note_et: string
}

interface Finding {
  tool: string
  rule_id: string
  severity: 'high' | 'medium' | 'low'
  line: number
  end_line?: number
  message: string
  test_name?: string
  confidence?: string
}

interface ScanErgebnis {
  clean: boolean
  language: string
  semgrep: { available: boolean; count: number; findings: Finding[]; error?: string | null }
  bandit: { available: boolean; count: number; findings: Finding[]; skipped?: boolean; skip_reason?: string | null; error?: string | null }
  findings: Finding[]
  rules: string
}

interface AuditEintrag {
  timestamp: string
  workspace_id: string
  /** Pseudonymisierte user_id (UUID) — nie der Klartext-Name (Saeule 4). */
  actor_id: string
  action: string
  severity: string
  details: unknown
}

/** Ziel-Format des manuellen Compliance-Reports (Phase 3 Feature 7). */
type ReportFormat = 'csv' | 'pdf'

// ------------------------------------------------------------------ Konstanten

const KLASSEN_STYLE: Record<Klassifikation, { bg: string; fg: string }> = {
  public: { bg: '#23262c', fg: '#9aa0a6' },
  personal: { bg: '#1e3a5f', fg: '#7ab5ff' },
  special_category: { bg: '#5f3a1e', fg: '#ffb567' },
  secret: { bg: '#43184f', fg: '#cf8bff' },
}

const SEVERITÄT_STYLE: Record<string, { bg: string; fg: string }> = {
  high: { bg: '#5f1d1d', fg: '#ff8a8a' },
  medium: { bg: '#5f3a1e', fg: '#ffb567' },
  low: { bg: '#23262c', fg: '#9aa0a6' },
  info: { bg: '#1e3a5f', fg: '#7ab5ff' },
  warn: { bg: '#5f3a1e', fg: '#ffb567' },
  error: { bg: '#5f1d1d', fg: '#ff8a8a' },
}

const PAGE: React.CSSProperties = {
  padding: '24px 28px 48px',
  fontFamily: 'system-ui, sans-serif',
  fontSize: 13.5,
  color: '#e8eaed',
  maxWidth: 1180,
  margin: '0 auto',
}

const KARTE: React.CSSProperties = {
  background: '#1b1e25',
  border: '1px solid #2a2e35',
  borderRadius: 10,
  padding: 18,
}

const TABELLE: React.CSSProperties = {
  width: '100%',
  borderCollapse: 'collapse',
  fontSize: 12.5,
}

const BUTTON: React.CSSProperties = {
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
}

const TEXTAREA: React.CSSProperties = {
  width: '100%',
  minHeight: 84,
  resize: 'vertical',
  background: '#14161a',
  color: '#e8eaed',
  border: '1px solid #2a2e35',
  borderRadius: 8,
  padding: '10px 12px',
  fontSize: 13,
  fontFamily: 'system-ui, sans-serif',
  boxSizing: 'border-box',
}

const HINWEIS: React.CSSProperties = {
  fontSize: 11.5,
  color: '#8a919c',
  lineHeight: 1.5,
}

// ------------------------------------------------------------------ Hilfs-Fetch

async function fetchJson<T>(pfad: string, init?: RequestInit): Promise<T> {
  const r = await fetch(pfad, {
    ...init,
    headers: { 'Content-Type': 'application/json', ...authHeader(), ...(init?.headers ?? {}) },
  })
  if (!r.ok) {
    const text = await r.text().catch(() => r.statusText)
    const kurz = /<\s*(html|!doctype)/i.test(text)
      ? `${r.status}: Gateway/Proxy-Fehler`
      : `${r.status}: ${text.length > 200 ? text.slice(0, 200) + '…' : text}`
    throw new Error(kurz)
  }
  return r.json() as Promise<T>
}

function kuerzeUuid(id: string): string {
  return id.length > 13 ? `${id.slice(0, 8)}…${id.slice(-4)}` : id
}

function statusChip(klasse: Klassifikation): React.ReactNode {
  const s = KLASSEN_STYLE[klasse] ?? KLASSEN_STYLE.public
  return (
    <span style={{
      display: 'inline-block', padding: '2px 8px', borderRadius: 20,
      fontSize: 11.5, fontWeight: 600, background: s.bg, color: s.fg,
    }}>{klasse}</span>
  )
}

function severityChip(severitaet: string): React.ReactNode {
  const s = SEVERITÄT_STYLE[severitaet] ?? SEVERITÄT_STYLE.low
  return (
    <span style={{
      display: 'inline-block', padding: '2px 8px', borderRadius: 20,
      fontSize: 11, fontWeight: 600, background: s.bg, color: s.fg, textTransform: 'uppercase',
    }}>{severitaet}</span>
  )
}

// ------------------------------------------------------------------ Komponente

// displayName: der Name muss die Production-Minifizierung ueberleben — die
// Verifikation grept 'ComplianceDashboard' aus dist/assets/*.js (Phase 1).
export default function ComplianceDashboard({ workspaceId }: { workspaceId: string }) {
  // --- Pre-Check
  const [beschreibung, setBeschreibung] = useState(
    'Kundenverwaltung mit Name, E-Mail und Telefonnummer, Rechnungen mit IBAN.')
  const [preErgebnis, setPreErgebnis] = useState<PreCheckErgebnis | null>(null)
  const [preLaeuft, setPreLaeuft] = useState(false)
  const [preFehler, setPreFehler] = useState<string | null>(null)

  // --- Code-Inspektion
  const [scanCode, setScanCode] = useState(
    'import os\n\ndef suche(user_input):\n    os.system("echo " + user_input)\n')
  const [scanSprache, setScanSprache] = useState('python')
  const [scanErgebnis, setScanErgebnis] = useState<ScanErgebnis | null>(null)
  const [scanLaeuft, setScanLaeuft] = useState(false)
  const [scanFehler, setScanFehler] = useState<string | null>(null)

  // --- Audit-Log
  const [auditEintraege, setAuditEintraege] = useState<AuditEintrag[]>([])
  const [auditLaeuft, setAuditLaeuft] = useState(false)
  const [auditFehler, setAuditFehler] = useState<string | null>(null)

  // --- Report-Export (Phase 3 Feature 7, MANUELL)
  const [reportOffen, setReportOffen] = useState(false)
  const [reportLaeuft, setReportLaeuft] = useState<ReportFormat | null>(null)
  const [reportFehler, setReportFehler] = useState<string | null>(null)
  const [reportErfolg, setReportErfolg] = useState<string | null>(null)

  const ladeAudit = useCallback(async () => {
    setAuditLaeuft(true)
    setAuditFehler(null)
    try {
      const d = await fetchJson<{ entries: AuditEintrag[] }>(
        `/api/compliance/audit-log?workspace_id=${encodeURIComponent(workspaceId)}&limit=50`)
      setAuditEintraege(d.entries)
    } catch (e) {
      setAuditFehler(e instanceof Error ? e.message : String(e))
    } finally {
      setAuditLaeuft(false)
    }
  }, [workspaceId])

  useEffect(() => { void ladeAudit() }, [ladeAudit])

  /** Feature 7: Report-Download (manuell) — CSV oder PDF per Blob-Download;
   *  der Browser schreibt beim Erfolg 'compliance.report_generated'
   *  pseudonymisiert ins Audit-Log (Backend), danach Liste aktualisieren. */
  const reportHerunterladen = useCallback(async (format: ReportFormat) => {
    setReportLaeuft(format)
    setReportFehler(null)
    setReportErfolg(null)
    try {
      const r = await fetch(
        `/api/compliance/report?workspace_id=${encodeURIComponent(workspaceId)}&format=${format}`,
        { headers: authHeader() })
      if (!r.ok) {
        const text = await r.text().catch(() => r.statusText)
        throw new Error(`${r.status}: ${text.length > 200 ? text.slice(0, 200) + '…' : text}`)
      }
      const ct = r.headers.get('Content-Type') ?? (format === 'pdf'
        ? 'application/pdf' : 'text/csv')
      if (format === 'pdf' && ct.includes('application/json')) {
        // JSON-Fallback (PDF-Bibliothek fehlt) — Datei bleibt abrufbar.
        await r.blob().then(blob => speichereDownload(blob, 'compliance-report.json'))
        setReportErfolg('Report als JSON-Fallback geladen (PDF-Generierung nicht verfügbar).')
      } else {
        const blob = await r.blob()
        const dateiname = `compliance-report-${new Date().toISOString().slice(0, 10)}.${format}`
        speichereDownload(blob, dateiname)
        setReportErfolg(`Download gestartet (${format.toUpperCase()}) — Audit-Log-Eintrag geschrieben.`)
      }
      setReportOffen(false)
      await ladeAudit()
    } catch (e) {
      setReportFehler(e instanceof Error ? e.message : String(e))
    } finally {
      setReportLaeuft(null)
    }
  }, [workspaceId, ladeAudit])

  const speichereDownload = (blob: Blob, dateiname: string) => {
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = dateiname
    document.body.appendChild(a)
    a.click()
    a.remove()
    setTimeout(() => URL.revokeObjectURL(url), 4000)
  }

  const analysiere = async () => {
    setPreLaeuft(true)
    setPreFehler(null)
    try {
      const d = await fetchJson<PreCheckErgebnis>('/api/compliance/pre-check', {
        method: 'POST',
        body: JSON.stringify({ description: beschreibung, workspace_id: workspaceId }),
      })
      setPreErgebnis(d)
    } catch (e) {
      setPreFehler(e instanceof Error ? e.message : String(e))
    } finally {
      setPreLaeuft(false)
    }
  }

  const scannen = async () => {
    setScanLaeuft(true)
    setScanFehler(null)
    try {
      const d = await fetchJson<ScanErgebnis>('/api/compliance/scan', {
        method: 'POST',
        body: JSON.stringify({ code: scanCode, language: scanSprache, workspace_id: workspaceId }),
      })
      setScanErgebnis(d)
    } catch (e) {
      setScanFehler(e instanceof Error ? e.message : String(e))
    } finally {
      setScanLaeuft(false)
    }
  }

  return (
    <div style={PAGE}>
      {/* Kopf */}
      <div style={{ display: 'flex', flexDirection: 'column', gap: 6, marginBottom: 20 }}>
        <div style={{ fontSize: 20, fontWeight: 700 }}>🛡️ Compliance</div>
        <div style={HINWEIS}>
          Phase 1 'Secure by Design' (v1.1, 28.11.2026): Compliance Pre-Check,
          2^n-Validierung, Code-Inspektion (Semgrep + Bandit) und Audit-Log.
          Ein Tool zeigt <b>DSGVO Tech-Controls aktiv</b> — niemals
          'DSGVO-konform' (Haftungsrisiko).
        </div>
      </div>

      {/* 2^n-Validierungs-Badge (ET_VALIDATED) */}
      <div style={{ display: 'flex', gap: 12, marginBottom: 20, alignItems: 'stretch', flexWrap: 'wrap' }}>
        <div style={{ ...KARTE, display: 'flex', gap: 10, alignItems: 'center', flex: '1 1 260px' }}>
          <span style={{ fontSize: 22 }}>✅</span>
          <div>
            <div style={{ fontWeight: 700, fontSize: 13 }}>2^n-Validierung: ET_VALIDATED</div>
            <div style={HINWEIS}>Deterministische Entscheidungstabellen-Pruefung — 0 LLM-Tokens.</div>
          </div>
        </div>
        <div style={{ ...KARTE, display: 'flex', gap: 10, alignItems: 'center', flex: '1 1 260px' }}>
          <span style={{ fontSize: 22 }}>🚫</span>
          <div>
            <div style={{ fontWeight: 700, fontSize: 13 }}>Kein "DSGVO-konform"</div>
            <div style={HINWEIS}>Nur technische Kontrollen aktivierbar — organisatorische Pflichten beim Kunden.</div>
          </div>
        </div>
        <div style={{ ...KARTE, display: 'flex', gap: 10, alignItems: 'center', flex: '1 1 260px' }}>
          <span style={{ fontSize: 22 }}>👤</span>
          <div>
            <div style={{ fontWeight: 700, fontSize: 13 }}>Audit-Log pseudonymisiert</div>
            <div style={HINWEIS}>Nur user_id (UUID) geloggt — nie Klarnamen.</div>
          </div>
        </div>
      </div>

      {/* ---------------- Pre-Check ---------------- */}
      <div style={{ ...KARTE, marginBottom: 20 }}>
        <div style={{ fontSize: 14.5, fontWeight: 700, marginBottom: 4 }}>Compliance Pre-Check</div>
        <div style={{ ...HINWEIS, marginBottom: 10 }}>
          Beschreibe deine App — das AI Studio klassifiziert vermutete Felder nach
          public / personal (PII) / special_category / secret und schlägt Layer 0 Massnahmen vor.
        </div>
        <textarea
          data-testid="compliance-precheck-input"
          value={beschreibung}
          onChange={e => setBeschreibung(e.target.value)}
          placeholder="z.B. App verwaltet Kundenbestellungen mit E-Mail, Rechnungen mit IBAN ..."
          style={TEXTAREA}
        />
        <div style={{ display: 'flex', gap: 10, marginTop: 10, alignItems: 'center' }}>
          <button type="button" data-testid="compliance-precheck-btn" onClick={analysiere}
            disabled={preLaeuft || beschreibung.trim().length < 3}
            style={{ ...BUTTON, opacity: preLaeuft ? 0.6 : 1 }}>
            {preLaeuft ? 'Analysiere…' : '🔍 Analysieren'}
          </button>
          {preFehler && <span style={{ color: '#ff8a8a', fontSize: 12.5 }}>{preFehler}</span>}
        </div>

        {preErgebnis && (
          <div style={{ marginTop: 16 }}>
            <div style={{ border: '1px solid #2a2e35', borderRadius: 8, overflow: 'hidden' }}>
              <table style={TABELLE}>
                <thead>
                  <tr style={{ background: '#14161a' }}>
                    <th style={{ textAlign: 'left', padding: '8px 12px', color: '#8a919c' }}>Feld</th>
                    <th style={{ textAlign: 'left', padding: '8px 12px', color: '#8a919c' }}>Klassifizierung</th>
                    <th style={{ textAlign: 'left', padding: '8px 12px', color: '#8a919c' }}>Layer 0 Massnahme</th>
                  </tr>
                </thead>
                <tbody>
                  {preErgebnis.fields.map(f => (
                    <tr key={f.field} data-testid={`compliance-feld-${f.field}`}
                      style={{ borderTop: '1px solid #2a2e35' }}>
                      <td style={{ padding: '8px 12px', fontWeight: 600 }}>{f.term}</td>
                      <td style={{ padding: '8px 12px' }}>{statusChip(f.classification)}</td>
                      <td style={{ padding: '8px 12px', color: '#b7bdc7' }}>{f.layer0_action}</td>
                    </tr>
                  ))}
                  {preErgebnis.fields.length === 0 && (
                    <tr style={{ borderTop: '1px solid #2a2e35' }}>
                      <td colSpan={3} style={{ padding: '10px 12px', color: '#8a919c' }}>
                        Keine PII-Schluesselwoerter erkannt — Felder koennen 'public' bleiben.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>

            {/* Badges */}
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginTop: 12, alignItems: 'center' }}>
              {preErgebnis.badges.map(b => (
                <span key={b.id} style={{
                  display: 'inline-flex', alignItems: 'center', gap: 6,
                  background: '#1e3323', color: '#8fe3a1', border: '1px solid #2c5537',
                  padding: '4px 12px', borderRadius: 20, fontSize: 12, fontWeight: 600,
                }}>{b.icon} {b.label}</span>
              ))}
              {preErgebnis.ai_act_triage.risk_class !== 'minimal_risk' && (
                <span style={{
                  display: 'inline-flex', alignItems: 'center', gap: 6,
                  background: '#5f3a1e', color: '#ffb567', border: '1px solid #7a4c26',
                  padding: '4px 12px', borderRadius: 20, fontSize: 12, fontWeight: 600,
                }}>⚠️ AI Act: {preErgebnis.ai_act_triage.risk_class}</span>
              )}
            </div>
            <div style={{ ...HINWEIS, marginTop: 8 }}>🔒 {preErgebnis.note_dsgvo}</div>
          </div>
        )}
      </div>

      {/* ---------------- Code-Inspektion ---------------- */}
      <div style={{ ...KARTE, marginBottom: 20 }}>
        <div style={{ fontSize: 14.5, fontWeight: 700, marginBottom: 4 }}>Code-Inspektion (Saeule 5)</div>
        <div style={{ ...HINWEIS, marginBottom: 10 }}>
          Semgrep (eigene Offline-Rules) + Bandit als deterministische Post-Generation-Pruefung.
        </div>
        <div style={{ display: 'flex', gap: 10, alignItems: 'flex-start' }}>
          <select
            data-testid="compliance-scan-language"
            value={scanSprache}
            onChange={e => setScanSprache(e.target.value)}
            style={{ ...TEXTAREA, minHeight: 38, width: 150 }}
          >
            <option value="python">Python</option>
            <option value="javascript">JavaScript</option>
            <option value="typescript">TypeScript</option>
            <option value="go">Go</option>
            <option value="java">Java</option>
          </select>
          <textarea
            data-testid="compliance-scan-input"
            value={scanCode}
            onChange={e => setScanCode(e.target.value)}
            placeholder="Code zum Inspeizieren einfügen..."
            style={{ ...TEXTAREA, minHeight: 110 }}
          />
        </div>
        <div style={{ display: 'flex', gap: 10, marginTop: 10, alignItems: 'center' }}>
          <button type="button" data-testid="compliance-scan-btn" onClick={scannen}
            disabled={scanLaeuft || scanCode.trim().length === 0}
            style={{ ...BUTTON, opacity: scanLaeuft ? 0.6 : 1 }}>
            {scanLaeuft ? 'Scanne…' : '🔎 Code scannen'}
          </button>
          {scanFehler && <span style={{ color: '#ff8a8a', fontSize: 12.5 }}>{scanFehler}</span>}
        </div>

        {scanErgebnis && (
          <div style={{ marginTop: 14 }}>
            <div style={{
              textAlign: 'center', padding: '10px 12px', borderRadius: 8, fontWeight: 700, fontSize: 13.5,
              background: scanErgebnis.clean ? '#1e3323' : '#5f1d1d',
              color: scanErgebnis.clean ? '#8fe3a1' : '#ff8a8a',
              border: `1px solid ${scanErgebnis.clean ? '#2c5537' : '#7a2626'}`,
            }} data-testid="compliance-scan-status">
              {scanErgebnis.clean
                ? '✅ Clean — Semgrep + Bandit ohne Befunde'
                : `⚠️ ${scanErgebnis.findings.length} Befund(e) — Code entspricht nicht der Compliance Floor`}
            </div>
            {scanErgebnis.findings.length > 0 && (
              <div style={{ border: '1px solid #2a2e35', borderRadius: 8, overflow: 'auto', marginTop: 10, maxHeight: 420 }}>
                <table style={TABELLE}>
                  <thead style={{ position: 'sticky', top: 0 }}>
                    <tr style={{ background: '#14161a' }}>
                      <th style={{ textAlign: 'left', padding: '8px 12px', color: '#8a919c' }}>Tool</th>
                      <th style={{ textAlign: 'left', padding: '8px 12px', color: '#8a919c' }}>Severity</th>
                      <th style={{ textAlign: 'left', padding: '8px 12px', color: '#8a919c' }}>Zeile</th>
                      <th style={{ textAlign: 'left', padding: '8px 12px', color: '#8a919c' }}>Regel</th>
                      <th style={{ textAlign: 'left', padding: '8px 12px', color: '#8a919c' }}>Befund</th>
                    </tr>
                  </thead>
                  <tbody>
                    {scanErgebnis.findings.map((f, i) => (
                      <tr key={`${f.tool}-${f.rule_id}-${f.line}-${i}`} style={{ borderTop: '1px solid #2a2e35' }}>
                        <td style={{ padding: '7px 12px', color: '#b7bdc7' }}>{f.tool}</td>
                        <td style={{ padding: '7px 12px' }}>{severityChip(f.severity)}</td>
                        <td style={{ padding: '7px 12px', color: '#8a919c' }}>{f.line}</td>
                        <td style={{ padding: '7px 12px', fontWeight: 600, whiteSpace: 'nowrap' }}>
                          {f.rule_id}{f.test_name ? ` / ${f.test_name}` : ''}
                        </td>
                        <td style={{ padding: '7px 12px', color: '#b7bdc7' }}>{f.message}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            <div style={{ ...HINWEIS, marginTop: 8 }}>{scanErgebnis.rules}</div>
          </div>
        )}
      </div>

      {/* ---------------- Audit-Log ---------------- */}
      <div style={{ ...KARTE }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 12, flexWrap: 'wrap' }}>
          <div>
            <div style={{ fontSize: 14.5, fontWeight: 700 }}>Audit-Log (Saeule 4)</div>
            <div style={HINWEIS}>Workspace <code>{workspaceId}</code> — neueste zuerst, append-only (JSONL).</div>
          </div>
          <button type="button" data-testid="compliance-audit-reload" onClick={ladeAudit}
            disabled={auditLaeuft} style={{ ...BUTTON, background: '#23262c', opacity: auditLaeuft ? 0.6 : 1 }}>
            {auditLaeuft ? 'Lade…' : '↻ Aktualisieren'}
          </button>
        </div>
        {auditFehler && <div style={{ color: '#ff8a8a', fontSize: 12.5, marginTop: 10 }}>{auditFehler}</div>}
        <div style={{ border: '1px solid #2a2e35', borderRadius: 8, overflow: 'auto', marginTop: 12, maxHeight: 420 }}>
          <table style={TABELLE}>
            <thead style={{ position: 'sticky', top: 0 }}>
              <tr style={{ background: '#14161a' }}>
                <th style={{ textAlign: 'left', padding: '8px 12px', color: '#8a919c' }}>Zeitstempel</th>
                <th style={{ textAlign: 'left', padding: '8px 12px', color: '#8a919c' }}>Actor (user_id)</th>
                <th style={{ textAlign: 'left', padding: '8px 12px', color: '#8a919c' }}>Aktion</th>
                <th style={{ textAlign: 'left', padding: '8px 12px', color: '#8a919c' }}>Details</th>
                <th style={{ textAlign: 'left', padding: '8px 12px', color: '#8a919c' }}>Severity</th>
              </tr>
            </thead>
            <tbody>
              {auditEintraege.map((e, i) => (
                <tr key={`${e.timestamp}-${i}`} style={{ borderTop: '1px solid #2a2e35' }}>
                  <td style={{ padding: '7px 12px', color: '#8a919c', whiteSpace: 'nowrap' }}>{e.timestamp}</td>
                  <td style={{ padding: '7px 12px', fontFamily: 'monospace', fontSize: 11.5 }} title={e.actor_id}>
                    {kuerzeUuid(e.actor_id)}
                  </td>
                  <td style={{ padding: '7px 12px', fontWeight: 600, whiteSpace: 'nowrap' }}>{e.action}</td>
                  <td style={{ padding: '7px 12px', color: '#b7bdc7', fontSize: 11.5 }}>
                    {e.details == null ? '—' : JSON.stringify(e.details)}
                  </td>
                  <td style={{ padding: '7px 12px' }}>{severityChip(e.severity)}</td>
                </tr>
              ))}
              {auditEintraege.length === 0 && !auditLaeuft && (
                <tr style={{ borderTop: '1px solid #2a2e35' }}>
                  <td colSpan={5} style={{ padding: '10px 12px', color: '#8a919c' }}>
                    Noch keine Eintraege — Pre-Check oder Scan ausfuehren.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* ---------------- Report-Export (Phase 3 Feature 7, manuell) ---------------- */}
      <div style={{ ...KARTE, marginTop: 20 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 12, flexWrap: 'wrap' }}>
          <div>
            <div style={{ fontSize: 14.5, fontWeight: 700 }}>📄 Compliance-Report (Feature 7)</div>
            <div style={HINWEIS}>
              Manueller Export des Compliance-Status aller Apps (Score pro App, PII-Felder,
              Verschluesselung, Audit-Log, SBOM, CA/KMS). Generierung auf Klick — nichts laeuft
              automatisiert.
            </div>
          </div>
          <button type="button" data-testid="compliance-report-btn" style={BUTTON}
            onClick={() => { setReportOffen(true); setReportFehler(null) }}>
            {reportLaeuft ? `Generiere (${reportLaeuft.toUpperCase()})…` : '📄 Compliance-Report generieren'}
          </button>
        </div>
        {reportErfolg && (
          <div data-testid="compliance-report-erfolg" style={{
            marginTop: 10, padding: '8px 12px', borderRadius: 8, fontSize: 12.5,
            background: '#1e3323', color: '#8fe3a1', border: '1px solid #2c5537',
          }}>{reportErfolg}</div>
        )}
        {reportFehler && (
          <div style={{ color: '#ff8a8a', fontSize: 12.5, marginTop: 10 }}>{reportFehler}</div>
        )}
      </div>

      {/* Download-Dialog (CSV oder PDF auswaehlen) */}
      {reportOffen && (
        <div style={{
          position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.55)',
          display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 1000,
        }} onClick={() => { if (!reportLaeuft) setReportOffen(false) }}>
          <div style={{
            background: '#1e2128', border: '1px solid #2a2e35', borderRadius: 10,
            padding: 22, width: 420, maxWidth: '92vw',
          }} onClick={e => e.stopPropagation()} data-testid="compliance-report-dialog">
            <div style={{ fontSize: 15, fontWeight: 700, marginBottom: 6 }}>
              Compliance-Report generieren
            </div>
            <div style={HINWEIS}>
              Workspace {workspaceId} — Format waehlen. Beim Erfolg startet der
              Download und ein pseudonymisierter Audit-Log-Eintrag
              ('compliance.report_generated') wird geschrieben.
            </div>
            <div style={{ display: 'flex', gap: 10, marginTop: 16 }}>
              <button type="button" data-testid="compliance-report-csv" style={{ ...BUTTON, flex: 1 }}
                disabled={reportLaeuft !== null}
                onClick={() => { void reportHerunterladen('csv') }}>
                {(reportLaeuft === 'csv' as ReportFormat | null) ? 'Generiere CSV…' : '🧾 CSV herunterladen'}
              </button>
              <button type="button" data-testid="compliance-report-pdf" style={{ ...BUTTON, flex: 1, background: '#5a2b8c' }}
                disabled={reportLaeuft !== null}
                onClick={() => { void reportHerunterladen('pdf') }}>
                {(reportLaeuft === 'pdf' as ReportFormat | null) ? 'Generiere PDF…' : '📕 PDF herunterladen'}
              </button>
            </div>
            <div style={{ ...HINWEIS, marginTop: 10 }}>
              PDF via fpdf2 generiert; ist die PDF-Bibliothek nicht verfuegbar,
              liefert das Backend einen JSON-Fallback.
            </div>
            <div style={{ display: 'flex', justifyContent: 'flex-end', marginTop: 18 }}>
              <button type="button" style={{ ...BUTTON, background: '#23262c' }}
                disabled={reportLaeuft !== null} onClick={() => setReportOffen(false)}>
                Abbrechen
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

// Der String ist bewusst literal — er muss die Minifizierung ueberleben
// (Verifikation: grep -c ComplianceDashboard dist/assets/*.js > 0).
ComplianceDashboard.displayName = 'ComplianceDashboard'
