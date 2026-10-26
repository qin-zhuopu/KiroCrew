/**
 * `/status`: live sessions and the KIRO_API_KEY rotation that acts on them.
 *
 * What must hold: the typed key leaves the DOM after a save; a save marks every
 * running kiro session "old key" (a non-kiro session is not marked); a busy
 * session's reset is disabled; resetting an idle one calls the slot reset and
 * clears its mark.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { screen, fireEvent, waitFor, within } from '@testing-library/react'
import SessionStatusPage from '../pages/SessionStatusPage'
import { renderWithProviders } from './helpers'
import { api } from '../api/client'

vi.mock('../api/client', async importOriginal => {
  const mod = await importOriginal<typeof import('../api/client')>()
  return {
    ...mod,
    api: {
      ...mod.api,
      sessionStatus: vi.fn(),
      kiroApiKeyStatus: vi.fn(),
      saveKiroApiKey: vi.fn(),
      resetSlotConversation: vi.fn(),
    },
  }
})

const sessionStatus = vi.mocked(api.sessionStatus)
const kiroApiKeyStatus = vi.mocked(api.kiroApiKeyStatus)
const saveKiroApiKey = vi.mocked(api.saveKiroApiKey)
const resetSlotConversation = vi.mocked(api.resetSlotConversation)

const ROWS = [
  { key: 'k-idle', title: 'Idle kiro', slot_key: 's-idle', agent: 'a', backend: 'kiro', uses_api_key: true, pid: 10, busy: false, resettable: true },
  { key: 'k-busy', title: 'Busy kiro', slot_key: 's-busy', agent: 'a', backend: 'kiro', uses_api_key: true, pid: 11, busy: true, resettable: true },
  { key: '_bg', title: 'Background', slot_key: '', agent: 'a', backend: 'kas', uses_api_key: true, pid: 13, busy: false, resettable: false },
  { key: 'c-idle', title: 'Claude', slot_key: 's-c', agent: 'a', backend: 'claude', uses_api_key: false, pid: 12, busy: false, resettable: true },
]

const rowFor = (title: string) =>
  screen.getAllByTestId('status-row').find(r => r.textContent?.includes(title)) as HTMLElement

beforeEach(() => {
  for (const m of [sessionStatus, kiroApiKeyStatus, saveKiroApiKey, resetSlotConversation]) m.mockReset()
  sessionStatus.mockResolvedValue({ sessions: ROWS })
  kiroApiKeyStatus.mockResolvedValue({ set: true })
  saveKiroApiKey.mockResolvedValue({ set: true, takes_effect: 'next_spawn' })
  resetSlotConversation.mockResolvedValue({})
})

describe('SessionStatusPage', () => {
  it('shows each session state and disables reset on a busy one', async () => {
    renderWithProviders(<SessionStatusPage />)
    await waitFor(() => expect(screen.getAllByTestId('status-row')).toHaveLength(4))
    expect(rowFor('Idle kiro').dataset.state).toBe('idle')
    expect(rowFor('Busy kiro').dataset.state).toBe('busy')
    expect((within(rowFor('Busy kiro')).getByTestId('status-reset') as HTMLButtonElement).disabled).toBe(true)
    expect((within(rowFor('Idle kiro')).getByTestId('status-reset') as HTMLButtonElement).disabled).toBe(false)
  })

  it('saving a key clears the input and marks running kiro sessions as on the old key', async () => {
    renderWithProviders(<SessionStatusPage />)
    await waitFor(() => expect(screen.getAllByTestId('status-row')).toHaveLength(4))
    const input = screen.getByTestId('status-key-input') as HTMLInputElement
    fireEvent.change(input, { target: { value: 'ksk-new' } })
    fireEvent.click(screen.getByTestId('status-key-save'))
    await waitFor(() => expect(saveKiroApiKey).toHaveBeenCalledWith('ksk-new'))
    await waitFor(() => expect(input.value).toBe(''))
    await screen.findByTestId('status-key-saved-note')
    // Every process that was handed the key is marked; the claude row is not.
    expect(screen.getAllByText('Old key')).toHaveLength(3)
    // The background runtime has no reset route, so the page says to restart.
    expect(screen.getByTestId('status-needs-restart')).toBeTruthy()
    expect(within(rowFor('Claude')).queryByText('Old key')).toBeNull()
  })

  it('resetting an idle session calls the slot reset and clears its mark', async () => {
    renderWithProviders(<SessionStatusPage />)
    await waitFor(() => expect(screen.getAllByTestId('status-row')).toHaveLength(4))
    fireEvent.change(screen.getByTestId('status-key-input'), { target: { value: 'ksk-new' } })
    fireEvent.click(screen.getByTestId('status-key-save'))
    await waitFor(() => expect(screen.getAllByText('Old key')).toHaveLength(3))
    fireEvent.click(within(rowFor('Idle kiro')).getByTestId('status-reset'))
    await waitFor(() => expect(resetSlotConversation).toHaveBeenCalledWith('s-idle'))
    await waitFor(() => expect(screen.getAllByText('Old key')).toHaveLength(2))
  })
})
