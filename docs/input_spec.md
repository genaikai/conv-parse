# 입력 규정 — 케이스 레코드 (format_version 1)

conv-parse 가 받는 입력은 **이 형식 하나**다. 시스템마다 로그 모양이 달라서, 로그를 이 형식으로
바꾸는 코드는 **입력을 만드는 시스템이 직접 쓴다.** 이 저장소는 형식을 정하고, 어긋난 입력을 문장으로
거부한다 (`python -m ragdiag --cases <파일> --dry-run`).

무엇을 판정할지(필터)도 입력을 만드는 쪽이 정한다. 파일에 든 케이스는 전부 판정한다.

## 파일

- **JSONL**, UTF-8. 한 줄에 케이스 하나. 빈 줄은 건너뛴다.
- 케이스 하나 = **비판받은 답변 턴 N** + **그 답변에 대한 불만 턴 N+1** 의 질문.
- 같은 대화에서 여러 턴을 판정하면 같은 `chat_id` 로 줄이 여러 개다. 케이스는
  `chat_id` + `followup.turn` 으로 가른다 — 이 둘이 겹치면 거부한다.
- 줄마다 자족적이다. 다른 줄을 보지 않는다. 그래서 같은 대화의 뒤 케이스일수록 `history` 가
  길어지고 앞 줄과 겹친다 — 원본 로그의 `history_input` 도 그렇다. 정상이다.

## 레코드

```
{
  "format_version": 1,
  "chat_id":  str,
  "user":     {"dept": str, "job_grade": str, "job_name": str},
  "answer_turn": {
    "turn": int, "event_time": str,
    "question": str, "answer": str,
    "answer_model": str,
    "answered_by": str, "ask_on": str, "fallback": str,
    "retrieved": [str],
    "tools": [ {"calls": [{"name": str, "arguments": str}], "outputs": [str]} ],
    "memory": str,
    "labels": { … 다섯 축, 아래 … }
  },
  "history": null | {
    "messages": [{"role": "user" | "assistant", "content": str}],
    "retrieved": [str],
    "tools": [ {"turn": int, "calls": [...], "outputs": [str]} ],
    "memory": str
  },
  "prior_turn_count": int,
  "followup": {"turn": int, "event_time": str, "question": str}
}
```

예시 한 건: 이 문서 맨 끝.

## 필드

### 머리

| 필드 | 뜻 |
|---|---|
| `format_version` | `1`. 다른 값은 거부한다 |
| `chat_id` | 대화 식별자. 결과 파일 · 전달본에서 원본으로 돌아가는 길이다 |
| `user.dept` · `job_grade` · `job_name` | 부서 · 직급 · 직무 (소분류 값 그대로). 결과의 집계 축 |

### `answer_turn` — 판정 대상 턴 N

| 필드 | 뜻 | 쓰는 곳 |
|---|---|---|
| `turn` · `event_time` | 턴 번호 · 시각. 시각은 문자열 그대로 결과에 실린다 | 결과 식별자 `target_*` |
| `question` | 이 턴의 사용자 질문 | 불만 · 근거 판정 |
| `answer` | 챗봇의 답변 — 불만을 부른 것 | 불만 판정 · 코드 확정 |
| `answer_model` | 답변을 만든 모델 이름. 모르면 `""` | 결과 `axes` · 전달본 `meta_data` |
| `answered_by` · `ask_on` · `fallback` | 답한 플랫폼 · 물은 플랫폼 · 폴백 여부. 모르면 `""` | 결과 `axes` |
| `retrieved` | 이 턴의 검색 청크. 청크 하나가 문자열 하나 | 근거 판정 "이번 턴 검색 청크" |
| `tools` | 이 턴의 도구 호출 · 결과 (아래) | 근거 판정 "이번 턴 도구 결과" |
| `memory` | 이 턴에 모델이 본 요약 맥락 | 코드 대조 전용 (판정 모델에는 안 넘긴다) |
| `labels` | 다섯 축 (아래) | 결과 파일 · 전달본에 그대로 |

### `tools[]` — 도구 엔트리

```json
{"calls": [{"name": "gw-quota-lookup", "arguments": "{\"tier\": \"standard\"}"}],
 "outputs": ["{\"per_minute\": 300}"]}
```

- **청크로 쓰는 것은 `outputs` 뿐이다.** `calls` 는 출처 이름(`tool:<name>`)에만 쓴다.
- `calls[i]` 와 `outputs[i]` 의 짝을 가정하지 않는다. 엔트리 하나에 호출 여럿 · 결과 여럿이 묶여도 된다.
- 출력이 JSON 이면 **문자열로 직렬화해서** 넣는다. 호출 기록 없이 결과 문자열만 있으면
  `{"calls": [], "outputs": ["..."]}`.
- `history.tools[]` 의 엔트리에는 `turn`(그 도구를 부른 앞 턴 번호)이 더 붙는다.

### `history` — 모델이 턴 N 을 답할 때 실제로 받은 앞 맥락 (~N-1)

| 필드 | 뜻 | 쓰는 곳 |
|---|---|---|
| `messages` | 앞 대화. user · assistant 를 원래 순서대로 | 불만 판정의 history, 질문 맥락 |
| `retrieved` | 앞 턴들의 검색 청크 | 근거 판정 "앞 턴 근거" |
| `tools` | 앞 턴들의 도구 엔트리 (`turn` 포함) | 근거 판정 "앞 턴 근거" |
| `memory` | 앞 맥락의 요약 | 코드 대조 전용 |

- **`null` 과 빈 값은 다른 사실이다.** `null` 은 "이 시스템은 앞 맥락을 기록하지 않는다" —
  앞 턴 누락 플래그를 판정하지 않고, 불만 판정 history 는 빈다. 빈 리스트 · `""` 는 "모델에
  정말 아무것도 안 넣었다".
- conv-parse 는 앞 턴을 추정해서 채우지 않는다. 시스템이 기록하는 것이 사실이다.

### `prior_turn_count`

대화에서 턴 N 앞에 있던 턴 수. 첫 턴이면 `0`. `history.messages` 의 user 메시지 수가 이보다
적으면 **앞 턴 누락** 플래그가 선다 — 모델이 앞 턴을 못 봤거나 로그가 떨어뜨렸다.

### `followup` — 불만 턴 N+1

| 필드 | 뜻 |
|---|---|
| `turn` · `event_time` | 결과 식별자 `turn` · `event_time` |
| `question` | 답변에 대한 사용자 반응. 불만 판정이 읽는 신호다 |

### `labels` — 다섯 축 (턴 N 대상)

conv-parse 는 **읽지 않는다.** 결과 파일에 블록째, 전달본 `meta_data` 에 결과 라벨만 싣는다.
축마다 값이 없으면 `null`.

| 키 | 축 | 모양 | 전달본 `meta_data` |
|---|---|---|---|
| `failure_answer_keywords` | 0 | `[str]` (빈 리스트 = 키워드 없음) | `실패_키워드` |
| `query_category_domain` | 1 | `{"result": str, "alternatives": [alt]}` | `질문_도메인` ← `result` |
| `query_category_request` | 2 | `{"result": str, "alternatives": [alt]}` | `요청_유형` ← `result` |
| `context_category` | 3 | `str` | `맥락_분류` |
| `emotion` | 4 | `{"result": str, "score": number, "alternatives": [alt]}` | `감정` ← `result` |

`alt` = `{"label": str, "name": str, "probability": number}`. 원본 키 이름이 달라도
(`prob` · `lable` 등) 이 이름으로 바꿔 넣는다.

원본 컬럼과의 대응 (참고):

| 원본 | 규정 |
|---|---|
| `failure_answer_keywords` | `labels.failure_answer_keywords` |
| `query_category_domain` · `query_category_domain_alternatives` | `labels.query_category_domain.result` · `.alternatives` |
| `query_category_request` · `query_category_request_alternatives` | `labels.query_category_request.result` · `.alternatives` |
| `context_category` | `labels.context_category` |
| `emotion_result` · `emotion_score` · `emotion_alternatives` | `labels.emotion.result` · `.score` · `.alternatives` |

`llm_eval_*` 는 쓰지 않는다 (축 3 이 대신한다).

## 타입 규칙 — 변환 코드가 지킬 것

- **모든 키가 있어야 한다.** 값이 없으면 키를 빼지 말고 규정된 빈 값(`""` · `[]`)이나,
  허용된 곳에서만 `null`.
- `null` 이 허용되는 곳: `history`, `labels` 의 각 축. 그 밖은 거부한다.
- 리스트는 JSON 배열로. **JSON 을 담은 문자열**(`"[\"a\"]"`)은 받지 않는다.
- 숫자는 숫자로, `turn` 은 정수로. `"3"` · `"true"` 는 받지 않는다.
- `followup.turn` 은 `answer_turn.turn + 1` 이어야 한다.
- 모르는 키는 거부한다 — 오타가 조용히 무시되지 않게.

어긋나면 줄 번호와 자리를 짚어 멈춘다:

```
cases.jsonl:17 answer_turn.retrieved — 리스트여야 한다 (받은 것: str)
cases.jsonl:20 history.tools[0].outputs[1] — 문자열이어야 한다 (받은 것: dict)
```

한 줄이라도 어긋나면 아무것도 판정하지 않는다. 틀린 짝으로 판정하면 결과가 조용히 틀린다.

## 결과에 실리는 자리

| 입력 | 결과 파일 `turns[]` | 전달본 사례 `분석.meta_data` |
|---|---|---|
| `chat_id` · `followup.turn` | `chat_id` · `turn` | `대화` · `턴` |
| `user.*` | `axes.부서 · 직급 · 직무` | `부서` · `직급` · `직무` |
| `answer_turn.answer_model` | `axes.answer_model` | `답변_모델` |
| `answer_turn.labels` | `labels` (블록 그대로) | 다섯 축의 결과 라벨 |

## 예시

```json
{
  "format_version": 1,
  "chat_id": "C-0001",
  "user": {"dept": "플랫폼개발팀", "job_grade": "선임", "job_name": "백엔드 개발"},
  "answer_turn": {
    "turn": 4,
    "event_time": "2026-09-18 10:27:40.112",
    "question": "그럼 우대 등급으로 올리면 분당 몇 건까지 돼?",
    "answer": "우대 등급은 시간당 50,000건까지 호출할 수 있습니다.",
    "answer_model": "gpt-x-2026-09",
    "answered_by": "portal", "ask_on": "portal", "fallback": "",
    "retrieved": ["[게이트웨이 FAQ / Q7] 분당 버스트 한도는 일반 등급 300건, 우대 등급 1,500건이다."],
    "tools": [{"calls": [{"name": "gw-quota-lookup", "arguments": "{\"tier\": \"premium\"}"}],
               "outputs": ["{\"per_minute\": 1500, \"per_hour\": 50000}"]}],
    "memory": "사용자는 호출 제한을 분당 기준으로 알고 싶어 한다.",
    "labels": {
      "failure_answer_keywords": ["시간당"],
      "query_category_domain": {"result": "시스템/툴",
                                "alternatives": [{"label": "E", "name": "시스템/툴", "probability": 0.9712}]},
      "query_category_request": {"result": "수치 확인",
                                 "alternatives": [{"label": "D", "name": "수치 확인", "probability": 0.88502}]},
      "context_category": "심화 확장",
      "emotion": {"result": "매우 부정", "score": 6.1,
                  "alternatives": [{"label": "I", "name": "매우 부정", "probability": 0.66}]}
    }
  },
  "history": {
    "messages": [{"role": "user", "content": "사내 API 게이트웨이 호출 제한이 얼마야?"},
                 {"role": "assistant", "content": "일반 등급은 시간당 10,000건입니다."}],
    "retrieved": ["[API 게이트웨이 운영 안내 v3.2 / 2.1] 일반 등급 시간당 10,000건."],
    "tools": [{"turn": 2, "calls": [{"name": "gw-quota-lookup", "arguments": "{\"tier\": \"standard\"}"}],
               "outputs": ["{\"per_minute\": 300, \"per_hour\": 10000}"]}],
    "memory": ""
  },
  "prior_turn_count": 3,
  "followup": {"turn": 5, "event_time": "2026-09-18 10:28:55.407",
               "question": "시간당 말고 분당이라고 몇 번을 말해"}
}
```

이 예시는 `prior_turn_count` 3 에 user 메시지가 1개라 앞 턴 누락 플래그가 선다.
