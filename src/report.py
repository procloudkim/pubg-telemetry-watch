"""신호 → 근거 인용 검토 리포트(reports/review-queue.md)."""
import argparse
import json
from collections import Counter
from datetime import datetime, timezone
from .common import DATA, GOLD, REPORTS, atomic_write_bytes
from .medallion import materialize_v1, verify_manifest

RULE_KO = {"R1_speed": "도보 이동속도 상한 초과 (차량 구간 제외)",
           "R2_hit_ratio": "유효 피해 이벤트·공격 프록시가 매치 분포 대비 이상치",
           "R3_kill_burst": "행동 시각 기준 짧은 시간 내 다수 킬"}

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--match")
    args = parser.parse_args()
    if args.match:
        signals = json.loads((DATA / "signals.json").read_text(encoding="utf-8"))
        if any(row.get("match_id") != args.match for row in signals):
            raise SystemExit("합성 게이트 signal match_id 불일치")
        known = json.loads((DATA / "manifest.json").read_text(encoding="utf-8"))
        manifest = [next((row for row in known if row.get("match_id") == args.match),
                         {"match_id": args.match, "mode": "synthetic", "map": "synthetic"})]
    else:
        materialize_v1()
        verify_manifest("v1")
        signals = json.loads((GOLD / "v1" / "signals.json").read_text(encoding="utf-8"))
        manifest = json.loads((DATA / "manifest.json").read_text(encoding="utf-8"))
    modes = Counter((m.get("mode") or "unknown") for m in manifest)
    maps = Counter((m.get("map") or "unknown") for m in manifest)
    counts = lambda values: ", ".join(f"`{name}` {count}판" for name, count in sorted(values.items())) or "없음"
    REPORTS.mkdir(exist_ok=True)
    lines = ["# Review Queue — 이상 플레이 신호",
             "## 표본 구성",
             f"- 매치 수: **{len(manifest)}판**",
             f"- 모드: {counts(modes)}",
             f"- 맵: {counts(maps)}", "",
             f"생성: {datetime.now(timezone.utc).isoformat(timespec='seconds')} · 신호 {len(signals)}건", "",
             "> 이 목록은 검토 후보다. 자동 확정이 아니며, 오탐을 전제로 사람이 근거를 확인한다.", ""]
    if not signals:
        lines.append("신호 없음 — 수집된 매치에서 룰 임계값을 넘는 패턴이 없었다.")
    for i, s in enumerate(sorted(signals, key=lambda x: (x["match_id"], x["rule"])), 1):
        lines += [f"## {i}. [{s['rule']}] pla***",
                  f"- 매치: `{s['match_id']}`",
                  f"- 룰: {RULE_KO.get(s['rule'], s['rule'])} — 관측값 **{s['value']}** / 기준 {s['threshold']}",
                  f"- 근거 이벤트: `{json.dumps(s['evidence'], ensure_ascii=False)}`"]
        if s.get("victim_type_stratum"):
            lines.append(f"- 대상 유형 층: `{s['victim_type_stratum']}`")
        lines += ["- 판정: **REVIEW** (사람 확인 대기)", ""]
    atomic_write_bytes(REPORTS / "review-queue.md", "\n".join(lines).encode())
    print(f"리포트: reports/review-queue.md ({len(signals)}건)")

if __name__ == "__main__":
    main()
