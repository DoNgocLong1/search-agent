from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError
from sqlalchemy import insert
from sqlalchemy.exc import IntegrityError

from app.news import digest
from app.news.digest import DigestError, TopicInput
from app.news.models import Article
from app.news.pages import PageError
from app.news.rss import ParsedArticle

NOW = datetime(2027, 1, 1, 17, 30, tzinfo=UTC)  # 0h30 ngày 2/1 giờ Việt Nam
TODAY = "2027-01-02"
EXPLANATION = "Giải thích chủ đề theo nguồn thứ nhất [1] và nguồn thứ hai [2]. " * 3


@pytest.fixture
def news(db):
    """Bài 1-6: lẻ là vnexpress, chẵn là tuoitre. Bài 7, 8: cũ hơn 48 giờ."""

    async def seed(engine):
        async with engine.begin() as conn:
            await conn.execute(
                insert(Article),
                [
                    {
                        "source": "vnexpress" if i % 2 else "tuoitre",
                        "title": f"Bài {i}",
                        "description": "x" * 300,
                        "url": f"https://a.vn/{i}",
                        "canonical_url": f"https://a.vn/{i}",
                        "published_at": NOW - timedelta(hours=1 if i <= 6 else 49),
                    }
                    for i in range(1, 9)
                ],
            )

    db.run(seed)
    return db


def topic(ids: list[int], **kwargs) -> TopicInput:
    return TopicInput(
        **{
            "title": "Tiêu đề tin",
            "summary": "Tóm tắt đủ dài cho một tin.",
            "category": "Thời sự",
            "article_ids": ids,
            **kwargs,
        }
    )


def save(db, topics, run_date=TODAY, now=NOW) -> dict:
    return db.run(digest.save_hot_topics, run_date, topics, now=now)


def rejected(db, topics, **kwargs) -> str:
    with pytest.raises(DigestError) as e:
        save(db, topics, **kwargs)
    assert db.query("SELECT (SELECT count(*) FROM topics WHERE digest_id > 1), count(*) FROM digests WHERE id > 1") == [(0, 0)]
    return str(e.value)


def saved(db, digest_id: int) -> list[tuple]:
    return db.query(
        "SELECT t.event_id, t.explanation, array_agg(a.article_id ORDER BY a.position)"
        " FROM topics t JOIN topic_articles a ON a.topic_id = t.id"
        " WHERE digest_id = :d GROUP BY t.id ORDER BY t.rank",
        d=digest_id,
    )


def test_save_keeps_order_and_vietnam_date(news):
    out = save(news, [topic([2, 1], explanation=EXPLANATION), topic([3, 4])])
    assert out["topics"] == 2
    assert [(e, ids) for _, e, ids in saved(news, out["digest_id"])] == [
        (EXPLANATION.strip(), [2, 1]),
        (None, [3, 4]),
    ]
    assert str(news.query("SELECT run_date FROM digests")[0][0]) == TODAY


@pytest.mark.parametrize("count", [0, 11])
def test_rejects_wrong_topic_count(news, count):
    assert f"đang có {count}" in rejected(news, [topic([1, 2])] * count)


@pytest.mark.parametrize("run_date", ["2027-01-01", "02/01/2027", ""])
def test_rejects_wrong_run_date(news, run_date):
    assert f"run_date phải là {TODAY}" in rejected(news, [topic([1, 2])], run_date=run_date)


@pytest.mark.parametrize(
    ("topics", "message"),
    [
        ([topic([1, 99])], "không tồn tại: [99]"),
        ([topic([1, 2, 2])], "bị lặp: [2]"),
        ([topic([1, 8])], "cũ hơn 48 giờ: [8]"),
        ([topic([1, 3])], "cần ít nhất 2 nguồn"),
        ([topic([1, 2]), topic([2, 3])], "bài 2 đã dùng cho tin 1"),
        ([topic([1, 2], continues_topic_id=99)], "continues_topic_id 99"),
        ([topic([1, 2], summary="Xem thêm tại https://a.vn/1 nhé")], "summary không được chứa link"),
        ([topic([1, 2], explanation="x" * 100)], "cần trích dẫn"),
        ([topic([1, 2], explanation=EXPLANATION + "[3]")], "trích dẫn [3] không tồn tại"),
    ],
)
def test_rejects_invalid_topics(news, topics, message):
    assert message in rejected(news, topics)


def test_reports_every_problem_at_once(news):
    text = rejected(news, [topic([1, 99]), topic([3, 5])], run_date="x")
    assert "run_date" in text and "Tin 1" in text and "Tin 2" in text


@pytest.mark.parametrize(
    "bad", [{"title": "abc"}, {"summary": "ngắn"}, {"article_ids": [1]}, {"article_ids": [0, 1]}, {"article_ids": list(range(1, 10))}]
)
def test_schema_limits(bad):
    with pytest.raises(ValidationError):
        topic(**{"ids": [1, 2], **bad})


def first_topic_id(db) -> int:
    return db.query("SELECT id FROM topics ORDER BY id LIMIT 1")[0][0]


def test_continued_event_copies_explanation_when_articles_unchanged(news):
    first = save(news, [topic([2, 1], explanation=EXPLANATION)])
    second = save(news, [topic([1, 2], continues_topic_id=first_topic_id(news))])
    # Giữ event_id, explanation và cả thứ tự trích dẫn cũ
    assert saved(news, second["digest_id"]) == saved(news, first["digest_id"])


def test_continued_event_clears_explanation_when_articles_change(news):
    first = save(news, [topic([1, 2], explanation=EXPLANATION)])
    second = save(news, [topic([1, 2, 3], continues_topic_id=first_topic_id(news))])
    (old,), (new,) = saved(news, first["digest_id"]), saved(news, second["digest_id"])
    assert new == (old[0], None, [1, 2, 3])


def test_new_explanation_replaces_old_one(news):
    save(news, [topic([1, 2], explanation=EXPLANATION)])
    newer = EXPLANATION + "Bổ sung."
    second = save(news, [topic([2, 1], explanation=newer, continues_topic_id=first_topic_id(news))])
    assert saved(news, second["digest_id"])[0][1:] == (newer, [2, 1])


def test_rejects_two_topics_continuing_one_event(news):
    save(news, [topic([1, 2])])
    i = first_topic_id(news)
    assert "cùng một sự kiện với tin 1" in rejected(
        news, [topic([1, 2], continues_topic_id=i), topic([3, 4], continues_topic_id=i)]
    )


def test_rejects_continuing_event_older_than_48h(news):
    save(news, [topic([1, 2])])
    i = first_topic_id(news)
    news.query("UPDATE digests SET created_at = :t", t=NOW - timedelta(hours=49))
    assert f"continues_topic_id {i}" in rejected(news, [topic([1, 2], continues_topic_id=i)])


def test_failure_midway_leaves_nothing(news):
    news.query("ALTER TABLE topics ADD CONSTRAINT test_fail CHECK (rank < 2)")
    try:
        with pytest.raises(IntegrityError):
            save(news, [topic([1, 2]), topic([3, 4])])
    finally:
        news.query("ALTER TABLE topics DROP CONSTRAINT test_fail")
    assert news.query("SELECT (SELECT count(*) FROM digests), (SELECT count(*) FROM topics), count(*) FROM topic_articles") == [(0, 0, 0)]


def test_recent_topics_returns_latest_of_each_event(news):
    save(news, [topic([1, 2], explanation=EXPLANATION)], now=NOW - timedelta(minutes=20))
    save(news, [topic([5, 6]), topic([3, 2], title="Bản mới", continues_topic_id=first_topic_id(news))])
    out = news.run(digest.get_recent_topics, now=NOW)
    assert (out["run_date"], out["now"]) == (TODAY, "2027-01-02T00:30+07:00")
    assert [(t["title"], t["article_ids"], t["has_explanation"]) for t in out["topics"]] == [
        ("Tiêu đề tin", [5, 6], False),
        ("Bản mới", [3, 2], False),
    ]
    assert news.run(digest.get_recent_topics, now=NOW + timedelta(hours=49))["topics"] == []


class FakeFetcher:
    def __init__(self):
        self.calls = []

    async def fetch(self, url):
        self.calls.append(url)
        if "hong" in url:
            raise PageError("trang trả về mã 404")
        age = {"cu": 49, "mai": -5}.get(url.rsplit("/", 1)[1], 1)
        return ParsedArticle("vnexpress", "Bài mới", "y" * 300, url, url, NOW - timedelta(hours=age))


def test_add_articles_reports_each_link(news):
    fetcher = FakeFetcher()
    urls = ["https://a.vn/moi?utm_source=x", "https://a.vn/moi?utm_source=x", "https://a.vn/hong",
            "https://a.vn/cu", "https://a.vn/mai", "javascript:x", "https://a.vn/1", "https://a.vn/7"]
    out = news.run(digest.add_articles, fetcher, urls, now=NOW)
    assert len(out) == 7  # link gửi lặp chỉ xử lý một lần
    by_url = {r["url"]: r for r in out}
    new = by_url["https://a.vn/moi?utm_source=x"]
    assert (new["title"], len(new["description"])) == ("Bài mới", 200)
    assert by_url["https://a.vn/1"]["id"] == 1
    errors = {u: r["error"] for u, r in by_url.items() if "error" in r}
    assert set(errors) == {"https://a.vn/hong", "https://a.vn/cu", "https://a.vn/mai", "javascript:x", "https://a.vn/7"}
    assert "48 giờ" in errors["https://a.vn/cu"] and "48 giờ" in errors["https://a.vn/7"]
    # Bài đã lưu không tải lại; bài hỏng hoặc cũ không được lưu
    assert "https://a.vn/1" not in fetcher.calls
    assert news.query("SELECT count(*) FROM articles") == [(9,)]
