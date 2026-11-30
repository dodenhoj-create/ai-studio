# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Email-Versand via Gmail API (OAuth — dodenhoj@gmail.com).

Verwendet die GOOGLE_OPENCLAW_* Credentials (dodenhoj@gmail.com),
da diese Gmail-Scope haben und funktionieren.

Token-Refresh passiert automatisch beim Erstellen des MailClient.
Die Credentials werden aus ENV-Variablen gelesen, die dem Container
mitgegeben werden müssen (docker-compose .env).
"""
import base64
import json
import os
import urllib.parse
import urllib.request


class MailFehler(Exception):
    pass


def _refresh_token() -> str:
    """Access Token aus Refresh Token holen."""
    cid = os.environ.get("GMAIL_CLIENT_ID", "")
    csec = os.environ.get("GMAIL_CLIENT_SECRET", "")
    rtoken = os.environ.get("GMAIL_REFRESH_TOKEN", "")
    if not all([cid, csec, rtoken]):
        raise MailFehler("Gmail-Credentials fehlen (GMAIL_CLIENT_ID/SECRET/REFRESH_TOKEN)")

    data = urllib.parse.urlencode({
        "client_id": cid,
        "client_secret": csec,
        "refresh_token": rtoken,
        "grant_type": "refresh_token"
    }).encode()

    req = urllib.request.Request("https://oauth2.googleapis.com/token", data=data, method="POST")
    try:
        resp = urllib.request.urlopen(req, timeout=10)
        result = json.loads(resp.read())
        return result["access_token"]
    except urllib.error.HTTPError as e:
        raise MailFehler(f"Token-Refresh fehlgeschlagen: {e.code} {e.read().decode()}")


def sende_mail(to: str, subject: str, body: str,
               sender: str = "dodenhoj@gmail.com") -> str:
    """Email via Gmail API verschicken. Gibt Message-ID zurück."""
    token = _refresh_token()

    raw = f"From: {sender}\nTo: {to}\nSubject: {subject}\nContent-Type: text/plain; charset=utf-8\n\n{body}"
    encoded = base64.urlsafe_b64encode(raw.encode("utf-8")).decode("utf-8")

    payload = json.dumps({"raw": encoded}).encode("utf-8")
    req = urllib.request.Request(
        "https://gmail.googleapis.com/gmail/v1/users/me/messages/send",
        data=payload,
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        method="POST"
    )
    try:
        resp = urllib.request.urlopen(req, timeout=10)
        result = json.loads(resp.read())
        return result.get("id", "unknown")
    except urllib.error.HTTPError as e:
        raise MailFehler(f"Mail-Versand fehlgeschlagen: {e.code} {e.read().decode()}")


def sende_verifizierungs_mail(to: str, name: str, verify_token: str,
                              base_url: str = "https://ki-entwicklung.julyve.de") -> str:
    """Verifizierungs-Email mit Link verschicken."""
    link = f"{base_url}/verify?token={verify_token}"
    subject = "KI-Entwicklung: Bitte bestätige deine Email-Adresse"
    body = f"""Hallo {name},

du hast dich bei KI-Entwicklung registriert. Bitte bestätige deine
Email-Adresse, indem du den folgenden Link anklickst:

{link}

Wenn du dich nicht registriert hast, kannst du diese Email ignorieren.

— KI-Entwicklung (ki-entwicklung.julyve.de)
"""
    return sende_mail(to, subject, body)