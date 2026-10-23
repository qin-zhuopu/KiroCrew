import { describe, it, expect } from 'vitest'
import { latestChatInFolder } from '../pages/StudioPage'
import type { ChatSlot } from '../types'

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
