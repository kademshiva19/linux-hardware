import os
import uuid
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel
from assistant import HardwareAssistant

app = FastAPI(title="Linux Hardware Q&A Assistant")
templates = Jinja2Templates(directory="templates")
assistant = HardwareAssistant()
sessions = {}

class ChatRequest(BaseModel):
    message: str
    session_id: str | None = None

@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})

@app.post("/api/chat")
async def chat(payload: ChatRequest):
    session_id = payload.session_id or str(uuid.uuid4())
    history = sessions.setdefault(session_id, [])
    answer = assistant.answer(payload.message, history)
    history.append({"role": "user", "content": payload.message})
    history.append({"role": "assistant", "content": answer})
    # Keep the latest context bounded.
    sessions[session_id] = history[-12:]
    return {"session_id": session_id, "answer": answer}

@app.get("/api/health")
async def health():
    return {"status": "ok", "llm_enabled": bool(os.getenv("OPENAI_API_KEY"))}
