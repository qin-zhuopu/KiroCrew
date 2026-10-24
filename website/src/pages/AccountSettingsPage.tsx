import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { KeyRound } from 'lucide-react'
import { KiroSignInCard } from './developer/KiroSignInCard'
import ErrorNotice from '../components/ErrorNotice'
import { Btn, Card, CardTitle, Input, PageHeader } from '../components/ui'
import { api } from '../api/client'
import { i18nT } from '../i18n/t'

const IAM_STATUS_KEY = ['account-iam-password']

/** One i18n key per state the status line can be in, keyed by `data-state`. */
const STATUS_KEYS = {
  checking: 'pages.account.iam_password_checking',
  no_jc: 'pages.account.iam_password_no_jc',
  saved: 'pages.account.iam_password_saved',
  not_saved: 'pages.account.iam_password_not_saved',
} as const

/**
 * `/account` — the owner's own credentials, separate from `/settings`, which is
 * the gateway's configuration.
 *
 * The IAM password is WRITE-ONLY here on purpose. The gateway answers only
 * whether `jc` holds a value, so there is nothing to fill the input with and no
 * copy of the secret in this page's state, in the query cache, or in storage —
 * the field is cleared after a save rather than left showing what was typed.
 *
 * The Kiro sign-in block is the existing card, unchanged: it owns the KAS
 * status polling and the sign-out note, and a second copy of that logic here
 * would disagree with the one the settings page already renders.
 */
export default function AccountSettingsPage() {
  const queryClient = useQueryClient()
  const [password, setPassword] = useState('')
  const status = useQuery({
    queryKey: IAM_STATUS_KEY,
    queryFn: () => api.iamPasswordStatus(),
    retry: false,
  })
  const save = useMutation({
    mutationFn: (value: string) => api.saveIamPassword(value),
    onSuccess: () => {
      // Drop the typed secret from React's state as soon as it is accepted.
      setPassword('')
      void queryClient.invalidateQueries({ queryKey: IAM_STATUS_KEY })
    },
  })

  // Four states, not three: "no answer yet" is not "not saved". A gateway that
  // cannot be reached knows nothing, and a line that says 未保存 at that moment
  // is a claim about the owner's credential that nothing supports — and it is
  // the state every first render passes through.
  const answer = status.data
  const iamState = !answer
    ? 'checking'
    : answer.jc_available === false
      ? 'no_jc'
      : answer.saved
        ? 'saved'
        : 'not_saved'
  const jcAvailable = iamState !== 'no_jc'

  return (
    <>
      <PageHeader title={i18nT('pages.account.title')} />
      <div className="px-4 pb-8 md:px-6">
        <Card>
          <CardTitle>
            <KeyRound className="lucide-inline" aria-hidden="true" />
            {i18nT('pages.account.iam_password')}
          </CardTitle>
          <p className="mb-2 text-[13px] text-muted">
            {i18nT('pages.account.iam_password_help')}
          </p>
          {/* `data-state` carries WHICH of the four states is showing. The
              wording is translated, so a test that only read the text would be
              comparing two translations of the same key. */}
          <p
            className="mb-3 text-[12px] text-muted"
            data-testid="account-iam-status"
            data-state={iamState}
            role="status"
          >
            {i18nT(STATUS_KEYS[iamState])}
          </p>
          <form
            className="flex items-center gap-2"
            onSubmit={(e) => {
              e.preventDefault()
              if (password) save.mutate(password)
            }}
          >
            <Input
              type="password"
              value={password}
              // Never auto-filled: this is not a login form, and a saved copy in
              // the browser is exactly what this page avoids.
              autoComplete="new-password"
              data-testid="account-iam-password-input"
              aria-label={i18nT('pages.account.iam_password')}
              onChange={(e) => setPassword(e.target.value)}
            />
            <Btn
              type="submit"
              primary
              data-testid="account-iam-password-save"
              disabled={!password || save.isPending || !jcAvailable}
            >
              {save.isPending
                ? i18nT('pages.account.saving')
                : i18nT('pages.account.save')}
            </Btn>
          </form>
          {save.isError && (
            <div className="mt-3">
              {/* `ApiError.message` is already the gateway's human text (its
                  `{"error": …}` field unwrapped), so it is shown as-is. It can
                  never be the password: the body is a request field only. */}
              <ErrorNotice
                message={save.error instanceof Error ? save.error.message : String(save.error)}
                testId="account-iam-save-error"
              />
            </div>
          )}
        </Card>
        <KiroSignInCard />
      </div>
    </>
  )
}
