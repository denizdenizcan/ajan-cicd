"""FastAPI uygulaması: /health, /version, /chat uç noktaları."""
import logging

from fastapi import FastAPI
from pydantic import BaseModel

from app.agent import answer
from app.registry import active_release

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("ajan")

app = FastAPI(title="E-ticaret Destek Ajanı")


class ChatRequest(BaseModel):
    message: str


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/version")
def version():
    rel = active_release()
    return {k: rel[k] for k in ("release", "agent_version", "model", "prompt_file", "status")}


@app.post("/chat")
def chat(req: ChatRequest):
    result = answer(req.message)
    log.info("release=%s model=%s latency_ms=%s order_found=%s",
             result["release"], result["model"], result["latency_ms"], result["order_found"])
    return result
