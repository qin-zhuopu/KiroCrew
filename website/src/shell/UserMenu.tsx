import { useQuery } from '@tanstack/react-query'
import { UserRound } from 'lucide-react'
import { useNavigate } from 'react-router-dom'
import { api } from '../api/client'
import { i18nT } from '../i18n/t'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '../components/ui/dropdown-menu'

/**
 * The signed-in owner's entry in the top bar: their employee id and the one
 * page that manages their own credentials.
 *
 * The id comes from the gateway (`/api/account/me` → `resolve_owner`), never
 * from anything the browser holds: the dashboard session token is deliberately
 * not readable by page code, and the id is a property of THIS gateway (its
 * `KIROCREW_OIDC_OWNER`, or the `-<digits>` label of the host it serves), not
 * of the login. A gateway with no owner renders the icon alone rather than a
 * placeholder like "unknown", which would read as a broken lookup.
 *
 * The menu holds one item today. It is a menu rather than a button so the next
 * one (sign out, instance switcher) lands without moving anything.
 */
export default function UserMenu() {
  const navigate = useNavigate()
  const { data } = useQuery({
    queryKey: ['account-me'],
    queryFn: () => api.accountMe(),
    // A read-only label on the operator's own gateway: no retry storm if the
    // gateway is mid-restart, and no refetch churn on every window focus.
    retry: false,
    staleTime: 5 * 60 * 1000,
  })
  const employeeId = data?.employee_id?.trim() ?? ''
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <button
          type="button"
          data-testid="user-menu-trigger"
          aria-label={i18nT('shell.userMenu.open_menu')}
          className="flex cursor-pointer items-center gap-1.5 rounded-md border-0 bg-transparent px-2 py-1 text-[13px] font-medium text-muted hover:bg-bg-hover hover:text-text"
        >
          <UserRound size={14} className="lucide-inline" />
          {employeeId && <span data-testid="user-menu-employee-id">{employeeId}</span>}
        </button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="min-w-[160px]">
        <DropdownMenuItem
          data-testid="user-menu-settings"
          onSelect={() => navigate('/account')}
        >
          {i18nT('shell.userMenu.settings')}
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}
