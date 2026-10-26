import { useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Folder, Plus } from 'lucide-react'
import { useAppDispatch, useAppSelector } from '../store'
import { createSlot } from '../store/chatSlice'
import { PREFILL_STORAGE_KEY } from '../utils/navIntent'
import { api } from '../api/client'
import { lastActivityEpoch } from './chat/sessionOrder'
import { errMessage } from '../utils/thunkError'
import { PageHeader, Btn, EmptyState, SearchInput } from '../components/ui'
import Clickable from '../components/Clickable'
import ErrorNotice from '../components/ErrorNotice'
import FolderConfigModal from '../components/FolderConfigModal'
import ProjectTypeSwitch, { projectTypeLabel, type ProjectType } from '../components/ProjectTypeSwitch'
import { useDefaultProjectType } from '../hooks/useDefaultProjectType'
import type { ChatFolder, ChatSlot } from '../types'
import { i18nT } from '../i18n/t'
// Name ordering uses compareText so it does not depend on the browser locale.
import { compareText, fmtDateFields } from '../i18n/format'

/** The newest chat filed directly in `folderId`, or undefined. */
export function latestChatInFolder(slots: readonly ChatSlot[], folderId: string): ChatSlot | undefined {
  let best: ChatSlot | undefined
  for (const s of slots) {
    if (s.folder_id !== folderId) continue
    if (!best || lastActivityEpoch(s) > lastActivityEpoch(best)) best = s
  }
  return best
}

export type StudioTypeFilter = 'all' | 'citizen-prototype' | 'citizen-full' | 'none'
export type StudioSort = 'recent' | 'created' | 'name'
type StudioProject = { folder: ChatFolder; latest: ChatSlot | undefined }

const activityOf = (p: StudioProject) => (p.latest ? lastActivityEpoch(p.latest) : p.folder.created_at ?? 0)

/** Shared by the toolbar's two selects so they stay the same size. */
const SELECT_CLASS = 'bg-bg-elevated border border-border rounded-md px-2 py-1.5 text-text text-[13px] font-body outline-hidden focus-ring cursor-pointer'

/** The toolbar's three controls applied to the project list, in one pure call. */
export function filterAndSortProjects(
  projects: readonly StudioProject[], query: string, type: StudioTypeFilter, sort: StudioSort,
): StudioProject[] {
  const q = query.trim().toLowerCase()
  const out = projects.filter(({ folder }) => {
    if (type === 'none' ? !!folder.project_scope : type !== 'all' && folder.project_scope !== type) return false
    if (!q) return true
    return folder.name.toLowerCase().includes(q) || (folder.project_dir || '').toLowerCase().includes(q)
  })
  if (sort === 'name') return out.sort((a, b) => compareText(a.folder.name, b.folder.name))
  if (sort === 'created') return out.sort((a, b) => (b.folder.created_at ?? 0) - (a.folder.created_at ?? 0))
  return out.sort((a, b) => activityOf(b) - activityOf(a))
}

/**
 * AI Studio, the home page: "New project" (the same name-only New folder form,
 * which creates ~/workspaces/<name>) and the project list, which IS the
 * top-level folder list. Opening a project goes to its most recent chat, or
 * starts one in it when it has none.
 */
export default function StudioPage() {
  const navigate = useNavigate()
  const dispatch = useAppDispatch()
  const queryClient = useQueryClient()
  const slots = useAppSelector(s => s.dashboard.slots)
  const [creating, setCreating] = useState(false)
  const [opening, setOpening] = useState('')
  const [error, setError] = useState('')
  const { defaultType, setDefaultType } = useDefaultProjectType()

  const { data, error: loadError } = useQuery<ChatFolder[]>({
    queryKey: ['chat-folders'],
    queryFn: () => api.chatFolders() as Promise<ChatFolder[]>,
  })
  const [query, setQuery] = useState('')
  const [typeFilter, setTypeFilter] = useState<StudioTypeFilter>('all')
  const [sortBy, setSortBy] = useState<StudioSort>('recent')
  const folders = useMemo(() => (Array.isArray(data) ? data : []), [data])
  const allProjects = useMemo(
    () => folders
      .filter(f => !f.parent_id && !f.hidden)
      .map(f => ({ folder: f, latest: latestChatInFolder(slots, f.id) })),
    [folders, slots],
  )
  const projects = useMemo(
    () => filterAndSortProjects(allProjects, query, typeFilter, sortBy),
    [allProjects, query, typeFilter, sortBy],
  )

  const openProject = async (f: ChatFolder) => {
    if (opening) return
    setError('')
    const latest = latestChatInFolder(slots, f.id)
    if (latest) {
      navigate(`/chat?sid=${encodeURIComponent(latest.key)}`)
      return
    }
    setOpening(f.id)
    try {
      const slot = await dispatch(createSlot({ folder_id: f.id, agent: f.default_agent || undefined })).unwrap()
      if (slot?.key) navigate(`/chat?sid=${encodeURIComponent(slot.key)}`)
    } catch (err) {
      setError(errMessage(err) || i18nT('pages.studioPage.open_failed'))
    } finally {
      setOpening('')
    }
  }

  return (
    <div className="mx-auto flex w-full max-w-6xl flex-col gap-4 p-6" data-testid="studio-page">
      <PageHeader
        title={i18nT('pages.studioPage.title')}
        actions={
          <span className="flex items-center gap-3">
          <span className="flex items-center gap-2 text-[12px] text-muted" data-testid="studio-default-type">
            {i18nT('components.projectType.default_label')}
            <ProjectTypeSwitch value={defaultType} onChange={(v: ProjectType) => setDefaultType(v)} testId="studio-default-type-switch" />
          </span>
          <Btn primary data-testid="studio-new-project" onClick={() => setCreating(true)}>
            <Plus size={14} className="lucide-inline" /> {i18nT('pages.studioPage.new_project')}
          </Btn>
          </span>
        }
      />
      <ErrorNotice message={error || (loadError ? errMessage(loadError) : '')} askAgent />
      {allProjects.length > 0 && (
        <div className="flex flex-wrap items-center gap-2" data-testid="studio-toolbar">
          <SearchInput
            value={query}
            onChange={e => setQuery(e.target.value)}
            data-testid="studio-search"
            placeholder={i18nT('pages.studioPage.search_placeholder')}
            aria-label={i18nT('pages.studioPage.search_placeholder')}
            className="min-w-[180px] flex-1"
          />
          <select
            data-testid="studio-type-filter"
            aria-label={i18nT('pages.studioPage.filter_type')}
            value={typeFilter}
            onChange={e => setTypeFilter(e.target.value as StudioTypeFilter)}
            className={SELECT_CLASS}
          >
            <option value="all">{i18nT('pages.studioPage.filter_all')}</option>
            <option value="citizen-prototype">{i18nT('components.projectType.prototype')}</option>
            <option value="citizen-full">{i18nT('components.projectType.app')}</option>
            <option value="none">{i18nT('pages.studioPage.filter_untyped')}</option>
          </select>
          <select
            data-testid="studio-sort"
            aria-label={i18nT('pages.studioPage.sort_label')}
            value={sortBy}
            onChange={e => setSortBy(e.target.value as StudioSort)}
            className={SELECT_CLASS}
          >
            <option value="recent">{i18nT('pages.studioPage.sort_recent')}</option>
            <option value="created">{i18nT('pages.studioPage.sort_created')}</option>
            <option value="name">{i18nT('pages.studioPage.sort_name')}</option>
          </select>
        </div>
      )}
      {allProjects.length === 0 && !loadError ? (
        <EmptyState icon={<Folder size={28} />} title={i18nT('pages.studioPage.empty')} />
      ) : projects.length === 0 && !loadError ? (
        <EmptyState icon={<Folder size={28} />} title={i18nT('pages.studioPage.no_match')} testId="studio-no-match" />
      ) : (
        <ul className="grid grid-cols-[repeat(auto-fill,minmax(240px,1fr))] gap-3" data-testid="studio-project-list">
          {projects.map(({ folder, latest }) => (
            <li key={folder.id} className="flex">
              <Clickable
                data-testid="studio-project"
                data-folder-id={folder.id}
                onClick={() => { void openProject(folder) }}
                className="flex w-full flex-col gap-3 rounded-lg border border-border bg-bg-accent p-4 hover:border-border-strong"
              >
                <span className="flex items-start gap-2">
                  <Folder size={18} className="shrink-0 text-muted" />
                  <span className="min-w-0 flex-1">
                    <span className="block truncate font-medium text-text">{folder.name}</span>
                    <span className="block truncate text-[11.5px] text-muted" title={folder.project_dir || ''}>
                      {folder.project_dir || ''}
                    </span>
                  </span>
                </span>
                <span className="mt-auto flex items-center justify-between">
                  {projectTypeLabel(folder.project_scope)
                    ? (
                      <span data-testid="studio-project-type" className="shrink-0 rounded border border-border px-1.5 py-0.5 text-[11px] text-muted">
                        {projectTypeLabel(folder.project_scope)}
                      </span>
                    )
                    : <span />}
                  <span className="shrink-0 text-[11.5px] text-muted">
                    {opening === folder.id
                      ? i18nT('pages.studioPage.opening')
                      : latest
                        ? fmtDateFields(lastActivityEpoch(latest), {
                            year: 'numeric', month: '2-digit', day: '2-digit',
                            hour: '2-digit', minute: '2-digit', second: '2-digit',
                          })
                        : i18nT('pages.studioPage.no_chat_yet')}
                  </span>
                </span>
              </Clickable>
            </li>
          ))}
        </ul>
      )}
      {creating && (
        <FolderConfigModal
          open={true}
          mode="create"
          folders={folders}
          installedAgents={[]}
          onRetryTags={() => {}}
          nameOnly
          defaultProjectType={defaultType}
          onClose={() => setCreating(false)}
          onSubmit={async draft => {
            const folder = await api.createChatFolder(draft.name.trim(), undefined, { create_workspace_dir: true, project_type: draft.projectType }) as ChatFolder
            await queryClient.invalidateQueries({ queryKey: ['chat-folders'] })
            setCreating(false)
            // Open the new project in a fresh chat with the AI-DLC command for its
            // type and the description already typed, ready to send.
            const slot = await dispatch(createSlot({ folder_id: folder.id, agent: folder.default_agent || undefined })).unwrap()
            if (slot?.key) {
              // /aidlc-<the project's scope>: read back live from the project, the
              // one source of its type; the requested type is the fallback.
              const fresh = (await api.chatFolders() as ChatFolder[]).find(f => f.id === folder.id)
              const scope = fresh?.project_scope || (draft.projectType === 'app' ? 'citizen-full' : 'citizen-prototype')
              const cmd = `/aidlc-${scope}`
              // The chat page's own prefill hand-off: seeds the composer when THIS
              // slot activates (a Redux pendingInput would land in the old slot).
              const prompt = `${cmd} ${draft.description ?? ''}`.trim()
              try { sessionStorage.setItem(PREFILL_STORAGE_KEY, JSON.stringify({ slotKey: slot.key, prompt, ts: Date.now(), autoSend: true })) } catch { /* ignore */ }
              navigate(`/chat?sid=${encodeURIComponent(slot.key)}`)
            }
          }}
        />
      )}
    </div>
  )
}
