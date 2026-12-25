import { useEffect, useLayoutEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'
import { streamAsk } from './api/ask'
import {
  CheckIcon,
  ClockIcon,
  CopyIcon,
  DocIcon,
  RefreshIcon,
  ScaleIcon,
  SendIcon,
  StopIcon,
  WalletIcon,
} from './components/Icons'
import { Markdown } from './components/Markdown'
import './App.css'

type Message = {
  id: number
  role: 'user' | 'assistant'
  content: string
  error?: boolean
}

const SUGGESTIONS = [
  { icon: <WalletIcon />, text: 'Nghỉ việc đúng luật thì được trợ cấp thôi việc thế nào?' },
  { icon: <DocIcon />, text: 'Thời gian thử việc tối đa là bao lâu?' },
  { icon: <ClockIcon />, text: 'Làm thêm giờ được trả lương ra sao?' },
]

let nextId = 0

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

function App() {
  const [messages, setMessages] = useState<Message[]>([])
  const [input, setInput] = useState('')
  const [streamingId, setStreamingId] = useState<number | null>(null)
  const abortRef = useRef<AbortController | null>(null)
  const bottomRef = useRef<HTMLDivElement>(null)
  const textareaRef = useRef<HTMLTextAreaElement>(null)
  const streaming = streamingId !== null

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ block: 'end' })
  }, [messages])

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

    const assistantId = ++nextId
    setMessages((prev) => [
      ...prev,
      { id: ++nextId, role: 'user', content: question },
      { id: assistantId, role: 'assistant', content: '' },
    ])
    setInput('')
    setStreamingId(assistantId)

    const controller = new AbortController()
    abortRef.current = controller
    try {
      await streamAsk(
        question,
        (chunk) => updateMessage(assistantId, (m) => ({ ...m, content: m.content + chunk })),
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
      abortRef.current = null
      setStreamingId(null)
      textareaRef.current?.focus()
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
  }

  return (
    <div className="chat">
      <header className="chat-header">
        <div className="chat-logo">
          <ScaleIcon size={22} />
        </div>
        <div>
          <div className="chat-title">Trợ lý Luật Lao động</div>
          <div className={`chat-status${streaming ? ' busy' : ''}`}>
            {streaming ? 'Đang soạn câu trả lời…' : 'Sẵn sàng hỗ trợ'}
          </div>
        </div>
        <button
          className="icon-btn"
          onClick={reset}
          disabled={messages.length === 0}
          aria-label="Cuộc trò chuyện mới"
          title="Cuộc trò chuyện mới"
        >
          <RefreshIcon />
        </button>
      </header>

      <main className="chat-messages">
        {messages.length === 0 ? (
          <section className="welcome">
            <div className="welcome-badge">
              <ScaleIcon size={34} />
            </div>
            <h1>Xin chào! 👋</h1>
            <p>Tôi có thể giúp bạn tra cứu quy định trong Bộ luật Lao động Việt Nam.</p>
            <div className="suggest-label">Gợi ý câu hỏi</div>
            <div className="suggestions">
              {SUGGESTIONS.map((s) => (
                <button key={s.text} className="suggestion" onClick={() => send(s.text)}>
                  <span className="suggestion-icon">{s.icon}</span>
                  {s.text}
                </button>
              ))}
            </div>
          </section>
        ) : (
          messages.map((m) => {
            const isStreaming = m.id === streamingId
            if (m.role === 'user') {
              return (
                <div key={m.id} className="row row-user">
                  <div className="bubble-wrap">
                    <div className="bubble">{m.content}</div>
                  </div>
                </div>
              )
            }
            return (
              <div key={m.id} className="row row-assistant">
                <div className="bot-avatar">
                  <ScaleIcon size={16} />
                </div>
                <div className="bubble-wrap">
                  <div className={`bubble${m.error ? ' error' : ''}${isStreaming && m.content ? ' cursor' : ''}`}>
                    {m.content ? (
                      m.error ? m.content : <Markdown text={m.content} />
                    ) : (
                      <span className="typing" aria-label="Đang trả lời">
                        <span />
                        <span />
                        <span />
                      </span>
                    )}
                  </div>
                  {!isStreaming && m.content && !m.error && (
                    <div className="msg-actions">
                      <CopyButton text={m.content} />
                    </div>
                  )}
                </div>
              </div>
            )
          })
        )}
        <div ref={bottomRef} />
      </main>

      <form className="composer" onSubmit={onSubmit}>
        <div className="composer-box">
          <textarea
            ref={textareaRef}
            rows={1}
            value={input}
            placeholder="Nhập câu hỏi về luật lao động…"
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={onKeyDown}
          />
          <button
            className={`send-btn${streaming ? ' stop' : ''}`}
            type="submit"
            disabled={!streaming && !input.trim()}
            aria-label={streaming ? 'Dừng' : 'Gửi'}
          >
            {streaming ? <StopIcon /> : <SendIcon />}
          </button>
        </div>
        <div className="disclaimer">Thông tin chỉ mang tính tham khảo, không thay thế tư vấn pháp lý.</div>
      </form>
    </div>
  )
}

export default App
