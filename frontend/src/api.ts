export type User = { id: string; username: string }
export type Account = { id: string; platform: string; account_label: string; currency: string; status: string; created_at: string }
export type Fund = { id: string; market: string; code: string; share_class: string; name: string; fund_type: string; currency: string; created_at: string }

function csrfToken(): string | undefined {
  const name = location.protocol === 'https:' ? '__Host-pfm_csrf=' : 'pfm_csrf='
  const item = document.cookie.split('; ').find(entry => entry.startsWith(name))
  return item ? decodeURIComponent(item.slice(name.length)) : undefined
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers)
  if (init.body && !headers.has('Content-Type')) headers.set('Content-Type', 'application/json')
  if (['POST', 'PATCH', 'PUT', 'DELETE'].includes((init.method ?? 'GET').toUpperCase())) {
    const csrf = csrfToken()
    if (csrf) headers.set('X-CSRF-Token', csrf)
  }
  const response = await fetch(`/api/v1${path}`, { ...init, headers, credentials: 'include' })
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}))
    if (response.status === 403 && payload.detail === '请重新验证设备') location.replace('/')
    if (response.status === 401 && !path.startsWith('/auth/')) window.dispatchEvent(new Event('session-expired'))
    if (response.status === 503) throw new Error('服务暂时不可用，请检查主机连接后重试')
    if (response.status === 429 && path.startsWith('/auth/')) throw new Error('登录次数过多，请 15 分钟后重试')
    const detail = typeof payload.detail === 'object' && payload.detail
      ? payload.detail.status
        ? `${payload.detail.status}: ${payload.detail.reason ?? ''}`
        : `${payload.detail.gate_status ?? 'BLOCKED'}: ${(payload.detail.reason_codes ?? []).join(', ')}`
      : payload.detail
    const err = new Error(detail ?? `请求失败（${response.status}）`) as Error & {
      status?: number; detail?: unknown
    }
    err.status = response.status
    err.detail = payload.detail
    throw err
  }
  if (response.status === 204) return undefined as T
  return response.json() as Promise<T>
}
