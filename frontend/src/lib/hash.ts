/** Canonical JSON: sorted keys, no whitespace (same bytes as Python json.dumps(sort_keys=True, separators=(",", ":"))). */
export function canonicalJson(v: unknown): string {
  if (v === null || typeof v !== 'object') return JSON.stringify(v)
  if (Array.isArray(v)) return `[${v.map(canonicalJson).join(',')}]`
  const o = v as Record<string, unknown>
  return `{${Object.keys(o)
    .sort()
    .filter((k) => o[k] !== undefined)
    .map((k) => `${JSON.stringify(k)}:${canonicalJson(o[k])}`)
    .join(',')}}`
}

/** sha256 hex of the canonical JSON of an action's args (ApprovalGuard binds approval to this). */
export async function argsHash(args: unknown): Promise<string> {
  const bytes = new TextEncoder().encode(canonicalJson(args ?? {}))
  const digest = await crypto.subtle.digest('SHA-256', bytes)
  return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, '0')).join('')
}
