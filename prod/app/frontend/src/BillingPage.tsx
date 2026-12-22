// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

/**
 * BillingPage (Multi-Tenant Phase 3, Task 3.2) — Billing & Credits.
 *
 * Route: #/settings/billing
 *
 * - Credits-Anzeige: remaining / total mit Fortschrittsbalken + Reset-Tag
 * - Usage-Chart: Token-Verbrauch pro Tag (ECharts, 14/30 Tage umschaltbar)
 * - Stripe Customer Portal Link (redirect; Workspace mit aktiven Abo)
 * - Tier-Upgrade-Button (Stripe Checkout)
 *
 * EHRlichkeit: Tages-Usage entsteht erst ab Deploy des Trackings (kein
 * retroaktiver Trend) — die Serie zeigt vorher 0er-Tage, das UI markiert
 * das mit einem Hinweis.
 *
 * STRIPE: im Test/dev-Setup fehlen STRIPE_SECRET_KEY/Price-IDs → Backend
 * antwortet 501 mit klarer Meldung; das UI zeigt den Hinweis statt eines
 * Fake-Links.
 */

import { useCallback, useEffect, useMemo, useState } from 'react'
import ReactECharts from 'echarts-for-react'
import {
  api, type WorkspaceInfoAntwort, type UsageTag, type WorkspaceUsageAntwort,
  type WorkspaceCredits,
} from './api'

const BTN: React.CSSProperties = {
  background: '#2a3b52', color: '#e8eaed', border: '1px solid #3d5175',
  borderRadius: 6, padding: '7px 14px', fontSize: 12.5, cursor: 'pointer',
  fontFamily: 'system-ui, sans-serif', whiteSpace: 'nowrap' as const,
}
const BTN_GHOST: React.CSSProperties = {
  background: 'transparent', color: '#9aa0a6', border: '1px solid #2a2e35',
  borderRadius: 6, padding: '4px 10px', fontSize: 12, cursor: 'pointer',
  fontFamily: 'system-ui, sans-serif',
}
const BTN_PRIMAER: React.CSSProperties = {
  ...BTN, background: '#4c8bf5', color: '#0e1116', borderColor: '#4c8bf5',
  fontWeight: 700,
}
const KARTE: React.CSSProperties = {
  background: '#1b1e25', border: '1px solid #2a2e35', borderRadius: 10,
  padding: 18, marginBottom: 18,
}

const TIERE: Array<{ id: string; label: string; credits: number; preis: string }> = [
  { id: 'professional', label: 'Professional', credits: 600, preis: '149 €/Monat' },
  { id: 'business', label: 'Business', credits: 1800, preis: '399 €/Monat' },
  { id: 'enterprise', label: 'Enterprise', credits: 5000, preis: '999 €/Monat' },
]

const TIER_LABEL: Record<string, string> = {
  starter: 'Starter (Trial)',
  professional: 'Professional',
  business: 'Business',
  enterprise: 'Enterprise',
}

export default function BillingPage({ onZurueck }: { onZurueck?: () => void }) {
  const [, setWsId] = useState<string>(
    () => localStorage.getItem('ki-dev-active-workspace') || '')
  const [info, setInfo] = useState<WorkspaceInfoAntwort | null>(null)
  const [usage, setUsage] = useState<WorkspaceUsageAntwort | null>(null)
  const [credits, setCredits] = useState<WorkspaceCredits | null>(null)
  const [tage, setTage] = useState(14)
  const [laedt, setLaedt] = useState(true)
  const [fehler, setFehler] = useState('')
  const [meldung, setMeldung] = useState('')
  const [portalLaeuft, setPortalLaeuft] = useState(false)
  const [checkoutLaeuft, setCheckoutLaeuft] = useState<string | null>(null)

  const zurueck = useCallback(() => {
    if (onZurueck) { onZurueck(); return }
    window.location.hash = '#/dashboards'
  }, [onZurueck])

  /** Workspace-ID festlegen (localStorage oder erste Membership aus /me). */
  const bestimmeWsId = useCallback(async (): Promise<string> => {
    const gespeichert = localStorage.getItem('ki-dev-active-workspace') || ''
    if (gespeichert) return gespeichert
    const me = await api.authMe()
    const ws = (me.user as { workspaces?: Array<{ workspace_id: string }> }).workspaces ?? []
    const first = ws[0]?.workspace_id ?? ''
    if (first) localStorage.setItem('ki-dev-active-workspace', first)
    return first
  }, [])

  const laden = useCallback(async () => {
    setLaedt(true); setFehler('')
    try {
      const wid = await bestimmeWsId()
      if (!wid) {
        setFehler('Kein Workspace zugeordnet — Billing erfordert eine Workspace-Mitgliedschaft')
        return
      }
      setWsId(wid)
      const infoAntwort = await api.workspaceInfo(wid)
      setInfo(infoAntwort)
      try {
        const u = await api.workspaceUsage(wid, tage)
        setUsage(u)
      } catch {
        setUsage(null)  // Usage 501 (PG-Setup) → Chart-Hinweis statt Crash
      }
      // v010 §06: Kredit-Kontingent (Euro) — echte Daten aus dem Ledger
      try {
        const c = await api.workspaceCredits(wid)
        setCredits(c)
      } catch {
        setCredits(null)  // non-fatal — Credit-Karte fällt auf Legacy zurück
      }
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
    } finally {
      setLaedt(false)
    }
  }, [bestimmeWsId, tage])

  useEffect(() => { void laden() }, [laden])

  const istAdmin = info?.ist_admin === true
  const ws = info?.workspace ?? null

  /** Chart-Optionen (ECharts, dunkel, wie Reports.tsx). */
  const chartOption = useMemo(() => {
    const serie: UsageTag[] = usage?.tage_series ?? []
    return {
      backgroundColor: 'transparent',
      tooltip: { trigger: 'axis' },
      grid: { left: 50, right: 16, top: 30, bottom: 28 },
      xAxis: {
        type: 'category',
        data: serie.map(p => p.tag),
        axisLine: { lineStyle: { color: '#3d4249' } },
        axisLabel: { color: '#9aa0a6', fontSize: 10 },
      },
      yAxis: {
        type: 'value',
        axisLine: { lineStyle: { color: '#3d4249' } },
        axisLabel: {
          color: '#9aa0a6', fontSize: 10,
          formatter: (v: number) =>
            v >= 1000000 ? `${(v / 1000000).toFixed(1)}M`
            : v >= 1000 ? `${Math.round(v / 1000)}k` : String(v),
        },
        splitLine: { lineStyle: { color: '#23262c' } },
      },
      series: [{
        name: 'Tokens',
        type: 'bar',
        data: serie.map(p => p.total_tokens),
        itemStyle: { color: '#4c8bf5', borderRadius: [3, 3, 0, 0] },
      }],
    }
  }, [usage])

  const portalOeffnen = useCallback(async () => {
    if (!ws?.id) return
    setPortalLaeuft(true); setFehler(''); setMeldung('')
    try {
      const r = await api.stripePortalLink(ws.id)
      window.location.href = r.url
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
    } finally {
      setPortalLaeuft(false)
    }
  }, [ws])

  const upgrade = useCallback(async (tier: string) => {
    if (!ws?.id) return
    setCheckoutLaeuft(tier); setFehler(''); setMeldung('')
    try {
      const r = await api.stripeCheckout(ws.id, tier)
      window.location.href = r.url
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
    } finally {
      setCheckoutLaeuft(null)
    }
  }, [ws])

  const creditsProzent = useMemo(() => {
    // v010 §06: Euro-Kontingent aus dem Credits-Endpoint bevorzugen
    if (credits && credits.monthly_total > 0) {
      return Math.max(0, Math.min(100,
        (credits.total_remaining / credits.monthly_total) * 100))
    }
    if (!ws || !ws.credits_total) return 0
    return Math.max(0, Math.min(100, (ws.credits_remaining / ws.credits_total) * 100))
  }, [ws, credits])

  const hatVerbrauch = useMemo(() =>
    (usage?.tage_series ?? []).some(p => p.total_tokens > 0),
    [usage])

  return (
    <div style={{
      display: 'flex', flexDirection: 'column', width: '100%', height: '100%',
      background: '#14161a', color: '#e8eaed', fontFamily: 'system-ui, sans-serif',
    }}>
      {/* Header */}
      <div className="app-header" style={{
        display: 'flex', alignItems: 'center', gap: 10, padding: '14px 28px',
        borderBottom: '1px solid #2a2e35',
      }}>
        <button onClick={zurueck} style={BTN}>← Zurück</button>
        <span style={{ fontSize: 17, fontWeight: 700 }}>🌳 Julyve AI Studio</span>
        <span style={{ fontSize: 12, color: '#6b7280' }}>Einstellungen · Billing</span>
      </div>

      <div style={{ flex: 1, overflow: 'auto', padding: '20px 28px' }}>
        {laedt ? (
          <div style={{ color: '#9aa0a6', padding: 20 }}>Lade Billing…</div>
        ) : (
          <>
            {fehler && (
              <div style={{
                background: '#3a2024', border: '1px solid #7f3a42', color: '#f4a6ad',
                borderRadius: 8, padding: '10px 14px', marginBottom: 14, fontSize: 12.5,
              }}>{fehler}</div>
            )}
            {meldung && (
              <div style={{
                background: '#1c3a24', border: '1px solid #22c55e', color: '#a9e6b6',
                borderRadius: 8, padding: '10px 14px', marginBottom: 14, fontSize: 12.5,
              }}>{meldung}</div>
            )}

            {/* Credits */}
            {ws && (
              <div style={KARTE} data-testid="billing-credits-karte">
                <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 12 }}>
                  <span style={{ fontSize: 15, fontWeight: 700 }}>🪙 Credits</span>
                  <span style={{ fontSize: 12, color: '#6b7280' }}>
                    {TIER_LABEL[ws.tier] ?? ws.tier} · Status {ws.tier_status}
                  </span>
                  <span style={{ flex: 1 }} />
                  {istAdmin && (
                    <button type="button" style={BTN_GHOST}
                      onClick={() => { window.location.hash = '#/settings/workspace' }}>
                      🏢 Workspace
                    </button>
                  )}
                </div>
                <div style={{ fontSize: 22, fontWeight: 700, marginBottom: 4 }}
                  data-testid="billing-credits">
                  {credits
                    ? <>{credits.total_remaining.toFixed(2)} € von {credits.monthly_total.toFixed(0)} € KI-Kontingent</>
                    : <>{ws.credits_remaining.toLocaleString('de-DE')} / {ws.credits_total.toLocaleString('de-DE')}</>}
                </div>
                {credits && (
                  <div style={{ fontSize: 11.5, color: '#6b7280', marginBottom: 6 }}>
                    Monatlich: {credits.monthly_remaining.toFixed(2)} € ·
                    Top-Up: {credits.topup_remaining.toFixed(2)} € ·
                    Verbrauch: {credits.verbraucht_eur.toFixed(2)} € ({credits.verbraucht_tokens.toLocaleString('de-DE')} Tokens){credits.reset_date ? ` · Reset: ${credits.reset_date}` : ''}
                  </div>
                )}
                <div style={{
                  height: 8, borderRadius: 4, background: '#23262c', marginBottom: 4,
                  maxWidth: 560,
                }}>
                  <div style={{
                    height: 8, borderRadius: 4,
                    width: `${creditsProzent}%`,
                    background: creditsProzent < 15 ? '#f28b82' : creditsProzent < 40 ? '#fbbf24' : '#22c55e',
                  }} />
                </div>
                <div style={{ fontSize: 12, color: '#6b7280' }}>
                  Credits sind workspace-global (alle Mitglieder teilen das
                  Budget). Reset am {ws.credits_reset_day}. des Monats.
                </div>
              </div>
            )}

            {/* Usage-Chart */}
            <div style={KARTE} data-testid="billing-usage-karte">
              <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 10 }}>
                <span style={{ fontSize: 15, fontWeight: 700 }}>📈 Token-Verbrauch</span>
                <span style={{ flex: 1 }} />
                {[7, 14, 30].map(t => (
                  <button key={t} type="button" style={
                    tage === t ? { ...BTN_GHOST, color: '#4c8bf5', borderColor: '#4c8bf5', fontWeight: 700 } : BTN_GHOST
                  } onClick={() => setTage(t)} data-testid={`usage-${t}-tage`}>{t} Tage</button>
                ))}
              </div>
              {usage ? (
                <>
                  <ReactECharts
                    option={chartOption}
                    style={{ width: '100%', height: 260 }}
                    theme="dark"
                    notMerge
                  />
                  {!hatVerbrauch && (
                    <div style={{ fontSize: 11.5, color: '#6b7280', marginTop: 6 }}>
                      ⓘ Noch kein Verbrauch im Zeitraum erfasst. Tages-Usage wird
                      ab dem Deploy der Verbrauchserfassung fortlaufend gemessen —
                      ältere Zeiträume können nicht rekonstruiert werden.
                    </div>
                  )}
                </>
              ) : (
                <div style={{ color: '#9aa0a6', fontSize: 13, padding: 20 }}>
                  Usage-Statistik nicht verfügbar (PostgreSQL-Setup prüfen).
                </div>
              )}
            </div>

            {/* Stripe-Bereich (nur Admin) */}
            {istAdmin && ws && (
              <div style={KARTE} data-testid="billing-stripe-karte">
                <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 12 }}>
                  <span style={{ fontSize: 15, fontWeight: 700 }}>💳 Abo & Rechnungen</span>
                  <span style={{ flex: 1 }} />
                  <button type="button" style={BTN} data-testid="stripe-portal-btn"
                    disabled={portalLaeuft} onClick={() => { void portalOeffnen() }}>
                    {portalLaeuft ? 'Öffne…' : 'Stripe Customer Portal'}
                  </button>
                </div>
                <div style={{ fontSize: 12.5, color: '#9aa0a6', marginBottom: 14 }}>
                  Im Stripe-Portal verwaltest du Zahlungsmethoden, Rechnungen und
                  Kündigung. Ein Kündigung setzt den Workspace in einen 90-tägigen
                  Read-Only-Zustand mit Export-Möglichkeit.
                </div>
                <div style={{ fontSize: 13, fontWeight: 600, marginBottom: 8 }}>
                  Tier-Upgrade
                </div>
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, minmax(180px, 1fr))', gap: 10 }}>
                  {TIERE.map(t => (
                    <div key={t.id} style={{
                      border: '1px solid #2a2e35', borderRadius: 8, padding: 12,
                      background: ws.tier === t.id ? 'rgba(76,139,245,0.08)' : '#1e2128',
                    }}>
                      <div style={{ fontWeight: 700, marginBottom: 2 }}>{t.label}</div>
                      <div style={{ fontSize: 12, color: '#9aa0a6', marginBottom: 2 }}>
                        {t.credits.toLocaleString('de-DE')} Credits · {t.preis}
                      </div>
                      <button type="button" style={{ ...BTN_PRIMAER, width: '100%', marginTop: 6 }}
                        data-testid={`upgrade-${t.id}`}
                        disabled={checkoutLaeuft !== null || ws.tier === t.id}
                        onClick={() => { void upgrade(t.id) }}>
                        {ws.tier === t.id ? 'Aktuelles Tier'
                          : checkoutLaeuft === t.id ? 'Weiterleite…' : 'Upgraden'}
                      </button>
                    </div>
                  ))}
                </div>
                <div style={{ fontSize: 11.5, color: '#6b7280', marginTop: 10 }}>
                  ⓘ Stripe ist in dieser Test-Umgebung meist nicht konfiguriert —
                  dann erscheint eine klare Fehlermeldung (501) statt eines
                  Zahlungslinks. Nach erfolgreichem Checkout setzt der Webhook
                  automatisch Tier + Credits auf Workspace-Ebene.
                </div>
              </div>
            )}
          </>
        )}
      </div>
    </div>
  )
}
