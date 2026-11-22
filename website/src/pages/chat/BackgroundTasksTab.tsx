/**
 * The side panel's Background tab: the tool calls a Claude Code session runs in
 * the background, and the live output of the one selected.
 *
 * Two halves. The list is `GET /api/chat/slots/{slot}/background-tasks`, polled
 * while the tab is visible: a background call's end is reported to the chat as a
 * notice row, but its START has none, and a call launched in an earlier turn is
 * not in the transcript at all, so the list has to be read rather than derived.
 * The pane under it polls `.../background-tasks/{id}/output`, which is the file
 * Claude Code writes the command's stdout to, and follows its newest bytes the
 * way a log viewer does -- but only while the reader is at the end, so scrolling
 * up to read something is not undone by the next poll.
 *
 * On a harness that reports no background tasks (`supported: false`) the tab
 * says so plainly: an empty list there would read as "nothing is running" about
 * a harness whose background calls this dashboard cannot see.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { CircleCheck, CircleX, CircleStop, Loader as LoaderIcon, TerminalSquare, Workflow } from 'lucide-react'
import { api } from '../../api/client'
import { i18nT } from '../../i18n/t'
import { useTranslation } from 'react-i18next'
import ErrorNotice from '../../components/ErrorNotice'
import { PanelSectionHeader } from '../../components/ui'
import Clickable from '../../components/Clickable'

/** Cadence of the task list, and of the selected task's output. Both are small
 *  reads of state the gateway already holds, and a background command's output
 *  is only useful while it is still moving, so they run at the same rate as the
 *  Workflows view's own poll. */
export const BACKGROUND_TASKS_POLL_MS = 2500
export const BACKGROUND_OUTPUT_POLL_MS = 1500

/** Slack, in px, for "the output pane is at its end" -- the same value
 *  `ThinkingBlock` and the ActivityViewer log pane use, so the rule for
 *  following a moving tail is one rule in three places. */
const TAIL_SLACK_PX = 20

const isAtEnd = (el: HTMLElement) =>
  el.scrollTop + el.clientHeight >= el.scrollHeight - TAIL_SLACK_PX

function EndState({ ended }: { ended: string }) {
  if (!ended) return <LoaderIcon size={12} className="animate-spin text-muted shrink-0" aria-hidden="true" />
  if (ended === 'failed') return <CircleX size={12} className="text-danger shrink-0" aria-hidden="true" />
  if (ended === 'stopped') return <CircleStop size={12} className="text-muted shrink-0" aria-hidden="true" />
  return <CircleCheck size={12} className="text-ok shrink-0" aria-hidden="true" />
}

export default function BackgroundTasksTab({ slot, active }: { slot: string | null; active: boolean }) {
  const { t } = useTranslation()
  const [selected, setSelected] = useState<string | null>(null)
  const autoScroll = useRef(true)
  const paneRef = useRef<HTMLPreElement>(null)

  const tasksQuery = useQuery({
    queryKey: ['background-tasks', slot],
    queryFn: () => api.chatSlotBackgroundTasks(slot as string),
    enabled: !!slot && active,
    refetchInterval: active ? BACKGROUND_TASKS_POLL_MS : false,
    refetchIntervalInBackground: false,
  })

  const tasks = useMemo(() => tasksQuery.data?.tasks ?? [], [tasksQuery.data])

  // Follow the newest task by default: a user opening this tab is almost always
  // asking "what did I just start", and the newest call is that one. A task they
  // pick explicitly sticks, even after it ends, until they pick another.
  const shownId = selected && tasks.some(task => task.task_id === selected)
    ? selected
    : (tasks[tasks.length - 1]?.task_id ?? null)

  const outputQuery = useQuery({
    queryKey: ['background-task-output', slot, shownId],
    queryFn: () => api.chatSlotBackgroundTaskOutput(slot as string, shownId as string),
    enabled: !!slot && !!shownId && active,
    refetchInterval: active && shownId ? BACKGROUND_OUTPUT_POLL_MS : false,
    refetchIntervalInBackground: false,
  })

  const text = outputQuery.data?.text ?? ''

  // Follow the tail while the reader is at the end; a reader who scrolled up is
  // left where they are and re-arms by scrolling back down (same contract as the
  // reasoning trace and the subagent output pane).
  useEffect(() => {
    if (!autoScroll.current) return
    const el = paneRef.current
    if (el) el.scrollTop = el.scrollHeight
  }, [text])

  useEffect(() => {
    autoScroll.current = true
  }, [shownId])

  const onScroll = useCallback(() => {
    const el = paneRef.current
    if (el) autoScroll.current = isAtEnd(el)
  }, [])

  if (!slot) {
    return (
      <div className="flex items-center justify-center h-full px-6 text-center text-[13px] text-muted">
        {t('pages.chat.backgroundTasks.no_session')}
      </div>
    )
  }

  if (tasksQuery.isError) {
    return (
      <div className="p-3">
        <ErrorNotice message={String((tasksQuery.error as Error | undefined)?.message ?? '')} askAgent />
      </div>
    )
  }

  // No live session is a third answer, not an empty list: a chat whose session
  // has not started cannot have run anything yet, and saying its engine reports
  // nothing would blame the harness for a session that does not exist.
  const noSessionYet = tasksQuery.data && !tasksQuery.data.live
  const unsupported = tasksQuery.data && tasksQuery.data.live && !tasksQuery.data.supported
  const empty = tasksQuery.data && tasksQuery.data.supported && tasks.length === 0
  const shown = tasks.find(task => task.task_id === shownId)

  return (
    <div className="flex flex-col h-full min-h-0">
      <div className="px-3 pt-2 pb-1.5 shrink-0">
        <PanelSectionHeader
          label={t('pages.chat.backgroundTasks.title')}
          count={tasks.length > 0 ? tasks.length : undefined}
        />
      </div>

      {noSessionYet && (
        <div className="px-3 py-2 text-[12.5px] leading-snug text-muted">
          {t('pages.chat.backgroundTasks.session_not_started')}
        </div>
      )}

      {unsupported && (
        <div className="px-3 py-2 text-[12.5px] leading-snug text-muted">
          {t('pages.chat.backgroundTasks.unsupported')}
        </div>
      )}

      {empty && (
        <div className="px-3 py-2 text-[12.5px] leading-snug text-muted">
          {t('pages.chat.backgroundTasks.none_running')}
        </div>
      )}

      {tasks.length > 0 && (
        <ul className="px-2 pb-1 shrink-0 max-h-[38%] overflow-y-auto">
          {tasks.map(task => {
            const isShown = task.task_id === shownId
            return (
              <li key={task.task_id}>
                <Clickable
                  className={`w-full flex items-start gap-2 px-2 py-1.5 rounded-md text-left transition-colors ${isShown ? 'bg-accent-subtle' : 'hover:bg-bg-hover'}`}
                  onClick={() => setSelected(task.task_id)}
                  aria-current={isShown ? 'true' : undefined}
                >
                  <span className="mt-[2px] shrink-0">
                    {task.workflow ? <Workflow size={12} className="text-muted" aria-hidden="true" /> : <TerminalSquare size={12} className="text-muted" aria-hidden="true" />}
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="block text-[12.5px] leading-snug break-words text-text">
                      {task.description || task.task_id}
                    </span>
                    <span className="block text-[11px] text-muted font-mono">
                      {task.task_id}
                      {task.ended ? ` · ${task.ended}` : ''}
                    </span>
                  </span>
                  <span className="mt-[2px]">
                    <EndState ended={task.ended} />
                  </span>
                </Clickable>
              </li>
            )
          })}
        </ul>
      )}

      {shown && (
        <div className="flex flex-col flex-1 min-h-0 border-t border-border mt-1">
          <div className="px-3 py-1.5 flex items-center gap-2 shrink-0">
            <span className="text-[11px] uppercase tracking-wide text-muted shrink-0">
              {t('pages.chat.backgroundTasks.output')}
            </span>
            <span className="text-[11px] text-muted font-mono truncate">{shown.task_id}</span>
          </div>
          {outputQuery.isError ? (
            <div className="px-3 pb-2">
              <ErrorNotice
                message={String((outputQuery.error as Error | undefined)?.message ?? '')}
                askAgent={false}
              />
            </div>
          ) : (
            <pre
              ref={paneRef}
              onScroll={onScroll}
              aria-live="polite"
              data-testid="background-task-output"
              className="flex-1 min-h-0 mx-2 mb-2 overflow-auto rounded-md bg-bg border border-border p-2 text-[11.5px] leading-relaxed font-mono text-text whitespace-pre-wrap break-words"
            >
              {text || (outputQuery.isPending ? i18nT('pages.chat.backgroundTasks.loading') : i18nT('pages.chat.backgroundTasks.no_output_yet'))}
            </pre>
          )}
        </div>
      )}
    </div>
  )
}