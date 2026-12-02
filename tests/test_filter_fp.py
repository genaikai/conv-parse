"""필터 오탐 지표 — 정상으로 판정된 턴 수. 필터는 입력을 만드는 쪽에 있어 이 숫자가 그쪽으로 가는 피드백이다.

eval 라벨 분포는 llm_eval 폐기(docs/input_spec.md)로 뺐다. 케이스 입력에는 필터가 고른 원본(selected)이
없으므로 판정된 턴만으로 센다.
"""

from types import SimpleNamespace

from ragdiag.features import filter_fp


def _turn(bucket):
    return SimpleNamespace(verdict=SimpleNamespace(bucket=bucket))


def test_counts_normal_turns_without_filter_originals():
    ctx = SimpleNamespace(selection=SimpleNamespace(selected=[]),
                          turns=[_turn("normal"), _turn("evidence"), _turn("normal"), _turn("generation")])
    metrics, notes = filter_fp.process_data(ctx)
    assert metrics == [(filter_fp.NAME, "2 / 4 (50%) 정상")]
    assert notes == ["필터 오탐 후보 2건. 챗봇이 아니라 필터를 볼 것."]


def test_silent_when_no_normal_turn():
    ctx = SimpleNamespace(selection=SimpleNamespace(selected=[]), turns=[_turn("evidence")])
    assert filter_fp.process_data(ctx) == ([], [])
