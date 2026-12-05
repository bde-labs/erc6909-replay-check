from __future__ import annotations

import json
import re
from typing import Any
from .constants import MAX_UINT256
from .models import InputError, Log, ReplayOutcome

def _pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise InputError(f"duplicate key: {key}")
        result[key] = value
    return result

def _constant(value: str) -> None:
    raise InputError(f"invalid JSON constant: {value}")

def _integer(value: str) -> int:
    negative = value.startswith("-")
    digits = value[1:] if negative else value
    number = 0
    for offset in range(0, len(digits), 9):
        chunk = digits[offset:offset + 9]
        number = number * 10 ** len(chunk) + int(chunk)
    return -number if negative else number

def _load(text: str) -> Any:
    try:
        return json.loads(text, object_pairs_hook=_pairs, parse_constant=_constant, parse_int=_integer)
    except (ValueError, RecursionError) as exc:
        raise InputError(str(exc)) from exc

def _match(value: Any, pattern: str) -> bool:
    return isinstance(value, str) and re.fullmatch(pattern, value, re.ASCII) is not None

def parse_logs_json(text: str) -> list[Log]:
    data = _load(text)
    if not isinstance(data, list):
        raise InputError("logs must be an array")
    logs: list[Log] = []
    seen_address: str | None = None
    has_missing_address = False
    for idx, entry in enumerate(data):
        if not isinstance(entry, dict):
            raise InputError(f"log[{idx}]: must be an object")
        for key in ("blockNumber", "logIndex"):
            if not _match(entry.get(key), r"0x[0-9a-fA-F]+"):
                raise InputError(f"log[{idx}]: invalid {key}")
        topics = entry.get("topics")
        if not isinstance(topics, list) or any(not _match(t, r"0x[0-9a-fA-F]*") for t in topics):
            raise InputError(f"log[{idx}]: invalid topics")
        if not _match(entry.get("data"), r"0x(?:[0-9a-fA-F]{2})*"):
            raise InputError(f"log[{idx}]: invalid data")
        if "removed" in entry:
            if type(entry["removed"]) is not bool:
                raise InputError(f"log[{idx}]: invalid removed")
            if entry["removed"]:
                raise InputError(f"log[{idx}]: removed logs are not supported")
        log_address: str | None = None
        if "address" in entry:
            if not _match(entry["address"], r"0x[0-9a-fA-F]{40}"):
                raise InputError(f"log[{idx}]: invalid address")
            log_address = entry["address"].lower()
            if has_missing_address:
                raise InputError(f"log[{idx}]: mixed logs with and without contract address are not supported")
            if seen_address is None:
                seen_address = log_address
            elif log_address != seen_address:
                raise InputError(f"log[{idx}]: multiple contract addresses are not supported ({seen_address} vs {log_address})")
        else:
            if seen_address is not None:
                raise InputError(f"log[{idx}]: mixed logs with and without contract address are not supported")
            has_missing_address = True
        logs.append(Log(int(entry["blockNumber"], 16), int(entry["logIndex"], 16), [t.lower() for t in topics], entry["data"].lower(), log_address))
    return logs

def _address(value: Any) -> str:
    if not _match(value, r"0x[0-9a-fA-F]{40}"):
        raise InputError("invalid address")
    return value.lower()

def _uint(value: Any) -> int:
    if type(value) is int:
        number = value
    elif _match(value, r"0|[1-9][0-9]{0,77}"):
        number = int(value)
    elif _match(value, r"0x[0-9a-fA-F]{1,64}"):
        number = int(value, 16)
    else:
        raise InputError("invalid uint256")
    if not 0 <= number <= MAX_UINT256:
        raise InputError("uint256 out of range")
    return number

def parse_start_state_json(text: str) -> ReplayOutcome:
    data = _load(text)
    if not isinstance(data, dict) or not set(data) <= {"balances", "allowances", "operators"}:
        raise InputError("invalid start state")
    result = ReplayOutcome()
    for name, fields in (("balances", {"account", "id", "amount"}), ("allowances", {"owner", "spender", "id", "amount"}), ("operators", {"owner", "spender", "approved"})):
        entries = data.get(name, [])
        if not isinstance(entries, list):
            raise InputError(f"{name} must be an array")
        for entry in entries:
            if not isinstance(entry, dict) or set(entry) != fields:
                raise InputError(f"invalid {name} entry")
            if name == "balances":
                key = (_address(entry["account"]), _uint(entry["id"]))
                if key in result.balances:
                    raise InputError("duplicate balance")
                amount = _uint(entry["amount"])
                result.balances[key] = amount
                result.supplies[key[1]] = result.supplies.get(key[1], 0) + amount
            elif name == "allowances":
                allowance_key = (_address(entry["owner"]), _address(entry["spender"]), _uint(entry["id"]))
                if allowance_key in result.allowances:
                    raise InputError("duplicate allowance")
                result.allowances[allowance_key] = frozenset({_uint(entry["amount"])})
            else:
                operator_key = (_address(entry["owner"]), _address(entry["spender"]))
                if operator_key in result.operators:
                    raise InputError("duplicate operator")
                if type(entry["approved"]) is not bool:
                    raise InputError("invalid approved")
                result.operators[operator_key] = entry["approved"]
    return result
