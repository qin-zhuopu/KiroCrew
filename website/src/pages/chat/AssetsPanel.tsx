/**
 * The Assets tab: AI-DLC process assets for the active project, as an
 * orchestration-driven two-level tree on the left and a multi-tab file
 * editor/viewer on the right.
 *
 * Unlike a disk listing, the tree is the WORKFLOW PLAN: the backend endpoint
 * `/api/project/aidlc/assets` runs `aidlc engine graph export` in the project
 * dir, crosses it with the active intent's `aidlc-state.md`, and stats each
 * planned document. So level 1 = the stages this intent will execute (in time
 * order, initialization hidden), level 2 = each stage's produced documents
 * shown by LOGICAL NAME. A document already on disk is clickable and opens on
 * the right; one not yet produced is a dimmed "ghost" row.
 *
 * Two highlights: the stage currently in progress (`tree.currentStage`) and the
 * most-recently-modified file (`tree.latest`). The latest file is also opened
 * and made the active right-hand tab, and that follow is FORCED — when a refresh
 * finds a newer latest, the active tab switches to it even if the user had
 * clicked elsewhere (product decision; a later refinement can bind the refresh
 * to chat events instead of a timer).
 *
 * Contract and rationale: docs/design/aidlc-assets-panel.design.zh.md.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { ChevronRight, CircleDot, Dot, FileText, Layers, MessageCircleQuestion, RefreshCw, X } from 'lucide-react'
import { api } from '../../api/client'
import type { AidlcAssetStage, AidlcAssetDoc } from '../../api/client/files'
import MarkdownPanel, { type MarkdownPanelHandle } from '../../components/MarkdownPanel'
import ErrorNotice from '../../components/ErrorNotice'
import { ContentSkeleton } from '../../components/ui'
import Clickable from '../../components/Clickable'
import { fetchFileRead, fileReadQueryKey, FILE_READ_STALE_MS, isPartialRead } from '../../utils/fileReadQuery'
import { pathBasename, stripTrailingSeparators } from '../../utils/pathBasename'
import { errMessage } from '../../utils/thunkError'

/** How often the tree is re-fetched while the panel is visible. The agent
 *  writes assets out of band, so a short poll keeps the tree and the
 *  follow-latest behaviour live; hidden panels stop polling (see `enabled`). */
const ASSETS_REFETCH_MS = 7_000

/** Debounce before the asset editor saves after the user stops typing. Short
 *  enough that a save lands almost immediately, long enough not to write on
 *  every keystroke. A pending save is flushed on tab switch / unmount. */
const ASSET_AUTOSAVE_MS = 800

/** Short label for a right-hand doc tab: the file's basename (the tree already
 *  shows the logical name, and a tab strip wants something compact). */
function docTabLabel(path: string): string {
  return pathBasename(stripTrailingSeparators(path)) || path
}

/** React Query over the backend-assembled tree, keyed by project dir. */
function useAssetTree(projectDir: string, active: boolean) {
  return useQuery({
    queryKey: ['aidlc-assets', projectDir],
    queryFn: ({ signal }) => api.aidlcAssets(projectDir, signal),
    enabled: !!projectDir && active,
    refetchInterval: active ? ASSETS_REFETCH_MS : false,
    staleTime: 3_000,
    retry: false,
  })
}

/**
 * One open document on the right, loaded and rendered through the shared file
 * editor. Mounted only while it is the active tab (background tabs keep only
 * their path in the parent's list), so at most one editor buffer is live.
 */
function AssetDocBody({ path, active, onFileSave }: {
  path: string
  active: boolean
  onFileSave: (filePath: string, content: string) => Promise<void>
}) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const panelRef = useRef<MarkdownPanelHandle>(null)
  const [buffer, setBuffer] = useState<{ content: string; binary: boolean; partial: boolean; saved: string } | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    setBuffer(null)
    setError(null)
    void (async () => {
      try {
        const r = await qc.fetchQuery({
          queryKey: fileReadQueryKey(path),
          queryFn: ({ signal }) => fetchFileRead(path, signal),
          staleTime: FILE_READ_STALE_MS,
        })
        if (cancelled) return
        if (r.ok) {
          setBuffer({ content: r.text, binary: r.binary, partial: isPartialRead(r), saved: r.text })
        } else if (r.status === 404) {
          setError(t('pages.chat.assets.file_gone'))
        } else {
          setError(t('pages.chat.assets.read_failed', { reason: t('pages.chatPage.http_status', { status: r.status }) }))
        }
      } catch (e) {
        if (!cancelled) setError(t('pages.chat.assets.read_failed', { reason: errMessage(e) || t('pages.chatPage.unknown_error') }))
      }
    })()
    return () => { cancelled = true }
  }, [path, qc, t])

  const save = useCallback(async (filePath: string, content: string) => {
    await onFileSave(filePath, content)
    setBuffer(prev => (prev ? { ...prev, saved: content, content } : prev))
  }, [onFileSave])

  // ── Auto-save ──
  // The asset editor saves on its own a short beat after the user stops typing,
  // so there is no explicit Save step. A single pending timer per open doc; the
  // latest edit replaces any earlier scheduled write. On unmount / tab switch
  // the pending write is FLUSHED (saved immediately) so a fast switch never
  // drops the last keystrokes.
  const saveTimer = useRef<ReturnType<typeof setTimeout> | null>(null)
  const pending = useRef<string | null>(null)
  const savedRef = useRef<string>('')
  savedRef.current = buffer?.saved ?? ''

  const flushSave = useCallback(() => {
    if (saveTimer.current) { clearTimeout(saveTimer.current); saveTimer.current = null }
    const text = pending.current
    pending.current = null
    if (text != null && text !== savedRef.current) void save(path, text)
  }, [save, path])

  const onEdit = useCallback((c: string) => {
    setBuffer(prev => (prev ? { ...prev, content: c } : prev))
    pending.current = c
    if (saveTimer.current) clearTimeout(saveTimer.current)
    saveTimer.current = setTimeout(() => {
      saveTimer.current = null
      const text = pending.current
      pending.current = null
      if (text != null && text !== savedRef.current) void save(path, text)
    }, ASSET_AUTOSAVE_MS)
  }, [save, path])

  // Flush any pending write when this doc body unmounts (tab switch / close) or
  // the path changes, so edits are never lost to a quick navigation.
  useEffect(() => flushSave, [flushSave])

  if (error) return <ErrorNotice variant="inline" className="m-2" message={error} />
  if (!buffer) return <div className="p-3"><ContentSkeleton /></div>
  return (
    <MarkdownPanel
      ref={panelRef}
      embedded
      active={active}
      startInEdit
      filePath={path}
      content={buffer.content}
      binary={buffer.binary}
      partial={buffer.partial}
      savedBaseline={buffer.saved}
      onContentChange={onEdit}
      onDiskContent={(c, binary, partial) => setBuffer(prev => (prev ? {
        ...prev, content: c, saved: c,
        binary: binary === undefined ? prev.binary : binary,
        partial: partial === undefined ? prev.partial : partial,
      } : prev))}
      onSave={save}
      onClose={() => { /* tab close is owned by the strip below */ }}
      liveWatch
    />
  )
}

/** The two-pane Assets tab body. */
export default function AssetsPanel({
  projectDir, active = true, onFileSave,
}: {
  projectDir: string
  /** False while kept mounted in a hidden panel — pauses polling + editor handlers. */
  active?: boolean
  /** The host's `/api/file-write` saver (shared with every other file surface). */
  onFileSave: (filePath: string, content: string) => Promise<void>
}) {
  const { t } = useTranslation()
  const { data: tree, isLoading, isError, error, refetch, isFetching } = useAssetTree(projectDir, active)

  // Right-hand open docs (absolute paths) and which one is active.
  const [openPaths, setOpenPaths] = useState<string[]>([])
  const [activePath, setActivePath] = useState<string | null>(null)
  // The most-recently-changed present file, for the left-tree highlight only.
  // (The active-tab choice is `focus`, which may differ — e.g. an unanswered
  // questions file outranks the merely-newest file.)
  const latest = tree?.status === 'ok' ? (tree.latest ?? null) : null

  // Collapsed stages (default all expanded — an intent has a handful of stages).
  const [collapsed, setCollapsed] = useState<ReadonlySet<string>>(new Set())
  const toggleStage = useCallback((slug: string) => {
    setCollapsed(prev => {
      const next = new Set(prev)
      if (next.has(slug)) next.delete(slug); else next.add(slug)
      return next
    })
  }, [])

  const openDoc = useCallback((path: string) => {
    setOpenPaths(prev => (prev.includes(path) ? prev : [...prev, path]))
    setActivePath(path)
  }, [])

  const closeDoc = useCallback((path: string) => {
    setOpenPaths(prev => {
      const next = prev.filter(p => p !== path)
      setActivePath(cur => (cur === path ? (next[next.length - 1] ?? null) : cur))
      return next
    })
  }, [])

  // Force-follow the priority mechanism's choice: whenever the backend's
  // `focus` changes, open it and make it the active tab — even if the user had
  // switched tabs. `focus` outranks `latest`: a stage waiting on unanswered
  // questions wins over the merely-newest file (see the focus ladder in
  // file_api/aidlc_assets.py).
  const focus = tree?.status === 'ok' ? (tree.focus ?? null) : null
  const followedFocus = useRef<string | null>(null)
  useEffect(() => {
    if (!focus) return
    if (followedFocus.current === focus) return
    followedFocus.current = focus
    setOpenPaths(prev => (prev.includes(focus) ? prev : [...prev, focus]))
    setActivePath(focus)
  }, [focus])

  const stages = useMemo<AidlcAssetStage[]>(
    () => (tree?.status === 'ok' ? (tree.stages ?? []) : []),
    [tree],
  )
  const currentStage = tree?.status === 'ok' ? (tree.currentStage ?? null) : null
  const scope = tree?.status === 'ok' ? (tree.scope ?? null) : null

  // ── Empty / error states ──
  const body = (() => {
    if (isLoading) return <div className="p-3"><ContentSkeleton /></div>
    if (isError) {
      return (
        <ErrorNotice
          variant="inline"
          className="m-2"
          message={t('pages.chat.assets.tree_failed', { reason: errMessage(error) || t('pages.chatPage.unknown_error') })}
        />
      )
    }
    if (tree?.status === 'no-active-intent') {
      return <div className="px-3 py-6 text-[12px] text-muted leading-relaxed">{t('pages.chat.assets.no_active_intent')}</div>
    }
    if (tree?.status === 'aidlc-unavailable') {
      return <div className="px-3 py-6 text-[12px] text-muted leading-relaxed">{t('pages.chat.assets.aidlc_unavailable')}</div>
    }
    if (stages.length === 0) {
      return <div className="px-3 py-6 text-[12px] text-muted leading-relaxed">{t('pages.chat.assets.empty')}</div>
    }
    return stages.map(stage => (
      <StageNode
        key={stage.slug}
        stage={stage}
        open={!collapsed.has(stage.slug)}
        isCurrent={stage.slug === currentStage}
        latest={latest}
        activePath={activePath}
        onToggle={() => toggleStage(stage.slug)}
        onOpenDoc={openDoc}
      />
    ))
  })()

  return (
    <div className="absolute inset-0 flex min-h-0">
      {/* ── Left: stage → document tree ── */}
      <div className="flex w-64 min-w-[200px] max-w-[40%] shrink-0 flex-col border-r border-border bg-bg">
        <div className="flex flex-col gap-0.5 px-3 py-1.5 shrink-0 border-b border-border">
          <div className="flex items-center gap-2">
            <Layers className="lucide-inline text-muted shrink-0" aria-hidden="true" />
            <span className="truncate text-[12px] font-medium text-text-strong" title={tree?.status === 'ok' ? tree.intent : undefined}>
              {tree?.status === 'ok' && tree.intent ? tree.intent : t('pages.chat.assets.title')}
            </span>
            <button
              className="ml-auto flex items-center justify-center w-6 h-6 rounded-md text-muted hover:text-text hover:bg-bg-hover cursor-pointer border-none bg-transparent shrink-0 disabled:opacity-50"
              onClick={() => refetch()}
              disabled={isFetching}
              aria-label={t('pages.chat.assets.refresh')}
              title={t('pages.chat.assets.refresh')}
            >
              <RefreshCw className={`lucide-inline ${isFetching ? 'animate-spin motion-reduce:animate-none' : ''}`} aria-hidden="true" />
            </button>
          </div>
          {scope && (
            <div className="flex items-center gap-1 pl-6 text-[11px] text-muted">
              <span>{t('pages.chat.assets.scope_label')}</span>
              <span className="rounded px-1.5 py-0.5 bg-accent-subtle text-accent font-medium tabular-nums">{scope}</span>
            </div>
          )}
        </div>
        <div className="flex-1 min-h-0 overflow-auto py-1">{body}</div>
      </div>

      {/* ── Right: multi-tab document viewer/editor ── */}
      <div className="relative flex-1 min-w-0 min-h-0 flex flex-col">
        {openPaths.length > 0 ? (
          <>
            {/* Tab strip */}
            <div role="tablist" className="flex items-stretch gap-0.5 shrink-0 overflow-x-auto border-b border-border bg-bg px-1">
              {openPaths.map(path => {
                const isActive = path === activePath
                return (
                  <div
                    key={path}
                    role="tab"
                    tabIndex={isActive ? 0 : -1}
                    aria-selected={isActive}
                    className={`group flex items-center gap-1 max-w-[180px] pl-2 pr-1 py-1.5 text-[12px] cursor-pointer border-b-2 -mb-px outline-none focus-visible:ring-1 focus-visible:ring-accent ${isActive ? 'border-accent text-text-strong' : 'border-transparent text-muted hover:text-text'}`}
                    onClick={() => setActivePath(path)}
                    onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); setActivePath(path) } }}
                    title={path}
                  >
                    <FileText className="lucide-inline shrink-0" aria-hidden="true" />
                    <span className="truncate">{docTabLabel(path)}</span>
                    <button
                      className="shrink-0 flex items-center justify-center w-4 h-4 rounded hover:bg-bg-hover text-muted hover:text-text border-none bg-transparent cursor-pointer opacity-60 group-hover:opacity-100"
                      onClick={(e) => { e.stopPropagation(); closeDoc(path) }}
                      aria-label={t('pages.chat.assets.close_tab')}
                      title={t('pages.chat.assets.close_tab')}
                    >
                      <X className="lucide-inline" aria-hidden="true" />
                    </button>
                  </div>
                )
              })}
            </div>
            {/* Active doc body */}
            <div className="relative flex-1 min-h-0">
              {activePath && (
                <AssetDocBody key={activePath} path={activePath} active={active} onFileSave={onFileSave} />
              )}
            </div>
          </>
        ) : (
          <div className="flex h-full items-center justify-center p-6 text-center text-[12px] text-muted">
            {t('pages.chat.assets.pick_prompt')}
          </div>
        )}
      </div>
    </div>
  )
}

/** One stage (level 1) and its documents (level 2). */
function StageNode({ stage, open, isCurrent, latest, activePath, onToggle, onOpenDoc }: {
  stage: AidlcAssetStage
  open: boolean
  isCurrent: boolean
  latest: string | null
  activePath: string | null
  onToggle: () => void
  onOpenDoc: (path: string) => void
}) {
  const { t } = useTranslation()
  return (
    <div>
      <Clickable
        className={`flex items-center gap-1 w-full px-2 py-1.5 text-left text-[12px] font-medium rounded-md hover:bg-bg-hover ${isCurrent ? 'text-accent bg-accent-subtle' : 'text-text'}`}
        onClick={onToggle}
        aria-expanded={open}
        aria-current={isCurrent ? 'step' : undefined}
      >
        <ChevronRight className={`lucide-inline shrink-0 text-muted transition-transform ${open ? 'rotate-90' : ''}`} aria-hidden="true" />
        <span className="truncate">{stage.name}</span>
        {isCurrent && (
          <CircleDot className="lucide-inline shrink-0 text-accent" aria-hidden="true" aria-label={t('pages.chat.assets.current_stage')} />
        )}
        <span className="ml-auto text-[10px] text-muted tabular-nums">{stage.docs.length}</span>
      </Clickable>
      {open && stage.docs.map(doc => (
        <DocRow
          key={doc.path}
          doc={doc}
          isLatest={doc.path === latest}
          isActive={doc.path === activePath}
          onOpen={() => onOpenDoc(doc.path)}
        />
      ))}
    </div>
  )
}

/** One produced document (level 2). Present → clickable; ghost → dimmed and
 *  inert. Shows the LOGICAL name. Questions files get a distinct icon and, when
 *  they still have unanswered questions, a loud "needs answers" treatment to
 *  pull attention. The latest-modified doc is marked. */
function DocRow({ doc, isLatest, isActive, onOpen }: {
  doc: AidlcAssetDoc
  isLatest: boolean
  isActive: boolean
  onOpen: () => void
}) {
  const { t } = useTranslation()
  const isQuestions = doc.kind === 'questions'
  const Icon = isQuestions ? MessageCircleQuestion : FileText
  // A generated questions file whose answers are not all filled in: the top
  // thing the user should act on. Marked loud even when it is not the active tab.
  const needsAnswers = isQuestions && doc.present && doc.answered === false

  if (!doc.present) {
    return (
      <div
        className="flex items-center gap-1.5 w-full pl-7 pr-2 py-1 text-left text-[12px] text-muted/50 cursor-default select-none"
        aria-disabled="true"
        title={t('pages.chat.assets.ghost_not_generated')}
      >
        <Icon className="lucide-inline shrink-0 opacity-50" aria-hidden="true" />
        <span className="truncate italic">{doc.artifact}</span>
      </div>
    )
  }

  const base = 'flex items-center gap-1.5 w-full pl-7 pr-2 py-1 text-left text-[12px] rounded-md'
  const tone = needsAnswers
    // Warn tone + weight, so an unanswered questions file stands out from
    // ordinary docs at a glance whether or not it is selected.
    ? (isActive ? 'bg-warn-subtle text-warn font-semibold' : 'text-warn font-semibold hover:bg-warn-subtle/50')
    : isActive
      ? 'bg-accent-subtle text-accent'
      : `text-text hover:bg-bg-hover${isQuestions ? ' font-medium' : ''}`

  return (
    <Clickable
      className={`${base} ${tone}`}
      onClick={onOpen}
      title={needsAnswers ? t('pages.chat.assets.questions_unanswered') : doc.artifact}
      aria-current={isActive}
    >
      <Icon className={`lucide-inline shrink-0 ${needsAnswers ? 'text-warn' : isQuestions ? 'text-accent' : ''}`} aria-hidden="true" />
      <span className="truncate">{doc.artifact}</span>
      {needsAnswers && (
        <span
          className="ml-auto shrink-0 rounded-full px-1.5 py-0.5 text-[10px] font-semibold bg-warn-subtle text-warn"
          aria-label={t('pages.chat.assets.questions_unanswered')}
        >
          {t('pages.chat.assets.needs_answers_badge')}
        </span>
      )}
      {isLatest && !needsAnswers && (
        <Dot className="lucide-inline shrink-0 text-ok -ml-1" aria-hidden="true" aria-label={t('pages.chat.assets.latest_updated')} />
      )}
    </Clickable>
  )
}
