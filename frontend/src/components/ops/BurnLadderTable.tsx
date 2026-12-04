import { Info } from 'lucide-react'
import type { Indicator } from '@/api/types'
import { bstTime, burn } from '@/lib/format'
import { cn } from '@/lib/utils'
import { TierChip } from './badges'
import { Table, THead, Td, Th, Tr } from './DataTable'

/** Multi-window burn ladder (§5.1). A tier fires only if long AND short ≥ factor. */
export function BurnLadderTable({ indicator }: { indicator: Indicator }) {
  return (
    <div>
      <Table>
        <THead>
          <tr>
            <Th>Tier</Th>
            <Th>Long</Th>
            <Th>Short</Th>
            <Th numeric>Threshold</Th>
            <Th numeric>Burn long</Th>
            <Th numeric>Burn short</Th>
            <Th>State</Th>
          </tr>
        </THead>
        <tbody>
          {indicator.ladder.map((t) => {
            const over = (v: number | null) => v != null && v >= t.factor
            return (
              <Tr key={t.tier}>
                <Td mono>{t.tier}</Td>
                <Td mono>{t.long}</Td>
                <Td mono>{t.short}</Td>
                <Td numeric>{burn(t.factor)}</Td>
                <Td numeric className={cn(over(t.burn_long) && 'text-crit')}>{burn(t.burn_long)}</Td>
                <Td numeric className={cn(over(t.burn_short) && 'text-crit')}>{burn(t.burn_short)}</Td>
                <Td>
                  <div className="flex items-center gap-2">
                    <TierChip state={t.state} />
                    {t.projected_fire_at && (
                      <span className="type-sm text-warn font-mono">fires {bstTime(t.projected_fire_at)} if sustained</span>
                    )}
                    {t.assumption && (
                      <span className="type-sm text-faint inline-flex items-center gap-1" title={t.assumption}>
                        <Info className="size-3 shrink-0" />
                        {t.assumption.length > 48 ? `${t.assumption.slice(0, 46)}…` : t.assumption}
                      </span>
                    )}
                  </div>
                </Td>
              </Tr>
            )
          })}
        </tbody>
      </Table>
      <p className="mt-2 type-sm text-muted">
        Single {indicator.single_window.window} window:{' '}
        <span className="tnum text-fg">{burn(indicator.single_window.burn)}</span> (not used for paging)
      </p>
    </div>
  )
}
