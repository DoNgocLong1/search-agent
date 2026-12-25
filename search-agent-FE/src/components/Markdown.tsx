import type { ReactNode } from 'react'

/**
 * Markdown tối giản cho câu trả lời LLM: tiêu đề (#), danh sách (-, *, 1.),
 * đoạn văn và **đậm**. Chịu được text đang stream dở (dấu ** chưa đóng).
 */
function inline(text: string): ReactNode[] {
  return text.split(/(\*\*[^*]+\*\*)/g).map((part, i) =>
    part.startsWith('**') && part.endsWith('**') && part.length > 4 ? (
      <strong key={i}>{part.slice(2, -2)}</strong>
    ) : (
      part
    ),
  )
}

export function Markdown({ text }: { text: string }) {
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
      blocks.push(<h4 key={i}>{inline(heading[1])}</h4>)
      i++
      continue
    }

    const listRe = /^\s*([-*•]|\d+[.)])\s+/
    if (listRe.test(line)) {
      const ordered = /^\s*\d/.test(line)
      const items: ReactNode[] = []
      while (i < lines.length && listRe.test(lines[i])) {
        items.push(<li key={i}>{inline(lines[i].replace(listRe, ''))}</li>)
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
    blocks.push(<p key={`p${i}`}>{inline(para.join('\n'))}</p>)
  }

  return <div className="md">{blocks}</div>
}
