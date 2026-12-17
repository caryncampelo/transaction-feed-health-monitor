const BASE_URL = 'http://localhost:8000'

// Build an Error from a failed response. FastAPI `detail` is a string for most
// errors and an object ({message, existing_submission_id, ...}) for duplicates.
async function toError(res, fallback) {
  const body = await res.json().catch(() => ({}))
  const detail = body.detail
  const err = new Error(
    typeof detail === 'string' ? detail : detail?.message || fallback
  )
  if (detail && typeof detail === 'object') {
    err.existingSubmissionId = detail.existing_submission_id
  }
  return err
}

export async function uploadSubmission(file, submissionDate) {
  const formData = new FormData()
  formData.append('file', file)
  if (submissionDate) formData.append('submission_date', submissionDate)
  const res = await fetch(`${BASE_URL}/submissions`, { method: 'POST', body: formData })
  if (!res.ok) throw await toError(res, 'Upload failed')
  return res.json()
}

export async function uploadReplacement(submissionId, file) {
  const formData = new FormData()
  formData.append('file', file)
  const res = await fetch(`${BASE_URL}/submissions/${submissionId}/replacement`, {
    method: 'POST',
    body: formData,
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Upload failed' }))
    throw new Error(err.detail || 'Upload failed')
  }
  return res.json()
}

export async function listSubmissions() {
  const res = await fetch(`${BASE_URL}/submissions`)
  if (!res.ok) throw new Error('Failed to fetch submissions')
  return res.json()
}

export async function getSubmission(id) {
  const res = await fetch(`${BASE_URL}/submissions/${id}`)
  if (!res.ok) throw new Error('Submission not found')
  return res.json()
}

export async function getNotification(notificationId) {
  const res = await fetch(`${BASE_URL}/respond/${notificationId}`)
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Not found' }))
    throw new Error(err.detail || 'Notification not found')
  }
  return res.json()
}

export async function submitCustomerAction(notificationId, action) {
  const res = await fetch(`${BASE_URL}/respond/${notificationId}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ action }),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Action failed' }))
    throw new Error(err.detail || 'Action failed')
  }
  return res.json()
}

export async function advanceTime(submissionId, minutes) {
  const res = await fetch(`${BASE_URL}/submissions/${submissionId}/advance-time`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ minutes }),
  })
  if (!res.ok) throw await toError(res, 'Could not advance time')
  return res.json()
}
