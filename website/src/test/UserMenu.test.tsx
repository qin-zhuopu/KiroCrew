/**
 * The top-bar account entry: whose gateway this is, and the way into `/account`.
 *
 * Navigation is asserted through a real router rather than a mocked
 * `useNavigate`: the menu item's whole job is a route change, and a mocked hook
 * would pass with a path no route serves.
 *
 * The Radix dropdown is the shared stateful mock (Content renders nothing until
 * the trigger is clicked), so "the item is absent before the click" is a real
 * assertion about the closed menu, not a lookup that happens to miss.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { screen, fireEvent, waitFor } from '@testing-library/react'
import { Route, Routes, useLocation } from 'react-router-dom'
import UserMenu from '../shell/UserMenu'
import { renderWithProviders } from './helpers'
import { api } from '../api/client'

vi.mock('@radix-ui/react-dropdown-menu', async () => await import('./__mocks__/@radix-ui/react-dropdown-menu'))

vi.mock('../api/client', async importOriginal => {
  const mod = await importOriginal<typeof import('../api/client')>()
  return { ...mod, api: { ...mod.api, accountMe: vi.fn() } }
})

const accountMe = vi.mocked(api.accountMe)

function PathProbe() {
  return <span data-testid="path-probe">{useLocation().pathname}</span>
}

function renderMenu() {
  return renderWithProviders(
    <>
      <UserMenu />
      <Routes>
        <Route path="/" element={<span>home</span>} />
        <Route path="/account" element={<span>account</span>} />
      </Routes>
      <PathProbe />
    </>,
  )
}

beforeEach(() => {
  accountMe.mockReset()
  accountMe.mockResolvedValue({ employee_id: '14409' })
})

describe('UserMenu', () => {
  it('shows the employee id the gateway reports', async () => {
    renderMenu()
    await waitFor(() =>
      expect(screen.getByTestId('user-menu-employee-id').textContent).toBe('14409'),
    )
    expect(accountMe).toHaveBeenCalled()
  })

  it('shows no id when this gateway has no owner', async () => {
    // A gateway with no `KIROCREW_OIDC_OWNER` answers "". Rendering that as a
    // label would put an empty badge in the bar; rendering "unknown" would
    // claim a lookup that failed.
    accountMe.mockResolvedValue({ employee_id: '' })
    renderMenu()
    await waitFor(() => expect(accountMe).toHaveBeenCalled())
    expect(screen.queryByTestId('user-menu-employee-id')).toBeNull()
    // The trigger itself stays, so the menu is still reachable.
    expect(screen.getByTestId('user-menu-trigger')).toBeTruthy()
  })

  it('opens to one item, Settings', async () => {
    renderMenu()
    await waitFor(() =>
      expect(screen.getByTestId('user-menu-employee-id').textContent).toBe('14409'),
    )
    expect(screen.queryByTestId('user-menu-settings')).toBeNull()
    fireEvent.click(screen.getByTestId('user-menu-trigger'))
    await waitFor(() => expect(screen.getByTestId('user-menu-settings')).toBeTruthy())
  })

  it('navigates to /account when Settings is chosen', async () => {
    renderMenu()
    await waitFor(() =>
      expect(screen.getByTestId('user-menu-employee-id').textContent).toBe('14409'),
    )
    fireEvent.click(screen.getByTestId('user-menu-trigger'))
    await waitFor(() => expect(screen.getByTestId('user-menu-settings')).toBeTruthy())
    fireEvent.click(screen.getByTestId('user-menu-settings'))
    await waitFor(() => expect(screen.getByTestId('path-probe').textContent).toBe('/account'))
  })
})
