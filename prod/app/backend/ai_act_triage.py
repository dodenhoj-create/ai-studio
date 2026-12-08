# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""EU AI Act Triage Wizard (Phase 2B, 'Secure by Design' v1.1).

Konzept: C:/Data/privat/AI/projekte/AI-Studio/konzept/v009/
secure_by_design_konzept.md, Abschnitt 3 'EU AI Act Triage' (v1.1) +
Saeule 3/5. Die Triage fragt den USE CASE der App ab, nicht nur die
technischen Features: Eine App, die Lebenslaeufe filtert oder
Kreditwuerdigkeit prueft, ist laut EU AI Act Annex III ein High-Risk
AI System — selbst wenn die App selbst gar keine KI nutzt, sondern nur
eine durch KI generierte Entscheidungstabelle.

Kategorien (konzept v1.1): hr_bewertung, finanzen, gesundheit,
biometrie, infrastruktur, sonstiges.

Risiko-Stufen: unacceptable (Art. 5, verboten), high_risk (Annex III),
limited_risk (Art. 50 - Transparenz), minimal_risk.

Heuristik-Basis: Schluesselwort-Matching (DE + EN) mit Wortgrenze,
Umlaut-Normalisierung (beide Varianten, wie compliance.py) und
tolerierten Endungen. Die verbindliche Klassifikation bleibt beim
Compliance Officer — dieses Modul liefert die Vor-Triage + Massnahmen.

ASCII-only Modul (Projekt-Konvention).
"""
from __future__ import annotations

import re

# ---------------------------------------------------------------------------
# Risiko-Stufen (Public API Konstanten)
# ---------------------------------------------------------------------------

RISK_UNACCEPTABLE = "unacceptable"   # Art. 5 verboten
RISK_HIGH = "high_risk"              # Annex III
RISK_LIMITED = "limited_risk"        # Art. 50 Transparenzpflichten
RISK_MINIMAL = "minimal_risk"        # freiwilliger Code of Conduct

# Kategorie-Slugs (konzept v1.1 Triage-Stufe 1).
KAT_HR = "hr_bewertung"
KAT_FINANZEN = "finanzen"
KAT_GESUNDHEIT = "gesundheit"
KAT_BIOMETRIE = "biometrie"
KAT_INFRASTRUKTUR = "infrastruktur"
KAT_STRAFRECHT = "strafrecht"
KAT_SONSTIGES = "sonstiges"

_KATEGORIE_LABEL = {
    KAT_HR: "HR/Bewertung",
    KAT_FINANZEN: "Finanzen (Kredit/Versicherung)",
    KAT_GESUNDHEIT: "Gesundheit",
    KAT_BIOMETRIE: "Biometrie",
    KAT_INFRASTRUKTUR: "Kritische Infrastruktur",
    KAT_STRAFRECHT: "Strafrechtliche Risikobewertung",
    KAT_SONSTIGES: "Sonstiges",
}

_KATEGORIE_ANNEX = {
    KAT_HR: "EU AI Act Annex III 4 (a/b)",
    KAT_FINANZEN: "EU AI Act Annex III 5 (b/c)",
    KAT_GESUNDHEIT: "EU AI Act Annex III 5 (a)",
    KAT_BIOMETRIE: "EU AI Act Art. 14 / Annex III 6",
    KAT_INFRASTRUKTUR: "EU AI Act Annex III 2",
    KAT_STRAFRECHT: "EU AI Act Annex III 6 (a)",
    KAT_SONSTIGES: "nicht in Annex III gelistet",
}

# Feste Pruef-Reihenfolge (Determinismus): die Kategorie 'am naechsten an
# Art. 5' gewinnt als Primarkategorie, alle Treffer bleiben geloggt.
_KATEGORIE_REIHE = (KAT_BIOMETRIE, KAT_GESUNDHEIT, KAT_HR, KAT_FINANZEN,
                    KAT_STRAFRECHT, KAT_INFRASTRUKTUR)

# ---------------------------------------------------------------------------
# Massnahmen (Triage-Stufe 3) — je Risiko-Stufe, mit Artikel-Referenz.
# ---------------------------------------------------------------------------

_MASSNAHMEN = {
    RISK_UNACCEPTABLE: [
        "Verbotene KI-Praxis EINSTELLEN (Art. 4/5 EU AI Act) - Deployment blockiert",
        "Nur pruefen, ob eine enge Art.-5-Ausnahme (z.B. hoheitliche Pflicht) "
        "wirklich zutrifft - Default: nein",
        "Einstellung im Audit-Log dokumentieren (Saeule 4)",
    ],
    RISK_HIGH: [
        "Risikomanagement-System etablieren (Art. 9)",
        "Datensicherheit-Tech-Controls sicherstellen (Art. 10)",
        "Technische Dokumentation erstellen und aktuell halten (Art. 11)",
        "Automatische Aufzeichnungen/Event-Logs aktivieren (Art. 12)",
        "Transparenz + Gebrauchsanweisung fuer Betreiber (Art. 13)",
        "Menschliche Aufsicht sicherstellen (Art. 14) - Human Approval Gate",
        "Genauigkeit, Robustheit und Cybersicherheit pruefen (Art. 15)",
        "Grundrechte-Folgenabschaetzung pruefen (Art. 27)",
        "Konformitaetsbewertung (Art. 43) + CE-Kennzeichnung (Art. 48)",
        "Registrierung in der EU-Datenbank fuer High-Risk-KI (Art. 49)",
    ],
    RISK_LIMITED: [
        "Nutzer klar kennzeichnen, dass mit einer KI interagiert wird (Art. 50 lit. a)",
        "KI-generierte/synthetische Inhalte markieren (Art. 50 lit. b/d)",
        "Emotionserkennungs-/Biometrie-Kennzeichnung pruefen (Art. 50 lit. c)",
    ],
    RISK_MINIMAL: [
        "Keine besonderen EU-AI-Act-Pflichten",
        "Freiwilliger Verhaltenskodex empfohlen (Art. 95)",
    ],
}

_HINT_UNACCEPTABLE = (
    "Verboten (Art. 5): kein Deployment, keine Ausnahme. Ausnahmen bestehen nur "
    "eng begrenzt fuer gesetzliche/hoheitliche Zwecke und sind im "
    "Deployment-Gate per Default verweigert.")
_HINT_HIGH = (
    "High Risk (Annex III): Massnahmen zwingend VOR Deployment. Gilt auch, wenn "
    "die App selbst keine eigene KI-Funktion hat, aber als Entscheidungsgrundlage "
    "eine durch KI generierte Entscheidungstabelle nutzt (konzept v1.1). "
    "Verbindliche Klassifikation durch den Compliance Officer.")
_HINT_LIMITED = (
    "Limited Risk: Transparenzpflichten (Art. 50) umsetzen; sonst keine "
    "besonderen Hochrisiko-Pflichten.")
_HINT_MINIMAL = (
    "Minimal Risk: keine besonderen Pflichten; freiwilliger Kodex empfohlen.")

_HINT = {
    RISK_UNACCEPTABLE: _HINT_UNACCEPTABLE,
    RISK_HIGH: _HINT_HIGH,
    RISK_LIMITED: _HINT_LIMITED,
    RISK_MINIMAL: _HINT_MINIMAL,
}

# ---------------------------------------------------------------------------
# Schluesselwoerter: DE + EN Aliase mit tolerierter Endung.
# ---------------------------------------------------------------------------

_SUFFIX = "(?:s|n|en|es|er|ern|e|daten|data|app|apps|system|systeme|systemen|scoring)?"

# Unacceptable (Art. 5) — direkte Signale ohne Kontext.
_UNACCEPTABLE_ALIASE = (
    "social scoring", "social score", "sozialscore", "soziale bewertung",
    "biometrische kategorisierung", "biometric categorisation",
    "biometric categorization",
    "gesichtserkennungsdatenbank", "face database scraping",
    "gesichtsdatenbankabgleich",
    "unterschwellige beeinflussung", "subliminal",
    "verhaltenssteuerung", "harmful manipulation",
    "schadensverursachende manipulation",
    "predictive policing", "straftatprognose", "straftatvorhersage",
    "exploitative ki", "ausbeuterische ki",
)

# Emotionserkennung ist NUR am Arbeitsplatz/Bildung verboten (Art. 5 lit. f);
# ausserhalb: high_risk-Signal.
_EMO_CONTEXT = re.compile(
    "(?i)\\b(?:arbeitsplatz|betrieb|belegschaft|mitarbeiter|schueler|student|"
    "studenten|ausbildung|bildung|schule|universitaet|pruefungssituation|"
    "workplace|education)")

# Kategorien: Slug -> Aliase (DE zuerst, EN dahinter).
_KATEGORIE_ALIASE: dict[str, tuple[str, ...]] = {
    KAT_HR: (
        "lebenslauf", "lebenslaeufe", "lebenslaufe", "lebenslaufanalyse",
        "bewerbung", "bewerber", "recruiting", "hiring", "applicant",
        "curriculum vitae", "eignungstest", "auswahlinterview",
        "leistungsbewertung", "dienstliche leistungsbewertung",
        "mitarbeiterbewertung", "performance evaluation",
        "befoerderung", "kuendigung", "befristung",
        "personalverwaltung", "task allocation", "aufgabenverteilung",
        "personalentscheidung", "stellenbesetzung",
    ),
    KAT_FINANZEN: (
        "kreditscoring", "kreditwuerdigkeit", "bonitaet", "bonitaetspruefung",
        "credit scoring", "creditworthiness", "credit score",
        "scoring natuerlicher personen", "zahlungsausfall",
        "versicherungspraemie", "lebensversicherung", "risikopraemie",
        "insurance pricing", "schufa", "solvency",
    ),
    KAT_GESUNDHEIT: (
        "diagnose", "diagnostik", "diagnostic", "triage", "patient",
        "krankenakte", "klinik", "krankenhaus", "medizin", "medizinisch",
        "symptom", "behandlung", "therapie", "gesundheit", "medical device",
        "notaufnahme",
    ),
    KAT_BIOMETRIE: (
        "biometrie", "biometrisch", "gesichtserkennung", "face recognition",
        "facial recognition", "stimmerkennung", "voice recognition",
        "voiceprint", "fingerabdruck", "fingerprint", "retinascanner",
        "remote biometric identification",
    ),
    KAT_INFRASTRUKTUR: (
        "kritische infrastruktur", "critical infrastructure",
        "wasserversorgung", "water supply", "stromnetz", "energienetz",
        "power grid", "gasversorgung", "fernwaerme", "telekommunikationsnetz",
        "verkehrsmanagement", "traffic management", "netzsteuerung",
        "brandleittechnik", "digital infrastructure",
    ),
    KAT_STRAFRECHT: (
        "strafregister", "vorstrafe", "strafakte", "recidivism",
        "rueckfallgefahr", "strafverfolgung", "criminal proceedings",
        "polygraph",
    ),
}

# Limited-Risk-Signal (Art. 50): Nutzer interagieren mit einem KI-System.
_LIMITED_ALIASE = (
    "chatbot", "ki-chat", "ki-assistent", "llm", "large language model",
    "kuenstliche intelligenz", "machine learning", "maschinelles lernen",
    "deep learning", "deepfake", "synthetische inhalte", "generative ki",
    "generative ai", "recommender", "empfehlungssystem", "copilot",
    "virtueller assistent", "virtuelle assistentin",
)

# ---------------------------------------------------------------------------
# Kompilierte Muster (Umlaut-Normalisierung analog compliance.py: Translit-
# + Drop-Variante, beide Texte werden gematcht und vereinigt).
# ---------------------------------------------------------------------------

_UMLAUT_TRANSLIT = str.maketrans({
    "ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss",
    "Ä": "ae", "Ö": "oe", "Ü": "ue",
})
_UMLAUT_DROP = str.maketrans({
    "ä": "a", "ö": "o", "ü": "u", "ß": "ss",
    "Ä": "a", "Ö": "o", "Ü": "u",
})


def _normalisiere(text: str) -> list[str]:
    """Beide Umlaut-Varianten (lowercase) zurueckgeben."""
    klein = str(text or "").lower()
    return [klein.translate(_UMLAUT_TRANSLIT), klein.translate(_UMLAUT_DROP)]


def _kompiliere(aliase: tuple[str, ...], suffix: str = _SUFFIX) -> "re.Pattern[str]":
    """Alias-Alternation mit Wortgrenze + tolerierter Endung."""
    return re.compile("(?i)\\b(?:" + "|".join(
        re.escape(a) + suffix for a in aliase) + ")\\b")


_MUSTER_UNACCEPTABLE = _kompiliere(_UNACCEPTABLE_ALIASE)
_MUSTER_KATEGORIE = {kat: _kompiliere(aliase)
                     for kat, aliase in _KATEGORIE_ALIASE.items()}
_MUSTER_LIMITED = _kompiliere(_LIMITED_ALIASE)
_MUSTER_EMO = re.compile(
    "(?i)\\b(?:emotionserkennung|emotion\\srecognition|stimmungserkennung|"
    "affekterkennung|emotionsanalyse)(?:s|n|en)?\\b")


def _treffer(varianten: list[str], muster: "re.Pattern[str]") -> list[str]:
    """Alle eindeutigen Treffertexte (lowercase) ueber beide Varianten."""
    out: list[str] = []
    for text in varianten:
        for m in muster.finditer(text):
            w = m.group(0).lower()
            if w not in out:
                out.append(w)
    return out


def _ergebnis(risk: str, kategorie: str, signale: list[str],
              extra_kategorien: list[str] | None = None) -> dict:
    """Normalisierte Triage-Antwort (kompatibel zum Phase-1 Pre-Check)."""
    return {
        "risk_category": risk,
        "risk_class": risk,             # Phase-1-Kompatibilitaet (Frontend)
        "category": kategorie,
        "category_label": _KATEGORIE_LABEL.get(kategorie, kategorie),
        "annex_reference": _KATEGORIE_ANNEX.get(kategorie, ""),
        "measures": list(_MASSNAHMEN[risk]),
        "hint": _HINT[risk],
        "matched_signals": signale[:12],
        "matched_categories": sorted(set(extra_kategorien or [])),
    }


def triage_use_case(description: str) -> dict:
    """Use-Case-Beschreibung nach EU AI Act triagieren (konzept v1.1).

    Reihenfolge: verbotene Praxis (Art. 5) > Annex III Kategorien >
    Art.-50-Transparenz (limited) > minimal. Emotionserkennung ist NUR in
    Arbeitsplatz-/Bildungskontext verboten (Art. 5) — sonst high_risk.
    """
    varianten = _normalisiere(description)

    # --- Stufe 0: Emotionserkennung mit/ohne verbotenem Kontext (Art. 5).
    emo = _treffer(varianten, _MUSTER_EMO)
    emo_kontext = bool(_EMO_CONTEXT.search(varianten[0])
                       or _EMO_CONTEXT.search(varianten[1]))

    # --- Stufe 1: Unacceptable (Art. 5).
    signale_verboten = _treffer(varianten, _MUSTER_UNACCEPTABLE)
    if emo and emo_kontext:
        signale_verboten.extend(emo)
    if signale_verboten:
        return _ergebnis(RISK_UNACCEPTABLE, KAT_SONSTIGES, signale_verboten)

    # --- Stufe 2: Annex III Kategorien (Prioritaetsordnung, strictness wins).
    signale: list[str] = []
    getroffen: list[str] = []
    for kat in _KATEGORIE_REIHE:
        kategorie_treffer = _treffer(varianten, _MUSTER_KATEGORIE[kat])
        if kategorie_treffer:
            getroffen.append(kat)
            signale.extend(kategorie_treffer)
    if getroffen:
        return _ergebnis(RISK_HIGH, getroffen[0], signale, getroffen)

    # --- Stufe 3: Emotionserkennung ohne verbotenen Kontext -> high_risk.
    if emo:
        return _ergebnis(RISK_HIGH, KAT_BIOMETRIE, emo)

    # --- Stufe 4: Limited Risk (Art. 50 Transparenz).
    limited = _treffer(varianten, _MUSTER_LIMITED)
    if limited:
        return _ergebnis(RISK_LIMITED, KAT_SONSTIGES, limited)

    # --- Stufe 5: Minimal Risk.
    return _ergebnis(RISK_MINIMAL, KAT_SONSTIGES, [])
