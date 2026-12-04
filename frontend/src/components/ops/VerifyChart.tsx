import { Check, Minus, X } from 'lucide-react'
import { CartesianGrid, Line, LineChart, ReferenceArea, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import type { Verification } from '@/api/types'
import { bstTime, pct } from '@/lib/format'
import { cn } from '@/lib/utils'

function Tick({ label, value }: { label: string; value: boolean | null }) {
  const Icon = value === true ? Check : value === false ? X : Minus
  const tone = value === true ? 'text-ok border-ok' : value === false ? 'text-crit border-crit' : 'text-muted border-line-strong'
  return (
    <div className={cn('flex items-center gap-2 rounded border px-2.5 py-1.5', tone)}>
      <Icon className="size-5" strokeWidth={2.25} />
      <div>
        <div className="text-[13px] font-semibold">{label}</div>
        <div className="type-sm text-muted">{value === true ? 'yes' : value === false ? 'no' : 'not recorded'}</div>
      </div>
    </div>
  )
}

/** Indicator vs objective (dashed) with the hold period shaded, plus Cause removed / Symptom resolved ticks. */
export function VerifyChart({ verification, objective, holdMinutes }: { verification: Verification; objective: number; holdMinutes: number }) {
  const data = verification.series.map((p) => ({ t: new Date(p.ts).getTime(), sli: p.sli }))
  const holdStart = data.length ? data[Math.max(0, data.length - holdMinutes - 1)]?.t : undefined
  const holdEnd = data.length ? data[data.length - 1].t : undefined
  const min = Math.min(objective, ...data.map((d) => d.sli))
  const yMin = Math.max(0, Math.floor((min - 0.02) * 100) / 100)
  return (
    <div className="space-y-3">
      <div className="grid grid-cols-2 gap-2">
        <Tick label="Cause removed" value={verification.cause_removed} />
        <Tick label="Symptom resolved" value={verification.symptom_resolved} />
      </div>
      {data.length > 0 && (
        <div className="h-[180px]">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={data} margin={{ top: 6, right: 12, bottom: 0, left: 0 }}>
              <CartesianGrid stroke="var(--border)" vertical={false} />
              <XAxis
                dataKey="t"
                type="number"
                domain={['dataMin', 'dataMax']}
                tickFormatter={(t: number) => bstTime(new Date(t).toISOString()).slice(0, 5)}
                stroke="var(--border)"
                tick={{ fill: 'var(--text-muted)', fontSize: 11, fontFamily: 'JetBrains Mono' }}
              />
              <YAxis domain={[yMin, 1]} tickFormatter={(v: number) => pct(v, 1)} stroke="var(--border)" width={56} tick={{ fill: 'var(--text-muted)', fontSize: 11, fontFamily: 'JetBrains Mono' }} />
              {holdStart != null && holdEnd != null && <ReferenceArea x1={holdStart} x2={holdEnd} fill="var(--panel-raised)" fillOpacity={0.9} label={{ value: `hold ${holdMinutes}m`, fill: 'var(--text-muted)', fontSize: 11, position: 'insideTopRight' }} />}
              <ReferenceLine y={objective} stroke="var(--text-muted)" strokeDasharray="4 3" label={{ value: `objective ${pct(objective, 1)}`, fill: 'var(--text-muted)', fontSize: 11, position: 'insideBottomLeft' }} />
              <Tooltip
                contentStyle={{ background: 'var(--panel)', border: '1px solid var(--border-strong)', borderRadius: 4, fontSize: 12 }}
                labelFormatter={(t) => bstTime(new Date(Number(t)).toISOString())}
                formatter={(v) => [pct(Number(v), 3), 'edge SLI']}
              />
              <Line type="stepAfter" dataKey="sli" stroke="var(--accent)" strokeWidth={2} dot={{ r: 2 }} isAnimationActive={false} />
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}
    </div>
  )
}
