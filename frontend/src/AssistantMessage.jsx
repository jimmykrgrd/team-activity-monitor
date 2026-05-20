import { useEffect, useState } from 'react'
import { marked } from 'marked'

export default function AssistantMessage({ content, streaming }) {
  const [html, setHtml] = useState('')

  useEffect(() => {
    if (!content) {
      setHtml('')
      return undefined
    }
    if (streaming) {
      const timer = setTimeout(() => {
        setHtml(marked.parse(content))
      }, 48)
      return () => clearTimeout(timer)
    }
    setHtml(marked.parse(content))
    return undefined
  }, [content, streaming])

  if (!content && streaming) {
    return <span className="inline-block h-4 w-0.5 animate-pulse bg-brand-500" aria-hidden="true" />
  }

  return (
    <div
      className={`markdown-body text-sm${streaming ? ' stream-answer--pending' : ''}`}
      dangerouslySetInnerHTML={{ __html: html }}
    />
  )
}
