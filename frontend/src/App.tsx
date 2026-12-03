import { useCallback, useEffect, useState } from 'react'
import { createDevice, fetchDevices, type Device, type DeviceCreate } from './api'
import DeviceRegistrationForm from './DeviceRegistrationForm'
import './App.css'

type DeviceState =
  | { kind: 'loading' }
  | { kind: 'error'; message: string }
  | { kind: 'loaded'; devices: Device[] }

function App() {
  const [state, setState] = useState<DeviceState>({ kind: 'loading' })
  const [registrationOpen, setRegistrationOpen] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [registrationError, setRegistrationError] = useState<string | null>(null)
  const [successMessage, setSuccessMessage] = useState<string | null>(null)

  const refreshDevices = useCallback(async (signal?: AbortSignal) => {
    try {
      const devices = await fetchDevices(signal)
      setState({ kind: 'loaded', devices })
      return true
    } catch (error) {
      if (!signal?.aborted) {
        setState({
          kind: 'error',
          message: error instanceof Error ? error.message : 'An unexpected error occurred.',
        })
      }
      return false
    }
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    void fetchDevices(controller.signal)
      .then((devices) => setState({ kind: 'loaded', devices }))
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

  async function handleRegister(device: DeviceCreate) {
    setSubmitting(true)
    setRegistrationError(null)
    setSuccessMessage(null)
    try {
      const created = await createDevice(device)
      setRegistrationOpen(false)
      setSuccessMessage(`${created.name} was added successfully.`)
      const refreshed = await refreshDevices()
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
  const onlineCount = devices.filter((device) => device.status === 'online').length
  const metrics = [
    { label: 'Total Devices', value: devices.length, tone: 'total' },
    { label: 'Online Devices', value: onlineCount, tone: 'online' },
    { label: 'Offline Devices', value: devices.length - onlineCount, tone: 'offline' },
  ]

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
                  <p>All registered devices in your network.</p>
                </div>
                <span className="device-count">{devices.length} devices</span>
              </div>
              {devices.length === 0 ? (
                <p className="empty-state" role="status">No devices found.</p>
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
