import DOMPurify from 'dompurify'
import { marked } from 'marked'
import { useEffect, useState } from 'react'
import { api } from './api'

/** Print-ready report: the same Markdown as the download, rendered for "Save as PDF". */
export default function PrintReport({ id }: { id: string }) {
  const [html, setHtml] = useState('')
  const [error, setError] = useState('')

  useEffect(() => {
    api
      .reportText(id)
      .then(async (md) => {
        const raw = await marked.parse(md)
        setHtml(DOMPurify.sanitize(raw))
      })
      .catch((e) => setError((e as Error).message))
  }, [id])

  return (
    <>
      <div className="print-bar">
        <a className="btn ghost small" href={`#/run/${id}`}>Back to the check</a>
        <button className="btn small" onClick={() => window.print()} disabled={!html}>Print or save as PDF</button>
      </div>
      {error ? (
        <p className="notice" style={{ maxWidth: 820, margin: '1rem auto' }}>{error}</p>
      ) : (
        <article className="print-page" dangerouslySetInnerHTML={{ __html: html || '<p>Loading…</p>' }} />
      )}
    </>
  )
}
