import { useCallback, useEffect, useRef, useState } from 'react'
import {
  createDevice,
  clearAccessToken,
  fetchCurrentUser,
  fetchDeviceAnalytics,
  fetchDevices,
  login,
  readAccessToken,
  updateDeviceStatus,
  type Device,
  type DeviceAnalytics,
  type DeviceCreate,
  type DeviceFilters,
  type UserProfile,
} from './api'
import DeviceRegistrationForm from './DeviceRegistrationForm'
import LoginForm from './LoginForm'
import './App.css'

type DeviceState =
  | { kind: 'loading' }
  | { kind: 'error'; message: string }
  | { kind: 'loaded'; devices: Device[] }

type AnalyticsState =
  | { kind: 'loading' }
  | { kind: 'error'; message: string }
  | { kind: 'loaded'; analytics: DeviceAnalytics }

function App() {
  const [user, setUser] = useState<UserProfile | null>(null)
  const [authLoading, setAuthLoading] = useState(true)
  const [authSubmitting, setAuthSubmitting] = useState(false)
  const [authError, setAuthError] = useState<string | null>(null)
  const [state, setState] = useState<DeviceState>({ kind: 'loading' })
  const [analyticsState, setAnalyticsState] = useState<AnalyticsState>({ kind: 'loading' })
  const [fullInventory, setFullInventory] = useState<Device[]>([])
  const [filters, setFilters] = useState<DeviceFilters>({})
  const [filterLoading, setFilterLoading] = useState(false)
  const [filterError, setFilterError] = useState<string | null>(null)
  const skipFirstFilterRequest = useRef(true)
  const [registrationOpen, setRegistrationOpen] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [registrationError, setRegistrationError] = useState<string | null>(null)
  const [successMessage, setSuccessMessage] = useState<string | null>(null)
  const [statusUpdatingId, setStatusUpdatingId] = useState<string | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    const onAuthExpired = () => {
      setUser(null)
      setAuthLoading(false)
      setAuthError('Your session has expired. Sign in again.')
      setState({ kind: 'loading' })
    }
    window.addEventListener('netpulse:auth-expired', onAuthExpired)

    if (!readAccessToken()) {
      setAuthLoading(false)
      return () => {
        controller.abort()
        window.removeEventListener('netpulse:auth-expired', onAuthExpired)
      }
    }

    void fetchCurrentUser(controller.signal)
      .then((profile) => {
        if (!controller.signal.aborted) setUser(profile)
      })
      .catch(() => {
        if (!controller.signal.aborted) {
          clearAccessToken()
          setUser(null)
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setAuthLoading(false)
      })

    return () => {
      controller.abort()
      window.removeEventListener('netpulse:auth-expired', onAuthExpired)
    }
  }, [])

  const refreshDevices = useCallback(async (currentFilters: DeviceFilters) => {
    try {
      const [allDevices, devices] = await Promise.all([
        fetchDevices(),
        fetchDevices(currentFilters),
      ])
      setFullInventory(allDevices)
      setState({ kind: 'loaded', devices })
      setFilterError(null)
      return true
    } catch (error) {
      setFilterError(error instanceof Error ? error.message : 'An unexpected error occurred.')
      return false
    }
  }, [])

  useEffect(() => {
    if (!user) return
    const controller = new AbortController()
    void fetchDevices({}, controller.signal)
      .then((devices) => {
        setFullInventory(devices)
        setState({ kind: 'loaded', devices })
      })
      .catch((error: unknown) => {
        if (!controller.signal.aborted) {
          setState({
            kind: 'error',
            message: error instanceof Error ? error.message : 'An unexpected error occurred.',
          })
        }
      })
    return () => controller.abort()
  }, [user])

  const refreshAnalytics = useCallback(async (signal?: AbortSignal) => {
    try {
      const analytics = await fetchDeviceAnalytics(signal)
      setAnalyticsState({ kind: 'loaded', analytics })
      return true
    } catch (error) {
      if (!signal?.aborted) {
        setAnalyticsState({
          kind: 'error',
          message: error instanceof Error ? error.message : 'Unable to load device analytics.',
        })
      }
      return false
    }
  }, [])

  useEffect(() => {
    if (!user) return
    const controller = new AbortController()
    void fetchDeviceAnalytics(controller.signal)
      .then((analytics) => setAnalyticsState({ kind: 'loaded', analytics }))
      .catch((error: unknown) => {
        if (!controller.signal.aborted) {
          setAnalyticsState({
            kind: 'error',
            message: error instanceof Error ? error.message : 'Unable to load device analytics.',
          })
        }
      })
    return () => controller.abort()
  }, [user])

  useEffect(() => {
    if (!user) return
    if (skipFirstFilterRequest.current) {
      skipFirstFilterRequest.current = false
      return
    }

    const controller = new AbortController()
    const timeout = window.setTimeout(() => {
      setFilterLoading(true)
      setFilterError(null)
      void fetchDevices(filters, controller.signal)
        .then((devices) => {
          if (!controller.signal.aborted) setState({ kind: 'loaded', devices })
        })
        .catch((error: unknown) => {
          if (!controller.signal.aborted) {
            setFilterError(
              error instanceof Error ? error.message : 'Unable to load matching devices.',
            )
          }
        })
        .finally(() => {
          if (!controller.signal.aborted) setFilterLoading(false)
        })
    }, 250)

    return () => {
      window.clearTimeout(timeout)
      controller.abort()
    }
  }, [filters, user])

  async function handleLogin(username: string, password: string) {
    setAuthSubmitting(true)
    setAuthError(null)
    try {
      await login(username, password)
      const profile = await fetchCurrentUser()
      setUser(profile)
    } catch (error) {
      clearAccessToken()
      setAuthError(error instanceof Error ? error.message : 'Unable to sign in.')
    } finally {
      setAuthSubmitting(false)
    }
  }

  function handleLogout() {
    clearAccessToken()
    setUser(null)
    setAuthError(null)
    setRegistrationOpen(false)
    setRegistrationError(null)
  }

  async function handleRegister(device: DeviceCreate) {
    setSubmitting(true)
    setRegistrationError(null)
    setSuccessMessage(null)
    try {
      const created = await createDevice(device)
      setRegistrationOpen(false)
      setSuccessMessage(`${created.name} was added successfully.`)
      const refreshed = await refreshDevices(filters)
      const analyticsRefreshed = await refreshAnalytics()
      if (!refreshed) {
        setSuccessMessage(`${created.name} was added, but the inventory could not be refreshed.`)
      } else if (!analyticsRefreshed) {
        setSuccessMessage(`${created.name} was added, but analytics could not be refreshed.`)
      }
    } catch (error) {
      setRegistrationError(error instanceof Error ? error.message : 'Unable to add this device.')
    } finally {
      setSubmitting(false)
    }
  }

  async function handleStatusUpdate(device: Device) {
    const nextStatus = device.status === 'online' ? 'offline' : 'online'
    setStatusUpdatingId(device.device_id)
    setFilterError(null)
    try {
      const updated = await updateDeviceStatus(device.device_id, nextStatus)
      setState((current) => current.kind === 'loaded'
        ? { kind: 'loaded', devices: current.devices.map((item) => (
          item.device_id === updated.device_id ? updated : item
        )) }
        : current)
      setFullInventory((current) => current.map((item) => (
        item.device_id === updated.device_id ? updated : item
      )))
      await refreshAnalytics()
    } catch (error) {
      setFilterError(error instanceof Error ? error.message : 'Unable to update device status.')
    } finally {
      setStatusUpdatingId(null)
    }
  }

  if (authLoading) {
    return <main className="auth-page"><p role="status">Checking session…</p></main>
  }
  if (!user) {
    return (
      <LoginForm
        error={authError}
        submitting={authSubmitting}
        onSubmit={handleLogin}
      />
    )
  }

  const devices = state.kind === 'loaded' ? state.devices : []
  const analytics = analyticsState.kind === 'loaded' ? analyticsState.analytics : null
  const onlineCount = fullInventory.filter((device) => device.status === 'online').length
  const metrics = [
    { label: 'Total Devices', value: fullInventory.length, tone: 'total' },
    { label: 'Online Devices', value: onlineCount, tone: 'online' },
    { label: 'Offline Devices', value: fullInventory.length - onlineCount, tone: 'offline' },
  ]
  const hasFilters = Boolean(filters.search?.trim() || filters.status || filters.device_type)

  return (
    <>
      <header className="topbar">
        <div className="topbar-inner">
          <div className="brand">
            <span className="brand-mark" aria-hidden="true">N</span>
            <span>NetPulse</span>
          </div>
          <div className="account-controls">
            <span className="topbar-label">{user.username} · {user.role}</span>
            <button className="button secondary logout-button" type="button" onClick={handleLogout}>
              Sign out
            </button>
          </div>
        </div>
      </header>
      <main className="dashboard">
        <div className="page-heading">
          <div>
            <p className="eyebrow">NETWORK MANAGEMENT</p>
            <h1>Device dashboard</h1>
            <p>Monitor your network devices and their current status.</p>
          </div>
          {user.role === 'admin' && <button
            className="button primary add-device-button"
            type="button"
            onClick={() => {
              setRegistrationError(null)
              setRegistrationOpen(true)
            }}
          >
            Add Device
          </button>}
        </div>

        {successMessage && (
          <p className="success-message" role="status">{successMessage}</p>
        )}
        {state.kind === 'loading' && (
          <div className="state-message" role="status">Loading devices...</div>
        )}
        {state.kind === 'error' && (
          <div className="state-message error" role="alert">
            <strong>Unable to load devices.</strong> {state.message} Check that the API is running.
          </div>
        )}
        {state.kind === 'loaded' && (
          <>
            <section className="metrics" aria-label="Device overview">
              {metrics.map((metric) => (
                <article className={`metric-card ${metric.tone}`} key={metric.label}>
                  <h2>{metric.label}</h2>
                  <p>{metric.value}</p>
                </article>
              ))}
            </section>

            <section className="analytics" aria-labelledby="analytics-heading">
              <div className="analytics-heading">
                <div>
                  <p className="eyebrow">DATABASE INSIGHTS</p>
                  <h2 id="analytics-heading">Device analytics</h2>
                  <p>Alert activity and device breakdowns from the backend.</p>
                </div>
                {analytics && (
                  <div className="alert-total">
                    <span>Total alerts</span>
                    <strong>{analytics.total_alerts}</strong>
                  </div>
                )}
              </div>
              {analyticsState.kind === 'loading' && (
                <p className="analytics-state" role="status">Loading device analytics...</p>
              )}
              {analyticsState.kind === 'error' && (
                <p className="analytics-state analytics-error" role="alert">
                  Unable to load device analytics. {analyticsState.message}
                </p>
              )}
              {analytics && (
                <>
                  <div className="analytics-breakdowns">
                    <section className="analytics-panel" aria-labelledby="type-breakdown-heading">
                      <h3 id="type-breakdown-heading">Devices by type</h3>
                      <ul className="breakdown-list">
                        {analytics.counts_by_device_type.map((item) => (
                          <li key={item.device_type}>
                            <span>{item.device_type}</span>
                            <strong>{item.count}</strong>
                          </li>
                        ))}
                      </ul>
                    </section>
                    <section className="analytics-panel" aria-labelledby="status-breakdown-heading">
                      <h3 id="status-breakdown-heading">Devices by status</h3>
                      <ul className="breakdown-list">
                        {analytics.counts_by_status.map((item) => (
                          <li key={item.status}>
                            <span className={`status-label ${item.status}`}>{item.status}</span>
                            <strong>{item.count}</strong>
                          </li>
                        ))}
                      </ul>
                    </section>
                    <section className="analytics-panel" aria-labelledby="repeated-alerts-heading">
                      <h3 id="repeated-alerts-heading">Repeated alerts</h3>
                      {analytics.repeated_alert_devices.length === 0 ? (
                        <p className="analytics-empty">No devices have repeated alerts.</p>
                      ) : (
                        <ul className="alert-device-list">
                          {analytics.repeated_alert_devices.map((item) => (
                            <li key={item.device_id}>
                              <span>
                                <strong>{item.name}</strong>
                                <small>{item.device_id}</small>
                              </span>
                              <strong>{item.alert_count}</strong>
                            </li>
                          ))}
                        </ul>
                      )}
                    </section>
                  </div>
                  <section className="device-alert-counts" aria-labelledby="device-alert-counts-heading">
                    <div className="latest-alerts-heading">
                      <h3 id="device-alert-counts-heading">Alerts per device</h3>
                      <span>{analytics.alert_counts_per_device.length} devices</span>
                    </div>
                    {analytics.alert_counts_per_device.length === 0 ? (
                      <p className="analytics-empty">No devices have been recorded.</p>
                    ) : (
                      <ul className="alert-count-list">
                        {analytics.alert_counts_per_device.map((item) => (
                          <li key={item.device_id}>
                            <span>
                              <strong>{item.name}</strong>
                              <small>{item.device_id}</small>
                            </span>
                            <strong>{item.alert_count}</strong>
                          </li>
                        ))}
                      </ul>
                    )}
                  </section>
                  <section className="latest-alerts" aria-labelledby="latest-alerts-heading">
                    <div className="latest-alerts-heading">
                      <h3 id="latest-alerts-heading">Latest alerts</h3>
                      <span>{analytics.latest_alerts.length} shown</span>
                    </div>
                    {analytics.latest_alerts.length === 0 ? (
                      <p className="analytics-empty">No alerts have been recorded.</p>
                    ) : (
                      <ul className="latest-alert-list">
                        {analytics.latest_alerts.map((alert) => (
                          <li key={alert.alert_id}>
                            <span className="alert-message">
                              <strong>{alert.message}</strong>
                              <small>{alert.device_id}</small>
                            </span>
                            <time dateTime={alert.timestamp}>
                              {new Date(alert.timestamp).toLocaleString()}
                            </time>
                          </li>
                        ))}
                      </ul>
                    )}
                  </section>
                </>
              )}
            </section>

            <section className="inventory" aria-labelledby="inventory-heading">
              <div className="inventory-heading">
                <div>
                  <h2 id="inventory-heading">Device inventory</h2>
                  <p>Search and filter registered devices.</p>
                </div>
                <span className="device-count">{devices.length} devices</span>
              </div>
              <div className="inventory-filters" aria-label="Device search and filters">
                <label className="search-field">
                  Search
                  <input
                    type="search"
                    value={filters.search ?? ''}
                    onChange={(event) => {
                      const search = event.target.value
                      setFilters((current) => ({ ...current, search }))
                    }}
                    placeholder="Search name, IP, or device ID"
                  />
                </label>
                <label>
                  Status
                  <select
                    value={filters.status ?? ''}
                    onChange={(event) => {
                      const status = event.target.value as DeviceFilters['status']
                      setFilters((current) => ({ ...current, status: status || undefined }))
                    }}
                  >
                    <option value="">All statuses</option>
                    <option value="online">Online</option>
                    <option value="offline">Offline</option>
                  </select>
                </label>
                <label>
                  Device type
                  <select
                    value={filters.device_type ?? ''}
                    onChange={(event) => {
                      const deviceType = event.target.value as DeviceFilters['device_type']
                      setFilters((current) => ({ ...current, device_type: deviceType || undefined }))
                    }}
                  >
                    <option value="">All types</option>
                    <option value="router">Router</option>
                    <option value="switch">Switch</option>
                    <option value="server">Server</option>
                  </select>
                </label>
                <button
                  className="button secondary clear-filters"
                  type="button"
                  disabled={!hasFilters && !filterLoading}
                  onClick={() => setFilters({})}
                >
                  Clear filters
                </button>
              </div>
              {filterError && (
                <p className="filter-error" role="alert">
                  Unable to refresh matching devices. {filterError}
                </p>
              )}
              {filterLoading && (
                <p className="filter-loading" role="status">Updating device results...</p>
              )}
              {devices.length === 0 ? (
                <p className="empty-state" role="status">
                  {hasFilters
                    ? 'No devices match your search and filters.'
                    : 'No devices found. Add a device to get started.'}
                </p>
              ) : (
                <div className="table-scroll" tabIndex={0} role="region" aria-label="Device inventory table">
                  <table>
                    <thead>
                      <tr>
                        <th scope="col">ID</th>
                        <th scope="col">Name</th>
                        <th scope="col">Type</th>
                        <th scope="col">IP address</th>
                        <th scope="col">Status</th>
                        {user.role === 'admin' && <th scope="col">Actions</th>}
                      </tr>
                    </thead>
                    <tbody>
                      {devices.map((device) => (
                        <tr key={device.device_id}>
                          <td className="device-id">{device.device_id}</td>
                          <td className="device-name">{device.name}</td>
                          <td className="device-type">{device.device_type}</td>
                          <td>{device.ip_address}</td>
                          <td>
                            <span className={`status-badge ${device.status}`}>
                              <span aria-hidden="true" className="status-dot" />
                              {device.status}
                            </span>
                          </td>
                          {user.role === 'admin' && (
                            <td>
                              <button
                                className="button secondary status-action"
                                type="button"
                                disabled={statusUpdatingId === device.device_id}
                                onClick={() => void handleStatusUpdate(device)}
                              >
                                Set {device.status === 'online' ? 'offline' : 'online'}
                              </button>
                            </td>
                          )}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>
          </>
        )}
      </main>
      {registrationOpen && (
        <DeviceRegistrationForm
          submitting={submitting}
          error={registrationError}
          onClose={() => {
            if (!submitting) {
              setRegistrationOpen(false)
              setRegistrationError(null)
            }
          }}
          onSubmit={handleRegister}
        />
      )}
    </>
  )
}

export default App
