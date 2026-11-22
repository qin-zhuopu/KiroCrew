/**
 * The chat header's background-command marker: how many of the harness's own
 * background calls this session is still running, and a click through to the
 * Background tab's live output.
 *
 * A background command's END is a notice row, but its START makes no transcript
 * row at all, so without this the only way to learn that a shell is still
 * running behind an answered turn is to open the side panel and look. The
 * marker shows nothing unless the session's harness actually reports tasks
 * (`supported`), so a kiro-cli chat never grows a permanent zero.
 *
 * Suppressed while the chat is disconnected: `useQuery` then keeps the last
 * good count, and a stale number presented as live is worse than no marker.
 */
import { useQuery } from '@tanstack/react-query'
import { SquareTerminal } from 'lucide-react'
import { api } from '../api/client'
import { i18nT } from '../i18n/t'
import { useAppDispatch, useAppSelector } from '../store'
import { openActivityToTab } from '../store/chatSlice'
import Clickable from './Clickable'

/** How often the marker re-reads the count. A background command lasts seconds
 *  to minutes; this is the same order as the panel's own list poll, so the
 *  header and the tab never disagree for long. */
export const BACKGROUND_CHIP_REFETCH_MS = 5000

export default function BackgroundTasksChip({ slotKey, crowded = false }: { slotKey?: string; crowded?: boolean }) {
  const connected = useAppSelector(s => s.dashboard.connected)
  const dispatch = useAppDispatch()
  const { data } = useQuery({
    queryKey: ['background-tasks', slotKey],
    queryFn: () => api.chatSlotBackgroundTasks(slotKey as string),
    enabled: !!slotKey && connected,
    refetchInterval: connected ? BACKGROUND_CHIP_REFETCH_MS : false,
    refetchIntervalInBackground: false,
  })
  const running = (data?.tasks ?? []).filter(task => !task.ended).length
  if (!slotKey || !connected || !data?.supported || running <= 0) return null
  const hint = i18nT('components.backgroundTasksChip.hint')
  return (
    <Clickable
      className={`pointer-events-auto hidden shrink-0 items-center gap-1 rounded-md border border-border bg-bg-hover px-2 py-0.5 text-[11px] text-muted hover:text-text ${crowded ? '@[64rem]/chathead:inline-flex' : '@[44rem]/chathead:inline-flex'}`}
      title={hint}
      aria-label={i18nT('components.backgroundTasksChip.open', { count: running })}
      onClick={() => dispatch(openActivityToTab('background'))}
      data-testid="background-tasks-chip"
    >
      <SquareTerminal size={11} className="shrink-0" aria-hidden />
      <span className="whitespace-nowrap">{i18nT('components.backgroundTasksChip.running', { count: running })}</span>
      <span className="sr-only">{hint}</span>
    </Clickable>
  )
}