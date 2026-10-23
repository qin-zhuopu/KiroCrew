import { useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Folder, Plus } from 'lucide-react'
import { useAppDispatch, useAppSelector } from '../store'
import { createSlot } from '../store/chatSlice'
import { api } from '../api/client'
import { lastActivityEpoch } from './chat/sessionOrder'
import { timeAgo } from '../utils/timeAgo'
import { errMessage } from '../utils/thunkError'
import { PageHeader, Btn, EmptyState } from '../components/ui'
import Clickable from '../components/Clickable'
import ErrorNotice from '../components/ErrorNotice'
import FolderConfigModal from '../components/FolderConfigModal'
import type { ChatFolder, ChatSlot } from '../types'
import { i18nT } from '../i18n/t'

/** The newest chat filed directly in `folderId`, or undefined. */
export function latestChatInFolder(slots: readonly ChatSlot[], folderId: string): ChatSlot | undefined {
  let best: ChatSlot | undefined
  for (const s of slots) {
    if (s.folder_id !== folderId) continue
    if (!best || lastActivityEpoch(s) > lastActivityEpoch(best)) best = s
  }
  return best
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

  const { data, error: loadError } = useQuery<ChatFolder[]>({
    queryKey: ['chat-folders'],
    queryFn: () => api.chatFolders() as Promise<ChatFolder[]>,
  })
  const folders = useMemo(() => (Array.isArray(data) ? data : []), [data])
  const projects = useMemo(
    () => folders
      .filter(f => !f.parent_id && !f.hidden)
      .map(f => ({ folder: f, latest: latestChatInFolder(slots, f.id) }))
      .sort((a, b) => (b.latest ? lastActivityEpoch(b.latest) : b.folder.created_at ?? 0)
        - (a.latest ? lastActivityEpoch(a.latest) : a.folder.created_at ?? 0)),
    [folders, slots],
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
    <div className="mx-auto flex w-full max-w-3xl flex-col gap-4 p-6" data-testid="studio-page">
      <PageHeader
        title={i18nT('pages.studioPage.title')}
        actions={
          <Btn primary data-testid="studio-new-project" onClick={() => setCreating(true)}>
            <Plus size={14} className="lucide-inline" /> {i18nT('pages.studioPage.new_project')}
          </Btn>
        }
      />
      <ErrorNotice message={error || (loadError ? errMessage(loadError) : '')} askAgent />
      {projects.length === 0 && !loadError ? (
        <EmptyState icon={<Folder size={28} />} title={i18nT('pages.studioPage.empty')} />
      ) : (
        <ul className="flex flex-col gap-2" data-testid="studio-project-list">
          {projects.map(({ folder, latest }) => (
            <li key={folder.id}>
              <Clickable
                data-testid="studio-project"
                data-folder-id={folder.id}
                onClick={() => { void openProject(folder) }}
                className="flex items-center gap-3 rounded-lg border border-border bg-bg-accent px-4 py-3 hover:border-border-strong"
              >
                <Folder size={18} className="shrink-0 text-muted" />
                <span className="min-w-0 flex-1">
                  <span className="block truncate font-medium text-text">{folder.name}</span>
                  <span className="block truncate text-[11.5px] text-muted">{folder.project_dir || ''}</span>
                </span>
                <span className="shrink-0 text-[11.5px] text-muted">
                  {opening === folder.id
                    ? i18nT('pages.studioPage.opening')
                    : latest
                      ? timeAgo(lastActivityEpoch(latest))
                      : i18nT('pages.studioPage.no_chat_yet')}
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
          onClose={() => setCreating(false)}
          onSubmit={async draft => {
            await api.createChatFolder(draft.name.trim(), undefined, { create_workspace_dir: true })
            await queryClient.invalidateQueries({ queryKey: ['chat-folders'] })
            setCreating(false)
          }}
        />
      )}
    </div>
  )
}
