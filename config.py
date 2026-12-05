"""Load settings from config.toml; the file and every key in it are optional."""

import tomllib
from collections.abc import Callable
from dataclasses import dataclass, fields
from functools import cache
from pathlib import Path
from typing import Any

CONFIG_FILE = "config.toml"

StrList = tuple[str, ...]


class ConfigError(ValueError):
    """Raised when config.toml has invalid syntax, unknown keys, or invalid values."""


@dataclass(frozen=True)
class BrowserConfig:
    """[browser] — how Playwright launches the browser and where it starts."""

    channel: str = "msedge"
    viewport_width: int = 1280
    viewport_height: int = 900
    locale: str = "zh-CN"
    launch_args: StrList = ("--disable-blink-features=AutomationControlled",)
    sandbox: bool = True
    start_url: str = "https://comic-growl.com/"
    page_timeout: float = 30.0


@dataclass(frozen=True)
class DownloadConfig:
    """[download] — page image download attempts."""

    retries: int = 3
    retry_delay: float = 0.4
    timeout: float = 20.0


@dataclass(frozen=True)
class PathsConfig:
    """[paths] — default directories, relative to the working directory."""

    profile_dir: str = ".edge-profile"
    cookies_file: str = "cookies.json"
    origin_dir: str = "origin"


@dataclass(frozen=True)
class Config:
    """All settings; each field is one `[section]` of config.toml."""

    browser: BrowserConfig = BrowserConfig()
    download: DownloadConfig = DownloadConfig()
    paths: PathsConfig = PathsConfig()


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


# What each field annotation accepts; numbers must also be positive.
_RULES: dict[Any, tuple[Callable[[Any], bool], str]] = {
    str: (lambda v: isinstance(v, str) and bool(v.strip()), "非空字符串"),
    int: (lambda v: isinstance(v, int) and not isinstance(v, bool) and v > 0, "正整数"),
    float: (lambda v: _is_number(v) and v > 0, "大于 0 的数"),
    StrList: (lambda v: isinstance(v, list) and all(isinstance(i, str) for i in v), "字符串数组"),
    bool: (lambda v: isinstance(v, bool), "true 或 false"),
}


def _build_section(section_cls: type, data: Any, label: str) -> Any:
    """Build one `[label]` section; keys missing from `data` keep their defaults."""
    if data is None:
        return section_cls()
    if not isinstance(data, dict):
        raise ConfigError(f"[{label}] 必须是一个配置段")

    names = [f.name for f in fields(section_cls)]
    unknown = sorted(set(data) - set(names))
    if unknown:
        raise ConfigError(f"[{label}] 中有未知的配置项：{', '.join(unknown)}")

    values: dict[str, Any] = {}
    for f in fields(section_cls):
        value = data.get(f.name)
        if value is None:
            continue
        accepts, expected = _RULES[f.type]
        if not accepts(value):
            raise ConfigError(f"[{label}] {f.name} 必须是{expected}，当前为 {value!r}")
        values[f.name] = tuple(value) if isinstance(value, list) else value
    return section_cls(**values)


def load_config(path: str | Path | None = None) -> Config:
    """Read `path` (default: config.toml next to this file) on top of the built-in defaults."""
    config_path = Path(path) if path is not None else Path(__file__).with_name(CONFIG_FILE)
    try:
        data = tomllib.loads(config_path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return Config()
    except OSError as exc:
        raise ConfigError(f"无法读取 {config_path}：{exc}") from exc
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{config_path} 格式有误：{exc}") from exc

    try:
        unknown = sorted(set(data) - {f.name for f in fields(Config)})
        if unknown:
            raise ConfigError(f"有未知的配置段：{', '.join(unknown)}")
        sections = {f.name: _build_section(f.type, data.get(f.name), f.name) for f in fields(Config)}
    except ConfigError as exc:
        raise ConfigError(f"{config_path}：{exc}") from exc
    return Config(**sections)


@cache
def get_config() -> Config:
    """Load config.toml once and reuse it for the rest of the run."""
    return load_config()
