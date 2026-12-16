"""FastAPI 入口：/api/chat SSE 流式对话，并托管 frontend 静态页。"""
import json
import os
import threading

from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from agent import ReadOnlyAgent
from finchirp.config import load_config
from finchirp.llm import LLMError

ROOT = os.environ.get("WEB_AGENT_ROOT") or load_config()["workspace"]
TOKEN = os.environ.get("WEB_AGENT_TOKEN", "")
ORIGINS = [o.strip() for o in os.environ.get("WEB_AGENT_ORIGINS", "*").split(",") if o.strip()]
FRONTEND_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "frontend")

app = FastAPI(title="web_agent")
app.add_middleware(
    CORSMiddleware,
    allow_origins=ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)

_sessions = {}
_lock = threading.Lock()


def _get_agent(session_id):
    with _lock:
        agent = _sessions.get(session_id)
        if agent is None:
            agent = ReadOnlyAgent(ROOT)
            _sessions[session_id] = agent
        return agent


def _check_auth(authorization):
    if TOKEN and authorization != "Bearer " + TOKEN:
        raise HTTPException(status_code=401, detail="invalid token")


def _sse(event, data):
    return "event: %s\ndata: %s\n\n" % (event, json.dumps(data, ensure_ascii=False))


class ChatRequest(BaseModel):
    session_id: str
    message: str


@app.get("/api/health")
def health():
    return {"ok": True, "root": ROOT}


@app.post("/api/chat")
def chat(req: ChatRequest, authorization: str = Header(default="")):
    _check_auth(authorization)
    if not req.message.strip():
        raise HTTPException(status_code=400, detail="empty message")
    agent = _get_agent(req.session_id)

    def gen():
        try:
            for event, data in agent.run(req.message):
                yield _sse(event, data)
        except LLMError as e:
            agent.drop_incomplete_turn()
            yield _sse("error", {"message": "API error: %s" % e})
        except Exception as e:
            agent.drop_incomplete_turn()
            yield _sse("error", {"message": "%s: %s" % (type(e).__name__, e)})

    return StreamingResponse(gen(), media_type="text/event-stream", headers={
        "Cache-Control": "no-cache",
        "X-Accel-Buffering": "no",
    })


@app.post("/api/new")
def new_session(req: ChatRequest, authorization: str = Header(default="")):
    _check_auth(authorization)
    with _lock:
        _sessions.pop(req.session_id, None)
    return {"ok": True}


app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host=os.environ.get("WEB_AGENT_HOST", "127.0.0.1"),
                port=int(os.environ.get("WEB_AGENT_PORT", "8000")))
