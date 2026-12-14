// Conversions between tz-aware ISO strings (what the backend stores) and the
// "YYYY-MM-DDTHH:MM" local format that <input type="datetime-local"> uses.

const pad = (n: number) => String(n).padStart(2, '0')

/** "2026-06-25T01:00:00.000Z" (or +08:00) -> "2026-06-25T09:00" in local time. */
export function isoToLocalInput(iso: string | null | undefined): string {
  if (!iso) return ''
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(
    d.getHours()
  )}:${pad(d.getMinutes())}`
}

/** "2026-06-25T09:00" (local) -> tz-aware ISO ("...Z"). */
export function localInputToIso(value: string): string {
  const d = new Date(value)
  return d.toISOString()
}

/** Milliseconds remaining -> "D 天 HH:MM:SS" (or "HH:MM:SS" when under a day).
 * Negative/clamped to 0. */
export function formatCountdown(ms: number): string {
  const totalSec = Math.max(0, Math.floor(ms / 1000))
  const d = Math.floor(totalSec / 86400)
  const h = Math.floor((totalSec % 86400) / 3600)
  const m = Math.floor((totalSec % 3600) / 60)
  const s = totalSec % 60
  const pad = (n: number) => String(n).padStart(2, '0')
  return d > 0 ? `${d} 天 ${pad(h)}:${pad(m)}:${pad(s)}` : `${pad(h)}:${pad(m)}:${pad(s)}`
}

/** "09:30" -> { hour: 9, minute: 30 }. Returns null on malformed/out-of-range
 * input. Used to build a daily cron config from a <input type="time"> value. */
export function parseTimeInput(
  value: string
): { hour: number; minute: number } | null {
  const m = /^(\d{1,2}):(\d{1,2})$/.exec(value.trim())
  if (!m) return null
  const hour = Number(m[1])
  const minute = Number(m[2])
  if (hour < 0 || hour > 23 || minute < 0 || minute > 59) return null
  return { hour, minute }
}

/** Where the ":" goes in a bare digit run typed so far (length 3-4): a
 * leading 0-2 makes the first two digits the hour ("093" -> 09:3x), anything
 * else is a 1-digit hour ("930" -> 9:30). Shared by parseLooseTime and
 * formatTimeTyping so display and parsing always agree. */
function digitSplit(digits: string): number {
  return digits[0] <= '2' ? 2 : digits.length - 2
}

/** Leniently parse a hand-typed time into normalized "HH:MM", or null.
 * Accepts "H[H]:M[M]" ("9:5" -> "09:05"), a full-width colon ("9：30"), and
 * 3-4 bare digits split per digitSplit ("093" -> "09:03", "930" -> "09:30").
 * Out-of-range/garbage -> null. */
export function parseLooseTime(value: string): string | null {
  const s = (value ?? '').trim().replace(/：/g, ':')
  let hour: number
  let minute: number
  const withColon = /^(\d{1,2}):(\d{1,2})$/.exec(s)
  if (withColon) {
    hour = Number(withColon[1])
    minute = Number(withColon[2])
  } else {
    const digits = /^(\d{3,4})$/.exec(s)
    if (!digits) return null
    const split = digitSplit(s)
    hour = Number(s.slice(0, split))
    minute = Number(s.slice(split))
  }
  if (hour < 0 || hour > 23 || minute < 0 || minute > 59) return null
  return `${pad(hour)}:${pad(minute)}`
}

/** Typing mask for the "HH:MM" inputs: normalize what the user just typed
 * into canonical 时:分 shape so the ":" is ALWAYS visible — even while only
 * the hour is being typed ("0" -> "0:", "09" -> "09:"). Full-width input
 * (IME) is folded to half-width via NFKC; anything that is not a digit or
 * the colon is dropped; extra colons beyond the first are dropped; digit runs
 * longer than 4 are truncated. Returns "" for input that has no time shape
 * at all (e.g. "abc"). */
export function formatTimeTyping(raw: string): string {
  let s = (raw ?? '').normalize('NFKC')
  s = s.replace(/[^\d:]/g, '')
  const first = s.indexOf(':')
  if (first >= 0) s = s.slice(0, first + 1) + s.slice(first + 1).replace(/:/g, '')
  if (/^\d{1,2}:\d{0,2}$/.test(s)) return s
  const d = s.replace(/:/g, '').slice(0, 4)
  if (d.length <= 2) return d.length ? `${d}:` : ''
  const split = digitSplit(d)
  return `${d.slice(0, split)}:${d.slice(split)}`
}

/** True when the masked text is fully shaped "H[H]:M[M]" but out of range —
 * the ONLY state that deserves the red invalid border. Incomplete shapes
 * ("09", "09:") are mid-typing, not errors, especially now that the colon
 * shows while the hour is being entered. */
export function isOutOfRangeTimeText(text: string): boolean {
  if (!/^\d{1,2}:\d{1,2}$/.test(text)) return false
  return parseLooseTime(text) === null
}

/** Caret position for the "HH:MM" mask after an input event.
 *
 * INSERTION: the caret sits right after the digit just typed — even when the
 * mask repositioned the colon past it (raw "093:" -> "09:3" must land AFTER
 * the 3; a plain length delta of 0 would leave the caret stuck in front of
 * the minute). One refinement: when the minutes are still EMPTY and the hour
 * is COMPLETE (2 digits, or a 1-digit hour starting 3-9), the caret jumps
 * past the always-on colon — ready for minute entry. While the hour can
 * still grow (single 0-2), it stays before the colon so the next digit
 * extends the hour.
 *
 * DELETION: shift by the mask's local length delta — except when the mask
 * just re-appended the colon the user backspaced (masked longer than raw):
 * then park the caret BEFORE the colon so the next backspace eats the last
 * hour digit instead of fighting a resurrecting colon. */
export function maskCaretPos(
  raw: string,
  masked: string,
  caret: number,
  isInsert: boolean
): number {
  const lastDigit = /\d(?=\D*$)/.exec(masked)
  const afterLastDigit = lastDigit ? lastDigit.index + 1 : 0
  if (isInsert) {
    const m = /^(\d{1,2}):$/.exec(masked)
    if (m) {
      const hourDone = m[1].length === 2 || m[1][0] > '2'
      return hourDone ? masked.length : masked.length - 1
    }
    return afterLastDigit
  }
  if (masked.length > raw.length) return afterLastDigit
  return Math.max(0, Math.min(caret + (masked.length - raw.length), masked.length))
}

/** { hour, minute } (number or string, as stored in cron config) -> "09:30".
 * Returns "" when either field is missing or out of range. */
export function formatTimeInput(cfg: {
  hour?: number | string | null
  minute?: number | string | null
}): string {
  if (cfg.hour == null || cfg.minute == null) return ''
  const hour = Number(cfg.hour)
  const minute = Number(cfg.minute)
  if (Number.isNaN(hour) || Number.isNaN(minute)) return ''
  if (hour < 0 || hour > 23 || minute < 0 || minute > 59) return ''
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${pad(hour)}:${pad(minute)}`
}

/** Normalize a list of "HH:MM" strings: drop invalid/empty entries, dedupe,
 * and sort chronologically. Each entry is validated via parseTimeInput and
 * re-emitted via formatTimeInput, so the result is always zero-padded (and
 * zero-padded HH:MM sorts lexicographically == chronologically). */
export function sortTimeList(times: string[]): string[] {
  const seen = new Set<string>()
  const out: string[] = []
  for (const t of times ?? []) {
    const parsed = parseTimeInput(t)
    if (!parsed) continue
    const formatted = formatTimeInput(parsed)
    if (seen.has(formatted)) continue
    seen.add(formatted)
    out.push(formatted)
  }
  return out.sort()
}

/** Join a list of "HH:MM" strings for display, e.g. "09:00、13:30、18:00".
 * Invalid entries are dropped. Returns "" for an empty list. */
export function formatTimeList(times: string[], sep = '、'): string {
  return (times ?? []).filter((t) => parseTimeInput(t)).join(sep)
}

/** Generate the daily "HH:MM" grid for an every-N-hours interval, starting at
 * 00:00 and stepping by `nHours` while the hour is < 24. Returns zero-padded
 * "HH:00" strings. nHours is clamped to 1..23; out-of-range yields []. So
 * generateIntervalTimes(2) -> ["00:00","02:00",...,"22:00"] (12 points) and
 * generateIntervalTimes(5) -> ["00:00","05:00","10:00","15:00","20:00"]. */
export function generateIntervalTimes(nHours: number): string[] {
  const step = Math.floor(nHours)
  if (!Number.isFinite(step) || step < 1 || step > 23) return []
  const out: string[] = []
  for (let h = 0; h < 24; h += step) out.push(`${pad(h)}:00`)
  return out
}

/** Split a "YYYY-MM-DDTHH:MM" (datetime-local) string into its date and time
 * parts. A missing/empty time defaults to "00:00"; an empty value yields an
 * empty date. */
export function splitDateInput(value: string): { date: string; time: string } {
  if (!value) return { date: '', time: '00:00' }
  const [date, time = '00:00'] = value.split('T')
  return { date, time }
}

/** Inverse of splitDateInput: combine a "YYYY-MM-DD" date and "HH:MM" time back
 * into a "YYYY-MM-DDTHH:MM" datetime-local string. Returns "" when the date is
 * empty (no partial datetime). */
export function mergeDateInput(date: string, time: string): string {
  if (!date) return ''
  return `${date}T${time || '00:00'}`
}
