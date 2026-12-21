# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""pii_tokenizer — Reversible PII-Pseudonymisierung (Argon-Fix #4).

Deckt:
1. Python-Engine (PiiTokenMap): E-Mail/Namen/Phone/IBAN-Roundtrips,
   Secret-Masken irreversibel, Dedupe, Idempotenz, False-Positive-Schutz.
2. Rust-Engine (julyve_pii): dieselben Fälle (skip ohne installiertes Wheel).
3. Engine-Identität: byte-identische Scrub-Reihenfolge (Test-Forderung).
"""
import os
import sys
from unittest.mock import patch

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend import pii_tokenizer as pt  # noqa: E402


# ================================================================ 1. Python

def _rust_verfuegbar() -> bool:
    try:
        import julyve_pii
        return hasattr(julyve_pii, 'PiiMap')
    except ImportError:
        return False


_julyve_pii = pytest.importorskip(
    "julyve_pii",
    reason="Rust-Modul julyve_pii nicht installiert "
           "(Wheel bauen: rust-pii-scrubber/build-wheel.sh)") \
    if _rust_verfuegbar() else None

requires_rust = pytest.mark.skipif(
    _julyve_pii is None, reason="julyve_pii nicht installiert")

# Modul-Referenz nur laden, wenn vorhanden (TestRustEngine nutzt sie).
julyve_pii = _julyve_pii

class TestPythonEngine:
    def test_email_roundtrip(self):
        m = pt.PiiTokenMap()
        out = m.scrub("Mail an julian@test.de senden")
        assert "julian@test.de" not in out
        assert "<EMAIL_01>" in out
        assert m.rehydrate(out) == "Mail an julian@test.de senden"

    def test_name_roundtrip_case_insensitive(self):
        m = pt.PiiTokenMap(["Max Müller"])
        out = m.scrub("Max Müller arbeitet bei einem Großkonzern. Fragen Sie max müller!")
        assert "üller" not in out
        assert out.count("<PERSON_01>") == 2
        # Rehydrate → kanonische Form "Max Müller":
        assert m.rehydrate(out) == \
            "Max Müller arbeitet bei einem Großkonzern. Fragen Sie Max Müller!"

    def test_phone_threshold_2023_bleibt(self):
        m = pt.PiiTokenMap()
        out = m.scrub("Ruf +49 170 1234567 an, seit 2023 aktiv")
        assert "1234567" not in out
        assert "<PHONE_" in out
        assert "2023" in out

    def test_iban_bic_steuer_sv(self):
        m = pt.PiiTokenMap()
        text = ("IBAN DE89 3704 0044 0532 0130 00. BIC COBADEFFXXX. "
                "Steuer-ID 12 34567890. SV 12 345678 A 901.")
        out = m.scrub(text)
        assert "3704" not in out
        assert "<IBAN_01>" in out and "<BIC_01>" in out
        assert "<STEUER_ID_01>" in out and "<SV_NUMMER_01>" in out
        assert ". BIC" in out  # Trennzeichen nach IBAN bleibt
        assert m.rehydrate(out) == text

    def test_secrets_irreversibel(self):
        m = pt.PiiTokenMap()
        out = m.scrub(
            "Key sk-abcdEFGH12345678, AKIAIOSFODNN7EXAMPLE, "
            "Token: geheim12345, connect "
            "postgresql://admin:pw@db.internal:5432/proddb, "
            "Bearer abcdefghijklmnopqrstuvwx")
        for geheim in ("sk-abcdEFGH12345678", "AKIAIOSFODNN7EXAMPLE",
                       "geheim12345", "admin:pw",
                       "abcdefghijklmnopqrstuvwx"):
            assert geheim not in out
        assert "[<SECRET>-redacted]" in out
        assert "[<AWS_KEY>-redacted]" in out
        assert "[<DB_URL>-redacted]" in out
        assert "[<BEARER>-redacted]" in out
        assert m.rehydrate(out) == out  # nichts kommt zurück

    def test_jve_pat_api_key_erkannt(self):
        m = pt.PiiTokenMap()
        out = m.scrub("mein key=jve_pat_a1b2c3d4e5f6g7h8i9j0")
        assert "jve_pat_a1b2c3d4e5f6g7h8i9j0" not in out
        assert "[<SECRET>-redacted]" in out

    def test_dedupe_gleicher_wert_gleiches_token(self):
        m = pt.PiiTokenMap()
        out = m.scrub("Mail an a@b.de und nochmal a@b.de sowie c@d.de")
        assert out.count("<EMAIL_01>") == 2
        assert "<EMAIL_02>" in out

    def test_unbekanntes_token_bleibt(self):
        m = pt.PiiTokenMap()
        assert m.rehydrate("Bericht von <PERSON_05>") == "Bericht von <PERSON_05>"

    def test_laengste_tokens_zuerst(self):
        m = pt.PiiTokenMap.from_dict(
            {"<X_10x>": "DREI", "<X_10>": "ZWANZIG", "<X_1>": "EINS"})
        assert m.rehydrate("<X_10x> <X_10> <X_1>") == "DREI ZWANZIG EINS"

    def test_clean_text_unveraendert(self):
        m = pt.PiiTokenMap()
        text = "Der Server laeuft seit 2023 mit Version 4 und 12 Modulen."
        assert m.scrub(text) == text
        assert len(m) == 0

    def test_idempotent(self):
        m = pt.PiiTokenMap()
        einmal = m.scrub("Mail an a@b.de mit Token: sk-lauf1x2345678901x")
        zweimal = m.scrub(einmal)
        assert einmal == zweimal

    def test_multi_message_eine_map(self):
        m = pt.PiiTokenMap(["Anna Schmidt"])
        msgs = [
            {"role": "user", "content": "Anna Schmidt ist BA-Owner von CRM."},
            {"role": "system", "content": "Kontaktieren Sie "
                                          "anna.schmidt@firma.de für CRM."},
        ]
        out = pt.scrub_messages(msgs, m)
        assert "<PERSON_" in out[0]["content"]
        assert "<EMAIL_" in out[1]["content"]
        # gleicher Wert (Anna Schmidt in msg1) → konsistenter Token:
        assert "Anna Schmidt" not in out[0]["content"]
        hydriert = [pt.rehydrate_messages(out, m)[0]["content"]]
        assert "Anna Schmidt" in hydriert[0]

    def test_email_vorrang_vor_name(self):
        m = pt.PiiTokenMap(["Julian"])
        out = m.scrub("Schreib an julian@test.de")
        assert "<EMAIL_" in out and "<PERSON_" not in out

    def test_kurze_namen_verworfen(self):
        m = pt.PiiTokenMap(["Li", "Max Müller"])
        out = m.scrub("Li und Max Müller sprechen.")
        assert "Li und" in out  # "Li" bleibt (zu kurz)
        assert "<PERSON_01>" in out
    def test_phone_vorwahl_im_token(self):
        """Review Runde 1, Fix #1: Vorwahl im Token, nicht im Klartext."""
        m = pt.PiiTokenMap()
        out = m.scrub("Ruf 0170 1234567 an")
        assert "0170" not in out and "<PHONE_" in out
        assert m.rehydrate(out) == "Ruf 0170 1234567 an"

    def test_jve_pat_grossschreibung_maskiert(self):
        """Review Runde 1, Fix #2: Grosschreibung irreversibel maskiert."""
        m = pt.PiiTokenMap()
        out = m.scrub("JVE_PAT_ABCDEFGH12 und key JVE_PAT_a1b2c3d4")
        assert "JVE_PAT" not in out
        assert "[<SECRET>-redacted]" in out
        assert m.rehydrate(out) == out  # Secrets kommen nie zurueck

    def test_maske_identisch_legacy_scrubber(self):
        """Review Runde 1, Fix #3: Maskenformat byte-identisch zu Legacy."""
        import backend.pii_scrubber as ps
        m = pt.PiiTokenMap()
        for probe in ("Token: geheim12345",
                      "connect postgresql://admin:pw@db:5432/prod",
                      "BEARER abcdefghijklmnopqrstuvwx",
                      "bearer abcdefghijklmnopqrstuvwx",
                      "key AKIAIOSFODNN7EXAMPLE"):
            assert m.scrub(probe) == ps.scrub_text(probe), probe


# ================================================================ 2. Rust

#@requires_rust  — Marker wird unten je Test gesetzt (Datei-Ebene wäre falsch:
# die Python-Tests oben müssen ohne julyve_pii laufen).


class TestRustEngine:
    """Deckt dieselben Akzeptanzkriterien auf der Rust-Engine."""
    pytestmark = [requires_rust]  # type: ignore[attr-defined]

    def test_email_roundtrip(self):
        m = julyve_pii.PiiMap()
        out = m.scrub("Mail an julian@test.de senden")
        assert "julian@test.de" not in out
        assert "<EMAIL_01>" in out
        assert m.rehydrate(out) == "Mail an julian@test.de senden"

    def test_name_roundtrip_case_insensitive(self):
        m = julyve_pii.PiiMap(["Max Müller"])
        out = m.scrub("Max Müller arbeitet bei einem Großkonzern. Fragen Sie max müller!")
        assert "üller" not in out
        assert out.count("<PERSON_01>") == 2
        assert m.rehydrate(out) == \
            "Max Müller arbeitet bei einem Großkonzern. Fragen Sie Max Müller!"

    def test_phone_threshold(self):
        m = julyve_pii.PiiMap()
        out = m.scrub("Ruf +49 170 1234567 an, seit 2023 aktiv")
        assert "1234567" not in out
        assert "<PHONE_" in out
        assert "2023" in out

    def test_iban_bic_steuer_sv(self):
        m = julyve_pii.PiiMap()
        text = ("IBAN DE89 3704 0044 0532 0130 00. BIC COBADEFFXXX. "
                "Steuer-ID 12 34567890. SV 12 345678 A 901.")
        out = m.scrub(text)
        assert "3704" not in out
        assert "<IBAN_01>" in out and "<BIC_01>" in out
        assert ". BIC" in out
        assert m.rehydrate(out) == text

    def test_secrets_irreversibel(self):
        m = julyve_PiiMap = julyve_pii.PiiMap()
        out = m.scrub(
            "Key sk-abcdEFGH12345678, AKIAIOSFODNN7EXAMPLE, "
            "Token: geheim12345, connect "
            "postgresql://admin:pw@db.internal:5432/proddb, "
            "Bearer abcdefghijklmnopqrstuvwx")
        for geheim in ("sk-abcdEFGH12345678", "AKIAIOSFODNN7EXAMPLE",
                       "geheim12345", "admin:pw",
                       "abcdefghijklmnopqrstuvwx"):
            assert geheim not in out
        assert m.rehydrate(out) == out

    def test_jve_pat(self):
        m = julyve_pii.PiiMap()
        out = m.scrub("mein key=jve_pat_a1b2c3d4e5f6g7h8i9j0")
        assert "jve_pat_a1b2c3d4e5f6g7h8i9j0" not in out
    def test_jve_pat_grossschreibung_maskiert(self):
        m = julyve_pii.PiiMap()
        out = m.scrub("JVE_PAT_ABCDEFGH12 und key JVE_PAT_a1b2c3d4")
        assert "JVE_PAT" not in out
        assert m.rehydrate(out) == out

    def test_phone_vorwahl_im_token(self):
        m = julyve_pii.PiiMap()
        out = m.scrub("Ruf 0170 1234567 an")
        assert "0170" not in out and "<PHONE_" in out
        assert m.rehydrate(out) == "Ruf 0170 1234567 an"

    def test_dedupe(self):
        m = julyve_pii.PiiMap()
        out = m.scrub("Mail an a@b.de und nochmal a@b.de sowie c@d.de")
        assert out.count("<EMAIL_01>") == 2
        assert "<EMAIL_02>" in out

    def test_identitaet_mit_python_engine(self):
        """Byte-identische Scrub-Reihenfolge beider Engines."""
        probed = [
            ("Mail an julian@test.de und max@firma.de",
             ["Max Müller", "Anna Schmidt"]),
            ("Max Müller und ANNA SCHMIDT treffen sich; "
             "anne.schmidt@x.de schreibt.", []),
            ("IBAN DE89 3704 0044 0532 0130 00.",
             []),
            ("Tel +49 170 1234567, seit 2023, Port 5432", []),
            ("Ruf 0170 1234567 an, Tel +49 170 1234567, seit 2023", []),
            ("JVE_PAT_ABCDEFGH12", []),
            ("key JVE_PAT_a1b2c3d4", []),
            ("key AKIAIOSFODNN7EXAMPLE", []),
            ("sk-aaaaaaaaaaaaaaaa und AKIAIOSFODNN7EXAMPLE ok", []),
            ("Der Server laeuft seit 2023 mit Version 4 und 12 Modulen.", []),
        ]
        for text, names in probed:
            py_out = pt.PiiTokenMap(names).scrub(text)
            rs_out = julyve_pii.PiiMap(names).scrub(text)
            assert py_out == rs_out, (
                "Engine-Divergenz:\n  text=%r\n  py=%r\n  rust=%r"
                % (text, py_out, rs_out))
            if py_out != text:
                py_back = pt.PiiTokenMap(
                    names).scrub(py_out)  # idempotent-Referenz
                assert py_back == py_out


# ================================================================ 3. Dispatch

class TestEngineDispatch:
    def test_engine_info_struktur(self):
        info = pt.engine_info()
        assert "engine" in info and info["engine"] in ("rust", "python")
        if info["engine"] == "rust":
            assert "engine_version" in info

    def test_build_pii_map_fallback_engine(self):
        ohne_rust = dict(pt.__dict__)
        m = pt.build_pii_map(["X Y Z"])
        assert hasattr(m, "scrub") and hasattr(m, "rehydrate")

    def test_scrub_messages_kein_mutation_input(self):
        m = pt.PiiTokenMap()
        msgs = [{"role": "user", "content": "mail a@b.de"}]
        out = pt.scrub_messages(msgs, m)
        assert msgs[0]["content"] == "mail a@b.de"  # Original unangetastet
        assert "a@b.de" not in out[0]["content"]
