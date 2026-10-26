/**
 * AssetsPanel: the asset editor auto-saves a short beat after the user stops
 * typing, with no explicit Save step, and flushes a pending write when the doc
 * unmounts (tab switch / close).
 *
 * MarkdownPanel is stubbed to a button that calls `onContentChange` — the exact
 * seam the real Pierre editor drives through `handleChange` — so the test
 * exercises the debounce + save wiring deterministically, without the real
 * editor. The gateway file endpoints are mocked.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen, fireEvent, act } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'

// ── Mocks ──
// The editor surface: a button that reports an edit to its host, plus a readout
// of the content it was handed (to prove the buffer tracks edits).
vi.mock('../components/MarkdownPanel', async () => {
  const { forwardRef } = await import('react')
  return {
    default: forwardRef((props: { content: string; onContentChange: (c: string) => void }, _ref) => (
      <div>
        <div data-testid="editor-content">{props.content}</div>
        <button data-testid="edit" onClick={() => props.onContentChange(props.content + 'X')}>edit</button>
      </div>
    )),
  }
})

// One present questions doc so the tree has a focusable, openable asset.
const TREE = {
  status: 'ok',
  space: 'default',
  intent: 'demo-intent',
  scope: 'citizen-prototype',
  currentStage: 'intent-capture',
  latest: '/p/aidlc/spaces/default/intents/demo/ideation/intent-capture/intent-capture-questions.md',
  focus: '/p/aidlc/spaces/default/intents/demo/ideation/intent-capture/intent-capture-questions.md',
  stages: [
    {
      number: '1.1', slug: 'intent-capture', name: 'Intent Capture', phase: 'ideation', progress: 'in-progress',
      docs: [
        {
          artifact: 'intent-capture-questions',
          path: '/p/aidlc/spaces/default/intents/demo/ideation/intent-capture/intent-capture-questions.md',
          present: true, mtime: 100, kind: 'questions', answered: false,
        },
      ],
    },
  ],
}

vi.mock('../api/client', () => ({
  api: { aidlcAssets: vi.fn().mockResolvedValue(TREE) },
}))

vi.mock('../utils/fileReadQuery', () => ({
  fetchFileRead: vi.fn().mockResolvedValue({ text: 'hello', ok: true, status: 200, binary: false, truncated: false, redacted: false, lossy: false }),
  fileReadQueryKey: (p: string) => ['file-read', p],
  FILE_READ_STALE_MS: 10_000,
  isPartialRead: () => false,
}))

const AssetsPanel = (await import('../pages/chat/AssetsPanel')).default

function mount(onFileSave: (p: string, c: string) => Promise<void>) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <AssetsPanel projectDir="/p" active onFileSave={onFileSave} />
    </QueryClientProvider>,
  )
}

describe('AssetsPanel auto-save', () => {
  beforeEach(() => { vi.useFakeTimers({ shouldAdvanceTime: true }) })
  afterEach(() => { vi.useRealTimers(); vi.clearAllMocks() })

  it('saves a short beat after an edit, with no explicit Save', async () => {
    const onFileSave = vi.fn().mockResolvedValue(undefined)
    mount(onFileSave)
    // The focus doc opens itself as the active tab; wait for the editor stub.
    const editBtn = await screen.findByTestId('edit')

    fireEvent.click(editBtn) // one edit
    // Nothing saved yet — the debounce has not elapsed.
    expect(onFileSave).not.toHaveBeenCalled()

    await act(async () => { await vi.advanceTimersByTimeAsync(900) })
    expect(onFileSave).toHaveBeenCalledTimes(1)
    expect(onFileSave.mock.calls[0][1]).toBe('helloX')
  })

  it('coalesces rapid edits into one save of the latest content', async () => {
    const onFileSave = vi.fn().mockResolvedValue(undefined)
    mount(onFileSave)
    const editBtn = await screen.findByTestId('edit')

    fireEvent.click(editBtn)
    await act(async () => { await vi.advanceTimersByTimeAsync(300) })
    fireEvent.click(editBtn) // resets the timer; content is now 'helloXX'
    await act(async () => { await vi.advanceTimersByTimeAsync(300) })
    expect(onFileSave).not.toHaveBeenCalled() // timer kept resetting

    await act(async () => { await vi.advanceTimersByTimeAsync(900) })
    expect(onFileSave).toHaveBeenCalledTimes(1)
    expect(onFileSave.mock.calls[0][1]).toBe('helloXX')
  })
})
