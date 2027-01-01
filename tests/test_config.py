"""Unit tests for zhihu_mcp.config — no browser or network required."""

import json
from pathlib import Path

import pytest

from zhihu_mcp.config import BrowserConfig, Config, Viewport, load_config, state_dir


def test_browser_config_defaults() -> None:
    config = BrowserConfig()
    assert config.headless is True
    assert config.stealth_level == "advanced"
    assert config.use_pinchtab is False
    assert config.viewport.width == 1920
    assert config.viewport.height == 1080


def test_viewport_defaults() -> None:
    vp = Viewport()
    assert vp.width == 1920
    assert vp.height == 1080


def test_config_defaults(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ZHIHU_MCP_CONFIG", raising=False)
    monkeypatch.delenv("HEADLESS", raising=False)
    monkeypatch.setenv("ZHIHU_MCP_STATE_DIR", str(tmp_path))
    config = load_config()
    assert config.cookies_path == str(tmp_path / "cookies.json")
    assert config.browser.user_data_dir == str(tmp_path / "zhihu-profile")
    assert config.browser.headless
    assert isinstance(config.browser, BrowserConfig)


def test_config_from_dict_full() -> None:
    data = {
        "browser": {
            "headless": False,
            "stealth_level": "light",
            "viewport": {"width": 1280, "height": 720},
            "use_pinchtab": True,
            "pinchtab_url": "http://localhost:9999",
        },
        "cookies_path": "my_cookies.json",
    }
    config = Config._from_dict(data)
    assert config.browser.headless is False
    assert config.browser.stealth_level == "light"
    assert config.browser.viewport.width == 1280
    assert config.browser.viewport.height == 720
    assert config.browser.use_pinchtab is True
    assert config.browser.pinchtab_url == "http://localhost:9999"
    assert config.cookies_path == "my_cookies.json"


def test_config_from_file(tmp_path: Path) -> None:
    config_data = {
        "browser": {"headless": False, "stealth_level": "light"},
        "cookies_path": "test_cookies.json",
    }
    config_file = tmp_path / "config.json"
    config_file.write_text(json.dumps(config_data))

    config = Config.from_file(config_file)
    assert config.browser.headless is False
    assert config.cookies_path == "test_cookies.json"


def test_config_from_file_not_found() -> None:
    with pytest.raises(FileNotFoundError):
        Config.from_file("/nonexistent/path/config.json")


def test_state_paths(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "state"
    config = tmp_path / "custom.json"
    config.write_text(
        json.dumps(
            {
                "cookies_path": "session/cookies.json",
                "browser": {
                    "headless": False,
                    "user_data_dir": str(tmp_path / "external"),
                },
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("ZHIHU_MCP_STATE_DIR", str(root))
    monkeypatch.setenv("ZHIHU_MCP_CONFIG", str(config))
    monkeypatch.delenv("HEADLESS", raising=False)
    settings = load_config()
    assert not settings.browser.headless
    assert settings.browser.user_data_dir == str(tmp_path / "external")
    assert settings.cookies_path == str(root / "session" / "cookies.json")
    monkeypatch.setenv("HEADLESS", "true")
    assert load_config().browser.headless
    monkeypatch.setenv("HEADLESS", "invalid")
    with pytest.raises(ValueError, match="HEADLESS"):
        load_config()


def test_relative_root_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ZHIHU_MCP_STATE_DIR", "relative")
    with pytest.raises(ValueError, match="absolute"):
        state_dir()


def test_platform_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ZHIHU_MCP_STATE_DIR", raising=False)
    assert state_dir().is_absolute()
    assert "zhihu-mcp" in state_dir().parts
