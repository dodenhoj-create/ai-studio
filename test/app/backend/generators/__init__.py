# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Code-Generatoren fuer Julyve AI Studio (konzept v009, Ebene 2 -> Code).

Aktuell:
- domain_generator.py - Domain Layer der generierten Software
  (konzept v009 12.1.1, tpl-domain Template-Bundle aus template_registry).
- interface_generator.py - Interface Layer der generierten Software
  (konzept v009 12.1.1 + 12.3.1 #7, tpl-interface Jinja2-Scaffolding:
  api.py, wiring.py, agent_router.py, optional ui/App.tsx).
- infrastructure_generator.py - Infrastructure Layer der generierten
  Software (konzept v009 12.1.1 + 12.3.1 #6, tpl-infrastructure Bundle:
  db_repos.py, cache.py, external.py).
- compliance_generator.py - Layer 0 Compliance-Module der generierten
  Software (konzept v009 12.2.1 + 12.3.1 #1, tpl-layer0-compliance
  Bundle: pii_vault.py, audit_logger.py, consent_enforcer.py,
  retention_worker.py, ai_act_metadata.py, iso_labels.py).
- operate_generator.py - Layer 3 agent-operable runtime der generierten
  Software (konzept v009 12.2.4 + 12.3.1 #4, tpl-layer3-operate Bundle:
  state_router.py, backup_router.py, heal_router.py, update_router.py,
  cve_monitor.py, capacity.py; read-only/backup vollautonom, Mutationen
  human-gated via 2-Phase-Commit).
- deploy_generator.py - Layer 2 Deployment der generierten Software
  (konzept v009 13 s12.2.3 + 12.3.1 #3, tpl-layer2-deploy Jinja2-Bundle:
  src/deploy/odds_emitter.py, idempotency.py, approval_gate.py,
  rollback.py, adapters.py; ODDS spec validated via odds_schema +
  odds_validator, translated via odds_bridge).
"""
