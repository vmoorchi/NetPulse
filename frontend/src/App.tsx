import { useCallback, useEffect, useRef, useState } from 'react'
import {
  createDevice,
  fetchDevices,
  type Device,
  type DeviceCreate,
  type DeviceFilters,
} from './api'
import DeviceRegistrationForm from './DeviceRegistrationForm'
import './App.css'

type DeviceState =
  | { kind: 'loading' }
  | { kind: 'error'; message: string }
  | { kind: 'loaded'; devices: Device[] }

function App() {
  const [state, setState] = useState<DeviceState>({ kind: 'loading' })
  const [fullInventory, setFullInventory] = useState<Device[]>([])
  const [filters, setFilters] = useState<DeviceFilters>({})
  const [filterLoading, setFilterLoading] = useState(false)
  const [filterError, setFilterError] = useState<string | null>(null)
  const skipFirstFilterRequest = useRef(true)
  const [registrationOpen, setRegistrationOpen] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [registrationError, setRegistrationError] = useState<string | null>(null)
  const [successMessage, setSuccessMessage] = useState<string | null>(null)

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
  }, [])

  useEffect(() => {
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
  }, [filters])

  async function handleRegister(device: DeviceCreate) {
    setSubmitting(true)
    setRegistrationError(null)
    setSuccessMessage(null)
    try {
      const created = await createDevice(device)
      setRegistrationOpen(false)
      setSuccessMessage(`${created.name} was added successfully.`)
      const refreshed = await refreshDevices(filters)
      if (!refreshed) {
        setSuccessMessage(`${created.name} was added, but the inventory could not be refreshed.`)
      }
    } catch (error) {
      setRegistrationError(error instanceof Error ? error.message : 'Unable to add this device.')
    } finally {
      setSubmitting(false)
    }
  }

  const devices = state.kind === 'loaded' ? state.devices : []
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
          <span className="topbar-label">Network overview</span>
        </div>
      </header>
      <main className="dashboard">
        <div className="page-heading">
          <div>
            <p className="eyebrow">NETWORK MANAGEMENT</p>
            <h1>Device dashboard</h1>
            <p>Monitor your network devices and their current status.</p>
          </div>
          <button
            className="button primary add-device-button"
            type="button"
            onClick={() => {
              setRegistrationError(null)
              setRegistrationOpen(true)
            }}
          >
            Add Device
          </button>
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
