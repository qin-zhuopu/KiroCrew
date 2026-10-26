/**
 * The owner's own account (/api/account): the employee id the header shows, and
 * the IAM password held in the host's `jc` env store.
 *
 * The password is write-only by construction — the GET answers whether a value
 * exists and the POST hands one to `jc env set` — so no type here can carry a
 * secret, and nothing on this surface may be cached in the browser.
 */

import type { ClientTransport } from './transport'

export interface AccountMe {
  /** The gateway owner's employee id, '' when this gateway has no owner. */
  employee_id: string
}

export interface IamPasswordStatus {
  /** Whether `jc` currently holds a non-empty ACPS_PASSWORD. */
  saved: boolean
  /** Whether the host has `jc` at all; false makes `saved` permanently false. */
  jc_available: boolean
}

export interface KiroApiKeyStatus {
  /** Whether the data-home `.env` holds a non-empty KIRO_API_KEY. Never its value. */
  set: boolean
}

export function createAccountEndpoints({ get, post, j }: ClientTransport) {
  const identityAndPassword = {
    accountMe: () => get('/api/account/me').then(j) as Promise<AccountMe>,
    // Carries no value by design, so it is safe to refetch after a save.
    iamPasswordStatus: () => get('/api/account/iam-password').then(j) as Promise<IamPasswordStatus>,
    // The password is the request body and the response never repeats it.
    saveIamPassword: (password: string) =>
      post('/api/account/iam-password', { password }).then(j) as Promise<{ saved: boolean }>,
    // kiro-cli's own model credential. Write-only, same as the IAM password: the
    // GET answers only whether one is set, the POST hands the value to the host
    // `.env` and the response never repeats it. `takes_effect` is always
    // `next_spawn` — the credential is read only when a kiro-cli child starts.
    kiroApiKeyStatus: () => get('/api/account/kiro-api-key').then(j) as Promise<KiroApiKeyStatus>,
    saveKiroApiKey: (apiKey: string) =>
      post('/api/account/kiro-api-key', { api_key: apiKey }).then(j) as Promise<{ set: boolean; takes_effect: string }>,
  }

  return { identityAndPassword }
}
