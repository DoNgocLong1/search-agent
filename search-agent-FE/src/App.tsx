import { useEffect, useLayoutEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'
import { streamAsk, type ChatTurn } from './api/ask'
import {
  ArrowDownIcon,
  CheckIcon,
  CopyIcon,
  PlusIcon,
  SearchIcon,
  SendIcon,
  ShareIcon,
  SparkIcon,
  StopIcon,
} from './components/Icons'
import { Markdown } from './components/Markdown'
import { PlatformIcon } from './components/PlatformIcon'
import { SourceList } from './components/SourceList'
import type { PlatformId } from './lib/platform'
import { parseAnswer } from './lib/sources'
import './App.css'

type Message = {
  id: number
  role: 'user' | 'assistant'
  content: string
  error?: boolean
  // Agent đang làm gì (vd. "Đang đọc vnexpress.net"); chỉ hiển thị, không gửi vào lịch sử
  status?: string
}

const SUGGESTIONS: { platform: PlatformId; text: string }[] = [
  { platform: 'tiktok', text: 'Mọi người trên TikTok review iPhone 17 thế nào?' },
  { platform: 'facebook', text: 'Quán phở nào ở Hà Nội được khen nhiều trên Facebook?' },
  { platform: 'youtube', text: 'Video hướng dẫn tự học tiếng Anh hiệu quả nhất' },
  { platform: 'web', text: 'Tin tức mới nhất về giá vàng hôm nay' },
]

// Giới hạn của backend: tối đa 20 tin nhắn lịch sử, mỗi tin tối đa 4000 ký tự
const MAX_HISTORY = 20
const MAX_CONTENT = 4000

let nextId = 0

// Thiết bị cảm ứng: không tự bật bàn phím, ẩn bàn phím sau khi gửi để đọc câu trả lời
const isTouch = typeof window !== 'undefined' && window.matchMedia('(pointer: coarse)').matches
const canShare = typeof navigator !== 'undefined' && typeof navigator.share === 'function'
// Khoảng cách (px) tới đáy vẫn coi là "đang ở cuối" để tiếp tục tự cuộn
const STICK_THRESHOLD = 80

/** Chỉ gửi các cặp hỏi–đáp hoàn chỉnh; bỏ phần danh sách nguồn để tiết kiệm token. */
function buildHistory(messages: Message[]): ChatTurn[] {
  const turns: ChatTurn[] = []
  for (let i = 0; i + 1 < messages.length; i++) {
    const q = messages[i]
    const a = messages[i + 1]
    if (q.role !== 'user' || a.role !== 'assistant' || a.error) continue
    const answer = parseAnswer(a.content).body.trim()
    if (!answer) continue
    turns.push(
      { role: 'user', content: q.content.slice(0, MAX_CONTENT) },
      { role: 'assistant', content: answer.slice(0, MAX_CONTENT) },
    )
    i++
  }
  return turns.slice(-MAX_HISTORY)
}

function CopyButton({ text }: { text: string }) {
  const [copied, setCopied] = useState(false)
  return (
    <button
      className="msg-action"
      onClick={() => {
        navigator.clipboard?.writeText(text)
        setCopied(true)
        setTimeout(() => setCopied(false), 1500)
      }}
    >
      {copied ? <CheckIcon /> : <CopyIcon />}
      {copied ? 'Đã chép' : 'Sao chép'}
    </button>
  )
}

function ShareButton({ text }: { text: string }) {
  return (
    <button
      className="msg-action"
      onClick={() => navigator.share({ text }).catch(() => {})}
    >
      <ShareIcon />
      Chia sẻ
    </button>
  )
}

function AgentStatusLine({ text }: { text: string }) {
  return (
    <div className="searching" aria-live="polite">
      <SearchIcon size={16} />
      <span className="searching-text">{text}</span>
      <span className="typing" aria-hidden>
        <span />
        <span />
        <span />
      </span>
    </div>
  )
}

function AssistantMessage({ message, streaming }: { message: Message; streaming: boolean }) {
  if (message.error) {
    return <div className="answer-error">{message.content}</div>
  }
  if (!message.content) {
    return <AgentStatusLine text={message.status ?? 'Đang tìm kiếm nguồn'} />
  }

  const { body, sources } = parseAnswer(message.content)
  return (
    <>
      <div className={`answer${streaming ? ' cursor' : ''}`}>
        <Markdown text={body} sources={sources} />
      </div>
      {/* Agent đã viết một phần rồi gọi thêm tool */}
      {streaming && message.status && <AgentStatusLine text={message.status} />}
      <SourceList sources={sources} />
      {!streaming && (
        <div className="msg-actions">
          <CopyButton text={message.content} />
          {canShare && <ShareButton text={message.content} />}
        </div>
      )}
    </>
  )
}

function App() {
  const [messages, setMessages] = useState<Message[]>([])
  const [input, setInput] = useState('')
  const [streamingId, setStreamingId] = useState<number | null>(null)
  const abortRef = useRef<AbortController | null>(null)
  const [atBottom, setAtBottom] = useState(true)
  const scrollRef = useRef<HTMLElement>(null)
  const prevScrollHeight = useRef(0)
  const forceScroll = useRef(false)
  const textareaRef = useRef<HTMLTextAreaElement>(null)
  const streaming = streamingId !== null

  // Chỉ tự cuộn khi người dùng đang ở cuối; nếu họ kéo lên đọc thì không giật xuống.
  // So vị trí cuộn hiện tại với chiều cao TRƯỚC khi nội dung mới được thêm vào,
  // không dùng state atBottom vì onScroll chạy bất đồng bộ, có thể chậm hơn chunk mới.
  useLayoutEffect(() => {
    const el = scrollRef.current
    if (!el) return
    const wasAtBottom = prevScrollHeight.current - el.scrollTop - el.clientHeight < STICK_THRESHOLD
    if (wasAtBottom || forceScroll.current) el.scrollTop = el.scrollHeight
    forceScroll.current = false
    prevScrollHeight.current = el.scrollHeight
  }, [messages])

  function onScroll() {
    const el = scrollRef.current
    if (!el) return
    setAtBottom(el.scrollHeight - el.scrollTop - el.clientHeight < STICK_THRESHOLD)
  }

  function scrollToBottom() {
    const el = scrollRef.current
    if (el) el.scrollTop = el.scrollHeight
  }

  useEffect(() => () => abortRef.current?.abort(), [])

  // Ô nhập tự giãn theo nội dung
  useLayoutEffect(() => {
    const el = textareaRef.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = `${el.scrollHeight}px`
  }, [input])

  const updateMessage = (id: number, patch: (m: Message) => Message) =>
    setMessages((prev) => prev.map((m) => (m.id === id ? patch(m) : m)))

  async function send(text: string) {
    const question = text.trim()
    if (!question || streaming) return

    const history = buildHistory(messages)
    const assistantId = ++nextId
    setMessages((prev) => [
      ...prev,
      { id: ++nextId, role: 'user', content: question },
      { id: assistantId, role: 'assistant', content: '' },
    ])
    setInput('')
    setStreamingId(assistantId)
    forceScroll.current = true
    if (isTouch) textareaRef.current?.blur()

    const controller = new AbortController()
    abortRef.current = controller
    try {
      await streamAsk(
        question,
        history,
        {
          // Có chữ mới thì bỏ trạng thái: chữ đang chạy đã thay cho chỉ báo
          onChunk: (chunk) =>
            updateMessage(assistantId, (m) => ({ ...m, content: m.content + chunk, status: undefined })),
          onStatus: (s) => updateMessage(assistantId, (m) => ({ ...m, status: s.text })),
        },
        controller.signal,
      )
    } catch (err) {
      if (!controller.signal.aborted) {
        const reason = err instanceof Error ? err.message : String(err)
        updateMessage(assistantId, (m) => ({
          ...m,
          error: true,
          content: m.content || `Không thể kết nối tới máy chủ. ${reason}`,
        }))
      }
    } finally {
      // Dừng giữa chừng hoặc lỗi: không để trạng thái "Đang đọc…" treo lại
      updateMessage(assistantId, (m) => ({ ...m, status: undefined }))
      abortRef.current = null
      setStreamingId(null)
      if (!isTouch) textareaRef.current?.focus()
    }
  }

  function onSubmit(e: FormEvent) {
    e.preventDefault()
    if (streaming) abortRef.current?.abort()
    else send(input)
  }

  function onKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    // Enter gửi, Shift+Enter xuống dòng; bỏ qua khi đang gõ tiếng Việt (IME)
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault()
      send(input)
    }
  }

  function reset() {
    abortRef.current?.abort()
    setMessages([])
    if (!isTouch) textareaRef.current?.focus()
  }

  return (
    <div className="chat">
      <header className="chat-header">
        <div className="chat-brand">
          <div className="chat-logo">
            <SearchIcon size={18} />
          </div>
          <div>
            <div className="chat-title">Trợ lý Tra cứu</div>
            <div className={`chat-status${streaming ? ' busy' : ''}`}>
              {streaming ? (
                'Đang tìm kiếm…'
              ) : (
                <>
                  <PlatformIcon platform="facebook" size={12} />
                  <PlatformIcon platform="tiktok" size={12} />
                  <PlatformIcon platform="youtube" size={12} />
                  <PlatformIcon platform="web" size={12} />
                  <span>Mạng xã hội & web</span>
                </>
              )}
            </div>
          </div>
        </div>
        <button className="new-chat" onClick={reset} disabled={messages.length === 0}>
          <PlusIcon size={16} />
          <span>Cuộc trò chuyện mới</span>
        </button>
      </header>

      <main className="chat-messages" ref={scrollRef} onScroll={onScroll}>
        <div className="container">
          {messages.length === 0 ? (
            <section className="welcome">
              <div className="welcome-badge">
                <SparkIcon size={30} />
              </div>
              <h1>Bạn muốn tra cứu điều gì?</h1>
              <p>
                Tôi tìm kiếm trên mạng xã hội và web, tổng hợp câu trả lời kèm nguồn để bạn bấm vào kiểm
                chứng.
              </p>
              <div className="suggestions">
                {SUGGESTIONS.map((s) => (
                  <button key={s.text} className="suggestion" onClick={() => send(s.text)}>
                    <span className="suggestion-icon">
                      <PlatformIcon platform={s.platform} size={20} />
                    </span>
                    <span>{s.text}</span>
                  </button>
                ))}
              </div>
            </section>
          ) : (
            messages.map((m) =>
              m.role === 'user' ? (
                <div key={m.id} className="row row-user">
                  <div className="question">{m.content}</div>
                </div>
              ) : (
                <div key={m.id} className="row row-assistant">
                  <div className="bot-avatar">
                    <SparkIcon size={16} />
                  </div>
                  <div className="assistant-body">
                    <AssistantMessage message={m} streaming={m.id === streamingId} />
                  </div>
                </div>
              ),
            )
          )}
        </div>
      </main>

      {!atBottom && messages.length > 0 && (
        <button className="scroll-down" onClick={scrollToBottom} aria-label="Cuộn xuống cuối">
          <ArrowDownIcon />
        </button>
      )}

      <form className="composer" onSubmit={onSubmit}>
        <div className="container">
          <div className="composer-box">
            <SearchIcon size={18} />
            <textarea
              ref={textareaRef}
              rows={1}
              value={input}
              placeholder="Hỏi bất cứ điều gì…"
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={onKeyDown}
              enterKeyHint="send"
              autoFocus={!isTouch}
            />
            <button
              className={`send-btn${streaming ? ' stop' : ''}`}
              type="submit"
              disabled={!streaming && !input.trim()}
              aria-label={streaming ? 'Dừng' : 'Gửi'}
            >
              {streaming ? <StopIcon /> : <SendIcon size={18} />}
            </button>
          </div>
          <div className="disclaimer">
            Câu trả lời có thể chưa chính xác.
            <span className="disclaimer-more"> Hãy bấm vào nguồn để kiểm chứng.</span>
          </div>
        </div>
      </form>
    </div>
  )
}

export default App
