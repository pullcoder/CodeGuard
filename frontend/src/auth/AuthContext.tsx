import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { api, type User } from '../api'

interface AuthState {
  user: User | null
  ready: boolean
  login(email: string, password: string): Promise<void>
  register(email: string, password: string, agreePrivacy: boolean): Promise<void>
  logout(): Promise<void>
}

const Ctx = createContext<AuthState | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const qc = useQueryClient()
  const [user, setUser] = useState<User | null>(null)
  const [ready, setReady] = useState(false)

  // 세션은 httpOnly 쿠키라 JS에서 볼 수 없으므로, 서버에 현재 사용자를 물어본다.
  useEffect(() => {
    api
      .me()
      .then(setUser)
      .catch(() => setUser(null))
      .finally(() => setReady(true))
  }, [])

  const login = useCallback(async (email: string, password: string) => {
    setUser((await api.login(email, password)).user)
  }, [])

  const register = useCallback(async (email: string, password: string, agreePrivacy: boolean) => {
    setUser((await api.register(email, password, agreePrivacy)).user)
  }, [])

  const logout = useCallback(async () => {
    try {
      await api.logout()
    } finally {
      setUser(null)
      qc.clear()
    }
  }, [qc])

  const value = useMemo(() => ({ user, ready, login, register, logout }), [user, ready, login, register, logout])
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}

// eslint-disable-next-line react-refresh/only-export-components
export function useAuth(): AuthState {
  const v = useContext(Ctx)
  if (!v) throw new Error('AuthProvider가 필요합니다.')
  return v
}
