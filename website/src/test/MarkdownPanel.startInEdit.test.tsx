/**
 * `startInEdit` (used by the Assets panel) opens an EDITABLE text file straight
 * in the source editor, but must NOT drag a rich type into it.
 *
 * The asset-panel contract the user asked for:
 *   - a `.md` asset opens in EDIT mode (the Pierre source editor mounts), and
 *   - a `.html` asset opens in PREVIEW mode (the rendered HtmlViewer), because
 *     html is a RICH_FILE_TYPE with exactly one renderer and no source editor.
 *
 * `startInEdit` only forces the editor for non-rich types, so html falls
 * through to its viewer even with the flag set. Pierre is stubbed (same reason
 * and precedent as MarkdownPanel.revealLine.test): its stub renders
 * `data-testid="pierre-editor"`, so "edit mode" is observable as that node
 * being present, and "preview mode" as it being absent.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { forwardRef, useImperativeHandle } from 'react'
import { render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { PierreEditorHandle } from '../pierre'

const hoisted = vi.hoisted(() => ({ jumpToLine: vi.fn(), focus: vi.fn() }))

vi.mock('../pierre', async importOriginal => ({
  ...(await importOriginal<Record<string, unknown>>()),
  PierreEditor: forwardRef<PierreEditorHandle, { file: { contents: string } }>(
    function PierreEditorStub({ file }, ref) {
      useImperativeHandle(ref, () => ({ jumpToLine: hoisted.jumpToLine, focus: hoisted.focus }), [])
      return <div data-testid="pierre-editor" data-value={file.contents} />
    },
  ),
  PierreCode: ({ file }: { file: { contents: string } }) => (
    <div data-testid="pierre-code" data-value={file.contents} />
  ),
  PierreFilePair: () => <div data-testid="pierre-diff" />,
}))

vi.mock('../api/client', () => ({
  api: {
    artifacts: vi.fn().mockResolvedValue({ artifacts: [] }),
    artifact: vi.fn().mockResolvedValue({}),
    fileDiff: vi.fn().mockResolvedValue({ diff: '', original: '', status: 'clean' }),
    revealPath: vi.fn(),
  },
}))

const { default: MarkdownPanel } = await import('../components/MarkdownPanel')

const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
const wrapper = ({ children }: { children: React.ReactNode }) => (
  <MemoryRouter><QueryClientProvider client={qc}>{children}</QueryClientProvider></MemoryRouter>
)

beforeEach(() => {
  qc.clear()
  vi.stubGlobal('fetch', vi.fn(async () => ({
    ok: true, status: 200, headers: { get: () => null }, json: async () => ({}), text: async () => '',
  })))
})

function mount(filePath: string, content: string) {
  return render(
    <MarkdownPanel
      embedded
      startInEdit
      filePath={filePath}
      content={content}
      onContentChange={() => {}}
      onSave={async () => {}}
      onClose={() => {}}
    />,
    { wrapper },
  )
}

describe('MarkdownPanel startInEdit — md edits, html previews', () => {
  it('opens a .md asset in the source editor', async () => {
    mount('/p/intent-capture-questions.md', '# Q1\n[Answer]:\n')
    await waitFor(() => expect(screen.getByTestId('pierre-editor')).toBeInTheDocument())
  })

  it('opens a .html asset in preview, not the editor', async () => {
    mount('/p/inception/html-prototype/index.html', '<!doctype html><title>x</title><h1>hi</h1>')
    // The rendered HTML preview surface appears...
    await waitFor(() =>
      expect(document.querySelector('iframe, [data-testid=html-preview]')).toBeTruthy(),
    )
    // ...and the source editor never mounts for a rich type, even with startInEdit.
    expect(screen.queryByTestId('pierre-editor')).toBeNull()
  })
})
