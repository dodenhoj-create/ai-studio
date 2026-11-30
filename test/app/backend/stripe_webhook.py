# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Stripe-Webhook-Handler: Empfängt Payment-Events von julyve.de.

Verarbeitet:
- checkout.session.completed: Neues Abo → User anlegen/aktualisieren mit Credits
- customer.subscription.deleted: Abo gekündigt → Credits auf 0
- customer.subscription.updated: Tier-Wechsel → Credits anpassen

Tier-Mapping (julyve.de/preise):
- Starter: EUR 49/mo → 200 Credits
- Professional: EUR 149/mo → 600 Credits
- Business: EUR 399/mo → 1800 Credits
- Enterprise: EUR 999/mo → 5000 Credits
"""
import json
import logging
import uuid
from pathlib import Path

import stripe

from . import auth
from .config import DATA_DIR

logger = logging.getLogger(__name__)

# Stripe-Konfiguration (aus .env / docker-compose environment)
STRIPE_SECRET_KEY = None  # Wird bei erstem Request geladen
STRIPE_WEBHOOK_SECRET = None


def _lade_stripe_config() -> tuple[str, str]:
    """Stripe-Keys lazy aus Environment laden."""
    global STRIPE_SECRET_KEY, STRIPE_WEBHOOK_SECRET
    if STRIPE_SECRET_KEY is None:
        import os
        STRIPE_SECRET_KEY = os.environ.get("STRIPE_SECRET_KEY", "")
        STRIPE_WEBHOOK_SECRET = os.environ.get("STRIPE_WEBHOOK_SECRET", "")
        if STRIPE_SECRET_KEY:
            stripe.api_key = STRIPE_SECRET_KEY
    return STRIPE_SECRET_KEY, STRIPE_WEBHOOK_SECRET


# Tier → Credits (EUR-Betrag als monatliches Budget)
TIER_CREDITS = {
    "starter": 200,
    "professional": 600,
    "business": 1800,
    "enterprise": 5000,
}


def verify_signature(payload: bytes, signature: str, secret: str) -> stripe.Event:
    """Stripe-Signatur verifizieren und Event parsen.

    Raises: stripe.error.SignatureVerificationError bei ungültiger Signatur.
    """
    _lade_stripe_config()
    return stripe.Webhook.construct_event(payload, signature, secret)


def _tier_aus_metadata(metadata: dict) -> str | None:
    """Tier aus Stripe-Metadata extrahieren (case-insensitive)."""
    tier = metadata.get("tier") or metadata.get("plan") or metadata.get("abo")
    if tier:
        return tier.lower().strip()
    return None


async def _erstelle_neuen_user(email: str, tier: str) -> dict:
    """Neuen User aus Stripe-Checkout anlegen (verified, random Passwort)."""
    credits = TIER_CREDITS.get(tier, 200)
    zufalls_passwort = str(uuid.uuid4())
    user = {
        "id": str(uuid.uuid4()),
        "name": email.split("@")[0],  # Platzhalter, kann User später ändern
        "email": email,
        "passwort_hash": auth._hash_passwort(zufalls_passwort),
        "rolle": "editor",
        "verified": True,  # Stripe-Kunden sind automatisch verifiziert
        "created_at": __import__("time").strftime("%Y-%m-%dT%H:%M:%S"),
        "subscription": {
            "tier": tier,
            "credits_total": credits,
            "credits_remaining": credits,
            "status": "active",
        },
    }
    if auth._pg_aktiv():
        user = await auth.pg_user_speichern(user)
    else:
        users = auth._lade_users()
        users.append(user)
        auth._schreibe_users(users)
    logger.info("Neuer User via Stripe angelegt: %s (tier=%s, credits=%d)",
                email, tier, credits)
    return user


async def _aktualisiere_user_subscription(user_id: str, tier: str,
                                         status: str) -> dict:
    """Bestehenden User: Subscription-Daten aktualisieren.

    Gap §4.11.6: Bei Downgrade werden Rest-Credits geschützt:
    credits_remaining = max(verbleibende_credits, neue_tier_credits)
    Bei Upgrade wird auf den neuen vollen Tier-Wert gesetzt.
    """
    new_credits = TIER_CREDITS.get(tier, 0)
    if auth._pg_aktiv():
        bestehend = await auth._pg_finde_user_by_id(user_id)
        if bestehend is None:
            raise ValueError(f"User nicht gefunden: {user_id}")
        old_tier = (bestehend.get("subscription") or {}).get("tier", "kostenlos")
        old_remaining = (bestehend.get("subscription") or {}).get(
            "credits_remaining", 0)
        old_tier_credits = TIER_CREDITS.get(old_tier, 20)
        if new_credits < old_tier_credits:
            final_credits = max(old_remaining, new_credits)
        else:
            final_credits = new_credits
        subscription = {
            "tier": tier,
            "credits_total": new_credits,
            "credits_remaining": final_credits,
            "status": status,
        }
        aktualisiert = await auth.update_user_felder(
            user_id, {"subscription": subscription})
        logger.info("User %s Subscription aktualisiert (PG): tier=%s status=%s",
                    user_id, tier, status)
        return aktualisiert
    users = auth._lade_users()
    for u in users:
        if u["id"] == user_id:
            old_tier = u.get("subscription", {}).get("tier", "kostenlos")
            old_remaining = u.get("subscription", {}).get("credits_remaining", 0)
            # Downgrade: Rest-Credits schützen, Upgrade: volles Reset
            old_tier_credits = TIER_CREDITS.get(old_tier, 20)
            if new_credits < old_tier_credits:
                # Downgrade — User behält seine Rest-Credits, mindestens aber den neuen Tier-Wert
                final_credits = max(old_remaining, new_credits)
            else:
                # Upgrade oder gleich — volles Reset auf neuen Tier
                final_credits = new_credits
            u["subscription"] = {
                "tier": tier,
                "credits_total": new_credits,
                "credits_remaining": final_credits,
                "status": status,
            }
            auth._schreibe_users(users)
            logger.info("User %s Subscription aktualisiert: tier=%s status=%s",
                        user_id, tier, status)
            return u
    raise ValueError(f"User nicht gefunden: {user_id}")


async def handle_event(event: stripe.Event) -> dict:
    """Stripe-Event verarbeiten. Gibt Status-Dict zurück."""
    _lade_stripe_config()
    typ = event.type
    data = event.data.object

    logger.info("Stripe-Event empfangen: %s (id=%s)", typ, event.id)

    if typ == "checkout.session.completed":
        return await _handle_checkout_completed(data)
    elif typ == "customer.subscription.deleted":
        return await _handle_subscription_deleted(data)
    elif typ == "customer.subscription.updated":
        return await _handle_subscription_updated(data)
    else:
        logger.info("Unbehandeltes Stripe-Event: %s", typ)
        return {"status": "ignoriert", "grund": f"Event-Typ {typ} nicht behandelt"}


async def _handle_checkout_completed(session: dict) -> dict:
    """Neues Abo abgeschlossen: User anlegen oder aktualisieren."""
    email = session.get("customer_email") or session.get("customer_details", {}).get("email")
    if not email:
        logger.error("checkout.session.completed ohne customer_email")
        return {"status": "fehler", "grund": "Keine Email im Event"}

    metadata = session.get("metadata", {})
    tier = _tier_aus_metadata(metadata)
    if not tier:
        # Fallback: aus amount_total schätzen (EUR in Cent)
        amount = session.get("amount_total", 0)
        if amount >= 99900:
            tier = "enterprise"
        elif amount >= 39900:
            tier = "business"
        elif amount >= 14900:
            tier = "professional"
        else:
            tier = "starter"
        logger.info("Tier aus amount_total %d abgeleitet: %s", amount, tier)

    # Multi-Tenant Phase 3 (Task 3.2): Checkout aus der Workspace-Billing-UI
    # trägt metadata.workspace_id → Upgrade läuft auf WORKSPACE-Ebene
    # (Credits sind workspace-global, Konzept §6). customer/subscription-IDs
    # werden am Workspace persistiert (Portal-Link braucht customer_id).
    ws_id_meta = str(metadata.get("workspace_id") or "")
    if ws_id_meta and auth._pg_aktiv():
        try:
            from . import database as _db
            ws = await _db.workspace_tier_setzen(
                ws_id_meta, tier, tier_status="active",
                credits_total=TIER_CREDITS.get(tier),
                stripe_customer_id=str(session.get("customer") or ""),
                stripe_subscription_id=str(session.get("subscription") or ""))
            if ws is not None:
                logger.info(
                    "Workspace-%s upgraded auf %s (Checkout, metadata.ws_id)",
                    ws_id_meta[:8], tier)
                return {"status": "workspace_aktualisiert",
                        "workspace_id": ws_id_meta, "tier": tier,
                        "credits_total": ws.get("credits_total")}
            logger.warning(
                "checkout.session.completed mit workspace_id=%s, aber "
                "Workspace nicht gefunden — Fall auf User-Ebene", ws_id_meta[:8])
        except Exception as e:  # noqa: BLE001 — Webhook darf nicht 500n
            logger.warning(
                "Workspace-Upgrade fehlgeschlagen (ws=%s): %s — "
                "Fallback auf User-Ebene", ws_id_meta[:8], e)

    # User suchen oder anlegen
    bestehend = await auth.get_user_by_email(email)
    if bestehend:
        user = await _aktualisiere_user_subscription(
            bestehend["id"], tier, "active")
        # Task 1.4 (Multi-Tenant Phase 1): Bestehende User bekommen bei
        # Checkout einen Workspace, wenn sie noch keinen haben (Invite-
        # Flow-Nachzieher + Legacy-Registrierungen vor Phase 1).
        workspace_status = await _kopple_workspace_an_user(
            user, tier="starter", tier_status="trial")
        return {"status": "aktualisiert", "user_id": user["id"],
                "tier": tier, "workspace": workspace_status}
    else:
        user = await _erstelle_neuen_user(email, tier)
        # Task 1.4: Neuer Stripe-User → Workspace + Schema + Owner-Membership
        ws = await auth._erstelle_workspace_fuer_user(user["id"])
        return {"status": "erstellt", "user_id": user["id"], "tier": tier,
                "workspace": ({"id": ws["id"], "schema_name": ws["schema_name"]}
                              if ws else {"status": "fehlgeschlagen"})}


async def _kopple_workspace_an_user(user: dict, tier: str,
                                    tier_status: str) -> dict:
    """Workspace für User koppeln/aktualisieren (Task 1.4).

    - Kein Workspace vorhanden: Workspace + Schema + Owner-Membership erstellen.
    - Workspace vorhanden: tier/credits via Stripe-Upgrade aktualisieren.
    """
    try:
        from . import database as _db
        existing = await _db.workspace_memberships_eines_users(user["id"])
        if existing:
            return {"status": "vorhanden",
                    "workspace_id": existing[0]["workspace_id"]}
        ws = await auth._erstelle_workspace_fuer_user(user["id"])
        if ws is None:
            return {"status": "fehlgeschlagen"}
        return {"status": "erstellt", "workspace_id": ws["id"],
                "schema_name": ws["schema_name"]}
    except Exception as e:  # noqa: BLE001 — Webhook darf nicht 500n
        logger.warning("Workspace-Kopplung für %s fehlgeschlagen: %s",
                       user.get("id"), e)
        return {"status": "fehlgeschlagen"}


async def _handle_subscription_deleted(subscription: dict) -> dict:
    """Abo gekündigt: Credits auf 0, Status auf cancelled."""
    customer_id = subscription.get("customer")
    # Email über Stripe-Customer-Objekt holen (falls vorhanden)
    # Für MVP: Metadata oder customer_email aus subscription nutzen
    email = subscription.get("metadata", {}).get("email")
    if not email:
        logger.warning("subscription.deleted ohne Email, customer=%s", customer_id)
        return {"status": "fehler", "grund": "Keine Email im Event"}

    user = await auth.get_user_by_email(email)
    if not user:
        logger.warning("User nicht gefunden für subscription.deleted: %s", email)
        return {"status": "fehler", "grund": f"User nicht gefunden: {email}"}

    # Task 1.4 (Multi-Tenant Phase 1): Workspace read-only stellen
    # (tier_status=canceled, credits_remaining=0 — Konzept §9.2).
    # MT Phase 4 (t_e65fd7d6): workspace_cancel_setzen setzt ZUSÄTZLICH
    # canceled_at (Schonfrist-Anfang, idempotent via COALESCE) — Basis für die
    # 90-Tage-Pipeline + Reminder-Kette. Tag-1-Mail direkt hier (Konzept §9.3
    # Punkt 3: Tag 1 = "Abo gekündigt"); Mail-Fehler blockieren den Webhook nicht.
    ws_status = None
    try:
        from . import database as _db
        memberships = await _db.workspace_memberships_eines_users(user["id"])
        if memberships:
            ws_id = memberships[0]["workspace_id"]
            cancel_info = await _db.workspace_cancel_setzen(ws_id)
            if cancel_info is not None:
                _db._ro_cache_leeren(ws_id)
                ws_status = {"workspace_id": ws_id, "tier_status": "canceled"}
                logger.info("Workspace %s read-only gestellt (canceled)", ws_id)
                # Tag-1-Reminder (einmalig via lifecycle_mails-Registrierung)
                try:
                    from . import lifecycle as _lc
                    await _lc.sende_tag1_mail(ws_id, cancel_info)
                except Exception as mail_err:  # noqa: BLE001
                    logger.warning("Tag-1-Mail (ws=%s) fehlgeschlagen: %s",
                                   ws_id[:8], mail_err)
    except Exception as e:  # noqa: BLE001 — Webhook darf nicht 500n
        logger.warning("Workspace-Cancel für %s fehlgeschlagen: %s",
                       user.get("id"), e)

    if auth._pg_aktiv():
        await auth.update_user_felder(user["id"], {"subscription": {
            **(user.get("subscription") or {}),
            "status": "cancelled",
            "credits_remaining": 0,
        }})
        logger.info("User %s Subscription gekündigt (PG)", user["id"])
        return {"status": "gekündigt", "user_id": user["id"]}
    users = auth._lade_users()
    for u in users:
        if u["id"] == user["id"]:
            if "subscription" in u:
                u["subscription"]["status"] = "cancelled"
                u["subscription"]["credits_remaining"] = 0
            auth._schreibe_users(users)
            logger.info("User %s Subscription gekündigt", user["id"])
            return {"status": "gekündigt", "user_id": user["id"]}

    return {"status": "fehler", "grund": "User nicht in Liste gefunden"}


async def _handle_subscription_updated(subscription: dict) -> dict:
    """Abo geändert (Tier-Upgrade/Downgrade)."""
    email = subscription.get("metadata", {}).get("email")
    if not email:
        logger.warning("subscription.updated ohne Email")
        return {"status": "fehler", "grund": "Keine Email im Event"}

    metadata = subscription.get("metadata", {})
    tier = _tier_aus_metadata(metadata)
    if not tier:
        tier = "starter"  # Fallback

    user = await auth.get_user_by_email(email)
    if not user:
        return {"status": "fehler", "grund": f"User nicht gefunden: {email}"}

    user = await _aktualisiere_user_subscription(user["id"], tier, "active")
    # Task 1.4 (Multi-Tenant Phase 1): tier + credits auf den Workspace
    # spiegeln (Konzept §9.3: Keine Schema-Aenderung, nur Registry-Update).
    ws_status = {"status": "kein-workspace"}
    try:
        from . import database as _db
        memberships = await _db.workspace_memberships_eines_users(user["id"])
        if memberships:
            ws_id = memberships[0]["workspace_id"]
            credits = TIER_CREDITS.get(tier, 200)
            con = await _db._meta_conn()
            try:
                await con.execute(
                    "UPDATE julyve_enterprise.workspaces SET tier = $2, "
                    "tier_status = 'active', credits_total = $3, "
                    "credits_remaining = $3, updated_at = now() "
                    "WHERE id = $1 AND deleted_at IS NULL",
                    __import__("uuid").UUID(ws_id), tier, credits)
            finally:
                await con.close()
            ws_status = {"status": "aktualisiert", "workspace_id": ws_id,
                         "tier": tier, "credits": credits}
    except Exception as e:  # noqa: BLE001 — Webhook darf nicht 500n
        logger.warning("Workspace-Tier-Update für %s fehlgeschlagen: %s",
                       user.get("id"), e)
        ws_status = {"status": "fehlgeschlagen"}
    return {"status": "aktualisiert", "user_id": user["id"], "tier": tier,
            "workspace": ws_status}
