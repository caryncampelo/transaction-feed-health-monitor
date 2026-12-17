import React, { useState, useEffect, useCallback, useMemo } from 'react'
import FileUpload from './components/FileUpload'
import SubmissionCard, { ATTENTION_STATES } from './components/SubmissionCard'
import CustomerResponsePage from './CustomerResponsePage'
import { listSubmissions } from './api'

// Lightweight client-side routing: check if we're on /respond/:id
function getNotificationId() {
  const match = window.location.pathname.match(/^\/respond\/([^/]+)$/)
  return match ? match[1] : null
}

export default function App() {
  const notificationId = getNotificationId()

  // If we're on a customer response URL, render the customer page
  if (notificationId) {
    return <CustomerResponsePage notificationId={notificationId} />
  }

  return <InternalDashboard />
}

// Most urgent first. REJECTED here means "rejected and not yet corrected".
const URGENCY = {
  ESCALATED: 0,
  AWAITING_REPLACEMENT: 1,
  HELD_AWAITING_CUSTOMER: 2,
  REJECTED: 3,
}

const byNewest = (a, b) =>
  new Date(b.original_submitted_at) - new Date(a.original_submitted_at)

/**
 * One entry per feed. A REJECTED upload that a later upload for the same
 * institution and feed date replaced is folded under that upload, so exactly one
 * card is "current". If every upload for a feed date was rejected, the newest one
 * is current and the older rejections sit under it.
 */
function groupSubmissions(submissions) {
  const feeds = new Map()
  for (const s of submissions) {
    const key = `${s.institution_id}|${s.submission_date}`
    if (!feeds.has(key)) feeds.set(key, [])
    feeds.get(key).push(s)
  }

  const groups = []
  for (const list of feeds.values()) {
    const live = list.filter(s => s.current_state !== 'REJECTED').sort(byNewest)
    const rejected = list.filter(s => s.current_state === 'REJECTED').sort(byNewest)

    if (live.length === 0) {
      groups.push({ current: rejected[0], earlier: rejected.slice(1) })
      continue
    }
    // Normally there is one live submission; attach rejections to the newest.
    live.forEach((s, i) => groups.push({ current: s, earlier: i === 0 ? rejected : [] }))
  }
  return groups
}

function InternalDashboard() {
  const [submissions, setSubmissions] = useState([])
  const [loading, setLoading] = useState(true)
  const [fetchError, setFetchError] = useState(null)
  const [highlightedId, setHighlightedId] = useState(null)

  const fetchSubmissions = useCallback(async () => {
    try {
      setSubmissions(await listSubmissions())
      setFetchError(null)
    } catch (err) {
      setFetchError('Could not load submissions. Is the backend running?')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    fetchSubmissions()
    const interval = setInterval(fetchSubmissions, 10000)
    return () => clearInterval(interval)
  }, [fetchSubmissions])

  function handleViewExisting(id) {
    setHighlightedId(id)
    const el = document.getElementById(`submission-${id}`)
    if (el) el.scrollIntoView({ behavior: 'smooth', block: 'center' })
    setTimeout(() => setHighlightedId(null), 4000)
  }

  const { attention, resolved } = useMemo(() => {
    const groups = groupSubmissions(submissions)
    const needs = groups
      .filter(g => ATTENTION_STATES.has(g.current.current_state))
      .sort((a, b) =>
        URGENCY[a.current.current_state] - URGENCY[b.current.current_state] ||
        byNewest(a.current, b.current))
    const done = groups
      .filter(g => !ATTENTION_STATES.has(g.current.current_state))
      .sort((a, b) => byNewest(a.current, b.current))
    return { attention: needs, resolved: done }
  }, [submissions])

  const renderCard = ({ current, earlier }) => (
    <SubmissionCard
      key={current.id}
      submission={current}
      earlier={earlier}
      onUpdate={fetchSubmissions}
      highlighted={highlightedId === current.id}
    />
  )

  const hasAny = attention.length + resolved.length > 0

  return (
    <div className="min-h-screen bg-gray-50">
      <header className="bg-white border-b border-gray-200 shadow-sm">
        <div className="max-w-4xl mx-auto px-4 py-4 flex items-center justify-between gap-3">
          <div className="min-w-0">
            <h1 className="text-lg font-semibold text-gray-900">
              Transaction Feed Health Monitor
            </h1>
            <p className="text-xs text-gray-500 mt-0.5">Internal dashboard</p>
          </div>
          <div className="flex items-center gap-3 flex-shrink-0">
            {attention.length > 0 ? (
              <span
                data-testid="attention-indicator"
                className="text-xs font-medium bg-yellow-100 text-yellow-800 px-2 py-0.5 rounded-full border border-yellow-300"
              >
                {attention.length} requiring attention
              </span>
            ) : (
              hasAny && (
                <span data-testid="attention-indicator" className="text-xs text-gray-500">
                  Nothing needs attention
                </span>
              )
            )}
            <button onClick={fetchSubmissions} className="text-xs text-blue-600 underline">
              Refresh
            </button>
          </div>
        </div>
        <div className="bg-amber-50 border-t border-amber-200" data-testid="demo-banner">
          <p className="max-w-4xl mx-auto px-4 py-1.5 text-xs text-amber-900">
            <span className="font-semibold">MVP demo.</span> Synthetic data only. Time is simulated.
            Customer links need no login: a demo-only simplification, not a production authorization model.
          </p>
        </div>
      </header>

      <main className="max-w-4xl mx-auto px-4 py-6 space-y-6">
        <FileUpload
          onSubmissionCreated={fetchSubmissions}
          onViewExisting={handleViewExisting}
        />

        {loading && <p className="text-sm text-gray-500">Loading…</p>}

        {fetchError && (
          <div className="bg-red-50 border border-red-200 rounded p-3 text-sm text-red-700">
            {fetchError}
          </div>
        )}

        {!loading && !fetchError && !hasAny && (
          <div className="bg-white border border-gray-200 rounded-lg p-8 text-center" data-testid="empty-state">
            <p className="text-gray-600 text-sm font-medium">No feeds received yet.</p>
            <p className="text-gray-400 text-xs mt-1">
              Upload a CSV file above. Files that need action will appear here first.
            </p>
          </div>
        )}

        {attention.length > 0 && (
          <section data-testid="attention-section">
            <h2 className="text-sm font-semibold text-gray-700 uppercase tracking-wide mb-3">
              Needs attention
            </h2>
            <div className="space-y-3">{attention.map(renderCard)}</div>
          </section>
        )}

        {resolved.length > 0 && (
          <section data-testid="resolved-section">
            <h2 className="text-sm font-semibold text-gray-500 uppercase tracking-wide mb-3">
              Resolved
            </h2>
            <div className="space-y-3">{resolved.map(renderCard)}</div>
          </section>
        )}
      </main>
    </div>
  )
}
