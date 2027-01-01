"""Browser lifecycle manager with Playwright persistent context and stealth."""

import asyncio
import json
import logging
import os
import sys
from pathlib import Path

from playwright.async_api import (
    Browser,
    BrowserContext,
    Page,
    Playwright,
    async_playwright,
)
from playwright.async_api import (
    Error as PlaywrightError,
)

from zhihu_mcp.config import BrowserConfig

from .stealth import ADVANCED_STEALTH_SCRIPT, STEALTH_SCRIPT

logger = logging.getLogger(__name__)


class BrowserManager:
    """Manages Playwright browser with persistent context for Zhihu interaction.

    Mirrors the architecture of xiaohongshu-mcp's browser.NewBrowser():
    - Creates browser instance with cookie loading
    - Provides pages for actions to use
    - Handles cleanup on close

    Incorporates zhihu_monitor's stealth and anti-bot evasion.
    """

    def __init__(
        self, config: BrowserConfig, cookies_path: str = "cookies.json"
    ) -> None:
        self.config = config
        self.cookies_path = cookies_path
        self.playwright: Playwright | None = None
        self.browser: Browser | None = None
        self.context: BrowserContext | None = None
        self._is_persistent = False

    async def start(self) -> "BrowserManager":
        """Start browser, inject stealth scripts, load cookies.

        Returns self for chaining. After start(), use new_page() to get pages.
        """
        if sys.platform == "darwin":
            os.environ.setdefault("TMPDIR", "/tmp")
        Path(self.config.user_data_dir).mkdir(mode=0o700, parents=True, exist_ok=True)
        Path(self.cookies_path).parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.playwright = await async_playwright().start()

        # Try persistent context first, fall back to non-persistent
        try:
            self.context = await self._launch_persistent(self.playwright)
        except PlaywrightError as e:
            logger.warning(
                f"Persistent context failed ({e}), falling back to non-persistent"
            )
            self.context = await self._launch_non_persistent(self.playwright)

        # Inject stealth scripts
        await self.context.add_init_script(STEALTH_SCRIPT)
        if self.config.stealth_level == "advanced":
            logger.info("Injecting advanced stealth script")
            await self.context.add_init_script(ADVANCED_STEALTH_SCRIPT)

        # Load cookies from file
        await self._load_cookies(self.context)

        return self

    async def _launch_persistent(self, playwright: Playwright) -> BrowserContext:
        """Launch persistent browser context (preserves session across runs)."""
        user_data_dir = Path(self.config.user_data_dir)

        context = await playwright.chromium.launch_persistent_context(
            channel="chromium",
            chromium_sandbox=True,
            headless=self.config.headless,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--window-size=1920,1080",
            ],
            user_data_dir=str(user_data_dir),
            viewport={
                "width": self.config.viewport.width,
                "height": self.config.viewport.height,
            },
            user_agent=self.config.user_agent,
            ignore_default_args=["--enable-automation"],
        )
        self._is_persistent = True
        return context

    async def _launch_non_persistent(self, playwright: Playwright) -> BrowserContext:
        """Launch non-persistent browser context (fallback)."""
        self.browser = await playwright.chromium.launch(
            channel="chromium",
            chromium_sandbox=True,
            headless=self.config.headless,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--window-size=1920,1080",
            ],
            ignore_default_args=["--enable-automation"],
        )
        self._is_persistent = False
        return await self.browser.new_context(
            viewport={
                "width": self.config.viewport.width,
                "height": self.config.viewport.height,
            },
            user_agent=self.config.user_agent,
        )

    async def _load_cookies(self, context: BrowserContext) -> None:
        """Load cookies from JSON file into browser context.

        Mirrors xiaohongshu-mcp's browser.go cookie loading:
        reads cookies.json and injects into context.
        """
        cookie_path = Path(self.cookies_path)
        if not cookie_path.exists():
            logger.debug(f"No cookie file found at {cookie_path}")
            return

        try:
            cookies = json.loads(
                await asyncio.to_thread(cookie_path.read_text, encoding="utf-8")
            )

            if isinstance(cookies, list) and cookies:
                await context.add_cookies(cookies)
                logger.info(f"Loaded {len(cookies)} cookies from {cookie_path}")
            else:
                logger.debug("Cookie file is empty or not a list")
        except (PlaywrightError, OSError, ValueError, TypeError) as e:
            logger.warning(f"Failed to load cookies from {cookie_path}: {e}")

    async def new_page(self) -> Page:
        """Create a new page in the browser context.

        Mirrors xiaohongshu-mcp's browser.NewPage().
        """
        if not self.context:
            raise RuntimeError("Browser not started. Call start() first.")
        return await self.context.new_page()

    async def save_cookies(self) -> None:
        """Save current context cookies to file.

        Mirrors xiaohongshu-mcp's saveCookies() function:
        extracts all cookies from browser and writes to cookies.json.
        """
        if not self.context:
            return

        try:
            all_cookies = await self.context.cookies()
            # Filter to zhihu-related cookies
            zhihu_cookies = [c for c in all_cookies if "zhihu" in c.get("domain", "")]

            if not zhihu_cookies:
                logger.debug("No Zhihu cookies to save")
                return

            save_list = []
            for c in zhihu_cookies:
                save_list.append(
                    {
                        "name": c["name"],
                        "value": c["value"],
                        "domain": c["domain"],
                        "path": c.get("path", "/"),
                        "expires": c.get("expires", -1),
                        "httpOnly": c.get("httpOnly", False),
                        "secure": c.get("secure", False),
                        "sameSite": c.get("sameSite", "Lax"),
                    }
                )

            await asyncio.to_thread(
                Path(self.cookies_path).write_text,
                json.dumps(save_list, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )

            logger.info(f"Saved {len(save_list)} cookies to {self.cookies_path}")
        except (PlaywrightError, OSError, ValueError, TypeError) as e:
            logger.warning(f"Failed to save cookies: {e}")

    async def warmup_session(self, page: Page) -> None:
        """Visit the homepage once and leave any verification to the user."""
        try:
            logger.info("Warming up session via homepage visit...")
            await page.goto(
                "https://www.zhihu.com",
                wait_until="domcontentloaded",
                timeout=30000,
            )
            await asyncio.sleep(2)

            current_url = page.url
            title = await page.title()

            if "unhuman" in current_url or "安全验证" in title:
                logger.warning("Security challenge detected during warmup")
                return
            logger.info(f"Warmup complete: title='{title[:50]}'")
        except PlaywrightError as e:
            logger.warning(f"Warmup failed (non-fatal): {e}")

    async def close(self) -> None:
        """Close browser and cleanup.

        Mirrors xiaohongshu-mcp's defer b.Close() / page.Close() pattern.
        """
        try:
            if self.context:
                await self.context.close()
        except PlaywrightError as exc:
            logger.debug("Browser cleanup failed: %s", exc)
        try:
            if self.browser:
                await self.browser.close()
        except PlaywrightError as exc:
            logger.debug("Browser cleanup failed: %s", exc)
        if self.playwright:
            await self.playwright.stop()
