export type DeviceType = 'router' | 'switch' | 'server'
export type DeviceStatus = 'online' | 'offline'

export type Device = {
  device_id: string
  name: string
  device_type: DeviceType
  ip_address: string
  status: DeviceStatus
}

export type DeviceCreate = Omit<Device, 'status'> & { status?: DeviceStatus }
export type UserProfile = {
  id: number
  username: string
  role: 'admin' | 'viewer'
  is_active: boolean
  created_at: string
}
export type DeviceFilters = {
  search?: string
  status?: DeviceStatus
  device_type?: DeviceType
}

export type DeviceTypeCount = {
  device_type: DeviceType
  count: number
}

export type DeviceStatusCount = {
  status: DeviceStatus
  count: number
}

export type DeviceAlertCount = {
  device_id: string
  name: string
  alert_count: number
}

export type AnalyticsAlert = {
  alert_id: number
  device_id: string
  message: string
  timestamp: string
}

export type DeviceAnalytics = {
  total_devices: number
  online_devices: number
  offline_devices: number
  counts_by_device_type: DeviceTypeCount[]
  counts_by_status: DeviceStatusCount[]
  total_alerts: number
  alert_counts_per_device: DeviceAlertCount[]
  repeated_alert_devices: DeviceAlertCount[]
  latest_alerts: AnalyticsAlert[]
}

const ACCESS_TOKEN_KEY = 'netpulse_access_token'

export function readAccessToken(): string | null {
  return window.sessionStorage.getItem(ACCESS_TOKEN_KEY)
}

export function clearAccessToken(): void {
  window.sessionStorage.removeItem(ACCESS_TOKEN_KEY)
}

function isDevice(value: unknown): value is Device {
  if (typeof value !== 'object' || value === null) return false
  const device = value as Record<string, unknown>
  return (
    typeof device.device_id === 'string' &&
    typeof device.name === 'string' &&
    (device.device_type === 'router' ||
      device.device_type === 'switch' ||
      device.device_type === 'server') &&
    typeof device.ip_address === 'string' &&
    (device.status === 'online' || device.status === 'offline')
  )
}

function isNonNegativeInteger(value: unknown): value is number {
  return typeof value === 'number' && Number.isInteger(value) && value >= 0
}

function isDeviceAnalytics(value: unknown): value is DeviceAnalytics {
  if (typeof value !== 'object' || value === null) return false
  const analytics = value as Record<string, unknown>
  const isCountList = (
    items: unknown,
    isValidDimension: (dimension: unknown) => boolean,
  ): boolean => (
    Array.isArray(items) &&
    items.every((item) => (
      typeof item === 'object' &&
      item !== null &&
      isValidDimension(item) &&
      isNonNegativeInteger((item as Record<string, unknown>).count)
    ))
  )
  const isAlertCount = (item: unknown): boolean => (
    typeof item === 'object' &&
    item !== null &&
    typeof (item as Record<string, unknown>).device_id === 'string' &&
    typeof (item as Record<string, unknown>).name === 'string' &&
    isNonNegativeInteger((item as Record<string, unknown>).alert_count)
  )
  return (
    isNonNegativeInteger(analytics.total_devices) &&
    isNonNegativeInteger(analytics.online_devices) &&
    isNonNegativeInteger(analytics.offline_devices) &&
    isNonNegativeInteger(analytics.total_alerts) &&
    isCountList(
      analytics.counts_by_device_type,
      (item) => ['router', 'switch', 'server'].includes(
        (item as Record<string, unknown>).device_type as string,
      ),
    ) &&
    isCountList(
      analytics.counts_by_status,
      (item) => ['online', 'offline'].includes(
        (item as Record<string, unknown>).status as string,
      ),
    ) &&
    Array.isArray(analytics.alert_counts_per_device) &&
    analytics.alert_counts_per_device.every(isAlertCount) &&
    Array.isArray(analytics.repeated_alert_devices) &&
    analytics.repeated_alert_devices.every(isAlertCount) &&
    Array.isArray(analytics.latest_alerts) &&
    analytics.latest_alerts.every((item) => (
      typeof item === 'object' &&
      item !== null &&
      isNonNegativeInteger((item as Record<string, unknown>).alert_id) &&
      typeof (item as Record<string, unknown>).device_id === 'string' &&
      typeof (item as Record<string, unknown>).message === 'string' &&
      typeof (item as Record<string, unknown>).timestamp === 'string'
    ))
  )
}

function getErrorMessage(body: unknown, status: number): string {
  if (typeof body === 'object' && body !== null && 'detail' in body) {
    const detail = body.detail
    if (typeof detail === 'string') return detail
    if (Array.isArray(detail)) {
      return detail
        .map((item) => {
          if (typeof item !== 'object' || item === null) return null
          const error = item as Record<string, unknown>
          const location = Array.isArray(error.loc) ? error.loc.at(-1) : undefined
          const field = typeof location === 'string' ? `${location}: ` : ''
          return typeof error.msg === 'string' ? `${field}${error.msg}` : null
        })
        .filter((message): message is string => message !== null)
        .join(' ')
    }
  }
  return `Request failed (HTTP ${status}).`
}

async function request(path: string, init?: RequestInit): Promise<unknown> {
  let response: Response
  try {
    const headers = new Headers(init?.headers)
    const token = readAccessToken()
    if (token && !headers.has('Authorization')) {
      headers.set('Authorization', `Bearer ${token}`)
    }
    response = await fetch(path, { ...init, headers })
  } catch (error) {
    if (error instanceof TypeError) {
      throw new Error('Unable to reach the API. Check that the backend is running and try again.')
    }
    throw error
  }
  if (response.status === 401 && path !== '/api/auth/login') {
    clearAccessToken()
    window.dispatchEvent(new Event('netpulse:auth-expired'))
  }

  const text = await response.text()
  let body: unknown
  if (text) {
    try {
      body = JSON.parse(text) as unknown
    } catch {
      if (response.ok) throw new Error('The server returned an invalid response.')
    }
  }
  if (!response.ok) throw new Error(getErrorMessage(body, response.status))
  return body
}

export async function login(username: string, password: string): Promise<void> {
  const data = await request('/api/auth/login', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username, password }),
  })
  if (
    typeof data !== 'object' ||
    data === null ||
    typeof (data as Record<string, unknown>).access_token !== 'string'
  ) {
    throw new Error('The server returned an invalid sign-in response.')
  }
  window.sessionStorage.setItem(
    ACCESS_TOKEN_KEY,
    (data as Record<string, string>).access_token,
  )
}

export async function fetchCurrentUser(signal?: AbortSignal): Promise<UserProfile> {
  const data = await request('/api/auth/me', { signal })
  if (typeof data !== 'object' || data === null) {
    throw new Error('The server returned an invalid profile.')
  }
  const profile = data as Record<string, unknown>
  if (
    typeof profile.id !== 'number' ||
    typeof profile.username !== 'string' ||
    (profile.role !== 'admin' && profile.role !== 'viewer') ||
    typeof profile.is_active !== 'boolean' ||
    typeof profile.created_at !== 'string'
  ) {
    throw new Error('The server returned an invalid profile.')
  }
  return profile as UserProfile
}

export async function fetchDevices(
  filters: DeviceFilters = {},
  signal?: AbortSignal,
): Promise<Device[]> {
  const params = new URLSearchParams()
  if (filters.search?.trim()) params.set('search', filters.search.trim())
  if (filters.status) params.set('status', filters.status)
  if (filters.device_type) params.set('device_type', filters.device_type)
  const query = params.size > 0 ? `?${params.toString()}` : ''
  const data = await request(`/api/devices${query}`, { signal })
  if (!Array.isArray(data) || !data.every(isDevice)) {
    throw new Error('The server returned an invalid device list.')
  }
  return data
}

export async function fetchDeviceAnalytics(signal?: AbortSignal): Promise<DeviceAnalytics> {
  const data = await request('/api/analytics/devices', { signal })
  if (!isDeviceAnalytics(data)) {
    throw new Error('The server returned invalid device analytics.')
  }
  return data
}

export async function createDevice(device: DeviceCreate): Promise<Device> {
  const data = await request('/api/devices', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(device),
  })
  if (!isDevice(data)) throw new Error('The server returned an invalid device response.')
  return data
}

export async function updateDeviceStatus(
  deviceId: string,
  status: DeviceStatus,
): Promise<Device> {
  const data = await request(`/api/devices/${encodeURIComponent(deviceId)}/status`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ status }),
  })
  if (!isDevice(data)) throw new Error('The server returned an invalid device response.')
  return data
}
