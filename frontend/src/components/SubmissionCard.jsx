import React, { useState } from 'react'
import StateBadge from './StateBadge'
import ValidationErrorPanel from './ValidationErrorPanel'
import NotificationLog from './NotificationLog'
import ReplacementUpload from './ReplacementUpload'
import AdvanceTimeControls from './AdvanceTimeControls'
import EarlierUploads from './EarlierUploads'
import { ATTEMPT_LABELS, ATTEMPT_TYPE_LABELS, STATE_LABELS, TRIGGER_LABELS, fmt, fmtDate } from '../labels'

// States that still need someone to act. A REJECTED submission that has not been
// corrected is included: the institution must send a new file.
export const ATTENTION_STATES = new Set([
  'ESCALATED',
  'AWAITING_REPLACEMENT',
  'HELD_AWAITING_CUSTOMER',
  'REJECTED',
])

/**
 * One plain-language line per submission: what is happening, why, and what happens next.
 * tone: 'urgent' | 'attention' | 'neutral'
 */
function nextStep(s, hasEarlierRejection) {
  const gaps = s.coverage_gaps?.length ? s.coverage_gaps.join(' and ') : null
  const missing = gaps ? `missing ${gaps} transactions` : 'incomplete coverage'

  switch (s.current_state) {
    case 'HELD_AWAITING_CUSTOMER':
      return {
        tone: 'attention',
        title: 'Waiting for the customer',
        body: s.resend_requested
          ? `The file is ${missing}. A resend was already requested, so it will not be released automatically. It escalates internally at ${fmt(s.four_hour_deadline)} if unresolved.`
          : `The file is ${missing}. If the customer does not respond by ${fmt(s.two_hour_deadline)}, it is released with a warning.`,
      }
    case 'AWAITING_REPLACEMENT':
      return {
        tone: 'attention',
        title: 'Waiting for a replacement file',
        body: `The customer requested a resend. If it is still unresolved at ${fmt(s.four_hour_deadline)}, it escalates internally. It is not released automatically.`,
      }
    case 'ESCALATED':
      return {
        tone: 'urgent',
        title: 'Escalated: needs manual resolution',
        body: 'A resend was requested and was still unresolved at the escalation deadline. The file has not been released.',
      }
    case 'REJECTED':
      return {
        tone: 'urgent',
        title: 'Rejected: waiting for a corrected file',
        body: 'The file failed validation and was not processed. Upload a corrected file for this feed date using the form above.',
      }
    case 'VALID':
      return {
        tone: 'neutral',
        title: 'Ready for downstream processing',
        body: hasEarlierRejection
          ? 'This corrected upload replaced an earlier rejected file.'
          : 'The file passed validation with full coverage.',
      }
    case 'RELEASED_CONFIRMED':
      return {
        tone: 'neutral',
        title: 'Released at the customer\'s request',
        body: `The customer confirmed we should proceed with the available data (${missing}).`,
      }
    case 'RELEASED_TIMEOUT':
      return {
        tone: 'neutral',
        title: 'Released with a warning',
        body: `No customer response by the deadline. Released with limited coverage (${missing}); the customer was sent a follow-up.`,
      }
    default:
      return { tone: 'neutral', title: STATE_LABELS[s.current_state] || s.current_state, body: '' }
  }
}

const TONE_STYLES = {
  urgent: 'bg-red-50 border-red-200 text-red-900',
  attention: 'bg-yellow-50 border-yellow-200 text-yellow-900',
  neutral: 'bg-gray-50 border-gray-200 text-gray-700',
}

function TransitionHistory({ transitions }) {
  if (!transitions || transitions.length === 0) return null
  return (
    <div className="mt-3">
      <p className="text-xs font-semibold text-gray-500 uppercase tracking-wide mb-1">State History</p>
      <ol className="border-l-2 border-gray-200 pl-3 space-y-1">
        {transitions.map((t, i) => {
          const from = STATE_LABELS[t.from_state] || t.from_state
          const to = STATE_LABELS[t.to_state] || t.to_state
          return (
            <li key={i} className="text-xs text-gray-600">
              <span className="font-mono text-gray-400 mr-2">{fmt(t.transitioned_at)}</span>
              <span className="font-medium">
                {t.from_state === t.to_state ? `Remains ${to}` : `${from} → ${to}`}
              </span>
              <span className="ml-1 text-gray-500">· {TRIGGER_LABELS[t.trigger] || t.trigger}</span>
            </li>
          )
        })}
      </ol>
    </div>
  )
}

export default function SubmissionCard({ submission, earlier = [], onUpdate, highlighted }) {
  const [showDetail, setShowDetail] = useState(false)

  const needsAttention = ATTENTION_STATES.has(submission.current_state)
  const step = nextStep(submission, earlier.length > 0)

  const attempts = submission.file_attempts || []
  const lastAttempt = attempts[attempts.length - 1]
  const lastRejectedAttempt = [...attempts].reverse().find(a => a.validation_status === 'REJECTED')

  // Errors shown on the collapsed card. When the detail panel is open the same
  // errors are listed per attempt, so the summary is hidden to avoid repeating them.
  const initialFileRejected = submission.current_state === 'REJECTED'
  const replacementRejected =
    submission.current_state === 'AWAITING_REPLACEMENT' &&
    lastAttempt?.validation_status === 'REJECTED'

  return (
    <div
      id={`submission-${submission.id}`}
      data-testid="submission-card"
      data-state={submission.current_state}
      className={`bg-white rounded-lg border shadow-sm p-4 ${needsAttention ? 'border-yellow-300' : 'border-gray-200'} ${highlighted ? 'ring-2 ring-blue-400' : ''}`}
    >
      {/* Header: which feed, which state */}
      <div className="flex items-start justify-between gap-3">
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-x-2 gap-y-0.5 flex-wrap">
            <span className="font-semibold text-gray-900 text-sm">{submission.institution_name}</span>
            <span className="text-gray-300 text-xs hidden sm:inline">•</span>
            <span className="text-gray-700 text-xs">
              <span className="text-gray-400">Feed date:</span>{' '}
              <span className="font-medium">{fmtDate(submission.submission_date)}</span>
            </span>
            <span className="text-gray-300 text-xs hidden sm:inline">•</span>
            <span className="text-gray-500 text-xs">
              <span className="text-gray-400">Received:</span> {fmt(submission.original_submitted_at)}
            </span>
          </div>
          <div className="mt-1.5 flex items-center gap-2 flex-wrap">
            <StateBadge state={submission.current_state} />
            {earlier.length > 0 && (
              <span className="text-xs font-medium text-gray-600 bg-gray-100 px-2 py-0.5 rounded-full border border-gray-200">
                Corrected upload
              </span>
            )}
          </div>
        </div>
        <button
          onClick={() => setShowDetail(!showDetail)}
          className="text-xs text-blue-600 underline whitespace-nowrap"
        >
          {showDetail ? 'Hide detail' : 'View detail'}
        </button>
      </div>

      {/* What is happening, why, and what happens next */}
      <div className={`mt-3 rounded border px-3 py-2 text-xs ${TONE_STYLES[step.tone]}`} data-testid="next-step">
        <p className="font-semibold">{step.title}</p>
        {step.body && <p className="mt-0.5">{step.body}</p>}
      </div>

      {/* Validation errors: collapsed view only */}
      {!showDetail && initialFileRejected && lastRejectedAttempt && (
        <ValidationErrorPanel errors={lastRejectedAttempt.validation_errors} />
      )}
      {!showDetail && replacementRejected && (
        <ValidationErrorPanel
          errors={lastAttempt.validation_errors}
          title={`Replacement upload (attempt ${lastAttempt.attempt_number}) rejected: ${lastAttempt.file_name}`}
        />
      )}

      {/* Demo time controls: only while a deadline is still active */}
      {(submission.current_state === 'HELD_AWAITING_CUSTOMER' ||
        submission.current_state === 'AWAITING_REPLACEMENT') && (
        <AdvanceTimeControls submission={submission} onUpdate={onUpdate} />
      )}

      {/* Replacement upload: inline while a replacement is awaited */}
      {submission.current_state === 'AWAITING_REPLACEMENT' && (
        <ReplacementUpload submissionId={submission.id} onReplaced={onUpdate} />
      )}

      {/* Detail panel */}
      {showDetail && (
        <div className="mt-3 pt-3 border-t border-gray-100 space-y-2">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-xs text-gray-600">
            <div>
              <span className="font-medium text-gray-500">Received:</span>{' '}
              {fmt(submission.original_submitted_at)}
            </div>
            <div>
              <span className="font-medium text-gray-500">Simulated now:</span>{' '}
              {fmt(submission.simulated_now)}
            </div>
            <div>
              <span className="font-medium text-gray-500">Response deadline (2h):</span>{' '}
              {fmt(submission.two_hour_deadline)}
            </div>
            <div>
              <span className="font-medium text-gray-500">Escalation deadline (4h):</span>{' '}
              {fmt(submission.four_hour_deadline)}
            </div>
            <div>
              <span className="font-medium text-gray-500">Coverage expected:</span>{' '}
              {submission.coverage_expectation?.join(', ')}
            </div>
            <div>
              <span className="font-medium text-gray-500">Resend requested:</span>{' '}
              {submission.resend_requested ? 'Yes' : 'No'}
            </div>
          </div>

          {attempts.length > 0 && (
            <div className="mt-2">
              <p className="text-xs font-semibold text-gray-500 uppercase tracking-wide mb-1">
                File Attempts ({attempts.length})
              </p>
              {attempts.map((attempt) => (
                <div key={attempt.id} className="text-xs bg-gray-50 rounded p-2 mb-1" data-testid="file-attempt">
                  <div className="flex items-center gap-x-2 gap-y-0.5 flex-wrap">
                    <span className="font-semibold text-gray-800" data-testid="attempt-type">
                      {ATTEMPT_TYPE_LABELS[attempt.attempt_type] || 'File'}
                    </span>
                    <span className="font-mono text-gray-400">(attempt {attempt.attempt_number})</span>
                    <span className="font-medium break-all">{attempt.file_name}</span>
                    <span className={`px-1.5 py-0.5 rounded text-xs font-medium ${
                      attempt.validation_status === 'VALID' ? 'bg-green-100 text-green-700' :
                      attempt.validation_status === 'REJECTED' ? 'bg-red-100 text-red-700' :
                      'bg-yellow-100 text-yellow-700'
                    }`}>
                      {ATTEMPT_LABELS[attempt.validation_status] || attempt.validation_status}
                    </span>
                    <span className="text-gray-400">{fmt(attempt.received_at)}</span>
                  </div>
                  {attempt.coverage_gaps && (
                    <div className="mt-0.5 text-yellow-700">
                      Missing: {attempt.coverage_gaps.join(', ')}
                    </div>
                  )}
                  <ValidationErrorPanel errors={attempt.validation_errors} />
                </div>
              ))}
            </div>
          )}

          <TransitionHistory transitions={submission.state_transitions} />
          <NotificationLog notifications={submission.notifications} />
        </div>
      )}

      <EarlierUploads earlier={earlier} />
    </div>
  )
}
