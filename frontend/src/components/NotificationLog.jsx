import React, { useState } from 'react'
import { fmt } from '../labels'

const TYPE_LABELS = {
  CUSTOMER_COVERAGE_GAP: 'Customer — Coverage Gap',
  CUSTOMER_TIMEOUT_RELEASE: 'Customer — Timeout Release',
  INTERNAL_ESCALATION: 'Internal Escalation',
}

const TYPE_STYLES = {
  CUSTOMER_COVERAGE_GAP: 'bg-yellow-50 border-yellow-200',
  CUSTOMER_TIMEOUT_RELEASE: 'bg-orange-50 border-orange-200',
  INTERNAL_ESCALATION: 'bg-red-50 border-red-200',
}

export default function NotificationLog({ notifications }) {
  const [copied, setCopied] = useState(null)

  if (!notifications || notifications.length === 0) return null

  function copyLink(id) {
    const url = `${window.location.origin}/respond/${id}`
    navigator.clipboard.writeText(url).then(() => {
      setCopied(id)
      setTimeout(() => setCopied(null), 2000)
    })
  }

  return (
    <div className="mt-3 pt-3 border-t border-gray-100">
      <p className="text-xs font-semibold text-gray-500 uppercase tracking-wide mb-2">
        Simulated Notifications ({notifications.length})
      </p>
      <div className="space-y-1.5">
        {notifications.map((n) => (
          <div
            key={n.id}
            className={`rounded border px-3 py-2 flex items-center justify-between gap-2 ${TYPE_STYLES[n.notification_type] || 'bg-gray-50 border-gray-200'}`}
          >
            <div className="flex-1 min-w-0">
              <span className="text-xs font-medium text-gray-700">
                {TYPE_LABELS[n.notification_type] || n.notification_type}
              </span>
              <span className="ml-2 text-xs text-gray-400">{fmt(n.created_at)}</span>
              {n.notification_type === 'CUSTOMER_COVERAGE_GAP' && !n.is_active && (
                <span className="ml-2 text-xs text-gray-400 italic">inactive</span>
              )}
              {n.message && (
                <p className="mt-1 text-xs text-gray-600">{n.message}</p>
              )}
            </div>
            {n.notification_type === 'CUSTOMER_COVERAGE_GAP' && (
              <button
                onClick={() => copyLink(n.id)}
                className="text-xs text-blue-600 underline whitespace-nowrap flex-shrink-0"
              >
                {copied === n.id ? '✓ Copied' : 'Copy customer link'}
              </button>
            )}
          </div>
        ))}
      </div>
    </div>
  )
}
