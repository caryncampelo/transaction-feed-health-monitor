import React, { useState, useEffect } from 'react'
import { getNotification, submitCustomerAction } from './api'
import { fmtDate } from './labels'

function fmt(iso) {
  if (!iso) return '—'
  return new Date(iso + 'Z').toLocaleString()
}

const STATE_MESSAGES = {
  RELEASED_CONFIRMED: {
    heading: 'Coverage confirmed',
    body: 'You confirmed that we should proceed with the available transaction data. Your file has been released for downstream processing.',
  },
  RELEASED_TIMEOUT: {
    heading: 'File released — no response received',
    body: 'No response was received within the two-hour window. The file has been sent for downstream processing with limited coverage. If this was an error, please include the missing transaction type in your next daily upload.',
  },
  HELD_AWAITING_CUSTOMER: {
    heading: 'This link is no longer current',
    body: 'A newer notification was sent for this file because a replacement still had a coverage gap. Please use the link in the most recent notification you received.',
  },
  AWAITING_REPLACEMENT: {
    heading: 'Resend requested',
    body: 'A corrected file has been requested. Please submit the replacement file through your normal channel. No further action is available via this link.',
  },
  VALID: {
    heading: 'File processed',
    body: 'A valid replacement file was received and the submission has been fully processed.',
  },
  ESCALATED: {
    heading: 'Submission escalated',
    body: 'This submission has been escalated to our internal team for review. We will follow up if additional information or a corrected file is needed.',
  },
  REJECTED: {
    heading: 'File rejected',
    body: 'The submitted file contained structural errors and was rejected. Please contact your implementation specialist for assistance.',
  },
}

function ReadOnlyStatus({ state, submission }) {
  const msg = STATE_MESSAGES[state] || {
    heading: `Status: ${state}`,
    body: 'No further action is available via this link.',
  }

  const isTimeout = state === 'RELEASED_TIMEOUT'

  return (
    <div className={`rounded-lg border p-6 ${isTimeout ? 'bg-orange-50 border-orange-200' : 'bg-gray-50 border-gray-200'}`}>
      <div className="flex items-start gap-3">
        <div className="text-2xl">{isTimeout ? '⚠️' : state === 'RELEASED_CONFIRMED' ? '✅' : state === 'ESCALATED' ? '🔴' : 'ℹ️'}</div>
        <div>
          <h2 className="text-base font-semibold text-gray-900">{msg.heading}</h2>
          <p className="mt-1 text-sm text-gray-600">{msg.body}</p>
          {submission && (
            <p className="mt-2 text-xs text-gray-400">
              Submission: {submission.institution_name} · Feed date: {fmtDate(submission.submission_date)}
            </p>
          )}
        </div>
      </div>
    </div>
  )
}

export default function CustomerResponsePage({ notificationId }) {
  const [pageData, setPageData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [submitting, setSubmitting] = useState(false)
  const [actionError, setActionError] = useState(null)

  useEffect(() => {
    if (!notificationId) return
    setLoading(true)
    getNotification(notificationId)
      .then(data => { setPageData(data); setLoading(false) })
      .catch(err => { setError(err.message); setLoading(false) })
  }, [notificationId])

  async function handleAction(action) {
    setSubmitting(true)
    setActionError(null)
    try {
      const updated = await submitCustomerAction(notificationId, action)
      setPageData(updated)
    } catch (err) {
      setActionError(err.message)
    } finally {
      setSubmitting(false)
    }
  }

  if (loading) {
    return (
      <div className="min-h-screen bg-gray-50 flex items-center justify-center">
        <p className="text-gray-500 text-sm">Loading…</p>
      </div>
    )
  }

  if (error) {
    return (
      <div className="min-h-screen bg-gray-50 flex items-center justify-center p-4">
        <div className="bg-red-50 border border-red-200 rounded-lg p-6 max-w-md w-full text-center">
          <p className="text-sm font-semibold text-red-700">Link not found</p>
          <p className="mt-1 text-xs text-red-600">{error}</p>
        </div>
      </div>
    )
  }

  if (!pageData) return null

  const { is_active, submission } = pageData
  const state = submission?.current_state

  // Determine render mode per REQ-NOTIF-09/10/11
  const isActionable = is_active && state === 'HELD_AWAITING_CUSTOMER'
  const showReadOnly = !isActionable

  return (
    <div className="min-h-screen bg-gray-50">
      <header className="bg-white border-b border-gray-200 shadow-sm">
        <div className="max-w-2xl mx-auto px-4 py-4">
          <h1 className="text-base font-semibold text-gray-900">Transaction Feed Notification</h1>
          <p className="text-xs text-gray-500 mt-0.5">{submission?.institution_name}</p>
        </div>
      </header>

      <main className="max-w-2xl mx-auto px-4 py-8 space-y-6">
        {/* Demo-only disclaimer — REQ-NOTIF-08 */}
        <div className="bg-amber-50 border border-amber-200 rounded p-3 text-xs text-amber-800">
          <span className="font-semibold">Demo notice:</span> This link is for demonstration
          purposes only and does not represent a production-ready authorization model.
          Possession of this link does not constitute secure authentication.
        </div>

        {showReadOnly ? (
          <ReadOnlyStatus state={state} submission={submission} />
        ) : (
          /* Active notification — REQ-NOTIF-02 */
          <div className="bg-white rounded-lg border border-gray-200 shadow-sm p-6 space-y-5">
            <div>
              <h2 className="text-base font-semibold text-gray-900">Coverage gap detected</h2>
              <p className="mt-1 text-sm text-gray-600">
                Your daily transaction file for{' '}
                <span className="font-medium">{submission.institution_name}</span> is missing
                expected transaction data.
              </p>
            </div>

            <div className="grid grid-cols-2 gap-3 text-sm">
              <div>
                <p className="text-xs text-gray-500 font-medium">Feed date</p>
                <p className="text-gray-900">{fmtDate(submission.submission_date)}</p>
              </div>
              <div>
                <p className="text-xs text-gray-500 font-medium">Response deadline</p>
                <p className="text-gray-900">{fmt(submission.two_hour_deadline)}</p>
              </div>
              <div className="col-span-2">
                <p className="text-xs text-gray-500 font-medium">Missing transaction types</p>
                <p className="text-gray-900 font-semibold">
                  {submission.coverage_gaps?.join(', ') || '—'}
                </p>
              </div>
            </div>

            <div className="border-t border-gray-100 pt-4">
              <p className="text-sm font-medium text-gray-700 mb-3">How would you like to proceed?</p>
              <div className="flex flex-col sm:flex-row gap-3">
                <button
                  onClick={() => handleAction('confirm')}
                  disabled={submitting}
                  className="flex-1 px-4 py-3 bg-blue-600 text-white text-sm font-medium rounded-lg hover:bg-blue-700 disabled:opacity-50 disabled:cursor-not-allowed text-center"
                >
                  Confirm limited coverage
                  <span className="block text-xs font-normal opacity-80 mt-0.5">
                    Release this file for processing as-is
                  </span>
                </button>
                <button
                  onClick={() => handleAction('resend')}
                  disabled={submitting}
                  className="flex-1 px-4 py-3 bg-white text-gray-700 text-sm font-medium rounded-lg border border-gray-300 hover:bg-gray-50 disabled:opacity-50 disabled:cursor-not-allowed text-center"
                >
                  Request a resend
                  <span className="block text-xs font-normal text-gray-500 mt-0.5">
                    I'll submit a corrected file
                  </span>
                </button>
              </div>
              {actionError && (
                <p className="mt-2 text-xs text-red-600">{actionError}</p>
              )}
            </div>
          </div>
        )}
      </main>
    </div>
  )
}
