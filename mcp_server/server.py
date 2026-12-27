"""Twiggy Genie MCP Server (Streamable HTTP transport + Bearer Auth)."""
from __future__ import annotations

import json
import uuid
from typing import Any

from fastapi import APIRouter, Depends, FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from backend.app.db.database import get_db
from backend.app.models.user import User
from mcp_server.auth.bearer import get_mcp_user
from mcp_server.tools.registry import execute_mcp_tool, list_tool_definitions

PROTOCOL_VERSION = "2025-03-26"

mcp_router = APIRouter()


def _jsonrpc_result(req_id: Any, result: Any, session_id: str | None = None) -> JSONResponse:
    headers = {"Mcp-Session-Id": session_id} if session_id else {}
    return JSONResponse(
        content={"jsonrpc": "2.0", "id": req_id, "result": result},
        headers=headers,
    )


def _jsonrpc_error(req_id: Any, code: int, message: str, data: Any = None) -> JSONResponse:
    err: dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        err["data"] = data
    return JSONResponse(content={"jsonrpc": "2.0", "id": req_id, "error": err})


@mcp_router.get("/health")
def mcp_health():
    return {"status": "ok", "service": "twiggy-genie-mcp", "tools_count": len(list_tool_definitions())}


@mcp_router.post("/mcp")
async def mcp_streamable_http(
    request: Request,
    current_user: User = Depends(get_mcp_user),
    db: Session = Depends(get_db),
):
    try:
        body = await request.json()
    except Exception:
        return _jsonrpc_error(None, -32700, "Parse error: invalid JSON")

    session_id = request.headers.get("Mcp-Session-Id") or f"mcp_{uuid.uuid4().hex[:12]}"
    method = body.get("method")
    req_id = body.get("id")
    params = body.get("params") or {}

    if method == "initialize":
        return _jsonrpc_result(
            req_id,
            {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "twiggy-genie-mcp", "version": "1.0.0"},
            },
            session_id=session_id,
        )

    if method in ("notifications/initialized", "notifications/cancelled"):
        return Response(status_code=202, headers={"Mcp-Session-Id": session_id})

    if method == "ping":
        return _jsonrpc_result(req_id, {}, session_id=session_id)

    if method == "tools/list":
        return _jsonrpc_result(req_id, {"tools": list_tool_definitions()}, session_id=session_id)

    if method == "tools/call":
        tool_name = params.get("name")
        arguments = params.get("arguments") or {}
        if not tool_name:
            return _jsonrpc_error(req_id, -32602, "Missing params.name")

        outcome = execute_mcp_tool(db=db, user=current_user, name=tool_name, arguments=arguments)
        if outcome["isError"]:
            return _jsonrpc_result(
                req_id,
                {
                    "content": [{"type": "text", "text": json.dumps(outcome["error"], ensure_ascii=False)}],
                    "structuredContent": outcome["error"],
                    "isError": True,
                },
                session_id=session_id,
            )
        return _jsonrpc_result(
            req_id,
            {
                "content": [{"type": "text", "text": json.dumps(outcome["data"], ensure_ascii=False)}],
                "structuredContent": outcome["data"],
                "isError": False,
            },
            session_id=session_id,
        )

    return _jsonrpc_error(req_id, -32601, f"Method not found: {method}")


@mcp_router.get("/mcp")
async def mcp_get_info(current_user: User = Depends(get_mcp_user)):
    return {
        "server": "twiggy-genie-mcp",
        "transport": "streamable-http",
        "protocolVersion": PROTOCOL_VERSION,
        "authenticated_user": current_user.email,
        "tools": [t["name"] for t in list_tool_definitions()],
    }


@mcp_router.delete("/mcp")
async def mcp_delete_session(current_user: User = Depends(get_mcp_user)):
    return Response(status_code=204)


def create_mcp_app() -> FastAPI:
    app = FastAPI(title="Twiggy Genie MCP Server", version="1.0.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(mcp_router)
    return app


app = create_mcp_app()
