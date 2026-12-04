// Formatting rules from FRONTEND_DESIGN §7. Display timezone is BST (UTC+6, Asia/Dhaka, no DST).
const BST_TZ = 'Asia/Dhaka'

const timeFmt = new Intl.DateTimeFormat('en-GB', {
  timeZone: BST_TZ,
  hour: '2-digit',
  minute: '2-digit',
  second: '2-digit',
  hour12: false,
})
const dateFmt = new Intl.DateTimeFormat('en-GB', {
  timeZone: BST_TZ,
  day: '2-digit',
  month: 'short',
})

/** "02:05:00 BST" */
export function bstTime(iso: string | null | undefined): string {
  if (!iso) return '—'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return `${timeFmt.format(d)} BST`
}

/** "03 Dec 02:05:00 BST" */
export function bstDateTime(iso: string | null | undefined): string {
  if (!iso) return '—'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return `${dateFmt.format(d)} ${timeFmt.format(d)} BST`
}

/** "22m ago", "1h 12m ago", relative to `now` (default: wall clock). */
export function ago(iso: string | null | undefined, now: Date = new Date()): string {
  if (!iso) return ''
  const ms = now.getTime() - new Date(iso).getTime()
  if (Number.isNaN(ms)) return ''
  return `${duration(Math.abs(ms))}${ms >= 0 ? ' ago' : ' ahead'}`
}

/** "08m", "1h 12m", "2d 3h" */
export function duration(ms: number): string {
  const m = Math.floor(ms / 60000)
  if (m < 60) return `${String(m).padStart(2, '0')}m`
  const h = Math.floor(m / 60)
  if (h < 48) return `${h}h ${String(m % 60).padStart(2, '0')}m`
  return `${Math.floor(h / 24)}d ${h % 24}h`
}

/** 0.858 -> "85.80%" */
export function pct(ratio: number | null | undefined, digits = 2): string {
  if (ratio == null || Number.isNaN(ratio)) return '—'
  return `${(ratio * 100).toFixed(digits)}%`
}

/** Already-a-percent number: 98.36 -> "98.36%" */
export function pctValue(value: number | null | undefined, digits = 2): string {
  if (value == null || Number.isNaN(value)) return '—'
  return `${value.toFixed(digits)}%`
}

/** 142 -> "142×", 0.7 -> "0.7×", 11.83 -> "11.8×" */
export function burn(value: number | null | undefined): string {
  if (value == null || Number.isNaN(value)) return '—'
  if (Math.abs(value) < 100) return `${value.toFixed(1)}×`
  return `${Math.round(value)}×`
}

/** 4260 -> "4,260" */
export function count(value: number | null | undefined): string {
  if (value == null || Number.isNaN(value)) return '—'
  return value.toLocaleString('en-US')
}

/** 0.999 -> "99.9%" (objective display, trims trailing zeros) */
export function objective(value: number | null | undefined): string {
  if (value == null) return '—'
  return `${parseFloat((value * 100).toFixed(3))}%`
}
