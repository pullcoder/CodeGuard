import type { ApiClient } from './client'
import { httpApi } from './http'
import { mockApi } from './mock/mockApi'

/** VITE_USE_MOCK=false 이면 실제 FastAPI 서버를, 그 외에는 브라우저 내 Mock을 사용한다. */
export const USE_MOCK = import.meta.env.VITE_USE_MOCK !== 'false'

export const api: ApiClient = USE_MOCK ? mockApi : httpApi

export { ApiError, tokenStore } from './client'
export * from './types'
