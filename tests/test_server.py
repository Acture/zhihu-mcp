"""MCP entry points, lazy state and HTTP session policy. No live tool requests."""

import asyncio
import json
import logging
import socket
import sys
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
import uvicorn
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client
from mcp.types import Tool
from playwright.async_api import Error as PlaywrightError

import mcp_server
from zhihu_mcp import http_server
from zhihu_mcp.backend.pinchtab import PinchtabScraper
from zhihu_mcp.browser import BrowserManager
from zhihu_mcp.config import state_dir
from zhihu_mcp.scraper import ZhihuScraper, validate_comment_url


@pytest.fixture
def state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> mcp_server._State:
    monkeypatch.setenv("ZHIHU_MCP_STATE_DIR", str(tmp_path))
    monkeypatch.delenv("ZHIHU_MCP_CONFIG", raising=False)
    monkeypatch.setenv("HEADLESS", "true")
    isolated = mcp_server._State()
    monkeypatch.setattr(mcp_server, "state", isolated)
    return isolated


@pytest.mark.asyncio
async def test_interfaces(state: mcp_server._State, tmp_path: Path) -> None:
    http = http_server.create_server("127.0.0.1", 8000)
    stdio = {tool.name: tool.inputSchema for tool in await mcp_server.mcp.list_tools()}
    readonly = await http.list_tools()
    names = {tool.name for tool in readonly}
    assert names == {
        "search_content",
        "get_question_detail",
        "get_answer_detail",
        "get_article_detail",
        "get_comments",
        "user_profile",
        "check_login_status",
    }
    assert set(stdio) == names | {
        "get_activities",
        "get_new_since",
        "get_db_stats",
        "cookie_status",
        "delete_cookies",
    }
    for tool in readonly:
        assert tool.inputSchema == stdio[tool.name]
        assert tool.annotations and tool.annotations.readOnlyHint
        assert tool.annotations.destructiveHint is False
    assert len(await mcp_server.mcp.list_resources()) == 2
    assert not await http.list_resources()
    assert state._browser is None and state._db is None
    assert "config" not in vars(state)
    assert not list(tmp_path.iterdir())


async def check_session(
    session: ClientSession, tools: list[Tool], resources: set[str]
) -> None:
    info = await session.initialize()
    assert info.serverInfo.name == "zhihu-mcp"
    assert (await session.list_tools()).tools == tools
    assert {str(r.uri) for r in (await session.list_resources()).resources} == resources
    await session.send_ping()


@pytest.mark.asyncio
async def test_stdio_sessions(tmp_path: Path) -> None:
    params = StdioServerParameters(
        command=sys.executable,
        args=["-B", "-m", "mcp_server", "--state-dir", str(tmp_path)],
        env={"HEADLESS": "true", "PYTHONUTF8": "1"},
    )
    tools = await mcp_server.mcp.list_tools()
    for _ in range(3):
        async with (
            stdio_client(params) as (reader, writer),
            ClientSession(reader, writer) as session,
        ):
            await check_session(session, tools, {"zhihu://cookies", "zhihu://config"})
    assert {p.name for p in tmp_path.iterdir()} == {"mcp_server.log"}


@pytest.mark.asyncio
async def test_http_sessions(
    state: mcp_server._State, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    # A listening socket queues the first connection until Uvicorn is ready.
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        sock.listen()
        host, port = sock.getsockname()
        app = http_server.create_server(host, port)
        tools = await app.list_tools()
        runner = uvicorn.Server(
            uvicorn.Config(app.streamable_http_app(), access_log=False, log_config=None)
        )
        task = asyncio.create_task(runner.serve(sockets=[sock]))
        try:
            for _ in range(3):
                async with (
                    httpx.AsyncClient(trust_env=False) as client,
                    streamable_http_client(
                        f"http://{host}:{port}/mcp", http_client=client
                    ) as (reader, writer, session_id),
                    ClientSession(reader, writer) as session,
                ):
                    await check_session(session, tools, set())
                    assert session_id() is None
                assert runner.started and not task.done()
                assert mcp_server.state is state
                assert state._browser is None and state._db is None
        finally:
            runner.should_exit = True
            await asyncio.wait_for(task, timeout=10)
        assert not runner.server_state.connections
        assert not runner.server_state.tasks
        assert sock.fileno() == -1
    assert not list(tmp_path.iterdir())
    assert not [r for r in caplog.records if r.levelno >= logging.ERROR or r.exc_info]


@pytest.mark.asyncio
async def test_local_state(state: mcp_server._State, tmp_path: Path) -> None:
    settings = {"cookies_path": "custom.json"}
    (tmp_path / "config.json").write_text(json.dumps(settings), encoding="utf-8")
    (tmp_path / "custom.json").write_text("[]", encoding="utf-8")
    assert json.loads(await mcp_server.get_config()) == settings
    assert json.loads(await mcp_server.get_cookie_summary()) == []
    assert json.loads(await mcp_server.delete_cookies())["deleted"]
    assert not (tmp_path / "custom.json").exists()
    assert Path(state.db.db_path) == tmp_path / "zhihu_activities.db"
    await state.shutdown()
    assert state._browser is None and state._db is None


def test_cli(
    state: mcp_server._State, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("os.umask", lambda mask: 0)
    monkeypatch.setenv("ZHIHU_MCP_PORT", "8001")
    monkeypatch.delenv("ZHIHU_MCP_HOST", raising=False)
    monkeypatch.setattr(sys, "argv", ["zhihu-mcp-serve"])
    defaults = mcp_server.parse_args(http=True)
    assert defaults.host == "127.0.0.1" and defaults.port == 8001
    assert not defaults.interactive_login
    target = tmp_path / "child"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "zhihu-mcp-serve",
            "--state-dir",
            str(target),
            "--port",
            "8002",
            "--interactive-login",
        ],
    )
    args = mcp_server.parse_args(http=True)
    assert args.port == 8002 and args.interactive_login
    assert state_dir() == target and target.is_dir()
    monkeypatch.setenv("ZHIHU_MCP_HOST", "0.0.0.0")
    with pytest.raises(SystemExit):
        mcp_server.parse_args(http=True)


@pytest.mark.asyncio
async def test_manual_login_opt_in(
    state: mcp_server._State, monkeypatch: pytest.MonkeyPatch
) -> None:
    session = AsyncMock(
        side_effect=[{"logged_in": flag} for flag in [False, False, False, True]]
    )
    monkeypatch.setattr(http_server, "_session_info", session)
    launch = AsyncMock()
    monkeypatch.setattr(state, "ensure_browser", launch)
    assert json.loads(await http_server._login_status(False))["browser"] == "headless"
    assert json.loads(await http_server._login_status(True))["browser"] == "visible"
    assert json.loads(await http_server._login_status(True))["browser"] == "headless"
    launch.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error", ["Target has been closed", "Execution context was destroyed"]
)
async def test_interrupted_read(state: mcp_server._State, error: str) -> None:
    call = AsyncMock(return_value=json.dumps({"error": error}))
    wrapped = http_server._serialize(call, asyncio.Lock())
    assert json.loads(await wrapped())["error"] == error
    assert call.await_count == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("fallback", [False, True])
async def test_browser_options(
    state: mcp_server._State,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    fallback: bool,
) -> None:
    driver = MagicMock()
    chromium = driver.chromium
    chromium.launch_persistent_context = AsyncMock()
    chromium.launch = AsyncMock()
    if fallback:
        chromium.launch_persistent_context.side_effect = PlaywrightError("unavailable")
    factory = MagicMock()
    factory.return_value.start = AsyncMock(return_value=driver)
    driver.stop = AsyncMock()
    monkeypatch.setattr("zhihu_mcp.browser.manager.async_playwright", factory)
    settings = state.config
    settings.browser.headless = not fallback
    browser = BrowserManager(settings.browser, settings.cookies_path)
    await browser.start()
    try:
        assert chromium.launch_persistent_context.await_args is not None
        options = chromium.launch_persistent_context.await_args.kwargs
        assert options["user_data_dir"] == str(tmp_path / "zhihu-profile")
        assert options["channel"] == "chromium" and options["headless"] is not fallback
        assert options["chromium_sandbox"] is True
        assert "--no-sandbox" not in options["args"]
        assert not options.get("ignore_https_errors", False)
        if fallback:
            assert chromium.launch.await_args is not None
            options = chromium.launch.await_args.kwargs
            assert options["channel"] == "chromium" and options["headless"] is False
            assert options["chromium_sandbox"] is True
            assert "--no-sandbox" not in options["args"]
            context = chromium.launch.return_value.new_context
            context.assert_awaited_once()
            assert not context.await_args.kwargs.get("ignore_https_errors", False)
        else:
            chromium.launch.assert_not_called()
    finally:
        await browser.close()
    driver.stop.assert_awaited_once()


@pytest.mark.parametrize(
    "url",
    [
        "https://www.zhihu.com/question/42",
        "https://zhihu.com/question/42/",
        "https://www.zhihu.com:443/question/42/answer/9007199254740993123?x=1#top",
        "https://ZHUANLAN.zhihu.com/p/123/?from=share#comments",
    ],
)
def test_comment_urls(url: str) -> None:
    validate_comment_url(url)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "url",
    [
        "http://www.zhihu.com/question/42",
        "https://www.zhihu.com.example.org/question/42",
        "https://www.zhihu.com@127.0.0.1/question/42",
        "https://example.org@www.zhihu.com/question/42",
        "https://www.zhihu.com:444/question/42",
        "https://www.zhihu.com:/question/42",
        "https://www.zhihu.com:bad/question/42",
        "https://[::1/question/42",
        "https://www.zhih\nu.com/question/42",
        "https://example.org\\@www.zhihu.com/question/42",
        "https://www.zhihu.com/question/42/../people/43",
        "https://www.zhihu.com/question/42/answer/",
        "https://www.zhihu.com/question/42%2Fanswer%2F43",
        "https://www.zhihu.com/question/42?bad=%xx",
        "https://zhuanlan.zhihu.com/question/42",
        "https://www.zhihu.com/p/42",
        "file:///question/42",
        "//www.zhihu.com/question/42",
        "",
    ],
)
async def test_invalid_comments_never_navigate(
    state: mcp_server._State, monkeypatch: pytest.MonkeyPatch, url: str
) -> None:
    launch = AsyncMock()
    monkeypatch.setattr(state, "ensure_browser", launch)
    assert set(json.loads(await mcp_server.get_comments(url))) == {"error"}
    launch.assert_not_awaited()

    browser = ZhihuScraper(MagicMock())
    alternate = PinchtabScraper("http://127.0.0.1")
    navigate = AsyncMock()
    monkeypatch.setattr(browser, "_navigate", navigate)
    monkeypatch.setattr(alternate, "_navigate_and_evaluate", navigate)
    for scraper in (browser, alternate):
        with pytest.raises(ValueError):
            await scraper.get_comments(url)
    navigate.assert_not_awaited()
