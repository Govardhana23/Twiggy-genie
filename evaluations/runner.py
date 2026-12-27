"""Reproducible 40-intent end-to-end evaluation runner for Twiggy Genie."""
from __future__ import annotations

import json
import sys
from pathlib import Path

from fastapi.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.app.db.database import SessionLocal
from backend.app.main import app
from backend.app.models.user import User
from evaluations.metrics import evaluate_intent_result

INTENTS_PATH = ROOT_DIR / "dataset" / "raw" / "intents.json"
REPORTS_DIR = ROOT_DIR / "evaluations" / "reports"


def run_evaluation(limit: int = 40, use_llm: bool = False) -> dict:
    with open(INTENTS_PATH, encoding="utf-8") as f:
        intents = json.load(f)[:limit]

    results: list[dict] = []
    with TestClient(app) as client:
        db = SessionLocal()
        try:
            for intent in intents:
                prof = intent["profile"]
                email = f"eval_intent_{intent['id']}@example.com"
                tok_res = client.post(
                    "/api/auth/test-token",
                    json={
                        "email": email,
                        "name": f"Eval {intent['id']}",
                        "diet": prof["diet"],
                        "allergens": prof.get("allergens", []),
                        "city": prof["city"],
                        "address": f"Central {prof['city']}",
                        "budget": prof.get("budget"),
                    },
                )
                assert tok_res.status_code == 200, tok_res.text
                token = tok_res.json()["access_token"]
                headers = {"Authorization": f"Bearer {token}"}
                client.delete("/api/cart", headers=headers)

                chat_res = client.post(
                    "/api/agent/chat",
                    headers=headers,
                    json={
                        "message": intent["text"],
                        "session_id": f"eval_{intent['id']}",
                        "use_llm": use_llm,
                    },
                )
                assert chat_res.status_code == 200, chat_res.text
                user = db.query(User).filter(User.email == email).first()
                ev = evaluate_intent_result(intent, chat_res.json(), db, user)
                results.append(ev)
        finally:
            db.close()

    total = len(results)
    passed = sum(1 for r in results if r["passed"])
    violations = sum(len(r["violations"]) for r in results)
    avg_latency = round(sum(r["latency_ms"] for r in results) / max(1, total), 2)
    avg_tools = round(sum(r["tool_calls"] for r in results) / max(1, total), 2)
    total_cost = round(sum(r["estimated_cost_usd"] for r in results), 6)

    summary = {
        "total_intents": total,
        "passed": passed,
        "failed": total - passed,
        "pass_rate_pct": round((passed / max(1, total)) * 100, 2),
        "total_constraint_violations": violations,
        "avg_latency_ms": avg_latency,
        "avg_tool_calls": avg_tools,
        "total_estimated_cost_usd": total_cost,
        "use_llm": use_llm,
        "results": results,
    }

    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    with open(REPORTS_DIR / "eval_report.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    md_lines = [
        "# Twiggy Genie Evaluation Report",
        "",
        f"- **Total Intents Evaluated**: {total}",
        f"- **Passed**: {passed} ({summary['pass_rate_pct']}%)",
        f"- **Failed**: {total - passed}",
        f"- **Constraint Violations**: {violations}",
        f"- **Average Latency**: {avg_latency} ms",
        f"- **Average Tool Calls**: {avg_tools}",
        f"- **Total Estimated LLM Cost**: ${total_cost}",
        "",
        "| ID | City | Diet | Passed | Tool Calls | Latency (ms) | Violations |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in results:
        v_str = ", ".join(r["violations"]) if r["violations"] else "None"
        md_lines.append(
            f"| {r['intent_id']} | {r['city']} | {r['diet']} | {r['passed']} | {r['tool_calls']} | {r['latency_ms']} | {v_str} |"
        )
    with open(REPORTS_DIR / "eval_report.md", "w", encoding="utf-8") as f:
        f.write("\n".join(md_lines))

    return summary


if __name__ == "__main__":
    report = run_evaluation(limit=40, use_llm=False)
    print(json.dumps({k: v for k, v in report.items() if k != "results"}, indent=2))
