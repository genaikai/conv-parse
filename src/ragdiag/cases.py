"""입력 규정(docs/input_spec.md) — 케이스 레코드 JSONL 을 검증하고 Case 로 옮긴다.

받는 형식은 하나다. 시스템마다 다른 로그 모양을 여기서 흡수하지 않는다 — 그건 입력을 만드는
시스템의 변환 코드가 한다. 여기서는 규정에서 어긋난 곳을 줄 번호 · 자리로 짚어 멈춘다.
흡수형 파서는 어긋남을 빈 값으로 삼켜 판정을 조용히 틀리게 만든다.
"""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

from ragdiag.schema import Case

FORMAT_VERSION = 1


class CaseFormatError(ValueError):
    """규정 위반. 메시지에 위반 줄이 전부 들어 있다."""


# ---------------------------------------------------------------------------
# 검증 — 위반마다 "자리 — 무엇" 한 줄
# ---------------------------------------------------------------------------

def _tname(v: Any) -> str:
    return "null" if v is None else type(v).__name__


class _Check:
    def __init__(self) -> None:
        self.problems: list[str] = []

    def bad(self, where: str, what: str) -> None:
        self.problems.append(f"{where} — {what}")

    def keys(self, obj: Any, where: str, required: tuple[str, ...]) -> bool:
        """dict 이고 키가 정확히 required 인가. 아니면 위반을 남기고 False."""
        if not isinstance(obj, dict):
            self.bad(where or "(레코드)", f"객체여야 한다 (받은 것: {_tname(obj)})")
            return False
        prefix = f"{where}." if where else ""
        for k in required:
            if k not in obj:
                self.bad(prefix + k, "키가 없다")
        for k in obj:
            if k not in required:
                self.bad(prefix + k, "규정에 없는 키다")
        return True

    def str_(self, obj: dict, key: str, where: str) -> None:
        if key in obj and not isinstance(obj[key], str):
            self.bad(f"{where}.{key}" if where else key, f"문자열이어야 한다 (받은 것: {_tname(obj[key])})")

    def int_(self, obj: dict, key: str, where: str, minimum: int | None = None) -> None:
        if key not in obj:
            return
        v = obj[key]
        place = f"{where}.{key}" if where else key
        if isinstance(v, bool) or not isinstance(v, int):
            self.bad(place, f"정수여야 한다 (받은 것: {_tname(v)})")
        elif minimum is not None and v < minimum:
            self.bad(place, f"{minimum} 이상이어야 한다 (받은 것: {v})")

    def str_list(self, value: Any, where: str) -> None:
        if not isinstance(value, list):
            self.bad(where, f"리스트여야 한다 (받은 것: {_tname(value)})")
            return
        for i, item in enumerate(value):
            if not isinstance(item, str):
                self.bad(f"{where}[{i}]", f"문자열이어야 한다 (받은 것: {_tname(item)})")

    def tools(self, value: Any, where: str, with_turn: bool) -> None:
        if not isinstance(value, list):
            self.bad(where, f"리스트여야 한다 (받은 것: {_tname(value)})")
            return
        required = ("turn", "calls", "outputs") if with_turn else ("calls", "outputs")
        for i, entry in enumerate(value):
            place = f"{where}[{i}]"
            if not self.keys(entry, place, required):
                continue
            if with_turn:
                self.int_(entry, "turn", place, minimum=1)
            if "outputs" in entry:
                self.str_list(entry["outputs"], f"{place}.outputs")
            calls = entry.get("calls")
            if "calls" in entry and not isinstance(calls, list):
                self.bad(f"{place}.calls", f"리스트여야 한다 (받은 것: {_tname(calls)})")
            elif isinstance(calls, list):
                for j, call in enumerate(calls):
                    cplace = f"{place}.calls[{j}]"
                    if self.keys(call, cplace, ("name", "arguments")):
                        self.str_(call, "name", cplace)
                        self.str_(call, "arguments", cplace)

    def alternatives(self, value: Any, where: str) -> None:
        if not isinstance(value, list):
            self.bad(where, f"리스트여야 한다 (받은 것: {_tname(value)})")
            return
        for i, alt in enumerate(value):
            place = f"{where}[{i}]"
            if self.keys(alt, place, ("label", "name", "probability")):
                self.str_(alt, "label", place)
                self.str_(alt, "name", place)
                self.number(alt, "probability", place)

    def number(self, obj: dict, key: str, where: str) -> None:
        v = obj.get(key)
        if key in obj and (isinstance(v, bool) or not isinstance(v, (int, float))):
            self.bad(f"{where}.{key}", f"숫자여야 한다 (받은 것: {_tname(v)})")


LABEL_KEYS = ("failure_answer_keywords", "query_category_domain", "query_category_request",
              "context_category", "emotion")


def _labels(c: _Check, labels: Any, where: str) -> None:
    if not c.keys(labels, where, LABEL_KEYS):
        return
    kw = labels.get("failure_answer_keywords")
    if kw is not None:
        c.str_list(kw, f"{where}.failure_answer_keywords")
    for key in ("query_category_domain", "query_category_request"):
        axis = labels.get(key)
        if axis is None:
            continue
        place = f"{where}.{key}"
        if c.keys(axis, place, ("result", "alternatives")):
            c.str_(axis, "result", place)
            if "alternatives" in axis:
                c.alternatives(axis["alternatives"], f"{place}.alternatives")
    if labels.get("context_category") is not None:
        c.str_(labels, "context_category", where)
    emo = labels.get("emotion")
    if emo is not None:
        place = f"{where}.emotion"
        if c.keys(emo, place, ("result", "score", "alternatives")):
            c.str_(emo, "result", place)
            c.number(emo, "score", place)
            if "alternatives" in emo:
                c.alternatives(emo["alternatives"], f"{place}.alternatives")


def validate(rec: Any) -> list[str]:
    """레코드 하나의 규정 위반. 빈 리스트면 통과."""
    c = _Check()
    if not c.keys(rec, "", ("format_version", "chat_id", "user", "answer_turn", "history",
                            "prior_turn_count", "followup")):
        return c.problems
    if "format_version" in rec and rec["format_version"] != FORMAT_VERSION:
        c.bad("format_version", f"{FORMAT_VERSION} 이어야 한다 (받은 것: {_tname(rec['format_version'])})")
    c.str_(rec, "chat_id", "")
    if isinstance(rec.get("chat_id"), str) and not rec["chat_id"].strip():
        c.bad("chat_id", "비어 있다")
    c.int_(rec, "prior_turn_count", "", minimum=0)

    user = rec.get("user")
    if "user" in rec and c.keys(user, "user", ("dept", "job_grade", "job_name")):
        for k in ("dept", "job_grade", "job_name"):
            c.str_(user, k, "user")

    at = rec.get("answer_turn")
    if "answer_turn" in rec and c.keys(at, "answer_turn", (
            "turn", "event_time", "question", "answer", "answer_model", "answered_by", "ask_on",
            "fallback", "retrieved", "tools", "memory", "labels")):
        c.int_(at, "turn", "answer_turn", minimum=1)
        for k in ("event_time", "question", "answer", "answer_model", "answered_by", "ask_on",
                  "fallback", "memory"):
            c.str_(at, k, "answer_turn")
        if "retrieved" in at:
            c.str_list(at["retrieved"], "answer_turn.retrieved")
        if "tools" in at:
            c.tools(at["tools"], "answer_turn.tools", with_turn=False)
        if "labels" in at:
            _labels(c, at["labels"], "answer_turn.labels")

    hist = rec.get("history")
    if hist is not None and c.keys(hist, "history", ("messages", "retrieved", "tools", "memory")):
        msgs = hist.get("messages")
        if "messages" in hist and not isinstance(msgs, list):
            c.bad("history.messages", f"리스트여야 한다 (받은 것: {_tname(msgs)})")
        elif isinstance(msgs, list):
            for i, m in enumerate(msgs):
                place = f"history.messages[{i}]"
                if c.keys(m, place, ("role", "content")):
                    if m.get("role") not in ("user", "assistant"):
                        c.bad(f"{place}.role", "user 나 assistant 여야 한다")
                    c.str_(m, "content", place)
        if "retrieved" in hist:
            c.str_list(hist["retrieved"], "history.retrieved")
        if "tools" in hist:
            c.tools(hist["tools"], "history.tools", with_turn=True)
        c.str_(hist, "memory", "history")

    fu = rec.get("followup")
    if "followup" in rec and c.keys(fu, "followup", ("turn", "event_time", "question")):
        c.int_(fu, "turn", "followup", minimum=2)
        c.str_(fu, "event_time", "followup")
        c.str_(fu, "question", "followup")
        at_turn = at.get("turn") if isinstance(at, dict) else None
        fu_turn = fu.get("turn")
        if (isinstance(at_turn, int) and isinstance(fu_turn, int)
                and not isinstance(fu_turn, bool) and fu_turn != at_turn + 1):
            c.bad("followup.turn", f"answer_turn.turn + 1 ({at_turn + 1}) 이어야 한다 (받은 것: {fu_turn})")
    return c.problems


# ---------------------------------------------------------------------------
# 검증된 레코드 → Case
# ---------------------------------------------------------------------------

def _tool_chunks(entries: list[dict], prefix: str) -> list[tuple[str, str]]:
    """엔트리의 outputs 마다 출처 이름. 엔트리의 호출 이름이 하나뿐이면 붙이고, 아니면 이름 없이."""
    out = []
    for entry in entries:
        names = sorted({c["name"] for c in entry["calls"] if c["name"]})
        tag = f"{prefix}:{names[0]}" if len(names) == 1 else prefix
        out += [(o, tag) for o in entry["outputs"] if o.strip()]
    return out


def _calls(entries: list[dict], turn: int) -> list[dict]:
    out = []
    for entry in entries:
        for call in entry["calls"]:
            out.append({"turn_no": entry.get("turn", turn), "order": len(out),
                        "name": call["name"], "arguments": call["arguments"],
                        "outputs": list(entry["outputs"])})
    return out


def to_case(rec: dict) -> Case:
    """검증을 통과한 레코드 하나를 Case 로. 계산은 이어 붙이기뿐이다 — 추정하지 않는다."""
    at, fu, hist, user = rec["answer_turn"], rec["followup"], rec["history"], rec["user"]
    messages = list(hist["messages"]) if hist else []
    queries = [m["content"] for m in messages if m["role"] == "user"]

    sourced = [(c, "retrieved") for c in at["retrieved"] if c.strip()]
    sourced += _tool_chunks(at["tools"], "tool")
    n_fetched = len(sourced)
    if hist:
        sourced += [(c, "history_retrieved") for c in hist["retrieved"] if c.strip()]
        sourced += _tool_chunks(hist["tools"], "history_tool")

    memory = "\n".join(m for m in (at["memory"], hist["memory"] if hist else "") if m.strip())
    tool_entries = at["tools"] + (hist["tools"] if hist else [])
    prior = rec["prior_turn_count"]
    return Case(
        case_id=f"{rec['chat_id']}:{fu['turn']}",
        dept=user["dept"], job_grade=user["job_grade"], job_name=user["job_name"],
        chat_id=rec["chat_id"],
        turn=fu["turn"],
        pre_queries=[*queries, at["question"]],
        llm_ans_on_last_q=at["answer"],
        current_query=fu["question"],
        rag_chunks=[c for c, _ in sourced],
        chunk_sources=[s for _, s in sourced],
        memory=memory,
        n_fetched=n_fetched,
        tool_calls=_calls(at["tools"], at["turn"]) + (_calls(hist["tools"], at["turn"]) if hist else []),
        tool_outputs=[o for e in tool_entries for o in e["outputs"] if o.strip()],
        # 앞 턴 누락 플래그가 "N 자신 + 앞 턴 k 개" 로 센다 (features/integrity).
        prior_turn_nos=list(range(at["turn"] - prior, at["turn"] + 1)),
        history_present=hist is not None,
        history_turn_count=len(queries),
        history_messages=messages,
        history_reconstructed=0,
        event_time=fu["event_time"],
        target_event_time=at["event_time"],
        answered_by=at["answered_by"], ask_on=at["ask_on"], fallback=at["fallback"],
        answer_model=at["answer_model"],
        labels=dict(at["labels"]),
    )


# ---------------------------------------------------------------------------
# 파일
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class User:
    dept: str
    job_grade: str
    job_name: str


@dataclass(frozen=True)
class Owner:
    """결과 파일이 케이스마다 묻는 것 — 대화 id 와 조직. output.build_turn 이 이 둘만 쓴다."""
    chat_id: str
    user: User


def load_cases(path: str | Path):
    """케이스 JSONL 을 읽어 Selection 으로. 한 줄이라도 어긋나면 CaseFormatError — 아무것도 판정하지 않는다."""
    from ragdiag.pipeline import Selection

    name = Path(path).name
    problems: list[str] = []
    records: list[dict] = []
    seen: dict[tuple[str, int], int] = {}
    for n, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            rec = json.loads(line)
        except json.JSONDecodeError as e:
            problems.append(f"{name}:{n} — JSON 으로 읽을 수 없다: {e.msg}")
            continue
        found = validate(rec)
        problems += [f"{name}:{n} {p}" for p in found]
        if found:
            continue
        key = (rec["chat_id"], rec["followup"]["turn"])
        if key in seen:
            # 식별자 값은 찍지 않는다 (화면이 운영 밖으로 옮겨 적힌다). 줄 번호로 찾아간다.
            problems.append(f"{name}:{n} — chat_id · followup.turn 이 {seen[key]}번 줄과 겹친다")
            continue
        seen[key] = n
        records.append(rec)
    if not problems and not records:
        problems.append(f"{name} — 케이스가 하나도 없다")
    if problems:
        shown = problems[:30]
        more = f"\n  … 외 {len(problems) - 30}건" if len(problems) > 30 else ""
        raise CaseFormatError("입력이 규정(docs/input_spec.md)과 다르다:\n  "
                              + "\n  ".join(shown) + more)

    cases = [to_case(r) for r in records]
    owners = [Owner(r["chat_id"], User(**r["user"])) for r in records]
    return Selection(owners=owners, cases=cases, report=f"입력 {name}: 케이스 {len(cases):,}건")


# ---------------------------------------------------------------------------
# 청크 풀 크기 — 파싱 시점에 정해지므로 LLM 없이 보인다 (--dry-run · RUN SUMMARY)
# ---------------------------------------------------------------------------

def _bar(count: int, total: int, width: int = 28) -> str:
    if total <= 0:
        return ""
    filled = round(width * count / total)
    return "█" * filled + "·" * (width - filled)


def _numeric(title: str, values: Sequence[float]) -> list[str]:
    present = [v for v in values if v is not None]
    if not present:
        return [f"  {title}: (값 없음)"]
    ordered = sorted(present)
    n = len(ordered)

    def q(p: float) -> float:
        return ordered[min(n - 1, int(n * p))]

    return [
        f"  {title}  n={n}  결측 {len(values) - n}",
        f"    최소 {ordered[0]:.1f} · p25 {q(.25):.1f} · 중앙 {q(.5):.1f} · "
        f"p75 {q(.75):.1f} · p90 {q(.9):.1f} · 최대 {ordered[-1]:.1f}",
    ]


def _histogram(values: Sequence[float], bins: int = 10) -> list[str]:
    present = [v for v in values if v is not None]
    if not present:
        return []
    low, high = min(present), max(present)
    if high == low:
        return [f"    전부 {low:.1f}"]
    width = (high - low) / bins
    counts = Counter(min(bins - 1, int((v - low) / width)) for v in present)
    lines = []
    for i in range(bins):
        lo, hi = low + i * width, low + (i + 1) * width
        c = counts.get(i, 0)
        lines.append(
            f"    {lo:>6.1f}~{hi:<6.1f} {c:>6}  {_bar(c, len(present))}"
        )
    return lines


def chunk_report(cases: Sequence) -> str:
    """고른 케이스들의 청크 풀이 얼마나 큰가. `--dry-run` 에서 찍는다.

    청크 **개수**와 **문자 수**를 같이 낸다. 둘이 갈리기 때문이다 - 도구 결과는
    청크 하나가 JSON 덩어리라 개수는 안 늘고 문자만 폭증할 수 있고, 그쪽이
    프리필 비용과 "lost in the middle" 을 정하는 값이다.

    Step 2 골든셋이 문서 10~15개 기준이라, 중앙값이 거기서 멀어지면 충족도 판정이
    골든셋에서 재 본 적 없는 영역으로 들어간 것이다.
    """
    if not cases:
        return "  (케이스 없음)"
    counts = [len(c.rag_chunks) for c in cases]
    chars = [sum(len(x) for x in c.rag_chunks) for c in cases]
    lines = ["청크 풀 (LLM 호출 없음)"]
    lines += _numeric("청크 개수", counts)
    # 개수는 정수라 폭이 좁으면 막대가 "2.0~2.2" 같은 빈 칸으로 열 줄 나간다.
    # 화면으로 읽는 블록이라 그 열 줄이 정작 볼 줄을 밀어낸다.
    if max(counts) - min(counts) >= 10:
        lines += _histogram(counts)
    lines += [""]
    lines += _numeric("문자 수  ", chars)
    empty = sum(1 for n in counts if n == 0)
    if empty:
        lines += ["", f"  청크 0개 {empty}건 ({empty / len(counts):.0%}) "
                      f"— 검색 결과가 없었다는 뜻이다 (case21 후보)"]
    return "\n".join(lines)


def chunk_metric(cases: Sequence) -> str:
    """RUN SUMMARY 한 줄. 결과를 가지고 나올 수 없으니 요약에 숫자를 남긴다."""
    if not cases:
        return "없음"
    counts = sorted(len(c.rag_chunks) for c in cases)
    chars = sorted(sum(len(x) for x in c.rag_chunks) for c in cases)
    mid = len(counts) // 2
    return (f"중앙 {counts[mid]}개 / {chars[len(chars) // 2]:,}자 · "
            f"최대 {counts[-1]}개 / {chars[-1]:,}자")
