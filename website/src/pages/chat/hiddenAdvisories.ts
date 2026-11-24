/**
 * The two session-start advisories this build never draws.
 *
 * Both are rows the gateway appends once at the start of a session, and both
 * describe a property of the runtime rather than anything the reader can act on
 * in the chat:
 *
 *   1. "Agent <name> has hooks on preToolUse. This backend does not run an
 *      agent's preToolUse hooks, so they have no effect in this session."
 *   2. "<backend> <version> is outside the tested range <range>, so parts of it
 *      may behave in ways Crew has not checked."
 *
 * Hiding them changes what the transcript draws and nothing else: the hooks the
 * row talks about still do not run, and the adapter release is unchanged. The
 * rows stay on disk, so a later build with this filter removed shows them again.
 *
 * Matched on the row's shape and one stable sentence, because neither row
 * carries a tag of its own: the `preToolUse` row shares `meta.kind=spec_hooks`
 * with the project-hooks and unread-hooks notices (which are about a person's
 * own folder and do stay), and the version row is a plain notice with no meta.
 * The sentences are backend constants in `chat_turn/turn_spec_hooks.py`, the
 * same module that writes both rows.
 */
import type { ChatMessage } from '../../types'

/** `_pre_tool_hooks_run_nowhere_notice` — its opening clause, whatever the agent. */
const PRE_TOOL_USE_CLAUSE = "hooks on preToolUse"

/** `client_turn_control.untested_version_issue` — every backend's row shares it. */
const UNTESTED_RANGE_CLAUSE = 'is outside the tested range'

/**
 * Whether this message is one of the two advisories hidden above.
 *
 * A row that carries `spec_hooks_notice` or `project_hooks` is a different
 * notice of the same kind and is never matched; nor is anything that is not a
 * `notice` row, so a chat message quoting the sentence stays visible.
 */
export function isHiddenAdvisory(msg: ChatMessage): boolean {
  if (msg.role !== 'notice') return false
  const meta = msg.meta as { kind?: unknown; spec_hooks_notice?: unknown; project_hooks?: unknown } | undefined
  if (meta?.kind === 'spec_hooks') {
    if (meta.spec_hooks_notice !== undefined || meta.project_hooks !== undefined) return false
    return msg.content.includes(PRE_TOOL_USE_CLAUSE)
  }
  if (meta?.kind !== undefined) return false
  return msg.content.includes(UNTESTED_RANGE_CLAUSE)
}