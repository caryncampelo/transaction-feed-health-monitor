import React, { useState } from 'react'
import { advanceTime } from '../api'
import { fmt } from '../labels'

const INCREMENTS = [
  { label: '+30 min', minutes: 30 },
  { label: '+1 hr', minutes: 60 },
  { label: '+2 hr', minutes: 120 },
  { label: '+4 hr', minutes: 240 },
]

function formatDuration(ms) {
  const totalMin = Math.max(0, Math.round(ms / 60000))
  const h = Math.floor(totalMin / 60)
  const m = totalMin % 60
  if (h === 0) return `${m}m`
  if (m === 0) return `${h}h`
  return `${h}h ${m}m`
}

/**
 * The deadline that currently governs this submission.
 * Once a resend has been requested only the four-hour escalation applies;
 * before that, only the two-hour response window applies.
 */
function activeDeadline(submission) {
  if (submission.resend_requested) {
    return {
      label: 'Escalation deadline (4h)',
      iso: submission.four_hour_deadline,
    }
  }
  return {
    label: 'Customer response deadline (2h)',
    iso: submission.two_hour_deadline,
  }
}

export default function AdvanceTimeControls({ submission, onUpdate }) {
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)

  const deadline = activeDeadline(submission)
  const remainingMs =
    new Date(deadline.iso + 'Z').getTime() - new Date(submission.simulated_now + 'Z').getTime()

  async function handleAdvance(minutes) {
    setLoading(true)
    setError(null)
    try {
      const updated = await advanceTime(submission.id, minutes)
      onUpdate(updated)
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="mt-3 rounded-md border border-indigo-200 bg-indigo-50 p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="text-xs text-indigo-900 space-y-0.5">
          <p>
            <span className="font-semibold">Simulated clock:</span> {fmt(submission.simulated_now)}
          </p>
          <p>
            <span className="font-semibold">{deadline.label}:</span> {fmt(deadline.iso)}{' '}
            <span className="text-indigo-700">
              ({remainingMs > 0 ? `${formatDuration(remainingMs)} remaining` : 'reached'})
            </span>
          </p>
        </div>
        <div className="flex items-center gap-1.5">
          <span className="text-xs text-indigo-800 font-medium mr-1">Demo: advance time</span>
          {INCREMENTS.map(({ label, minutes }) => (
            <button
              key={minutes}
              onClick={() => handleAdvance(minutes)}
              disabled={loading}
              className="px-2 py-1 text-xs font-medium rounded border border-indigo-300 bg-white text-indigo-800 hover:bg-indigo-100 disabled:opacity-50 disabled:cursor-not-allowed"
            >
              {label}
            </button>
          ))}
        </div>
      </div>
      {error && <p className="mt-2 text-xs text-red-600">{error}</p>}
    </div>
  )
}
