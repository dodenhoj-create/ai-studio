## Kapitel 08: Enterprise Dashboards (12-Spalten-Bento, ECharts 5.5, Roadmap-Status) & EU-AI-Act-Triage

### 8.1 Strategische Einordnung der Dashboards in v008 (Konzept-Überarbeitung zurückgestellt)

Gemäß der v008-Produktstrategie gilt für den Bereich **📊 Dashboards (`/w/{slug}/dashboards`)**:
- **Bestandsschutz:** Die bestehende technische Architektur (12-Spalten-Bento-Grid, Apache ECharts 5.5, `mv_workspace_dashboard_stats`, EU-AI-Act-Triage-Wizard) **bleibt vollständig erhalten und funktionsfähig** (erreichbar über das Menü `More ▾ → 📊 Dashboards` sowie per Direktlink).
- **Priorisierung:** Da neue Nutzer ab v008 im **`💬 Chat`** starten und bestehende Dashboards für den neuen Workflow (`Chat → AI Studio → Inventory → Reports/Diagrams`) inhaltlich überarbeitet werden müssen, ist das **Redesign-Konzept für Dashboards bewusst zurückgestellt** und wird erst **nach** dem vollständigen Rollout von `💬 Chat`, `⚡ AI Studio` und `📋 Inventory` umgesetzt.

### 8.2 Technische Spezifikation der bestehenden Dashboard-Engine & EU-AI-Act-Triage

1. **Einheitliche Visualisierungs-Engine:** Alle analytischen Dashboard-Widgets nutzen **Apache ECharts 5.5 (`echarts-for-react`)** in einem responsiven **12-Spalten-Bento-Grid** (Größen `XS` bis `XL`, Drag-&-Drop über `@dnd-kit/core`, persistiert in `user_dashboard_prefs`). Daten werden über die Materialized View `mv_workspace_dashboard_stats` in $< 8\text{ ms}$ geliefert.
2. **Zero-Dead-End-Prinzip & Quick-Drawer:** Jeder Klick auf ein Chart-Segment führt entweder mit exakt gesetzten Facetten-Filtern ins `📋 Inventory` (`#/w/{slug}/inventory?seal=BROKEN&type=Application`) oder öffnet direkt rechts das **480px Fact-Sheet Slide-Over-Panel**.
3. **Bereinigter Governance Activity Stream:** Das Widget `eam-activity` zeigt ausschließlich fachliche Architektur- und Governance-Ereignisse (Seal-Freigaben, Owner-Zuweisungen, Board-Entscheide, PROD-Deployments); technische Container-Logs sind in das Infrastruktur-Widget `run-env-health` getrennt.
4. **Lösung des EU-AI-Act-Compliance-Gaps (1-Klick-Triage-Wizard):**
   - Statt bei unklassifizierten Bestands-Applikationen (z. B. 346 von 354 Apps ohne `ai_owner_id`) „Keine Daten“ anzuzeigen, visualisieren die Widgets `ai-act-triage-funnel` und `ai-act-risk-pyramid` diese explizit als **orangen Grauzonen-Balken (`Unclassified`)**.
   - Über den Button **`✨ KI-gestützte Massen-Klassifizierung starten`** analysiert das Backend alle Applikationen anhand ihrer Beschreibung, `ITComponents` und `BusinessCapabilities`, schlägt im Review-Modal die Einstufung sowie den bestehenden IT-Owner als kommissarischen AI-Owner vor und schließt die Lücke per Sammel-Freigabe (`POST /api/eam/nodes/batch-patch`) in unter 15 Minuten.

---
