# 설계서 — PUBG Telemetry Watch

> 구현 인수인계용 정본. 기획 의도는 `PLANNING.md`. 코드는 이 설계와 일치하는 상태로 커밋돼 있다(스모크 통과).
> 버전별 목표·표본·검증 지표의 정본은 [`PLANNING.md` §8](PLANNING.md#8-버전별-실험-계약-목표방법론-정본)이며, 이 문서는 그 목표를 실행하는 구현 계약만 소유한다.

## 1. 아키텍처
```
[PUBG API / Telemetry CDN]
          │ 수신 byte write-once
          ▼
data/bronze/{version}/        API JSON·match metadata·telemetry 원문
          │ parse / validate
          ▼
data/silver/{version}/        정규화 parsed match·cohort·관측
          │ detect / aggregate
          ▼
data/gold/{version}/          R1/R2/R3 신호·v2 기준선·v3 통계 결과
          │ DQ PASS
          ├─→ data/manifests/ checksum·건수·lineage·품질 증거
          └─→ reports/review-queue.md
```
기존 `data/*.json`은 검수 호환 경로로 유지하되 정본은 계층 경로다. 과거 해제 JSON은
`legacy_decoded_json`으로 이관하고 삭제하지 않는다. 상세 계약은
[`docs/architecture/medallion-data-pipeline.md`](docs/architecture/medallion-data-pipeline.md)다.

실험용 graph 경로는 완료된 v3 protocol 2의 Silver observation이 채택한 match만 대상으로 한다.
Bronze roster를 기존 cohort `player_key`로 비식별 투영해 관계와 key 연결 및 manifest DAG를
메모리에서 감사하고 집계 보고서만 발행한다. 별도 graph 저장소와 Gold 변경은 하지 않는다.

DQ PASS 이후의 포트폴리오 검증 경로는 v3 Silver observation, Gold validation과 manifest를
in-memory SQLite에 투영한다. 이 경로는 관계형 제약, window function, 조건부 집계와 재귀 CTE로
동결 결과를 재검산하고 로컬 `reports/sql-audit.md`만 발행한다. 데이터베이스 파일과 새 Gold는
만들지 않으며 운영 저장소로 사용하지 않는다.

스택: Python ≥3.10, 외부 의존성은 `requests`뿐이다. 파싱, 탐지, 통계, 리포트, DQ와 SQL audit은
stdlib를 사용한다. 실행은 저장소
루트에서 `python -m src.<모듈>`. JSON·JSONL·`.env` 텍스트는 OS 로캘과 무관하게 UTF-8로 읽고 쓴다.

## 2. API 세부 (실측 기반 주의사항)
- 인증: `Authorization: Bearer <PUBG_API_KEY>` + `Accept: application/vnd.api+json`. 비어 있지 않은
  `.env`의 `PUBG_API_KEY=` 값을 우선하고, 빈 값이면 비어 있지 않은 프로세스 환경변수로 폴백하며
  둘 다 없으면 요청 전에 종료한다 (`src/common.py`)
- 레이트리밋: 공식 기본값은 10 RPM이며 공식 문서상 `/matches`·telemetry는 제한 대상에서
  제외된다. 이 저장소는 더 엄격한 사용자 계약에 따라 인증 API 전체를 7초 간격·세션 60회 이하로 제한한다
- 플레이어 조회: `/shards/{shard}/players?filter[playerNames]=<닉>` — shard는 `steam` 또는 `kakao`(한국 카카오 계정)
- 닉네임 없이: `/shards/{shard}/samples` — 랜덤 공개 매치 목록 (`--sample`)
- 엘리트 기준선: 현재 시즌은 `/shards/steam/seasons`, 리더보드는 지역 플랫폼
  `/shards/pc-as/leaderboards/{seasonId}/squad-fpp`. leaderboard는 top500을 제공하며 player 상세는
  최대 10 ID씩 조회한다. v2 top10은 1 batch, v3 top100은 10 batch다. v2 `--api-call-limit`은
  초기 3회와 세션 상한을 반영해 3~60만 허용한다
- 텔레메트리 URL은 매치 응답의 `included[type=asset].attributes.URL` — **CDN 다운로드는 키 불요**.
  `requests` 자동 디코딩을 끈 수신 byte를 Bronze에 먼저 저장하고 gzip 매직바이트(`\x1f\x8b`)로
  감지해 parser 입력을 해제한다
- v3 모든 인증 요청은 `session_id` 호출 원장에 남기며 성공 cache가 있으면 호출하지 않는다.
  키와 Authorization header는 어떤 산출물에도 기록하지 않는다

## 3. 텔레메트리 이벤트 스키마 (사용하는 것만)
| 이벤트 `_T` | 쓰는 필드 | 용도 |
|---|---|---|
| LogPlayerPosition | `character.{name,accountId}`, `character.location.{x,y}`, `_D` | 위치 시계열. **좌표는 cm — /100으로 m 변환** |
| LogVehicleRide / LogVehicleLeave | `character.{name,accountId}`, `_D` | 차량 탑승 구간 기록 (속도 룰 제외용) |
| LogPlayerAttack | `attackId`, `attacker.{name,accountId}` | 공격 시도 수·피해 이벤트 연결 키 |
| LogPlayerTakeDamage | `attackId`, `attacker.{name,accountId}`, `damage` | 양수 체력 피해 중 공격 ID가 연결된 이벤트 수·총 피해 |
| LogPlayerMakeGroggy | `dBNOId`, `attacker.{name,accountId}`, `_D` | DBNO를 만든 대상 행동 시각 |
| LogPlayerKillV2 | `dBNOId`, `dBNOMaker`, `finisher`, `killer`, `victim.type`, `damageReason`, `_D` | 직접 종료·DBNO 행동 시각 구분, AI 유형 층화, 헤드샷 |
- `_D`는 ISO8601 `...Z` — `fromisoformat(x.replace("Z","+00:00"))`로 파싱 (구현됨)
- 필드는 매치 모드에 따라 결측 가능 — 전 필드 `.get()` 방어 접근 유지할 것
- `accountId`는 v3 target을 안정적으로 연결할 때만 쓰고 v3 Silver parsed 저장 전에 제거한다
- 공식 사전(무기명·맵명 등)이 필요하면 github.com/pubg/api-assets `dictionaries/telemetry/` (샘플 텔레메트리 파일은 이 저장소에 **없음** — 실측 확인)

## 4. 탐지 룰 명세 (`src/detect.py` 상수)
| 룰 | 정의 | 임계값(근거) | 오탐 통제 |
|---|---|---|---|
| R1_speed | 5초 슬라이딩 창 평균 도보 속도 | > 8.5 m/s (전력질주+부스트 상한 근사, 보수적) | **차량 탑승 구간 ±2s 완충 제외** — 이 필터가 핵심. 낙하산·리바이브 이동은 미처리(알려진 한계, README 기재 후보) |
| R2_hit_ratio | 매치 내 유효 damage_events/attacks 비율의 z-score | z > 3.0, 표본: 공격 ≥30회 플레이어 ≥8명일 때만 | `damage>0`이며 같은 플레이어의 `LogPlayerAttack.attackId`와 연결된 이벤트만 분자에 포함; 표본 조건 미달 스킵 |
| R3_kill_burst | 대상 행동 시각 기준 N킬 시간창 | 3킬 / 12초 | DBNO는 `LogPlayerMakeGroggy`, 직접 종료는 `LogPlayerKillV2` 시각 사용; 피해 대상 `type=user_ai` 별도 층화; REVIEW 고정 |
- 같은 플레이어의 R1 연속 신호는 최고값 1건으로 압축 (구현됨)
- 임계값 튜닝은 실매치 돌린 뒤 오탐률 보고 조정 — 조정 시 이 표를 갱신할 것
- `R2_hit_ratio`는 호환용 ID이며 실제 값은 고유 명중률이 아닌 유효 `damage_events/attacks` 프록시다.
  한 공격이 여러 양수 피해 이벤트를 만들 수 있어 값은 1을 넘을 수 있다.
  대상 포함 모집단 z-score에서 `z>3.0`이 가능한 최소 풀은 11명이다. 탐지 룰의 8명 계약은
  유지하되 v2/v3 후보율은 8~10명을 구조적 스킵으로 분리하고 `evaluated`만 분모로 쓴다.
- v2 구현은 top10의 기술 분포와 기존 R2의 `evaluated/skipped/candidate`를 분리 측정한다. 과거
  `v2-r2-baseline-2` 파일은 구 이벤트 계약이며 실제 평가 분모·대상 매핑을 보존하지 않아 재계산하지
  않는다. 다음 API 표본부터 `rules-event-context-2`로 측정한다.

## 5. 리포트 형식 (`reports/review-queue.md`)
상단에 v1 Silver selection과 DQ manifest 기반 구성(매치 수·모드·맵)을 적는다. 신호마다: 마스킹
닉네임(`pla***`) · 룰 한글 설명 · 관측값 vs 기준 · **근거 이벤트 원값 인용**(시각·좌표·수치) ·
R3 피해 대상 유형 층 · 판정은 항상 `REVIEW`. AGENTS.md §3 어휘 경계를 따른다. data manifest의
DQ가 FAIL이면 리포트를 발행하지 않는다.

## 6. v3 구현 계약

- protocol: 새 실행은 `v3-r2-top100-3`·`rules-event-context-2`; top100 전원을 현 룰의 내부
  holdout으로 사용. 완료된 `v3-r2-top100-2`는 구 계약으로 동결·재현만 지원
- snapshot: season·leaderboard·player batch·v1/v2 selection·이전 v3 cohort SHA-256,
  시작·완료 UTC를 동결
- selection: protocol 3은 최근 5개에서 v1/v2 match와 모든 이전 v3 동결 후보를 보충 없이
  제외하고 공유 match를 단일 귀속하며, metadata의 정확한 `squad-fpp`만 채택. protocol 2는
  기존 v1/v2 제외 계약으로 재현
- preflight: init 후 source-reference·귀속 후보가 top100 전원을 덮고 1차 59명·2차 150건의
  이론상 최대 분모가 가능한지 Silver에 기록. FAIL은 `ApiSession` 생성 전 collect 차단
- observation: Bronze에서만 원 ID/이름 사용, Silver/Gold는 `player_key`; 상태·스킵 분모는
  `PLANNING.md` §8.4의 배타적 분류를 그대로 저장
- statistics: 1차 단측 정확 이항 경계, 2차 Wilson·고정 seed player-cluster bootstrap
- rate limit: 원장의 마지막 요청 시각부터 실제 경과가 7초 이상인지 sleep 뒤 재검사하며 세션 60회에서 중단
- publish: top100 holdout·v1/v2 및 이전 v3 후보 교집합 0·lineage·checksum·분모 등식·비식별 DQ가 모두
  PASS일 때만 Gold 발행
- 실행: `init`은 snapshot, `collect`는 cache/checkpoint 수집, `evaluate`는 오프라인 검증이다.
  `init`·`collect`만 네트워크를 사용한다

## 7. SQL audit 계약

- 입력: `data/manifests/v3/<run_id>.json`에서 dataset이 `r2_observations`, `holdout_validation`인
  artifact를 각각 1개 선택하고 소비 파일의 SHA-256을 재검산한다
- 저장: Python stdlib `sqlite3`의 `:memory:` 연결만 사용하며 DB 파일은 만들지 않는다
- schema: run, staging observation, player dimension, match dimension, R2 observation fact,
  artifact와 lineage edge를 PK, FK, CHECK 제약으로 연결한다
- query: 조건부 집계로 배타 분모, `ROW_NUMBER`로 player별 첫 evaluated, 재귀 CTE로 빈 rank decile과
  Gold에서 source까지의 lineage를 계산한다
- 발행: SQL 결과가 기존 Gold의 분모, 1차 표본, map, rank decile과 일치하고 lineage cycle이 0일 때만
  `reports/sql-audit.md`를 원자적으로 쓴다
- 경계: 완료된 protocol의 관계형 재검산이며 탐지 성능, 전체 모집단과 운영 DB 능력을 추가로 주장하지 않는다
- 실행: `python -m src.sql_audit --run-id <run_id>`, 네트워크 호출 0회

## 8. 실행 (인수자용 절차)

아래 v3 명령은 실행기 재현용으로 보존한다. 현재는 §10 독립 참조 중단 조건이 우선하므로 실행하지 않는다.

```bash
cd pubg-telemetry-watch
# .env에 PUBG_API_KEY=... 한 줄 (커밋 금지 — .gitignore 등록됨)
pip install requests
python -m src.fetch --player <닉네임> --shard steam --limit 3   # 또는 --sample
python -m src.parse && python -m src.detect && python -m src.report  # 기본 rules-event-context-2
python -m src.elite --platform-region pc-as --shard steam --mode squad-fpp --top 10 --matches-per-player 5
python -m src.medallion --versions v1 v2
# v3 네트워크 실행은 같은 --session-id를 유지한다
python -m src.v3 init --run-id <run> --session-id <session> --api-call-limit 60
python -m src.v3 preflight --run-id <run>  # PASS여야 collect 가능
python -m src.v3 collect --run-id <run> --session-id <session> --api-call-limit 60
python -m src.v3 evaluate --run-id <run>
python -m src.graph_spike --run-id v3-20260901-r2  # 네트워크 없는 관계 graph feasibility 감사
python -m src.sql_audit --run-id v3-20260901-r2  # 네트워크 없는 SQL Gold 교차검증
cat reports/review-queue.md
```
키 없이 로직만 검증: `tests/fixtures/TESTMATCH.telemetry.json`을 임시 `data/`에 배치하는 통합 테스트가
parse→detect→report를 실행한다. `python -m unittest discover -s tests -v`의 기대 결과는 fast_B R1
1건 + burst_D R3 1건, driver_C·normal_A 무신호이며 리포트에는 `pla***`와 `REVIEW`만 남는다.

## 9. 검증 상태 (2026-09-04)
- 공개 합성 매치 통합 테스트: R1 탐지 ✓ / 차량 제외 ✓ / R3 탐지 ✓ / 정상 플레이어 무신호 ✓ /
  리포트 마스킹·`REVIEW` 2건 ✓
- 실 API: `--sample --limit 1` asset URL·원시 gzip 해제 ✓ / 공개 3판 parse→detect→report ✓
- v1 사람 판독: R2 두 건에서 피해량 0·`Damage_DBNO`가 35/39·108/115를 차지했고, R3
  다섯 건 모두 DBNO 정산 문맥을 포함함을 Bronze 원문으로 교차확인. 승인된 protocol 2로
  오프라인 재처리해 REVIEW 7→0건·manifest DQ PASS 확인 ✓ (`ADR 009`, `ADR 010`)
- v2 엘리트 기준선: `pc-as` 현재 시즌 top10, 고유 38판, 기술 관측 30건인 구 protocol 결과를
  보존. 대상 매핑 부재로 새 R2를 소급하지 않았고 legacy manifest DQ PASS ✓
- v3 protocol 2: 실 top100 snapshot·후보 425개·prior 제외 reference 39개를 동결. 8개 세션 437회에서
  ready 93·mode 제외 332·pending/API/data 오류 0. 3,472,209개 이벤트를 처리해 evaluated
  80건·고유 24명·REVIEW 후보 0건, artifact 631개·DQ PASS를 확인했다. 회고 preflight는
  source 92명·owner 90명, 순위 1~10은 2명·4건으로 FAIL이며 DQ WARN으로 분리했다. 사전
  최소치 59명·150건 미달로 결론은 `INTERMEDIATE`며 임계값은 유지 ✓
- v3 protocol 3: 이전 v3 후보까지 포함한 prior 466개를 동결하고 `init` 12회 완료. 같은 시즌·
  top100 95명 중복에서 reference 371건 제외 후 source 31명·owner 30명·후보 119건으로 preflight
  네 조건이 모두 FAIL. prior 교집합 0·snapshot 재현성을 확인하고 collect 미실행 ✓ (`ADR 011`)
- 관계 graph feasibility: protocol 2 Silver observation 93판을 메모리에 투영해 player 4,992개,
  team instance 1,938개, 2판 이상 반복 pair 460개를 재구성했다. 반복 pair는 account 형식 간
  관계 460개였고 observation-roster 93/93, lineage edge 721개, cycle 0, DQ 15/15 PASS를 확인했다.
  결론은 `FEASIBLE_FOR_NEO4J_REVIEW`이며 Neo4j 도입과 graph 기반 규칙은 포함하지 않았다 (`ADR 013`).
- 독립 참조 first-nail: 기존 player 응답 200행과 공식·연구 원천을 감사했으나 동일 player-match
  참조는 양성 0/20·음성 0/20. 중단 규칙을 발동해 API 0회·검증기 미구현으로 일반화 확장 종료 ✓ (`ADR 012`)
- SQL audit: protocol 2 observation 93건을 player 28명, match 93판, fact 93건으로 투영하고
  조건부 집계 80건, window 기반 1차 24명, lineage 721 edge와 depth 3을 기존 Gold와 교차검증 ✓ (`ADR 014`)

## 10. 중단 상태와 재개 조건
1. 현 일반화 확장 계획은 `STOPPED_NO_MATCH_LEVEL_REFERENCE`다. 새 API 수집을 실행하지 않는다.
2. PLANNING §8.5 적격 참조가 양성·음성 각 20건 모두 확보된 경우에만 별도 승인으로 재개한다.
3. 재개 전에는 라벨 reader·혼동행렬 계산기·manifest를 미리 구현하지 않는다.
4. 완료된 protocol 2와 protocol 3 결과는 합치거나 일반화 근거로 승격하지 않는다.
5. (선택 발표물) README 실행 결과 스크린샷

## 11. 연구 발표물 디자인 계약

### 11.1 목표와 근거

| 항목 | 계약 | 근거 |
|---|---|---|
| 대상 | 넥슨 슈터 플랫폼 데이터 엔지니어 채용 검토자 | 포트폴리오 전달 경로의 지원 직무 |
| 디자인 원천 | [NEXON COMPANY 공식 홈페이지](https://company.nexon.com/) | 2026-09-03 HTML과 CSS 실측 |
| 시각 문법 | 검정 배경, 흰색 본문, 민트 강조, 큰 제목, 넓은 여백, 얇은 구분선 | 공식 CSS의 `#000`, `#fff`, `#6bfac4`와 화면 구성 |
| 글꼴 | 시스템 sans-serif, `Noto Sans KR` 폴백 | 공식 CSS의 `KlavikaNX`, `Noto Sans KR` 확인, 전용 자산 재배포 제외 |
| 브랜드 경계 | 로고, 전용 폰트 파일, 사진 자산 복제 금지 | 상표와 자산 복제를 피하고 레이아웃 원칙만 적용 |

### 11.2 렌더링 계약

- 화면: 16:9, 검정 바탕, 좌측 정렬, 상단 문맥 라벨, 하단 페이지 번호
- 색상: `#000000`, `#FFFFFF`, `#6BFAC4` 3개만 사용, 추가 구분은 투명도와 명도로 처리
- 문장: 모든 장에 결론형 헤드 메시지 배치, 본문은 개조식으로 구성
- 근거: 수치와 사실 옆에 프로젝트 정본 또는 외부 1차 출처 연결
- 어휘: 형용사, 지시 대명사, 대명사 제거, 명사와 숫자 중심 표현
- 구두점: Em dash와 중간점 사용 금지, 열거는 쉼표, 와/과, 세로선 사용
- 가독성: 본문 최소 12px, 출처와 주석만 12px 미만 허용
- 한글: 모든 렌더링 요소에 `word-break: keep-all` 적용
- 도식: 과정은 흐름도, 비교는 표, 수량은 차트, 경계는 2열 대비로 표현
- 편집성: 외부 라이브러리 없는 단일 HTML, inline SVG, CSS 변수 3개로 유지
