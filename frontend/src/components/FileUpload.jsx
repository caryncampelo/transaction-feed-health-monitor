import React, { useState, useRef } from 'react'
import { uploadSubmission } from '../api'

export default function FileUpload({ onSubmissionCreated, onViewExisting }) {
  const [existingId, setExistingId] = useState(null)
  const [file, setFile] = useState(null)
  const [submissionDate, setSubmissionDate] = useState(
    new Date().toISOString().slice(0, 10)
  )
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)
  const fileRef = useRef()

  function handleFileChange(e) {
    const f = e.target.files[0]
    if (f) setFile(f)
    setError(null)
  }

  async function handleSubmit(e) {
    e.preventDefault()
    if (!file) {
      setError('Please select a CSV file.')
      return
    }
    setLoading(true)
    setError(null)
    setExistingId(null)
    try {
      const submission = await uploadSubmission(file, submissionDate)
      onSubmissionCreated(submission)
      setFile(null)
      fileRef.current.value = ''
    } catch (err) {
      setError(err.message)
      setExistingId(err.existingSubmissionId || null)
    } finally {
      setLoading(false)
    }
  }

  return (
    <form onSubmit={handleSubmit} className="bg-white rounded-lg border border-gray-200 shadow-sm p-4">
      <h2 className="text-sm font-semibold text-gray-700 mb-3 uppercase tracking-wide">
        Upload Transaction File
      </h2>
      <div className="flex flex-col sm:flex-row gap-3 items-start sm:items-end">
        <div className="flex-1">
          <label className="block text-xs text-gray-500 mb-1">CSV File</label>
          <input
            ref={fileRef}
            type="file"
            accept=".csv"
            onChange={handleFileChange}
            className="block w-full text-sm text-gray-700 file:mr-3 file:py-1.5 file:px-3 file:rounded file:border-0 file:text-xs file:font-medium file:bg-blue-50 file:text-blue-700 hover:file:bg-blue-100 cursor-pointer"
          />
        </div>
        <div>
          <label className="block text-xs text-gray-500 mb-1">Submission Date</label>
          <input
            type="date"
            value={submissionDate}
            onChange={e => setSubmissionDate(e.target.value)}
            className="border border-gray-300 rounded px-2 py-1.5 text-sm text-gray-700"
          />
        </div>
        <button
          type="submit"
          disabled={loading || !file}
          className="px-4 py-1.5 bg-blue-600 text-white text-sm font-medium rounded hover:bg-blue-700 disabled:opacity-50 disabled:cursor-not-allowed"
        >
          {loading ? 'Uploading…' : 'Upload'}
        </button>
      </div>

      {file && (
        <p className="mt-2 text-xs text-gray-500">
          Selected: <span className="font-mono">{file.name}</span> ({(file.size / 1024).toFixed(1)} KB)
        </p>
      )}

      {error && (
        <div className="mt-2 rounded border border-red-200 bg-red-50 px-3 py-2">
          <p className="text-xs text-red-700 font-medium">{error}</p>
          {existingId && onViewExisting && (
            <button
              type="button"
              onClick={() => onViewExisting(existingId)}
              className="mt-1 text-xs text-blue-700 underline"
            >
              Go to the existing submission
            </button>
          )}
        </div>
      )}
    </form>
  )
}
