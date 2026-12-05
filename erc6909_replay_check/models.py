from __future__ import annotations

from dataclasses import dataclass, field

class InputError(ValueError):
    pass

@dataclass(frozen=True)
class Log:
    block: int
    index: int
    topics: list[str]
    data: str
    address: str | None = None

@dataclass(frozen=True)
class ReplayConfig:
    precedence: str = "either"
    zero_receiver: str = "burn"
    burn_from: str = "free"

    def __post_init__(self) -> None:
        if self.precedence not in ("operator", "allowance", "either") or self.zero_receiver not in ("burn", "credit") or self.burn_from not in ("spends", "free"):
            raise ValueError("invalid replay configuration")

@dataclass
class ReplayOutcome:
    balances: dict[tuple[str, int], int] = field(default_factory=dict)
    allowances: dict[tuple[str, str, int], frozenset[int]] = field(default_factory=dict)
    unknown_allowances: set[tuple[str, str, int]] = field(default_factory=set)
    operators: dict[tuple[str, str], bool] = field(default_factory=dict)
    supplies: dict[int, int] = field(default_factory=dict)
    findings: list[str] = field(default_factory=list)
    infos: list[str] = field(default_factory=list)
    skipped_unknown_logs: int = 0
