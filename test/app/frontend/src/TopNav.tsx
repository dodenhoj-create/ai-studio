// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

/**
 * TopNav (v008 Navigation Redesign) — Hauptnavigation.
 *
 * Desktop:  💬 Chat | ⚡ AI Studio | 📋 Inventory | 📈 Reports | 📉 Diagrams | 🧭 More ▾ | 🔍 Search
 * Mobile:   💬 ⚡ 📋 📈 📉 🧭 (scrollbare Tab-Bar, nur Icons)
 *
 * v008 Änderungen (Konzept v008 §2.1/§2.2):
 * - 5-Haupt-Navigation entlang der Wertschöpfungskette: Chat (#1, Einstieg
 *   über den Sidecar), AI Studio, Inventory, Reports, Diagrams.
 * - Dashboards bleibt als View/Code bestehen, wird aber aus der TopNav
 *   entfernt (hidden, über Command-Palette/Hash erreichbar — kann später
 *   reaktiviert werden, siehe More-Modul-Konzept).
 * - "AI Studio" öffnet das zuletzt aktive Projekt (wie v006).
 * - "More" bleibt Dropdown mit Sub-Modulen.
 */

import { useEffect, useRef, useState } from 'react'
import GlobalSearchBar from './GlobalSearchBar'

export type TopNavItem =
  | 'chat' | 'dashboards' | 'inventory' | 'ipd-projekte' | 'processes' | 'landscape' | 'reports' | 'diagrams' | 'compliance' | 'ai-studio' | 'more'

export const TOP_NAV_META: Record<TopNavItem, { icon: string; label: string; hash: string }> = {
  chat: { icon: '💬', label: 'Chat', hash: '#/chat' },
  dashboards: { icon: '📊', label: 'Dashboards', hash: '#/dashboards' },
  inventory: { icon: '📋', label: 'Inventar', hash: '#/inventory' },
  'ipd-projekte': { icon: '🏗️', label: 'IPD-Projekte', hash: '#/projekte' },
  processes: { icon: '🔄', label: 'Prozesse', hash: '#/processes' },
  landscape: { icon: '🌳', label: 'Landschaft', hash: '#/landscape' },
  reports: { icon: '📈', label: 'Reports', hash: '#/reports' },
  diagrams: { icon: '📉', label: 'Diagrams', hash: '#/diagrams' },
  compliance: { icon: '🛡️', label: 'Compliance', hash: '#/compliance' },
  'ai-studio': { icon: '⚡', label: 'AI Studio', hash: '#/ai-studio' },
  more: { icon: '🧭', label: 'Mehr', hash: '#/more/todos' },
}

// More-Dropdown: Sub-Module
export const MORE_MODULES: Array<{ key: string; icon: string; label: string; hash: string }> = [
  { key: 'todos', icon: '✅', label: 'To-Dos & Action Items', hash: '#/more/todos' },
  { key: 'decisions', icon: '📋', label: 'Architecture Decisions', hash: '#/more/decisions' },
  { key: 'sbom', icon: '📦', label: 'Software Bill of Materials', hash: '#/more/sbom' },
  { key: 'presentations', icon: '📽️', label: 'Presentations', hash: '#/more/presentations' },
{ key: 'reports', icon: '📈', label: 'Reports', hash: '#/reports' },  { key: 'diagrams', icon: '📉', label: 'Diagrams', hash: '#/diagrams' },
  { key: 'surveys', icon: '📝', label: 'Surveys', hash: '#/more/surveys' },
  { key: 'reference-catalog', icon: '📚', label: 'Reference Catalog', hash: '#/more/reference-catalog' },
  // Phase 3 Feature 5 (Rollen-Delegation, optional — sichtbar ab 2 Member):
  { key: 'members', icon: '👥', label: 'Workspace Members', hash: '#/workspace-members' },
]

// Phase 2 'Secure by Design' (v1.1 Kapitel 5): Compliance-Untermenue —
// Dashboard (Phase 1) + die drei neuen Menuepunkte Standards/Check/Audit.
export const COMPLIANCE_MODULES: Array<{ key: string; icon: string; label: string; hash: string }> = [
  { key: 'dashboard', icon: '🛡️', label: 'Compliance-Dashboard (Phase 1)', hash: '#/compliance' },
  { key: 'standards', icon: '⚙️', label: 'Compliance & Standards', hash: '#/compliance-standards' },
  { key: 'check', icon: '📋', label: 'Compliance-Check (pro App)', hash: '#/compliance-check' },
  { key: 'audit', icon: '📊', label: 'Workspace-Audit Heatmap', hash: '#/workspace-audit' },
]

// Spin-Keyframes für den Loading-Spinner der GlobalSearchBar (einmal global).
const GS_SPIN_STYLE_ID = 'gsbar-spin-keyframes'
function spinKeyframesSicherstellen(): void {
  if (typeof document === 'undefined') return
  if (document.getElementById(GS_SPIN_STYLE_ID)) return
  const el = document.createElement('style')
  el.id = GS_SPIN_STYLE_ID
  el.textContent = '@keyframes gsbar-spin { to { transform: rotate(360deg) } }'
  document.head.appendChild(el)
}

export default function TopNav({ aktiv, onNavigate, workspaceId, onOeffnenNode, isMobile }: {
  aktiv: TopNavItem
  onNavigate: (item: TopNavItem) => void
  /** Suchkontext — ohne workspaceId rendert TopNav keine SearchBar. */
  workspaceId?: string
  /** Optionaler Override (Inventory: FullView-Slide-Over statt Hash-Route). */
  onOeffnenNode?: (nodeId: string) => void
  /** Mobile: kompakte Tab-Bar ohne Labels. */
  isMobile?: boolean
}) {
  useEffect(() => { spinKeyframesSicherstellen() }, [])

  const [moreOffen, setMoreOffen] = useState(false)
  const moreRef = useRef<HTMLDivElement | null>(null)

  // Phase 2: Compliance-Untermenue (Dropdown unter dem 🛡️-Schild).
  const [complianceOffen, setComplianceOffen] = useState(false)
  const complianceRef = useRef<HTMLDivElement | null>(null)

  // Click-outside für More-Dropdown
  useEffect(() => {
    if (!moreOffen) return
    const onDocClick = (e: MouseEvent) => {
      if (moreRef.current && !moreRef.current.contains(e.target as Node)) setMoreOffen(false)
    }
    document.addEventListener('mousedown', onDocClick)
    return () => document.removeEventListener('mousedown', onDocClick)
  }, [moreOffen])

  // Click-outside für Compliance-Dropdown
  useEffect(() => {
    if (!complianceOffen) return
    const onDocClick = (e: MouseEvent) => {
      if (complianceRef.current && !complianceRef.current.contains(e.target as Node)) {
        setComplianceOffen(false)
      }
    }
    document.addEventListener('mousedown', onDocClick)
    return () => document.removeEventListener('mousedown', onDocClick)
  }, [complianceOffen])

  // v008 §2.2: 5 primäre Hauptbereiche — Chat an #1, Dashboards entfernt
  // (hidden: View bleibt, ist aber nicht mehr in der Leiste).
  // Phase 1 'Secure by Design': 🛡️ Compliance als eigener Hauptbereich.
  const navItems: TopNavItem[] = ['chat', 'ai-studio', 'inventory', 'ipd-projekte', 'processes', 'landscape', 'compliance']

  const handleMoreNavigate = (hash: string) => {
    setMoreOffen(false)
    window.location.hash = hash
  }

  /** Compliance-Untermenue: hash navigieren + Dropdown schliessen. */
  const handleComplianceNavigate = (hash: string) => {
    setComplianceOffen(false)
    window.location.hash = hash
  }

  return (
    <nav
      className="top-nav"
      style={{
        display: 'flex',
        alignItems: 'center',
        gap: isMobile ? 0 : 2,
        padding: isMobile ? '0 8px' : '0 16px',
        background: '#14161a',
        borderBottom: '1px solid #2a2e35',
        fontFamily: 'system-ui, sans-serif',
        overflowX: 'auto',
        overflow: 'visible',
        scrollbarWidth: 'none',
        msOverflowStyle: 'none',
        flexShrink: 0,
      }}
    >
      <style>{`
        .top-nav::-webkit-scrollbar { display: none; }
        .top-nav-icon { filter: grayscale(1) opacity(0.9); }
        .top-nav-item:hover .top-nav-icon { filter: grayscale(1) opacity(1); }
        .top-nav-item[aria-current="true"] .top-nav-icon { filter: grayscale(0) opacity(1); }
      `}</style>

      {navItems.map((item) => {
        const meta = TOP_NAV_META[item]
        const istAktiv = aktiv === item
        // Phase 2: der Compliance-Eintrag ist ein Untermenue (Dropdown,
        // analog More) mit Dashboard + den drei neuen Menuepunkten.
        if (item === 'compliance') {
          return (
            <div key={item} ref={complianceRef} style={{ position: 'relative', flexShrink: 0 }}>
              <button
                type="button"
                data-testid="topnav-compliance"
                aria-current={istAktiv}
                aria-expanded={complianceOffen}
                onClick={() => {
                  if (isMobile) {
                    // Auf Mobile: Dropdown wird abgeschnitten → Dashboard direkt.
                    window.location.hash = meta.hash
                  } else {
                    setComplianceOffen(o => !o)
                  }
                }}
                className="top-nav-item"
                style={{
                  background: istAktiv ? '#23262c' : 'transparent',
                  border: 'none',
                  borderBottom: istAktiv ? '2px solid #4c8bf5' : '2px solid transparent',
                  color: istAktiv ? '#4c8bf5' : '#9aa0a6',
                  fontSize: isMobile ? 16 : 13,
                  padding: isMobile ? '10px 12px 8px' : '10px 16px 8px',
                  cursor: 'pointer',
                  fontFamily: 'system-ui, sans-serif',
                  fontWeight: istAktiv ? 700 : 400,
                  display: 'flex',
                  alignItems: 'center',
                  gap: isMobile ? 0 : 6,
                  whiteSpace: 'nowrap',
                  flexShrink: 0,
                }}
              >
                <span className="top-nav-icon">{meta.icon}</span>
                {!isMobile && <span className="top-nav-label">{meta.label}</span>}
                {!isMobile && <span style={{ fontSize: 8, color: '#9aa0a6' }}>{complianceOffen ? '▲' : '▼'}</span>}
              </button>
              {complianceOffen && (
                <div
                  style={{
                    position: 'absolute', top: 'calc(100% + 0px)', left: 0, zIndex: 1300,
                    background: '#1b1e25', border: '1px solid #2a2e35', borderRadius: 8,
                    minWidth: 280, boxShadow: '0 8px 24px rgba(0,0,0,0.5)', overflow: 'hidden',
                  }}
                  data-testid="compliance-dropdown"
                >
                  <div style={{
                    fontSize: 10, color: '#6b7280', padding: '6px 12px 2px',
                    textTransform: 'uppercase', letterSpacing: 0.5,
                  }}>Compliance (Secure by Design)</div>
                  {COMPLIANCE_MODULES.map(m => (
                    <button
                      key={m.key}
                      type="button"
                      data-testid={`compliance-menu-${m.key}`}
                      onClick={() => handleComplianceNavigate(m.hash)}
                      style={{
                        display: 'block', width: '100%', textAlign: 'left',
                        background: 'transparent', border: 'none',
                        borderBottom: '1px solid #23262c',
                        color: '#9aa0a6', fontSize: 12.5,
                        padding: '9px 14px', cursor: 'pointer',
                        fontFamily: 'system-ui, sans-serif',
                      }}
                    >
                      <span style={{ marginRight: 8 }}>{m.icon}</span>{m.label}
                    </button>
                  ))}
                </div>
              )}
            </div>
          )
        }
        return (
          <button
            key={item}
            type="button"
            data-testid={`topnav-${item}`}
            aria-current={istAktiv}
            onClick={() => onNavigate(item)}
            className="top-nav-item"
            style={{
              background: istAktiv ? '#23262c' : 'transparent',
              border: 'none',
              borderBottom: istAktiv ? '2px solid #4c8bf5' : '2px solid transparent',
              color: istAktiv ? '#4c8bf5' : '#9aa0a6',
              fontSize: isMobile ? 16 : 13,
              padding: isMobile ? '10px 12px 8px' : '10px 16px 8px',
              cursor: 'pointer',
              fontFamily: 'system-ui, sans-serif',
              fontWeight: istAktiv ? 700 : 400,
              display: 'flex',
              alignItems: 'center',
              gap: isMobile ? 0 : 6,
              whiteSpace: 'nowrap',
              flexShrink: 0,
            }}
          >
            <span className="top-nav-icon">{meta.icon}</span>
            {!isMobile && <span className="top-nav-label">{meta.label}</span>}
          </button>
        )
      })}

      {/* More-Dropdown (Desktop) / Direkte Navigation (Mobile) */}
      <div ref={moreRef} style={{ position: 'relative', flexShrink: 0 }}>
        <button
          type="button"
          data-testid="topnav-more"
          aria-current={aktiv === 'more'}
          aria-expanded={moreOffen}
          onClick={() => {
            if (isMobile) {
              // Auf Mobile: Dropdown wird abgeschnitten → direkt navigieren
              handleMoreNavigate(TOP_NAV_META.more.hash)
            } else {
              setMoreOffen(o => !o)
            }
          }}
          className="top-nav-item"
          style={{
            background: aktiv === 'more' ? '#23262c' : 'transparent',
            border: 'none',
            borderBottom: aktiv === 'more' ? '2px solid #4c8bf5' : '2px solid transparent',
            color: aktiv === 'more' ? '#4c8bf5' : '#9aa0a6',
            fontSize: isMobile ? 16 : 13,
            padding: isMobile ? '10px 12px 8px' : '10px 16px 8px',
            cursor: 'pointer',
            fontFamily: 'system-ui, sans-serif',
            fontWeight: aktiv === 'more' ? 700 : 400,
            display: 'flex',
            alignItems: 'center',
            gap: isMobile ? 0 : 6,
            whiteSpace: 'nowrap',
          }}
        >
          <span className="top-nav-icon">{TOP_NAV_META.more.icon}</span>
          {!isMobile && <span>{TOP_NAV_META.more.label}</span>}
          {!isMobile && <span style={{ fontSize: 8, color: '#9aa0a6' }}>{moreOffen ? '▲' : '▼'}</span>}
        </button>
        {moreOffen && (
          <div
            style={{
              position: 'absolute', top: 'calc(100% + 0px)', left: 0, zIndex: 1300,
              background: '#1b1e25', border: '1px solid #2a2e35', borderRadius: 8,
              minWidth: 260, boxShadow: '0 8px 24px rgba(0,0,0,0.5)', overflow: 'hidden',
            }}
            data-testid="more-dropdown"
          >
            <div style={{
              fontSize: 10, color: '#6b7280', padding: '6px 12px 2px',
              textTransform: 'uppercase', letterSpacing: 0.5,
            }}>Weitere Module</div>
            {MORE_MODULES.map(m => (
              <button
                key={m.key}
                type="button"
                data-testid={`more-${m.key}`}
                onClick={() => handleMoreNavigate(m.hash)}
                style={{
                  display: 'flex', width: '100%', alignItems: 'center', gap: 8,
                  background: 'transparent', border: 'none', color: '#e8eaed',
                  textAlign: 'left', padding: '8px 12px', fontSize: 12.5,
                  cursor: 'pointer', fontFamily: 'system-ui, sans-serif',
                }}
                onMouseEnter={e => { e.currentTarget.style.background = '#23262c' }}
                onMouseLeave={e => { e.currentTarget.style.background = 'transparent' }}
              >
                <span>{m.icon}</span>
                <span>{m.label}</span>
              </button>
            ))}
          </div>
        )}
      </div>

      {/* Spacer to push search to the right */}
      <div style={{ flex: 1 }} />

      {/* Globale Suche — rechts (nur Desktop) */}
      {!isMobile && workspaceId && (
        <GlobalSearchBar
          workspaceId={workspaceId}
          onOeffnenNode={onOeffnenNode
            ? (item) => onOeffnenNode(item.id)
            : undefined}
        />
      )}
    </nav>
  )
}
