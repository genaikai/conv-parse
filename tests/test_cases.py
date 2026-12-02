"""입력 규정(docs/input_spec.md) — 케이스 레코드 JSONL 을 읽어 Case 로.

약속 둘:
  - 규정대로 온 레코드는 판정이 읽는 Case 칸으로 빠짐없이 옮겨진다
  - 규정에서 어긋난 레코드는 줄 번호와 자리를 짚어 거부된다. 흡수하지 않는다
"""

from __future__ import annotations

import copy
import json

import pytest

from ragdiag.cases import CaseFormatError, load_cases, to_case, validate
from ragdiag.features.integrity import OLD_LOG, missing_prior_turns

LABELS = {
    "failure_answer_keywords": ["시간당"],
    "query_category_domain": {"result": "시스템/툴",
                              "alternatives": [{"label": "E", "name": "시스템/툴", "probability": 0.97}]},
    "query_category_request": {"result": "수치 확인",
                               "alternatives": [{"label": "D", "name": "수치 확인", "probability": 0.88}]},
    "context_category": "심화 확장",
    "emotion": {"result": "매우 부정", "score": 6.1,
                "alternatives": [{"label": "I", "name": "매우 부정", "probability": 0.66}]},
}


def record(**over) -> dict:
    rec = {
        "format_version": 1,
        "chat_id": "C-0001",
        "user": {"dept": "플랫폼개발팀", "job_grade": "선임", "job_name": "백엔드 개발"},
        "answer_turn": {
            "turn": 4, "event_time": "t4",
            "question": "우대 등급 분당 한도는?", "answer": "시간당 50,000건입니다.",
            "answer_model": "gpt-x", "answered_by": "portal", "ask_on": "web", "fallback": "",
            "retrieved": ["청크A", "청크B"],
            "tools": [{"calls": [{"name": "quota", "arguments": "{}"}], "outputs": ["출력1"]}],
            "memory": "이 턴 메모",
            "labels": copy.deepcopy(LABELS),
        },
        "history": {
            "messages": [{"role": "user", "content": "앞 질문1"}, {"role": "assistant", "content": "앞 답1"},
                         {"role": "user", "content": "앞 질문2"}, {"role": "assistant", "content": "앞 답2"}],
            "retrieved": ["앞청크"],
            "tools": [{"turn": 2, "calls": [{"name": "quota", "arguments": "{}"}], "outputs": ["앞출력"]},
                      {"turn": 3, "calls": [], "outputs": ["이름없는출력"]}],
            "memory": "앞 메모",
        },
        "prior_turn_count": 2,
        "followup": {"turn": 5, "event_time": "t5", "question": "분당이라니까"},
    }
    for path, value in over.items():
        node = rec
        keys = path.split("__")
        for k in keys[:-1]:
            node = node[k]
        if value is DROP:
            del node[keys[-1]]
        else:
            node[keys[-1]] = value
    return rec


DROP = object()


def write(tmp_path, *records, raw_lines=()):
    path = tmp_path / "cases.jsonl"
    lines = [json.dumps(r, ensure_ascii=False) for r in records] + list(raw_lines)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


# ---------------------------------------------------------------------------
# 규정대로 온 레코드 → Case
# ---------------------------------------------------------------------------

def test_identity_and_texts():
    case = to_case(record())
    assert case.case_id == "C-0001:5"
    assert (case.chat_id, case.turn, case.event_time, case.target_event_time) == ("C-0001", 5, "t5", "t4")
    assert case.llm_ans_on_last_q == "시간당 50,000건입니다."
    assert case.current_query == "분당이라니까"
    # 마지막 항목이 비판받은 답변을 부른 질문이다.
    assert case.pre_queries == ["앞 질문1", "앞 질문2", "우대 등급 분당 한도는?"]
    assert case.last_query == "우대 등급 분당 한도는?"
    assert (case.dept, case.job_grade, case.job_name) == ("플랫폼개발팀", "선임", "백엔드 개발")


def test_evidence_slots_in_order_this_turn_first():
    case = to_case(record())
    assert case.rag_chunks == ["청크A", "청크B", "출력1", "앞청크", "앞출력", "이름없는출력"]
    assert case.chunk_sources == ["retrieved", "retrieved", "tool:quota",
                                  "history_retrieved", "history_tool:quota", "history_tool"]
    assert case.retrieved_chunks == ["청크A", "청크B"]
    assert case.tool_chunks == ["출력1"]
    assert case.history_chunks == ["앞청크", "앞출력", "이름없는출력"]
    assert case.n_fetched == 3
    assert case.tool_outputs == ["출력1", "앞출력", "이름없는출력"]
    assert [c["name"] for c in case.tool_calls] == ["quota", "quota"]


def test_history_and_memory():
    case = to_case(record())
    assert case.history_present is True
    assert case.history_turn_count == 2
    assert case.history_messages[0] == {"role": "user", "content": "앞 질문1"}
    assert len(case.history_messages) == 4
    assert case.history_reconstructed == 0
    assert case.memory == "이 턴 메모\n앞 메모"


def test_carried_fields_for_the_output():
    case = to_case(record())
    assert case.answer_model == "gpt-x"
    assert (case.answered_by, case.ask_on, case.fallback) == ("portal", "web", "")
    assert case.labels == LABELS


def test_history_null_means_the_system_does_not_record_it():
    case = to_case(record(history=None))
    assert case.history_present is False
    assert case.history_messages == [] and case.history_chunks == []
    assert case.pre_queries == ["우대 등급 분당 한도는?"]
    assert missing_prior_turns(case) == OLD_LOG


def test_prior_turn_count_drives_the_missing_flag():
    assert missing_prior_turns(to_case(record())) is False
    assert missing_prior_turns(to_case(record(prior_turn_count=3))) is True
    assert missing_prior_turns(to_case(record(prior_turn_count=0, history__messages=[]))) is False


def test_labels_may_be_null_per_axis():
    rec = record(answer_turn__labels={k: None for k in LABELS})
    assert validate(rec) == []
    assert to_case(rec).labels == {k: None for k in LABELS}


def test_load_cases_keeps_owner_and_order(tmp_path):
    second = record(answer_turn__turn=2, followup__turn=3, prior_turn_count=0, history=None)
    other = record(chat_id="C-0002")
    sel = load_cases(write(tmp_path, record(), second, other))
    assert [c.case_id for c in sel.cases] == ["C-0001:5", "C-0001:3", "C-0002:5"]
    assert [o.chat_id for o in sel.owners] == ["C-0001", "C-0001", "C-0002"]
    assert sel.owners[0].user.dept == "플랫폼개발팀"
    assert "3" in sel.report


def test_load_cases_skips_blank_lines(tmp_path):
    sel = load_cases(write(tmp_path, record(), raw_lines=["", "   "]))
    assert len(sel.cases) == 1


# ---------------------------------------------------------------------------
# 규정에서 어긋난 레코드 → 자리를 짚어 거부
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("over, where", [
    ({"format_version": 2}, "format_version"),
    ({"chat_id": DROP}, "chat_id"),
    ({"answer_turn__retrieved": '["청크A"]'}, "answer_turn.retrieved"),
    ({"answer_turn__turn": "4"}, "answer_turn.turn"),
    ({"answer_turn__turn": True}, "answer_turn.turn"),
    ({"answer_turn__answer": None}, "answer_turn.answer"),
    ({"answer_turn__answer_model": DROP}, "answer_turn.answer_model"),
    ({"answer_turn__tools": [{"calls": [], "outputs": [{"a": 1}]}]}, "answer_turn.tools[0].outputs[0]"),
    ({"answer_turn__tools": [{"outputs": ["x"]}]}, "answer_turn.tools[0].calls"),
    ({"history__tools": [{"calls": [], "outputs": ["x"]}]}, "history.tools[0].turn"),
    ({"history__messages": [{"role": "system", "content": "x"}]}, "history.messages[0].role"),
    ({"history__retrieved": None}, "history.retrieved"),
    ({"prior_turn_count": -1}, "prior_turn_count"),
    ({"followup__turn": 7}, "followup.turn"),
    ({"extra": 1}, "extra"),
    ({"answer_turn__labels__emotion": {"result": "중립", "score": "50", "alternatives": []}},
     "answer_turn.labels.emotion.score"),
    ({"answer_turn__labels__query_category_domain": {"result": "x", "alternatives": [{"label": "E", "prob": 0.9}]}},
     "answer_turn.labels.query_category_domain.alternatives[0]"),
    ({"answer_turn__labels__failure_answer_keywords": "시간당"}, "answer_turn.labels.failure_answer_keywords"),
    ({"answer_turn__labels__context_category": DROP}, "answer_turn.labels.context_category"),
])
def test_violations_name_the_place(over, where):
    problems = validate(record(**over))
    assert problems, f"{where} 위반을 놓쳤다"
    assert any(p.startswith(where) for p in problems), problems


def test_bad_file_stops_with_line_numbers(tmp_path):
    path = write(tmp_path, record(), record(chat_id="C-0002", answer_turn__retrieved="x"))
    with pytest.raises(CaseFormatError) as e:
        load_cases(path)
    assert "cases.jsonl:2 answer_turn.retrieved" in str(e.value)


def test_unreadable_json_line(tmp_path):
    with pytest.raises(CaseFormatError) as e:
        load_cases(write(tmp_path, record(), raw_lines=["{깨진"]))
    assert "cases.jsonl:2" in str(e.value)


def test_duplicate_case_is_rejected(tmp_path):
    with pytest.raises(CaseFormatError) as e:
        load_cases(write(tmp_path, record(), record()))
    assert "cases.jsonl:2" in str(e.value) and "1번 줄과 겹친다" in str(e.value)
    assert "C-0001" not in str(e.value), "식별자 값이 화면으로 샌다"


def test_empty_file_is_rejected(tmp_path):
    path = tmp_path / "cases.jsonl"
    path.write_text("\n", encoding="utf-8")
    with pytest.raises(CaseFormatError):
        load_cases(path)


# ---------------------------------------------------------------------------
# 진입점 — python -m ragdiag --cases
# ---------------------------------------------------------------------------

def _run(argv, cwd):
    import subprocess
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    return subprocess.run([sys.executable, str(root / "src" / "run.py"), *argv],
                          capture_output=True, text=True, cwd=cwd)


def test_cli_dry_run_reads_the_case_file(tmp_path):
    path = write(tmp_path, record(), record(chat_id="C-0002"))
    proc = _run(["--cases", str(path), "--dry-run", "--output-dir", str(tmp_path / "out")], tmp_path)
    assert proc.returncode == 0, proc.stderr
    assert "케이스 2건" in proc.stderr
    assert "C-0001:5" in proc.stderr and "C-0002:5" in proc.stderr


def test_cli_stops_on_a_bad_line(tmp_path):
    path = write(tmp_path, record(), record(chat_id="C-0002", answer_turn__retrieved='["x"]'))
    proc = _run(["--cases", str(path), "--dry-run", "--output-dir", str(tmp_path / "out")], tmp_path)
    assert proc.returncode == 2
    assert "cases.jsonl:2 answer_turn.retrieved" in proc.stderr
