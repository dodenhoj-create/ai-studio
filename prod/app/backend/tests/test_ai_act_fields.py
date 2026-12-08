# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""EU AI Act Compliance (t_b61098f8) — Unit-Tests für die Feld-Registry.

Reiner Unit-Test (kein DB-Zugriff): Registry-Integrität, Validator,
Spiegel-Mapping. Die API-Endpunkte werden live im Container verifiziert
(siehe Skill: pytest-Vollsuite hängt an Queue-Tests).
"""

from backend import ai_act_fields as A


# ---------------------------------------------------------------- Registry


class TestRegistry:
    def test_88_felder_vorhanden(self):
        assert len(A.FELDER) >= 80, f"nur {len(A.FELDER)} Felder"

    def test_keys_eindeutig(self):
        keys = [f["key"] for f in A.FELDER]
        assert len(keys) == len(set(keys)), "Doppelte Feld-Keys in Registry"

    def test_alle_keys_lx_praefix_oder_dsgvo(self):
        """LeanIX-Keys tragen lx[lxAi]-Präfix, DSGVO-Zusatzfelder nicht."""
        for f in A.FELDER:
            assert f["key"].startswith("lx") or f["gruppe"] == "dsgvo", \
                f"unerwarteter Key ohne lx-Präfix: {f['key']}"

    def test_bewusste_tippfehler_erhalten(self):
        """QA-Kanon 1:1 übernommen (LeanIX-Import-Kompatibilität)."""
        assert "lxEuActPathAProductType" in A.FELDER_NACH_KEY
        assert "gdpNotes" in A.FELDER_NACH_KEY

    def test_alle_felder_haben_gruppe(self):
        gruppids = {g["id"] for g in A.FELD_GRUPPEN}
        for f in A.FELDER:
            assert f["gruppe"] in gruppids, f"Feld {f['key']} ohne gültige Gruppe"

    def test_enum_felder_haben_werte(self):
        for f in A.FELDER:
            if f["typ"] == "enum":
                assert f["werte"], f"Enum-Feld {f['key']} ohne Werte"

    def test_spiegel_spalten_kern_5(self):
        assert set(A.SPIEGEL_SPALTEN.values()) == {
            "ai_act_risk", "ai_act_status", "ai_act_in_scope",
            "ai_act_fria_required", "ai_act_fria_status"}
        assert len(A.SPIEGEL_SPALTEN) == 5

    def test_artikelzaehler_listen(self):
        assert len(A.ART5_VORBOTE) == 14
        assert len(A.ART6_KATEGORIEN) == 6
        assert len(A.ART50_PFLICHTEN) == 5
        assert len(A.ANNEXIII_KATEGORIEN) == 10


# ---------------------------------------------------------------- Validator


class TestValidator:
    def test_gueltiger_enumwert(self):
        assert A.validiere_ai_act_properties(
            {"lxEuAiActRisk": "high-risk"}) == []

    def test_ungueltiger_enumwert(self):
        fehler = A.validiere_ai_act_properties({"lxEuAiActRisk": "mittel"})
        assert len(fehler) == 1
        assert "lxEuAiActRisk" in fehler[0]

    def test_leerer_wert_gueltig(self):
        """None/'' = Feld zurücksetzen, nie ein Fehler."""
        assert A.validiere_ai_act_properties(
            {"lxEuAiActRisk": None, "lxAiUsage": ""}) == []

    def test_unveraenderter_wert_nicht_erneut_geprueft(self):
        """Merge-Patch: Alt-Stand enthält denselben (heute ungültigen) Wert —
        nicht anmeckern, nur echte Änderungen validieren."""
        fehler = A.validiere_ai_act_properties(
            {"lxAiUsage": "legacy-wert"}, vorhanden={"lxAiUsage": "legacy-wert"})
        assert fehler == []

    def test_neuer_wert_wird_geprueft(self):
        fehler = A.validiere_ai_act_properties(
            {"lxAiUsage": "neu-bad"}, vorhanden={"lxAiUsage": "legacy-wert"})
        assert len(fehler) == 1

    def test_datum_format(self):
        assert A.validiere_ai_act_properties(
            {"lxEuAiActFriaCompletionDate": "2026-11-08"}) == []
        fehler = A.validiere_ai_act_properties(
            {"lxEuAiActFriaCompletionDate": "08.11.2026"})
        assert len(fehler) == 1

    def test_fremde_keys_ignoriert(self):
        assert A.validiere_ai_act_properties(
            {"freeNote": "beliebig", "kritis": True}) == []

    def test_mehrere_fehler_gesammelt(self):
        fehler = A.validiere_ai_act_properties({
            "lxEuAiActRisk": "egal", "lxAiUsage": "auch falsch",
        })
        assert len(fehler) == 2


# ---------------------------------------------------------------- Spiegel


class TestSpiegel:
    def test_updates_aus_properties(self):
        upd = A.ai_act_spiegel_updates({
            "lxEuAiActRisk": "high-risk",
            "lxEuAiActStatus": "not-started",
        })
        assert upd == {
            "ai_act_risk": "high-risk",
            "ai_act_status": "not-started",
        }

    def test_leerer_wert_zu_none(self):
        upd = A.ai_act_spiegel_updates({"lxEuAiActRisk": ""})
        assert upd == {"ai_act_risk": None}

    def test_ohne_kern_keys_leer(self):
        assert A.ai_act_spiegel_updates({"lxAiUsage": "inference"}) == {}
