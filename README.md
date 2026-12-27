# Twiggy Genie

Full-stack AI food discovery and ordering platform built on the **Twiggy Genie v1** dataset (120 restaurants across 6 cities, 3,000 dishes, 40 evaluation intents), featuring a FastAPI commerce backend, an authenticated Streamable HTTP MCP server, a tool-grounded Genie AI agent, and an interactive web UI.

## Quick Start (Local Python)

```bash
cd twiggy-genie
python -m venv .venv
# Windows: .venv\Scripts\activate
# Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env

# 1. Validate, reconcile JSON/CSV, and import all 120 restaurants & 3,000 dishes
python scripts/import_dataset.py --source json

# 2. Run the test suite (Phases 1-6)
pytest backend/tests -v

# 3. Run the 40-intent evaluation benchmark
python evaluations/runner.py

# 4. Start the backend + web UI (port 8000)
uvicorn backend.app.main:app --host 0.0.0.0 --port 8000

# 5. (Optional) Start standalone MCP server (port 8001)
uvicorn mcp_server.server:app --host 0.0.0.0 --port 8001
```

Open `http://localhost:8000/` in your browser.

## Docker Deployment

```bash
cd twiggy-genie
docker compose up --build
```

- Backend + Web UI + `/mcp`: `http://localhost:8000`
- Standalone MCP Server: `http://localhost:8001/mcp`

## MCP Client Integration (Claude Desktop / MCP Inspector)

1. Obtain a Bearer JWT via `POST /api/auth/register`, `POST /api/auth/login`, or `POST /api/auth/test-token`.
2. Connect your Streamable HTTP MCP client to `http://localhost:8001/mcp` (or `http://localhost:8000/mcp`) with header:
   `Authorization: Bearer <your-jwt-token>`
3. Exposed tools: `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`.
