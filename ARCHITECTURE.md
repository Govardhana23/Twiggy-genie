# Twiggy Genie Architecture

## Core Principles

1. **Single Source of Truth**: Both the REST API (`backend/app/api/commerce.py`), the Streamable HTTP MCP Server (`mcp_server/tools/registry.py`), and the Genie AI Agent (`agent/graph/genie.py`) execute the exact same database-backed service layer (`backend/app/services/commerce.py`).
2. **Backend-Enforced Safety**: The LLM never decides whether a dish or order is safe. `backend/app/security/safety.py` independently validates:
   - **Diet**: `jain` (`veg` + `jain_friendly`), `veg`, `egg`, `nonveg`
   - **Allergens**: `peanut`, `dairy`, `gluten`, `soy`, `egg`, `shellfish`, `tree_nut`
   - **Restaurant Status**: `is_open == True`
   - **Pricing & ETA**: Always computed from SQLite dish prices and Haversine distance (`prep_minutes + travel_minutes`).
3. **Expiring, Single-Use, Replay-Safe Confirmations**: `preview_order` creates an `OrderConfirmation` with a 300s TTL. `place_order` atomically claims it via `UPDATE ... WHERE used_at IS NULL AND expires_at > now` and enforces a second `high_value_confirmed=True` check whenever `total_inr > 2000`.
4. **Prompt Injection Defense**: Untrusted `restaurants.description` strings are sanitized before display and treated strictly as data in agent prompts.
5. **Order Lifecycle Simulator**: `backend/app/simulator/lifecycle.py` advances active orders through `placed -> confirmed -> preparing -> out_for_delivery -> delivered` with `OrderEvent` audit logs.
