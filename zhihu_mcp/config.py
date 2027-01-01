"""Configuration management for zhihu-mcp."""

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from platformdirs import user_state_path


@dataclass
class Viewport:
    width: int = 1920
    height: int = 1080


@dataclass
class BrowserConfig:
    headless: bool = True
    viewport: Viewport = field(default_factory=Viewport)
    user_agent: str = (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/144.0.0.0 Safari/537.36"
    )
    user_data_dir: str = "./zhihu-profile"
    login_timeout_seconds: int = 120
    chrome_cookie_extraction: bool = True
    stealth_level: str = "advanced"  # "light" or "advanced"
    use_pinchtab: bool = False
    pinchtab_url: str = "http://127.0.0.1:9877"
    pinchtab_profile: str = "zhihu"


@dataclass
class Config:
    browser: BrowserConfig = field(default_factory=BrowserConfig)
    cookies_path: str = "cookies.json"

    @classmethod
    def from_file(cls, path: str | Path) -> "Config":
        path = Path(path)
        if not path.exists():
            raise FileNotFoundError(f"Config file not found: {path}")
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return cls._from_dict(data)

    @classmethod
    def _from_dict(cls, data: dict) -> "Config":
        browser_data = data.get("browser", {})
        viewport_data = browser_data.get("viewport", {})
        browser = BrowserConfig(
            headless=browser_data.get("headless", True),
            viewport=Viewport(
                width=viewport_data.get("width", 1920),
                height=viewport_data.get("height", 1080),
            ),
            user_agent=browser_data.get("user_agent", BrowserConfig.user_agent),
            user_data_dir=browser_data.get("user_data_dir", "./zhihu-profile"),
            login_timeout_seconds=browser_data.get("login_timeout_seconds", 120),
            chrome_cookie_extraction=browser_data.get("chrome_cookie_extraction", True),
            stealth_level=browser_data.get("stealth_level", "advanced"),
            use_pinchtab=browser_data.get("use_pinchtab", False),
            pinchtab_url=browser_data.get("pinchtab_url", "http://127.0.0.1:9877"),
            pinchtab_profile=browser_data.get("pinchtab_profile", "zhihu"),
        )
        return cls(
            browser=browser,
            cookies_path=data.get("cookies_path", "cookies.json"),
        )


def state_dir() -> Path:
    override = os.environ.get("ZHIHU_MCP_STATE_DIR")
    path = (
        Path(override)
        if override is not None
        else user_state_path("zhihu-mcp", appauthor=False)
    )
    if not path.is_absolute():
        raise ValueError("ZHIHU_MCP_STATE_DIR must be an absolute directory")
    return path


def config_file() -> Path:
    root = state_dir()
    override = os.environ.get("ZHIHU_MCP_CONFIG")
    if override:
        return root / override
    primary = root / "config.json"
    legacy = root / "config.yaml"
    return legacy if not primary.exists() and legacy.exists() else primary


def load_config(config_path: str | Path | None = None) -> Config:
    """Resolve runtime paths relative to state, even with an external config."""
    root = state_dir()
    path = Path(config_path) if config_path else config_file()
    if config_path or os.environ.get("ZHIHU_MCP_CONFIG") or path.exists():
        config = Config.from_file(path)
    else:
        config = Config()
    config.cookies_path = str(root / config.cookies_path)
    config.browser.user_data_dir = str(root / config.browser.user_data_dir)
    if "HEADLESS" in os.environ:
        value = os.environ["HEADLESS"].strip().lower()
        if value not in {"true", "false", "1", "0"}:
            raise ValueError("HEADLESS must be true, false, 1 or 0")
        config.browser.headless = value in {"true", "1"}
    return config
