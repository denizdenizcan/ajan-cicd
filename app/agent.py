"""E-ticaret müşteri destek ajanı.

Akış: mesajdaki sipariş numarasını bul -> örnek veriden sipariş bilgisini çek
-> bilgiyi prompta ekleyip dil modeline sor.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

from app.llm import ask_ollama
from app.registry import ROOT, active_release

ORDERS = json.loads((ROOT / "data" / "orders.json").read_text(encoding="utf-8"))


def find_order_id(message: str) -> str | None:
    match = re.search(r"\b(\d{4})\b", message)
    return match.group(1) if match else None


def lookup_order(order_id: str | None) -> dict | None:
    if order_id is None:
        return None
    return ORDERS.get(order_id)


def build_user_message(message: str, order_id: str | None, order: dict | None) -> str:
    if order_id and order:
        context = f"Sipariş {order_id} bilgisi: {json.dumps(order, ensure_ascii=False)}"
    elif order_id:
        context = f"Sipariş {order_id} sistemde bulunamadı."
    else:
        context = "Mesajda sipariş numarası yok."
    return f"{context}\n\nMüşteri mesajı: {message}"


def answer(message: str, llm=ask_ollama, release: dict | None = None) -> dict:
    rel = release or active_release()
    order_id = find_order_id(message)
    order = lookup_order(order_id)
    start = time.perf_counter()
    reply = llm(rel["model"], rel["system_prompt"], build_user_message(message, order_id, order), rel["temperature"])
    elapsed_ms = round((time.perf_counter() - start) * 1000)
    return {
        "reply": reply,
        "order_id": order_id,
        "order_found": order is not None,
        "release": rel["release"],
        "model": rel["model"],
        "agent_version": rel["agent_version"],
        "latency_ms": elapsed_ms,
    }
