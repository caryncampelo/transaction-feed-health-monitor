import React from 'react'
import { STATE_LABELS } from '../labels'

const STATE_STYLES = {
  PENDING:                 'bg-gray-100 text-gray-700',
  VALID:                   'bg-green-100 text-green-800',
  REJECTED:                'bg-red-100 text-red-800',
  HELD_AWAITING_CUSTOMER:  'bg-yellow-100 text-yellow-800',
  RELEASED_CONFIRMED:      'bg-blue-100 text-blue-800',
  RELEASED_TIMEOUT:        'bg-orange-100 text-orange-800',
  AWAITING_REPLACEMENT:    'bg-purple-100 text-purple-800',
  ESCALATED:               'bg-red-200 text-red-900',
}

export default function StateBadge({ state }) {
  const style = STATE_STYLES[state] || 'bg-gray-100 text-gray-700'
  const label = STATE_LABELS[state] || state
  return (
    <span className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium ${style}`}>
      {label}
    </span>
  )
}
