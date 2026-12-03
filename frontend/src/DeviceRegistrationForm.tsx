import { useState, type FormEvent } from 'react'
import type { DeviceCreate, DeviceStatus, DeviceType } from './api'

type Props = {
  submitting: boolean
  error: string | null
  onClose: () => void
  onSubmit: (device: DeviceCreate) => void
}

const ipv4Pattern =
  '^(?:(?:25[0-5]|2[0-4][0-9]|1[0-9]{2}|[1-9]?[0-9])\\.){3}(?:25[0-5]|2[0-4][0-9]|1[0-9]{2}|[1-9]?[0-9])$'

function DeviceRegistrationForm({ submitting, error, onClose, onSubmit }: Props) {
  const [deviceId, setDeviceId] = useState('')
  const [name, setName] = useState('')
  const [deviceType, setDeviceType] = useState<DeviceType>('router')
  const [ipAddress, setIpAddress] = useState('')
  const [status, setStatus] = useState<DeviceStatus>('online')
  const [validationError, setValidationError] = useState<string | null>(null)

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!deviceId.trim()) {
      setValidationError('Device ID is required.')
      return
    }
    if (!name.trim()) {
      setValidationError('Device name is required.')
      return
    }
    setValidationError(null)
    onSubmit({
      device_id: deviceId.trim(),
      name: name.trim(),
      device_type: deviceType,
      ip_address: ipAddress.trim(),
      status,
    })
  }

  return (
    <div className="dialog-backdrop">
      <section
        className="registration-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="registration-heading"
      >
        <div className="dialog-heading">
          <div>
            <p className="eyebrow">DEVICE INVENTORY</p>
            <h2 id="registration-heading">Add device</h2>
          </div>
          <button
            className="icon-button"
            type="button"
            onClick={onClose}
            aria-label="Close registration form"
            disabled={submitting}
          >
            ×
          </button>
        </div>
        <p className="dialog-intro">Enter the device details to add it to your network.</p>
        <form className="registration-form" onSubmit={handleSubmit}>
          <label>
            Device ID
            <input
              autoFocus
              required
              value={deviceId}
              onChange={(event) => setDeviceId(event.target.value)}
              placeholder="router-01"
              disabled={submitting}
            />
          </label>
          <label>
            Name
            <input
              required
              value={name}
              onChange={(event) => setName(event.target.value)}
              placeholder="Main router"
              disabled={submitting}
            />
          </label>
          <label>
            Device type
            <select
              value={deviceType}
              onChange={(event) => setDeviceType(event.target.value as DeviceType)}
              disabled={submitting}
            >
              <option value="router">Router</option>
              <option value="switch">Switch</option>
              <option value="server">Server</option>
            </select>
          </label>
          <label>
            IP address
            <input
              required
              inputMode="decimal"
              pattern={ipv4Pattern}
              title="Enter a valid IPv4 address."
              value={ipAddress}
              onChange={(event) => setIpAddress(event.target.value)}
              placeholder="192.168.1.10"
              disabled={submitting}
            />
          </label>
          <label>
            Initial status
            <select
              value={status}
              onChange={(event) => setStatus(event.target.value as DeviceStatus)}
              disabled={submitting}
            >
              <option value="online">Online</option>
              <option value="offline">Offline</option>
            </select>
          </label>
          {(validationError || error) && (
            <p className="form-error" role="alert">{validationError ?? error}</p>
          )}
          <div className="form-actions">
            <button
              className="button secondary"
              type="button"
              onClick={onClose}
              disabled={submitting}
            >
              Cancel
            </button>
            <button className="button primary" type="submit" disabled={submitting}>
              {submitting ? 'Adding device...' : 'Add device'}
            </button>
          </div>
        </form>
      </section>
    </div>
  )
}

export default DeviceRegistrationForm
