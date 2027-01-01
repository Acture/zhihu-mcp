"""Exercise both real DOM extraction paths in a disposable offline browser."""

from collections.abc import AsyncIterator
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio
from playwright.async_api import Page, Route, async_playwright

from zhihu_mcp.backend.pinchtab import PinchtabScraper
from zhihu_mcp.scraper import ZhihuScraper

BIG = "9007199254740993123"
QUOTE = '<p><a href="/question/42/answer/99">引用</a></p>'


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def page() -> AsyncIterator[Page]:
    async def fixture(route: Route) -> None:
        await route.fulfill(content_type="text/html", body="<html></html>")

    async with async_playwright() as driver:
        browser = await driver.chromium.launch(headless=True, chromium_sandbox=True)
        try:
            tab = await browser.new_page(offline=True)
            await tab.route("**/*", fixture)
            await tab.goto("http://127.0.0.1/question/42")
            yield tab
        finally:
            await browser.close()


def answer(metadata: str = "", zop: str = "", body: str = QUOTE) -> str:
    return f"""
        <div class="List-item">
          <div class="ContentItem AnswerItem" data-zop='{zop}'>
            <div class="AuthorInfo-content"><a class="UserLink-link">作者</a></div>
            <div class="RichContent-inner"><div class="RichText">{body}</div></div>
            {metadata}
          </div>
        </div>"""


async def extract(
    page: Page, monkeypatch: pytest.MonkeyPatch, question: str = "42"
) -> list[dict]:
    scraper = ZhihuScraper(page)
    monkeypatch.setattr(scraper, "_navigate", AsyncMock())
    detail = await scraper.get_question_detail(question)

    async def evaluate(url: str, expression: str) -> dict:
        return await page.evaluate(expression)

    alternate = PinchtabScraper("http://127.0.0.1")
    monkeypatch.setattr(alternate, "_navigate_and_evaluate", evaluate)
    other = await alternate.get_question_detail(question)
    for item, peer in zip(detail["answers"], other["answers"], strict=True):
        assert item["author"] == "作者"
        assert "zop" not in item and "permalinks" not in item
        assert peer == {k: v for k, v in item.items() if k != "url"}
        if "answer_id" in item:
            assert (
                item["url"]
                == f"https://www.zhihu.com/question/42/answer/{item['answer_id']}"
            )
        else:
            assert "url" not in item
    return detail["answers"]


@pytest.mark.asyncio(loop_scope="module")
async def test_multiple_answers(page: Page, monkeypatch: pytest.MonkeyPatch) -> None:
    await page.set_content(
        answer(zop=f'{{"itemId":{BIG},"type":"answer"}}')
        + answer(
            '<div class="ContentItem-title"><a href="/question/42/answer/51?x=1#top">标题</a></div>'
        )
        + answer(
            '<div class="ContentItem-time"><a href="https://www.zhihu.com/question/42/answer/52/">时间</a></div>',
            "{bad",
        )
        + answer(
            f'<meta itemprop="url" content="//www.zhihu.com/question/42/answer/{BIG}#top">',
            "{}",
            "正文",
        )
        + answer(body=QUOTE)
    )
    items = await extract(page, monkeypatch)
    assert [i.get("answer_id") for i in items] == [BIG, "51", "52", BIG, None]
    assert "answer_id" not in items[-1]
    assert items[0]["excerpt"] == "引用"
    assert items[3]["excerpt"] == "正文"


@pytest.mark.asyncio(loop_scope="module")
@pytest.mark.parametrize(
    ("zop", "metadata", "expected"),
    [
        (
            '{"itemId":"71"}',
            '<a class="ContentItem-time" href="question/42/answer/71">x</a>',
            "71",
        ),
        (
            '{"itemId":null}',
            '<meta itemprop="url" content="/question/42/answer/72">',
            "72",
        ),
        ('{"itemId":"abc"}', "", None),
        ('{"itemId":true}', "", None),
        ('{"itemId":1.25}', "", None),
        ('{"itemId":1e6}', "", None),
        ('{"itemId":0}', "", None),
        ('{"itemId":77,"type":"article"}', "", None),
        ('{"itemId":77,"questionId":43}', "", None),
        ('{"itemId":77,"itemId":78}', "", None),
        ('{"itemId":"9007199254740993123"}', "", BIG),
        (
            f'{{"itemId":{BIG}}}',
            '<meta itemprop="url" content="/question/42/answer/9007199254740993124">',
            None,
        ),
        (
            f'{{"itemId":{BIG}}}',
            f'<a href="/question/43/answer/{BIG}"><time>时间</time></a>',
            None,
        ),
        (
            "{}",
            f'<a href="/question/42/answer/{BIG}#time"><time>时间</time></a>',
            BIG,
        ),
        ('{"object":{"itemId":77}}', "", None),
        ('{"itemId":77,', "", None),
        ("null", "", None),
        ("[]", "", None),
        ("", '<meta itemprop="url" content="/question/43/answer/73">', None),
        (
            "",
            '<meta itemprop="url" content="https://example.org/question/42/answer/73">',
            None,
        ),
        ("", '<meta itemprop="url" content="/question/42/answer/73junk">', None),
        ("", '<a href="/question/42/answer/73">非元数据</a>', None),
        (
            '{"itemId":75}',
            '<meta itemprop="url" content="/question/42/answer/74">',
            None,
        ),
        (
            "",
            '<meta itemprop="url" content="/question/42/answer/74"><time><a href="/question/42/answer/75">x</a></time>',
            None,
        ),
    ],
)
async def test_evidence(
    page: Page,
    monkeypatch: pytest.MonkeyPatch,
    zop: str,
    metadata: str,
    expected: str | None,
) -> None:
    await page.set_content(answer(metadata, zop))
    (item,) = await extract(page, monkeypatch)
    if expected is None:
        assert "answer_id" not in item
    else:
        assert item["answer_id"] == expected


@pytest.mark.asyncio(loop_scope="module")
async def test_unrelated_subtrees(page: Page, monkeypatch: pytest.MonkeyPatch) -> None:
    fake = '<meta itemprop="url" content="/question/42/answer/81">'
    unrelated = (
        f'<div class="Comments-container">{fake}</div>'
        f'<div class="AdCard">{fake}</div>'
        f'<div class="ContentItem">{fake}</div>'
        f"<blockquote>{fake}</blockquote>" + answer(fake)
    )
    await page.set_content(
        answer(unrelated, body=f'<div class="ContentItem-time">{QUOTE}</div>{fake}')
        + f'<div class="CommentItem">{answer(fake)}</div>'
        + f'<div class="AdvertCard">{answer(fake)}</div>'
    )
    (item,) = await extract(page, monkeypatch)
    assert "answer_id" not in item
    await page.set_content(answer(unrelated, '{"itemId":82}'))
    (item,) = await extract(page, monkeypatch)
    assert item["answer_id"] == "82"
    (item,) = await extract(page, monkeypatch, "43")
    assert "answer_id" not in item


@pytest.mark.asyncio(loop_scope="module")
async def test_metadata_ownership(page: Page, monkeypatch: pytest.MonkeyPatch) -> None:
    link = f'<meta itemprop="url" content="/question/42/answer/{BIG}">'
    nested = (
        f'<div itemscope itemtype="https://schema.org/Person">{link}</div>'
        f'<span itemscope><a class="ContentItem-time" href="/question/42/answer/{BIG}">x</a></span>'
        f'<div class="ad-card">{link}</div>'
        f'<div class="card aD-CaRd">{link}</div>'
        f'<div class="List-item">{link}</div>'
        f'<div data-zop="{{}}">{link}</div>'
        f"<blockquote>{answer(link)}</blockquote>"
    )
    await page.set_content(
        answer(nested)
        + f'<div class="AD-CARD">{answer(link)}</div>'
        + f"""<div class="List-item" data-zop='{{"itemId":{BIG}}}'>
               <a class="UserLink-link">其他条目</a>{link}</div>"""
        + f'<div class="AnswerItem">{answer(link)}</div>'
        + answer(nested, '{"itemId":83}')
        + answer(link, body="正文").replace(
            'class="ContentItem AnswerItem"', 'class="AnswerItem" itemscope'
        )
        + answer(body=f"<q>{link}</q>")
    )
    items = await extract(page, monkeypatch)
    assert [item.get("answer_id") for item in items] == [None, "83", BIG, None]
