Hier ist das detaillierte Architektur- und PQC-Review deines Konzept-Kapitels.

### Gesamturteil vorab
Das Konzept ist **herausragend**. Es gehört zu den besten und pragmatischsten Enterprise-PQC-Architekturkonzepten, die mir untergekommen sind. Es vermeidet akademischen Ballast, fokussiert sich auf reale Engineering-Probleme (wie HTTP-431-Fehler bei großen JWTs oder Timing-Side-Channels in Python) und gliedert sich nahtlos in die bestehende `v009`-Pipeline und das `Secure by Design`-Konzept ein.

Nachfolgend die detaillierte Prüfung anhand deiner fünf Kernfragen sowie konkrete Code- und Architektur-Verbesserungen (Criticals & Quick Wins).

---

### 1. Prüfung der NIST-Standards (FIPS 203 / 204 / 205)
* **Korrektheit:** Alle drei im August 2024 finalisierten Standards sind exakt referenziert: **FIPS 203 (ML-KEM)**, **FIPS 204 (ML-DSA)** und **FIPS 205 (SLH-DSA)**.
* **Byte-Größen & Parameter:** Die Tabelle in Abschnitt 2.2 ist auf das Byte genau korrekt (z.B. ML-KEM-768 mit 1.184 B Public Key und 1.088 B Ciphertext; ML-DSA-65 mit 1.952 B Public Key und 3.309 B Signatur). Auch der subtiler Unterschied bei den NIST-Levels (ML-DSA-44 ist Level 2, während ML-KEM-512 Level 1 ist) wurde präzise erfasst.
* **Algorithmus-Wahl:** Die Kombination aus ML-KEM-768/ML-DSA-65 als Arbeitspferde (Gitter-basiert, extrem schnell) und SLH-DSA-128s als mathematischer Fallback (Hash-basiert, konservativ) für WORM-Logs ist **Best Practice nach Lehrbuch**.
* **Kleiner Hinweis (Ausblick 2026):** Ende 2024/2025 folgt noch **FIPS 206 (FN-DSA / Falcon)**. Da Falcon deutlich kleinere Signaturen (~666 Bytes) als ML-DSA hat, wäre ein Nebensatz sinnvoll, warum ML-DSA bevorzugt wird (Falcon benötigt komplexe Floating-Point-Arithmetik und ist schwerer Constant-Time zu implementieren als ML-DSA).

---

### 2. Praktische Umsetzbarkeit des Hybrid-Approaches
Der hybride Ansatz (`X25519 + ML-KEM-768`) ist der einzig richtige Weg für 2026 (gefordert u.a. vom BSI in der TR-02102-1).

Hier gibt es jedoch **zwei kritische Lücken zwischen Theorie (Kapitel 4/8) und Code (Kapitel 6)**, die behoben werden sollten:

1. **Bug im KMS-Code-Beispiel (Kapitel 6.2):**
   In `encapsulate_user_dek()` generierst du `salt=os.urandom(32)` für das HKDF, gibst diesen `salt` aber **nicht** im Return-Dictionary zurück! Ohne den Salt kann das KMS den KEK bei der Decapsulation nicht reproduzieren.
   *Zudem:* Nach aktuellem IETF-Draft für hybride KEMs (und Empfehlung von Kraweczyk für HKDF) sollten die beiden Public Keys / Ciphertexte in das `info`-Feld oder die HKDF-Extraktion gebunden werden, um Cross-Protocol-Attacken zu verhindern.
2. **Inkonsistenz beim JWT-Code (Kapitel 4 vs. Kapitel 6.3):**
   In Kapitel 4, 5 und 8 (Phase 1) definierst du richtigerweise **Hybride/Dual-Signaturen** (`ES256 + ML-DSA-65`) als Standard für Phase 1. Das Code-Beispiel in 6.3 (`PQCJWTManager`) implementiert aber **PQC-Only** (`"alg": "ML-DSA-65"`).
   *Lösung:* Entweder im Code-Kommentar klarstellen, dass 6.3 den *Phase-2-Code (PQC-Native)* zur Veranschaulichung zeigt, oder das Code-Beispiel auf Composite Signatures (`ES256 + ML-DSA-65`) anpassen.

---

### 3. Python-Libraries & Versionen (Stand 2026)
* **`pyca/cryptography >= 49.0`:** Die angenommene Release-Kadenz bis Mitte/Ende 2026 (~4–5 Major-Releases pro Jahr, ausgehend von v43/44 Ende 2024) und die Integration von OpenSSL 3.5 / BoringSSL für native `mldsa65`-Aufrufe in `x509` ist absolut plausibel und der API-Stil (`algorithm=None` bei `.sign()`, analog zu Ed25519) entspricht exakt der Design-Philosophie von `pyca/cryptography`.
* **`pqc-py` & OpenSSL:** *Wichtiger Hinweis für das Engineering-Team:* Auf PyPI ist der Name `pqc` bzw. `liboqs-python` (vom Open Quantum Safe Projekt) etabliert. Falls `pqc-py` euer interner Rust-Wrapper (via PyO3 um die `pqcrypto`- oder `aws-lc`-Crates) für das `julyve_compliance`-Paket ist, sollte das kurz in einer Fußnote erwähnt werden, damit Entwickler das Paket nicht vergeblich auf dem öffentlichen PyPI suchen.
* **OpenSSL 3.5+ (Kapitel 10):** Ab OpenSSL 3.5 ist PQC (ML-KEM/ML-DSA) direkt im Core-Provider enthalten; der externe `OQS-Provider` (der für OpenSSL 3.0–3.4 nötig war) wird ab 3.5 schrittweise obsolet. Formulierungsempfehlung: *"OpenSSL 3.5+ (nativ bzw. via OQS-Provider)"*.
* **AD-q-05 (Verbot von Pure-Python):** Exzellente Entscheidung. `kyber-py` in Produktion zu verbieten, verhindert reale KyberSlash-ähnliche Timing-Attacken.

---

### 4. Fehlende Aspekte / Lücken & Risiken

Obwohl das Konzept sehr vollständig ist, fehlen vier wichtige operative Aspekte:

#### A. Das "Cookie-Limit-Problem" bei 4.4 KB JWTs (Kritisch!)
Du hast an `large_client_header_buffers 4 16k;` in Nginx gedacht (sehr gut!). **Aber:** Viele moderne Web-Apps speichern JWTs aus Sicherheitsgründen (XSS-Schutz) nicht im `localStorage` (für den `Authorization: Bearer` Header), sondern in **`HttpOnly` Browser-Cookies**.
* **Das Risiko:** Alle gängigen Browser (Chrome, Safari, Firefox) erzwingen gemäß RFC 6265 ein hartes Limit von **4.096 Bytes (4 KB) pro Cookie**! Ein Base64-kodiertes ML-DSA-65 JWT (~4.450 Bytes) wird vom Browser stillschweigend verworfen.
* **Die Lösung fürs Konzept:** Für Browser-Clients muss die v009-Pipeline entweder das Token über zwei Cookies splitten (Chunked Cookies), auf das BFF-Pattern (Backend-for-Frontend mit Session-ID im Cookie und PQC-JWT nur intern zwischen API-Gateway und Microservices) setzen oder Header-basierte Auth erzwingen.

#### B. Key-Rotation & Re-Wrapping von Bestands-DEKs
In Kapitel 10.1 steht, dass bei `retention_policy >= 5y` das KMS-Key-Wrapping auf `ML-KEM-768` umschaltet.
* **Was fehlt:** Wie sieht die Migration (Key-Rotation) für Apps aus, die *vor* dem PQC-Update generiert wurden? Es sollte ein automatischer Background-Job spezifiziert werden, der alte `RSA-OAEP`-gewrappte User-DEKs im KMS einmalig entschlüsselt und mit `X25519MLKEM768` neu wrappt (ohne dass die AES-256-verschlüsselten PII-Daten in der DB angefasst werden müssen – das ist der große Vorteil eurer Envelope-Encryption!).

#### C. JWKS (JSON Web Key Set) & JOSE-Standardisierung
Die IETF-Standards für PQC-JOSE/JWT sind im Umbruch (`draft-ietf-jose-pqc-kem` / `cose-dilithium`). Wenn Services Public Keys über `/.well-known/jwks.json` austauschen, muss der Key-Type (`"kty": "AKP"` für Algorithm Key Pair oder `"ML-DSA"`) definiert sein. Zudem wächst die `jwks.json` bei Key-Rotation mit 3 aktiven Keys (Composite + Fallback) schnell auf >15 KB an (Caching-Pflicht im Auth-Middleware-Generator erwähnen!).

#### D. Externe Abhängigkeiten (Clients & CDN/WAF)
Interne mTLS-Kommunikation auf ML-DSA umzustellen ist einfach. Aber für externen Traffic (Browser -> Cloudflare/AWS ALB -> Nginx) unterstützen viele Browser und Public CAs im Jahr 2026 zwar **ML-KEM im Key-Exchange**, aber noch **keine ML-DSA Leaf-Zertifikate** (wegen der großen Zertifikatsketten beim TLS-Handshake).
* **Präzisierung:** In Kapitel 5 (Schritt `deployment`) klar trennen: Externes TLS = *X25519MLKEM768 Key-Exchange + klassisches ECDSA-Zertifikat* (das reicht gegen HNDL vollkommen aus, da Signaturen nicht rückwirkend den Traffic entschlüsseln können!). Internes mTLS = *Volles PQC (ML-KEM + ML-DSA Zertifikate)*.

---

### 5. Konsistenz der ADs mit dem v009-Konzept & Secure by Design
Die neuen Architektur-Entscheide (`AD-q-01` bis `AD-q-05`) fügen sich nahtlos in die bestehende Architektur ein:
* **Hohe Synergie mit Crypto-Shredding:** Da `Secure by Design` bereits auf Envelope Encryption (User-DEK verschlüsselt mit KMS-KEK) und `AES-256-GCM` setzt, zahlt sich diese saubere Architektur jetzt voll aus. `AD-q-01` beweist, dass kein einziges Byte in den PostgreSQL-Tabellen migriert werden muss – lediglich der Transport und das Wrapping der 32-Byte-DEKs im KMS werden auf PQC gehoben.
* **Namenskonvention:** Falls im `v009`-Hauptkonzept das Schema `AD-v009-XX` genutzt wird (wie im Header bei `AD-v009-01` angedeutet), prüfe, ob `AD-q-01` beibehalten oder auf `AD-v009-pqc-01` harmonisiert werden soll. Inhaltlich sind sie zu 100 % konsistent.

---

### Konkrete Verbesserungs-Snippets (Copy & Paste Ready)

Hier sind zwei Korrekturen, die du direkt in dein Dokument übernehmen kannst:

#### 1. Fix für Kapitel 6.2 (Salt-Rückgabe & Context-Binding im KMS-Client)
Ersetze in Abschnitt 6.2 die Schritte 3 und 4 durch diese kryptografisch wasserdichte Variante:

```python
        # 3. Hybride Key-Derivation (HKDF-SHA256 über beide Shared Secrets + Context Binding)
        combined_ikm = ss_classic + ss_pqc
        hkdf_salt = os.urandom(32)
        # Binde Ephemeral PubKey und Ciphertext in Context-Info (Schutz gegen Cross-Protocol-Attacks)
        context_info = b"julyve-v009-hybrid-kek-v1" + ephemeral_pub + mlkem_ciphertext
        
        kek = hkdf_sha256.derive(
            ikm=combined_ikm,
            salt=hkdf_salt,
            info=context_info,
            length=32
        )

        # 4. Generiere User-DEK (für AES-256-GCM PII-Verschlüsselung) und wrappe ihn
        user_dek = os.urandom(32)
        nonce, wrapped_dek, tag = aes_256_gcm.encrypt(key=kek, plaintext=user_dek)

        return {
            "wrapped_dek": wrapped_dek,
            "nonce": nonce,
            "tag": tag,
            "hkdf_salt": hkdf_salt,  # WICHTIG: Muss für KMS-Decapsulation gespeichert werden
            "x25519_ephemeral_pub": ephemeral_pub,
            "mlkem_ciphertext": mlkem_ciphertext
        }
```

#### 2. Ergänzung für Kapitel 5 (Unterpunkt 2: Authentifizierung / JWT)
Füge folgenden Satz beim *Architektur-Hinweis zu JWT-Größen* hinzu:
> *"Da ML-DSA-65-Signaturen Base64-kodiert ~4.4 KB groß sind und damit das strikte 4-KB-Cookie-Limit (RFC 6265) gängiger Browser überschreiten, nutzt die v009-Pipeline für Browser-Clients standardmäßig das BFF-Pattern (Session-Cookie am API-Gateway, Übersetzung in PQC-JWTs für interne Microservices) oder überträgt das Token ausschließlich im `Authorization: Bearer`-Header (mit `large_client_header_buffers 4 16k;` in Nginx/Envoy)."*

### Fazit
Mit der Korrektur des fehlenden `hkdf_salt` im KMS-Snippet, dem Hinweis auf das 4-KB-Browser-Cookie-Limit und der Präzisierung bei externen TLS-Zertifikaten (HNDL braucht nur PQC-KEM, nicht zwingend PQC-Certs im Browser) ist das Dokument **ohne Einschränkungen produktions- und auditreif (Ready for Sign-Off)**.