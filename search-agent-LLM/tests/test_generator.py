from app.rag.generator import Sources, format_sources

R1 = {"platform": "TikTok", "title": "A", "url": "https://tiktok.com/a", "snippet": "", "published": ""}
R2 = {"platform": "Web", "title": "B", "url": "https://x.vn/b", "snippet": "", "published": ""}


def test_sources_numbering_is_global_and_dedupes():
    s = Sources()
    assert [r["id"] for r in s.add([R1, R2])] == [1, 2]
    # Lần tìm sau trả lại link cũ → giữ id cũ
    assert [r["id"] for r in s.add([R2])] == [2]
    assert len(s.items) == 2


def test_cited_only_lists_valid_citations():
    s = Sources()
    s.add([R1, R2])
    cited = s.cited("Ý một [2]. Ý hai [2][9].")
    assert [c["id"] for c in cited] == [2]
    assert format_sources(cited) == "\n\nNguồn:\n[2] Web - B - https://x.vn/b"
    assert format_sources([]) == ""
