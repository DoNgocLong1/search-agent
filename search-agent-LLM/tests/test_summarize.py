import asyncio
import json
from types import SimpleNamespace

import pytest

from app.agent.tools.summarize import SummarizeTool, check_public_url, html_to_text
from app.config import Settings
from app.rag.generator import Generator, Sources
from app.safety.pii import mask_pii


class FakeLLM:
    def __init__(self):
        self.calls = []

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=" Tóm tắt. ")])


def make_tool(**settings) -> tuple[SummarizeTool, FakeLLM]:
    llm = FakeLLM()
    return SummarizeTool(llm, Settings(_env_file=None, **settings)), llm  # type: ignore[arg-type]


def test_html_to_text_skips_scripts_and_menus():
    html = """<html><head><title> Bài  viết </title><style>p{}</style></head>
    <body><nav>Menu</nav><h1>Tiêu đề</h1><p>Đoạn   một.</p><script>x=1</script>
    <p>Đoạn hai.</p><footer>Chân trang</footer></body></html>"""
    assert html_to_text(html) == ("Bài viết", "Tiêu đề\nĐoạn một.\nĐoạn hai.")


BODY = "Nội dung bài báo rất dài. " * 20


def test_html_to_text_prefers_article_body_over_page_noise():
    html = f"""<html><head><meta name="description" content="Sapo bài viết."></head><body>
    <div>Menu chuyên mục</div>
    <article class="related"><p>Tin liên quan</p></article>
    <main><div itemprop="articleBody"><div><p>{BODY}</p></div><p>Đoạn cuối.</p></div>
    <div>Đọc nhiều</div></main></body></html>"""
    _, text = html_to_text(html)
    assert text == f"Sapo bài viết.\n{BODY.strip()}\nĐoạn cuối."


def test_html_to_text_falls_back_to_whole_page_when_body_too_short():
    html = '<meta property="og:description" content="Mô tả"><article>Ngắn</article><p>Khác</p>'
    assert html_to_text(html) == ("", "Mô tả\nNgắn\nKhác")


@pytest.mark.parametrize(
    "url", ["file:///etc/passwd", "http://127.0.0.1/", "http://localhost:8001/", "http://10.0.0.1/"]
)
def test_check_public_url_blocks_internal(url):
    with pytest.raises(ValueError):
        asyncio.run(check_public_url(url))


def test_summarize_fetched_page_truncates_and_passes_focus():
    tool, llm = make_tool(summarize_max_chars=10)

    async def fake_fetch(url):
        return "Tiêu đề", "0123456789abcdef"

    tool.fetch = fake_fetch  # type: ignore[method-assign]
    out = asyncio.run(tool.run("https://x.vn/a", focus="giá", length="short"))
    assert out == {"title": "Tiêu đề", "url": "https://x.vn/a", "summary": "Tóm tắt."}
    content = llm.calls[0]["messages"][0]["content"]
    assert "0123456789\n</document>" in content
    assert "Độ dài: short\nTrọng tâm: giá" in content


def test_summarize_rejects_empty_page():
    tool, _ = make_tool()
    with pytest.raises(ValueError):
        asyncio.run(tool.summarize("   "))


def test_mask_pii_keeps_urls_intact():
    q = "Tóm tắt https://x.vn/post/0912345678?id=123456789012 giúp tôi, sđt 0912345678"
    assert mask_pii(q) == (
        "Tóm tắt https://x.vn/post/0912345678?id=123456789012 giúp tôi, sđt [PHONE]"
    )


def test_generator_summarize_by_url_and_search_id():
    class FakeSummarizer:
        async def run(self, url, focus, length):
            return {"title": "", "url": url, "summary": f"Nội dung {url}"}

    gen = Generator(FakeLLM(), None, summarizer=FakeSummarizer())  # type: ignore[arg-type]
    sources = Sources()
    sources.add([{"platform": "Web", "title": "B", "url": "https://x.vn/b", "snippet": "", "published": ""}])
    out = json.loads(asyncio.run(gen._summarize({"id": 1}, sources)))
    assert out == {"id": 1, "title": "B", "summary": "Nội dung https://x.vn/b"}
    # Link người dùng gửi trong câu hỏi được đánh số tiếp để trích dẫn
    out = json.loads(asyncio.run(gen._summarize({"url": "https://y.vn"}, sources)))
    assert out == {"id": 2, "title": "https://y.vn", "summary": "Nội dung https://y.vn"}
    assert [t["name"] for t in gen.tools] == ["search", "summarize"]
