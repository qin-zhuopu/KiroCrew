import { Activity, LayoutGrid } from 'lucide-react'
import { NavLink, useLocation } from 'react-router-dom'
import { i18nT } from '../i18n/t'
import UserMenu from './UserMenu'

/** Entries of the global top-bar menu. */
const GLOBAL_NAV = [
  { to: '/studio', labelKey: 'nav.studio', icon: LayoutGrid, testId: 'global-nav-studio' },
  { to: '/status', labelKey: 'nav.status', icon: Activity, testId: 'global-nav-status' },
] as const

/**
 * The global navigation menu in the dashboard top bar (local fork). `/` is the
 * AI Studio home page too, so that entry is lit there as well.
 */
export default function GlobalNavMenu() {
  const { pathname } = useLocation()
  return (
    <nav
      data-testid="global-nav"
      aria-label={i18nT('nav.global_menu')}
      // `w-full`: on desktop this nav is the top bar's ONLY visible child
      // (index.css hides the rest), and it is sized to its content, so without
      // it the spacer below has no free width to absorb and the user menu would
      // sit right after the AI Studio link instead of at the far edge.
      className="w-full items-center gap-1"
    >
      {GLOBAL_NAV.map(item => {
        const Icon = item.icon
        const active = pathname === item.to || pathname.startsWith(item.to + '/') || (item.to === '/studio' && pathname === '/')
        return (
          <NavLink
            key={item.to}
            to={item.to}
            data-testid={item.testId}
            aria-current={active ? 'page' : undefined}
            className={`flex items-center gap-1.5 rounded-md px-2.5 py-1 text-[13px] font-medium no-underline ${active ? 'bg-bg-hover text-text' : 'text-muted hover:text-text hover:bg-bg-hover'}`}
          >
            <Icon size={14} className="lucide-inline" />
            {i18nT(item.labelKey)}
          </NavLink>
        )
      })}
      {/* Pushes the account entry to the far edge of the bar. */}
      <span className="flex-1" />
      <UserMenu />
    </nav>
  )
}
