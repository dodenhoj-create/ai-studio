// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

// Captcha-Loeser (ALTCHA-v1-kompatibles Proof-of-Work, self-hosted).
//
// Wird NUR per dynamischem import() geladen, wenn /api/auth/config
// captcha_enabled=true meldet (Default AUS → kein Bundle-/Laufzeit-Overhead,
// keine externe Abhaengigkeit, kein Google). Protokoll: Server liefert
// {algorithm, challenge, maxnumber, salt, signature}; der Client sucht
// number in 0..maxnumber mit SHA-256(salt + number) == challenge und sendet
// base64(JSON{algorithm, challenge, number, salt, signature}) als `altcha`.

import { api } from './api'

const hex = (buf: ArrayBuffer) =>
  Array.from(new Uint8Array(buf)).map(b => b.toString(16).padStart(2, '0')).join('')

export async function loesCaptcha(): Promise<string> {
  const c = await api.authCaptchaChallenge()
  if (c.algorithm.toUpperCase() !== 'SHA-256') throw new Error('Captcha: Algorithmus nicht unterstützt')
  const enc = new TextEncoder()
  for (let n = 0; n <= c.maxnumber; n++) {
    const h = hex(await crypto.subtle.digest('SHA-256', enc.encode(c.salt + n)))
    if (h === c.challenge) {
      const payload = JSON.stringify({
        algorithm: c.algorithm, challenge: c.challenge, number: n,
        salt: c.salt, signature: c.signature,
      })
      return btoa(payload)
    }
    // Event-Loop regelmaessig freigeben, damit die UI nicht einfriert.
    if (n % 2000 === 1999) await new Promise(r => setTimeout(r, 0))
  }
  throw new Error('Captcha: keine Lösung gefunden')
}
