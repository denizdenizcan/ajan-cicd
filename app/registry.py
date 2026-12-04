"""Sürüm kaydını (versions.yaml) okur ve aktif release'i döndürür."""
from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent


def load_registry(path: Path = ROOT / "versions.yaml") -> dict:
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def active_release(registry: dict | None = None) -> dict:
    reg = registry or load_registry()
    name = reg["active"]
    release = dict(reg["releases"][name])
    release["release"] = name
    release["system_prompt"] = (ROOT / release["prompt_file"]).read_text(encoding="utf-8")
    return release
