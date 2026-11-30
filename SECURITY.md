# Sicherheitsrichtlinie

## Sicherheitslücken melden

Wenn du eine Sicherheitslücke in Julyve AI Studio findest, melde sie bitte
verantwortungsvoll:

1. **NICHT** einen öffentlichen GitHub Issue erstellen
2. Schreibe eine E-Mail an: **info@julyve.de**
3. Beschreibe die Schwachstelle so detailliert wie möglich:
   - Welcher Teil des Codes ist betroffen?
   - Welche Schritte führen zur Ausnutzung?
   - Was ist die potenzielle Auswirkung?

## Reaktionszeit

- **Bestätigung:** innerhalb von 48 Stunden
- **Erste Bewertung:** innerhalb von 7 Tagen
- **Fix oder Mitigation:** je nach Schweregrad — kritische Lücken
  werden priorisiert behandelt

## Responsible Disclosure

Wir danken jedem, der Sicherheitslücken verantwortungsvoll meldet.
Wir verpflichten uns, keine rechtlichen Schritte gegen Forscher
einzuleiten, die in gutem Glauben handeln und:

- Nur auf Systemen testen, die ihnen gehören oder für die sie
  Erlaubnis haben
- Keine persönlichen Daten anderer Nutzer offenlegen
- Uns reasonable Zeit geben, das Problem zu beheben, bevor sie
  es öffentlich machen

## Unterstützte Versionen

| Version | Unterstützt |
|---------|-------------|
| 1.0.x   | ✅ Ja       |
| < 1.0   | ❌ Nein     |

## Sicherheitsmerkmale

Julyve AI Studio implementiert Secure by Design mit:

- **PII-Verschlüsselung** (AES-256-GCM + HMAC-SHA256 Blind Index)
- **KMS** mit Key-Rotation
- **Internal CA** für mTLS
- **Audit-Log** (pseudonymisiert, immutable)
- **AI-Act-Triage** (Risikoklassifizierung)
- **SBOM** (CycloneDX)

Siehe auch: [Secure by Design Konzept](konzept/v009/secure_by_design_konzept.md)

## Kontakt

- E-Mail: **info@julyve.de**
- Web: **https://julyve.de**
