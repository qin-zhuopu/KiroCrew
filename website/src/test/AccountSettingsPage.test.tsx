/**
 * `/account`: the IAM password write and its status read.
 *
 * The card that owns Kiro sign-in is replaced with a stub. Its own behaviour is
 * pinned in `KiroSignInCard.test.tsx`; here only THAT it is mounted matters, and
 * the real card drives the KAS polling, which would make this file's queries
 * depend on a second component's cache keys.
 *
 * The load-bearing assertion is the third one: the input is EMPTY after a
 * successful save. The page never receives the password back, so a retained
 * value is the only way a typed secret can sit in the DOM any longer.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { screen, fireEvent, waitFor } from '@testing-library/react'
import AccountSettingsPage from '../pages/AccountSettingsPage'
import { renderWithProviders } from './helpers'
import { api } from '../api/client'

vi.mock('../pages/developer/KiroSignInCard', () => ({
  KiroSignInCard: () => <div data-testid="kiro-sign-in-stub" />,
}))

vi.mock('../api/client', async importOriginal => {
  const mod = await importOriginal<typeof import('../api/client')>()
  return {
    ...mod,
    api: {
      ...mod.api,
      iamPasswordStatus: vi.fn(),
      saveIamPassword: vi.fn(),
    },
  }
})

const iamPasswordStatus = vi.mocked(api.iamPasswordStatus)
const saveIamPassword = vi.mocked(api.saveIamPassword)

const input = () => screen.getByTestId('account-iam-password-input') as HTMLInputElement
const saveBtn = () => screen.getByTestId('account-iam-password-save') as HTMLButtonElement

function renderPage() {
  return renderWithProviders(<AccountSettingsPage />)
}

beforeEach(() => {
  iamPasswordStatus.mockReset()
  saveIamPassword.mockReset()
  iamPasswordStatus.mockResolvedValue({ saved: false, jc_available: true })
  saveIamPassword.mockResolvedValue({ saved: true })
})

describe('AccountSettingsPage', () => {
  /** Which of the three states the status line is rendering. Read from
   *  `data-state`, because the text beside it is a translated string. */
  const state = () => screen.getByTestId('account-iam-status').getAttribute('data-state')

  it('shows a loading state until the status answers', async () => {
    // Held open deliberately. Without this the first render of every test below
    // would read `not_saved` while its own query was still in flight, and the
    // `not_saved` assertion could never fail for the wrong reason.
    iamPasswordStatus.mockImplementation(() => new Promise(() => {}))
    renderPage()
    await waitFor(() => expect(iamPasswordStatus).toHaveBeenCalled())
    expect(state()).toBe('checking')
  })

  it('reports the password state it read', async () => {
    renderPage()
    await waitFor(() => expect(state()).toBe('not_saved'))
    expect(screen.getByTestId('kiro-sign-in-stub')).toBeTruthy()
  })

  it('says saved when jc holds a value', async () => {
    iamPasswordStatus.mockResolvedValue({ saved: true, jc_available: true })
    renderPage()
    await waitFor(() => expect(state()).toBe('saved'))
  })

  it('says so when the host has no jc, and will not try to save', async () => {
    iamPasswordStatus.mockResolvedValue({ saved: false, jc_available: false })
    renderPage()
    await waitFor(() => expect(state()).toBe('no_jc'))
    fireEvent.change(input(), { target: { value: 'pw' } })
    expect(saveBtn().disabled).toBe(true)
    expect(saveIamPassword).not.toHaveBeenCalled()
  })

  it('sends the typed password and clears the field', async () => {
    renderPage()
    await waitFor(() => expect(iamPasswordStatus).toHaveBeenCalled())
    fireEvent.change(input(), { target: { value: 'hunter2' } })
    fireEvent.click(saveBtn())
    await waitFor(() => expect(saveIamPassword).toHaveBeenCalledWith('hunter2'))
    await waitFor(() => expect(input().value).toBe(''))
  })

  it('asks for the state again after a save lands', async () => {
    renderPage()
    await waitFor(() => expect(iamPasswordStatus).toHaveBeenCalledTimes(1))
    fireEvent.change(input(), { target: { value: 'hunter2' } })
    fireEvent.click(saveBtn())
    await waitFor(() => expect(saveIamPassword).toHaveBeenCalled())
    // The status line must not stay "not saved" under a save that succeeded.
    await waitFor(() => expect(iamPasswordStatus.mock.calls.length).toBeGreaterThan(1))
  })

  it('shows the gateway reason when the save fails', async () => {
    saveIamPassword.mockRejectedValue(new Error('could not save'))
    renderPage()
    await waitFor(() => expect(iamPasswordStatus).toHaveBeenCalled())
    fireEvent.change(input(), { target: { value: 'hunter2' } })
    fireEvent.click(saveBtn())
    await waitFor(() => expect(screen.getByTestId('account-iam-save-error')).toBeTruthy())
    expect(screen.getByTestId('account-iam-save-error').textContent).toContain('could not save')
    // Only a SUCCESS clears the field. A refused write leaves the value so the
    // user can fix the cause and retry without retyping — the same rule every
    // password form follows, and the gateway never echoed the value back.
    expect(input().value).toBe('hunter2')
  })

  it('does not send an empty password', async () => {
    renderPage()
    await waitFor(() => expect(iamPasswordStatus).toHaveBeenCalled())
    expect(saveBtn().disabled).toBe(true)
    fireEvent.click(saveBtn())
    expect(saveIamPassword).not.toHaveBeenCalled()
  })

  it('renders the password field as a password input', async () => {
    renderPage()
    await waitFor(() => expect(iamPasswordStatus).toHaveBeenCalled())
    expect(input().type).toBe('password')
  })
})
