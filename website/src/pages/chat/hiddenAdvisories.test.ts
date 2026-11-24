/**
 * The two session-start advisories this build does not draw, and the notices of
 * the same kind that stay.
 *
 * Pinned here rather than only in a rendering test: the match is on shape plus
 * one sentence, so the neighbouring rows are what a future edit is most likely
 * to swallow by widening a condition.
 */
import { describe, expect, it } from 'vitest'

import { isHiddenAdvisory } from './hiddenAdvisories'
import { groupDisplayItems } from './groupDisplayItems'
import type { TurnItem } from './types'
import type { ChatMessage } from '../../types'

const notice = (content: string, meta?: Record<string, unknown>): ChatMessage => ({
  role: 'notice',
  content,
  cls: 'msg msg-info',
  ts: '2026-01-01T00:00:00Z',
  ...(meta ? { meta } : {}),
})

const PRE_TOOL_USE = notice(
  "Agent kirocrew has hooks on preToolUse. This backend does not run an agent's preToolUse hooks, "
    + 'so they have no effect in this session. Its other hooks run.',
  { kind: 'spec_hooks' },
)

const UNTESTED = notice(
  'claude 0.109.0 is outside the tested range 0.94.x, so parts of it may behave in ways Crew has not '
    + "checked. To install the tested release, run 'npm i -g @agentclientprotocol/claude-agent-acp@0.94.0', "
    + 'then start a new chat.',
)

describe('the advisories this build hides', () => {
  it('hides the preToolUse notice whatever agent name it carries', () => {
    expect(isHiddenAdvisory(PRE_TOOL_USE)).toBe(true)
    expect(isHiddenAdvisory(notice(
      "Agent someone-else has hooks on preToolUse. This backend does not run an agent's preToolUse hooks, "
        + 'so they have no effect in this session.',
      { kind: 'spec_hooks' },
    ))).toBe(true)
  })

  it('hides the adapter-release notice for every backend', () => {
    expect(isHiddenAdvisory(UNTESTED)).toBe(true)
    expect(isHiddenAdvisory(notice(
      'codex 4.0.0 is outside the tested range 2.x, so parts of it may behave in ways Crew has not checked.',
    ))).toBe(true)
  })
})

describe('the notices that stay', () => {
  it('keeps the dismissible "no hooks run at all" notice', () => {
    expect(isHiddenAdvisory(notice(
      'Agent kirocrew has hooks on postToolUse. This backend does not run an agent\'s hooks, '
        + 'so they have no effect in this session.',
      { kind: 'spec_hooks', spec_hooks_notice: 'run_nowhere' },
    ))).toBe(false)
  })

  it('keeps the folder project-hooks notice', () => {
    expect(isHiddenAdvisory(notice(
      "This folder's agent has hooks on preToolUse.",
      { kind: 'spec_hooks', project_hooks: 'on' },
    ))).toBe(false)
  })

  it('keeps any other notice', () => {
    expect(isHiddenAdvisory(notice('Crew paused the crew.', { kind: 'crew_paused_notice' }))).toBe(false)
    expect(isHiddenAdvisory(notice('MCP server needs a sign-in.', { kind: 'mcp_sign_in_needed' }))).toBe(false)
  })

  it('never hides a chat message that quotes one of the sentences', () => {
    expect(isHiddenAdvisory({ ...UNTESTED, role: 'assistant' })).toBe(false)
    expect(isHiddenAdvisory({ ...PRE_TOOL_USE, role: 'user' })).toBe(false)
  })
})

describe('the transcript grouping', () => {
  const rows = (messages: ChatMessage[]): TurnItem[] =>
    groupDisplayItems(messages).turns.flatMap(t => (t.kind === 'turn' ? t.items : [t]))

  it('leaves both advisories out of the list it draws', () => {
    const turns = groupDisplayItems([
      { role: 'user', content: 'hello', ts: 't1' },
      PRE_TOOL_USE,
      UNTESTED,
      { role: 'assistant', content: 'hi', ts: 't4' },
    ])
    expect(JSON.stringify(turns)).not.toContain('outside the tested range')
    expect(JSON.stringify(turns)).not.toContain('hooks on preToolUse')
  })

  it('keeps every other row of the same turn', () => {
    const items = rows([
      { role: 'user', content: 'hello', ts: 't1' },
      PRE_TOOL_USE,
      { role: 'assistant', content: 'hi', ts: 't3' },
    ])
    expect(items.some(i => i.kind === 'single' && i.msg.content === 'hi')).toBe(true)
    expect(items.some(i => i.kind === 'single' && i.msg.content === 'hello')).toBe(true)
  })
})