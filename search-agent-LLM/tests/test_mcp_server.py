import json

from mcp.client import Client

from app.news.pages import PageFetcher
from app.news.sources import load_sources
from mcp_server import create_server


async def list_and_call(engine):
    server = create_server(engine, PageFetcher(load_sources(), "test"))
    async with Client(server) as client:
        return (
            await client.list_tools(),
            await client.call_tool("get_recent_topics", {}),
            await client.call_tool("save_hot_topics", {"run_date": "x", "topics": []}),
        )


def test_tools(db):
    listed, recent, rejected = db.run(list_and_call)
    tools = {t.name: t.annotations for t in listed.tools}
    assert set(tools) == {"get_recent_topics", "add_articles", "save_hot_topics"}
    assert tools["get_recent_topics"].read_only_hint is True
    assert tools["save_hot_topics"].read_only_hint is False
    assert json.loads(recent.content[0].text)["topics"] == []
    assert rejected.is_error
    assert "Cần 1 đến 10 tin" in rejected.content[0].text
