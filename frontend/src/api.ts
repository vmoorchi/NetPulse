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
export type DeviceFilters = {
  search?: string
  status?: DeviceStatus
  device_type?: DeviceType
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
    response = await fetch(path, init)
  } catch (error) {
    if (error instanceof TypeError) {
      throw new Error('Unable to reach the API. Check that the backend is running and try again.')
    }
    throw error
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

export async function createDevice(device: DeviceCreate): Promise<Device> {
  const data = await request('/api/devices', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(device),
  })
  if (!isDevice(data)) throw new Error('The server returned an invalid device response.')
  return data
}
