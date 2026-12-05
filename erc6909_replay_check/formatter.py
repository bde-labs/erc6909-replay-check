from __future__ import annotations

from .models import ReplayOutcome

def format_report(outcome: ReplayOutcome) -> str:
    lines = outcome.findings + outcome.infos
    for (account, token), amount in sorted(outcome.balances.items()):
        if amount > 0:
            lines.append(f"state: balance account={account} id={token} amount={amount}")
    for (owner, spender, token), values in sorted(outcome.allowances.items()):
        if len(values) > 1:
            lines.append(f"state: ambiguous-allowance owner={owner} spender={spender} id={token} values=" + ",".join(map(str, sorted(values))))
        elif values and next(iter(values)) > 0:
            lines.append(f"state: allowance owner={owner} spender={spender} id={token} amount={next(iter(values))}")
    for owner, spender, token in sorted(outcome.unknown_allowances):
        lines.append(f"state: unknown-allowance owner={owner} spender={spender} id={token}")
    for (owner, spender), approved in sorted(outcome.operators.items()):
        if approved:
            lines.append(f"state: operator owner={owner} spender={spender} approved=true")
    for token, amount in sorted(outcome.supplies.items()):
        if amount > 0:
            lines.append(f"state: supply id={token} amount={amount}")
    lines.append(f"state: skipped-unknown-logs {outcome.skipped_unknown_logs}")
    return "\n".join(lines) + "\n"
