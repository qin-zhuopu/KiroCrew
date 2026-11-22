/**
 * The Background tab: what it says when the session cannot have run anything,
 * and how it follows a moving output tail.
 *
 * The three "nothing to show" answers are deliberately distinct — no session yet,
 * an engine that reports no background tasks, an engine that reports none running —
 * because collapsing them into one empty list told a user their commands had finished
 * when the dashboard simply could not see them.
 */
import { describe, it, expect, vi, beforeEach, afterEach, onTestFinished } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import { Provider } from 'react-redux'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { createTestStore } from './helpers'

// The two reads this tab makes, spied on the REAL api object rather than
// replacing the module: `api` is imported at module scope by the store, so a
// replacement mock factory is hoisted above it and the store breaks.
import { api } from '../api/client'

const chatSlotBackgroundTasks = vi.spyOn(api, 'chatSlotBackgroundTasks')
const chatSlotBackgroundTaskOutput = vi.spyOn(api, 'chatSlotBackgroundTaskOutput')

import BackgroundTasksTab from '../pages/chat/BackgroundTasksTab'

function renderTab(props: { slot: string | null; active: boolean }) {
  const store = createTestStore()
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } })
  return render(
    <Provider store={store}>
      <QueryClientProvider client={client}>
        <BackgroundTasksTab {...props} />
      </QueryClientProvider>
    </Provider>,
  )
}

const TASK = {
  task_id: 'b1',
  description: 'sleep 30',
  task_type: 'local_bash',
  backgrounded: true,
  ended: '',
  workflow: false,
}

beforeEach(() => {
  chatSlotBackgroundTasks.mockReset()
  chatSlotBackgroundTaskOutput.mockReset()
})

afterEach(() => {
  vi.clearAllTimers()
})

describe('BackgroundTasksTab', () => {
  it('asks for a chat when no session is open', () => {
    renderTab({ slot: null, active: true })
    expect(screen.getByText(/Open a chat/i)).toBeTruthy()
    expect(chatSlotBackgroundTasks).not.toHaveBeenCalled()
  })

  it('says the chat has no session yet, rather than blaming the engine', async () => {
    chatSlotBackgroundTasks.mockResolvedValue({ tasks: [], supported: false, live: false })
    renderTab({ slot: 's1', active: true })
    await waitFor(() => expect(screen.getByText(/no session yet/i)).toBeTruthy())
    expect(screen.queryByText(/does not report/i)).toBeNull()
  })

  it('names an engine that reports no background tasks', async () => {
    chatSlotBackgroundTasks.mockResolvedValue({ tasks: [], supported: false, live: true })
    renderTab({ slot: 's1', active: true })
    await waitFor(() => expect(screen.getByText(/does not report/i)).toBeTruthy())
    expect(screen.queryByText(/Nothing is running/i)).toBeNull()
  })

  it('says nothing is running when the engine reports an empty list', async () => {
    chatSlotBackgroundTasks.mockResolvedValue({ tasks: [], supported: true, live: true })
    renderTab({ slot: 's1', active: true })
    await waitFor(() => expect(screen.getByText(/Nothing is running/i)).toBeTruthy())
  })

  it('lists the tasks and shows the newest one output', async () => {
    chatSlotBackgroundTasks.mockResolvedValue({ tasks: [TASK], supported: true, live: true })
    chatSlotBackgroundTaskOutput.mockResolvedValue({ task_id: 'b1', text: 'line one\n' })
    renderTab({ slot: 's1', active: true })
    await waitFor(() => expect(screen.getByText('sleep 30')).toBeTruthy())
    await waitFor(() => expect(screen.getByTestId('background-task-output').textContent).toBe('line one\n'))
    expect(chatSlotBackgroundTaskOutput).toHaveBeenCalledWith('s1', 'b1')
  })

  it('does not poll while the tab is not the visible one', () => {
    renderTab({ slot: 's1', active: false })
    expect(chatSlotBackgroundTasks).not.toHaveBeenCalled()
    onTestFinished(() => undefined)
  })
})