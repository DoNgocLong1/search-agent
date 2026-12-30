import { detectPlatform, PLATFORM_NAME } from '../lib/platform'
import { hostname, safeUrl, type Source } from '../lib/sources'
import { ExternalIcon, LinkIcon } from './Icons'
import { PlatformIcon } from './PlatformIcon'

export function SourceList({ sources }: { sources: Source[] }) {
  const items = sources.filter((s) => safeUrl(s.url))
  if (items.length === 0) return null

  return (
    <section className="sources" aria-label="Nguồn tham khảo">
      <div className="sources-label">
        <LinkIcon /> Nguồn tham khảo · {items.length}
      </div>
      <div className="sources-grid">
        {items.map((s) => {
          const platform = detectPlatform(s.url)
          return (
            <a
              key={s.id}
              className="source-card"
              href={safeUrl(s.url)}
              target="_blank"
              rel="noopener noreferrer"
              title={s.url}
            >
              <div className="source-top">
                <span className="source-num">{s.id}</span>
                <PlatformIcon url={s.url} size={16} />
                <span className="source-platform">
                  {platform === 'web' ? hostname(s.url) : PLATFORM_NAME[platform]}
                </span>
                <ExternalIcon />
              </div>
              <div className="source-title">{s.title || hostname(s.url)}</div>
              {platform !== 'web' && <div className="source-host">{hostname(s.url)}</div>}
            </a>
          )
        })}
      </div>
    </section>
  )
}
