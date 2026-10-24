import { describe, it, expect } from 'vitest'
import { filterAndSortProjects, latestChatInFolder } from '../pages/StudioPage'
import type { ChatFolder, ChatSlot } from '../types'

const slot = (key: string, folder_id: string | undefined, modified: number) =>
  ({ key, folder_id, modified } as unknown as ChatSlot)

describe('latestChatInFolder', () => {
  it('picks the most recently active chat filed in the folder', () => {
    const slots = [slot('a', 'f1', 10), slot('b', 'f1', 30), slot('c', 'f2', 99), slot('d', undefined, 50)]
    expect(latestChatInFolder(slots, 'f1')?.key).toBe('b')
  })
  it('is undefined for a folder with no chat', () => {
    expect(latestChatInFolder([slot('c', 'f2', 1)], 'f1')).toBeUndefined()
  })
})

const project = (id: string, name: string, created_at: number, scope?: string) =>
  ({ folder: { id, name, order: 0, project_dir: `/w/${id}`, created_at, project_scope: scope ?? null } as ChatFolder, latest: undefined })

const PROJECTS = [project('a', 'beta', 1, 'citizen-prototype'), project('b', 'Alpha', 3, 'citizen-full'), project('c', 'gamma', 2)]
const names = (rows: ReturnType<typeof filterAndSortProjects>) => rows.map(p => p.folder.id)

describe('filterAndSortProjects', () => {
  it('sorts by name in the app locale, not by id', () => {
    expect(names(filterAndSortProjects(PROJECTS, '', 'all', 'name'))).toEqual(['b', 'a', 'c'])
  })
  it('sorts newest-created first, and falls back to creation time without a chat', () => {
    expect(names(filterAndSortProjects(PROJECTS, '', 'all', 'created'))).toEqual(['b', 'c', 'a'])
    expect(names(filterAndSortProjects(PROJECTS, '', 'all', 'recent'))).toEqual(['b', 'c', 'a'])
  })
  it('filters by project type, including the untyped bucket', () => {
    expect(names(filterAndSortProjects(PROJECTS, '', 'citizen-full', 'recent'))).toEqual(['b'])
    expect(names(filterAndSortProjects(PROJECTS, '', 'none', 'recent'))).toEqual(['c'])
  })
  it('matches the query case-insensitively on name and on project dir', () => {
    expect(names(filterAndSortProjects(PROJECTS, 'ALP', 'all', 'recent'))).toEqual(['b'])
    expect(names(filterAndSortProjects(PROJECTS, '/w/c', 'all', 'recent'))).toEqual(['c'])
  })
})
