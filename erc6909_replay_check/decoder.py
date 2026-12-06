from __future__ import annotations

from .constants import TRANSFER_TOPIC0, OPERATOR_SET_TOPIC0, APPROVAL_TOPIC0
from .models import Log

EVENTS = {TRANSFER_TOPIC0: ("Transfer", 4, 64), OPERATOR_SET_TOPIC0: ("OperatorSet", 3, 32), APPROVAL_TOPIC0: ("Approval", 4, 32)}

def decode(log: Log) -> tuple[str, dict[str, object], list[tuple[str, str]]] | None:
    if not log.topics or log.topics[0] not in EVENTS:
        return None
    event, count, size = EVENTS[log.topics[0]]
    if len(log.topics) != count:
        return event, {}, [("bad-layout", f"{event} requires {count} topics, got {len(log.topics)}")]
    for i, topic in enumerate(log.topics):
        length = len(topic) - 2
        if length != 64:
            return event, {}, [("bad-layout", f"{event} topic[{i}] requires 32 bytes (64 hex chars), got {length} hex chars")]
    if (len(log.data) - 2) // 2 != size:
        return event, {}, [("bad-layout", f"{event} requires {size} data bytes, got {(len(log.data) - 2) // 2}")]
    words = [t[2:] for t in log.topics]
    data = log.data[2:]
    errors: list[tuple[str, str]] = []
    values: dict[str, object] = {}
    def address(name: str, word: str) -> None:
        if word[:24] != "0" * 24:
            errors.append(("dirty-word", f"{event} field {name} has non-zero upper 12 bytes"))
        values[name] = "0x" + word[24:]
    if event == "Transfer":
        address("sender", words[1]); address("receiver", words[2]); address("caller", data[:64])
        values.update(id=int(words[3], 16), amount=int(data[64:], 16))
    elif event == "OperatorSet":
        address("owner", words[1]); address("spender", words[2])
        approved = int(data, 16)
        if approved not in (0, 1):
            errors.append(("dirty-word", f"OperatorSet field approved must be 0 or 1, got {approved}"))
        values["approved"] = bool(approved)
    else:
        address("owner", words[1]); address("spender", words[2])
        values.update(id=int(words[3], 16), amount=int(data, 16))
    return event, values, errors
