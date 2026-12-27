import json
from typing import Any
from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from agent.graph.genie import run_genie_turn
from backend.app.db.database import get_db
from backend.app.models.user import User
from backend.app.security.auth import get_current_user

router = APIRouter(prefix="/api/agent", tags=["agent"])


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    session_id: str = "default"
    use_llm: bool = True


class ChatResponse(BaseModel):
    reply: str
    traces: list[dict[str, Any]]
    needs_confirmation: bool
    requires_high_value_confirm: bool
    confirmation_id: str | None = None
    model_used: str
    latency_ms: float
    estimated_cost_usd: float


@router.post("/chat", response_model=ChatResponse)
def chat_sync(
    payload: ChatRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    res = run_genie_turn(
        db=db,
        user=current_user,
        message=payload.message,
        session_id=payload.session_id,
        use_llm=payload.use_llm,
    )
    return ChatResponse(
        reply=res.reply,
        traces=res.traces,
        needs_confirmation=res.needs_confirmation,
        requires_high_value_confirm=res.requires_high_value_confirm,
        confirmation_id=res.confirmation_id,
        model_used=res.model_used,
        latency_ms=res.latency_ms,
        estimated_cost_usd=res.estimated_cost_usd,
    )


@router.post("/chat/stream")
def chat_stream(
    payload: ChatRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    res = run_genie_turn(
        db=db,
        user=current_user,
        message=payload.message,
        session_id=payload.session_id,
        use_llm=payload.use_llm,
    )

    def event_generator():
        for trace in res.traces:
            yield f"event: tool_trace\ndata: {json.dumps(trace, ensure_ascii=False)}\n\n"
        # Stream reply tokens in small chunks for live UI rendering
        words = res.reply.split(" ")
        for i in range(0, len(words), 4):
            chunk = " ".join(words[i : i + 4]) + (" " if i + 4 < len(words) else "")
            yield f"event: token\ndata: {json.dumps({'text': chunk}, ensure_ascii=False)}\n\n"
        yield (
            "event: done\ndata: "
            + json.dumps(
                {
                    "needs_confirmation": res.needs_confirmation,
                    "requires_high_value_confirm": res.requires_high_value_confirm,
                    "confirmation_id": res.confirmation_id,
                    "model_used": res.model_used,
                    "latency_ms": res.latency_ms,
                    "estimated_cost_usd": res.estimated_cost_usd,
                },
                ensure_ascii=False,
            )
            + "\n\n"
        )

    return StreamingResponse(event_generator(), media_type="text/event-stream")
