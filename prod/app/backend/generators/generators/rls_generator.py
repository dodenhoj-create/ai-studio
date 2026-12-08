# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""RLS-Generator (Row-Level Security, Saeule 6 - 'Secure by Design' v1.1).

Konzept: konzept/v009/secure_by_design_konzept.md Saeule 6 (AuthN/AuthZ &
Row-Level Security, BOLA-Schutz OWASP API Top 1) + Phase 2 Ziff. 'Row-Level
Security (Saeule 6)':

- Feld-Metadaten ``tenant=True`` auf einem datenmodell-Attribut reichen -
  kein manuelles Implementieren. Erkannt werden auch die etablierten
  Spaltennamen ``tenant_id`` / ``workspace_id`` (Fallback, explizites Flag
  gewinnt).
- Generiert werden drei Artefakte pro datenmodell:
  1. PostgreSQL RLS-Policies (SQL, ``src/db/rls_policies.sql``):
     ENABLE/FORCE RLS + CREATE POLICY tenant_isolation USING/WITH CHECK
     ueber ``current_setting('app.current_tenant')::uuid``.
  2. SQLAlchemy Event Listener (Python, ``src/db/rls.py``): injiziert
     SET LOCAL app.current_tenant pro Transaktion. WICHTIG: SET LOCAL -
     mit SET wuerde der Tenant-Kontext an die gepoolte Connection kleben
     und der naechste User auf derselben Connection fremde Daten sehen
     (Connection-Pooling!).
  3. SQLAlchemy Query-Filter (defense in depth):
     ``query.filter(Model.tenant_id == current_tenant)``.

Der Generator ist self-contained (kein template_registry-Dependenz): der
``rls-preview``-Endpoint (routers/compliance.py Phase 2A) rendert dieselbe
Logik ohne Datenbankzugriff.

ASCII-only Modul (Projekt-Konvention).
"""
from __future__ import annotations

import ast
import re

from .infrastructure_generator import _is_pii_attribute, node_data, node_id, node_title, slugify

POLICY_NAME = "tenant_isolation"
TENANT_SETTING = "app.current_tenant"
#: Spaltennamen, die ohne explizites Flag als Mandanten-Spalte gelten.
TENANT_COLUMN_NAMES = ("tenant_id",)
#: Nur UUID-Form kommt in die Injection (SQL-Injection-Guard).
UUID_MUSTER = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
    r"[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")


class RlsGenerationError(ValueError):
    """RLS-Policy-Generierung wuerde invalides Artefakt erzeugen."""


# --------------------------------------------------------------------------
# Tenant-Feld-Erkennung aus dem datenmodell
# --------------------------------------------------------------------------

def is_tenant_attribute(attribute, column: str) -> bool:
    """Attribute-Regel: explizites ``tenant: True`` Flag gewinnt.

    Ohne Flag gilt nur die etablierte Mandanten-Spalte ``tenant_id`` als
    Tenant-Feld (keine Raten-Spielereien - strictness wins).
    """
    if isinstance(attribute, dict):
        flag = attribute.get("tenant")
        if flag is not None:
            return bool(flag)
    return column in TENANT_COLUMN_NAMES


def collect_tenant_entities(datenmodell_node) -> list[dict]:
    """Entities mit Tenant-Spalte aus dem datenmodell extrahieren.

    Returns list of {name, table, tenant_column, fields}.
    """
    data = node_data(datenmodell_node)
    raw_entities = data.get("entitaeten") or data.get("entities") or []
    entities: list[dict] = []
    for raw in raw_entities:
        raw_dict = raw if isinstance(raw, dict) else {"name": str(raw)}
        name_raw = str(raw_dict.get("name") or "").strip()
        if not name_raw:
            continue
        rows = (raw_dict.get("attribute") or raw_dict.get("attributes")
                or raw_dict.get("columns") or [])
        tenant_column = ""
        fields: list[str] = []
        for attribute in rows:
            if isinstance(attribute, dict):
                column = str(attribute.get("name")
                             or attribute.get("column") or "").strip()
            else:
                column = str(attribute).strip()
            if not column:
                continue
            fields.append(column)
            if not tenant_column and is_tenant_attribute(attribute, column):
                tenant_column = column
        if tenant_column:
            entities.append({
                "name": name_raw,
                "table": slugify(name_raw, "entity"),
                "tenant_column": tenant_column,
                "fields": fields,
            })
    return entities


# --------------------------------------------------------------------------
# SQL-Rendering (PostgreSQL RLS Policies)
# --------------------------------------------------------------------------

def _identifier(name: str) -> str:
    """DB-Identifier hart validieren (keine SQL-Injection in Previews)."""
    if not re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_]*", str(name or "")):
        raise RlsGenerationError(f"ungueltiger SQL-Identifier: {name!r}")
    return str(name)


def render_rls_sql(table: str, tenant_column: str,
                   policy_name: str = POLICY_NAME) -> str:
    """RLS-Block fuer eine Tabelle: ENABLE + FORCE + CREATE POLICY.

    FORCE blockiert auch den Tabellen-Owner (RLS umgeht sonst jeder
    Superuser/Owner-Pfad ohne Policy-Abgleich).
    """
    table = _identifier(table)
    tenant_column = _identifier(tenant_column)
    policy_name = _identifier(policy_name)
    praedikat = (f"({tenant_column} = "
                 f"current_setting('{TENANT_SETTING}')::uuid)")
    return (
        f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;\n"
        f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY;\n"
        f"CREATE POLICY {policy_name} ON {table}\n"
        f"    USING {praedikat}\n"
        f"    WITH CHECK {praedikat};"
    )


def render_rls_script(entities: list[dict],
                      policy_name: str = POLICY_NAME) -> str:
    """Vollstaendiges SQL-Skript fuer alle Tenant-Tabellen."""
    parts = [
        "-- Row-Level Security (Saeule 6, 'Secure by Design' v1.1)",
        f"-- Mandantentrennung ueber current_setting('{TENANT_SETTING}').",
        "-- Der Tenant-Kontext wird pro Transaktion via SET LOCAL injiziert",
        "-- (SET LOCAL, NICHT SET - Connection-Pooling!), siehe rls.py.",
        "",
    ]
    if not entities:
        parts.append("-- (keine Tenant-Tabellen im Datenmodell erkannt - "
                     "RLS skipped)")
    for entity in entities:
        parts.append(f"-- Tabelle {entity['table']} "
                     f"(Entity {entity['name']}, Mandantenspalte "
                     f"{entity['tenant_column']})")
        parts.append(render_rls_sql(entity["table"], entity["tenant_column"],
                                    policy_name))
        parts.append("")
    return "\n".join(parts).rstrip() + "\n"


# --------------------------------------------------------------------------
# SQLAlchemy-Listener (SET LOCAL pro Transaktion) + Query-Filter
# --------------------------------------------------------------------------

_LISTENER_TEMPLATE = '''\
# RLS Tenant-Context-Injection (Saeule 6, 'Secure by Design' v1.1).
# Generated for datenmodell {{ dm_ref }}: {{ dm_title }}. ASCII-only.
from __future__ import annotations

import uuid
from contextvars import ContextVar

from sqlalchemy import event

TENANT_SETTING = "{{ ten_setting }}"
POLICY_NAME = "{{ policy_name }}"
RLS_MODE = "SET LOCAL per transaction"
TENANT_TABLES = {{ tabellen_json }}

#: Tenant-Kontext pro Request (Middleware setzt ihn via RlsContext.set()).
_current_tenant: ContextVar = ContextVar("rls_current_tenant", default="")


class RlsError(RuntimeError):
    # Kein Tenant-Kontext auf Mandanten-Daten -> fail loud (kein
    # Cross-Tenant-Fallback, BOLA-Schutz konzept Saeule 6).
    pass


def is_uuid(wert) -> bool:
    # Nur UUID-Form darf in SET LOCAL landen (Injection-Guard).
    if not wert:
        return False
    try:
        uuid.UUID(str(wert))
    except (ValueError, AttributeError, TypeError):
        return False
    return True


def get_current_tenant() -> str:
    # Vom Request-Middleware-Wiring gesetzter Mandant (current_tenant.set
    # am Request-Start; der FastAPI Dependency setzt ihn aus dem JWT).
    return _current_tenant.get()


def set_current_tenant(tenant_id: str) -> None:
    _current_tenant.set(str(tenant_id or ""))


def _set_tenant_local(cursor, tenant_id: str) -> None:
    # WICHTIG: SET LOCAL (nicht SET!) - der Geltungsbereich endet mit der
    # Transaktion. Mit Connection-Pooling wuerde ein plain SET den
    # Tenant-Kontext an die gepoolte Connection nageln und der naechste
    # Nutzer derselben Connection fremde Daten sehen (Saeule 6).
    cursor.execute("SET LOCAL app.current_tenant = %s", (tenant_id,))


def install_rls(engine) -> None:
    # Engine-Event: vor dem ersten Statement einer Transaktion den
    # Tenant-Kontext an der Connection setzen (SET LOCAL gilt fuer die
    # gesamte Transaktion). conn.info-Cache verhindert Dopplungen
    # innerhalb derselben Transaktion.

    @event.listens_for(engine, "before_cursor_execute", insert=True)
    def _rls_inject(conn, cursor, statement, parameters, context,
                    executemany):
        tenant_id = get_current_tenant()
        if not is_uuid(tenant_id):
            raise RlsError(
                "RLS: kein gueltiger Tenant-Kontext (Mandanten-Tabellen: "
                + ", ".join(TENANT_TABLES) + ")")
        if not conn.info.get("_rls_tenant_set"):
            _set_tenant_local(cursor, str(tenant_id))
            conn.info["_rls_tenant_set"] = True


def apply_tenant_filter(query, model, current_tenant: str):
    # Defense in depth (Saeule 6 Query-Filter): der ORM-Filter schraenkt
    # sichtbar ein, die RLS-Policy schuetzt hart am SQL-Statement.
    if not is_uuid(current_tenant):
        raise RlsError("RLS: tenant_id ist keine UUID: %r" % (current_tenant,))
    return query.filter(model.tenant_id == current_tenant)
'''


def render_listener(datenmodell_ref: str, datenmodell_title: str,
                    tables: list[str], policy_name: str = POLICY_NAME) -> str:
    """SQLAlchemy-Listener-Modul fuer die generierte App (src/db/rls.py)."""
    safe_tables = [_identifier(t) for t in tables]
    import json as _json
    return (
        _LISTENER_TEMPLATE
        .replace("{{ dm_ref }}", str(datenmodell_ref or ""))
        .replace("{{ dm_title }}", str(datenmodell_title or ""))
        .replace("{{ ten_setting }}", TENANT_SETTING)
        .replace("{{ policy_name }}", _identifier(policy_name))
        .replace("{{ tabellen_json }}",
                 _json.dumps(safe_tables).replace("[", "(").replace("]", ")"))
    )


def query_filter_examples(entities: list[dict]) -> list[dict]:
    """Defense-in-depth Query-Filter-Codebausteine pro Tenant-Entity."""
    beispiele: list[dict] = []
    for entity in entities:
        model = entity["name"]
        spalte = entity["tenant_column"]
        beispiele.append({
            "entity": model,
            "query_filter": (
                f"query.filter({model}.{spalte} == current_tenant)"),
            "note": ("Doppel-Mapping: ORM-Filter (sichtbar) + RLS-Policy "
                     "(hart am Statement) - Defense in depth, Saeule 6."),
        })
    return beispiele


# --------------------------------------------------------------------------
# Oeffentliche Generator-API
# --------------------------------------------------------------------------

def _validate_python(path: str, code: str) -> None:
    try:
        ast.parse(code)
    except SyntaxError as error:
        raise RlsGenerationError(
            f"generated {path} is not valid Python: {error.msg}") from error


def generate_rls_policies(datenmodell_node, *,
                          policy_name: str = POLICY_NAME) -> dict:
    """RLS-Artefakte fuer ein datenmodell erzeugen (Saeule 6).

    Returns dict mit:
    - tables      : Tenant-Tabellen (slugifizierte Entity-Namen)
    - policies    : [{table, policy_name, using, with_check}]
    - sql         : volles SQL-Skript (rls_policies.sql)
    - listener    : Python-Code (src/db/rls.py, SET LOCAL-Injection)
    - query_filters: ORM-Bausteine (defense in depth)
    - warnings    : SET LOCAL vs SET etc.
    """
    entities = collect_tenant_entities(datenmodell_node)
    sql = render_rls_script(entities, policy_name)
    listener = render_listener(
        node_id(datenmodell_node) or "dm",
        node_title(datenmodell_node) or "",
        [entity["table"] for entity in entities], policy_name)
    _validate_python("src/db/rls.py", listener)
    policies = [{
        "table": entity["table"],
        "policy_name": policy_name,
        "tenant_column": entity["tenant_column"],
        "using": (f"({entity['tenant_column']} = "
                  f"current_setting('{TENANT_SETTING}')::uuid)"),
        "with_check": (f"({entity['tenant_column']} = "
                       f"current_setting('{TENANT_SETTING}')::uuid)"),
    } for entity in entities]
    return {
        "tenant_entities": [
            {"name": entity["name"], "table": entity["table"],
             "tenant_column": entity["tenant_column"]}
            for entity in entities],
        "tables": [entity["table"] for entity in entities],
        "policies": policies,
        "sql": {"src/db/rls_policies.sql": sql} if policies else {},
        "listener": {"src/db/rls.py": listener} if policies else {},
        "query_filters": query_filter_examples(entities),
        "warnings": [
            "SET LOCAL (nicht SET) fuer den Tenant-Kontext - mit "
            "Connection-Pooling wuerde ein plain SET fremde Daten "
            "exponieren (Saeule 6).",
            "RLS-Policies gelten pro Tabelle nach ENABLE + FORCE; der "
            "Tenant-Kontext kommt pro Transaktion aus dem JWT-Dependency.",
        ],
        "note": ("tenant=True Feld-Metadaten reichen - keine manuelle "
                 "Implementierung noetig (konzept Saeule 6)."),
    }
