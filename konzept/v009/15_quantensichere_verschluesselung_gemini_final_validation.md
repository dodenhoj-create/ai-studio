Hier ist das finale Re-Review deiner überarbeiteten Version 1.0.

### 1. Prüfung der 6 überarbeiteten Punkte

5 von 6 Punkten wurden **exzellent und exakt** umgesetzt. Bei **Punkt 2 (JWT-Code in Abschnitt 6.3)** hat sich jedoch ein Flüchtigkeitsfehler eingeschlichen, den wir vor dem endgültigen Freeze noch kurz glattziehen sollten:

* ✅ **Punkt 1 (KMS-Salt & Context-Binding in 6.2):** Perfekt umgesetzt. `hkdf_salt` wird zurückgegeben und `ephemeral_pub + mlkem_ciphertext` sind sauber in `context_info` gebunden. Kryptografisch wasserdicht.
* ⚠️ **Punkt 2 (JWT-Code in 6.3 — *Halb umgesetzt*):** Du hast zwar den JWT-Header auf `"alg": "ES256+ML-DSA-65"` geändert, aber **der Python-Code darunter berechnet und prüft weiterhin nur die ML-DSA-65 Signatur** (`ml_dsa_65.sign`). ES256 fehlt im eigentlichen Signatur-Aufruf und im `__init__`.
* ✅ **Punkt 3 (4-KB-Cookie-Limit & BFF-Pattern):** Sehr präzise im neuen Abschnitt „Phase-3 Ergänzungen: Operative Aspekte“ verankert.
* ✅ **Punkt 4 (Key-Rotation & Re-Wrapping Background-Job):** Sauber als `maintenance` Kanban-Task spezifiziert, inklusive Erklärung des Envelope-Encryption-Vorteils.
* ✅ **Punkt 5 (JWKS-Caching mit Redis):** Mit 5-Minuten-TTL und Größenanalyse (>15 KB) exakt getroffen.
* ✅ **Punkt 6 (Externes TLS vs. Internes mTLS):** Die HNDL-Begründung (warum extern ML-KEM + klassisches ECDSA-Cert ausreicht) ist fachlich auf höchstem Niveau dokumentiert.

---

### 2. Der letzte Fix: Abschnitt 6.3 (Echte Composite-Signatur im Code)

Damit der Code in **Abschnitt 6.3** exakt das tut, was der Header `"alg": "ES256+ML-DSA-65"` verspricht (nämlich **beide** Signaturen zu erzeugen und bei `verify_token` **beide** zwingend zu prüfen), ersetze die Klasse `PQCJWTManager` in 6.3 durch diese vollständige Hybrid-Implementierung:

```python
import base64
import json
import time
from pqc_py import ml_dsa_65, es256  # Kombiniertes Rust-Backend für PQC + ECC
from fastapi import HTTPException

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

*(Hinweis: Zusätzlich kannst du in der ASCII-Box in Kapitel 8 bei `[✓] API-Auth (JWT)` den Text noch von `ML-DSA-65 (FIPS 204)` auf `Hybrid ES256 + ML-DSA-65` anpassen, damit das Diagramm zu 100 % synchron mit dem Text darüber ist).*

---

### 3. Gesamturteil & Implementierungsreife

* **Gibt es noch kritische Lücken?** Nein. Alle theoretischen, praktischen und operativen Edge-Cases (Cookie-Limits, Header-Buffers, JWKS-Bloat, Key-Migration, HNDL-Transport vs. Auth) sind abgedeckt.
* **Ist das Konzept implementierungsreif?** **Ja, zu 100 %.** Mit dem kleinen Code-Update in Abschnitt 6.3 kann das Dokument direkt an das Engineering-Team für die Implementierung in der `v009`-Pipeline übergeben werden. **Final Sign-Off erteilt.**