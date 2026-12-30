/**
 * Tách câu trả lời của backend thành phần nội dung và danh sách nguồn.
 *
 * Backend nối vào cuối câu trả lời:
 *   \n\nNguồn:\n[1] TikTok - Tiêu đề - https://...\n[2] Web - Tiêu đề - https://...
 */
export type Source = {
  id: number
  platform: string
  title: string
  url: string
}

export type ParsedAnswer = {
  body: string
  sources: Source[]
}

const FOOTER_RE = /\n\s*Nguồn:\s*\n/
// Tiêu đề có thể chứa " - " nên lấy nền tảng ở đầu, URL ở cuối, phần giữa là tiêu đề
const SOURCE_LINE_RE = /^\[(\d+)\]\s+(.*?)\s+-\s+(.*)\s+-\s+(https?:\/\/\S+)\s*$/

export function parseAnswer(text: string): ParsedAnswer {
  const match = FOOTER_RE.exec(text)
  if (!match) return { body: text, sources: [] }

  const sources: Source[] = []
  for (const line of text.slice(match.index + match[0].length).split('\n')) {
    const m = SOURCE_LINE_RE.exec(line.trim())
    if (m) sources.push({ id: Number(m[1]), platform: m[2], title: m[3], url: m[4] })
  }
  return { body: text.slice(0, match.index).trimEnd(), sources }
}

/** Chỉ cho phép http/https để tránh link javascript: từ nội dung LLM. */
export function safeUrl(url: string): string | undefined {
  try {
    const u = new URL(url)
    return u.protocol === 'http:' || u.protocol === 'https:' ? u.href : undefined
  } catch {
    return undefined
  }
}

export function hostname(url: string): string {
  try {
    return new URL(url).hostname.replace(/^www\./, '')
  } catch {
    return url
  }
}
