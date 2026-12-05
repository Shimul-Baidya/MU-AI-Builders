/**
 * attribution.ai.adapter, as the backend writes it:
 *   "llm (gemini-3.5-flash)"         the model answered
 *   "rules (AI analysis pending)"    the model has not run yet; rules text shown
 *   "rules (fallback: <reason>)"     the model failed or was rejected; rules answered
 * Anything else is shown verbatim.
 */
export type AdapterKind = 'llm' | 'pending' | 'fallback' | 'rules' | 'unknown'

export interface AdapterInfo {
  kind: AdapterKind
  label: string
  detail?: string
}

export function adapterInfo(adapter?: string | null): AdapterInfo {
  const a = (adapter ?? '').trim()
  if (!a) return { kind: 'unknown', label: 'adapter unknown' }
  const llm = /^llm\s*\((.*)\)$/i.exec(a)
  if (llm) return { kind: 'llm', label: `LLM · ${llm[1]}`, detail: llm[1] }
  const fb = /^rules\s*\(\s*fallback\s*:?\s*(.*)\)$/i.exec(a)
  if (fb) return { kind: 'fallback', label: 'RULES FALLBACK', detail: fb[1] || undefined }
  if (/^rules\s*\(\s*AI analysis pending\s*\)$/i.test(a)) return { kind: 'pending', label: 'RULES · AI analysis pending' }
  // "rules (provider failed: …)" or "(… timeout …)": the model was tried and failed, so it is a fallback too.
  const failed = /^rules\s*\((.*(fail|timeout|error|unavailable|not configured).*)\)$/i.exec(a)
  if (failed) return { kind: 'fallback', label: 'RULES FALLBACK', detail: failed[1].replace(/^(provider failed:\s*)+/i, '').trim() || undefined }
  if (/^rules\b/i.test(a)) return { kind: 'rules', label: 'RULES', detail: a.replace(/^rules\s*/i, '').replace(/^\((.*)\)$/, '$1') || undefined }
  if (/^llm\b/i.test(a)) return { kind: 'llm', label: 'LLM' }
  return { kind: 'unknown', label: a }
}

/** A disagreement can arrive as text or as an object; render it as one line. */
export function disagreementText(d: unknown): string {
  if (d == null) return ''
  if (typeof d === 'string') return d
  if (typeof d === 'object') {
    const o = d as Record<string, unknown>
    const head = [o.field, o.topic, o.about].find((x) => typeof x === 'string')
    const parts = [
      o.rules !== undefined ? `rules: ${fmt(o.rules)}` : null,
      o.model !== undefined ? `model: ${fmt(o.model)}` : null,
      o.llm !== undefined ? `model: ${fmt(o.llm)}` : null,
      typeof o.reason === 'string' ? o.reason : null,
      typeof o.message === 'string' ? o.message : null,
    ].filter(Boolean)
    return parts.length ? `${head ? `${head}: ` : ''}${parts.join(' · ')}` : JSON.stringify(d)
  }
  return String(d)
}
const fmt = (v: unknown) => (typeof v === 'string' ? v : JSON.stringify(v))
