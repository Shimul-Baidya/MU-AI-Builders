import { Bar, BarChart, Cell, LabelList, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import type { Indicator } from '@/api/types'
import { burn, count, pct } from '@/lib/format'
import { Table, THead, Td, Th, Tr } from './DataTable'

interface Step {
  name: string
  base: number
  value: number
  kind: 'raw' | 'excl' | 'final'
  note: string
}

/**
 * Raw error rate → minus each exclusion's effect → user-visible rate.
 * Each exclusion's effect = (error rate with only that rule disabled) − (user-visible rate),
 * derived from the API's `sli_without`. Units: percentage of requests.
 */
function buildSteps(ind: Indicator): Step[] {
  const steps: Step[] = [
    { name: 'raw', base: 0, value: ind.raw.rate, kind: 'raw', note: `${count(ind.raw.errors)} / ${count(ind.raw.total)}` },
  ]
  let level = ind.raw.rate
  for (const ex of ind.exclusions) {
    const effect = Math.max(0, 1 - ex.sli_without - ind.user_visible.rate)
    const v = Math.min(effect, level)
    steps.push({ name: `− ${ex.id}`, base: level - v, value: v, kind: 'excl', note: `${count(ex.removed)} removed` })
    level -= v
  }
  steps.push({
    name: 'user-visible',
    base: 0,
    value: ind.user_visible.rate,
    kind: 'final',
    note: `${count(ind.user_visible.errors)} / ${count(ind.user_visible.total)}`,
  })
  return steps
}

const fill = { raw: 'var(--text-muted)', excl: 'var(--neutral)', final: 'var(--accent)' }

export function ExclusionWaterfall({ indicator }: { indicator: Indicator }) {
  const steps = buildSteps(indicator)
  const objective = indicator.objective
  return (
    <div>
      <div className="h-[170px]" role="img" aria-label="Exclusion waterfall: raw error rate to user-visible error rate">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={steps} layout="vertical" margin={{ top: 4, right: 150, bottom: 4, left: 8 }} barCategoryGap={6}>
            <XAxis
              type="number"
              domain={[0, 'auto']}
              tickFormatter={(v: number) => pct(v, 1)}
              tick={{ fill: 'var(--text-muted)', fontSize: 11 }}
              stroke="var(--border)"
              label={{ value: 'error rate (% of requests)', position: 'insideBottomRight', offset: -2, fill: 'var(--text-faint)', fontSize: 10 }}
            />
            <YAxis
              type="category"
              dataKey="name"
              width={150}
              tick={{ fill: 'var(--text)', fontSize: 11, fontFamily: 'JetBrains Mono' }}
              stroke="var(--border)"
            />
            <Tooltip
              cursor={{ fill: 'var(--panel-raised)' }}
              content={({ active, payload }) => {
                if (!active || !payload?.length) return null
                const s = payload[0].payload as Step
                return (
                  <div className="bg-panel border border-line rounded px-2 py-1 type-sm shadow-[0_8px_24px_rgba(0,0,0,.4)]">
                    <div className="font-mono">{s.name}</div>
                    <div className="tnum">
                      {s.kind === 'excl' && s.value >= 0.00005 ? `−${pct(s.value)}` : pct(s.value)} · {s.note}
                    </div>
                  </div>
                )
              }}
            />
            <Bar dataKey="base" stackId="w" fill="transparent" isAnimationActive={false} />
            <Bar dataKey="value" stackId="w" isAnimationActive={false} minPointSize={1}>
              {steps.map((s) => (
                <Cell key={s.name} fill={fill[s.kind]} fillOpacity={s.kind === 'excl' ? 0.55 : 1} />
              ))}
              <LabelList
                dataKey="note"
                position="right"
                content={(p) => {
                  const { x, y, width, height, index } = p as { x: number; y: number; width: number; height: number; index: number }
                  const s = steps[index]
                  return (
                    <text x={Number(x) + Number(width) + 6} y={Number(y) + Number(height) / 2 + 4} fill="var(--text-muted)" fontSize={11} className="tnum">
                      {s.kind === 'excl' && s.value >= 0.00005 ? `−${pct(s.value)}` : pct(s.value)} · {s.note}
                    </text>
                  )
                }}
              />
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>

      <Table className="mt-2">
        <THead>
          <tr>
            <Th>Rule</Th>
            <Th numeric>Removed</Th>
            <Th numeric>SLI without this rule</Th>
            <Th numeric>Burn without</Th>
            <Th>Explain</Th>
          </tr>
        </THead>
        <tbody>
          {indicator.exclusions.map((ex) => (
            <Tr key={ex.id}>
              <Td mono>{ex.id}</Td>
              <Td numeric>{count(ex.removed)}</Td>
              <Td numeric>{pct(ex.sli_without)}</Td>
              <Td numeric>{burn((1 - ex.sli_without) / (1 - objective))}</Td>
              <Td mono className="text-muted">{ex.explain}</Td>
            </Tr>
          ))}
          {indicator.exclusions.length === 0 && (
            <Tr>
              <Td colSpan={5} className="text-muted">No exclusion rules enabled.</Td>
            </Tr>
          )}
        </tbody>
      </Table>
    </div>
  )
}

/**
 * Errata #9 (#46): excluded canary and rate-limited requests are still real user failures, so report the
 * canary's health and the shed rate next to the indicator. Prefers the backend's `indicator.reported`;
 * otherwise derives it from the view: share = removed ÷ raw total, and when exactly one rule removed
 * traffic, the excluded group's failures = raw errors − user-visible errors (exact, not estimated).
 */
export function ReportedExclusions({ indicator: ind }: { indicator: Indicator }) {
  const reported = (ind as Indicator & { reported?: Record<string, unknown> }).reported
  const active = ind.exclusions.filter((e) => e.removed > 0)
  if (!reported && active.length === 0) return null
  const excludedErrors = ind.raw.errors - ind.user_visible.errors
  return (
    <div className="mt-3 rounded-sm border border-line px-2.5 py-2 type-sm" data-testid="reported-exclusions">
      <div className="eyebrow text-[10px] mb-1">Reported alongside the indicator (errata #9)</div>
      {reported ? (
        <dl className="grid grid-cols-[180px_1fr] gap-y-0.5 font-mono">
          {Object.entries(reported).map(([k, v]) => (
            <div key={k} className="contents">
              <dt className="text-muted">{k}</dt>
              <dd>{typeof v === 'number' ? (v <= 1 ? pct(v, 1) : count(v)) : JSON.stringify(v)}</dd>
            </div>
          ))}
        </dl>
      ) : (
        <ul className="space-y-0.5">
          {active.map((e) => (
            <li key={e.id}>
              <span className="font-mono text-fg">{e.id}</span>
              <span className="text-muted">
                {' '}
                · {count(e.removed)} requests excluded = <span className="font-mono text-fg">{pct(e.removed / ind.raw.total, 1)}</span> of all traffic
                {active.length === 1 && (
                  <>
                    {' '}
                    · {count(excludedErrors)} of them failed ={' '}
                    <span className={excludedErrors / e.removed > 0.5 ? 'font-mono text-crit' : 'font-mono text-fg'}>{pct(excludedErrors / e.removed, 1)}</span> failure rate in this group
                  </>
                )}
              </span>
            </li>
          ))}
          <li className="text-faint">Excluded from the SLO, not from reality: these users still saw failures.</li>
        </ul>
      )}
    </div>
  )
}
