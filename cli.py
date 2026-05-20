#!/usr/bin/env python3
"""CLI entry point — same pipeline as POST /api/ask."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent / "backend"
sys.path.insert(0, str(BACKEND))

from team_activity_monitor.service import create_question_service  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Ask the Team Activity Monitor a question (no HTTP server).")
    parser.add_argument("question", nargs="?", help="Natural-language question")
    parser.add_argument("--json", action="store_true", help="Print full JSON response")
    parser.add_argument("--conversation-id", dest="conversation_id", help="Session id for follow-ups")
    args = parser.parse_args()
    if not args.question:
        parser.error("question is required")
    service = create_question_service()
    status, body = service.run_question(args.question, conversation_id=args.conversation_id)
    if args.json:
        print(json.dumps(body, indent=2))
    else:
        print(body.get("answer", body))
    return 0 if status < 400 else 1


if __name__ == "__main__":
    raise SystemExit(main())
