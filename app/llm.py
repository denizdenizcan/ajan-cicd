"""Yerelde çalışan Ollama modeline istek gönderir."""
import os

import requests

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")


def ask_ollama(model: str, system_prompt: str, user_message: str, temperature: float = 0.2) -> str:
    resp = requests.post(
        f"{OLLAMA_URL}/api/chat",
        json={
            "model": model,
            "stream": False,
            "options": {"temperature": temperature},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_message},
            ],
        },
        timeout=120,
    )
    resp.raise_for_status()
    return resp.json()["message"]["content"]
