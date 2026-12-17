import React, { useState } from 'react'
import ValidationErrorPanel from './ValidationErrorPanel'
import { fmt } from '../labels'

/**
 * Rejected initial uploads for the same feed date that a later upload replaced.
 * Kept for audit; collapsed by default so the current submission stays the focus.
 */
export default function EarlierUploads({ earlier }) {
  const [open, setOpen] = useState(false)
  if (!earlier || earlier.length === 0) return null

  return (
    <div className="mt-3 pt-3 border-t border-gray-100" data-testid="earlier-uploads">
      <button
        onClick={() => setOpen(!open)}
        className="text-xs text-gray-600 underline"
      >
        {open ? 'Hide' : 'Show'} earlier rejected upload{earlier.length > 1 ? 's' : ''} for this feed date ({earlier.length})
      </button>

      {open && (
        <div className="mt-2 space-y-2">
          {earlier.map((s) => {
            const attempt = s.file_attempts?.[0]
            return (
              <div key={s.id} className="rounded border border-gray-200 bg-gray-50 p-2 text-xs">
                <p className="text-gray-700">
                  <span className="font-medium">{attempt?.file_name || 'File'}</span>{' '}
                  <span className="text-gray-500">received {fmt(s.original_submitted_at)}</span>
                </p>
                <p className="text-gray-500">Rejected, then replaced by the current upload above.</p>
                <ValidationErrorPanel errors={attempt?.validation_errors} />
              </div>
            )
          })}
        </div>
      )}
    </div>
  )
}
