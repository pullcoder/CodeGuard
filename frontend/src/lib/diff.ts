export type DiffLine = { kind: ' ' | '-' | '+'; text: string }

/** 앞뒤 공통 줄은 문맥으로, 나머지는 삭제·추가로 표시한다. */
export function diffLines(original: string[], replacement: string[]): DiffLine[] {
  let pre = 0
  while (pre < original.length && pre < replacement.length && original[pre] === replacement[pre]) pre++
  let suf = 0
  while (
    suf < original.length - pre &&
    suf < replacement.length - pre &&
    original[original.length - 1 - suf] === replacement[replacement.length - 1 - suf]
  )
    suf++
  return [
    ...original.slice(0, pre).map((text) => ({ kind: ' ' as const, text })),
    ...original.slice(pre, original.length - suf).map((text) => ({ kind: '-' as const, text })),
    ...replacement.slice(pre, replacement.length - suf).map((text) => ({ kind: '+' as const, text })),
    ...original.slice(original.length - suf).map((text) => ({ kind: ' ' as const, text })),
  ]
}
