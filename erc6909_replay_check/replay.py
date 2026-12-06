from __future__ import annotations

from .constants import MAX_ALLOWANCE_BRANCHES, MAX_UINT256, ZERO_ADDRESS
from .decoder import decode
from .models import ReplayConfig, ReplayOutcome
from .parser import parse_logs_json, parse_start_state_json


def _expand_either_allowance(current: frozenset[int], amount: int, limit: int) -> frozenset[int] | None:
    if amount == 0:
        return current
    expanded = set(current)
    for a in current:
        if a != MAX_UINT256 and a >= amount:
            candidate = a - amount
            if candidate not in expanded:
                if len(expanded) >= limit:
                    return None
                expanded.add(candidate)
    return frozenset(expanded)

def _decimal(value: int) -> str:
    chunks: list[int] = []
    while value >= 1_000_000_000:
        value, remainder = divmod(value, 1_000_000_000)
        chunks.append(remainder)
    return str(value) + "".join(f"{chunk:09d}" for chunk in reversed(chunks))

def replay_json(logs_json: str, *, start_state_json: str | None = None, config: ReplayConfig = ReplayConfig()) -> ReplayOutcome:
    logs = parse_logs_json(logs_json)
    state = parse_start_state_json(start_state_json) if start_state_json is not None else ReplayOutcome()
    max_key: tuple[int, int] | None = None
    for log in logs:
        key = (log.block, log.index)
        block, index = _decimal(log.block), _decimal(log.index)
        prefix = f"{block}:{index}: "
        if max_key is not None and key <= max_key:
            previous = f"({_decimal(max_key[0])}, {_decimal(max_key[1])})"
            state.findings.append(prefix + f"out-of-order: log position ({block}, {index}) is not greater than previous {previous}")
            continue
        max_key = key
        decoded = decode(log)
        if decoded is None:
            state.skipped_unknown_logs += 1
            continue
        event, v, errors = decoded
        if errors:
            state.findings.extend(prefix + rule + ": " + detail for rule, detail in errors)
            continue
        if event == "Approval":
            allowance_key = (v["owner"], v["spender"], v["id"])
            state.unknown_allowances.discard(allowance_key)
            state.allowances[allowance_key] = frozenset({v["amount"]})
        elif event == "OperatorSet":
            state.operators[(v["owner"], v["spender"])] = v["approved"]
        else:
            sender, receiver, caller, token, amount = (v[k] for k in ("sender", "receiver", "caller", "id", "amount"))
            if sender == ZERO_ADDRESS and receiver == ZERO_ADDRESS:
                state.findings.append(prefix + "zero-to-zero: Transfer has both sender and receiver set to zero address")
                continue
            if sender == ZERO_ADDRESS:
                balance_key = (receiver, token)
                receiver_balance = state.balances.get(balance_key, 0)
                if receiver_balance + amount > MAX_UINT256:
                    state.findings.append(prefix + f"balance-overflow: receiver={receiver} id={token} balance={receiver_balance} plus amount={amount} exceeds uint256 max")
                    continue
                state.balances[balance_key] = receiver_balance + amount
                state.supplies[token] = state.supplies.get(token, 0) + amount
                continue
            check = caller != sender and (receiver != ZERO_ADDRESS or config.burn_from == "spends")
            allowance_key = (sender, caller, token)
            is_unknown = allowance_key in state.unknown_allowances
            current = state.allowances.get(allowance_key, frozenset({0}))
            next_allowance = current
            mark_unknown = False
            failed = False
            if check:
                if not state.operators.get((sender, caller), False):
                    if is_unknown:
                        state.findings.append(prefix + f"allowance-unknown: caller={caller} sender={sender} id={token} amount={amount} cannot verify allowance after branch limit")
                        failed = True
                    else:
                        covering = {a for a in current if a >= amount}
                        if not covering:
                            state.findings.append(prefix + f"over-allowance: caller={caller} sender={sender} id={token} amount={amount} exceeds allowance " + ",".join(map(str, sorted(current))))
                            failed = True
                        else:
                            next_allowance = frozenset(a if a == MAX_UINT256 else a - amount for a in covering)
                elif is_unknown:
                    mark_unknown = True
                elif config.precedence == "allowance":
                    next_allowance = frozenset(a - amount if a != MAX_UINT256 and a >= amount else a for a in current)
                elif config.precedence == "either":
                    expanded = _expand_either_allowance(current, amount, MAX_ALLOWANCE_BRANCHES)
                    if expanded is None:
                        state.findings.append(prefix + f"allowance-branch-limit: caller={caller} sender={sender} id={token} exceeds {MAX_ALLOWANCE_BRANCHES} allowance states in either mode; allowance marked unknown (use --precedence operator or allowance)")
                        mark_unknown = True
                    else:
                        next_allowance = expanded
            balance_key = (sender, token)
            balance = state.balances.get(balance_key, 0)
            if balance < amount:
                state.findings.append(prefix + f"negative-balance: sender={sender} id={token} balance={balance} is less than amount={amount}")
                failed = True
            credit_receiver = receiver != ZERO_ADDRESS or config.zero_receiver == "credit"
            if credit_receiver:
                receiver_key = (receiver, token)
                receiver_balance = state.balances.get(receiver_key, 0)
                if receiver_key != balance_key and receiver_balance + amount > MAX_UINT256:
                    state.findings.append(prefix + f"balance-overflow: receiver={receiver} id={token} balance={receiver_balance} plus amount={amount} exceeds uint256 max")
                    failed = True
            if failed:
                continue
            if receiver == ZERO_ADDRESS and caller != sender and config.burn_from == "free":
                state.infos.append("info: " + prefix + f"burn-from-free: caller={caller} sender={sender} id={token} amount={amount} allowance check skipped")
            if check:
                if mark_unknown:
                    state.allowances.pop(allowance_key, None)
                    state.unknown_allowances.add(allowance_key)
                else:
                    state.allowances[allowance_key] = next_allowance
            state.balances[balance_key] = balance - amount
            if credit_receiver:
                receiver_key = (receiver, token)
                state.balances[receiver_key] = state.balances.get(receiver_key, 0) + amount
            else:
                state.supplies[token] = state.supplies.get(token, 0) - amount
    return state
