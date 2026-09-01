# PUBG Telemetry Watch

배틀그라운드 공식 개발자 API의 매치 텔레메트리를 수집해 룰 기반 이상 신호와 근거 이벤트를
`reports/review-queue.md`에 정리한다. 결과는 자동 확정이 아니라 사람이 확인할 검토 큐다.

## 파이프라인

```text
PUBG API → telemetry CDN(gzip) → parse → detect(R1/R2/R3) → REVIEW report
                                      └→ elite top10 R2 baseline
```

## 설치

Python 3.10 이상이 필요하다.

```bash
python -m venv .venv
source .venv/bin/activate          # Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -e .
```

저장소 루트의 `.env`에 `PUBG_API_KEY=<발급받은 키>` 한 줄을 둔다. `.env`, `data/`,
`reports/`는 커밋하지 않는다.

## v1 — 공개 표본 3판

```bash
python -m src.fetch --sample --limit 3 --shard steam
python -m src.parse
python -m src.detect
python -m src.report
```

2026-09-01 실측 표본은 3판(`squad` 2, `squad-fpp` 1), 맵은 `Baltic_Main` 2판과
`Tiger_Main` 1판이며 신호 7건이었다. 리포트는 다음처럼 닉네임을 마스킹하고 근거를 인용한다.

```text
[R3_kill_burst] pla***
관측값 3 / 기준 3 kills/12s
근거 이벤트: kill_times=[1788132836.5, 1788132840.7, 1788132846.8]
판정: REVIEW
```

## v2 — 엘리트 R2 기준선

v1과 같은 API 세션에서 이어 실행하면 인증 API 총 60회를 넘지 않도록 56회로 제한한다.
각 인증 요청 사이는 코드에서 7초 이상 대기한다.

```bash
python -m src.elite --platform-region pc-as --shard steam --mode squad-fpp \
  --top 10 --matches-per-player 5 --api-call-limit 56
```

2026-09-01 현재 시즌 실측은 top10의 최근 2~5판(평균 4.4), 고유 38판이었다. 공격 30회
이상 관측 30건/9명의 명중 효율 평균은 0.4259, 표준편차는 0.5248이었다. 엘리트 통합분포의
z>3 후보는 1/30(3.33%)이었지만 실제 매치별 R2의 엘리트 신호는 0/30(0.00%)이었다.
임계값은 변경하지 않았으며 결정 근거는 `docs/adr/001-elite-r2-baseline.md`에 있다.

## 알려진 한계

- R1은 차량만 제외하며 낙하산·리바이브 이동은 아직 구분하지 않는다.
- v1 3판, v2 적격 관측 30건은 작은 표본이라 일반화할 수 없다.
- v2는 `pc-as` 단일 지역·현재 시즌 top10이라 지역·시즌·생존시간 편향이 남는다.
- 공격 30회 미만 플레이어-매치는 R2 표본에서 제외된다.

## 정직 경계

1. 신호는 검토 후보이며 오탐을 전제로 사람이 최종 확인한다.
2. 룰은 통계 기준선 수준이며 ML·안티치트 실무를 주장하지 않는다.
3. 본인 계정 매치 등 공개 API 범위의 데이터만 사용한다.
