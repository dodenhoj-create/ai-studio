# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Datenmodelle: Objekt-Typen, Status, Pydantic-Schemas.

Entspricht Konzept §2.1, §8 (objekt.json-Schema) und §3 (Objekt-Typen).
"""
from pydantic import BaseModel, ConfigDict, Field, model_validator
from typing import Any, Optional

# Objekt-Typen (Konzept §3)
TYPEN = [
    "idee",                    # Wurzel-Objekt
    "attribut",                # Eigenschaft/Charakteristik
    "konzept",                 # funktionale Konkretisierung: WAS soll die App tun?
    "design",                  # High-Level Design (HLD): WIE wird sie gebaut?
    "prozess",                 # Geschäftsprozess
    "entscheidungstabelle",    # zentrales Objekt (§3.5)
    "datenmodell",             # Entitäten/Beziehungen
    "modul",                   # Implementierungs-Einheit
    "code",                    # generierter Code (Blatt)
    "test",                    # Testfall (Blatt)
    # EAM-Typen (konzept_julyve_005 §3.6) — Ebene 1/0
    "application",             # EAM-Anwendung (LeanIX Application)
    "it_architecture",         # EAM-Architektur-Entscheidung (Board)
    "run_environment",         # Laufzeitumgebung (Azure/AWS/GCP/OnPrem)
    "data_object",             # EAM-Datenobjekt (Kunde, Bestellung...)
    "interface",               # EAM-Schnittstelle (REST, SOAP, File...)
    "technical_stack",         # Erlaubte/verbotene Technologien
]

# EAM-Typen als Set für schnelle Zugehörigkeitsprüfung (konzept_julyve_005)
EAM_TYPEN = {
    "application", "it_architecture", "run_environment",
    "data_object", "interface", "technical_stack",
}

# Prozess-Tiefen-Begrenzung (Konzept §18.13): Prozesse dürfen maximal N Ebenen
# prozess→prozess verfeinert werden; danach MUSS die KI in Implementierungs-
# Objekte verzweigen. Standard: 4 Ebenen (analog gängiger ERP-Strukturen:
# Landschaft → Hauptprozess → Teilprozess → Arbeitsschritt). Override über das
# Wurzel-Objekt: data.max_prozess_ebene.
DEFAULT_MAX_PROZESS_EBENE = 4

# Verfeinerungs-Ziele für 'prozess' solange prozess_ebene < max (§18.13):
# die vollständige Liste inkl. weiterer Prozesse und Implementierungs-Objekte.
PROZESS_ZIELE = ["prozess", "modul", "code", "entscheidungstabelle", "datenmodell"]
# ... und am Limit: 'prozess' fällt aus der Liste, die KI verzweigt in
# Implementierungs-Objekte (Hand-out aus der intra-Ebenen-Rekursion).
PROZESS_ZIELE_AM_LIMIT = ["modul", "code", "entscheidungstabelle", "datenmodell"]


def verfeinerung_ziele_fuer_prozess(prozess_ebene: int,
                                    max_prozess_ebene: int = DEFAULT_MAX_PROZESS_EBENE
                                    ) -> list[str]:
    """Erlaubte Kind-Typen für ein Prozess-Objekt je Ebene (Konzept §18.13.3)."""
    if prozess_ebene >= max_prozess_ebene:
        return list(PROZESS_ZIELE_AM_LIMIT)
    return list(PROZESS_ZIELE)


# Verfeinerungs-Ziele pro Typ: Welche Kinder erzeugt "Verfeinern ↓" typischerweise?
VERFEINERUNG_ZIELE = {
    "idee": ["attribut", "konzept", "design", "prozess"],
    "konzept": ["prozess", "datenmodell", "attribut"],
    "design": ["modul", "datenmodell", "prozess"],
    "prozess": PROZESS_ZIELE,
    "entscheidungstabelle": ["code", "test"],
    "datenmodell": ["modul"],
    "modul": ["code", "entscheidungstabelle"],
    "attribut": ["attribut"],
}

# Status (Konzept §2.1)
STATUS = ["entwurf", "verfeinert", "generiert", "verifiziert"]

# Kanban-Status (Konzept §18.7: Hermes-Integration) — Reihenfolge = Spalten.
# Tasks laufen typischerweise todo -> ready -> running -> done, dürfen aber
# jederzeit zwischen den Spalten verschoben werden (Buttons im Board).
KANBAN_STATUS = ["todo", "ready", "running", "done"]

# Basis-Kosten der Verfeinerung pro Objekt-Typ (Token, unabhängig vom Inhalt).
# Wird für die Token-Schätzung pro Knoten verwendet: Ein 'code'-Kind kostet die
# KI deutlich mehr Ausgabe-Tokens als ein 'attribut'. Fehlt ein Typ, gilt der
# Default 100.
TOKEN_KOSTEN = {
    "code": 500,
    "entscheidungstabelle": 300,
    "modul": 200,
    "konzept": 150,
    "prozess": 150,
    "design": 150,
    "datenmodell": 100,
    "attribut": 50,
    "idee": 100,
    "test": 100,
    # EAM-Typen (konzept_julyve_005) — kostenlos, da keine KI-Verfeinerung
    "application": 0,
    "it_architecture": 0,
    "run_environment": 0,
    "data_object": 0,
    "interface": 0,
    "technical_stack": 0,
}

# Annahme: ~4 Zeichen je Token (Approximation für Prompt-Aufbau und Ausgabe).
ZEICHEN_JE_TOKEN = 4

# ---------------------------------------------------------------------------
# Objekt-Typ-Stammdaten (Konzept §18.26)
#
# Zentrale Metadaten-Tabelle pro Objekt-Typ: Eltern-/Kind-Regeln, Pflicht-
# Kinder, Status-Reihenfolge, data-Schema, Regeln und Token-Kosten.
# `validiere_objekt_baum()` prueft einen ganzen Objekt-Baum gegen diese
# Stammdaten. Die bestehenden Konstanten (TYPEN, VERFEINERUNG_ZIELE,
# TOKEN_KOSTEN) bleiben aus Kompatibilitaetsgruenden bestehen und werden
# unten gegen OBJEKT_TYPEN synchronisiert.
# ---------------------------------------------------------------------------

from dataclasses import asdict, dataclass, field  # noqa: E402


@dataclass(frozen=True)
class ObjektTypMeta:
    """Stammdaten eines Objekt-Typs (Konzept §18.26)."""
    id: str
    label: str
    definition: str
    ist_pflicht: bool
    ist_wurzel: bool
    ist_blatt: bool
    erlaubte_eltern: list[str]
    erlaubte_kinder: list[str]
    pflicht_kinder: dict | None       # {"min": int, "von": [typ, ...]} | None
    auspraegungen: list[str]
    data_schema: dict
    status_reihenfolge: list[str]
    regeln: list[str]
    token_kosten: int


_STATUS_VOLL = ["entwurf", "verfeinert", "generiert", "verifiziert"]

OBJEKT_TYPEN: dict[str, ObjektTypMeta] = {
    "idee": ObjektTypMeta(
        id="idee",
        label="Idee",
        definition=(
            "Wurzel-Objekt eines Projekts. Beschreibt die Anwendungsidee — "
            "WAS soll gebaut werden und WARUM?"),
        ist_pflicht=True,
        ist_wurzel=True,
        ist_blatt=False,
        erlaubte_eltern=[],
        erlaubte_kinder=["attribut", "konzept", "design", "prozess"],
        pflicht_kinder={"min": 1, "von": ["konzept", "design", "prozess"]},
        auspraegungen=[],
        data_schema={},
        status_reihenfolge=list(_STATUS_VOLL),
        regeln=[
            "Genau 1 idee pro Projekt (Wurzel, parent=null)",
            "idee darf NICHT als Kind eines anderen Objekts erscheinen",
            "code, test, modul duerfen NICHT direkt unter idee haengen",
            "Varianten als Kartenstapel (S18.5b) bleiben als idee auf "
            "gleicher Ebene, nicht als Kinder",
        ],
        token_kosten=100,
    ),
    "attribut": ObjektTypMeta(
        id="attribut",
        label="Attribut",
        definition=(
            "Eigenschaft oder Charakteristik eines Objekts. Beschreibt eine "
            "Qualitaet, einen Constraint oder ein nicht-funktionales Merkmal."),
        ist_pflicht=False,
        ist_wurzel=False,
        ist_blatt=False,
        erlaubte_eltern=["idee", "konzept", "design", "prozess", "attribut"],
        erlaubte_kinder=["attribut"],
        pflicht_kinder=None,
        auspraegungen=[
            "funktional", "nicht-funktional", "constraint", "qualitaetsmerkmal"],
        data_schema={},
        status_reihenfolge=["entwurf", "verfeinert"],
        regeln=[
            "Kann rekursiv verschachtelt werden (attribut -> attribut)",
            "Sollte mindestens ein uebergeordnetes Fachobjekt haben",
        ],
        token_kosten=50,
    ),
    "konzept": ObjektTypMeta(
        id="konzept",
        label="Konzept (Was?)",
        definition=(
            "Funktionale Konkretisierung — WAS soll die App tun? "
            "Technikfrei, beschreibt die Fachlichkeit."),
        ist_pflicht=True,
        ist_wurzel=False,
        ist_blatt=False,
        erlaubte_eltern=["idee", "konzept"],
        erlaubte_kinder=["prozess", "datenmodell", "attribut", "konzept",
                         "design"],
        pflicht_kinder={"min": 1,
                        "von": ["prozess", "datenmodell", "design", "konzept"]},
        auspraegungen=["fachlich", "domaenenmodell", "entitaet"],
        data_schema={},
        status_reihenfolge=list(_STATUS_VOLL),
        regeln=[
            "DARF NICHT direkt code, modul oder test als Kind haben",
            "Technikfrei — keine spezifischen Frameworks, Sprachen oder "
            "Tools in der Beschreibung",
        ],
        token_kosten=150,
    ),
    "design": ObjektTypMeta(
        id="design",
        label="HLD (Wie?)",
        definition=(
            "High-Level Design — WIE soll die App gebaut werden? Technisch: "
            "Architektur, Technologie-Stack, Datenfluss."),
        ist_pflicht=False,
        ist_wurzel=False,
        ist_blatt=False,
        erlaubte_eltern=["idee", "konzept", "design"],
        erlaubte_kinder=["modul", "datenmodell", "prozess", "design"],
        pflicht_kinder={"min": 1, "von": ["modul", "datenmodell"]},
        auspraegungen=["monolith", "microservices", "serverless",
                       "event-driven"],
        data_schema={},
        status_reihenfolge=list(_STATUS_VOLL),
        regeln=[
            "Wenn vorhanden, MUSS mindestens 1 modul als direktes Kind "
            "oder Enkel haben",
            "Design->Code direkt ist erlaubt bei bekanntem Pattern",
        ],
        token_kosten=150,
    ),
    "prozess": ObjektTypMeta(
        id="prozess",
        label="Prozess",
        definition=(
            "Geschaeftsprozess oder Workflow. Beschreibt Ablaeufe, Akteure, "
            "Eingaben/Ausgaben und Entscheidungspunkte."),
        ist_pflicht=False,
        ist_wurzel=False,
        ist_blatt=False,
        erlaubte_eltern=["idee", "konzept", "design", "prozess"],
        erlaubte_kinder=["prozess", "modul", "code", "entscheidungstabelle",
                         "datenmodell"],
        pflicht_kinder={"min": 1,
                        "von": ["entscheidungstabelle", "prozess", "modul"]},
        auspraegungen=["hauptprozess", "teilprozess", "arbeitsschritt"],
        data_schema={
            "prozess_ebene": "int (automatisch)",
            "max_prozess_ebene": "int (override vom Root, default 4)",
        },
        status_reihenfolge=list(_STATUS_VOLL),
        regeln=[
            "Tiefen-Begrenzung: max. max_prozess_ebene Ebenen "
            "prozess->prozess",
            "Notfall-Stopp bei 20 Ebenen",
            "Jeder Prozess sollte mindestens 1 entscheidungstabelle haben",
        ],
        token_kosten=150,
    ),
    "entscheidungstabelle": ObjektTypMeta(
        id="entscheidungstabelle",
        label="Entscheidungstabelle",
        definition=(
            "Tabellarische Darstellung von Bedingungs-Kombinationen und "
            "Aktionen. Zentrales Objekt: jede Regel = ein Testfall."),
        ist_pflicht=True,
        ist_wurzel=False,
        ist_blatt=False,
        erlaubte_eltern=["prozess", "konzept", "modul"],
        erlaubte_kinder=["code", "test"],
        pflicht_kinder={"min": 1, "von": ["test"]},
        auspraegungen=["binaer", "mehrwertig", "gemischt"],
        data_schema={
            "bedingungen": "list[{name, werte}] — PFLICHT",
            "aktionen": "list[{name, werte}] — PFLICHT",
            "regeln": "list[{id, bedingungen, aktionen}] — PFLICHT",
            "else_regel": "bool — Optional",
        },
        status_reihenfolge=list(_STATUS_VOLL),
        regeln=[
            "DARF NICHT direkt unter idee haengen",
            "bedingungen, aktionen, regeln in data sind PFLICHT",
            "Vollstaendigkeit: alle 2^n Kombinationen bei n binaeren "
            "Bedingungen",
            "Konsistenz: keine zwei Regeln mit gleichen Bedingungen aber "
            "unterschiedlichen Aktionen",
            "Access Queries / SQL Views sind KEINE Entscheidungstabellen",
        ],
        token_kosten=300,
    ),
    "datenmodell": ObjektTypMeta(
        id="datenmodell",
        label="Datenmodell",
        definition=(
            "Entitaeten, Attribute und Beziehungen. Beschreibt die "
            "Datenstruktur der Anwendung."),
        ist_pflicht=True,
        ist_wurzel=False,
        ist_blatt=False,
        erlaubte_eltern=["konzept", "design", "prozess", "datenmodell"],
        erlaubte_kinder=["modul", "datenmodell", "code"],
        pflicht_kinder=None,
        auspraegungen=["relational", "dokument", "graph", "key-value"],
        data_schema={},
        status_reihenfolge=list(_STATUS_VOLL),
        regeln=[
            "Sollte mit prozess und entscheidungstabelle verlinkt sein "
            "(Querverweise S12)",
            "Access Tabellen -> datenmodell",
        ],
        token_kosten=100,
    ),
    "modul": ObjektTypMeta(
        id="modul",
        label="Modul",
        definition=(
            "Implementierungs-Einheit. API-Design, interne Struktur, "
            "Abhaengigkeiten. Bruecke zwischen Design und Code."),
        ist_pflicht=True,
        ist_wurzel=False,
        ist_blatt=False,
        erlaubte_eltern=["design", "datenmodell", "prozess", "modul"],
        erlaubte_kinder=["code", "entscheidungstabelle", "modul"],
        pflicht_kinder={"min": 1, "von": ["code"]},
        auspraegungen=["api", "service", "ui", "database", "auth",
                       "middleware"],
        data_schema={},
        status_reihenfolge=list(_STATUS_VOLL),
        regeln=[
            "DARF NICHT direkt unter idee haengen",
            "DARF NICHT direkt unter konzept haengen",
        ],
        token_kosten=200,
    ),
    "code": ObjektTypMeta(
        id="code",
        label="Code",
        definition=(
            "Generierter Quellcode. Blatt-Objekt — das Endprodukt der "
            "Verfeinerung."),
        ist_pflicht=True,
        ist_wurzel=False,
        ist_blatt=True,
        erlaubte_eltern=["modul", "entscheidungstabelle", "datenmodell"],
        erlaubte_kinder=[],
        pflicht_kinder=None,
        auspraegungen=["python", "typescript", "csharp", "sql", "yaml",
                       "dockerfile", "bash"],
        data_schema={
            "sprache": "str — PFLICHT",
            "code": "str — PFLICHT",
            "pfad": "str — Optional",
        },
        status_reihenfolge=["generiert", "verifiziert"],
        regeln=[
            "DARF NICHT direkt unter idee, konzept, design oder prozess "
            "haengen",
            "data.sprache und data.code sind PFLICHT",
            "Status beginnt bei generiert (nicht entwurf)",
            "datenmodell->code erlaubt (Schema-Migrationen, SQL-Dumps)",
        ],
        token_kosten=500,
    ),
    "test": ObjektTypMeta(
        id="test",
        label="Test",
        definition=(
            "Testfall, abgeleitet aus Entscheidungstabellen. "
            "1 Regel = 1 Testfall."),
        ist_pflicht=True,
        ist_wurzel=False,
        ist_blatt=False,
        erlaubte_eltern=["entscheidungstabelle", "modul"],
        erlaubte_kinder=["code"],
        pflicht_kinder=None,
        auspraegungen=["unit", "integration", "e2e"],
        data_schema={"regel_id": "str — Optional"},
        status_reihenfolge=["entwurf", "generiert", "verifiziert"],
        regeln=[
            "DARF NICHT direkt unter idee, konzept, design oder prozess "
            "haengen",
            "1 Regel der Eltern-ET = 1 Testfall",
            "Bei verifiziert: data.ergebnis muss 'pass' sein",
        ],
        token_kosten=100,
    ),
    # ---------------------------------------------------------------
    # EAM-Typen (Ebene 1, LeanIX-kompatibel) — konzept_julyve_005 §3.6
    # ---------------------------------------------------------------
    "application": ObjektTypMeta(
        id="application",
        label="Application",
        definition=(
            "EAM-Anwendung (Ebene 1). System-of-Record für eine "
            "Software-Lösung im Unternehmen. Kann mit einem KI-Entwicklungs-"
            "baum (idee) auf Ebene 2 verknüpft sein."),
        ist_pflicht=False,
        ist_wurzel=True,
        ist_blatt=False,
        erlaubte_eltern=[],
        erlaubte_kinder=["idee", "interface", "data_object"],
        pflicht_kinder=None,
        auspraegungen=[],
        data_schema={
            "lifecycle": "str — PLAN|PHASE_IN|ACTIVE|PHASE_OUT|END_OF_LIFE",
            "quality_seal": "str — Approved|Draft|Broken|Rejected",
            "completion_score": "int 0-100",
            "guardrails": "dict — erlaubter Stack, RunEnv, Interfaces, 4 Owner",
            "linked_idee_id": "str — optional, Verknüpfung zu Ebene 2",
        },
        status_reihenfolge=["plan", "phase_in", "active", "phase_out", "end_of_life"],
        regeln=[
            "Guardrails bestimmen den erlaubten Stack für Ebene-2-Code",
            "linked_idee_id verknüpft mit dem TOGAF-Entwicklungsbaum",
            "Bei DEPLOYED_PRODUCTION der idee wird lifecycle auf ACTIVE gesetzt",
        ],
        token_kosten=0,
    ),
    "it_architecture": ObjektTypMeta(
        id="it_architecture",
        label="IT-Architecture",
        definition=(
            "EAM-Architektur-Entscheidung (Ebene 1). Board-Decision mit "
            "Guardrails für die technische Implementierung."),
        ist_pflicht=False,
        ist_wurzel=True,
        ist_blatt=False,
        erlaubte_eltern=[],
        erlaubte_kinder=["idee", "application"],
        pflicht_kinder=None,
        auspraegungen=[],
        data_schema={
            "lifecycle": "str — BOARD_DRAFT|...|BOARD_VERIFIED",
            "board_decision": "str — ADR-Nummer oder Titel",
            "guardrails": "dict — erlaubter Stack, RunEnv, Interfaces, 4 Owner",
            "linked_idee_id": "str — optional, Verknüpfung zu Ebene 2",
        },
        status_reihenfolge=["board_draft", "board_presentation", "board_approved", "board_implemented", "board_verified"],
        regeln=[
            "BOARD_VERIFIED wird gesetzt wenn verknüpfte idee DEPLOYED_PRODUCTION",
            "Guardrails sind verbindlich für Ebene-2-Code",
        ],
        token_kosten=0,
    ),
    "run_environment": ObjektTypMeta(
        id="run_environment",
        label="Run Environment",
        definition=(
            "Laufzeitumgebung (Ebene 0): Azure, AWS, GCP, On-Premises, "
            "Local Docker. Stellt Guardrails bereit."),
        ist_pflicht=False,
        ist_wurzel=True,
        ist_blatt=False,
        erlaubte_eltern=[],
        erlaubte_kinder=["application"],
        pflicht_kinder=None,
        auspraegungen=[],
        data_schema={
            "provider": "str — azure|aws|gcp|onprem|local",
            "region": "str — z.B. eu-central-1",
            "guardrails": "dict — Security, Compliance, Cost-Limits",
        },
        status_reihenfolge=["plan", "active", "decommissioned"],
        regeln=[
            "Guardrails erben auf verknüpfte Applications",
        ],
        token_kosten=0,
    ),
    "data_object": ObjektTypMeta(
        id="data_object",
        label="Data Object",
        definition=(
            "EAM-Datenobjekt (Ebene 1). Geschäftsobjekt im Unternehmen, "
            "z.B. Kunde, Bestellung, Produkt."),
        ist_pflicht=False,
        ist_wurzel=False,
        ist_blatt=True,
        erlaubte_eltern=["application", "interface"],
        erlaubte_kinder=[],
        pflicht_kinder=None,
        auspraegungen=[],
        data_schema={
            "dsgvo_vvt": "dict — DSGVO-Verarbeitungsverzeichnis",
            "pii_fields": "list[str] — personenbezogene Felder",
        },
        status_reihenfolge=["draft", "active", "deprecated"],
        regeln=[
            "PII-Felder müssen im DSGVO-VVT deklariert sein",
        ],
        token_kosten=0,
    ),
    "interface": ObjektTypMeta(
        id="interface",
        label="Interface",
        definition=(
            "EAM-Schnittstelle (Ebene 1). API oder Datenaustausch zwischen "
            "Systemen, z.B. REST, SOAP, File-Transfer."),
        ist_pflicht=False,
        ist_wurzel=False,
        ist_blatt=True,
        erlaubte_eltern=["application"],
        erlaubte_kinder=["data_object"],
        pflicht_kinder=None,
        auspraegungen=["rest", "soap", "file", "event", "db"],
        data_schema={
            "protocol": "str — REST|SOAP|File|Event|DB",
            "endpoint": "str — URL oder Pfad",
            "spec": "dict — OpenAPI/Swagger oder IDL",
        },
        status_reihenfolge=["draft", "active", "deprecated"],
        regeln=[
            "Interface-Verträge sind verbindlich für Ebene-2-Code",
        ],
        token_kosten=0,
    ),
    "technical_stack": ObjektTypMeta(
        id="technical_stack",
        label="Technical Stack",
        definition=(
            "EAM-Technologie-Stack (Ebene 1). Erlaubte/verbotene "
            "Technologien für ein Projekt oder eine Organisation."),
        ist_pflicht=False,
        ist_wurzel=True,
        ist_blatt=False,
        erlaubte_eltern=[],
        erlaubte_kinder=["application"],
        pflicht_kinder=None,
        auspraegungen=[],
        data_schema={
            "adopt": "list[str] — erlaubte Technologien",
            "trial": "list[str] — in Evaluierung",
            "hold": "list[str] — verbotene Technologien",
        },
        status_reihenfolge=["draft", "active", "deprecated"],
        regeln=[
            "Adopt-Liste ist verbindlich für Ebene-2-Code",
            "Hold-Technologien lösen Drift-Violation aus",
        ],
        token_kosten=0,
    ),
}

# Synchronisation der Legacy-Konstanten mit den Stammdaten: TYPEN und
# TOKEN_KOSTEN koennen direkt aus OBJEKT_TYPEN abgeleitet werden. Wichtig:
# Reihenfolge von TYPEN bleibt die Konzept-§3-Reihenfolge (identisch mit der
# Definitionsreihenfolge in OBJEKT_TYPEN).
assert list(OBJEKT_TYPEN.keys()) == TYPEN, (
    "OBJEKT_TYPEN-Reihenfolge weicht von TYPEN ab")
for _typ, _meta in OBJEKT_TYPEN.items():
    assert TOKEN_KOSTEN[_typ] == _meta.token_kosten, (
        f"TOKEN_KOSTEN[{_typ!r}] != OBJEKT_TYPEN[{_typ!r}].token_kosten")


def validiere_objekt_baum(objekte: list[dict],
                          ignoriere_pflicht_typen_volltreffer: bool = False
                          ) -> list[str]:
    """Prueft einen Objekt-Baum gegen die OBJEKT_TYPEN-Stammdaten.

    `objekte` ist eine flache Liste von Objekt-Dicts mit mindestens:
    id, type, parent (id | None), children (list[id]) und optional
    data (dict), status (str).

    `ignoriere_pflicht_typen_volltreffer` (S18.12): Bei einem Blueprint-
    Volltreffer wird die Hierarchie bewusst kurzgeschlossen — das design-Kind
    traegt bereits modul+code, aber Pflicht-Typen wie konzept, prozess oder
    entscheidungstabelle kommen im Projekt nicht vor. Ist das Wurzel-Objekt
    als `data.blueprint_match == 'volltreffer'` markiert, wird der globale
    Pflicht-Typen-Check (Schritt 6) uebersprungen. Eltern-/Kind-Regeln,
    Status und Pflicht-Kinder der vorhandenen Objekte werden IMMER geprueft.

    Rueckgabe: Liste von Verletzungs-Strings (leer = gueltig).
    """
    verletzungen: list[str] = []
    by_id: dict[str, dict] = {o.get("id"): o for o in objekte
                              if o.get("id") is not None}

    # S18.12: Volltreffer-Projekte duerfen die Pflicht-Typen-Pruefung skippen
    # (Kurzschluss idee -> design -> modul -> code ohne konzept/prozess/ET).
    volltreffer_wurzel_ids: set[str] = set()
    if ignoriere_pflicht_typen_volltreffer:
        for o in objekte:
            if (o.get("type") == "idee" and o.get("parent") is None
                    and (o.get("data") or {}).get("blueprint_match")
                    == "volltreffer"):
                volltreffer_wurzel_ids.add(o.get("id"))

    def _label(o: dict) -> str:
        return f"{o.get('type')}:{o.get('id')}"

    def _kinder(o: dict) -> list[dict]:
        kinder = []
        for kid in (o.get("children") or []):
            k = by_id.get(kid)
            if k is not None:
                kinder.append(k)
        return kinder

    # -- 1. Eltern-Typ pruefen (inkl. Wurzel-Sonderfall idee) ---------------
    for o in objekte:
        typ = o.get("type")
        if typ not in OBJEKT_TYPEN:
            verletzungen.append(f"Unbekannter Typ: {_label(o)}")
            continue
        meta = OBJEKT_TYPEN[typ]
        parent_id = o.get("parent")
        if parent_id is None:
            if not meta.ist_wurzel:
                verletzungen.append(
                    f"{_label(o)} hat keinen parent, aber Typ '{typ}' "
                    f"ist keine Wurzel")
            continue
        # Objekt hat einen Parent
        if meta.ist_wurzel or not meta.erlaubte_eltern:
            verletzungen.append(
                f"{_label(o)} darf keinen parent haben "
                f"(Wurzel-Typ '{typ}')")
            continue
        parent = by_id.get(parent_id)
        if parent is None:
            verletzungen.append(
                f"{_label(o)}: parent '{parent_id}' nicht im Baum")
            continue
        parent_typ = parent.get("type")
        if parent_typ not in meta.erlaubte_eltern:
            verletzungen.append(
                f"{_label(o)}: parent-Typ '{parent_typ}' nicht erlaubt "
                f"(erlaubt: {meta.erlaubte_eltern})")

    # -- 2. Pflicht-Kinder pruefen --------------------------------------------
    for o in objekte:
        typ = o.get("type")
        if typ not in OBJEKT_TYPEN:
            continue
        pk = OBJEKT_TYPEN[typ].pflicht_kinder
        if not pk:
            continue
        kind_typen = [k.get("type") for k in _kinder(o)]
        treffer = sum(1 for t in kind_typen if t in pk["von"])
        if treffer < pk["min"]:
            verletzungen.append(
                f"{_label(o)}: Pflicht-Kinder verletzt — mindestens "
                f"{pk['min']} Kind(er) vom Typ {pk['von']} noetig, "
                f"gefunden: {treffer}")

    # -- 3. Wurzel pruefen: genau eine idee mit parent=null -------------------
    wurzeln = [o for o in objekte
               if o.get("type") == "idee" and o.get("parent") is None]
    if len(wurzeln) == 0:
        verletzungen.append(
            "Keine Wurzel gefunden: genau 1 idee mit parent=null noetig")
    elif len(wurzeln) > 1:
        ids = [w.get("id") for w in wurzeln]
        verletzungen.append(
            f"Mehrere Wurzeln gefunden ({len(wurzeln)}): {ids}")

    # -- 4. Blatt pruefen -----------------------------------------------------
    for o in objekte:
        typ = o.get("type")
        if typ not in OBJEKT_TYPEN:
            continue
        if OBJEKT_TYPEN[typ].ist_blatt and _kinder(o):
            verletzungen.append(
                f"{_label(o)}: Blatt-Typ '{typ}' darf keine Kinder haben")

    # -- 5. Status pruefen ----------------------------------------------------
    for o in objekte:
        typ = o.get("type")
        if typ not in OBJEKT_TYPEN:
            continue
        status = o.get("status")
        if status is None:
            continue
        erlaubte = OBJEKT_TYPEN[typ].status_reihenfolge
        if status not in erlaubte:
            verletzungen.append(
                f"{_label(o)}: status '{status}' nicht erlaubt fuer Typ "
                f"'{typ}' (erlaubt: {erlaubte})")

    # -- 6. Pflicht-Objekte pro Projekt ---------------------------------------
    # S18.12-Volltreffer: Projekte, die den Blueprint-Kurzschluss gegangen
    # sind, haben keine konzept/prozess/entscheidungstabelle — der Globale
    # Pflicht-Typ-Check wuerde sie sonst immer als ungueltig markieren.
    if ignoriere_pflicht_typen_volltreffer and volltreffer_wurzel_ids:
        pass  # Pflicht-Typ-Check explizit uebersprungen
    else:
        vorhandene_typen = {o.get("type") for o in objekte}
        for typ, meta in OBJEKT_TYPEN.items():
            if meta.ist_pflicht and typ not in vorhandene_typen:
                verletzungen.append(
                    f"Pflicht-Typ '{typ}' fehlt im Projekt")

    return verletzungen


class ObjektCreate(BaseModel):
    type: str = Field(..., description="Objekt-Typ, siehe TYPEN")
    title: str
    parent: Optional[str] = None
    beschreibung: str = ""
    data: dict = Field(default_factory=dict)


class ObjektUpdate(BaseModel):
    title: Optional[str] = None
    beschreibung: Optional[str] = None
    status: Optional[str] = None
    data: Optional[dict] = None
    links: Optional[list[str]] = None


class ChatAnfrage(BaseModel):
    text: str = Field(..., min_length=1)


class LinkAnfrage(BaseModel):
    """Querverweis (Link) von einem Objekt auf ein anderes (Konzept §12).

    `typ` (Konzept §18.9.3):
    - "verweis": generischer Querverweis (Default, rückwärtskompatibel)
    - "ersetzt": Traceability — dieses Objekt ersetzt das Ziel (z.B. neuer
      Python-Code ersetzt ein VBA-Modul)
    """
    ziel_id: str = Field(..., min_length=1)
    typ: str = "verweis"
    beschreibung: str = ""


# ---------------------------------------------------------------- Kanban (§18.7)

class KanbanTaskCreate(BaseModel):
    titel: str = Field(..., min_length=1)
    beschreibung: str = ""
    objekt_id: Optional[str] = None
    status: str = "todo"


class KanbanTaskUpdate(BaseModel):
    """PATCH /api/kanban/{task_id} — alle Felder optional."""
    titel: Optional[str] = None
    beschreibung: Optional[str] = None
    status: Optional[str] = None
    objekt_id: Optional[str] = None
    ergebnis: Optional[str] = None


class ProjektChatAnfrage(BaseModel):
    """Projekt-Chat (§18.7): die KI sieht das gesamte Projekt, nicht ein Objekt."""
    nachricht: str = Field(..., min_length=1)
    verlauf: list[dict] = Field(default_factory=list)


# ---------------------------------------------------------------- Templates (§17)

class TemplateAnwenden(BaseModel):
    """Body von POST /api/templates/apply/{template_id} (Konzept §17.5).

    `objekt_id` ist das Ziel (typisch die Idee), unter dem der Template-Baum
    als Kinder entsteht. `variablen` überschreibt die Template-Defaults
    (§17.6): {"projekt": "...", "db_passwort": "..."} — ohne sie gelten die
    Defaults bzw. die Built-ins aus dem Ziel-Titel.
    """
    objekt_id: str = Field(..., min_length=1)
    variablen: dict = Field(default_factory=dict)


# ----------------------------------------------------------------------------
# EU AI Act Triage-Meta (Task t_015bc73e, Konzept 11_dashboard_konzept §4.2/5.1)
# ----------------------------------------------------------------------------

# Triage-Domänen in Konzept-Vokabular (Snake-Case; bewusst NICHT die
# LeanIX-Vokabular-Enums aus ai_act_fields.py — ai_act_meta ist die eigene
# Triage-Quelle neben den 0011-Spiegel-Spalten).
TRIAGE_RISK_CLASSES = (
    "unacceptable", "high", "limited", "minimal", "unclassified")
TRIAGE_CONFORMITY_STATUSES = (
    "not_started", "in_progress", "completed", "not_applicable")
TRIAGE_FRIA_STATUSES = (
    "required", "in_progress", "completed", "not_required")
TRIAGE_ANNEX_III_CATEGORIES = (
    "biometrics", "critical_infra", "employment", "credit_scoring")


class EamAiActMeta(BaseModel):
    """Struktur des JSONB-Felds architecture_nodes.ai_act_meta.

    Alle Felder optional — Triage-Entscheidung darf schrittweise entstehen
    ({} = ungetriagt). Unbekannte Keys werden beim Schreiben via
    exclude_unset-Parität nicht durchgelassen; Validierung via Literal.
    """
    is_ai_system: Optional[bool] = None
    risk_class: Optional[str] = Field(
        default=None,
        description=f"Einer aus {TRIAGE_RISK_CLASSES}",
    )
    conformity_status: Optional[str] = Field(
        default=None,
        description=f"Einer aus {TRIAGE_CONFORMITY_STATUSES}",
    )
    fria_status: Optional[str] = Field(
        default=None,
        description=f"Einer aus {TRIAGE_FRIA_STATUSES}",
    )
    post_market_monitoring: Optional[bool] = None
    annex_iii_category: Optional[str] = Field(
        default=None,
        description=f"Einer aus {TRIAGE_ANNEX_III_CATEGORIES} oder null",
    )

    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="after")
    def _pruefe_enums(self) -> "EamAiActMeta":
        """Enum-Werte gegen die Triage-Domänen prüfen (kein Literal-Duplikat)."""
        domänen = (
            ("risk_class", TRIAGE_RISK_CLASSES),
            ("conformity_status", TRIAGE_CONFORMITY_STATUSES),
            ("fria_status", TRIAGE_FRIA_STATUSES),
            ("annex_iii_category", TRIAGE_ANNEX_III_CATEGORIES),
        )
        for feldname, werte in domänen:
            wert = getattr(self, feldname)
            if wert is not None and wert not in werte:
                raise ValueError(
                    f"{feldname}: '{wert}' nicht in {list(werte)}")
        return self