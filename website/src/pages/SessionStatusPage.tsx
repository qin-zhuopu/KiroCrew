import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Activity, KeyRound, RotateCcw } from 'lucide-react'
import { api } from '../api/client'
import type { SessionStatusRow } from '../api/client/system'
import ErrorNotice from '../components/ErrorNotice'
import { Btn, Card, CardTitle, ContentSkeleton, EmptyState, Input, PageHeader } from '../components/ui'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '../components/ui/table'
import { i18nT } from '../i18n/t'

const STATUS_KEY = ['session-status']
const KEY_STATUS_KEY = ['account-kiro-api-key']
/** The status poll. In-memory reads only on the gateway, so a short poll is cheap. */
const STATUS_REFETCH_MS = 3_000


type RowState = 'busy' | 'idle' | 'no_process'

function rowState(r: SessionStatusRow): RowState {
  if (r.pid == null) return 'no_process'
  return r.busy ? 'busy' : 'idle'
}

const STATE_KEY: Record<RowState, string> = {
  busy: 'pages.sessionStatus.state_busy',
  idle: 'pages.sessionStatus.state_idle',
  no_process: 'pages.sessionStatus.state_no_process',
}

const STATE_TONE: Record<RowState, string> = {
  busy: 'bg-warn-subtle text-warn',
  idle: 'bg-ok/15 text-ok',
  no_process: 'bg-bg-hover text-muted',
}

/**
 * `/status` — what this container is running right now, and the one credential
 * rotation that acts on it.
 *
 * KIRO_API_KEY is read only when a kiro-cli process is spawned, so saving a new
 * one changes nothing for the sessions already running. The page therefore keeps
 * the rotation next to the sessions it affects: after a save, every live kiro
 * session that was already running is marked "uses the old key", and the reset
 * that makes it spawn afresh is offered on the idle ones. A busy session is never
 * reset from here — the reset route refuses it with 409 — so its button waits.
 * See docs/guides/rotating-kiro-api-key.md.
 */
export default function SessionStatusPage() {
  const queryClient = useQueryClient()
  const [apiKey, setApiKey] = useState('')
  // Session keys that were alive when the new key was saved: still on the old key.
  const [stale, setStale] = useState<ReadonlySet<string>>(new Set())
  const [resetError, setResetError] = useState('')

  const status = useQuery({
    queryKey: STATUS_KEY,
    queryFn: () => api.sessionStatus(),
    refetchInterval: STATUS_REFETCH_MS,
  })
  const keyStatus = useQuery({
    queryKey: KEY_STATUS_KEY,
    queryFn: () => api.kiroApiKeyStatus(),
    retry: false,
  })
  const rows = status.data?.sessions ?? []

  const save = useMutation({
    mutationFn: (value: string) => api.saveKiroApiKey(value),
    onSuccess: () => {
      // Drop the typed secret from React state as soon as it is accepted.
      setApiKey('')
      setStale(new Set(rows.filter(r => r.uses_api_key === true && r.pid != null).map(r => r.key)))
      void queryClient.invalidateQueries({ queryKey: KEY_STATUS_KEY })
    },
  })

  const reset = useMutation({
    mutationFn: (r: SessionStatusRow) => api.resetSlotConversation(r.slot_key),
    onMutate: () => setResetError(''),
    onSuccess: (_d, r) => {
      setStale(prev => {
        const next = new Set(prev)
        next.delete(r.key)
        return next
      })
      void queryClient.invalidateQueries({ queryKey: STATUS_KEY })
    },
    onError: (e: unknown) => setResetError(e instanceof Error ? e.message : String(e)),
  })

  const canReset = (r: SessionStatusRow) => r.resettable && r.pid != null && !r.busy && !reset.isPending
  const idleStale = rows.filter(r => stale.has(r.key) && canReset(r))
  // On the old key but with no reset route (the background runtime, a channel
  // session): only a container restart respawns these.
  const unresettableStale = rows.filter(r => stale.has(r.key) && !r.resettable)
  const resetAllIdle = async () => {
    for (const r of idleStale) {
      try { await reset.mutateAsync(r) } catch { /* surfaced by onError; continue */ }
    }
  }

  const keyLine = !keyStatus.data
    ? i18nT('pages.sessionStatus.key_checking')
    : keyStatus.data.set
      ? i18nT('pages.sessionStatus.key_set')
      : i18nT('pages.sessionStatus.key_not_set')

  return (
    <>
      <PageHeader title={i18nT('pages.sessionStatus.title')} />
      <div className="flex flex-col gap-4 px-4 pb-8 md:px-6">
        <Card>
          <CardTitle>
            <KeyRound className="lucide-inline" aria-hidden="true" />
            {i18nT('pages.sessionStatus.key_title')}
          </CardTitle>
          <p className="mb-2 text-[13px] text-muted">{i18nT('pages.sessionStatus.key_help')}</p>
          <p className="mb-3 text-[12px] text-muted" role="status" data-testid="status-key-state">{keyLine}</p>
          <form
            className="flex items-center gap-2"
            onSubmit={e => { e.preventDefault(); if (apiKey.trim()) save.mutate(apiKey) }}
          >
            <Input
              type="password"
              value={apiKey}
              autoComplete="new-password"
              aria-label={i18nT('pages.sessionStatus.key_title')}
              data-testid="status-key-input"
              onChange={e => setApiKey(e.target.value)}
            />
            <Btn type="submit" primary disabled={!apiKey.trim() || save.isPending} data-testid="status-key-save">
              {save.isPending ? i18nT('pages.account.saving') : i18nT('pages.account.save')}
            </Btn>
          </form>
          {save.isError && (
            <div className="mt-3">
              <ErrorNotice message={save.error instanceof Error ? save.error.message : String(save.error)} />
            </div>
          )}
          {save.isSuccess && (
            <p className="mt-3 text-[12px] text-muted" role="status" data-testid="status-key-saved-note">
              {stale.size > 0
                ? i18nT('pages.sessionStatus.key_saved_stale', { count: stale.size })
                : i18nT('pages.sessionStatus.key_saved_none')}
            </p>
          )}
        </Card>

        <Card>
          <div className="mb-2 flex flex-wrap items-center gap-2">
            <CardTitle>
              <Activity className="lucide-inline" aria-hidden="true" />
              {i18nT('pages.sessionStatus.sessions_title')}
            </CardTitle>
            {idleStale.length > 0 && (
              <Btn className="ml-auto" onClick={() => { void resetAllIdle() }} disabled={reset.isPending} data-testid="status-reset-all">
                <RotateCcw className="lucide-inline" aria-hidden="true" />
                {i18nT('pages.sessionStatus.reset_all_idle', { count: idleStale.length })}
              </Btn>
            )}
          </div>
          <p className="mb-3 text-[12px] text-muted">{i18nT('pages.sessionStatus.sessions_help')}</p>
          {unresettableStale.length > 0 && (
            <p className="mb-3 text-[12px] text-warn" role="status" data-testid="status-needs-restart">
              {i18nT('pages.sessionStatus.needs_container_restart', { count: unresettableStale.length })}
            </p>
          )}
          {resetError && <div className="mb-3"><ErrorNotice message={resetError} /></div>}
          {status.isPending ? (
            <ContentSkeleton />
          ) : status.isError ? (
            <ErrorNotice message={status.error instanceof Error ? status.error.message : String(status.error)} askAgent />
          ) : rows.length === 0 ? (
            <EmptyState icon={<Activity size={24} />} title={i18nT('pages.sessionStatus.empty')} />
          ) : (
            <Table data-testid="status-table">
              <TableHeader>
                <TableRow>
                  <TableHead>{i18nT('pages.sessionStatus.col_session')}</TableHead>
                  <TableHead>{i18nT('pages.sessionStatus.col_backend')}</TableHead>
                  <TableHead>{i18nT('pages.sessionStatus.col_pid')}</TableHead>
                  <TableHead>{i18nT('pages.sessionStatus.col_state')}</TableHead>
                  <TableHead>{i18nT('pages.sessionStatus.col_key')}</TableHead>
                  <TableHead />
                </TableRow>
              </TableHeader>
              <TableBody>
                {rows.map(r => {
                  const st = rowState(r)
                  return (
                    <TableRow key={r.key} data-testid="status-row" data-state={st}>
                      <TableCell className="max-w-[280px] truncate" title={r.key}>{r.title}</TableCell>
                      <TableCell>{r.backend ?? '—'}</TableCell>
                      <TableCell className="font-mono tabular-nums">{r.pid ?? '—'}</TableCell>
                      <TableCell>
                        <span className={`rounded px-1.5 py-0.5 text-[11px] font-medium ${STATE_TONE[st]}`}>{i18nT(STATE_KEY[st])}</span>
                      </TableCell>
                      <TableCell className="text-[12px] text-muted">
                        {r.uses_api_key === false
                          ? i18nT('pages.sessionStatus.key_not_used')
                          : r.uses_api_key == null
                            ? '—'
                            : stale.has(r.key)
                            ? <span className="text-warn">{i18nT('pages.sessionStatus.key_old')}</span>
                            : i18nT('pages.sessionStatus.key_current')}
                      </TableCell>
                      <TableCell className="text-right">
                        {r.resettable && (
                          <Btn
                            onClick={() => reset.mutate(r)}
                            disabled={!canReset(r)}
                            title={r.busy ? i18nT('pages.sessionStatus.reset_wait_idle') : i18nT('pages.sessionStatus.reset_hint')}
                            data-testid="status-reset"
                          >
                            <RotateCcw className="lucide-inline" aria-hidden="true" />
                            {i18nT('pages.sessionStatus.reset')}
                          </Btn>
                        )}
                      </TableCell>
                    </TableRow>
                  )
                })}
              </TableBody>
            </Table>
          )}
        </Card>
      </div>
    </>
  )
}
