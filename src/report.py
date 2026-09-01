"""신호 → 근거 인용 검토 리포트(reports/review-queue.md)."""
import json
from datetime import datetime, timezone
from .common import DATA, REPORTS

RULE_KO = {"R1_speed": "도보 이동속도 상한 초과 (차량 구간 제외)",
           "R2_hit_ratio": "명중 효율이 매치 분포 대비 이상치",
           "R3_kill_burst": "짧은 시간 내 다수 킬"}

def main():
    signals = json.loads((DATA / "signals.json").read_text())
    REPORTS.mkdir(exist_ok=True)
    lines = ["# Review Queue — 이상 플레이 신호",
             f"생성: {datetime.now(timezone.utc).isoformat(timespec='seconds')} · 신호 {len(signals)}건", "",
             "> 이 목록은 검토 후보다. 치터 판정이 아니며, 오탐을 전제로 사람이 근거를 확인한다.", ""]
    if not signals:
        lines.append("신호 없음 — 수집된 매치에서 룰 임계값을 넘는 패턴이 없었다.")
    for i, s in enumerate(sorted(signals, key=lambda x: (x["match_id"], x["rule"])), 1):
        lines += [f"## {i}. [{s['rule']}] {s['player']}",
                  f"- 매치: `{s['match_id']}`",
                  f"- 룰: {RULE_KO.get(s['rule'], s['rule'])} — 관측값 **{s['value']}** / 기준 {s['threshold']}",
                  f"- 근거 이벤트: `{json.dumps(s['evidence'], ensure_ascii=False)}`",
                  "- 판정: **REVIEW** (사람 확인 대기)", ""]
    (REPORTS / "review-queue.md").write_text("\n".join(lines))
    print(f"리포트: reports/review-queue.md ({len(signals)}건)")

if __name__ == "__main__":
    main()
