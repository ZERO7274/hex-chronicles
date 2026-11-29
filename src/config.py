"""설정 파일(TOML) 로더."""
from __future__ import annotations

import copy
import tomllib
from pathlib import Path

DEFAULT_PATH = Path(__file__).resolve().parent.parent / "config" / "default.toml"


def _deep_merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = value
    return out


def load_config(path: str | Path | None = None, overrides: dict | None = None) -> dict:
    """기본 설정을 읽고, path(추가 TOML)와 overrides(dict)를 차례로 덮어쓴다."""
    with open(DEFAULT_PATH, "rb") as f:
        cfg = tomllib.load(f)
    if path is not None:
        with open(path, "rb") as f:
            cfg = _deep_merge(cfg, tomllib.load(f))
    if overrides:
        cfg = _deep_merge(cfg, overrides)
    return cfg
