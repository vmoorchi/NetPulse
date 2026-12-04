import { useState, type FormEvent } from 'react'

type Props = {
  error: string | null
  submitting: boolean
  onSubmit: (username: string, password: string) => void
}

function LoginForm({ error, submitting, onSubmit }: Props) {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    onSubmit(username.trim(), password)
  }

  return (
    <main className="auth-page">
      <section className="auth-panel" aria-labelledby="login-heading">
        <div className="auth-brand">
          <span className="brand-mark" aria-hidden="true">N</span>
          <span>NetPulse</span>
        </div>
        <p className="eyebrow">SECURE ACCESS</p>
        <h1 id="login-heading">Sign in</h1>
        <form className="login-form" onSubmit={handleSubmit}>
          <label>
            Username
            <input
              autoComplete="username"
              autoFocus
              maxLength={128}
              required
              value={username}
              onChange={(event) => setUsername(event.target.value)}
              disabled={submitting}
            />
          </label>
          <label>
            Password
            <input
              autoComplete="current-password"
              maxLength={1024}
              required
              type="password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              disabled={submitting}
            />
          </label>
          {error && <p className="login-error" role="alert">{error}</p>}
          <button className="button primary login-button" type="submit" disabled={submitting}>
            {submitting ? 'Signing in…' : 'Sign in'}
          </button>
        </form>
      </section>
    </main>
  )
}

export default LoginForm