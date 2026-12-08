# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Import-Router: Konsolidierung der RE-Analyse-Fragmente (t_2610834f).

Der Konsolidierungs-Endpoint gehoert zur Import-Familie (RE-Pipeline):
alle RE-Phasen legen fragmentierte Analyse-Objekte unter die Wurzel; dieser
Router liest alle Nachkommen, gruppiert sie nach Typ und laesst das
Gesamtkonzept (EIN konzept-Knoten) erzeugen - Details in `konsolidierung.py`.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException

from .. import konsolidierung, storage

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api/import", tags=["import"])


@router.post("/{wurzel_id}/konsolidieren", status_code=202)
def post_import_konsolidieren(wurzel_id: str) -> dict:
    """Gesamtkonzept aus allen RE-Analyse-Fragmenten konsolidieren.

    Liest ALLE Nachkommen der Wurzel, gruppiert sie nach Typ und beauftragt
    im Hintergrund-Thread (202, laengerer LLM-Call) Sidecar oder LLM mit der
    Konsolidierung. Das Ergebnis wird als EIN konzept-Knoten unter der
    Wurzel angelegt (DB-Index + Dateisystem); der Fortschritt ist am
    Wurzel-Objekt lesbar: `data.konsolidierung_status` (gestartet/fertig/
    fehler) und `data.konsolidierung_konzept_id`.
    """
    try:
        storage.lade_objekt(wurzel_id)
    except storage.ObjektNichtGefunden:
        raise HTTPException(404, f"Objekt nicht gefunden: {wurzel_id}")

    gruppe = konsolidierung.sammle_fragmente(wurzel_id)
    anzahl = sum(len(v) for v in gruppe.values())
    if anzahl == 0:
        raise HTTPException(
            422, "Keine Analyse-Fragmente unter der Wurzel - erst RE-Import "
                 "und Analyse durchfuehren")
    ergebnis = konsolidierung.starte_konsolidierung(wurzel_id)
    log.info("[konsolidieren] %s: %d Fragmente in %d Typen, Status=%s",
             wurzel_id, anzahl, len(gruppe), ergebnis["status"])
    return {
        "wurzel_id": wurzel_id,
        "status": ergebnis["status"],
        "fragmente": anzahl,
        "fragmente_pro_typ": {t: len(v) for t, v in gruppe.items()},
    }
