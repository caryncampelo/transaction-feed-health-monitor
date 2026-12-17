// Display labels shared across the internal dashboard.

export const STATE_LABELS = {
  PENDING: 'Pending',
  VALID: 'Valid',
  REJECTED: 'Rejected',
  HELD_AWAITING_CUSTOMER: 'Held — Awaiting Customer',
  RELEASED_CONFIRMED: 'Released — Confirmed',
  RELEASED_TIMEOUT: 'Released — Timeout',
  AWAITING_REPLACEMENT: 'Awaiting Replacement',
  ESCALATED: 'Escalated',
}

export const TRIGGER_LABELS = {
  file_upload: 'File received',
  replacement_upload: 'Replacement received',
  replacement_upload_rejected: 'Replacement rejected',
  replacement_upload_late_gap: 'Replacement still incomplete (after the response window)',
  customer_confirmed: 'Customer confirmed',
  customer_resend_requested: 'Customer requested a resend',
  time_advanced_timeout: 'Response window expired',
  time_advanced_escalation: 'Escalation deadline reached',
}

export const ATTEMPT_TYPE_LABELS = {
  INITIAL: 'Initial upload',
  REPLACEMENT: 'Replacement upload',
}

export const ATTEMPT_LABELS = {
  VALID: 'Valid',
  COVERAGE_GAP: 'Coverage gap',
  REJECTED: 'Rejected',
}

export function fmt(iso) {
  if (!iso) return '—'
  return new Date(iso + 'Z').toLocaleString()
}

export function fmtDate(isoDate) {
  if (!isoDate) return '—'
  // Parse as a local date so a date-only string does not shift by timezone.
  const [y, m, d] = isoDate.split('-')
  return new Date(y, m - 1, d).toLocaleDateString(undefined, {
    year: 'numeric', month: 'short', day: 'numeric',
  })
}
