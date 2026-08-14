from fastapi import FastAPI
from pydantic import BaseModel

from app import process_message


# ============================================================
# MEGATRON API
# ============================================================

app = FastAPI(
    title="Megatron AI API",
    version="1.0.0"
)


# ============================================================
# REQUEST MODEL
# ============================================================

class ChatRequest(BaseModel):

    message: str


# ============================================================
# RESPONSE MODEL
# ============================================================

class ChatResponse(BaseModel):

    reply: str


# ============================================================
# HEALTH CHECK
# ============================================================

@app.get("/")
def root():

    return {
        "status": "online",
        "assistant": "Megatron AI"
    }


# ============================================================
# HEALTH
# ============================================================

@app.get("/health")
def health():

    return {
        "status": "healthy",
        "assistant": "Megatron AI"
    }


# ============================================================
# CHAT
# ============================================================

@app.post(
    "/chat",
    response_model=ChatResponse
)
def chat(
    request: ChatRequest
):

    reply = process_message(
        request.message
    )

    if reply is None:

        reply = "Megatron session ended."

    return ChatResponse(
        reply=reply
    )