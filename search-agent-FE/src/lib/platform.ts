/**
 * Nhận diện nền tảng từ URL (không dựa vào nhãn backend: kết quả tìm ở "web"
 * vẫn có thể là link YouTube/Facebook).
 */
export type PlatformId = 'facebook' | 'tiktok' | 'youtube' | 'web'

const RULES: { id: Exclude<PlatformId, 'web'>; hosts: string[] }[] = [
  { id: 'facebook', hosts: ['facebook.com', 'fb.com', 'fb.watch', 'fb.me', 'm.me'] },
  { id: 'tiktok', hosts: ['tiktok.com'] },
  { id: 'youtube', hosts: ['youtube.com', 'youtu.be', 'youtube-nocookie.com'] },
]

export const PLATFORM_NAME: Record<PlatformId, string> = {
  facebook: 'Facebook',
  tiktok: 'TikTok',
  youtube: 'YouTube',
  web: 'Web',
}

function hostOf(url: string): string | undefined {
  try {
    return new URL(url).hostname.toLowerCase()
  } catch {
    return undefined
  }
}

export function detectPlatform(url: string): PlatformId {
  const host = hostOf(url)
  if (!host) return 'web'
  for (const rule of RULES) {
    if (rule.hosts.some((h) => host === h || host.endsWith(`.${h}`))) return rule.id
  }
  return 'web'
}
