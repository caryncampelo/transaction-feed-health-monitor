import React, { useState, useRef } from 'react'
import { uploadReplacement } from '../api'

export default function ReplacementUpload({ submissionId, onReplaced }) {
  const [file, setFile] = useState(null)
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
    if (!file) { setError('Please select a CSV file.'); return }
    setLoading(true)
    setError(null)
    try {
      const updated = await uploadReplacement(submissionId, file)
      onReplaced(updated)
      setFile(null)
      fileRef.current.value = ''
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }

  return (
    <form onSubmit={handleSubmit} className="mt-3 p-3 bg-purple-50 border border-purple-200 rounded-md">
      <p className="text-xs font-semibold text-purple-800 mb-2">Upload Replacement File</p>
      <div className="flex items-center gap-2">
        <input
          ref={fileRef}
          type="file"
          accept=".csv"
          onChange={handleFileChange}
          className="text-xs text-gray-700 file:mr-2 file:py-1 file:px-2 file:rounded file:border-0 file:text-xs file:font-medium file:bg-purple-100 file:text-purple-700 hover:file:bg-purple-200 cursor-pointer flex-1"
        />
        <button
          type="submit"
          disabled={loading || !file}
          className="px-3 py-1 bg-purple-600 text-white text-xs font-medium rounded hover:bg-purple-700 disabled:opacity-50 disabled:cursor-not-allowed whitespace-nowrap"
        >
          {loading ? 'Uploading…' : 'Submit Replacement'}
        </button>
      </div>
      {error && <p className="mt-1 text-xs text-red-600">{error}</p>}
    </form>
  )
}
