// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

/**
 * ComplianceStandardsEditor (Phase 2 'Secure by Design', Konzept v009
 * Kapitel 3 + 5, Menuepunkt 1 "Compliance & Standards") — 3-Tier-Editor:
 *
 * - Tier 1 Legal Floor: READ-ONLY Liste (DSGVO, EU AI Act, ISO 27001)
 *   mit Info-Beschreibung, grau eingefaerbt, kein Edit-Button.
 * - Tier 2 Industry Preset: Radio-Waehler (Logistik aktiv, Pharma,
 *   Finanzen, Custom). Wechsel ueber Bestaetigungs-Dialog
 *   "Preset wechseln? Gilt nur fuer neue Apps."
 * - Tier 3 Company Rules: Baustein-Editor (strukturierte Auswahl, KEIN
 *   Freitext) ueber Kategorien Netzwerk/Datenbank/Logging/Verschluesselung;
 *   gewaehlte Bausteine als Liste mit X zum Entfernen,
 *   "Regel hinzufuegen" oeffnet den Baustein-Picker.
 * - Aenderungsverlauf (Audit): letzte 5 Aenderungen (Datum, pseudonymisierter
 *   User-UUID, Aktion).
 * - Speichern-Button: persistiert Tier 2 + Tier 3 PER BACKEND
 *   (GET/PUT /api/compliance/config, Phase 2C — julyve_enterprise.
 *   compliance_config) und schreibt den Verlauf; Loading-State beim API-Call,
 *   Fehler-Meldung mit localStorage-Fallback (complianceShared.saveConfig).
 *
 * Hinweis-Geltungsbereich: "Diese Regeln gelten ab sofort nur fuer neu
 * generierte Apps." (Konzept Abschn. "Geltungsbereich: Nur neue Apps").
 *
 * Route: #/compliance-standards (AppShell, Compliance-Untermenue).
 */
import { useEffect, useMemo, useState } from 'react'

import {
  BAUSTEIN_KATEGORIEN, PRESETS, TIER_1,
  kuerzeUuid, ladeHistorie, ladeStandards, loadConfig, saveConfig,
  type ComplianceStandardsConfig, type PresetKey,
  type StandardsHistorienEintrag,
} from './complianceShared'
import { authHeader } from './api'

/** componentName string — muss die Vite-Minifizierung ueberleben
 *  (Verifikation grept 'ComplianceStandardsEditor' aus dist/assets/*.js). */
const COMPONENT_KENNER = 'ComplianceStandardsEditor'

// ------------------------------------------------------------------ Styles (dunkles Phase-1-Theme)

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
  marginBottom: 20,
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

const BUTTON_DELETT: React.CSSProperties = {
  ...BUTTON,
  background: '#5f1d1d',
  padding: '4px 10px',
  fontSize: 12,
}

const HINWEIS: React.CSSProperties = {
  fontSize: 11.5,
  color: '#8a919c',
  lineHeight: 1.5,
}

const TABELLE: React.CSSProperties = {
  width: '100%',
  borderCollapse: 'collapse',
  fontSize: 12.5,
}

const OVERLAY: React.CSSProperties = {
  position: 'fixed', inset: 0, zIndex: 1400,
  background: 'rgba(0,0,0,0.55)',
  display: 'flex', alignItems: 'center', justifyContent: 'center',
}

// ------------------------------------------------------------------ Komponente

export default function ComplianceStandardsEditor({ workspaceId, actorId }: {
  workspaceId: string
  /** Auth-UUID (pseudonymisierungspflichtig) fuer den Aenderungsverlauf. */
  actorId?: string | null
}) {
  // Platzhalter bis der Backend-Call antwortet (localStorage-Snapshot fuer
  // den Sofort-Aufbau; Backend ueberschreibt — Phase 2C Source of Truth).
  const [config, setConfig] = useState<ComplianceStandardsConfig>(
    () => ladeStandards(workspaceId))
  const [historie, setHistorie] = useState<StandardsHistorienEintrag[]>(
    () => ladeHistorie(workspaceId))
  /** Pending-Preset des Bestaetigungsdialogs. */
  const [presetAnfrage, setPresetAnfrage] = useState<PresetKey | null>(null)
  const [pickerOffen, setPickerOffen] = useState(false)
  const [erfolg, setErfolg] = useState<string | null>(null)
  // ---------- Phase 2C: Backend-Ladung (Loading/Fehler) + Speicher-Zustand
  const [geladen, setGeladen] = useState(false)
  const [ladeFehler, setLadeFehler] = useState<string | null>(null)
  const [ladeQuelle, setLadeQuelle] = useState<'backend' | 'lokal' | null>(null)
  const [speichert, setSpeichert] = useState(false)
  const [speicherFehler, setSpeicherFehler] = useState<string | null>(null)

  useEffect(() => {
    setGeladen(false)
    setLadeFehler(null)
    setErfolg(null)
    setSpeicherFehler(null)
    let abgebrochen = false
    void (async () => {
      const ergebnis = await loadConfig(workspaceId)
      if (abgebrochen) return  // Workspace gewechselt waehrend des Calls
      if (ergebnis.config) setConfig(ergebnis.config)
      setLadeQuelle(ergebnis.quelle)
      setLadeFehler(ergebnis.fehler)
      setHistorie(ladeHistorie(workspaceId))
      setGeladen(true)
    })()
    return () => { abgebrochen = true }
  }, [workspaceId])

  const gewaehlteBausteine = useMemo(() => config.rules, [config.rules])

  // ---------------- Tier 2: Preset-Vorschau + Bestaetigungsdialog
  const presetBeschreibung = useMemo(
    () => PRESETS.find(p => p.key === config.preset)?.beschreibung ?? '',
    [config.preset])

  /** Bestaetigungsdialog vor der Preset-Aenderung. */
  const presetWechselAnfragen = (key: PresetKey) => {
    if (key === config.preset) return
    setPresetAnfrage(key)
  }

  const presetWechselBestaetigen = () => {
    if (presetAnfrage) {
      setConfig(c => ({ ...c, preset: presetAnfrage }))
    }
    setPresetAnfrage(null)
  }

  // ---------------- Tier 3: Baustein-Editor (Draft bis "Speichern")
  const bausteinUmschalten = (id: string) => {
    setConfig(c => ({
      ...c,
      rules: c.rules.includes(id) ? c.rules.filter(r => r !== id) : [...c.rules, id],
    }))
  }

  // ---------------- Speichern (Phase 2C: per Backend, Fallback lokal)
  const speichern = async () => {
    if (speichert) return
    setSpeichert(true)
    setErfolg(null)
    setSpeicherFehler(null)
    try {
      const ergebnis = await saveConfig(
        workspaceId, { preset: config.preset, rules: config.rules },
        actorId ?? null)
      if (ergebnis.config) setConfig(ergebnis.config)
      setHistorie(ergebnis.historie)
      if (ergebnis.quelle === 'backend') {
        setErfolg('✅ Standards im Backend gespeichert — gelten ab sofort nur für neu generierte Apps.')
        window.setTimeout(() => setErfolg(null), 8000)
      } else {
        // Fallback: Stand liegt (nur) im localStorage + Aenderungen nicht auditiert.
        setSpeicherFehler(ergebnis.fehler ??
          'Speichern fehlgeschlagen — Standards nur lokal gesichert.')
      }
    } finally {
      setSpeichert(false)
    }
  }

  return (
    <div style={PAGE} data-testid={`${COMPONENT_KENNER}-root`}>
      {/* Kopf */}
      <div style={{ display: 'flex', flexDirection: 'column', gap: 6, marginBottom: 20 }}>
        <div style={{ fontSize: 20, fontWeight: 700 }}>⚙️ Compliance &amp; Standards</div>
        <div style={HINWEIS}>
          3-Tier-Modell (v1.1, 28.11.2026): Legal Floor kann niemand ändern,
          Preset wählen nur der Owner, Company Rules als strukturierte
          Bausteine (kein Freitext — deterministisch prüfbar).
        </div>
        <div style={HINWEIS} data-testid="standards-quelle">
          Speicherort:{' '}
          <b style={{ color: '#b7bdc7' }}>
            {ladeQuelle === 'backend'
              ? 'Backend (julyve_enterprise.compliance_config)'
              : ladeQuelle === 'lokal'
                ? 'localStorage (Fallback)'
                : 'lädt…'}
          </b>
        </div>
      </div>

      {/* Loading-State beim Backend-Call (Phase 2C) */}
      {!geladen && (
        <div data-testid="standards-ladung" style={{
          background: '#14161a', border: '1px solid #2a2e35', borderRadius: 8,
          padding: '12px 14px', marginBottom: 14, color: '#8a919c', fontSize: 12.5,
        }}>
          ⏳ Lade Standards vom Backend…
        </div>
      )}

      {/* Fehler-Meldung mit Fallback-Hinweis (API fehlgeschlagen) */}
      {ladeFehler && (
        <div data-testid="standards-ladefehler" style={{
          background: '#5f3a1e', color: '#ffb567', border: '1px solid #7a4a24',
          padding: '8px 14px', borderRadius: 8, marginBottom: 14, fontSize: 12.5,
          lineHeight: 1.5,
        }}>
          ⚠️ {ladeFehler}
        </div>
      )}

      {/* ---------------- Tier 1: Legal Floor (READ-ONLY) ---------------- */}
      <div style={KARTE} data-testid="standards-tier1">
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 6 }}>
          <div style={{ fontSize: 14.5, fontWeight: 700 }}>📋 Legal Floor (Tier 1)</div>
          <span style={{
            background: '#23262c', color: '#9aa0a6', fontSize: 10.5,
            fontWeight: 700, padding: '3px 8px', borderRadius: 6, letterSpacing: 0.5,
          }}>🔒 READ-ONLY</span>
        </div>
        <div style={{ ...HINWEIS, marginBottom: 10 }}>
          Gesetzliche Mindeststandards — fest von Julyve, immer aktiv, kein Override.
        </div>
        {TIER_1.map(eintrag => (
          <div key={eintrag.id} data-testid={`standards-tier1-${eintrag.id}`}
            style={{
              display: 'flex', gap: 10, alignItems: 'flex-start',
              background: '#14161a', border: '1px solid #23262c', borderRadius: 8,
              padding: '10px 12px', marginBottom: 8, color: '#b7bdc7',
            }}>
            <span style={{ fontSize: 16 }}>{eintrag.icon}</span>
            <div style={{ flex: 1 }}>
              <div style={{ fontWeight: 700, fontSize: 13, color: '#9aa0a6' }}>{eintrag.label}</div>
              <div style={{ ...HINWEIS, marginTop: 2 }}>{eintrag.beschreibung}</div>
            </div>
            <span title={eintrag.beschreibung} style={{ cursor: 'help', color: '#4c8bf5' }}>ⓘ</span>
          </div>
        ))}
      </div>

      {/* ---------------- Tier 2: Industry Preset ---------------- */}
      <div style={KARTE} data-testid="standards-tier2">
        <div style={{ fontSize: 14.5, fontWeight: 700, marginBottom: 6 }}>🏭 Industry Preset (Tier 2) — ✏️ Wählbar</div>
        <div style={{ ...HINWEIS, marginBottom: 10 }}>
          Der Owner wählt eine Branche. Presets überlagern Tier 1 nie —
          strictness wins. Wechsel gilt nur für neu generierte Apps.
        </div>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
          {PRESETS.map(p => (
            <label key={p.key}
              style={{
                display: 'flex', gap: 8, alignItems: 'flex-start',
                background: config.preset === p.key ? '#1d2a44' : '#14161a',
                border: config.preset === p.key ? '1px solid #2b4a8c' : '1px solid #23262c',
                borderRadius: 8, padding: '9px 12px', cursor: 'pointer',
              }}>
              <input
                type="radio"
                name="compliance-preset"
                data-testid={`preset-radio-${p.key}`}
                checked={config.preset === p.key}
                onChange={() => presetWechselAnfragen(p.key)}
                style={{ marginTop: 2 }}
              />
              <div>
                <div style={{ fontWeight: 600, fontSize: 13 }}>
                  {p.label}{config.preset === p.key ? ' (aktiv)' : ''}
                </div>
                <div style={{ ...HINWEIS, marginTop: 2 }}>{p.beschreibung}</div>
              </div>
            </label>
          ))}
        </div>
        <div style={{ ...HINWEIS, marginTop: 8 }}>
          Aktuelle Auswahl: <b style={{ color: '#b7bdc7' }}>
            {PRESETS.find(p => p.key === config.preset)?.label ?? config.preset}
          </b> — {presetBeschreibung}
        </div>
      </div>

      {/* ---------------- Tier 3: Company Rules (Baustein-Editor) ---------------- */}
      <div style={KARTE} data-testid="standards-tier3">
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 6, flexWrap: 'wrap' }}>
          <div style={{ fontSize: 14.5, fontWeight: 700 }}>🏢 Company Rules (Tier 3) — ✏️ Editierbar</div>
          <span style={{
            background: '#1e3323', color: '#8fe3a1', fontSize: 10.5,
            fontWeight: 700, padding: '3px 8px', borderRadius: 6,
          }}>nur additiv</span>
        </div>
        <div style={{ ...HINWEIS, marginBottom: 10 }}>
          Strukturierte Baustein-Auswahl (kein Freitext): jeder Baustein wird
          zu einer deterministischen Policy-Regel, die der Compliance-Floor-Linter prüfen kann.
        </div>

        {/* Gewaehlte Bausteine */}
        {gewaehlteBausteine.length === 0 && (
          <div style={{
            background: '#14161a', border: '1px dashed #2a2e35', borderRadius: 8,
            padding: '12px 14px', color: '#8a919c', fontSize: 12.5, marginBottom: 8,
          }}>
            Noch keine Bausteine gewählt — füge die erste Regel hinzu.
          </div>
        )}
        {gewaehlteBausteine.map(id => {
          const eintrag = BAUSTEIN_KATEGORIEN
            .flatMap(k => k.bausteine)
            .find(b => b.id === id)
          return (
            <div key={id} data-testid={`tier3-regel-${id}`} style={{
              display: 'flex', alignItems: 'center', gap: 10,
              background: '#14161a', border: '1px solid #23262c', borderRadius: 8,
              padding: '7px 12px', marginBottom: 6,
            }}>
              <span style={{ fontSize: 14 }}>{eintrag ? iconFuerBaustein(id) : '❓'}</span>
              <div style={{ flex: 1, minWidth: 0 }}>
                <div style={{ fontSize: 12.5, fontWeight: 600 }}>{eintrag?.label ?? id}</div>
                {eintrag && <div style={{ ...HINWEIS, marginTop: 1 }}>{eintrag.desc}</div>}
              </div>
              <button
                type="button"
                data-testid={`tier3-remove-${id}`}
                title="Regel entfernen (Draft — wirksam nach Speichern)"
                aria-label={`Regel entfernen: ${eintrag?.label ?? id}`}
                onClick={() => bausteinUmschalten(id)}
                style={BUTTON_DELETT}
              >✕</button>
            </div>
          )
        })}

        <button type="button" data-testid="tier3-add-btn" onClick={() => setPickerOffen(true)} style={BUTTON}>
          ＋ Regel hinzufügen (Baustein wählen)
        </button>
        <div style={{ ...HINWEIS, marginTop: 10 }}>
          ℹ️ Diese Regeln gelten ab sofort nur für neu generierte Apps.
          Bestehende Apps werden nicht blockiert — Workspace-Audit prüfen.
        </div>
      </div>

      {/* ---------------- Aenderungsverlauf (Audit) ---------------- */}
      <div style={KARTE} data-testid="standards-historie">
        <div style={{ fontSize: 14.5, fontWeight: 700, marginBottom: 6 }}>📝 Änderungsverlauf (Audit)</div>
        <div style={{ ...HINWEIS, marginBottom: 10 }}>
          Letzte 5 Änderungen — User nur als pseudonymisierte UUID (Säule 4), nie Klarnamen.
        </div>
        <div style={{ border: '1px solid #2a2e35', borderRadius: 8, overflow: 'hidden' }}>
          <table style={TABELLE} data-testid="standards-history-table">
            <thead>
              <tr style={{ background: '#14161a' }}>
                <th style={{ textAlign: 'left', padding: '7px 12px', color: '#8a919c' }}>Datum</th>
                <th style={{ textAlign: 'left', padding: '7px 12px', color: '#8a919c' }}>User (pseudonymisiert)</th>
                <th style={{ textAlign: 'left', padding: '7px 12px', color: '#8a919c' }}>Aktion</th>
              </tr>
            </thead>
            <tbody>
              {historie.slice(-5).reverse().map((eintrag, i) => (
                <tr key={`${eintrag.ts}-${i}`}
                  data-testid={`standards-historie-zeile-${i}`}
                  style={{ borderTop: '1px solid #2a2e35' }}>
                  <td style={{ padding: '7px 12px', whiteSpace: 'nowrap', color: '#b7bdc7' }}>
                    {new Date(eintrag.ts).toLocaleString('de-DE')}
                  </td>
                  <td style={{ padding: '7px 12px', fontFamily: 'monospace', color: '#9aa0a6' }}>{eintrag.actor}</td>
                  <td style={{ padding: '7px 12px' }}>{eintrag.action}</td>
                </tr>
              ))}
              {historie.length === 0 && (
                <tr style={{ borderTop: '1px solid #2a2e35' }}>
                  <td colSpan={3} style={{ padding: '10px 12px', color: '#8a919c' }}>
                    Noch keine Änderungen — Speichern erzeugt den ersten Eintrag.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* ---------------- Speichern ---------------- */}
      <div style={{ display: 'flex', gap: 12, alignItems: 'center', flexWrap: 'wrap' }}>
        <button type="button" data-testid="standards-save-btn" onClick={speichern}
          disabled={speichert}
          style={{ ...BUTTON, opacity: speichert ? 0.6 : 1, cursor: speichert ? 'wait' : 'pointer' }}>
          {speichert ? '💾 Speichern…' : '💾 Speichern'}
        </button>
        {erfolg && (
          <span data-testid="standards-erfolg" style={{
            background: '#1e3323', color: '#8fe3a1', border: '1px solid #2c5537',
            padding: '6px 14px', borderRadius: 8, fontSize: 12.5, fontWeight: 600,
          }}>{erfolg}</span>
        )}
        {speicherFehler && (
          <span data-testid="standards-speicherfehler" style={{
            background: '#5f3a1e', color: '#ffb567', border: '1px solid #7a4a24',
            padding: '6px 14px', borderRadius: 8, fontSize: 12.5, maxWidth: 640,
          }}>⚠️ {speicherFehler}</span>
        )}
        {!erfolg && !speicherFehler && (
          <span style={HINWEIS}>
            Speichert Tier 2 + Tier 3 per Backend. Gilt ab sofort nur für neu generierte Apps.
          </span>
        )}
      </div>

      {/* ---------------- Preset-Wechsel Bestaetigungsdialog ---------------- */}
      {presetAnfrage && (
        <div style={OVERLAY} data-testid="preset-confirm-dialog">
          <div style={{
            background: '#1b1e25', border: '1px solid #2a2e35', borderRadius: 12,
            padding: '22px 24px', maxWidth: 420, width: '90%',
            boxShadow: '0 10px 40px rgba(0,0,0,0.6)',
          }} role="dialog" aria-modal="true">
            <div style={{ fontSize: 15, fontWeight: 700, marginBottom: 8 }}>Preset wechseln?</div>
            <div style={{ ...HINWEIS, marginBottom: 14 }}>
              Neues Preset: <b style={{ color: '#b7bdc7' }}>
                {PRESETS.find(p => p.key === presetAnfrage)?.label}
              </b>.<br />
              Preset wechseln? Gilt nur für neue Apps. Bestehende Apps bleiben
              unberührt (Audit: Workspace-Audit).
            </div>
            <div style={{ display: 'flex', gap: 10, justifyContent: 'flex-end' }}>
              <button type="button" data-testid="preset-confirm-nein"
                onClick={() => setPresetAnfrage(null)} style={{ ...BUTTON, background: '#3a3f47' }}>
                Abbrechen
              </button>
              <button type="button" data-testid="preset-confirm-ja"
                onClick={presetWechselBestaetigen} style={BUTTON}>
                Wechseln
              </button>
            </div>
          </div>
        </div>
      )}

      {/* ---------------- Baustein-Picker (Tier 3) ---------------- */}
      {pickerOffen && (
        <div style={OVERLAY} data-testid="tier3-picker">
          <div style={{
            background: '#1b1e25', border: '1px solid #2a2e35', borderRadius: 12,
            padding: '20px 22px', maxWidth: 620, width: '94%', maxHeight: '82vh',
            overflow: 'auto', boxShadow: '0 10px 40px rgba(0,0,0,0.6)',
          }} role="dialog" aria-modal="true">
            <div style={{ fontSize: 15, fontWeight: 700, marginBottom: 4 }}>Baustein wählen</div>
            <div style={{ ...HINWEIS, marginBottom: 14 }}>
              Strukturierte Auswahl (kein Freitext). Klick setzt den Baustein
              in den Draft — wirksam nach "Speichern".
            </div>
            {BAUSTEIN_KATEGORIEN.map(kategorie => (
              <div key={kategorie.key} style={{ marginBottom: 14 }} data-testid={`tier3-kategorie-${kategorie.key}`}>
                <div style={{ fontWeight: 700, fontSize: 13, marginBottom: 6 }}>
                  {kategorie.icon} {kategorie.label}
                </div>
                {kategorie.bausteine.map(b => {
                  const aktiv = config.rules.includes(b.id)
                  return (
                    <button key={b.id} type="button" data-testid={`baustein-${b.id}`}
                      onClick={() => bausteinUmschalten(b.id)}
                      style={{
                        display: 'block', width: '100%', textAlign: 'left',
                        background: aktiv ? '#1d2a44' : '#14161a',
                        border: aktiv ? '1px solid #2b4a8c' : '1px solid #23262c',
                        borderRadius: 8, padding: '8px 12px', marginBottom: 6,
                        cursor: 'pointer', color: '#e8eaed', fontFamily: 'inherit', fontSize: 12.5,
                      }}>
                      <span style={{ marginRight: 6 }}>{aktiv ? '✅' : '➕'}</span>
                      <b>{b.label}</b>
                      <div style={{ ...HINWEIS, marginTop: 2 }}>{b.desc}</div>
                    </button>
                  )
                })}
              </div>
            ))}
            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 10 }}>
              <button type="button" data-testid="tier3-picker-fertig"
                onClick={() => setPickerOffen(false)} style={BUTTON}>
                Fertig
              </button>
            </div>
          </div>
        </div>
      )}

      {/* leichte Infozeile fuer die API-Verfuegbarkeit (Phase-1-Helper reuse) */}
      <div style={{ ...HINWEIS, marginTop: 12 }} data-testid="standards-meta">
        Workspace: {workspaceId.length > 13 ? `${workspaceId.slice(0, 8)}…` : workspaceId}
        · Actor: {kuerzeUuid(actorId ?? null)} · Regeln aktiv: {config.rules.length + PRESET_REGLER_ANGAHL(config.preset) + TIER_1.length}
        <span style={{ color: '#3a3f47' }}> · {authHeader()['Authorization'] ? 'API:JWT-aktiv' : 'API:lokal'}</span>
      </div>
    </div>
  )
}

/** Kategorie-Icon fuer einen Baustein (Tier 3 Liste). */
function iconFuerBaustein(id: string): string {
  if (id.startsWith('netz_')) return '🌐'
  if (id.startsWith('db_')) return '🗄️'
  if (id.startsWith('log_')) return '📝'
  if (id.startsWith('enc_')) return '🔐'
  return '🧩'
}

/** Anzahl Preset-Zusatzregeln (fuer die Metazeile). */
function PRESET_REGLER_ANGAHL(preset: PresetKey): number {
  if (preset === 'logistik') return 1
  if (preset === 'pharma') return 2
  if (preset === 'finanzen') return 2
  return 0
}
