import { SEVERITIES, type SeverityCounts } from '../api/types'
import { SEVERITY_LABEL } from '../lib/format'
import { SEV_DOT, cx } from '../lib/styles'

export function SeverityBar({ counts, className }: { counts: SeverityCounts; className?: string }) {
  const total = SEVERITIES.reduce((s, k) => s + counts[k], 0)
  const label = total ? SEVERITIES.map((k) => `${SEVERITY_LABEL[k]} ${counts[k]}`).join(', ') : '이슈 없음'
  return (
    <div role="img" aria-label={label} title={label} className={cx('flex h-2 gap-px bg-subtle', className)}>
      {total > 0 &&
        SEVERITIES.filter((k) => counts[k] > 0).map((k) => (
          <span key={k} className={SEV_DOT[k]} style={{ width: `${(counts[k] / total) * 100}%` }} />
        ))}
    </div>
  )
}

export function SeverityLegend() {
  return (
    <div className="flex flex-wrap gap-4 text-xs text-muted">
      {SEVERITIES.map((k) => (
        <span key={k} className="flex items-center gap-1.5">
          <span className={cx('size-2', SEV_DOT[k])} />
          {SEVERITY_LABEL[k]}
        </span>
      ))}
    </div>
  )
}
