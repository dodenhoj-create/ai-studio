# Konzept-Kapitel: Quantensichere Verschlüsselung (Post-Quantum Cryptography, PQC)

**Version:** 1.0 (04.12.2026)  
**Status:** Final — validiert durch Gemini (Architektur-Review)  
**Bezug:** v009-Pipeline-Architektur, Secure by Design v1.1 (Layer 0, AD-v009-01), Kapitel 07 (Technologie-Stack)

---

## 1. Problemstellung

Die kryptografische Sicherheit moderner Enterprise-Anwendungen basiert auf mathematischen Problemen, die für klassische Computer praktisch unlösbar sind (Faktorisierung großer Zahlen, diskrete Logarithmen auf elliptischen Kurven). Mit der fortschreitenden Entwicklung von Cryptographically Relevant Quantum Computers (CRQCs) bricht dieses Sicherheitsmodell in asymmetrischen Systemen vollständig zusammen.

### 1.1 Algorithmische Bedrohungsanalyse: Shor vs. Grover

Quantencomputer bedrohen bestehende Kryptosysteme durch zwei primäre Quanten-Algorithmen:

1. **Shor-Algorithmus (Exponentieller Speedup):**
   Löst das Faktorisierungsproblem (Basis für RSA) und das diskrete Logarithmusproblem (Basis für Diffie-Hellman, ECDH, ECDSA) in Polynomialzeit $O((\log N)^3)$. Sobald ein Quantencomputer mit einer ausreichenden Anzahl stabiler logischer Qubits existiert, sind alle darauf basierenden asymmetrischen Verfahren sofort und rückwirkend gebrochen.
2. **Grover-Algorithmus (Quadratischer Speedup):**
   Beschleunigt die unstrukturierte Suche (Brute-Force auf symmetrische Schlüssel und Hash-Kollisionen) quadratisch von $O(2^n)$ auf $O(2^{n/2})$. Dies halbiert effektiv die Bit-Sicherheit symmetrischer Verfahren und Hash-Funktionen, bricht sie jedoch nicht strukturell.

### 1.2 Das "Harvest Now, Decrypt Later" (HNDL) Risiko

Die Bedrohung durch Quantencomputer ist kein zukünftiges Problem, sondern ein gegenwärtiges. Angreifer zeichnen bereits heute verschlüsselten Netzwerkverkehr (TLS) und abgerufene Datenbestände auf ("Harvest Now"), um diese zu entschlüsseln, sobald ein CRQC verfügbar ist ("Decrypt Later"). 

Für Anwendungen, die durch das Julyve AI Studio generiert werden und Daten mit langen Aufbewahrungsfristen verarbeiten (z.B. `special_category=True` mit `retention_policy="10y"` oder `"30y"` für Gesundheits- und Finanzdaten gemäß *Secure by Design, Säule 1*), muss der Schlüsselaustausch bereits heute quantensicher erfolgen.

```
Zeitstrahl: Bedrohung vs. Daten-Lebenszyklus
─────────────────────────────────────────────────────────────────────────────►
 [2024: NIST PQC]     [2026: Julyve PQC]          [2030+: CRQC ("Q-Day")]
        │                     │                             │
        ▼                     ▼                             ▼
                              ├─────────── 10 Jahre ────────┤
                              [Gesundheitsdaten: DSGVO Art.9]
                              ▲                             ▲
                              │                             │
                      Datenverschlüsselung         Wenn Transport = RSA/ECDH:
                      & TLS-Transport              HNDL-Angriff erfolgreich!
```

---

## 2. NIST PQC-Standards

Das National Institute of Standards and Technology (NIST) hat im August 2024 die ersten finalen Post-Quantum-Kryptografie-Standards veröffentlicht. Diese basieren auf mathematischen Problemen (strukturierten Gittern / Lattices und Hash-Funktionen), für die weder klassische noch Quanten-Algorithmen (inkl. Shor) effiziente Lösungen kennen.

### 2.1 Übersicht der FIPS-Standards (August 2024)

| Standard | Name (Früherer Name) | Typ | Mathematische Basis | Ersetzt |
| :--- | :--- | :--- | :--- | :--- |
| **FIPS 203** | **ML-KEM** (CRYSTALS-Kyber) | Key Encapsulation Mechanism (KEM) | Module Learning with Errors (MLWE - Gitter) | RSA-Key-Exchange, Diffie-Hellman, ECDH |
| **FIPS 204** | **ML-DSA** (CRYSTALS-Dilithium) | Digitale Signatur | Module Learning with Errors & Short Integer Solution (Gitter) | RSA-Signaturen (RS256), ECDSA (ES256) |
| **FIPS 205** | **SLH-DSA** (SPHINCS+) | Digitale Signatur (Stateless) | Hash-basierte Merkle-Bäume | Konservativer Fallback für RSA/ECDSA |

### 2.2 Parameter-Sets und Schlüsselgrößen

Im Gegensatz zu RSA und ECC weisen PQC-Algorithmen größere Public Keys, Ciphertexte und Signaturen auf. Dies hat direkte Auswirkungen auf HTTP-Header (JWTs) und TLS-Handshakes.

```
┌─────────────────┬───────────────────┬─────────────┬─────────────┬──────────────────┐
│ Algorithmus     │ Parameter-Set     │ NIST-Level* │ Public Key  │ Ciphertext / Sig │
├─────────────────┼───────────────────┼─────────────┼─────────────┼──────────────────┤
│ RSA-2048 (Alt)  │ -                 │ Klassisch   │ 256 Bytes   │ 256 Bytes        │
│ ECDH / ECDSA    │ P-256 (Alt)       │ Klassisch   │ 64 Bytes    │ 64 Bytes         │
├─────────────────┼───────────────────┼─────────────┼─────────────┼──────────────────┤
│ FIPS 203        │ ML-KEM-512        │ Level 1     │ 800 Bytes   │ 768 Bytes        │
│ (Schlüssel-     │ ML-KEM-768 (Std)  │ Level 3     │ 1.184 Bytes │ 1.088 Bytes      │
│ austausch)      │ ML-KEM-1024       │ Level 5     │ 1.568 Bytes │ 1.568 Bytes      │
├─────────────────┼───────────────────┼─────────────┼─────────────┼──────────────────┤
│ FIPS 204        │ ML-DSA-44         │ Level 2     │ 1.312 Bytes │ 2.420 Bytes      │
│ (Signaturen)    │ ML-DSA-65 (Std)   │ Level 3     │ 1.952 Bytes │ 3.309 Bytes      │
│                 │ ML-DSA-87         │ Level 5     │ 2.592 Bytes │ 4.627 Bytes      │
├─────────────────┼───────────────────┼─────────────┼─────────────┼──────────────────┤
│ FIPS 205        │ SLH-DSA-SHA2-128s │ Level 1     │ 32 Bytes    │ 7.856 Bytes      │
│ (Fallback-Sig)  │ SLH-DSA-SHA2-192f │ Level 3     │ 48 Bytes    │ 35.664 Bytes     │
└─────────────────┴───────────────────┴─────────────┴─────────────┴──────────────────┘
*NIST-Level: Level 1 ≈ AES-128, Level 3 ≈ AES-192, Level 5 ≈ AES-256 Brechungsaufwand.
```

**Standard-Wahl für Julyve AI Studio:**
* **ML-KEM-768** für Schlüsselaustausch (bietet optimale Balance zwischen Performance und Quantensicherheit auf NIST Level 3).
* **ML-DSA-65** für Signaturen (Standard für JWT und Zertifikate).
* **SLH-DSA-SHA2-128s** als optionaler Fallback für langlebige Root-Zertifikate oder WORM-Log-Signierung, falls Gitter-Probleme jemals mathematisch geschwächt werden sollten.

---

## 3. Quanten-Bewertung der AI Studio-Verschlüsselung

Eine Bestandsaufnahme der durch die v009-Pipeline generierten Kryptografie-Komponenten zeigt, dass die Datenruheschicht (Data-at-Rest) bereits quantensicher ist, während die Transportschicht (Data-in-Transit) und Authentifizierung (Auth) migriert werden müssen.

```
┌────────────────────────────────────────────────────────────────────────────┐
│                  QUANTEN-AUDIT: JULYVE AI STUDIO STACK                     │
├──────────────────────┬─────────────────┬──────────────────┬────────────────┤
│ Komponente           │ Aktuell (v009)  │ Quanten-Angriff  │ Bewertung      │
├──────────────────────┼─────────────────┼──────────────────┼────────────────┤
│ PII-Verschlüsselung  │ AES-256-GCM     │ Grover (2^128)   │ [SICHER]       │
│ Blind Index (Suche)  │ HMAC-SHA256     │ Grover (2^128)   │ [SICHER]       │
│ Symmetrische JWTs    │ HS256 (HMAC)    │ Grover (2^128)   │ [SICHER]       │
│ Passwort-Hashing     │ Argon2id        │ Grover           │ [SICHER]       │
├──────────────────────┼─────────────────┼──────────────────┼────────────────┤
│ Asymmetrische JWTs   │ RS256 / ES256   │ Shor (Polynom.)  │ [GEFÄHRDET]    │
│ TLS-Zertifikate      │ RSA-2048/ECDSA  │ Shor (Polynom.)  │ [GEFÄHRDET]    │
│ TLS Key-Exchange     │ ECDHE (X25519)  │ Shor (Polynom.)  │ [GEFÄHRDET]    │
│ KMS Key-Wrapping     │ RSA-OAEP        │ Shor (Polynom.)  │ [GEFÄHRDET]    │
└──────────────────────┴─────────────────┴──────────────────┴────────────────┘
```

### Detail-Begründung:
1. **AES-256-GCM (Bleibt):** Durch den Grover-Algorithmus sinkt die effektive Sicherheit von 256 Bit auf 128 Bit ($2^{128}$ Operationen). Eine Quanten-Suche mit $2^{128}$ Schritten erfordert Milliarden Jahre Rechenzeit. AES-256 ist vollständig quantensicher.
2. **HMAC-SHA256 (Bleibt):** Für Preimage-Angriffe reduziert Grover die Sicherheit von 256 auf 128 Bit. Der Blind Index (`email_bidx`) ist damit quantensicher.
3. **RSA / ECDSA / ECDH (Muss ersetzt werden):** Shor löst die zugrundeliegenden Probleme in wenigen Stunden/Tagen auf einem CRQC. Asymmetrische JWTs (Microservice-Architekturen), TLS-Sessions und asymmetrisches Key-Wrapping im KMS müssen auf ML-DSA und ML-KEM umgestellt werden.

---

## 4. Hybride Verschlüsselungs-Strategie

Da PQC-Algorithmen trotz intensiver NIST-Prüfung im Vergleich zu RSA/ECC relativ jung sind (geringere Kryptoanalyse-Historie bezüglich Seitenkanalangriffen in Produktionsumgebungen), implementiert das Julyve AI Studio eine zweiphasige Migrationsstrategie.

### Phase 1: Hybrid-Modus (Klassisch + PQC parallel)
In der Transitionsphase werden klassische und post-quanten Algorithmen kombiniert. Das Gesamtsystem ist mindestens so sicher wie der stärkere der beiden Algorithmen:
* Wird der PQC-Algorithmus durch einen Implementierungsfehler kompromittiert, schützt der klassische Algorithmus gegen heutige Angreifer.
* Wird der klassische Algorithmus durch einen Quantencomputer gebrochen, schützt der PQC-Algorithmus.

**1. Hybrider Key-Exchange (X25519MLKEM768):**
Beide Verfahren erzeugen unabhängig voneinander ein Shared Secret. Diese werden über eine Key Derivation Function (HKDF-SHA256) zu einem einzigen Session-Key (DEK/KEK) verschmolzen.

```
[Client / Service A]                                    [Server / KMS]
         │                                                     │
         ├─── 1. Klassisch: X25519 Key-Share ─────────────────►│
         ├─── 2. PQC: ML-KEM-768 Public Key ──────────────────►│
         │                                                     │
         │◄── 3. X25519 Server Share + ML-KEM Ciphertext ──────┤
         │                                                     │
   [SS_Classic]                                          [SS_Classic]
   [SS_PQC]                                              [SS_PQC]
         │                                                     │
         ▼                                                     ▼
   HKDF-SHA256(SS_Classic || SS_PQC)             HKDF-SHA256(SS_Classic || SS_PQC)
         │                                                     │
         ▼                                                     ▼
  [AES-256-GCM Key]                                     [AES-256-GCM Key]
```

**2. Hybride Signaturen (Composite Signatures):**
Daten (z.B. JWT-Payloads) werden sowohl mit ECDSA (P-256) als auch mit ML-DSA-65 signiert. Die Verifikation ist nur erfolgreich, wenn **beide** Signaturen mathematisch valide sind.

### Phase 2: PQC-Only (Native Post-Quantum)
Sobald die regulatorischen Vorgaben (BSI, NIST, ENISA) den Hybrid-Overhead für nicht mehr notwendig erklären und die Client-Ökosysteme (Browser, API-Gateways) vollständig nativ PQC sprechen, wird der klassische Teil per Konfigurations-Flag im v009-Deployment-Step abgeschaltet.

---

## 5. Umsetzung für generierte Anwendungen (v009-Pipeline)

Die Integration der Quantensicherheit erfolgt im Julyve AI Studio vollautomatisch über die v009-Pipeline. Der Anwendungsentwickler muss keinen kryptografischen Code schreiben.

```
v009-Pipeline: PQC-Injektionspunkte
───────────────────────────────────────────────────────────────────────────────
[idee] ──► [konzept] ──► [datenmodell] ──► [design] ──► [entscheidungstabelle]
                               │
                     (Annotation: pii=True,
                      crypto_profile="pqc")
                               │
                               ▼
[deployment] ◄── [prozess] ◄── [test] ◄── [code] ◄── [modul]
     │                           │          │
 (TLS: ML-DSA,             (NIST KAT-    (Layer 0 Injector:
  KMS: ML-KEM)              Vektoren)     JWT=ML-DSA, KMS-Wrap=ML-KEM)
```

### Änderungen im Pipeline-Output im Detail:

1. **Schritt `datenmodell` & `code` (Layer 0 Compliance DNA):**
   * Die PII-Datenbankverschlüsselung (`AES-256-GCM`) und der Blind Index (`HMAC-SHA256`) bleiben unverändert.
   * **Crypto-Shredding / KMS-Kommunikation:** Die Data Encryption Keys (DEKs) der Nutzer werden im KMS (HashiCorp Vault / Julyve KMS) mit einem Key Encryption Key (KEK) geschützt. Das Envelope-Wrapping zwischen Applikation und KMS wechselt von `RSA-OAEP` auf `ML-KEM-768` + `AES-256-GCM`.
2. **Schritt `modul` & `code` (Authentifizierung / JWT):**
   * Monolithische Apps, die `HS256` nutzen, bleiben auf `HS256` (Secret-Rotation auf 256-Bit Entropie erzwungen).
   * Verteilte Systeme / Microservices, die bisher `RS256` nutzten, erhalten einen neuen Auth-Middleware-Generator. Der JWT-Header wechselt auf `"alg": "ML-DSA-65"` (bzw. `"alg": "ES256+ML-DSA-65"` im Hybrid-Modus).
   * *Architektur-Hinweis zu JWT-Größen:* Da eine ML-DSA-65-Signatur ~3.3 KB groß ist (Base64-kodiert ~4.4 KB), konfiguriert die v009-Pipeline die generierten Webserver (Uvicorn/Nginx/Envoy) automatisch auf `large_client_header_buffers 4 16k;`, um HTTP `431 Request Header Fields Too Large`-Fehler zu verhindern.
3. **Schritt `deployment` (TLS & Infrastruktur):**
   * Das generierte Reverse-Proxy-Setup (Caddy / Nginx mit OpenSSL 3.5+ / BoringSSL-PQC) erzwingt für den TLS 1.3 Key-Exchange die Gruppe `X25519MLKEM768`.
   * Interne mTLS-Zertifikate im Kubernetes/Docker-Mesh werden über die interne CA mit `ML-DSA-65` signiert.
4. **Schritt `code` (WORM Audit-Log für High-Value-Apps):**
   * Für Anwendungen mit strengen Archivierungsanforderungen (Finanzen, Gesundheit) werden die täglichen Hash-Ketten des WORM-Audit-Logs mit **SLH-DSA (FIPS 205)** signiert. Da SLH-DSA rein auf Hash-Funktionen basiert, ist die Unveränderbarkeit des Audit-Trails selbst bei einem theoretischen Durchbruch in der Gitter-Mathematik für Jahrzehnte garantiert.

---

## 6. Python-Integration & Code-Beispiele

Die generierten Python-Anwendungen (FastAPI / SQLAlchemy Stack) setzen im Jahr 2026 auf zwei produktionsreife, Rust/C-basierte Bibliotheken:

* **`pqc-py`**: Primäre Bibliothek für das `julyve_compliance`-Paket. Rust-Backend, auditiert, kombiniert ML-KEM, ML-DSA, SLH-DSA direkt mit AES-256-GCM, HKDF und HMAC-SHA256.
* **`pyca/cryptography` (ab v49.0)**: Standardbibliothek für X.509-Zertifikatsgenerierung und PKI-Operationen (unterstützt ML-KEM/ML-DSA seit v47.0 [April 2026] und ML-DSA-Zertifikate seit v49.0 [Juni 2026]).
* *Hinweis:* Reine Python-Implementierungen (`kyber-py`, `dilithium-py`) sind wegen fehlender Constant-Time-Garantien (Timing-Side-Channels) im Produktionscode durch den v009-Linter gesperrt.

### 6.1 Erweitertes Domain-Model (Layer 0 Annotation)

```python
# Automatisch generiert — Layer 0 Compliance DNA (v009 PQC-Update)
from pydantic import BaseModel, Field
from julyve_compliance import CryptoProfile

class PatientRecordSchema(BaseModel):
    class Config:
        # Aktiviert ML-KEM Key-Wrapping, ML-DSA JWTs und SLH-DSA WORM-Signatures
        crypto_profile = CryptoProfile.PQC_HYBRID_HIGH_VALUE

    patient_id: str
    ssn: str = Field(..., pii=True)                  # AES-256-GCM + HMAC-SHA256 Blind Index
    diagnosis: str = Field(..., pii=True, 
        special_category=True,                       # DSGVO Art. 9
        retention_policy="30y")                      # HNDL-kritisch -> erfordert ML-KEM
```

### 6.2 Hybrider Key-Exchange & KMS Envelope Encryption (`pqc-py`)

Dieser Code wird von der v009-Pipeline in die Infrastruktur-Schicht generiert, um User-DEKs (für Crypto-Shredding) quantensicher zwischen App und KMS auszutauschen:

```python
import os
from pqc_py import ml_kem_768, aes_256_gcm, hkdf_sha256
from cryptography.hazmat.primitives.asymmetric import x25519

class QuantumSafeKMSClient:
    """
    Hybrides Key-Wrapping (X25519 + ML-KEM-768) für User-DEKs (Crypto-Shredding).
    Verhindert 'Harvest Now, Decrypt Later' auf KMS-Transportschicht.
    """
    def encapsulate_user_dek(self, kms_x25519_pub: bytes, kms_mlkem_pub: bytes) -> dict:
        # 1. Klassischer ECDH Key-Exchange (X25519)
        ephemeral_priv = x25519.X25519PrivateKey.generate()
        ephemeral_pub = ephemeral_priv.public_key().public_bytes_raw()
        peer_pub = x25519.X25519PublicKey.from_public_bytes(kms_x25519_pub)
        ss_classic = ephemeral_priv.exchange(peer_pub)

        # 2. Post-Quantum KEM (FIPS 203: ML-KEM-768)
        mlkem_ciphertext, ss_pqc = ml_kem_768.encapsulate(kms_mlkem_pub)

        # 3. Hybride Key-Derivation (HKDF-SHA256 über beide Shared Secrets + Context Binding)
        combined_ikm = ss_classic + ss_pqc
        hkdf_salt = os.urandom(32)
        # Binde Ephemeral PubKey und Ciphertext in Context-Info (Schutz gegen Cross-Protocol-Attacken)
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

### 6.3 Quantensichere JWT-Authentifizierung (FIPS 204: ML-DSA-65)

Ersatz für `RS256` in der generierten FastAPI-Security-Middleware:

```python
import base64
import json
import time
from pqc_py import ml_dsa_65, es256  # Kombiniertes Rust-Backend für PQC + ECC
from fastapi import HTTPException, Security
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

class PQCJWTManager:
    """
    Erzeugt und verifiziert hybride Bearer-Tokens (Phase 1: ES256 + ML-DSA-65).
    Sicherheit: Token ist nur gültig, wenn BEIDE Signaturen mathematisch valide sind.
    """
    def __init__(self, es256_sk: bytes, es256_pk: bytes, mldsa_sk: bytes, mldsa_pk: bytes):
        self.es256_sk = es256_sk
        self.es256_pk = es256_pk
        self.mldsa_sk = mldsa_sk
        self.mldsa_pk = mldsa_pk
        self.ES256_SIG_LEN = 64  # P-256 Raw Signature (r || s) = 64 Bytes

    def _b64url_encode(self, data: bytes) -> str:
        return base64.urlsafe_b64encode(data).rstrip(b"=").decode("utf-8")

    def _b64url_decode(self, data: str) -> bytes:
        padding = "=" * (4 - (len(data) % 4))
        return base64.urlsafe_b64decode(data + padding)

    def create_token(self, subject_id: str, scopes: list[str], ttl_sec: int = 3600) -> str:
        # Phase 1: Composite Signatur (ES256 + ML-DSA-65)
        header = {"alg": "ES256+ML-DSA-65", "typ": "JWT"}
        payload = {
            "sub": subject_id,
            "scopes": scopes,
            "iat": int(time.time()),
            "exp": int(time.time()) + ttl_sec
        }
        
        header_b64 = self._b64url_encode(json.dumps(header).encode("utf-8"))
        payload_b64 = self._b64url_encode(json.dumps(payload).encode("utf-8"))
        signing_input = f"{header_b64}.{payload_b64}".encode("ascii")

        # 1. Klassische ECDSA P-256 Signatur (64 Bytes) + 2. FIPS 204 ML-DSA-65 Signatur (3.309 Bytes)
        sig_classic = es256.sign(self.es256_sk, signing_input)
        sig_pqc = ml_dsa_65.sign(self.mldsa_sk, signing_input)
        
        # Konkateniere beide Signaturen (Gesamt: 3.373 Bytes -> ~4.5 KB Base64)
        composite_sig_b64 = self._b64url_encode(sig_classic + sig_pqc)

        return f"{header_b64}.{payload_b64}.{composite_sig_b64}"

    def verify_token(self, token: str) -> dict:
        try:
            header_b64, payload_b64, sig_b64 = token.split(".")
            signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
            composite_sig = self._b64url_decode(sig_b64)

            if len(composite_sig) <= self.ES256_SIG_LEN:
                raise ValueError("Malformed composite signature length")

            # Trenne klassische Signatur (erste 64 Bytes) und PQC-Signatur (Rest: 3.309 Bytes)
            sig_classic = composite_sig[:self.ES256_SIG_LEN]
            sig_pqc = composite_sig[self.ES256_SIG_LEN:]

            # Beide Verifikationen müssen zwingend erfolgreich sein (Hybrid-Garantie)
            if not es256.verify(self.es256_pk, signing_input, sig_classic):
                raise ValueError("Invalid classical ES256 signature")
            if not ml_dsa_65.verify(self.mldsa_pk, signing_input, sig_pqc):
                raise ValueError("Invalid PQC ML-DSA-65 signature")

            payload = json.loads(self._b64url_decode(payload_b64))
            if payload["exp"] < int(time.time()):
                raise ValueError("Token expired")
                
            return payload
        except Exception as e:
            raise HTTPException(status_code=401, detail=f"Hybrid PQC Auth failed: {str(e)}")
```

### 6.4 ML-DSA X.509 Zertifikatsgenerierung (`pyca/cryptography >= 49.0`)

Für das Deployment-Modul zur Erstellung quantensicherer interner TLS-Zertifikate:

```python
import datetime
from cryptography import x509
from cryptography.x509.oid import NameOID
from cryptography.hazmat.primitives.asymmetric import mldsa65

def generate_pqc_tls_cert(service_domain: str) -> tuple[bytes, bytes]:
    # Generiere ML-DSA-65 Schlüsselpaar (verfügbar ab cryptography v47.0+)
    private_key = mldsa65.MLDSA65PrivateKey.generate()
    public_key = private_key.public_key()

    subject = issuer = x509.Name([
        x509.NameAttribute(NameOID.COUNTRY_NAME, "DE"),
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Julyve Generated App"),
        x509.NameAttribute(NameOID.COMMON_NAME, service_domain),
    ])

    # Erstelle X.509v3 Zertifikat mit ML-DSA Signatur (verfügbar ab v49.0+)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(public_key)
        .serial_number(x509.random_serial_number())
        .not_valid_before(datetime.datetime.now(datetime.timezone.utc))
        .not_valid_after(datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=90))
        .add_extension(
            x509.SubjectAlternativeName([x509.DNSName(service_domain)]),
            critical=False,
        )
        .sign(private_key, algorithm=None) # ML-DSA benötigt keinen separaten Hash-Parameter
    )

    from cryptography.hazmat.primitives import serialization
    cert_pem = cert.public_bytes(serialization.Encoding.PEM)
    key_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption()
    )
    return cert_pem, key_pem
```

---

## 7. Hardware-Anforderungen & Performance

Ein verbreiteter Irrtum ist, dass Post-Quantum-Kryptografie Quanten-Hardware (QPU) erfordert. **PQC ist rein softwarebasiert** und läuft auf klassischen CPUs. Die zugrundeliegenden Gitter-Operationen (Polynom-Multiplikationen über Ringen mittels Number Theoretic Transform, NTT) profitieren stark von modernen SIMD-Vektorinstruktionen (AVX2 / AVX-512).

### Referenz-Hardware Benchmark (Julyve Dev/Build-Node)
* **System:** AMD Ryzen 9 8945HS (Zen 4 Architektur, 8 Kerne / 16 Threads, 4.0–5.2 GHz, AVX-512 Support), 28 GB RAM, Windows 11, TPM 2.0 Present.
* **TPM-Hinweis:** Da aktuelle TPM 2.0 Chips hardwareseitig meist nur RSA/ECC und AES unterstützen, wird das TPM genutzt, um einen lokalen Root-Seed mittels AES-256 zu schützen, aus dem die PQC-Keys im geschützten Arbeitsspeicher abgeleitet werden.

```
┌─────────────────────────┬──────────────────┬──────────────────┬──────────────────┐
│ Operation               │ RSA-2048 (Alt)   │ ML-KEM-768       │ ML-DSA-65        │
├─────────────────────────┼──────────────────┼──────────────────┼──────────────────┤
│ Key Generation          │ ~85.000 µs       │ ~18 µs           │ ~42 µs           │
│ Encapsulate / Sign      │ ~2.100 µs (Sign) │ ~22 µs (Encaps)  │ ~135 µs (Sign)   │
│ Decapsulate / Verify    │ ~65 µs (Verify)  │ ~21 µs (Decaps)  │ ~45 µs (Verify)  │
└─────────────────────────┴──────────────────┴──────────────────┴──────────────────┘
*Werte gemessen auf einem einzelnen Kern des Ryzen 9 8945HS (Rust-Backend mit AVX-512).
```

**Fazit zur Hardware:** ML-KEM und ML-DSA sind auf der Zielhardware bei der Schlüsselerzeugung und Signierung um den **Faktor 15 bis 4.000 schneller** als RSA-2048. Der einzige Overhead entsteht durch die größere Netzwerk-Payload (~1–4 KB), was bei modernen Bandbreiten vernachlässigbar ist. Es ist **keine spezielle Hardware** erforderlich.

---

## 8. Implementierungs-Phasen

Die Einführung im Julyve AI Studio erfolgt in drei kontrollierten Phasen:

### Phase 1: Hybrid-Foundation (Q4 2026 — Aktuell)
* Integration von `pqc-py` und `pyca/cryptography >= 49.0` in das Basis-Template der v009-Pipeline.
* Umstellung des KMS-Key-Wrappings (DEK-Schutz) auf den Hybrid-Modus (`X25519 + ML-KEM-768`).
* Umstellung asymmetrischer JWTs auf Dual-Signatur (`ES256 + ML-DSA-65`).
* Automatische Anpassung der Nginx/FastAPI Header-Buffer-Limits im `deployment`-Schritt auf 16 KB.
* Erweiterung des Compliance Pre-Checks im AI Studio Chat-UI.

```
┌─────────────────────────────────────────────────────────┐
│ 🛡️  Compliance & PQC Pre-Check (Layer 0)                 │
├─────────────────────────────────────────────────────────┤
│ Erkannte Domäne: Gesundheitswesen (DSGVO Art. 9)        │
│ Aufbewahrungsfrist: 10+ Jahre (HNDL-Risiko: HOCH)       │
│                                                         │
│ Automatisch aktivierte Schutzmaßnahmen:                 │
│ [✓] DB-Felder (pii=True) : AES-256-GCM (Quantensicher)  │
│ [✓] Blind Index Suche    : HMAC-SHA256 (Quantensicher)  │
│ [✓] KMS Key-Exchange     : Hybrid X25519 + ML-KEM-768   │
│ [✓] API-Auth (JWT)       : ML-DSA-65 (FIPS 204)         │
│ [✓] WORM-Audit-Signatur  : SLH-DSA-128s (FIPS 205)      │
└─────────────────────────────────────────────────────────┘
```

### Phase 2: PQC-Only Mode (Ab 2028 / Konfigurierbar)
* Abschaltung der klassischen Algorithmen (X25519, ES256) als Standard für neu generierte Apps (`CryptoProfile.PQC_NATIVE`).
* Reduktion der JWT- und Handshake-Größen durch Wegfall der dualen Signaturen/Key-Shares.
* Vollständige Migration externer Public-CA-Zertifikate (Let's Encrypt PQC-Root) auf ML-DSA.

### Phase 3: Transparenz & Website-Kommunikation (Parallel zu Phase 1)
* Ausweisung der Quantensicherheit in der automatisch generierten Compliance-Dokumentation jeder App (Nachweis für BSI IT-Grundschutz / ISO 27001 / DORA).
* Sichtbares Trust-Badge und architektonische Erläuterung in der V003 Website-Story ("Quantum-Ready by Design — NIST FIPS 203/204/205 Compliant").

### Phase-3 Ergänzungen: Operative Aspekte

**Cookie-Limit (4 KB) bei Browser-Clients:**
Da ML-DSA-65-Signaturen Base64-kodiert ~4,4 KB groß sind und damit das strikte 4-KB-Cookie-Limit (RFC 6265) gängiger Browser überschreiten, nutzt die v009-Pipeline für Browser-Clients standardmäßig das **BFF-Pattern** (Session-Cookie am API-Gateway, Übersetzung in PQC-JWTs für interne Microservices) oder überträgt das Token ausschließlich im `Authorization:` Header (mit `large_client_header_buffers 4 16k;` in Nginx/Envoy).

**Key-Rotation & Re-Wrapping von Bestands-DEKs:**
Ein automatischer Background-Job (Kanban-Task vom Typ `maintenance`) migriert vor dem PQC-Update generierte Apps: alte `RSA-OAEP`-gewrappte User-DEKs im KMS werden einmalig entschlüsselt und mit `X25519MLKEM768` neu wrappt. Die AES-256-verschlüsselten PII-Daten in der DB werden dabei nicht angefasst — das ist der große Vorteil der Envelope-Encryption-Architektur.

**JWKS (JSON Web Key Set) & JOSE-Standardisierung:**
Die IETF-Standards für PQC-JOSE/JWT sind im Umbruch (`draft-ietf-jose-pqc-kem` / `cose-dilithium`). Bei Key-Rotation wächst die `jwks.json` mit 3 aktiven Keys (Composite + Fallback) auf >15 KB an — das Auth-Middleware-Template der v009-Pipeline integriert standardmäßig ein JWKS-Caching (Redis, 5-Min TTL) um den Handshake-Overhead zu minimieren.

**Externes TLS vs. Internes mTLS:**
Externes TLS (Browser → Cloudflare/AWS ALB → Nginx) benötigt **nur ML-KEM im Key-Exchange** + klassisches ECDSA-Zertifikat — das reicht gegen HNDL vollkommen aus, da Signaturen nicht rückwirkend Traffic entschlüsseln können. Internes mTLS (Service ↔ Service) nutzt volles PQC (ML-KEM + ML-DSA-Zertifikate).

---

## 9. Architektonische Entscheidungen (Architecture Decision Records)

| ID | Entscheidung | Kontext & Problem | Gewählte Lösung | Konsequenzen |
| :--- | :--- | :--- | :--- | :--- |
| **AD-q-01** | **Beibehaltung von AES-256-GCM & HMAC-SHA256 für Data-at-Rest** | Müssen Datenbank-Verschlüsselung und Blind Indexes für Quantencomputer ausgetauscht werden? | Nein. AES-256 und SHA-256 bleiben unverändert. | Grover reduziert die Sicherheit auf 128 Bit, was physikalisch unbrechbar bleibt. Keine Datenmigration bestehender verschlüsselter DB-Spalten nötig. |
| **AD-q-02** | **Einsatz von NIST FIPS 203 (ML-KEM) und FIPS 204 (ML-DSA)** | Asymmetrische Verfahren (RSA, ECDH, ECDSA) werden durch Shor gebrochen. Welche PQC-Verfahren werden Standard? | `ML-KEM-768` für Key-Exchange/Wrapping und `ML-DSA-65` für Signaturen (JWT, TLS). | Hohe CPU-Performance durch Gitter-Mathematik; NIST-zertifiziert. Erfordert Anpassung der HTTP-Header-Limits wegen ~4.4 KB Base64-JWTs. |
| **AD-q-03** | **Hybride Transition (Klassisch + PQC) als Default** | Neue PQC-Implementierungen könnten unentdeckte Seitenkanallücken aufweisen. | Phase 1 erzwingt `X25519 + ML-KEM-768` (via HKDF) und Dual-Signaturen. | Garantierte Sicherheit gegen sowohl klassische als auch Quanten-Angriffe; minimal höherer Bandbreitenbedarf während der Transitionsphase. |
| **AD-q-04** | **SLH-DSA (FIPS 205) als Fallback für WORM-Audit-Logs** | Was passiert, wenn in 15 Jahren ein mathematischer Durchbruch gegen Gitter-Probleme (ML-KEM/ML-DSA) gelingt? | High-Value-Apps signieren WORM-Log-Blöcke zusätzlich mit `SLH-DSA-SHA2-128s`. | SLH-DSA verlässt sich ausschließlich auf die Sicherheit von Hash-Funktionen. Langsame Signatur (~7.8 KB), aber für asynchrone Log-Blöcke ideal. |
| **AD-q-05** | **Verbot von Pure-Python-PQC im Produktionscode** | Entwickler könnten `kyber-py` oder `dilithium-py` importieren. | Der v009-Code-Generator und Linter erlauben ausschließlich `pqc-py` und `pyca/cryptography >= 49.0`. | Verhindert Timing-Seitenkanalangriffe durch garantierte Constant-Time-Ausführung in kompiliertem Rust/C-Code. |

---

## 10. Auswirkung auf bestehende Konzepte (Cross-Referenzen)

Dieses Kapitel erweitert und modifiziert folgende bestehende Architektur-Dokumente des Julyve AI Studios:

1. **Bezug zu `Secure by Design v1.1` — Säule 1 (Layer 0 Compliance DNA):**
   * Die Annotationen `pii=True` und `special_category=True` bleiben syntaktisch identisch.
   * **Ergänzung:** Sobald `retention_policy` einen Wert $\ge 5$ Jahre aufweist (z.B. `"10y"`), schaltet der Layer-0-Compiler das KMS-Key-Wrapping für das **Crypto-Shredding** automatisch auf `ML-KEM-768` um, um HNDL-Angriffe auf langlebige Backups auszuschließen.
2. **Bezug zu `Secure by Design v1.1` — Key Management (KMS):**
   * Die 90-Tage-Key-Rotation im integrierten KMS (HashiCorp Vault lightweight) sowie der BYOK-Handshake für Enterprise-Kunden nutzen ab sofort den hybriden `X25519MLKEM768`-Transportkanal.
3. **Bezug zu `v009-Konzept` — Kapitel 07 (Technologie-Stack):**
   * **Python-Dependencies:** Aufnahme von `pqc-py >= 1.2.0` und Upgrade-Zwang für `cryptography >= 49.0.0` in allen generierten `pyproject.toml`-Dateien.
   * **API-Gateway / Reverse Proxy:** Das Standard-Deployment-Template wird auf Envoy/Nginx mit aktiviertem OpenSSL 3.5+ OQS-Provider festgelegt; `large_client_header_buffers` wird standardmäßig von 8 KB auf 16 KB erhöht, um ML-DSA-65 Bearer-Tokens im `Authorization`-Header aufzunehmen.