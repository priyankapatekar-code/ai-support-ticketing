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
  const [tickets, setTickets] = useState([])
  const [selectedTicket, setSelectedTicket] = useState(null)
  const [agents, setAgents] = useState([])
  const [subject, setSubject] = useState('')
  const [description, setDescription] = useState('')
  const [category, setCategory] = useState('General')
  const [priority, setPriority] = useState('Medium')
  const [reply, setReply] = useState('')

  async function loadCsrfToken() {
    const data = await readJson(await fetch('/api/auth/csrf'))
    setCsrfToken(data.csrf_token)
    return data.csrf_token
  }

  async function loadTickets(currentUser = user) {
    if (!currentUser) return
    const path = currentUser.role === 'agent' ? '/api/agent/tickets' : '/api/customer/tickets'
    setTickets(await readJson(await fetch(path)))
  }

  async function openTicket(ticketId) {
    const path = user.role === 'agent' ? `/api/agent/tickets/${ticketId}` : `/api/customer/tickets/${ticketId}`
    setSelectedTicket(await readJson(await fetch(path)))
  }

  useEffect(() => {
    Promise.all([
      fetch('/api/auth/me').then(async (response) => response.ok ? response.json() : null),
      loadCsrfToken(),
    ])
      .then(async ([currentUser]) => {
        setUser(currentUser)
        if (currentUser) {
          window.history.replaceState({}, '', currentUser.role === 'agent' ? '/agent' : '/customer')
          await loadTickets(currentUser)
          if (currentUser.role === 'agent') setAgents(await readJson(await fetch('/api/agent/agents')))
        }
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
      await loadTickets(result)
      if (result.role === 'agent') setAgents(await readJson(await fetch('/api/agent/agents')))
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
      setTickets([])
      setSelectedTicket(null)
      setReply('')
      window.history.replaceState({}, '', '/')
      setPassword('')
    } catch (requestError) {
      setError(requestError.message)
    }
  }

  async function handleCreateTicket(event) {
    event.preventDefault()
    setError('')
    try {
      const created = await readJson(await fetch('/api/customer/tickets', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrfToken },
        body: JSON.stringify({ subject, description, category, priority }),
      }))
      setSubject('')
      setDescription('')
      await loadTickets()
      await openTicket(created.id)
    } catch (requestError) {
      setError(requestError.message)
    }
  }

  async function changeTicket(field, value) {
    setError('')
    try {
      const response = await fetch(`/api/agent/tickets/${selectedTicket.id}/${field}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrfToken },
        body: JSON.stringify(field === 'status' ? { status: value } : { assignee_id: Number(value) }),
      })
      await readJson(response)
      await loadTickets()
      await openTicket(selectedTicket.id)
    } catch (requestError) {
      setError(requestError.message)
    }
  }

  async function sendReply(event) {
    event.preventDefault()
    if (!selectedTicket) return
    setError('')
    if (!reply.trim()) {
      setError('Please enter a message before sending.')
      return
    }
    try {
      const path = user.role === 'agent'
        ? `/api/agent/tickets/${selectedTicket.id}/messages`
        : `/api/customer/tickets/${selectedTicket.id}/messages`
      await readJson(await fetch(path, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrfToken },
        body: JSON.stringify({ message: reply }),
      }))
      setReply('')
      await loadTickets()
      await openTicket(selectedTicket.id)
    } catch (requestError) {
      setError(requestError.message)
    }
  }

  function historyValue(field, value) {
    if (field === 'assignee_id') {
      if (value === null) return 'Unassigned'
      return agents.find((agent) => String(agent.id) === value)?.name || `Agent #${value}`
    }
    return value ?? 'unset'
  }

  if (loading) return <main className="page"><p role="status">Loading...</p></main>

  if (!user) {
    return (
      <main className="page">
        <section className="card login-card">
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
            <p>Customers: avery@example.test or jordan@example.test - CustomerPass123!</p>
            <p>Agents: casey.agent@example.test or morgan.agent@example.test - AgentPass123!</p>
          </aside>
        </section>
      </main>
    )
  }

  const isAgent = user.role === 'agent'
  return (
    <main className="workspace">
      <header className="topbar">
        <div><p className="eyebrow">Support Ticketing</p><h1>{isAgent ? 'Agent workspace' : 'Customer portal'}</h1></div>
        <div className="account"><span>{user.name} ({user.email})</span><button className="secondary" onClick={handleLogout}>Log out</button></div>
      </header>
      {error && error !== 'Please enter a message before sending.' && <p className="error global-error" role="alert">{error}</p>}
      <div className="columns">
        <section className="card ticket-list">
          <div className="section-heading"><h2>{isAgent ? 'All tickets' : 'My tickets'}</h2><span>{tickets.length}</span></div>
          {tickets.length === 0 && <p className="muted">No tickets yet.</p>}
          {tickets.map((ticket) => (
            <button className={`ticket-row ${selectedTicket?.id === ticket.id ? 'selected' : ''}`} key={ticket.id} onClick={() => openTicket(ticket.id)}>
              <strong>#{ticket.id} {ticket.subject}</strong>
              <span>{ticket.status} · {ticket.priority}</span>
              {isAgent && <small>{ticket.customer_name}</small>}
            </button>
          ))}
        </section>
        <div className="main-column">
          {!isAgent && <section className="card">
            <h2>Create a ticket</h2>
            <form onSubmit={handleCreateTicket}>
              <label htmlFor="subject">Subject</label>
              <input id="subject" maxLength="200" required value={subject} onChange={(event) => setSubject(event.target.value)} />
              <label htmlFor="description">Description</label>
              <textarea id="description" maxLength="10000" rows="4" required value={description} onChange={(event) => setDescription(event.target.value)} />
              <div className="form-row">
                <div><label htmlFor="category">Category</label><input id="category" maxLength="100" required value={category} onChange={(event) => setCategory(event.target.value)} /></div>
                <div><label htmlFor="priority">Priority</label><select id="priority" value={priority} onChange={(event) => setPriority(event.target.value)}><option>Low</option><option>Medium</option><option>High</option></select></div>
              </div>
              <button type="submit">Create ticket</button>
            </form>
          </section>}
          <section className="card detail-card">
            <h2>Ticket details</h2>
            {!selectedTicket && <p className="muted">Choose a ticket from the list to view its details.</p>}
            {selectedTicket && <>
              <p className="eyebrow">Ticket #{selectedTicket.id}</p>
              <h3>{selectedTicket.subject}</h3>
              <p className="ticket-description">{selectedTicket.description}</p>
              <dl className="ticket-facts">
                <div><dt>Status</dt><dd>{selectedTicket.status}</dd></div>
                <div><dt>Priority</dt><dd>{selectedTicket.priority}</dd></div>
                <div><dt>Category</dt><dd>{selectedTicket.category}</dd></div>
                {isAgent && <><div><dt>Customer</dt><dd>{selectedTicket.customer_name}</dd></div><div><dt>Assignee</dt><dd>{selectedTicket.assignee_name || 'Unassigned'}</dd></div></>}
                <div><dt>Created</dt><dd>{new Date(selectedTicket.created_at).toLocaleString()}</dd></div>
                <div><dt>Updated</dt><dd>{new Date(selectedTicket.updated_at).toLocaleString()}</dd></div>
              </dl>
              {isAgent && <div className="agent-controls">
                <label htmlFor="assignee">Assign to</label>
                <select id="assignee" value={selectedTicket.assignee_id || ''} onChange={(event) => event.target.value && changeTicket('assignment', event.target.value)}>
                  <option value="">Choose an agent</option>
                  {agents.map((agent) => <option key={agent.id} value={agent.id}>{agent.name}</option>)}
                </select>
                <label htmlFor="ticket-status">Update status</label>
                <select id="ticket-status" value={selectedTicket.status} onChange={(event) => changeTicket('status', event.target.value)}>
                  <option>Open</option><option>In Progress</option><option>Resolved</option><option>Closed</option>
                </select>
              </div>}
              <section className="ticket-section">
                <h3>Conversation</h3>
                {selectedTicket.messages.length === 0 && <p className="muted">No replies yet.</p>}
                <div className="message-list">
                  {selectedTicket.messages.map((message) => <article className="message-item" key={message.id}>
                    <div className="message-heading"><strong>{message.sender_name}</strong><time>{new Date(message.created_at).toLocaleString()}</time></div>
                    <p>{message.message}</p>
                  </article>)}
                </div>
                <form onSubmit={sendReply}>
                  <label htmlFor="reply">Public reply</label>
                  <textarea id="reply" rows="3" maxLength="10000" required value={reply} onChange={(event) => setReply(event.target.value)} />
                  {error === 'Please enter a message before sending.' && <p className="error" role="alert">{error}</p>}
                  <button type="submit">Send reply</button>
                </form>
              </section>
              <section className="ticket-section">
                <h3>History</h3>
                {selectedTicket.history.length === 0 && <p className="muted">No changes recorded.</p>}
                <ol className="history-list">
                  {selectedTicket.history.map((entry) => <li key={entry.id}>
                    <strong>{entry.changed_by_name}</strong> changed {entry.field.replace('_id', '')}
                    {' '}from {historyValue(entry.field, entry.old_value)} to {historyValue(entry.field, entry.new_value)}
                    <time>{new Date(entry.created_at).toLocaleString()}</time>
                  </li>)}
                </ol>
              </section>
            </>}
          </section>
        </div>
      </div>
    </main>
  )
}

export default App
