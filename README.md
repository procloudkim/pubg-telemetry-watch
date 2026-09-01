# PUBG Telemetry Watch

배틀그라운드 공식 개발자 API의 매치 텔레메트리를 수집해, **이상 플레이 신호를 룰 기반으로 탐지하고
근거 이벤트가 인용된 검토 리포트**를 만든다. 자동 치터 판정이 아니라 사람이 검토할 신호 큐다.

## 흐름
```
player → match id → telemetry CDN(gzip, 키 불요) → 이벤트 파싱(위치·공격·킬)
  → 룰 탐지(이동속도 상한 / 명중률·헤드샷 비율 z-score / 킬 간격) → 검토 리포트(근거 이벤트 인용)
```

## 실행
```bash
export PUBG_API_KEY=...   # developer.pubg.com 무료 키 (.env 가능)
pip install -e .
python -m src.fetch --player <닉네임> --shard steam   # 본인 최근 매치
python -m src.detect && python -m src.report
```

## 정직 경계 (수정 금지)
- 신호는 검토 후보이지 치터 판정이 아니다 — 오탐 전제, 사람 검토가 최종
- 룰은 통계 기준선 수준이다. ML·안티치트 실무를 주장하지 않는다
- 본인 계정 매치 등 공개 API 범위의 데이터만 사용한다
