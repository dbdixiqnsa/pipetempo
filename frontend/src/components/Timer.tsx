import { useEffect, useState } from 'react'
import { formatDuration } from '@/utils/duration'

interface Props {
  // Server-authoritative elapsed milliseconds (the run's `duration`), captured
  // at the moment the run data was fetched. The timer advances from here using
  // only browser-clock *deltas* — it never subtracts a server-recorded instant
  // from the browser clock — so a mismatch between the browser clock and the
  // server clock (common when deployed behind a server whose clock drifts, e.g.
  // a VM without NTP) can't skew the reading. Each server refresh re-anchors,
  // correcting any drift.
  elapsedMs: number
}

const Timer: React.FC<Props> = ({ elapsedMs }) => {
  // Anchor: the server-elapsed we last received, paired with the browser
  // instant we received it. Re-anchor whenever the server sends a fresh value
  // (the "adjust state during render when a prop changes" pattern).
  const [anchor, setAnchor] = useState({ elapsed: elapsedMs, at: Date.now() })
  if (anchor.elapsed !== elapsedMs) {
    setAnchor({ elapsed: elapsedMs, at: Date.now() })
  }

  const [now, setNow] = useState(Date.now())
  useEffect(() => {
    const interval = setInterval(() => setNow(Date.now()), 500)
    return () => clearInterval(interval)
  }, [])

  const elapsed = anchor.elapsed + Math.max(0, now - anchor.at)

  return <span>{formatDuration(elapsed)}</span>
}

export default Timer
