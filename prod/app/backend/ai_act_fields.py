# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""EU AI Act Compliance — Feld-Registry + Validierung (LeanIX-QA-Parität).

Katalog der AI-Act-Felder pro Application/Fact-Sheet, analysiert über die
LeanIX GraphQL API (Task t_b61098f8). Die Felder leben in
`architecture_nodes.properties` (JSONB); die 5 Kern-Enum-Felder werden
zusätzlich in eigene Spalten gespiegelt (Migration 0011), damit Sie
filterbar/sortierbar sind (Filter /api/eam/inventory?ai_act_risk=…, Facette
by_ai_act_risk, Dashboard "EU AI Act & GRC").

Struktur: Gruppen je Abschnitt (Kern/Conformity/Dokumentation/Post-Market/
Annex III/Art 5/Art 6/Art 50/AI Usage/DSGVO), je Feld Key, Label, Typ
('enum' | 'text' | 'bool' | 'date'), allowed values (bei Enum), Spiegel-Spalte
(bei Kern-Feldern) und Gruppe. Der Frontend-Editor rendert daraus datengetrieben.

Hinweise:
- Feld-Keys sind LeanIX-Kanon mit zwei bewussten Tippfehler-Erhaltungen aus
  der QA-Analyse: `lxEuActPathAProductType` (fehlendes 'Ai') und `gdpNotes`
  (statt gdprNotes) — 1:1 übernommen, damit LeanIX-Imports kompatibel bleiben.
- Alle Enums sind offene Listen ('unclear' bei Bedarf als Wert möglich).
"""

from __future__ import annotations

from typing import Any

# ---------------------------------------------------------------------------
# Enum-Wertekataloge (LeanIX-Parität)
# ---------------------------------------------------------------------------

RISIKO_WERTE = ["high-risk", "limited-risk", "minimal-risk", "prohibited"]
STATUS_WERTE = ["not-started", "in-progress", "completed", "not-applicable"]
FRIA_STATUS_WERTE = ["not-started", "in-progress", "completed"]
SCOPE_WERTE = ["in-scope", "out-of-scope", "unclear"]
FRIA_REQUIRED_WERTE = ["required", "not-required", "unclear"]
JA_NEIN_WERTE = ["yes", "no", "unclear"]
JA_NEIN_STRENG = ["yes", "no"]
ANWENDBAR_WERTE = ["applicable", "not-applicable"]
AI_USAGE_WERTE = ["none", "inference", "training", "fine-tuning", "hosting"]
AI_TYPE_WERTE = ["none", "generative", "discriminative", "reinforcement", "hybrid"]

ANNEXIII_KATEGORIEN = [
    ("AnnexIIIEducation", "Bildung"),
    ("AnnexIIIEmployment", "Besch\u00e4ftigung"),
    ("AnnexIIIEssentialServices", "Wesentliche Dienstleistungen"),
    ("AnnexIIIBiometrics", "Biometrie"),
    ("AnnexIIICriticalInfrastructure", "Kritische Infrastruktur"),
    ("AnnexIIIJusticeDemocracy", "Justiz/Demokratie"),
    ("AnnexIIILawEnforcement", "Strafverfolgung"),
    ("AnnexIIIMigrationBorder", "Migration/Grenzen"),
    ("AnnexIIIHealth", "Gesundheit"),
    ("AnnexIIITransport", "Transport"),
]

ART5_VORBOTE = [
    ("Art5SocialScoring", "Social Scoring"),
    ("Art5RealtimeBiometricId", "Echtzeit-Biometrische Identifikation"),
    ("Art5RealtimeRbiPriorAuthorisation", "Vorab-Autorisierung erforderlich"),
    ("Art5RealtimeRbiExceptionInvoked", "Ausnahme invoked (RBI)"),
    ("Art5BiometricCategorisation", "Biometrische Kategorisierung"),
    ("Art5BiometricCategorisationExceptionInvoked", "Ausnahme invoked (Biometr. Kat.)"),
    ("Art5FacialRecognitionScraping", "Facial Recognition Scraping"),
    ("Art5EmotionInferenceWork", "Emotions-Inferenz am Arbeitsplatz"),
    ("Art5EmotionInferenceExceptionInvoked", "Ausnahme invoked (Emotion)"),
    ("Art5SubliminalTechniques", "Subliminale Techniken"),
    ("Art5VulnerabilityExploitation", "Ausnutzung von Vulnerabilit\u00e4ten"),
    ("Art5NonConsensualIntimateContent", "Non-consensual intimate content"),
    ("Art5AiGeneratedCsam", "KI-generiertes CSAM"),
    ("Art5CriminalRiskProfiling", "Kriminelles Risiko-Profiling"),
]

ART6_KATEGORIEN = [
    ("Art6ProfilingPersons", "Profiling von Personen"),
    ("Art6DetectsPatterns", "Musterkennung"),
    ("Art6ProceduralTask", "Verfahrensaufgabe"),
    ("Art6PreparatoryTask", "Vorbereitungsaufgabe"),
    ("Art6ImprovesHumanActivity", "Verbessert menschliche Aktivit\u00e4t"),
    ("Art6CriminalRiskProfiling", "Kriminelles Risiko-Profiling"),
]

ART50_PFLICHTEN = [
    ("Art50DeepfakeContent", "Deepfake-Inhalte"),
    ("Art50SyntheticContent", "Synthetische Inhalte"),
    ("Art50EmotionRecognition", "Emotionserkennung"),
    ("Art50BiometricCategorisation", "Biometrische Kategorisierung"),
    ("Art50DirectInteraction", "Direkte Interaktion"),
]

DOC_STATUS_FELDER = [
    ("QualityMgmtDocStatus", "Qualit\u00e4tsmanagement-Dokumentation"),
    ("RiskMgmtDocStatus", "Risikomanagement-Dokumentation"),
    ("TechnicalDocStatus", "Technische Dokumentation"),
    ("InstructionsDocStatus", "Gebrauchsanweisung"),
    ("DataGovernanceStatus", "Data Governance"),
    ("HumanOversightDesignStatus", "Human Oversight Design"),
    ("AccuracyRobustnessCyberStatus", "Genauigkeit/Robustheit/Cybersecurity"),
    ("TransparencyStatus", "Transparenz"),
    ("PostMarketMonitoringStatus", "Post-Market Monitoring"),
    ("AutomaticLoggingStatus", "Automatische Protokollierung"),
    ("WorkforceNotificationStatus", "Workforce-Benachrichtigung"),
]


def _feld(key: str, label: str, typ: str, werte: list[str] | None = None,
          gruppe: str = "sonstiges", spalten_hinweis: str | None = None) -> dict:
    return {
        "key": key, "label": label, "typ": typ, "werte": werte or [],
        "gruppe": gruppe, "spalte": spalten_hinweis,
    }


# ---------------------------------------------------------------------------
# Feld-Gruppen (Reihenfolge = Anzeige-Reihenfolge im Frontend)
# ---------------------------------------------------------------------------

FELD_GRUPPEN: list[dict] = [
    {
        "id": "kern",
        "titel": "EU AI Act \u2014 Kern-Klassifizierung",
        "icon": "\U0001f6e1\ufe0f",
        "beschreibung": "Risiko-Klasse, Scope, FRIA \u2014 die zentralen Compliance-Felder.",
    },
    {
        "id": "conformity",
        "titel": "Conformity Assessment",
        "icon": "\u2705",
        "beschreibung": "Konformit\u00e4tsbewertung, CE-Kennzeichnung, Konformit\u00e4tserkl\u00e4rung, Path A.",
    },
    {
        "id": "dokumentation",
        "titel": "Dokumentations-Status",
        "icon": "\U0001f4c4",
        "beschreibung": "Qualit\u00e4ts-/Risikomanagement, technische Doku, Data Governance, Oversight.",
    },
    {
        "id": "post_market",
        "titel": "Post-Market Monitoring & Logging",
        "icon": "\U0001f4dd",
        "beschreibung": "\u00dcberwachung nach Inverkehrbringen, Protokollierung, Log-Retention.",
    },
    {
        "id": "annexiii",
        "titel": "Annex III \u2014 High-Risk-Kategorien",
        "icon": "\U0001f9f1",
        "beschreibung": "F\u00e4llt das System unter eine Annex-III-Kategorie?",
    },
    {
        "id": "art5",
        "titel": "Art. 5 \u2014 Verbotene KI-Praktiken",
        "icon": "\U0001f6ab",
        "beschreibung": "Unzul\u00e4ssige Praktiken (yes = potenziell verbotene Verwendung).",
    },
    {
        "id": "art6",
        "titel": "Art. 6 \u2014 High-Risk-Kriterien",
        "icon": "\u26a0\ufe0f",
        "beschreibung": "Kriterien, die ein System zum High-Risk-System machen.",
    },
    {
        "id": "art50",
        "titel": "Art. 50 \u2014 Transparenz-Pflichten",
        "icon": "\U0001f441\ufe0f",
        "beschreibung": "Deepfakes, synthetische Inhalte, Emotionserkennung, Bot-Kennzeichnung.",
    },
    {
        "id": "ai_usage",
        "titel": "AI Usage",
        "icon": "\U0001f916",
        "beschreibung": "Nutzungsart, Risiko, Typ und Potenzial der KI im System.",
    },
    {
        "id": "dsgvo",
        "titel": "DSGVO / Compliance-Zusatz",
        "icon": "\U0001f512",
        "beschreibung": "Verarbeitung personenbezogener Daten, DSFA, TOMs, Rechtsgrundlagen, RTO/RPO.",
    },
]


def _baue_felder() -> list[dict]:
    felder: list[dict] = []
    g = "kern"
    felder += [
        _feld("lxEuAiActRisk", "AI-Act-Risikoklasse", "enum", RISIKO_WERTE, g, "ai_act_risk"),
        _feld("lxEuAiActStatus", "AI-Act-Status", "enum", STATUS_WERTE, g, "ai_act_status"),
        _feld("lxEuAiActInScope", "Im AI-Act-Scope", "enum", SCOPE_WERTE, g, "ai_act_in_scope"),
        _feld("lxEuAiActFriaRequired", "FRIA erforderlich", "enum", FRIA_REQUIRED_WERTE, g, "ai_act_fria_required"),
        _feld("lxEuAiActFriaStatus", "FRIA-Status", "enum", FRIA_STATUS_WERTE, g, "ai_act_fria_status"),
        _feld("lxEuAiActFriaCompletionDate", "FRIA-Abschlussdatum", "date", None, g),
    ]

    g = "conformity"
    felder += [
        _feld("lxEuAiActConformityAssessmentStatus", "Konformit\u00e4tsbewertung-Status", "enum", STATUS_WERTE, g),
        _feld("lxEuAiActConformityAssessmentType", "Konformit\u00e4tsbewertung-Typ", "text", None, g),
        _feld("lxEuAiActCeMarkingStatus", "CE-Kennzeichnung-Status", "text", None, g),
        _feld("lxEuAiActConformityCompletionDate", "Konformit\u00e4t-Abschlussdatum", "date", None, g),
        _feld("lxEuAiActConformityExpiryDate", "Konformit\u00e4t-Ablaufdatum", "date", None, g),
        _feld("lxEuAiActDeclarationOfConformityStatus", "Konformit\u00e4tserkl\u00e4rung-Status", "enum", STATUS_WERTE, g),
        _feld("lxEuAiActPathAApplicable", "Path A anwendbar", "enum", JA_NEIN_WERTE, g),
        _feld("lxEuAiActPathASolelyNonSafety", "Path A nur Non-Safety", "enum", JA_NEIN_WERTE, g),
        _feld("lxEuActPathAProductType", "Path A Produkttyp", "text", None, g),
        _feld("lxEuAiActPathASafetyComponent", "Path A Safety Component", "enum", JA_NEIN_WERTE, g),
        _feld("lxEuAiActPathAThirdPartyConformity", "Path A Third Party", "enum", JA_NEIN_WERTE, g),
    ]

    g = "dokumentation"
    felder += [_feld(f"lxEuAiAct{k}", label, "enum", STATUS_WERTE, g)
               for k, label in DOC_STATUS_FELDER]

    g = "post_market"
    felder += [
        _feld("lxEuAiActLogRetentionDuration", "Log-Aufbewahrungsfrist", "text", None, g),
        _feld("lxEuAiActLogRetentionVerification", "Log-Retention-Verifizierung", "text", None, g),
    ]

    g = "annexiii"
    felder += [_feld(f"lxEuAiAct{k}", label, "enum", ANWENDBAR_WERTE, g)
               for k, label in ANNEXIII_KATEGORIEN]

    g = "art5"
    felder += [_feld(f"lxEuAiAct{k}", label, "enum", JA_NEIN_WERTE, g)
               for k, label in ART5_VORBOTE]

    g = "art6"
    felder += [_feld(f"lxEuAiAct{k}", label, "enum", JA_NEIN_STRENG, g)
               for k, label in ART6_KATEGORIEN]

    g = "art50"
    felder += [_feld(f"lxEuAiAct{k}", label, "enum", JA_NEIN_STRENG, g)
               for k, label in ART50_PFLICHTEN]

    g = "ai_usage"
    felder += [
        _feld("lxAiUsage", "KI-Nutzung", "enum", AI_USAGE_WERTE, g),
        _feld("lxAiRisk", "KI-Risiko", "enum", ["none", "low", "medium", "high"], g),
        _feld("lxAiType", "KI-Typ", "enum", AI_TYPE_WERTE, g),
        _feld("lxAiTaxonomyDescription", "KI-Taxonomie-Beschreibung", "text", None, g),
        _feld("lxAiPotential", "KI-Potenzial", "text", None, g),
    ]

    g = "dsgvo"
    felder += [
        _feld("personalDataProcessing", "Personenbezogene Datenverarbeitung", "enum", JA_NEIN_WERTE, g),
        _feld("PurposeOfDataProcessing", "Verarbeitungszweck", "text", None, g),
        _feld("LegalBasisForDataProcessing", "Rechtsgrundlage", "text", None, g),
        _feld("OtherLegalBasis", "Sonstige Rechtsgrundlage", "text", None, g),
        _feld("BalancingOfInterests", "Interessenabw\u00e4gung", "text", None, g),
        _feld("DataProtectionImpactAssessment", "Datenschutz-Folgenabsch\u00e4tzung (DSFA)", "text", None, g),
        _feld("DataProtectionImpactAssessmentRequired", "DSFA erforderlich", "enum", JA_NEIN_WERTE, g),
        _feld("technicalAndOrganisationalMeasures", "TOMs", "text", None, g),
        _feld("technicalAndOrganisationalMeasuresDescription", "TOMs-Beschreibung", "text", None, g),
        _feld("dataRetentionAndDeletion", "Aufbewahrungs-/L\u00f6schfristen", "text", None, g),
        _feld("differentDataRecipients", "Datenempf\u00e4nger", "text", None, g),
        _feld("differentDataRecipientsInThePast", "Fr\u00fchere Datenempf\u00e4nger", "text", None, g),
        _feld("differentDataRecipientsInTheFuture", "Zuk\u00fcnftige Datenempf\u00e4nger", "text", None, g),
        _feld("PurposeOfTransfer", "\u00dcbermittlungszweck", "text", None, g),
        _feld("InternalAccess", "Interner Zugriff", "text", None, g),
        _feld("recoveryTimeObjective", "RTO (Recovery Time Objective)", "text", None, g),
        _feld("recoveryPointObjective", "RPO (Recovery Point Objective)", "text", None, g),
        _feld("gdpNotes", "DSGVO-Notizen", "text", None, g),
    ]
    return felder


FELDER: list[dict] = _baue_felder()
FELDER_NACH_KEY: dict[str, dict] = {f["key"]: f for f in FELDER}

# Kern-Felder, die in eigene Spalten gespiegelt werden (Migration 0011):
# properties bleibt Single Source of Truth; Spalten sind Ableitungen für
# Filter/Facetten/Dashboard ohne JSONB-Scan.
SPIEGEL_SPALTEN: dict[str, str] = {
    f["key"]: f["spalte"] for f in FELDER if f.get("spalte")
}


def validiere_ai_act_properties(props: dict, *, vorhanden: dict | None = None) -> list[str]:
    """Validiert AI-Act-Keys in einem properties-Dict.

    `props` ist der NEUE (komplette) properties-Stand; `vorhanden` der
    bisherige Stand (für Merge-Semantik — nur geänderte Keys zählen).
    Returns: Liste von Fehlermeldungen (leer = ok).
    """
    fehler: list[str] = []
    alt = vorhanden or {}
    for key, wert in props.items():
        meta = FELDER_NACH_KEY.get(key)
        if meta is None:
            continue
        if wert is None or wert == "":
            continue  # leeren allowed (Feld zurücksetzen)
        if wert == alt.get(key):
            continue  # unverändert → nicht erneut anmeckern
        if meta["typ"] == "enum":
            if wert not in meta["werte"]:
                fehler.append(
                    f"{key}: ungültiger Wert {wert!r} — erlaubt: {', '.join(meta['werte'])}")
        elif meta["typ"] == "date":
            # Lockere Datum-Prüfung: YYYY[-MM[-DD]]
            if not isinstance(wert, str) or not _ist_datum(wert):
                fehler.append(f"{key}: ungültiges Datum {wert!r} — erwartet ISO (YYYY-MM-DD)")
        elif meta["typ"] == "bool":
            if not isinstance(wert, bool):
                fehler.append(f"{key}: erwartet true/false, bekommen {wert!r}")
    return fehler


def _ist_datum(wert: str) -> bool:
    teile = wert.split("-")
    if len(teile) not in (1, 2, 3):
        return False
    try:
        jahr = int(teile[0])
        monat = int(teile[1]) if len(teile) > 1 else 1
        tag = int(teile[2]) if len(teile) > 2 else 1
    except ValueError:
        return False
    if not 1 <= jahr <= 9999 or not 1 <= monat <= 12 or not 1 <= tag <= 31:
        return False
    return True


def ai_act_spiegel_updates(props: dict) -> dict[str, str | None]:
    """Extrahiert die Spiegel-Spalten-Werte aus properties (JSONB → Spalten).

    Returns: {spaltenname: wert|None} — nur Keys, die in properties vorkommen
    oder deren Wert None/'' ist (Zurücksetzen).
    """
    updates: dict[str, str | None] = {}
    for key, spalte in SPIEGEL_SPALTEN.items():
        if key in props:
            wert = props[key]
            updates[spalte] = str(wert) if wert not in (None, "") else None
    return updates
