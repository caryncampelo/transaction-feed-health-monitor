import React, { useState } from 'react'

// Display order and labels for each validation check.
const CHECKS = [
  ['file_encoding', 'File encoding'],
  ['file_empty', 'Empty file'],
  ['csv_format', 'CSV format'],
  ['no_data_rows', 'No data rows'],
  ['missing_column', 'Missing columns'],
  ['malformed_row', 'Malformed rows'],
  ['blank_required_field', 'Blank required values'],
  ['invalid_date', 'Invalid dates'],
  ['invalid_amount', 'Invalid amounts'],
  ['invalid_settlement', 'Invalid settlement values'],
  ['duplicate_transaction_id', 'Duplicate transaction IDs'],
  ['errors_truncated', 'Additional errors not shown'],
]
const LABELS = Object.fromEntries(CHECKS)
const ORDER = Object.fromEntries(CHECKS.map(([key], i) => [key, i]))

const PREVIEW_COUNT = 5

function groupByCheck(errors) {
  const groups = {}
  for (const err of errors) {
    if (!groups[err.check]) groups[err.check] = []
    groups[err.check].push(err)
  }
  return Object.entries(groups).sort(
    ([a], [b]) => (ORDER[a] ?? 99) - (ORDER[b] ?? 99)
  )
}

function ErrorGroup({ check, errors }) {
  const [expanded, setExpanded] = useState(false)
  const visible = expanded ? errors : errors.slice(0, PREVIEW_COUNT)
  const hidden = errors.length - visible.length

  return (
    <div>
      <p className="text-xs font-semibold text-red-800">
        {LABELS[check] || check}{' '}
        <span className="font-normal text-red-600">({errors.length})</span>
      </p>
      {/* Messages already name the row ("Row 3: ..."), so no extra row prefix here. */}
      <ul className="mt-0.5 ml-4 list-disc space-y-0.5">
        {visible.map((err, i) => (
          <li key={i} className="text-xs text-red-700">{err.message}</li>
        ))}
      </ul>
      {errors.length > PREVIEW_COUNT && (
        <button
          onClick={() => setExpanded(!expanded)}
          className="ml-4 mt-0.5 text-xs text-red-600 underline"
        >
          {expanded ? 'Show fewer' : `Show ${hidden} more`}
        </button>
      )}
    </div>
  )
}

export default function ValidationErrorPanel({ errors, title }) {
  if (!errors || errors.length === 0) return null

  return (
    <div className="mt-2 rounded-md bg-red-50 border border-red-200 p-3 space-y-2">
      <p className="text-xs font-semibold text-red-700">
        {title || 'Validation errors'}{' '}
        <span className="font-normal">
          ({errors.length} error{errors.length === 1 ? '' : 's'})
        </span>
      </p>
      {groupByCheck(errors).map(([check, group]) => (
        <ErrorGroup key={check} check={check} errors={group} />
      ))}
    </div>
  )
}
