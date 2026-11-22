import { useAppSelector } from '../store'
import ConcurrencyCutChip, { SessionQueuedMarker } from './ConcurrencyCutChip'
import BackgroundTasksChip from './BackgroundTasksChip'
import InboundLinkChip from './InboundLinkChip'
import { slotRowByKey } from '../store/slotIndex'

/**
 * The status chips the chat header shows after the session title, in order: the
 * inbound-channel link, the harness's still-running background commands, the
 * adaptive controller's concurrency cut, and the open session's own queued
 * marker. Each renders nothing (or an empty live region) when it has nothing to
 * say, so the row only grows while one does.
 *
 * While the inbound chip shows, the row is `crowded`: the chips that can step
 * down to a narrow form do so at a wider row, so they and the title still share
 * it.
 */
export default function ChatHeaderChips({ slotKey }: { slotKey?: string }) {
  // The same test InboundLinkChip renders on: a two-way link on this slot.
  const crowded = useAppSelector(s => !!slotKey
    && !!slotRowByKey(s.dashboard.slots, slotKey)?.links?.some(link => link.direction === 'both'))
  return (
    <>
      <InboundLinkChip slotKey={slotKey} />
      <BackgroundTasksChip slotKey={slotKey} crowded={crowded} />
      <ConcurrencyCutChip crowded={crowded} />
      <SessionQueuedMarker slotKey={slotKey} crowded={crowded} />
    </>
  )
}
