import { useState, type FormEvent } from 'react'
import { Link, Navigate, useLocation, useNavigate } from 'react-router'
import { ApiError, USE_MOCK } from '../api'
import { useAuth } from '../auth/AuthContext'
import { ThemeToggle } from '../components/AppShell'
import { Button, Field, Logo } from '../components/ui'
import { validateEmail, validatePassword } from '../lib/validation'

const DEMO = { email: 'demo@codeguard.dev', password: 'Guard!pass2026' }

export function AuthPage({ mode }: { mode: 'login' | 'register' }) {
  const { user, login, register } = useAuth()
  const nav = useNavigate()
  const from = (useLocation().state as { from?: string } | null)?.from ?? '/projects'
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [over14, setOver14] = useState(false)
  const [errors, setErrors] = useState<Record<string, string | null>>({})
  const [formError, setFormError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  if (user) return <Navigate to={from} replace />

  const isRegister = mode === 'register'

  async function run(fn: () => Promise<void>) {
    setBusy(true)
    setFormError(null)
    try {
      await fn()
      nav(from, { replace: true })
    } catch (e) {
      setFormError(e instanceof Error ? e.message : '요청에 실패했습니다.')
    } finally {
      setBusy(false)
    }
  }

  function submit(e: FormEvent) {
    e.preventDefault()
    const next = {
      email: validateEmail(email),
      password: isRegister ? validatePassword(password, email) : password ? null : '비밀번호를 입력하세요.',
      confirm: isRegister && confirm !== password ? '비밀번호가 일치하지 않습니다.' : null,
      over14: isRegister && !over14 ? '만 14세 이상만 가입할 수 있습니다.' : null,
    }
    setErrors(next)
    if (Object.values(next).some(Boolean)) return
    run(() => (isRegister ? register(email, password, over14) : login(email, password)))
  }

  function demo() {
    run(async () => {
      try {
        await login(DEMO.email, DEMO.password)
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) await register(DEMO.email, DEMO.password, true)
        else throw e
      }
    })
  }

  return (
    <div className="flex min-h-full flex-col">
      <header className="flex h-12 items-center justify-between px-4">
        <Logo />
        <ThemeToggle />
      </header>
      <main className="flex flex-1 items-start justify-center px-4 pt-[12vh] pb-12">
        <div className="w-full max-w-sm">
          <h1 className="mb-1 text-xl font-semibold tracking-tight">{isRegister ? '계정 만들기' : '로그인'}</h1>
          <p className="mb-6 text-muted">Python 코드의 오류와 보안 취약점을 분석합니다.</p>
          <form onSubmit={submit} noValidate className="flex flex-col gap-4 border border-line bg-panel p-5">
            <Field label="이메일" type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} error={errors.email} />
            <Field
              label="비밀번호"
              type="password"
              autoComplete={isRegister ? 'new-password' : 'current-password'}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              error={errors.password}
              hint={isRegister ? '예: 소문자+숫자+특수문자 8자 이상 (대문자는 선택). 2종류만 쓰면 10자 이상.' : undefined}
            />
            {isRegister && (
              <Field label="비밀번호 확인" type="password" autoComplete="new-password" value={confirm} onChange={(e) => setConfirm(e.target.value)} error={errors.confirm} />
            )}
            {isRegister && (
              <fieldset className="m-0 flex flex-col gap-2 border border-line p-3">
                <legend className="px-1 text-xs font-semibold text-muted">개인정보 처리 안내</legend>
                <dl className="m-0 grid grid-cols-[64px_minmax(0,1fr)] gap-x-2 gap-y-1 text-xs">
                  <dt className="text-muted">항목</dt>
                  <dd className="m-0">이메일, 비밀번호(암호화 저장), 접속 기록(IP, 브라우저 정보)</dd>
                  <dt className="text-muted">목적</dt>
                  <dd className="m-0">회원 식별, 로그인, 보안 사고 대응</dd>
                  <dt className="text-muted">보유 기간</dt>
                  <dd className="m-0">회원 탈퇴 시까지 (접속 기록은 관련 법령에 따른 기간)</dd>
                </dl>
                <p className="m-0 text-xs text-muted">
                  위 정보는 회원 서비스 제공(계약 이행)에 필요한 최소한의 정보로, 별도 동의 없이 처리합니다(개인정보 보호법 제15조 제1항 제4호). 자세한 내용은{' '}
                  <Link to="/privacy" target="_blank">
                    개인정보 처리방침
                  </Link>
                  을 확인하세요.
                </p>
                <label className="flex items-center gap-2">
                  <input type="checkbox" checked={over14} onChange={(e) => setOver14(e.target.checked)} aria-invalid={!!errors.over14} />
                  만 14세 이상입니다. (필수)
                </label>
                {errors.over14 && (
                  <span role="alert" className="text-xs text-crit">
                    {errors.over14}
                  </span>
                )}
              </fieldset>
            )}
            {formError && (
              <p role="alert" className="m-0 bg-crit-bg px-2.5 py-2 text-crit">
                {formError}
              </p>
            )}
            <Button type="submit" variant="primary" disabled={busy} className="h-9">
              {busy ? '처리 중…' : isRegister ? '가입하기' : '로그인'}
            </Button>
          </form>
          <div className="mt-4 flex flex-wrap items-center justify-between gap-2 text-muted">
            {isRegister ? (
              <span>
                이미 계정이 있나요? <Link to="/login">로그인</Link>
              </span>
            ) : (
              <span>
                계정이 없나요? <Link to="/register">가입하기</Link>
              </span>
            )}
            {USE_MOCK && (
              <Button variant="ghost" size="sm" onClick={demo} disabled={busy}>
                데모 계정으로 시작
              </Button>
            )}
          </div>
        </div>
      </main>
    </div>
  )
}
