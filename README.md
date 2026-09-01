# PUBG Telemetry Watch

배틀그라운드 공식 개발자 API의 매치 텔레메트리를 수집해 룰 기반 이상 신호와 근거 이벤트를
`reports/review-queue.md`에 정리한다. 결과는 자동 확정이 아니라 사람이 확인할 검토 큐다.

## 파이프라인

```text
PUBG API / telemetry CDN
          ↓
Bronze 원문(write-once) → Silver 검증·정규화(v3 비식별) → Gold 신호·통계
          └──────────── data manifest(SHA-256·lineage·DQ) ─→ REVIEW report
```

새 수집은 gzip을 해제하기 전에 수신 byte를 Bronze에 보존한다. 기존 v1/v2 해제 JSON도 삭제하지
않고 `legacy_decoded_json`으로 계층화했다. 일반 파일시스템에서 처리하므로 분산 저장소의 보장을
주장하지 않으며, atomic replace·checksum·품질 게이트가 제공하는 범위만 보장한다.

## 버전별 검증 목표

| 버전 | 확인하려는 것 | 현재 상태 |
|---|---|---|
| v1 MVP(1~2일) | 실 API 데이터가 근거 리포트까지 end-to-end로 흐르는가 | 공개 3판 완료 |
| v2 후속 실험 | 정상 상위권이 현 R2에서 과도하게 REVIEW 후보가 되는가 | top10 초기 기준선 완료 |
| v3 장기 로드맵 | 모드 통제·독립 holdout의 top100에서도 v2 결과가 재현되는가 | 실행기·DQ 검증 완료, 실 API 표본 미수집 |

표본 계약·지표·해석 범위·성공/중단 조건의 정본은
[`PLANNING.md` §8](PLANNING.md#8-버전별-실험-계약-목표방법론-정본)이다.
통계 근거는 [`v3-statistical-validation.md`](docs/methodology/v3-statistical-validation.md), 데이터
계약은 [`medallion-data-pipeline.md`](docs/architecture/medallion-data-pipeline.md)에 있다.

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
python -m src.medallion --versions v1
```

2026-09-01 실측 표본은 3판(`squad` 2, `squad-fpp` 1), 맵은 `Baltic_Main` 2판과
`Tiger_Main` 1판이었다. 원시 이벤트 106,792개를 순회하고 관련 이벤트 51,995개를 집계해
REVIEW 신호 7건을 만들었다. 리포트는 다음처럼 닉네임을 마스킹하고 근거를 인용한다.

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

2026-09-01 현재 시즌 실측은 `squad-fpp` 리더보드 top10의 최근 2~5판(평균 4.4), 고유
38판이었다. 최근 매치는 모드로 재필터링하지 않아 여러 모드가 섞였다. 공격 30회
이상 관측 30건/9명의 명중 효율 평균은 0.4259, 표준편차는 0.5248이었다. 엘리트 통합분포의
z>3 후보는 1/30(3.33%)이었지만 현 매치별 R2에서 top10 대상 신호는 기록되지 않았다.
이는 독립 정답에 기반한 확정 비율이 아니다. 임계값은 변경하지 않았으며 결정 근거는
`docs/adr/001-elite-r2-baseline.md`에 있다.

## v3 — top100 독립 holdout

프로토콜 `v3-r2-top100-1`은 rank 10명 구간마다 calibration 4명·holdout 6명으로 나눈다.
플레이어별 API 순서 앞 5개를 동결하고, 공유 match는 한 명에게만 귀속하며, metadata가 정확히
`squad-fpp`인 match만 분석한다. 1차는 holdout 플레이어당 첫 평가 완료 1건의 단측 95% 정확
이항 경계, 2차는 모든 평가 완료 관측의 Wilson 구간과 player-cluster bootstrap이다.

네트워크 단계에는 사람이 정한 session ID가 필수다. 같은 세션의 `init`과 `collect`는 같은 ID를
써야 하며, 합계 60회에 도달하면 새 세션 ID로 재개한다. 성공 cache는 다시 호출하지 않는다.
호출 원장은 단일 수집 프로세스를 전제로 하므로 `init`·`collect`를 병렬 실행하지 않는다.

```bash
python -m src.v3 init --run-id <season-run> --session-id <session-1> --api-call-limit 60
python -m src.v3 collect --run-id <season-run> --session-id <session-1> --api-call-limit 60
# 예산 소진 뒤 같은 run을 새 세션으로 재개
python -m src.v3 collect --run-id <season-run> --session-id <session-2> --api-call-limit 60
python -m src.v3 evaluate --run-id <season-run>
```

현재는 실 API를 추가 호출하지 않고 top100·합성 match 100개로 전체 오프라인 평가 경로를 검증했다.
split 40/60, 1차 60명, DQ PASS, Silver/Gold 비식별이 재현됐다. 이 합성값은 실험 결과가 아니라
실행기 검증값이다. 실 v3 완료에는 1차 59명과 2차 평가 완료 150건이 모두 필요하다.

사전 운영 기준은 정상 참조군 1차 후보율 5% 미만이다. 사람 판독 전에는 확정 오탐률이 아니라
`REVIEW` 후보율로만 해석한다. 사람 판독은 실험·검증이 끝난 뒤 사용자 요청 시 별도 수행하며
v3 완료를 막지 않는다. 어떤 통계 결론도 승인 없이 R2 임계값을 바꾸지 않는다.

## 데이터 품질 결과

```bash
python -m src.medallion --versions v1 v2
```

2026-09-01 현재 v1은 artifacts 8개·ERROR 0, v2는 artifacts 78개·ERROR 0이다. 각 버전의 WARN
1건은 과거 실행에서 API JSON 전송 원문을 저장하지 않았다는 이력이다. 존재하는
telemetry와 parsed 결과는 38판 모두 event count가 일치했고 checksum·lineage를 manifest에
기록했다. 정본은 `data/manifests/v1.json`, `v2.json`이며 `data/`는 커밋하지 않는다.

## 알려진 한계

- R1은 차량만 제외하며 낙하산·리바이브 이동은 아직 구분하지 않는다.
- v1 3판, v2 적격 관측 30건은 작은 표본이라 일반화할 수 없다.
- v2는 `pc-as` 단일 지역·현재 시즌 top10이며 최근 38판의 모드가 혼합돼 지역·시즌·모드·생존시간 편향이 남는다.
- 공격 30회 미만 플레이어-매치는 R2 표본에서 제외된다.
- v2 산출물은 적격 관측과 실제 R2 평가 완료·스킵 분모를 완전히 분리하지 않는다.
- v3는 `pc-as` 한 지역·한 season의 top100 정상 참조 가정이며 전체 플레이어를 대표하지 않는다.
- 같은 플레이어의 반복 match와 제한된 cluster 수 때문에 v3 2차 구간도 근사치다.
- 과거 v1/v2는 압축 전송 byte와 API JSON 원문을 소급 복원할 수 없다. 새 수집부터만 완전 보존된다.

## 정직 경계

1. 신호는 검토 후보이며 오탐을 전제로 사람이 최종 확인한다.
2. 룰은 통계 기준선 수준이며 ML·안티치트 실무를 주장하지 않는다.
3. 본인 계정 매치 등 공개 API 범위의 데이터만 사용한다.
