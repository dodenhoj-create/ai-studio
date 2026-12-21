// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

/** Shared hooks — useIsMobile (viewport-based mobile detection). */
import { useEffect, useState } from 'react'

export const MOBILE_MAX_BREITE = 1100

/**
 * Mobile-Erkennung: beim Mount über window.innerWidth bestimmt,
 * danach bei Resize/Orientation-Change aktualisiert.
 */
export function useIsMobile(): boolean {
  const [isMobile, setIsMobile] = useState<boolean>(
    () => typeof window !== 'undefined' && window.innerWidth <= MOBILE_MAX_BREITE,
  )
  useEffect(() => {
    const pruefen = () => setIsMobile(window.innerWidth <= MOBILE_MAX_BREITE)
    window.addEventListener('resize', pruefen)
    window.addEventListener('orientationchange', pruefen)
    return () => {
      window.removeEventListener('resize', pruefen)
      window.removeEventListener('orientationchange', pruefen)
    }
  }, [])
  return isMobile
}
