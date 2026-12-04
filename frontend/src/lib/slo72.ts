/**
 * R8 72 h counter evaluator, display side (MASTER_PLAN §5.12).
 *
 * Used by the SLO Lab when the backend has no `/slo/advanced/{scenario}` yet. It reads the
 * organisers' raw counter series (fixtures/advanced/*.json) and the live `config/slo.yaml`
 * values (objective, ladder, min_requests, latency threshold, budgeting method).
 * Nothing here names a scenario, service, merchant or route: groups come from the labels.
 *
 * Rules:
 * - increase = v[t] − v[t−1]; a negative step is a counter reset, so increase = v[t] (marked).
 * - null is a scrape gap: no data, never 0. The first point after a gap spans the gap, so its
 *   increase is not attributed to one minute (no double count); it is reported as no data too.
 * - A tier fires when both its long and short window burn ≥ factor, and both windows hold at
 *   least `min_requests` requests (low-traffic guard).
 * - Timeslices: a minute is good when its ratio ≥ objective; the window SLI is good minutes /
 *   minutes with data.
 */

export interface CounterSeries {
  name: string
  labels: Record<string, string>
  type?: string
  values: (number | null)[]
}

export interface AdvancedFixture {
  scenario?: string
  title?: string
  window: { start: string; end: string; step_seconds: number; points: number }
  notes?: string[]
  counters: CounterSeries[]
  change_events?: { source: string; at: string; [k: string]: unknown }[]
}

export interface LadderTier {
  tier: number
  long: string
  short: string
  factor: number
  action?: string
}

export interface EvalSettings {
  objective: number
  latencyObjective: number
  latencyThresholdMs: string
  minRequests: number
  method: 'occurrences' | 'timeslices'
  ladder: LadderTier[]
}

export type SliKind = 'availability' | 'latency' | 'merchant' | 'route'

export interface Interval {
  tier: number
  start: number
  end: number | null
}

export interface SliResult {
  key: string
  kind: SliKind
  label: string
  /** per-minute good/total, null when no data */
  good: (number | null)[]
  total: (number | null)[]
  objective: number
  /** tier → intervals of firing minutes */
  firing: Interval[]
  /** current (last minute) burn per tier, long/short, and the guard verdict */
  current: { tier: number; long: number | null; short: number | null; requestsLong: number; requestsShort: number; state: 'FIRING' | 'NOT_FIRING' | 'NO_DATA' | 'INSUFFICIENT_TRAFFIC' }[]
  /** the same evaluation without the low-traffic guard: which tiers it would have paged */
  unguardedFires: number[]
  totals: { good: number; total: number }
}

export interface EvalResult {
  start: number
  stepMs: number
  points: number
  gaps: { start: number; end: number }[]
  resets: { index: number; series: string }[]
  slis: SliResult[]
}

export function parseWindow(w: string): number {
  const m = /^(\d+(?:\.\d+)?)\s*([smhd])$/.exec(w.trim())
  if (!m) return 0
  const n = Number(m[1])
  return Math.max(1, Math.round(n * { s: 1 / 60, m: 1, h: 60, d: 1440 }[m[2] as 's' | 'm' | 'h' | 'd']))
}

const is5xx = (code: string | undefined) => !!code && code.startsWith('5')

/** Per-minute increases with reset and gap handling. */
export function increases(values: (number | null)[]): { inc: (number | null)[]; resets: number[] } {
  const inc: (number | null)[] = []
  const resets: number[] = []
  let prev: number | null = null
  let afterGap = false
  values.forEach((v, i) => {
    if (v === null || v === undefined) {
      inc.push(null)
      afterGap = true
      return
    }
    if (prev === null || afterGap) inc.push(null)
    else if (v < prev) {
      inc.push(v)
      resets.push(i)
    } else inc.push(v - prev)
    prev = v
    afterGap = false
  })
  return { inc, resets }
}

function sumSeries(list: (number | null)[][], n: number): (number | null)[] {
  const out: (number | null)[] = new Array(n).fill(0)
  for (let i = 0; i < n; i++) {
    let s = 0
    for (const l of list) {
      const v = l[i]
      if (v === null || v === undefined) {
        s = Number.NaN
        break
      }
      s += v
    }
    out[i] = Number.isNaN(s) ? null : s
  }
  return out
}

function prefix(arr: (number | null)[]) {
  const p = new Float64Array(arr.length + 1)
  for (let i = 0; i < arr.length; i++) p[i + 1] = p[i] + (arr[i] ?? 0)
  return p
}

function evaluateSli(
  key: string,
  kind: SliKind,
  label: string,
  good: (number | null)[],
  total: (number | null)[],
  objective: number,
  s: EvalSettings,
): SliResult {
  const n = total.length
  const allowed = 1 - objective
  const has = total.map((t, i) => (t !== null && good[i] !== null ? 1 : 0))
  const bad = total.map((t, i) => (t === null || good[i] === null ? null : Math.max(0, t - (good[i] as number))))
  // timeslices: a minute with traffic is bad when its ratio < objective
  const sliceBad = total.map((t, i) => (t === null || good[i] === null || t === 0 ? null : (good[i] as number) / t < objective ? 1 : 0))
  const sliceHas = sliceBad.map((b) => (b === null ? 0 : 1))
  const pBad = prefix(bad)
  const pTot = prefix(total)
  const pHas = prefix(has)
  const pSB = prefix(sliceBad)
  const pSH = prefix(sliceHas)
  const win = (p: Float64Array, i: number, m: number) => p[i + 1] - p[Math.max(0, i + 1 - m)]
  const burnAt = (i: number, m: number) => {
    if (s.method === 'timeslices') {
      const h = win(pSH, i, m)
      return h === 0 ? null : win(pSB, i, m) / h / allowed
    }
    const t = win(pTot, i, m)
    return win(pHas, i, m) === 0 || t === 0 ? null : win(pBad, i, m) / t / allowed
  }

  const firing: Interval[] = []
  const unguarded = new Set<number>()
  const current: SliResult['current'] = []
  for (const tier of s.ladder) {
    const L = parseWindow(tier.long)
    const S = parseWindow(tier.short)
    let open: Interval | null = null
    let state: SliResult['current'][number] | null = null
    for (let i = 0; i < n; i++) {
      const bl = burnAt(i, L)
      const bs = burnAt(i, S)
      const rl = win(pTot, i, L)
      const rs = win(pTot, i, S)
      // no data = every minute of the short window is a scrape gap; zero requests is low traffic, not a gap
      const noData = win(pHas, i, S) === 0
      const raw = !noData && bl !== null && bs !== null && bl >= tier.factor && bs >= tier.factor
      const guarded = rl < s.minRequests || rs < s.minRequests
      if (raw) unguarded.add(tier.tier)
      const fire = raw && !guarded
      if (fire && !open) open = { tier: tier.tier, start: i, end: null }
      if (!fire && open) {
        open.end = i
        firing.push(open)
        open = null
      }
      if (i === n - 1)
        state = {
          tier: tier.tier,
          long: bl,
          short: bs,
          requestsLong: rl,
          requestsShort: rs,
          state: noData ? 'NO_DATA' : guarded ? 'INSUFFICIENT_TRAFFIC' : fire ? 'FIRING' : 'NOT_FIRING',
        }
    }
    if (open) firing.push(open)
    if (state) current.push(state)
  }
  const gSum = good.reduce<number>((a, v) => a + (v ?? 0), 0)
  const tSum = total.reduce<number>((a, v) => a + (v ?? 0), 0)
  const fired = new Set(firing.map((f) => f.tier))
  return {
    key,
    kind,
    label,
    good,
    total,
    objective,
    firing,
    current,
    unguardedFires: [...unguarded].filter((t) => !fired.has(t)),
    totals: { good: gSum, total: tSum },
  }
}

/** Evaluate every SLI the labels allow: per destination service, latency per route, per merchant, per route. */
export function evaluate(fx: AdvancedFixture, s: EvalSettings): EvalResult {
  const n = fx.window.points
  const resets: EvalResult['resets'] = []
  const incCache = new Map<CounterSeries, (number | null)[]>()
  const inc = (c: CounterSeries) => {
    let v = incCache.get(c)
    if (!v) {
      if (c.type === 'gauge') v = c.values.map((x) => (x === null ? null : x))
      else {
        const r = increases(c.values)
        r.resets.forEach((index) => resets.push({ index, series: describe(c) }))
        v = r.inc
      }
      incCache.set(c, v)
    }
    return v
  }
  const counters = fx.counters.filter((c) => c.type !== 'gauge')
  counters.forEach(inc)

  // scrape gaps: minutes where any counter is null
  const gaps: EvalResult['gaps'] = []
  let g: { start: number; end: number } | null = null
  for (let i = 0; i < n; i++) {
    const missing = fx.counters.some((c) => c.values[i] === null)
    if (missing && !g) g = { start: i, end: i }
    else if (missing && g) g.end = i
    else if (!missing && g) {
      gaps.push(g)
      g = null
    }
  }
  if (g) gaps.push(g)

  const slis: SliResult[] = []
  const reqs = counters.filter((c) => c.name.endsWith('requests_total'))

  // availability per destination service (server side, no pod / route split)
  const dest = reqs.filter((c) => c.labels.reporter === 'destination' && c.labels.destination_service && !c.labels.pod && !c.labels.route)
  for (const svc of [...new Set(dest.map((c) => c.labels.destination_service))]) {
    const series = dest.filter((c) => c.labels.destination_service === svc)
    const total = sumSeries(series.map(inc), n)
    const goodS = sumSeries(series.filter((c) => !is5xx(c.labels.response_code)).map(inc), n)
    if (total.every((t) => !t)) continue
    slis.push(evaluateSli(`avail:${svc}`, 'availability', `${svc} availability`, goodS, total, s.objective, s))
  }

  // latency per route from histogram buckets: good = bucket le=threshold, total = _count
  const buckets = counters.filter((c) => c.name.endsWith('_bucket') && c.labels.le === s.latencyThresholdMs)
  for (const b of buckets) {
    const { le: _le, ...rest } = b.labels
    const base = b.name.replace(/_bucket$/, '')
    const count = counters.find((c) => c.name === `${base}_count` && sameLabels(c.labels, rest))
    if (!count) continue
    const who = [rest.destination_service, rest.route].filter(Boolean).join(' ')
    slis.push(evaluateSli(`lat:${who}`, 'latency', `${who} latency ≤ ${s.latencyThresholdMs} ms`, inc(b), inc(count), s.latencyObjective, s))
  }

  // per-merchant SLI: any series with a merchant label and an outcome label
  const merch = reqs.filter((c) => c.labels.merchant)
  for (const m of [...new Set(merch.map((c) => c.labels.merchant))]) {
    const series = merch.filter((c) => c.labels.merchant === m)
    const total = sumSeries(series.map(inc), n)
    const goodS = sumSeries(series.filter((c) => !/error|fail/i.test(c.labels.outcome ?? '') && !is5xx(c.labels.response_code)).map(inc), n)
    slis.push(evaluateSli(`merchant:${m}`, 'merchant', `merchant ${m}`, goodS, total, s.objective, s))
  }

  // per-route availability (where the low-traffic guard matters)
  const routed = reqs.filter((c) => c.labels.route && c.labels.reporter === 'destination')
  for (const r of [...new Set(routed.map((c) => `${c.labels.destination_service}|${c.labels.route}`))]) {
    const [svc, route] = r.split('|')
    const series = routed.filter((c) => c.labels.destination_service === svc && c.labels.route === route)
    const total = sumSeries(series.map(inc), n)
    const goodS = sumSeries(series.filter((c) => !is5xx(c.labels.response_code)).map(inc), n)
    slis.push(evaluateSli(`route:${r}`, 'route', `${svc} ${route}`, goodS, total, s.objective, s))
  }

  return { start: Date.parse(fx.window.start), stepMs: fx.window.step_seconds * 1000, points: n, gaps, resets, slis }
}

function sameLabels(a: Record<string, string>, b: Record<string, string>) {
  const ka = Object.keys(a)
  return ka.length === Object.keys(b).length && ka.every((k) => a[k] === b[k])
}

export function describe(c: CounterSeries) {
  return `${c.name}{${Object.entries(c.labels)
    .map(([k, v]) => `${k}="${v}"`)
    .join(',')}}`
}

/** Downsample a per-minute SLI to `bucket`-minute points for charts (null when the bucket has no data). */
export function sliSeries(r: SliResult, bucket: number, method: EvalSettings['method']) {
  const out: { i: number; sli: number | null; requests: number }[] = []
  for (let i = 0; i < r.total.length; i += bucket) {
    let g = 0
    let t = 0
    let slices = 0
    let goodSlices = 0
    for (let j = i; j < Math.min(r.total.length, i + bucket); j++) {
      const tt = r.total[j]
      const gg = r.good[j]
      if (tt === null || gg === null) continue
      g += gg
      t += tt
      if (tt > 0) {
        slices++
        if (gg / tt >= r.objective) goodSlices++
      }
    }
    out.push({ i, sli: method === 'timeslices' ? (slices ? goodSlices / slices : null) : t ? g / t : null, requests: t })
  }
  return out
}

/** Burn of one tier's long and short windows, sampled every `bucket` minutes. */
export function burnSeries(r: SliResult, tier: LadderTier, bucket: number, method: EvalSettings['method']) {
  const L = parseWindow(tier.long)
  const S = parseWindow(tier.short)
  const n = r.total.length
  const allowed = 1 - r.objective
  const bad = r.total.map((t, i) => (t === null || r.good[i] === null ? null : Math.max(0, t - (r.good[i] as number))))
  const sb = r.total.map((t, i) => (t === null || r.good[i] === null || t === 0 ? null : (r.good[i] as number) / t < r.objective ? 1 : 0))
  const pB = prefix(bad)
  const pT = prefix(r.total)
  const pSB = prefix(sb)
  const pSH = prefix(sb.map((x) => (x === null ? 0 : 1)))
  const w = (p: Float64Array, i: number, m: number) => p[i + 1] - p[Math.max(0, i + 1 - m)]
  const b = (i: number, m: number) => {
    if (r.total[i] === null) return null
    if (method === 'timeslices') {
      const h = w(pSH, i, m)
      return h ? w(pSB, i, m) / h / allowed : null
    }
    const t = w(pT, i, m)
    return t ? w(pB, i, m) / t / allowed : null
  }
  const out: { i: number; long: number | null; short: number | null }[] = []
  for (let i = bucket - 1; i < n; i += bucket) out.push({ i, long: b(i, L), short: b(i, S) })
  if (out.length && out[out.length - 1].i !== n - 1) out.push({ i: n - 1, long: b(n - 1, L), short: b(n - 1, S) })
  return out
}

// ---- export (R8): Prometheus recording + alerting rules and OpenSLO, generated from config ----

function promDuration(w: string) {
  return w.trim()
}

export function prometheusRules(service: string, s: EvalSettings) {
  const allowed = +(1 - s.objective).toFixed(6)
  const windows = [...new Set(s.ladder.flatMap((t) => [t.long, t.short]))]
  const rec = windows
    .map(
      (w) => `      - record: slo:sli_error:ratio_rate${promDuration(w)}
        expr: |
          sum(rate(istio_requests_total{reporter="destination",destination_service="${service}",response_code=~"5.."}[${promDuration(w)}]))
          /
          sum(rate(istio_requests_total{reporter="destination",destination_service="${service}"}[${promDuration(w)}]))
        labels: { service: "${service}" }`,
    )
    .join('\n')
  const alerts = s.ladder
    .map(
      (t) => `      - alert: SLOBurnTier${t.tier}
        expr: |
          slo:sli_error:ratio_rate${t.long}{service="${service}"} > (${t.factor} * ${allowed})
          and
          slo:sli_error:ratio_rate${t.short}{service="${service}"} > (${t.factor} * ${allowed})
          and
          sum(increase(istio_requests_total{reporter="destination",destination_service="${service}"}[${t.short}])) >= ${s.minRequests}
        labels: { severity: "${t.action ?? 'page'}", tier: "${t.tier}", service: "${service}" }
        annotations:
          summary: "${service} burning error budget ≥ ${t.factor}x over ${t.long} and ${t.short}"`,
    )
    .join('\n')
  return `# Generated by CHA-BAGAN OPS AI from config/slo.yaml (R8). Objective ${(s.objective * 100).toFixed(3)}%.
groups:
  - name: slo-${service}-recording
    rules:
${rec}
  - name: slo-${service}-alerts
    rules:
${alerts}
      - alert: SLONoData
        expr: absent_over_time(istio_requests_total{reporter="destination",destination_service="${service}"}[5m])
        for: 2m
        labels: { severity: "ticket", service: "${service}" }
        annotations:
          summary: "no data for ${service}: scrape gap, the SLO is not evaluated as good"
`
}

export function openSlo(service: string, s: EvalSettings, windowDays: number) {
  return `# Generated by CHA-BAGAN OPS AI from config/slo.yaml (R8).
apiVersion: openslo/v1
kind: SLO
metadata:
  name: ${service}-availability
spec:
  service: ${service}
  description: Share of ${service} requests answered without a 5xx, measured at the destination sidecar.
  indicator:
    metadata: { name: ${service}-non-5xx }
    spec:
      ratioMetric:
        counter: true
        good:
          metricSource:
            type: Prometheus
            spec: { query: 'sum(rate(istio_requests_total{reporter="destination",destination_service="${service}",response_code!~"5.."}[1m]))' }
        total:
          metricSource:
            type: Prometheus
            spec: { query: 'sum(rate(istio_requests_total{reporter="destination",destination_service="${service}"}[1m]))' }
  timeWindow:
    - duration: ${windowDays}d
      isRolling: true
  budgetingMethod: ${s.method === 'timeslices' ? 'Timeslices' : 'Occurrences'}
  objectives:
    - displayName: availability
      target: ${s.objective}${s.method === 'timeslices' ? `\n      timeSliceTarget: ${s.objective}\n      timeSliceWindow: 1m` : ''}
---
apiVersion: openslo/v1
kind: SLO
metadata:
  name: ${service}-latency
spec:
  service: ${service}
  indicator:
    metadata: { name: ${service}-latency-le-${s.latencyThresholdMs}ms }
    spec:
      ratioMetric:
        counter: true
        good:
          metricSource:
            type: Prometheus
            spec: { query: 'sum(rate(istio_request_duration_milliseconds_bucket{destination_service="${service}",le="${s.latencyThresholdMs}"}[1m]))' }
        total:
          metricSource:
            type: Prometheus
            spec: { query: 'sum(rate(istio_request_duration_milliseconds_count{destination_service="${service}"}[1m]))' }
  timeWindow:
    - duration: ${windowDays}d
      isRolling: true
  budgetingMethod: Occurrences
  objectives:
    - displayName: latency
      target: ${s.latencyObjective}
`
}

export function download(name: string, text: string, type = 'text/yaml') {
  const url = URL.createObjectURL(new Blob([text], { type }))
  const a = document.createElement('a')
  a.href = url
  a.download = name
  a.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
