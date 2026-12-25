import { useEffect, useState } from 'react'
import './style.css'

async function readJson(response) {
  const data = await response.json()
  if (!response.ok) throw new Error(data.detail || 'The request failed')
  return data
}

function App() {
  const [user, setUser] = useState(null)
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [csrfToken, setCsrfToken] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)

  async function loadCsrfToken() {
    const data = await readJson(await fetch('/api/auth/csrf'))
    setCsrfToken(data.csrf_token)
    return data.csrf_token
  }

  useEffect(() => {
    Promise.all([
      fetch('/api/auth/me').then(async (response) => response.ok ? response.json() : null),
      loadCsrfToken(),
    ])
      .then(([currentUser]) => {
        setUser(currentUser)
        if (currentUser) window.history.replaceState({}, '', currentUser.role === 'agent' ? '/agent' : '/customer')
      })
      .catch(() => setError('Cannot reach the support API. Start FastAPI on port 8000.'))
      .finally(() => setLoading(false))
  }, [])

  async function handleLogin(event) {
    event.preventDefault()
    setError('')
    try {
      const token = csrfToken || await loadCsrfToken()
      const result = await readJson(await fetch('/api/auth/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': token },
        body: JSON.stringify({ email, password }),
      }))
      setUser(result)
      window.history.replaceState({}, '', result.role === 'agent' ? '/agent' : '/customer')
    } catch (requestError) {
      setError(requestError.message)
    }
  }

  async function handleLogout() {
    setError('')
    try {
      await readJson(await fetch('/api/auth/logout', {
        method: 'POST',
        headers: { 'X-CSRF-Token': csrfToken },
      }))
      setUser(null)
      window.history.replaceState({}, '', '/')
      setPassword('')
    } catch (requestError) {
      setError(requestError.message)
    }
  }

  if (loading) return <main className="page"><p role="status">Loading…</p></main>

  if (user) {
    const isAgent = user.role === 'agent'
    return (
      <main className="page">
        <section className="card">
          <p className="eyebrow">Support Ticketing</p>
          <h1>{isAgent ? 'Agent workspace' : 'Customer portal'}</h1>
          <p className="muted">Signed in as {user.name} ({user.email})</p>
          <div className="placeholder" role="status">
            {isAgent
              ? 'Your agent tools will be added in Phase 3.'
              : 'Your tickets will appear here after ticket management is added in Phase 3.'}
          </div>
          {error && <p className="error" role="alert">{error}</p>}
          <button className="secondary" onClick={handleLogout}>Log out</button>
        </section>
      </main>
    )
  }

  return (
    <main className="page">
      <section className="card">
        <p className="eyebrow">Support Ticketing</p>
        <h1>Sign in</h1>
        <p className="muted">Use your customer or support agent account.</p>
        <form onSubmit={handleLogin}>
          <label htmlFor="email">Email</label>
          <input id="email" type="email" autoComplete="username" required value={email} onChange={(event) => setEmail(event.target.value)} />
          <label htmlFor="password">Password</label>
          <input id="password" type="password" autoComplete="current-password" required value={password} onChange={(event) => setPassword(event.target.value)} />
          {error && <p className="error" role="alert">{error}</p>}
          <button type="submit">Sign in</button>
        </form>
        <aside className="demo-accounts">
          <strong>Demo accounts</strong>
          <p>Customers: avery@example.test or jordan@example.test · CustomerPass123!</p>
          <p>Agents: casey.agent@example.test or morgan.agent@example.test · AgentPass123!</p>
        </aside>
      </section>
    </main>
  )
}

export default App
