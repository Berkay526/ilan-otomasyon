"""Durum dosyası (data/state.json): görülen ilanlar ve kaynak sağlığı."""
from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def parse_iso(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        return datetime.fromisoformat(s)
    except ValueError:
        return None


def load(path: Path) -> dict:
    if path.exists():
        with path.open(encoding="utf-8") as f:
            st = json.load(f)
    else:
        st = {}
    st.setdefault("version", 1)
    st.setdefault("items", {})
    st.setdefault("sources", {})
    return st


def save(state: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=1, sort_keys=True)
    os.replace(tmp, path)


def prune(state: dict, stale_days: int, news_keep_days: int) -> int:
    """Uzun süredir görünmeyen kapanmış ilanları ve eski haberleri siler."""
    now = datetime.now(timezone.utc)
    drop = []
    for iid, it in state["items"].items():
        if it.get("kind") == "news":
            t = parse_iso(it.get("first_seen"))
            if t and now - t > timedelta(days=news_keep_days):
                drop.append(iid)
        elif not it.get("active"):
            t = parse_iso(it.get("last_seen"))
            if t and now - t > timedelta(days=stale_days):
                drop.append(iid)
    for iid in drop:
        del state["items"][iid]
    return len(drop)
