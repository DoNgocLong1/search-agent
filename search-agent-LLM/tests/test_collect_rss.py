from pathlib import Path

import httpx
from alembic import command

from app.jobs.collect_rss import collect
from app.news.sources import Feed

RSS = (Path(__file__).parent / "fixtures" / "rss_mixed.xml").read_bytes()


def handler(request: httpx.Request) -> httpx.Response:
    match request.url.host:
        case "ok.vn":
            return httpx.Response(200, content=RSS)
        case "loi.vn":
            return httpx.Response(500)
        case "html.vn":
            return httpx.Response(200, text="<html></html>")
    raise httpx.ConnectTimeout("quá giờ")


async def run_collect(engine, feeds: list[Feed]):
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        return await collect(feeds, client, engine)


def test_migration_matches_models(db):
    tables = db.query("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
    assert {t for (t,) in tables} >= {"articles", "digests", "topics", "topic_articles"}
    command.check(db.alembic)  # model và migration lệch nhau sẽ raise


def test_running_twice_does_not_duplicate(db):
    feeds = [Feed(source="bao", url="https://ok.vn/rss")]
    (first,) = db.run(run_collect, feeds)
    assert (first.inserted, first.duplicated) == (2, 1)
    (second,) = db.run(run_collect, feeds)
    assert (second.inserted, second.duplicated) == (0, 3)
    assert db.query("SELECT count(*) FROM articles") == [(2,)]


def test_failing_sources_do_not_block_others(db):
    hosts = ["loi.vn", "ok.vn", "html.vn", "timeout.vn"]
    results = db.run(run_collect, [Feed(source=h, url=f"https://{h}/rss") for h in hosts])
    assert [bool(r.error) for r in results] == [True, False, True, True]
    assert db.query("SELECT DISTINCT source FROM articles") == [("ok.vn",)]
