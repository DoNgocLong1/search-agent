import type { ReactNode } from 'react'
import { hostname, safeUrl, type Source } from '../lib/sources'
import { PlatformIcon } from './PlatformIcon'

/**
 * Markdown tối giản cho câu trả lời LLM: tiêu đề (#), danh sách (-, *, 1.),
 * đoạn văn, **đậm**, link [text](url), link trần và trích dẫn [n].
 * Chịu được text đang stream dở (dấu ** chưa đóng).
 */
const TOKEN_RE =
  /(\*\*[^*]+\*\*|\[[^\]\n]+\]\(https?:\/\/[^\s)]+\)|\[\d+\]|https?:\/\/[^\s<>()]*[^\s<>().,;:!?'"])/g

type Ctx = { sources: Map<number, Source> }

function ExternalLink({ href, children, title }: { href: string; children: ReactNode; title?: string }) {
  const url = safeUrl(href)
  if (!url) return <>{children}</>
  return (
    <a href={url} target="_blank" rel="noopener noreferrer" title={title ?? url}>
      {children}
    </a>
  )
}

function inline(text: string, ctx: Ctx): ReactNode[] {
  return text.split(TOKEN_RE).map((part, i) => {
    if (!part) return null

    if (part.startsWith('**') && part.endsWith('**') && part.length > 4) {
      return <strong key={i}>{inline(part.slice(2, -2), ctx)}</strong>
    }

    const cite = part.match(/^\[(\d+)\]$/)
    if (cite) {
      const source = ctx.sources.get(Number(cite[1]))
      const url = source && safeUrl(source.url)
      if (!url) return part
      return (
        <a
          key={i}
          className="cite"
          href={url}
          target="_blank"
          rel="noopener noreferrer"
          title={`${source.title} — ${hostname(url)}`}
        >
          <PlatformIcon url={url} size={12} />
          {cite[1]}
        </a>
      )
    }

    const mdLink = part.match(/^\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)$/)
    if (mdLink) {
      return (
        <ExternalLink key={i} href={mdLink[2]}>
          {mdLink[1]}
        </ExternalLink>
      )
    }

    if (/^https?:\/\//.test(part)) {
      return (
        <ExternalLink key={i} href={part}>
          <span className="link-with-icon">
            <PlatformIcon url={part} size={14} />
            {hostname(part)}
          </span>
        </ExternalLink>
      )
    }

    return part
  })
}

export function Markdown({ text, sources = [] }: { text: string; sources?: Source[] }) {
  const ctx: Ctx = { sources: new Map(sources.map((s) => [s.id, s])) }
  const blocks: ReactNode[] = []
  const lines = text.split('\n')
  let i = 0

  while (i < lines.length) {
    const line = lines[i]
    const trimmed = line.trim()

    if (!trimmed) {
      i++
      continue
    }

    const heading = trimmed.match(/^#{1,4}\s+(.*)$/)
    if (heading) {
      blocks.push(<h4 key={i}>{inline(heading[1], ctx)}</h4>)
      i++
      continue
    }

    const listRe = /^\s*([-*•]|\d+[.)])\s+/
    if (listRe.test(line)) {
      const ordered = /^\s*\d/.test(line)
      const items: ReactNode[] = []
      while (i < lines.length && listRe.test(lines[i])) {
        items.push(<li key={i}>{inline(lines[i].replace(listRe, ''), ctx)}</li>)
        i++
      }
      blocks.push(ordered ? <ol key={`l${i}`}>{items}</ol> : <ul key={`l${i}`}>{items}</ul>)
      continue
    }

    const para: string[] = []
    while (
      i < lines.length &&
      lines[i].trim() &&
      !listRe.test(lines[i]) &&
      !/^#{1,4}\s/.test(lines[i].trim())
    ) {
      para.push(lines[i])
      i++
    }
    blocks.push(<p key={`p${i}`}>{inline(para.join('\n'), ctx)}</p>)
  }

  return <div className="md">{blocks}</div>
}
