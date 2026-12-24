import { useEffect, useState } from 'react'
import './style.css'

function App() {
  const [health, setHealth] = useState('Checking backend…')
  useEffect(() => {
    fetch('/api/health')
      .then((response) => {
        if (!response.ok) throw new Error('Backend returned an error')
        return response.json()
      })
      .then((data) => setHealth(`Backend status: ${data.status}`))
      .catch(() => setHealth('Backend unavailable. Start FastAPI on port 8000.'))
  }, [])

  return (
    <main className="min-h-screen bg-slate-100 p-8 text-slate-900">
      <section className="mx-auto max-w-xl rounded-xl bg-white p-8 shadow-sm">
        <h1 className="text-2xl font-semibold">Support Ticketing</h1>
        <p className="mt-3 text-slate-600">Frontend and backend connectivity check</p>
        <p className="mt-6 rounded-lg bg-slate-50 p-4" role="status">{health}</p>
      </section>
    </main>
  )
}

export default App
