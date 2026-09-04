# PUBG Telemetry Watch

> **3분 요약.** PUBG 공식 API와 telemetry에서 매치 이벤트를 수집해 Bronze, Silver, Gold와 SHA-256 lineage, DQ manifest로 검증하고, 룰 기반 이상 신호를 사람 검토 큐(`REVIEW`)로 낸다. 자동 판정 시스템이 아니며 탐지 성능을 주장하지 않는다. 결과는 아래 표가 전부이며 표본 미달과 중단 상태까지 그대로 공개한다. 이 저장소가 보이려는 것은 탐지가 아니라 검증 규율이다. 원시 이벤트 판독으로 데이터 계약을 고쳤고, 사전 등록한 protocol을 결과 확인 뒤 바꾸지 않았으며, API 호출을 원장으로 남겼다. 완료된 v3는 in-memory SQLite의 관계형 제약과 복합 SQL로 기존 Gold를 다시 검산한다.
>
> | 단계 | 표본 | 결과 |
> |---|---|---|
> | v1 | 공개 sample 3판, 원시 106,792 이벤트 | 구 룰 REVIEW 7건 → 원시 이벤트 판독 후 새 룰 0건 |
> | v2 | legacy `rules-event-count-1`: 리더보드 top10, 38판 | R2 기준선 산출(z>3 1/30). 모드 혼합으로 매치별 후보율은 산출하지 않음 |
> | v3 | legacy protocol 2: 고정 후보 425 match·API 437회·3,472,209 이벤트; 현행 protocol 3: preflight만 실행 | protocol 2는 0/24·0/80, Wilson 상한 4.58%, `INTERMEDIATE`; protocol 3은 수집·평가 미실행 |
> | first-nail | 적격 독립 참조 양성 0/20 · 음성 0/20 | `STOPPED_NO_MATCH_LEVEL_REFERENCE`, 평가 코드 미작성 |

전체 연구 과정·기술 스택·의사결정·결과는 편집 가능한 단일 파일
[`HTML + inline SVG 연구 발표 덱`](docs/research-presentation.html)에 정리했다. 브라우저에서 열어
화살표로 이동하고, `O`로 전체 보기를 전환하며, 인쇄 메뉴에서 PDF로 저장할 수 있다.

배틀그라운드 공식 개발자 API의 매치 텔레메트리를 수집해 룰 기반 이상 신호와 근거 이벤트를
`reports/review-queue.md`에 정리한다. 결과는 자동 확정이 아니라 사람이 확인할 검토 큐다.

## 파이프라인

```text
PUBG API / telemetry CDN
          ↓
Bronze 원문(write-once) → Silver 검증·정규화(v3 비식별) → Gold 신호·통계
          └──────────── data manifest(SHA-256·lineage·DQ) ─→ REVIEW report
                                      └─→ in-memory SQLite audit
```

새 수집은 gzip을 해제하기 전에 수신 byte를 Bronze에 보존한다. 기존 v1/v2 해제 JSON도 삭제하지
않고 `legacy_decoded_json`으로 계층화했다. 일반 파일시스템에서 처리하므로 분산 저장소의 보장을
주장하지 않으며, atomic replace·checksum·품질 게이트가 제공하는 범위만 보장한다.

## 버전별 검증 목표

| 버전 | 확인하려는 것 | 현재 상태 |
|---|---|---|
| v1 MVP(1~2일) | 실 API 데이터가 근거 리포트까지 end-to-end로 흐르는가 | 공개 3판 완료 |
| v2 후속 실험 | 정상 상위권이 현 R2에서 과도하게 REVIEW 후보가 되는가 | legacy 룰의 top10 초기 기준선 완료 |
| v3 장기 로드맵 | 모드 통제·기존 match 제외 top100 내부 holdout에서 v2 결과가 재현되는가 | legacy protocol 2는 425/425·`INTERMEDIATE`; 현행 protocol 3은 preflight 중단 |
| 외부 일반화 gate | 독립 player-match 참조로 동결 룰을 검증할 수 있는가 | 엄격 적격 0/20+0/20, 계획 중단 |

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

설치 후 공개 합성 매치를 포함한 전체 회귀 게이트를 실행한다. `python` 명령이 없는 환경에서는
같은 명령의 `python`을 `python3`으로 바꾼다.

```bash
python -m unittest discover -s tests -v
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
`Tiger_Main` 1판이었다. 구 `rules-event-count-1`은 원시 이벤트 106,792개를 순회하고 관련
이벤트 51,995개를 집계해 REVIEW 신호 7건을 만들었다. 아래는 당시의 마스킹된 예시다.

```text
[R3_kill_burst] pla***
관측값 3 / 기준 3 kills/12s
근거 이벤트: kill_times=[1788132836.5, 1788132840.7, 1788132846.8]
판정: REVIEW
```

2026-09-02 사람 판독에서는 R2 두 건의 39·115개 피해 이벤트 중 각각 35·108개가 피해량 0인
`Damage_DBNO` 상태 이벤트였고, 실제 공격 ID와 연결된 양수 피해만으로 진단 재계산한 z는
0.65·-0.32였다. R3 다섯 건은 모두 DBNO 정산을 포함했다. 승인된 `rules-event-context-2`는
groggy 246건을 포함한 관련 이벤트 52,241개를 집계해 같은 3판에서 REVIEW 0건·DQ PASS를 냈다.
AI 유형은 제거하지 않고 향후 R3 신호의 별도 층으로 남긴다. 근거와 결정은
[`ADR 009`](docs/adr/009-v1-human-review.md)와
[`ADR 010`](docs/adr/010-event-context-rule-protocol.md)에 있다.

## v2 — 엘리트 R2 기준선

v1과 같은 API 세션에서 이어 실행하면 인증 API 총 60회를 넘지 않도록 56회로 제한한다.
각 인증 요청 사이는 코드에서 7초 이상 대기한다.
[공식 규정](https://documentation.pubg.com/en/rate-limits.html)상 `/matches`와 telemetry 엔드포인트는 rate limit 대상이 아니며 API 키 한도에 계산되지 않는다. 60회·7초는 공식 한도가 아니라 이 프로젝트가 스스로 정한 계약이다.

```bash
python -m src.elite --platform-region pc-as --shard steam --mode squad-fpp \
  --top 10 --matches-per-player 5 --api-call-limit 56
```

2026-09-01 현재 시즌 구 protocol 실측은 `squad-fpp` 리더보드 top10의 최근 2~5판(평균 4.4), 고유
38판이었다. 최근 매치는 모드로 재필터링하지 않아 여러 모드가 섞였다. 공격 30회
이상 기술 관측 30건/9명의 `damage_events/attacks` 프록시 평균은 0.4259, 표준편차는
0.5248이었다. 통합분포의 z>3 후보는 1/30(3.33%)이었고 현 매치별 R2 후보 기록은 0건이다.
다만 과거 파일에는 실제 `evaluated/skipped` 분모가 없어 `0/30` 또는 0%로 해석하지 않는다.
임계값은 변경하지 않았으며 결정 근거는
`docs/adr/001-elite-r2-baseline.md`에 있다.
이 legacy 파일은 대상 매핑이 없어 새 R2로 소급하지 않는다. 다음 수집부터 양수 피해와 공격 ID가
연결된 `rules-event-context-2`를 사용한다.

## v3 — top100 내부 holdout

> 현재는 독립 참조 gate가 중단 상태이므로 아래 네트워크 명령을 실행하지 않는다. 기존 실행의
> 재현 절차로만 보존한다.

완료된 프로토콜 `v3-r2-top100-2`는 v2를 탐색 단계로 두고 top100 전원을 당시 룰의 내부 holdout으로
사용한다. 플레이어별 API 순서 앞 5개에서 v1/v2 match를 보충 없이 제외하고, 공유 match는 한
명에게만 귀속하며, metadata가 정확히 `squad-fpp`인 match만 분석한다. 1차는 플레이어당 첫 평가
완료 1건의 단측 95% 정확 이항 경계, 2차는 모든 평가 완료 관측의 Wilson 구간과
player-cluster bootstrap이다.

새 실행은 `v3-r2-top100-3`으로 분리하며 R2 분자에 양수 피해·공격 ID 연결 계약을 적용한다.
이 protocol은 v1/v2 match와 모든 이전 v3 동결 후보를 최근 5개에서 보충 없이 제외하고,
그 source hash와 교집합 0을 DQ에 고정한다. 완료된 protocol 2의 제외 정책과 산출물은 바꾸지 않는다.
R2 값은 여전히 고유 명중률이 아닌 유효 `damage_events/attacks` 프록시다. 공격 30회 이상 플레이어 풀이
8명 미만이면 일반 표본 스킵, 8~10명이면 `z>3.0`이 수학적으로 불가능한 구조적 스킵, 11명
이상만 평가 분모로 센다. 이 경계와 후보 여부는 서로 배타적인 상태로 저장한다.

네트워크 단계에는 사람이 정한 session ID가 필수다. 같은 세션의 `init`과 `collect`는 같은 ID를
써야 하며, 합계 60회에 도달하면 새 세션 ID로 재개한다. 성공 cache는 다시 호출하지 않는다.
호출 원장은 단일 수집 프로세스를 전제로 하므로 `init`·`collect`를 병렬 실행하지 않는다.

```bash
python -m src.v3 init --run-id <season-run> --session-id <session-1> --api-call-limit 60
python -m src.v3 preflight --run-id <season-run>  # PASS여야 collect 가능
python -m src.v3 collect --run-id <season-run> --session-id <session-1> --api-call-limit 60
# 예산 소진 뒤 같은 run을 새 세션으로 재개
python -m src.v3 collect --run-id <season-run> --session-id <session-2> --api-call-limit 60
python -m src.v3 evaluate --run-id <season-run>
```

합성 top100에서는 기존 표본 대역 1개를 제외해 전체 오프라인
평가 경로를 검증했다. holdout 100명, 1차 99명, DQ PASS, prior match 교집합 0과 Silver/Gold
비식별이 재현됐다. 이 합성값은 실험 결과가 아니라
실행기 검증값이다. 실 v3 완료에는 1차 59명과 2차 평가 완료 150건이 모두 필요하다.

protocol 2 실 snapshot(채취 2026-09-01 13:20:50 UTC, 평가 완료 2026-09-02 00:50:46 KST)은 top100, 공유 match 단일 귀속 뒤 고정 후보 425개다. v1/v2와 겹친
최근 reference 39개는 뒤 순번 보충 없이 제외했다. 인증 API 8개 세션 437회로 전량 처리해
`ready=93`, `mode_excluded=332`, `pending=0`, API·data 오류 0으로 종료했다. 준비된 93판의
3,472,209개 이벤트에서 `evaluated=80`, `target_below_min_attacks=9`,
`match_pool_below_8=2`, `match_pool_below_signal_capable=2`로 분모 등식이 일치했다.

1차 결과는 REVIEW 후보 0/24명으로 사전 최소 59명 미달이다. 2차는 0/80건,
Wilson 95% 구간 0~4.58%였지만 사전 최소 150건에 미달했다. 따라서 수치적 상한이 5%
아래여도 운영 기준을 지지한다고 결론내지 않고 최종 상태를 `INTERMEDIATE`로 동결했다.
평가 관측은 `Baltic_Main`·`Desert_Main`·`Neon_Main`·`Tiger_Main` 순으로
19·20·21·20건이었고 순위 1~10 구간은 평가 관측이 0건이어서, 대상 모드
필터 후 커버리지가 top100 전체를 대표하지 않는다. 회고 preflight는 reference 보유
92명·단일 귀속 후보 소유 90명으로 FAIL이었고, 순위 1~10은 prior 제외 39건이 집중돼
2명·4건만 남았다. 따라서 v3 실결과는 top100 전체가 아닌 가용성 조건부 24명의 결과다.

Gold manifest는 artifact 631개의 checksum·lineage, snapshot 재현성, prior 교집합 0,
Silver 비식별을 검사해 DQ PASS다. 첫 세션에서 원장 기준 7초보다 0.001314초 짧은 호출 간격과
회고 코호트 커버리지 FAIL을 WARN 2건으로 보존했고, 마지막 세션 최소 간격은 7.000120초다. 결과를 본 뒤
현 표본을 늘리거나 임계값을 바꾸지 않았다. 종료 결정은
`docs/adr/007-v3-frozen-sample-closure.md`, 후속 fail-fast은 `docs/adr/008-v3-collection-preflight.md`다.
protocol 2 artifact 631개는 checksum PASS 상태로 보존하며 새 룰로 사후 재계산하지 않았다.

2026-09-02 protocol 3 첫 `init`은 이전 표본 466개를 제외한 새 snapshot을 인증 API 12회로
동결했다. 같은 시즌 top100 중 95명이 protocol 2와 겹쳤고 최근 reference 371건이 제외되어,
source 31명·owner 30명·고유 후보 119건만 남았다. 이전 후보와 교집합은 0이지만 1차 최대 30명
및 2차 최대 119건으로 사전 최소 59명·150건에 못 미쳐 preflight FAIL로 collect를 시작하지 않았다.

사전 운영 기준은 정상 참조군 1차 후보율 5% 미만이다. 사람 판독 전에는 확정 오탐률이 아니라
`REVIEW` 후보율로만 해석한다. 사람 판독은 실험·검증이 끝난 뒤 사용자 요청 시 별도 수행하며
v3 완료를 막지 않는다. 어떤 통계 결론도 승인 없이 R2 임계값을 바꾸지 않는다.

## SQL로 Gold 재검산

완료된 protocol 2의 비식별 Silver observation과 manifest를 Python stdlib `sqlite3`의
`:memory:` 데이터베이스에 투영한다. 데이터베이스 파일과 새 Gold를 만들지 않으며 API도 호출하지 않는다.

```bash
python -m src.sql_audit --run-id v3-20260901-r2
```

```text
SQL audit: PASS observations=93 evaluated=80 primary=24 candidates=0
```

[`sql/v3_audit.sql`](sql/v3_audit.sql)은 다음 관계형 처리와 검사를 실행한다.

| SQL 기능 | 검증 대상 | 실측 결과 |
|---|---|---:|
| PK, FK, CHECK | player, match, observation 관계와 배타 상태 | 93 fact 적재 |
| 조건부 집계 | evaluated와 세 가지 skip 분모 | 80, 9, 2, 2 |
| `ROW_NUMBER` window | player별 첫 evaluated match | 24명 |
| 재귀 CTE | Gold에서 source까지 lineage | 721 edge, depth 3, cycle 0 |
| Gold 교차검증 | 분모, map, rank decile, 1차 표본 | 13/13 PASS |

공개 CI는 합성 observation으로 SQL 제약, window 선택, 빈 rank decile과 실패 동작을 검증한다.
위 93건 결과는 커밋하지 않은 로컬 v3 데이터의 checksum을 기준으로 재현했다. 이 SQL audit은
완료된 결과의 관계형 재검산이며 탐지 성능이나 전체 모집단 결과를 추가로 입증하지 않는다.
결정 근거는 [`ADR 014`](docs/adr/014-in-memory-sql-audit.md)에 있다.

## 독립 참조 first-nail

추가 API 수집 전에 현 룰과 무관한 동일 player-match 참조 양성 20건·음성 20건을 요구했다.
기존 v3 player 응답 200행(고유 105명)과 공식·연구 원천을 감사했지만 계정 현재 상태를 특정
match의 판독과 연결할 시각·match ID가 없어 엄격 적격 수는 0/20·0/20이었다. 따라서
`STOPPED_NO_MATCH_LEVEL_REFERENCE`를 발동했고 이번 단계의 API 호출은 0회, 평가 코드는 만들지 않았다.
분모가 0이므로 혼동행렬과 정확 이항구간도 산출하지 않았다.

40건 균형 표본이 확보되더라도 혼동행렬과 민감도·특이도의 양측 95% Clopper–Pearson 구간만
계산한다. 표본의 양성 비율을 50%로 고정했으므로 모집단 정확도·예측도·발생률이나 전체 서비스
일반화는 추정하지 않는다. 계약·기각한 원천·재개 조건은
[`PLANNING.md` §8.5](PLANNING.md#85-외부-일반화-전-독립-참조-first-nail)와
[`ADR 012`](docs/adr/012-independent-match-reference-first-nail.md)에 있다.

## 데이터 품질 결과

```bash
python -m src.medallion --versions v1 v2
```

2026-09-02 현재 v1은 artifacts 8개·ERROR 0·WARN 1, v2는 artifacts 78개·ERROR 0·WARN 2,
v3는 artifacts 631개·ERROR 0·WARN 2·DQ PASS다.
버전별 WARN 1건은 과거 실행에서 API JSON 전송 원문을 저장하지 않았다는 이력이고, v2의 추가
WARN은 실제 R2 평가 분모 미기록이다. 존재하는
telemetry와 parsed 결과는 38판 모두 event count가 일치했고 checksum·lineage를 manifest에
기록했다. 정본은 `data/manifests/v1.json`, `v2.json`이며 `data/`는 커밋하지 않는다.

## 알려진 한계

- R1은 차량만 제외하며 낙하산·리바이브 이동은 아직 구분하지 않는다.
- v1 3판, v2 적격 관측 30건은 작은 표본이라 일반화할 수 없다.
- v2는 `pc-as` 단일 지역·현재 시즌 top10이며 최근 38판의 모드가 혼합돼 지역·시즌·모드·생존시간 편향이 남는다.
- R2는 유효 `damage_events/attacks` 프록시라 한 공격의 다중 피해를 구분한 고유 명중률이 아니다.
- R3는 DBNO groggy 이벤트가 누락되면 해당 kill을 행동 시간창에서 제외하므로 불완전 telemetry에서 미탐 가능성이 있다.
- AI 유형은 제외하지 않고 층화만 하므로 표본 구성에 따른 후보율 차이는 별도 해석이 필요하다.
- 공격 30회 미만과 평가 가능 풀 11명 미만 플레이어-매치는 R2 평가 분모에서 제외된다.
- 과거 v2 산출물은 실제 R2 평가 완료·스킵 분모를 기록하지 않아 후보율을 소급 계산할 수 없다.
- v3는 `pc-as` 한 지역·한 season의 top100 내부 holdout이며 player 중복 가능성 때문에 외부 검증이 아니다.
- v3는 최근 5개를 먼저 고정한 뒤 모드를 필터해 425개 중 332개가 제외됐고, 결과적으로 24명·80건만 평가돼 사전 표본 기준을 달성하지 못했다.
- v3의 prior 제외 39건은 순위 1~10에 전부 집중됐고 보충을 금지해, top100 코호트와 실제 평가 표본이 다르다.
- 같은 플레이어의 반복 match와 24개 cluster만 남아 v3 2차 구간·bootstrap은 제한적이다.
- 동일 player-match의 독립 참조 양성·음성 표본을 확보하지 못해 현 결과로 정확도나 일반화를 주장할 수 없다.
- 과거 v1/v2는 압축 전송 byte와 API JSON 원문을 소급 복원할 수 없다. 새 수집부터만 완전 보존된다.

## 정직 경계

1. 신호는 검토 후보이며 오탐을 전제로 사람이 최종 확인한다.
2. 룰은 통계 기준선 수준이며 ML·안티치트 실무를 주장하지 않는다.
3. 공개 API 범위의 데이터만 사용한다. 표본은 공개 sample 매치 3판과 pc-as 리더보드 상위 플레이어의 최근 매치이며, 본인 계정 매치는 포함하지 않았다.

## 데이터 출처와 상표 고지

데이터 출처는 [PUBG Developer API](https://documentation.pubg.com/)와 telemetry CDN이다. 이 공개
저장소는 원시 telemetry·match 데이터를 포함하거나 독립 배포하지 않는다. 상표 고지는
[PUBG Developer Terms of Use](https://developer.pubg.com/tos)를 따른다.

> PUBG, PLAYERUNKNOWN’S BATTLEGROUNDS and all related logos are trademarks of PUBG Corporation or its affiliates.
