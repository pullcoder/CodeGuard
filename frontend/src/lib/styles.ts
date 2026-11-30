import type { Severity } from '../api/types'

export const cx = (...c: (string | false | null | undefined)[]) => c.filter(Boolean).join(' ')

export const SEV_CLASS: Record<Severity, string> = {
  CRITICAL: 'bg-crit-bg text-crit',
  HIGH: 'bg-high-bg text-high',
  MEDIUM: 'bg-med-bg text-med',
  LOW: 'bg-low-bg text-low',
  INFO: 'bg-info-bg text-info',
}
export const SEV_DOT: Record<Severity, string> = {
  CRITICAL: 'bg-crit',
  HIGH: 'bg-high',
  MEDIUM: 'bg-med',
  LOW: 'bg-low',
  INFO: 'bg-info',
}
export const SEV_ROW: Record<Severity, string> = {
  CRITICAL: 'bg-crit-bg',
  HIGH: 'bg-high-bg',
  MEDIUM: 'bg-med-bg',
  LOW: 'bg-low-bg',
  INFO: 'bg-info-bg',
}
export const SEV_TEXT: Record<Severity, string> = {
  CRITICAL: 'text-crit',
  HIGH: 'text-high',
  MEDIUM: 'text-med',
  LOW: 'text-low',
  INFO: 'text-info',
}

