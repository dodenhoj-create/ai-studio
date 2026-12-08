# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Routers-Paket — Template-Ordner für generierte Backends (Konzept §18.9.2).

Das KI-Entwicklung-Backend selbst ist flach (alle Router-Module liegen direkt
in `app/backend/`). Dieses Paket existiert nur als Heimat der _Template_-
Module aus den AVS-Learnings, aus denen der Code-Generator bei Access-Import
konkrete Router-Dateien instanziiert:

- `reports_template.py`          → parametrischer /api/reports-Endpoint
- `history_template.py`          → History-Tracking (Schreibseite)
- `history_browser_template.py`  → /api/history/* Browse/Detail/Summary

Das laufende Backend importiert diese Module nicht — sie sind Instruktionen
für den Generator plus direkt testbares Referenz-Verhalten.
"""