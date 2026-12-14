/** At most two adjacent units, using the server's millisecond durations. */
export function formatDuration(milliseconds: number): string {
  const ms = Number.isFinite(milliseconds) ? Math.max(0, milliseconds) : 0
  const seconds = Math.floor(ms / 1000)
  const minutes = Math.floor(seconds / 60)
  const hours = Math.floor(minutes / 60)
  const days = Math.floor(hours / 24)
  if (days) return hours % 24 ? `${days}天 ${hours % 24}小时` : `${days}天`
  if (hours) return minutes % 60 ? `${hours}小时 ${minutes % 60}分` : `${hours}小时`
  if (minutes) return seconds % 60 ? `${minutes}分 ${seconds % 60}秒` : `${minutes}分`
  return `${(Math.floor(ms / 10) / 100).toFixed(2)}秒`
}
