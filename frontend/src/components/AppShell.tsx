import { NavLink, Navigate, Outlet, useLocation } from 'react-router'
import { useAuth } from '../auth/AuthContext'
import { useTheme } from '../lib/theme'
import { USE_MOCK } from '../api'
import { Button, Loading, Logo } from './ui'
import { cx } from '../lib/styles'

export function ThemeToggle() {
  const { theme, toggle } = useTheme()
  return (
    <Button variant="ghost" size="sm" onClick={toggle} aria-label={theme === 'dark' ? '라이트 모드로 전환' : '다크 모드로 전환'}>
      <svg aria-hidden="true" width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5">
        {theme === 'dark' ? (
          <>
            <circle cx="8" cy="8" r="3" />
            <path d="M8 1v1.5M8 13.5V15M1 8h1.5M13.5 8H15M3 3l1 1M12 12l1 1M3 13l1-1M12 4l1-1" />
          </>
        ) : (
          <path d="M13.5 9.5A5.5 5.5 0 0 1 6.5 2.5a5.5 5.5 0 1 0 7 7z" />
        )}
      </svg>
    </Button>
  )
}

export function RequireAuth() {
  const { user, ready } = useAuth()
  const loc = useLocation()
  if (!ready) return <Loading />
  if (!user) return <Navigate to="/login" replace state={{ from: loc.pathname }} />
  return <Outlet />
}

const navCls = ({ isActive }: { isActive: boolean }) =>
  cx('px-2.5 py-1.5 no-underline', isActive ? 'bg-subtle font-medium text-text' : 'text-muted hover:text-text')

export function AppShell() {
  const { user, logout } = useAuth()
  return (
    <div className="app-root flex h-full flex-col">
      <header className="no-print flex min-h-12 flex-wrap items-center gap-x-6 gap-y-2 border-b border-line bg-panel px-4 py-1.5">
        <NavLink to="/projects" className="text-text no-underline" aria-label="CodeGuard 홈">
          <Logo />
        </NavLink>
        <nav aria-label="주 메뉴" className="flex gap-1">
          <NavLink to="/projects" className={navCls}>
            프로젝트
          </NavLink>
        </nav>
        <div className="ml-auto flex items-center gap-2">
          {USE_MOCK && <span className="border border-line px-1.5 font-mono text-[11px] text-muted" title="브라우저 내 가짜 백엔드로 동작 중">mock api</span>}
          <NavLink to="/account" className="font-mono text-xs text-muted no-underline hover:text-text" title="계정 설정">
            {user?.email}
          </NavLink>
          <ThemeToggle />
          <Button variant="ghost" size="sm" onClick={logout}>
            로그아웃
          </Button>
        </div>
      </header>
      <div className="app-scroll min-h-0 flex-1 overflow-auto">
        <Outlet />
      </div>
    </div>
  )
}
