from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime

MODEL_SHORT: dict[str, str] = {
    # Claude Code format (dashes)
    "claude-opus-4-7": "Opus 4.7",
    "claude-sonnet-4-6": "Sonnet 4.6",
    "claude-haiku-4-5-20251001": "Haiku 4.5",
    "claude-haiku-4-5": "Haiku 4.5",
    "claude-sonnet-3-5-20241022": "Sonnet 3.5",
    "claude-sonnet-3-5": "Sonnet 3.5",
    "claude-opus-3": "Opus 3",
    # Copilot format (dots)
    "claude-opus-4.7": "Opus 4.7",
    "claude-opus-4.5": "Opus 4.5",
    "claude-sonnet-4.6": "Sonnet 4.6",
    "claude-sonnet-4.5": "Sonnet 4.5",
    "claude-haiku-4.5": "Haiku 4.5",
}


def short_model(name: str) -> str:
    return MODEL_SHORT.get(name, name)


def fmt_n(n: int) -> str:
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    if n >= 1_000:
        return f"{n / 1_000:.1f}k"
    return str(n)


def fmt_dur(seconds: float) -> str:
    if seconds < 60:
        return f"{seconds:.0f}s"
    m, s = divmod(int(seconds), 60)
    if m < 60:
        return f"{m}m {s}s"
    h, mm = divmod(m, 60)
    return f"{h}h {mm}m"


def bar(p: float, width: int = 25) -> str:
    n = round(max(0.0, min(1.0, p)) * width)
    return "█" * n + "░" * (width - n)


@dataclass
class Toks:
    inp: int = 0
    out: int = 0
    cache_w: int = 0
    cache_r: int = 0

    @property
    def total(self) -> int:
        return self.inp + self.out + self.cache_w + self.cache_r

    def hit_rate(self) -> float:
        denom = self.inp + self.cache_w + self.cache_r
        return self.cache_r / denom if denom else 0.0

    def __add__(self, other: Toks) -> Toks:
        return Toks(
            self.inp + other.inp,
            self.out + other.out,
            self.cache_w + other.cache_w,
            self.cache_r + other.cache_r,
        )

    def __iadd__(self, other: Toks) -> Toks:
        self.inp += other.inp
        self.out += other.out
        self.cache_w += other.cache_w
        self.cache_r += other.cache_r
        return self

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Toks):
            return NotImplemented
        return (self.inp, self.out, self.cache_w, self.cache_r) == (
            other.inp,
            other.out,
            other.cache_w,
            other.cache_r,
        )


@dataclass
class Turn:
    index: int
    cumulative_input: int
    output: int = 0
    tool_count: int = 0


@dataclass
class AgentInfo:
    agent_id: str
    description: str = ""
    agent_type: str = ""
    model: str = ""
    toks: Toks = field(default_factory=Toks)
    tools: dict[str, int] = field(default_factory=dict)
    turn_count: int = 0


@dataclass
class Session:
    sid: str
    project: str
    t_start: datetime | None = None
    t_end: datetime | None = None
    models: dict[str, Toks] = field(default_factory=dict)
    tools: dict[str, int] = field(default_factory=dict)
    agents: list[AgentInfo] = field(default_factory=list)
    total: Toks = field(default_factory=Toks)
    turns_timeline: list[Turn] = field(default_factory=list)
    turn_count: int = 0

    def duration_seconds(self) -> float | None:
        if self.t_start and self.t_end:
            return (self.t_end - self.t_start).total_seconds()
        return None

    def agents_total(self) -> Toks:
        result = Toks()
        for a in self.agents:
            result += a.toks
        return result

    def display_project(self) -> str:
        s = self.project.lstrip("-")
        s = re.sub(r"^home-[^-]+-", "", s)
        return s or self.project
