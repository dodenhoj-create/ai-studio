# Rust PII-Scrubber Benchmark (julyve_pii)

Engine: julyve_pii 1.1.0 | Python 3.11.18 | repeats=5 (Median) | Namen: Max Müller, Anna Schmidt, Julian Dodenhoff, Harald Weber

| Text | Rust scrub | Python scrub | Legacy scrub | Rust vs Py | Rust vs Legacy | Matches |
|---|---|---|---|---|---|---|
| 10 KB | 1.27 ms | 2.21 ms | 1.63 ms | 1.7x | 1.3x | 5 |
| 98 KB | 12.95 ms | 20.00 ms | 15.29 ms | 1.5x | 1.2x | 5 |
| 977 KB | 127.87 ms | 200.33 ms | 161.30 ms | 1.6x | 1.3x | 6 |

## Rehydrate (Rust)

| Text | Rehydrate |
|---|---|
| 10 KB | 0.01 ms |
| 98 KB | 0.32 ms |
| 977 KB | 4.43 ms |

Text-Synthese: seg = Server/Owner/EMail/Phone/IBAN/BIC/Secret (~5 Matches/100B); Legacy = pii_scrubber.scrub_text (Einweg).
