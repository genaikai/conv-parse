"""필터가 넓게 잡아서 들어온 정상 턴.

정상(후속 발화가 답변을 문제 삼지 않음)은 챗봇 지표가 아니라 **필터 지표**다. 필터는 실행 환경에 있어 여기서 못
고치므로, 이 건수가 그쪽으로 돌아가는 피드백이다.

0 건이라고 좋은 게 아니다. 필터가 너무 좁아 놓치고 있다는 뜻일 수도 있어서,
필터 리포트와 짝으로 읽어야 한다.
"""

NAME = "filter FP"


def process_data(ctx) -> tuple[list, list]:
    # 판정된 턴만으로 센다. eval 라벨 분포는 llm_eval 폐기로 뺐다 (docs/input_spec.md).
    normal = [t for t in ctx.turns if t.verdict and t.verdict.bucket == "normal"]
    if not normal:
        return [], []

    share = 100 * len(normal) / max(1, len(ctx.turns))
    metrics = [(NAME, f"{len(normal):,} / {len(ctx.turns):,} ({share:.0f}%) 정상")]
    notes = [f"필터 오탐 후보 {len(normal)}건. 챗봇이 아니라 필터를 볼 것."]
    return metrics, notes
