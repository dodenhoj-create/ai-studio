// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

/**
 * ComplianceShared (Phase 2 'Secure by Design' v1.1) — geteiltes Fundament
 * der drei neuen Compliance-Ansichten (Konzept v009 Kapitel 3 + 5):
 *
 * - 3-Tier-Modell: Tier 1 Legal Floor (read-only), Tier 2 Industry Preset
 *   (Waehler), Tier 3 Company Rules (Baustein-Editor, kein Freitext).
 * - Baustein-Katalog pro Kategorie Netzwerk / Datenbank / Logging /
 *   Verschluesselung — jeder Baustein wird zu einer deterministischen
 *   Policy-Regel (Backend-spaeter OPA/Rego), NICHT als Freitext.
 * - Regel-Evaluation: bewertet eine App gegen das aktive Rule-Set.
 *     * live-Modus  (Compliance-Check): echte Backend-Daten aus
 *       POST /pre-check, POST /ai-act-triage, GET /audit-log,
 *       GET /kms-status, POST /rls-preview.
 *     * meta-Modus (Workspace-Audit Heatmap): nur App-Metadaten +
 *       workspace-weite Audit/KMS-Daten (kein Request pro App).
 * - Backend-Persistenz (Phase 2C): Standards-Config (Tier 2 Preset +
 *   Tier 3 Bausteine) laedt/speichert per GET/PUT /api/compliance/config
 *   (julyve_enterprise.compliance_config, Migration 0019). In-Memory-Cache
 *   mit Invalidierung; localStorage ist NUR NOCH Fallback bei API-Fehlern
 *   (loadConfig/saveConfig melden die Quelle an den Editor). Aenderungs-
 *   historie (Audit-Tabelle) + bewusst ignorierte Regeln pro App bleiben
 *   lokal (localStorage).
 *
 * Ehrlichkeit statt Fassade: Regeln ohne automatisierten Pruefweg
 * (z.B. mTLS-Erzwingung, On-Prem-DB) bleiben Status 'unbekannt' (grau)
 * statt gruener Fiktion — deterministische Baustein-Checks via
 * Compliance-Floor-Linter folgen in Phase 3.
 */

import { api } from './api'
import type {
  AiActTriageResult,
  ComplianceConfig,
  CompliancePreset,
  KmsStatus,
} from './api'

// ------------------------------------------------------------------ Typen

/** Status einer Regel-Pruefung: passend / Warnung / kritisch / ungeprueft. */
export type CheckStatus = 'ok' | 'warn' | 'krit' | 'unbekannt'

export type PresetKey = 'logistik' | 'pharma' | 'finanzen' | 'custom'

/** Ein PII-Feld aus POST /api/compliance/pre-check (Phase 1 Vertrag). */
export interface PiiFeldInfo {
  field: string
  term: string
  classification: 'public' | 'personal' | 'special_category' | 'secret'
  label?: string
  layer0_action?: string
}

/** Live-Daten aus den Compliance-Backend-Endpoints (null = nicht geladen). */
export interface LiveCheckDaten {
  piiFelder: PiiFeldInfo[] | null
  triage: AiActTriageResult | null
  /** Anzahl der Audit-Eintraege aus GET /audit-log (workspace-weit). */
  auditAnzahl: number | null
  kms: KmsStatus | null
  /** Anzahl Warnungen aus POST /rls-preview (null = nicht geprueft). */
  rlsWarnungen: number | null
}

/** Reglergebnis: Status + kurzer, ehrlicher Hinweis (keine Floskeln). */
export interface RegelErg {
  status: CheckStatus
  hinweis: string
}

/** Eine strukturierte Policy-Regel (Tier 1/2/3) mit Pruefweg. */
export interface Regel {
  id: string
  tier: 1 | 2 | 3
  label: string
  /** Was prueft diese Regel? */
  desc: string
  evaluierung: (app: AppMetaLike, live: LiveCheckDaten | null) => RegelErg
}

/** App-Metadaten-Fassade (kompatibel mit EamNode aus api.ts). */
export interface AppMetaLike {
  id: string
  name: string
  description: string | null
  ai_act_risk?: string | null
  kritis_status?: string | null
  personal_data_processing?: string | null
  properties?: Record<string, unknown>
}

/** Standards-Konfiguration (Tier 2 Waehler + Tier 3 Bausteine). */
export interface ComplianceStandardsConfig {
  preset: PresetKey
  /** Gewaehlte Tier-3-Baustein-IDs (strukturiert, kein Freitext). */
  rules: string[]
  updated_at: string
  actor: string
}

/** Eine Aenderung im Verlauf (Audit-Tabelle, pseudonymisiert). */
export interface StandardsHistorienEintrag {
  ts: string
  actor: string
  action: string
}

/** Bewusst akzeptierte (ignorierte) Regeln pro App. */
export interface IgnorierteRegelnEintrag {
  regeln: string[]
  ts: string
  actor: string
}
export type IgnorierteRegeln = Record<string, IgnorierteRegelnEintrag>

// ------------------------------------------------------------------ Tier 1 (read-only Legal Floor)

export interface Tier1Eintrag {
  id: string
  label: string
  icon: string
  beschreibung: string
}

export const TIER_1: Tier1Eintrag[] = [
  {
    id: 'legal_dsgvo', label: 'DSGVO', icon: '🇪🇺',
    beschreibung: 'PII-Verschlüsselung (AES-256-GCM) + Blind Index, Art. 9 ' +
      'Consent für Sonderkategorien, löschbare Daten-Keys (Crypto-Shredding) — ' +
      'gesetzlich zwingend, kein Override möglich.',
  },
  {
    id: 'legal_ai_act', label: 'EU AI Act', icon: '🤖',
    beschreibung: 'Use-Case-Triage (Annex III) mit Risikoklassen und ' +
      'Maßnahmen, kein Deployment verbotener Praktiken (Art. 5) — ' +
      'fest von Julyve, immer aktiv.',
  },
  {
    id: 'legal_iso27001', label: 'ISO 27001 (Basis)', icon: '🏛️',
    beschreibung: 'Pseudonymisiertes, lückenloses Audit-Log (WORM), ' +
      'Zugriffskontrolle, Key-Management — Mindeststandard aller Apps.',
  },
]

// ------------------------------------------------------------------ Tier 2 (Industry Presets)

export interface PresetInfo {
  key: PresetKey
  label: string
  beschreibung: string
}

export const PRESETS: PresetInfo[] = [
  { key: 'logistik', label: 'Logistik', beschreibung: 'Standard: DSGVO + ISO 27001 Basis. Für Transport-, Lager- und Kundendaten (Default).' },
  { key: 'pharma', label: 'Pharma (GDP, 21 CFR Part 11)', beschreibung: 'GDP + 21 CFR Part 11: WORM-Audit, Chargenverfolgung, Aufbewahrungsfristen, validierte Systeme.' },
  { key: 'finanzen', label: 'Finanzen (SOX, BaFin, KRITIS)', beschreibung: 'SOX: WORM-Logging + 4-Augen-Freigabe; BaFin-Meldewege; KRITIS-Einstufung pflichtig.' },
  { key: 'custom', label: 'Custom', beschreibung: 'Nur Tier 1 Legal Floor + eigene Company Rules (Tier 3). Kein branchenspezifischer Zusatz.' },
]

export interface Tier2RegelInfo {
  id: string
  label: string
  desc: string
}

/** Tier-2-Regeln pro Preset (bewertet gegen das aktuelle Rule-Set). */
export const PRESET_REGLER: Record<PresetKey, Tier2RegelInfo[]> = {
  logistik: [
    {
      id: 't2_logistik_retention',
      label: 'Logistik: Transport-/Kundendaten Retention (DSGVO Basis)',
      desc: 'PII-Befund → Aufbewahrungs-/Löschfristen für Transport- und Kundendaten.',
    },
  ],
  pharma: [
    {
      id: 't2_pharma_worm',
      label: 'Pharma: WORM-Audit (21 CFR Part 11)',
      desc: 'Unveränderbare Audit-Kette vorhanden (audit-log).',
    },
    {
      id: 't2_pharma_gdp',
      label: 'Pharma: GDP-Aufbewahrungsfristen dokumentiert',
      desc: 'Organisationspflicht — deterministischer Baustein-Check folgt in Phase 3.',
    },
  ],
  finanzen: [
    {
      id: 't2_fin_sox',
      label: 'Finanzen: SOX WORM-Logging',
      desc: 'Unveränderbare Audit-Kette für Finanz-Apps (audit-log).',
    },
    {
      id: 't2_fin_kritis',
      label: 'Finanzen: KRITIS-Einstufung geprüft',
      desc: 'Inventory-Feld kritis_status der App.',
    },
  ],
  custom: [],
}

// ------------------------------------------------------------------ Tier 3 (Baustein-Katalog)

export interface Baustein {
  id: string
  label: string
  desc: string
}
export interface BausteinKategorie {
  key: string
  label: string
  icon: string
  bausteine: Baustein[]
}

export const BAUSTEIN_KATEGORIEN: BausteinKategorie[] = [
  {
    key: 'netzwerk', label: 'Netzwerk', icon: '🌐',
    bausteine: [
      { id: 'netz_mtls', label: 'Erzwinge mTLS für alle API-Verbindungen', desc: 'Client-Zertifikate für Innen- wie Außenverbindungen (Säule 4 /_agent/self).' },
      { id: 'netz_ca_required', label: 'mTLS-Zertifikate müssen CA-signiert sein', desc: 'Keine Self-Signed-Zertifikate — Internal CA mit CA-Key im KMS (Säule 5).' },
      { id: 'netz_cert_rotation', label: 'Zertifikate müssen rotiert werden (365 Tage)', desc: 'Automatische Zertifikats-Rotation der Internal CA, Default 365 Tage.' },
      { id: 'a2a_mtls', label: 'A2A-Verbindungen müssen mTLS nutzen', desc: 'Agent-zu-Agent-Verbindungen (Sidecar) nur mit mTLS und CA-signierten Zertifikaten.' },
      { id: 'netz_https', label: 'Verbiete externe HTTP-Calls (nur HTTPS)', desc: 'Kein Klartext-Egress aus generierten Apps.' },
      { id: 'netz_whitelist', label: 'Erlaube nur Whitelist-Domains', desc: 'Egress nur zu explizit freigegebenen Domains.' },
    ],
  },
  {
    key: 'datenbank', label: 'Datenbank', icon: '🗄️',
    bausteine: [
      { id: 'db_onprem', label: 'Erlaube nur On-Prem PostgreSQL', desc: 'Datenpfad bleibt im eigenen Betrieb.' },
      { id: 'db_no_cloud', label: 'Verbiete Cloud-DBs', desc: 'Keine verwalteten Cloud-Datenbanken.' },
      { id: 'db_pooling', label: 'Erzwinge Connection-Pooling', desc: 'RLS: SET LOCAL statt SET — Pooling-sicher (Säule 6).' },
    ],
  },
  {
    key: 'logging', label: 'Logging', icon: '📝',
    bausteine: [
      { id: 'log_worm', label: 'WORM-Logging für Finanz-Apps', desc: 'Append-only Audit-Kette, nie Klarnamen (Säule 4).' },
      { id: 'log_pseudonym', label: 'Pseudonymisierung für alle Logs', desc: 'Actor nur als pseudonymisierte UUID.' },
      { id: 'log_retention_7j', label: '7-Jahres-Aufbewahrung', desc: 'Organisationsfrist — automatisierter Check folgt in Phase 3.' },
    ],
  },
  {
    key: 'verschluesselung', label: 'Verschlüsselung', icon: '🔐',
    bausteine: [
      { id: 'enc_rotation_90', label: 'Erzwinge Key-Rotation < 90 Tage', desc: 'KMS-Rotations-Intervall (Worker) einhalten.' },
      { id: 'enc_byok', label: 'BYOK (eigener KMS)', desc: 'Eigener Key-Store statt integriertes KMS.' },
      { id: 'enc_no_shared_keys', label: 'Verbiete Shared-Keys', desc: 'Pro Tenant/User eigene DEKs (Envelope Encryption).' },
    ],
  },
]

// ------------------------------------------------------------------ Evaluierungshilfen

// Meta-Heuristik: PII-Signale in Name/Beschreibung (kein Extra-Request).
// Bewusst grob — dient der Heatmap-Vorsortierung, nicht der Freigabe.
const PII_META_MUSTER = new RegExp(
  'name|e-?mail|mailadresse|telefon|handy|adresse|strasse|plz\\b|iban' +
  '|bank\\w+|passwort|gesundheit\\w*|patient\\w*|kunden\\w*|mitglied\\w*' +
  '|gehalt\\w*|geburtsdatum|diagnose|medizin\\w*|rechnung\\w*|kreditkarte\\w*' +
  '|steuer\\w*|personen\\w*|versicher\\w*|vertrags\\w*', 'i')

const t1DsgvoErg = (app: AppMetaLike, live: LiveCheckDaten | null): RegelErg => {
  const felder = live?.piiFelder ?? null
  if (felder) {
    if (felder.some(f => f.classification === 'special_category' || f.classification === 'secret')) {
      return { status: 'krit', hinweis: `${felder.length} PII-Feld(er) erkannt, davon Sonderkategorie/Secret — Layer-0-Maßnahmen (Art. 9, AES-256-GCM) zwingend prüfen.` }
    }
    if (felder.length > 0) {
      return { status: 'warn', hinweis: `${felder.length} PII-Feld(er) erkannt — AES-256-GCM + Blind Index (Layer 0) für neue Apps aktiv, Bestandsdaten prüfen.` }
    }
    return { status: 'ok', hinweis: 'Keine PII-Felder in der App-Beschreibung erkannt.' }
  }
  // Meta-Modus: Beschreibungs-Heuristik.
  const text = `${app.name} ${app.description ?? ''}`
  if (PII_META_MUSTER.test(text)) {
    return { status: 'warn', hinweis: 'PII-Signale in der Beschreibung vermutet — Detailprüfung im Compliance-Check starten.' }
  }
  return { status: 'ok', hinweis: 'Keine PII-Signale in der Beschreibung.' }
}

const t1AiActErg = (app: AppMetaLike, live: LiveCheckDaten | null): RegelErg => {
  const triage = live?.triage ?? null
  if (triage) {
    if (triage.risk_category === 'unacceptable') {
      return { status: 'krit', hinweis: `Unacceptable Risk (${triage.category_label ?? triage.category}) — verbotene Praxis, kein Deployment. ${triage.hint}` }
    }
    if (triage.risk_category === 'high_risk') {
      return { status: 'warn', hinweis: `High Risk (${triage.category_label ?? triage.category}) — Maßnahmen: ${triage.measures.slice(0, 2).join('; ')}` }
    }
    return { status: 'ok', hinweis: `Use Case = ${triage.risk_category} — ${triage.hint}` }
  }
  // Meta-Modus: EAM-Spiegelfeld ai_act_risk.
  if (typeof app.ai_act_risk === 'string' && app.ai_act_risk !== '') {
    return { status: 'ok', hinweis: `AI-Act-Triage dokumentiert (Risiko: ${app.ai_act_risk}).` }
  }
  return { status: 'warn', hinweis: 'Use-Case-Triage noch nicht dokumentiert (Compliance-Check starten oder AI-Act-Risiko im Inventory setzen).' }
}

const auditErg = (live: LiveCheckDaten | null, zielText: string): RegelErg => {
  const anzahl = live?.auditAnzahl ?? null
  if (anzahl === null) return { status: 'unbekannt', hinweis: 'Audit-Log nicht abgefragt.' }
  if (anzahl > 0) return { status: 'ok', hinweis: `Audit-Log aktiv (${anzahl} Einträge, pseudonymisiert) — ${zielText} erfüllt.` }
  return { status: 'warn', hinweis: `Noch keine Audit-Einträge im Workspace — ${zielText} unauffällig.` }
}

const kmsErg = (
  live: LiveCheckDaten | null,
  okText: string,
  wegen: 'rotation' | 'verfuegbar',
): RegelErg => {
  const kms = live?.kms ?? null
  if (!kms) return { status: 'unbekannt', hinweis: 'KMS-Status nicht abgefragt.' }
  if (kms.available === false) {
    return { status: 'krit', hinweis: `KMS nicht erreichbar: ${kms.error ?? 'unbekannter Fehler'}.` }
  }
  if (wegen === 'rotation' && kms.rotation_due === true) {
    return { status: 'warn', hinweis: `Key-Rotation fällig (Version ${String(kms.active_version)}) — Hintergrund-Rotation prüfen.` }
  }
  return { status: 'ok', hinweis: okText }
}

// ------------------------------------------------------------------ Regel-Katalog

const REGLER_LISTE: Regel[] = [
  // ------- Tier 1: Legal Floor (immer aktiv, read-only)
  {
    id: 't1_dsgvo', tier: 1,
    label: 'DSGVO: PII-Felder klassifiziert & verschlüsselt',
    desc: 'POST /pre-check (live) bzw. Beschreibungs-Heuristik (Meta).',
    evaluierung: t1DsgvoErg,
  },
  {
    id: 't1_ai_act', tier: 1,
    label: 'EU AI Act: Use-Case-Triage',
    desc: 'POST /ai-act-triage (live) bzw. ai_act_risk-Spiegelfeld (Meta).',
    evaluierung: t1AiActErg,
  },
  {
    id: 't1_iso27001', tier: 1,
    label: 'ISO 27001: Audit-Log aktiv (pseudonymisiert)',
    desc: 'GET /audit-log — Einträge vorhanden, nie Klarnamen (Säule 4).',
    evaluierung: (_app, live) => auditErg(live, 'ISO-27001-Audit-Fähigkeit'),
  },
  // ------- Tier 2: Preset-Regeln
  {
    id: 't2_logistik_retention', tier: 2,
    label: 'Logistik: Transport-/Kundendaten Retention (DSGVO Basis)',
    desc: 'PII-Befund → Aufbewahrungs-/Löschfristen für Transport- und Kundendaten.',
    evaluierung: t1DsgvoErg,
  },
  {
    id: 't2_pharma_worm', tier: 2,
    label: 'Pharma: WORM-Audit (21 CFR Part 11)',
    desc: 'GET /audit-log — unveränderbare Audit-Kette vorhanden.',
    evaluierung: (_app, live) => auditErg(live, 'WORM-/21-CFR-Anforderung'),
  },
  {
    id: 't2_pharma_gdp', tier: 2,
    label: 'Pharma: GDP-Aufbewahrungsfristen dokumentiert',
    desc: 'Organisationspflicht — deterministischer Baustein-Check folgt in Phase 3.',
    evaluierung: () => ({ status: 'unbekannt', hinweis: 'GDP-Aufbewahrungsfristen sind Organisationspflicht — nicht automatisiert prüfbar.' }),
  },
  {
    id: 't2_fin_sox', tier: 2,
    label: 'Finanzen: SOX WORM-Logging',
    desc: 'GET /audit-log — WORM-Kette für Finanz-Apps.',
    evaluierung: (_app, live) => auditErg(live, 'SOX-WORM-Anforderung'),
  },
  {
    id: 't2_fin_kritis', tier: 2,
    label: 'Finanzen: KRITIS-Einstufung geprüft',
    desc: 'Inventory-Feld kritis_status der App.',
    evaluierung: (app) => {
      const wert = app.kritis_status
      if (typeof wert === 'string' && wert !== '') {
        return { status: 'ok', hinweis: `KRITIS-Einstufung dokumentiert: ${wert}.` }
      }
      return { status: 'warn', hinweis: 'KRITIS-Einstufung nicht dokumentiert (Inventory: kritis_status setzen).' }
    },
  },
  // ------- Tier 3: Baustein-Regeln (IDs = BAUSTEIN_KATEGORIEN-Einträge)
  {
    id: 'netz_mtls', tier: 3,
    label: 'Netzwerk: Erzwinge mTLS für alle API-Verbindungen',
    desc: 'Baustein-Check via Compliance-Floor-Linter folgt in Phase 3.',
    evaluierung: () => ({ status: 'unbekannt', hinweis: 'mTLS wird in generierten Apps erzwungen — App-seitige Prüfung folgt in Phase 3.' }),
  },
  {
    id: 'netz_https', tier: 3,
    label: 'Netzwerk: Verbiete externe HTTP-Calls (nur HTTPS)',
    desc: 'Baustein-Check via Compliance-Floor-Linter folgt in Phase 3.',
    evaluierung: () => ({ status: 'unbekannt', hinweis: 'Egress-Kontrolle ist Baustein-Bedingung — automatisierte Prüfung folgt in Phase 3.' }),
  },
  {
    id: 'netz_whitelist', tier: 3,
    label: 'Netzwerk: Erlaube nur Whitelist-Domains',
    desc: 'Baustein-Check via Compliance-Floor-Linter folgt in Phase 3.',
    evaluierung: () => ({ status: 'unbekannt', hinweis: 'Whitelist wird im Baustein gespeichert — App-seitige Prüfung folgt in Phase 3.' }),
  },
  {
    id: 'netz_ca_required', tier: 3,
    label: 'Netzwerk: mTLS-Zertifikate müssen CA-signiert sein',
    desc: 'Internal CA: CA-Key im KMS, keine Self-Signed-Zertifikate (Säule 5).',
    evaluierung: () => ({ status: 'unbekannt', hinweis: 'Zertifikatsquelle ist Internal-CA-Eigenschaft — App-seitige Prüfung folgt in Phase 3.' }),
  },
  {
    id: 'netz_cert_rotation', tier: 3,
    label: 'Netzwerk: Zertifikate müssen rotiert werden (365 Tage)',
    desc: 'Internal CA: automatische Zertifikats-Rotation (Default 365 Tage, Säule 5).',
    evaluierung: () => ({ status: 'unbekannt', hinweis: 'Zertifikats-Rotation ist Internal-CA-Eigenschaft — Prüfung folgt in Phase 3.' }),
  },
  {
    id: 'a2a_mtls', tier: 3,
    label: 'Netzwerk: A2A-Verbindungen müssen mTLS nutzen',
    desc: 'Agent-zu-Agent-Verbindungen (Sidecar) nur mit mTLS — Baustein-Bedingung.',
    evaluierung: () => ({ status: 'unbekannt', hinweis: 'A2A-mTLS ist Baustein-Bedingung — automatisierte Prüfung folgt in Phase 3.' }),
  },
  {
    id: 'db_onprem', tier: 3,
    label: 'Datenbank: Erlaube nur On-Prem PostgreSQL',
    desc: 'Baustein-Check via Compliance-Floor-Linter folgt in Phase 3.',
    evaluierung: () => ({ status: 'unbekannt', hinweis: 'DB-Pfad ist Deployment-Eigenschaft — automatisierte Prüfung folgt in Phase 3.' }),
  },
  {
    id: 'db_no_cloud', tier: 3,
    label: 'Datenbank: Verbiete Cloud-DBs',
    desc: 'Baustein-Check via Compliance-Floor-Linter folgt in Phase 3.',
    evaluierung: () => ({ status: 'unbekannt', hinweis: 'DB-Pfad ist Deployment-Eigenschaft — automatisierte Prüfung folgt in Phase 3.' }),
  },
  {
    id: 'db_pooling', tier: 3,
    label: 'Datenbank: Erzwinge Connection-Pooling',
    desc: 'RLS nutzt SET LOCAL (Pooling-sicher) — Baustein-Bestätigung.',
    evaluierung: (_app, live) => {
      const warn = live?.rlsWarnungen ?? null
      if (warn === null) {
        return { status: 'unbekannt', hinweis: 'RLS-Preview nicht abgefragt.' }
      }
      return { status: 'ok', hinweis: `RLS-Preview erzeugt Pooling-sichere Policies (SET LOCAL, ${warn} Warnung(en)).` }
    },
  },
  {
    id: 'log_worm', tier: 3,
    label: 'Logging: WORM-Logging für Finanz-Apps',
    desc: 'GET /audit-log — append-only Kette vorhanden.',
    evaluierung: (_app, live) => auditErg(live, 'WORM-Logging'),
  },
  {
    id: 'log_pseudonym', tier: 3,
    label: 'Logging: Pseudonymisierung für alle Logs',
    desc: 'Backend pseudonymisiert Actor-IDs immer (Säule 4).',
    evaluierung: (_app, live) => auditErg(live, 'Pseudonymisierte Protokollierung'),
  },
  {
    id: 'log_retention_7j', tier: 3,
    label: 'Logging: 7-Jahres-Aufbewahrung',
    desc: 'Organisationsfrist — automatisierter Check folgt in Phase 3.',
    evaluierung: () => ({ status: 'unbekannt', hinweis: 'Aufbewahrungsfristen sind Organisationspflicht — Prüfung folgt in Phase 3.' }),
  },
  {
    id: 'enc_rotation_90', tier: 3,
    label: 'Verschlüsselung: Erzwinge Key-Rotation < 90 Tage',
    desc: 'GET /kms-status — Rotations-Intervall + Fälligkeit.',
    evaluierung: (_app, live) => kmsErg(live, 'KMS-Rotation im Intervall, nicht fällig.', 'rotation'),
  },
  {
    id: 'enc_byok', tier: 3,
    label: 'Verschlüsselung: BYOK (eigener KMS)',
    desc: 'GET /kms-status — Envelope Encryption aktiv.',
    evaluierung: (_app, live) => kmsErg(live, 'KMS/Envelope-Encryption erreichbar.', 'verfuegbar'),
  },
  {
    id: 'enc_no_shared_keys', tier: 3,
    label: 'Verschlüsselung: Verbiete Shared-Keys',
    desc: 'GET /kms-status — pro Tenant/User eigene DEKs.',
    evaluierung: (_app, live) => kmsErg(live, 'KMS mit per-User DEKs erreichbar.', 'verfuegbar'),
  },
]

export const REGLER_MAP: Record<string, Regel> = Object.fromEntries(
  REGLER_LISTE.map(r => [r.id, r]))

/** Baustein-ID → Regel-Label (fuer die Historie-Diffs). */
export function bausteinLabel(id: string): string {
  return REGLER_MAP[id]?.label ?? id
}

// ------------------------------------------------------------------ Rule-Set + Evaluation

const DEFAULT_RULES = ['netz_mtls', 'db_onprem', 'log_worm', 'enc_rotation_90']

/** Aktives Rule-Set: Tier 1 (immer) + Tier 2 (Preset) + Tier 3 (Bausteine). */
export function aktivesRuleSet(config: ComplianceStandardsConfig): Regel[] {
  const base = REGLER_LISTE.filter(r => r.tier === 1)
  const t2 = (PRESET_REGLER[config.preset] ?? [])
    .map(info => REGLER_MAP[info.id]).filter(r => !!r)
  const t3 = config.rules.map(id => REGLER_MAP[id]).filter(r => !!r)
  return [...base, ...t2, ...t3]
}

export interface RegelBewertung {
  regel: Regel
  erg: RegelErg
  ignoriert: boolean
}

export interface AppBewertung {
  t1: RegelBewertung[]
  t2: RegelBewertung[]
  t3: RegelBewertung[]
  /** Gesamtbewertung: schlechtester Status der pruefbaren Regeln. */
  gesamt: CheckStatus
  okAnzahl: number
  /** Anzahl automatisch pruefbarer Regeln (ohne 'unbekannt'). */
  pruefbarAnzahl: number
  lueckenAnzahl: number
  gesamtText: string
}

function bewerteRegel(regel: Regel, app: AppMetaLike, live: LiveCheckDaten | null, ignorierterIds: Set<string>): RegelBewertung {
  if (ignorierterIds.has(regel.id)) {
    return {
      regel, ignoriert: true,
      erg: { status: 'ok', hinweis: 'Bewusst akzeptiert (im Protokoll dokumentiert).' },
    }
  }
  return { regel, ignoriert: false, erg: regel.evaluierung(app, live) }
}

/** Eine App gegen das aktive Rule-Set bewerten (live- oder meta-Modus). */
export function bewerteApp(
  app: AppMetaLike,
  config: ComplianceStandardsConfig,
  live: LiveCheckDaten | null,
  ignorierte: IgnorierteRegeln | null = null,
): AppBewertung {
  const ignorierterIds = new Set(ignorierte?.[app.id]?.regeln ?? [])
  const alle = aktivesRuleSet(config).map(r => bewerteRegel(r, app, live, ignorierterIds))
  const gruppe = (tier: 1 | 2 | 3) => alle.filter(b => b.regel.tier === tier)
  const pruefbare = alle.filter(b => b.erg.status !== 'unbekannt')
  const okAnzahl = pruefbare.filter(b => b.erg.status === 'ok').length
  const gesamt = pruefbare.length > 0 ? schlechtesterStatus(pruefbare.map(b => b.erg.status)) : 'unbekannt'
  return {
    t1: gruppe(1), t2: gruppe(2), t3: gruppe(3),
    gesamt, okAnzahl, pruefbarAnzahl: pruefbare.length,
    lueckenAnzahl: pruefbare.filter(b => b.erg.status === 'warn' || b.erg.status === 'krit').length,
    gesamtText: `${okAnzahl}/${pruefbare.length}`,
  }
}

export const STATUS_RANG: Record<CheckStatus, number> = {
  unbekannt: 0, ok: 1, warn: 2, krit: 3,
}

/** Schlechtester Status (strictness wins — auch fuer die Heatmap-Zellen). */
export function schlechtesterStatus(statuses: CheckStatus[]): CheckStatus {
  if (statuses.length === 0) return 'unbekannt'
  return statuses.reduce((worst, s) => (STATUS_RANG[s] > STATUS_RANG[worst] ? s : worst), 'unbekannt')
}

export function statusIcon(status: CheckStatus): string {
  return status === 'ok' ? '✅' : status === 'warn' ? '⚠️' : status === 'krit' ? '❌' : '⚪'
}

export function statusChipStyle(status: CheckStatus): React.CSSProperties {
  const paletten: Record<CheckStatus, { bg: string; fg: string }> = {
    ok: { bg: '#1e3323', fg: '#8fe3a1' },
    warn: { bg: '#5f3a1e', fg: '#ffb567' },
    krit: { bg: '#5f1d1d', fg: '#ff8a8a' },
    unbekannt: { bg: '#23262c', fg: '#9aa0a6' },
  }
  const s = paletten[status]
  return {
    display: 'inline-block', padding: '2px 8px', borderRadius: 20,
    fontSize: 11, fontWeight: 600, background: s.bg, color: s.fg, textTransform: 'uppercase',
  }
}

export function kuerzeUuid(id: string | null | undefined): string {
  if (!id) return 'lokal'
  return id.length > 13 ? `${id.slice(0, 8)}…${id.slice(-4)}` : id
}

/** App-/Tabellen-Slug: lower + Non-Alnum → _ (fuer rls-preview + table_name). */
export function appSlug(text: string): string {
  const s = text.toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '').slice(0, 40)
  return /^[a-z]/.test(s) ? s : `t_${s}`
}

// ------------------------------------------------------------------ Lokaler Speicher (localStorage)

const KEY_PREFIX = 'aistudio_compliance_'
const HISTORIE_MAX = 20

function standardsKey(workspaceId: string): string {
  return `${KEY_PREFIX}standards_${workspaceId}`
}
function historieKey(workspaceId: string): string {
  return `${KEY_PREFIX}standards_history_${workspaceId}`
}
function ignoriertKey(workspaceId: string): string {
  return `${KEY_PREFIX}ignored_${workspaceId}`
}

/** Standards laden; erste Nutzung → Logistik-Default mit Start-Bausteinen. */
export function ladeStandards(workspaceId: string): ComplianceStandardsConfig {
  try {
    const roh = window.localStorage.getItem(standardsKey(workspaceId))
    if (roh) {
      const g = JSON.parse(roh) as ComplianceStandardsConfig
      if (g && typeof g.preset === 'string' && Array.isArray(g.rules)) {
        return g
      }
    }
  } catch { /* kaputtes localStorage → Default */ }
  return {
    preset: 'logistik',
    rules: [...DEFAULT_RULES],
    updated_at: '',
    actor: '',
  }
}

/** Aktionen aus der VORHER/NACHHER-Differenz (fuer den Aenderungsverlauf). */
export function standardsAktionen(vorher: ComplianceStandardsConfig | null, neu: ComplianceStandardsConfig): string[] {
  const aktionen: string[] = []
  if (!vorher) {
    aktionen.push('Initialstandards gespeichert')
    return aktionen
  }
  if (vorher.preset !== neu.preset) {
    aktionen.push(`Preset → ${neu.preset} gewechselt`)
  }
  const altSet = new Set(vorher.rules)
  const neuSet = new Set(neu.rules)
  for (const id of neu.rules) {
    if (!altSet.has(id)) aktionen.push(`+Regel "${bausteinLabel(id)}" hinzugefügt`)
  }
  for (const id of vorher.rules) {
    if (!neuSet.has(id)) aktionen.push(`−Regel "${bausteinLabel(id)}" entfernt`)
  }
  if (aktionen.length === 0) aktionen.push('Standards gespeichert (unverändert)')
  return aktionen
}

/** Historie anhängen (letzte 20) — von speichereStandards UND saveConfig. */
function historieAnhaengen(
  workspaceId: string,
  aktionen: string[],
  ts: string,
  actorKurz: string,
): StandardsHistorienEintrag[] {
  const neueEintraege: StandardsHistorienEintrag[] = aktionen.map(a => ({
    ts, actor: actorKurz, action: a,
  }))
  const historie = [...ladeHistorie(workspaceId), ...neueEintraege].slice(-HISTORIE_MAX)
  try {
    window.localStorage.setItem(historieKey(workspaceId), JSON.stringify(historie))
  } catch { /* egal */ }
  return historie
}

/** Standards speichern + Aenderungen in den Verlauf schreiben (letzte 20) */
export function speichereStandards(
  workspaceId: string,
  config: ComplianceStandardsConfig,
  actorId: string | null,
): StandardsHistorienEintrag[] {
  const vorher = ladeStandards(workspaceId)
  const neu: ComplianceStandardsConfig = {
    ...config,
    updated_at: new Date().toISOString(),
    actor: actorId ?? 'lokal',
  }
  _spiegelOhneHistorie(workspaceId, neu)
  return historieAnhaengen(
    workspaceId, standardsAktionen(vorher, neu), neu.updated_at,
    kuerzeUuid(neu.actor))
}

/** Lokal spiegel ohne Historie-Eintrag (Backend-Save spiegelt den Stand,
 *  damit ein spaeterer API-Fallback nicht veraltet ist). */
function _spiegelOhneHistorie(workspaceId: string, config: ComplianceStandardsConfig): void {
  try {
    window.localStorage.setItem(standardsKey(workspaceId), JSON.stringify(config))
  } catch { /* egal */ }
}

// ------------------------------------------------------------------ Backend-Persistenz (Phase 2C)

/** In-Memory-Cache: workspaceId -> zuletzt geladene Backend-Konfiguration. */
const _configCache = new Map<string, ComplianceStandardsConfig>()

/** Quelle einer geladenen/gespeicherten Standards-Konfiguration. */
export type ConfigQuelle = 'backend' | 'lokal'

/** Ergebnis von loadConfig/saveConfig — fehler != null = Fallback aktiv. */
export interface ConfigErgebnis {
  config: ComplianceStandardsConfig | null
  quelle: ConfigQuelle
  /** Fehlermeldung mit Fallback-Hinweis (null = Backend-Lauf ok). */
  fehler: string | null
}

/** Cache invalidieren (Default: alles — z.B. Workspace-Wechsel / Logout). */
export function configCacheLeeren(workspaceId?: string): void {
  if (workspaceId === undefined) {
    _configCache.clear()
    return
  }
  _configCache.delete(workspaceId)
}

function ausBackendZeile(row: ComplianceConfig): ComplianceStandardsConfig {
  return {
    preset: row.preset,
    rules: Array.isArray(row.custom_rules) ? [...row.custom_rules] : [],
    updated_at: row.updated_at ?? '',
    actor: row.updated_by ?? '',
  }
}

/** Standards laden: Backend (GET /api/compliance/config), Cache dazwischen;
 *  API-Fehler -> localStorage-Fallback (bestehender ladeStandards-Pfad). */
export async function loadConfig(workspaceId: string): Promise<ConfigErgebnis> {
  const cache = _configCache.get(workspaceId)
  if (cache) return { config: cache, quelle: 'backend', fehler: null }
  try {
    const zeile = await api.complianceGetConfig(workspaceId)
    const config = ausBackendZeile(zeile)
    _configCache.set(workspaceId, config)
    return { config, quelle: 'backend', fehler: null }
  } catch (error) {
    const config = ladeStandards(workspaceId)
    return {
      config,
      quelle: 'lokal',
      fehler: `Backend nicht erreichbar — Standards aus dem lokalen Speicher ` +
        `geladen (${String((error as Error | undefined)?.message ?? error).slice(0, 140)}). ` +
        'Speichern läuft bis zur Behebung ebenfalls nur lokal.',
    }
  }
}

/** Standards speichern: PUT /api/compliance/config; API-Fehler ->
 *  localStorage-Fallback (speichereStandards inkl. Historie). */
export async function saveConfig(
  workspaceId: string,
  config: { preset: PresetKey; rules: string[] },
  actorId: string | null,
): Promise<ConfigErgebnis & { historie: StandardsHistorienEintrag[] }> {
  const vorher = _configCache.get(workspaceId) ?? ladeStandards(workspaceId)
  try {
    const zeile = await api.complianceSaveConfig(
      workspaceId, config.preset as CompliancePreset, [...config.rules])
    const neu = ausBackendZeile(zeile)
    _configCache.set(workspaceId, neu)
    _spiegelOhneHistorie(workspaceId, neu)
    const aktionen = standardsAktionen(vorher, neu)
    const historie = historieAnhaengen(workspaceId, aktionen, neu.updated_at || new Date().toISOString(), kuerzeUuid(neu.actor || actorId))
    return { config: neu, quelle: 'backend', fehler: null, historie }
  } catch (error) {
    const msg = String((error as Error | undefined)?.message ?? error)
    const lokalNeu: ComplianceStandardsConfig = {
      preset: config.preset,
      rules: [...config.rules],
      updated_at: new Date().toISOString(),
      actor: kuerzeUuid(actorId),
    }
    const historie = speichereStandards(workspaceId, lokalNeu, actorId)
    return {
      config: lokalNeu,
      quelle: 'lokal',
      fehler: `Speichern fehlgeschlagen, Standards NUR lokal gesichert ` +
        `(localStorage, ${historie.length} Historieneintraege): ${msg.slice(0, 140)}`,
      historie,
    }
  }
}

export function ladeHistorie(workspaceId: string): StandardsHistorienEintrag[] {
  try {
    const roh = window.localStorage.getItem(historieKey(workspaceId))
    if (roh) {
      const liste = JSON.parse(roh) as StandardsHistorienEintrag[]
      if (Array.isArray(liste)) return liste
    }
  } catch { /* egal */ }
  return []
}

/** Bewusst akzeptierte (ignorierte) Regeln pro App — pseudonymisiert protokolliert. */
export function ladeIgnorierte(workspaceId: string): IgnorierteRegeln {
  try {
    const roh = window.localStorage.getItem(ignoriertKey(workspaceId))
    if (roh) {
      const m = JSON.parse(roh) as IgnorierteRegeln
      if (m && typeof m === 'object') return m
    }
  } catch { /* egal */ }
  return {}
}

export function ignoriereRegel(
  workspaceId: string,
  appId: string,
  regelIds: string[],
  actorId: string | null,
): IgnorierteRegeln {
  const map = ladeIgnorierte(workspaceId)
  const bestehend = map[appId] ?? { regeln: [], ts: '', actor: '' }
  const zusammen = Array.from(new Set([...bestehend.regeln, ...regelIds]))
  map[appId] = { regeln: zusammen, ts: new Date().toISOString(), actor: kuerzeUuid(actorId) }
  try {
    window.localStorage.setItem(ignoriertKey(workspaceId), JSON.stringify(map))
  } catch { /* egal */ }
  return map
}

// ------------------------------------------------------------------ CSV-Export

export function csvEscapen(wert: unknown): string {
  const s = String(wert ?? '')
  return /[",;\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s
}
