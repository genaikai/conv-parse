"""파이프라인을 단계별 함수로 노출한다.

    케이스 JSONL → Case → 판정 → 출력 JSON
    └ cases.py ┘    └──── 코어 ────┘

**경계는 Case 다.** 입력 규정(docs/input_spec.md)에 맞춘 파일을 만드는 것은 입력을 만드는
시스템의 몫이고, 이 저장소는 그 파일을 검증해 Case 로 옮긴 뒤부터 맡는다. 판정 · 출력
함수들은 입력 계층(cases)을 import 하지 않는다 — tests/test_boundary.py 가 실제 import 로
확인한다.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from ragdiag import features, settings
from ragdiag.judge import Judge
from ragdiag.output import build_output, summarize
from ragdiag.results import TurnResult
from ragdiag.schema import Case

# ---------------------------------------------------------------------------
# 코어 — Case 를 받아 판정하고 출력 모양으로 만든다
# ---------------------------------------------------------------------------


@dataclass
class Outcome:
    """한 번의 실행 결과. 저장은 호출자가 정한다."""

    results: list[TurnResult] = field(default_factory=list)
    payload: dict = field(default_factory=dict)
    # 필터 단계의 드롭 리포트. 필터를 안 거쳤으면 빈 문자열.
    filter_report: str = ""

    @property
    def n_failed(self) -> int:
        return sum(1 for r in self.results if r.error)

    @property
    def n_llm_calls(self) -> int:
        return sum(r.n_calls for r in self.results)

    def summary(self) -> str:
        return summarize(self._pairs)

    def save(self, path: str | Path) -> Path:
        out = Path(path)
        out.write_text(json.dumps(self.payload, ensure_ascii=False, indent=2),
                       encoding="utf-8")
        return out

    _pairs: list = field(default_factory=list, repr=False)


def judge_cases(cases: list[Case], judge: Judge,
                workers: Optional[int] = None,
                progress: bool = True) -> list[TurnResult]:
    """Case 목록을 판정한다. features.FEATURES 를 처음부터 끝까지 돌린다.

    한 턴이 실패해도 나머지는 계속 간다 - 결과의 error 필드로 확인할 것.
    집계 기능도 함께 돌지만 그 지표는 여기서 버린다. 지표가 필요하면
    RunContext 를 직접 만들어 features.collect 를 부른다 (__main__.py 가 그렇게 한다).
    """
    ctx = features.RunContext(
        turns=[TurnResult(case=c) for c in cases],
        judge=judge,
        # 기본 인자는 def 시점에 굳어 --config 적용이 안 먹는다. 여기서 푼다.
        workers=workers or settings.DEFAULT_WORKERS,
        # 테스트 대역은 백엔드를 안 들고 있다. 그때는 폴백 집계만 비면 된다.
        backends=judge.all_backends() if hasattr(judge, "all_backends") else [],
        progress=progress,
    )
    features.collect(ctx)
    return ctx.turns


def build_outcome(owners: list, results: list[TurnResult],
                  filter_report: str = "",
                  run_info: Optional[dict] = None,
                  with_text: bool = True) -> Outcome:
    """판정 결과를 출력 JSON 모양으로 묶는다.

    owners 는 결과를 되돌릴 대화 객체들이다. chat_id 와 user 두 속성만
    쓰므로 실행 환경의 파서가 만든 객체를 그대로 넣어도 된다.

    run_info 는 결과 파일 머리의 `run` 칸 — 언제 · 무엇을 · 어느 kev 로. 생략하면 빈 dict.
    """
    pairs = list(zip(owners, results))
    return Outcome(results=results, payload=build_output(pairs, run_info or {}, with_text),
                   filter_report=filter_report, _pairs=pairs)


@dataclass
class Selection:
    """판정할 케이스와 그 주인(대화 id · 조직)을 짝지어 둔 것. cases.load_cases 가 만든다.

    짝을 유지해야 판정 결과를 원래 대화로 되돌릴 수 있다.
    """

    owners: list = field(default_factory=list)   # cases.Owner — chat_id · user
    cases: list[Case] = field(default_factory=list)
    report: str = ""

    def __len__(self) -> int:
        return len(self.cases)

    def head(self, n: int) -> "Selection":
        return Selection(self.owners[:n], self.cases[:n], self.report)


def make_decision_backend():
    """설정의 kev.url 이 있으면 kev (여러 대면 돌아가며), 없으면 None (Judge 가 일반 LLM 에뮬레이션으로)."""
    if not settings.KEV_URL:
        return None
    from ragdiag.decide import KevBackend
    return KevBackend(settings.KEV_URL, settings.KEV_KEY or "", settings.KEV_MODEL,
                      settings.KEV_TIMEOUT_SEC)


def make_judge(backend: Any, use_cache: bool = True, decision: Any = None) -> Judge:
    return Judge(backend, cache_dir=settings.CACHE_DIR if use_cache else None,
                 decision=decision or make_decision_backend())
