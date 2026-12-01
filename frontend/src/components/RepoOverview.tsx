import type { Analysis } from '../api'
import { cx } from '../lib/styles'

/** 언어별 분석 범위와 AI 저장소 요약 */
export function RepoOverview({ analysis, onOpenPath }: { analysis: Analysis; onOpenPath: (path: string) => void }) {
  const langs = analysis.languages ?? []
  const s = analysis.aiSummary
  if (!langs.length && !s) return null
  const analyzed = langs.filter((l) => l.analyzed)
  const skipped = langs.filter((l) => !l.analyzed)
  return (
    <section aria-label="저장소 개요" className="border-b border-line bg-panel">
      {langs.length > 0 && (
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 px-4 py-2 text-xs">
          <span className="text-muted">분석 범위</span>
          <span className="font-mono">
            {analyzed.map((l) => `${l.language} ${l.files}`).join(' · ') || '—'}
          </span>
          {skipped.length > 0 && (
            <span className="font-mono text-muted" title="규칙·AI 분석을 지원하지 않는 언어입니다. 비밀값(키·토큰) 검사만 적용했습니다.">
              미분석: {skipped.map((l) => `${l.language} ${l.files}`).join(' · ')}
            </span>
          )}
        </div>
      )}
      {s && (
        <details open className="border-t border-line px-4 py-3">
          <summary className="cursor-pointer text-xs font-semibold tracking-wide text-muted">AI 저장소 요약 · 검토 필요</summary>
          <div className="mt-2 flex flex-wrap gap-x-8 gap-y-3">
            <div className="flex min-w-0 flex-[2_1_420px] flex-col gap-1.5">
              <p className="m-0">{s.summary}</p>
              {s.architecture && <p className="m-0 text-muted">{s.architecture}</p>}
            </div>
            {s.riskAreas.length > 0 && (
              <div className="flex min-w-0 flex-[1_1_300px] flex-col gap-1">
                <span className="text-xs font-semibold text-muted">위험 영역</span>
                <ul className="m-0 flex list-none flex-col gap-1 p-0">
                  {s.riskAreas.map((r) => (
                    <li key={r.path} className="text-xs">
                      <button type="button" onClick={() => onOpenPath(r.path)} className={cx('border-0 bg-transparent p-0 font-mono text-low hover:underline')}>
                        {r.path}
                      </button>{' '}
                      <span className="text-muted">— {r.reason}</span>
                    </li>
                  ))}
                </ul>
              </div>
            )}
            {s.recommendations.length > 0 && (
              <div className="flex min-w-0 flex-[1_1_260px] flex-col gap-1">
                <span className="text-xs font-semibold text-muted">우선 조치</span>
                <ol className="m-0 flex flex-col gap-1 pl-4 text-xs">
                  {s.recommendations.map((r, i) => (
                    <li key={i}>{r}</li>
                  ))}
                </ol>
              </div>
            )}
          </div>
        </details>
      )}
    </section>
  )
}
