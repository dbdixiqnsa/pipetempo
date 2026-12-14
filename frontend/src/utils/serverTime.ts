/**
 * Browser ↔ server clock-skew correction.
 *
 * Some UI computes a remaining time as `server_instant - now` (e.g. the
 * "距开始还有" countdown). If the browser clock and the server clock disagree —
 * common when deployed behind a server/VM whose clock has drifted and isn't
 * NTP-synced — that math is off by the skew (a countdown can hit zero ~100s
 * early, or a run timer jump to +100s at start).
 *
 * Every HTTP response carries the server's current time in its `Date` header.
 * We capture it on each API response to maintain an offset, so
 * `getServerNowMs()` tracks the server clock instead of the browser clock.
 *
 * Same-origin deployments (production: the SPA is served from the same origin as
 * the API) expose `Date` directly. In cross-origin dev the header may be
 * unreadable; the offset then stays 0 and we fall back to the browser clock —
 * correct in dev anyway, where browser and server share one machine (no skew).
 */
let offsetMs = 0 // serverNow ≈ Date.now() + offsetMs

/** Update the offset from a response's `Date` header. Safe to call with any
 *  fetch Response; no-ops when the header is absent or unparseable. */
export function syncServerTime(response: Response): void {
  const dateHeader = response.headers.get('date')
  if (!dateHeader) return
  const serverMs = Date.parse(dateHeader)
  if (!Number.isFinite(serverMs)) return
  offsetMs = serverMs - Date.now()
}

/** Milliseconds since the epoch, corrected to follow the server's clock. */
export function getServerNowMs(): number {
  return Date.now() + offsetMs
}
