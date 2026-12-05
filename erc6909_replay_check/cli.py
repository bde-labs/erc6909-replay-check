from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Sequence
from .formatter import format_report
from .models import InputError, ReplayConfig
from .replay import replay_json

def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Replay saved ERC-6909 logs offline")
    parser.add_argument("--start-state")
    parser.add_argument("--precedence", choices=("operator", "allowance", "either"), default="either")
    parser.add_argument("--zero-receiver", choices=("burn", "credit"), default="burn")
    parser.add_argument("--burn-from", choices=("spends", "free"), default="free")
    parser.add_argument("logs")
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code)
    try:
        logs = Path(args.logs).read_text(encoding="utf-8")
        start = Path(args.start_state).read_text(encoding="utf-8") if args.start_state is not None else None
        outcome = replay_json(logs, start_state_json=start, config=ReplayConfig(args.precedence, args.zero_receiver, args.burn_from))
    except (OSError, UnicodeDecodeError, InputError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(format_report(outcome), end="")
    return 1 if outcome.findings else 0
