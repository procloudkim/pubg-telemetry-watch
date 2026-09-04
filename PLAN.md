# 1~2일 컷
- [x] developer.pubg.com 키 발급 (사용자, 5분) → .env
- [x] src/fetch.py: players→matches→telemetry URL→gzip 해제 (data/*.telemetry.json)
- [x] src/parse.py: LogPlayerPosition·LogPlayerAttack·LogPlayerKillV2 → 플레이어별 시계열
- [x] src/detect.py: ①이동속도 상한 초과 ②피해 이벤트·공격 프록시 z-score ③킬 간격 이상 — signals.json
- [x] src/report.py: 신호별 근거 이벤트(타임스탬프·좌표·수치) 인용한 review-queue.md 생성
- [ ] (선택 발표물) 실행 결과 스크린샷 → README; PLANNING §6 완료 조건 아님
- 폴백: 키 발급 지연 시 pubg/api-assets(GitHub 공식 리소스)의 샘플 텔레메트리로 개발
- [x] 공개 발행 준비: 실명·공개와 무관한 문맥 제거, README 표본·API 제한 고지, push 게이트
- [x] API 입력 하드닝: v2 `--api-call-limit` 3~60 강제, 빈 `.env` 키의 환경변수 폴백·사전 종료
- [x] 공개 회귀 하드닝: 53-event TESTMATCH fixture·parse→detect→report 정확 기대값·18개 테스트·최소 CI
- [x] 결과 해석 하드닝: README에서 v2·v3 legacy 결과와 현행 protocol 3 preflight 중단을 분리
- [x] 연구 발표 덱: 38장 단일 HTML과 inline SVG, 텔레메트리 정의, 넥슨 공식 디자인 원칙, 주장과 근거 구조, 렌더링 검증
- [x] Bronze EDA 리포트: 588파일, telemetry 134판, 5,053,469개 이벤트 전수 집계와 PUBG 공식 스키마 교차검증
- [x] Silver EDA 리포트: 운영 파일 143개, 134판, player-match 9,237개의 계보, protocol, key 계약과 분석 준비도 교차검증
- [x] 관계 graph feasibility: protocol 2 Silver observation 93판의 반복 pair 460개, key 경로 93/93,
  lineage DAG를 stdlib 메모리 투영으로 검증하고 graph 테스트 4개와 전체 22개 통과,
  `FEASIBLE_FOR_NEO4J_REVIEW`로 동결하고 MECE 구현 보고서 작성 (`ADR 013`)
- [x] SQL 포트폴리오 보완: protocol 2 Silver observation 93건을 in-memory SQLite에 투영하고,
  PK, FK, CHECK, window function, 조건부 집계와 재귀 CTE로 Gold 교차검증 13/13 PASS,
  SQL 테스트 4개와 전체 26개 통과 (`ADR 014`)

## 확장 로드맵 (2026-09-01 기획 추가 — 순서 준수)

목표·표본·지표·성공/중단 조건의 정본은 [`PLANNING.md` §8](PLANNING.md#8-버전별-실험-계약-목표방법론-정본)이다.

- [x] **v1 — 파이프라인 성립성**: 공개 3판 구 protocol은 관련 51,995개·REVIEW 7건;
  `rules-event-context-2` 재처리는 groggy 포함 52,241개·REVIEW 0건·DQ PASS
- [x] **v2 — 상위권 기준선 적합성**: top10 최근 고유 38판, 기술 관측 30건/9명, 과거 평가 분모 미확보, 임계값 유지 (`docs/adr/001-elite-r2-baseline.md`)
- [x] **v1/v2/v3 실험 계약 SSOT**: `PLANNING.md` §8 및 구조 결정 [`ADR 002`](docs/adr/002-version-experiment-contract.md)
- [x] **v3 고정 protocol 2**: top100 내부 holdout, 최근 5개, prior match 제외, 공유 match 단일 귀속, 상태·분모 결정표
- [x] **통계 방법론 팩트체크**: 정확 이항 경계·Wilson·player-cluster bootstrap·holdout 보호 근거 문서화
- [x] **Medallion 구현**: Bronze 원문 보존 → Silver 검증·정규화(v3 비식별) → Gold 결과, manifest·DQ 발행 게이트
- [x] **v3 실행기 구현**: snapshot cache, 세션 호출 원장, 7초 간격, 60회 hard cap, 중단 재개, 오프라인 평가
- [x] **v3 수집 preflight**: source 92·owner 90, 순위 1~10은 2명·4건으로 회고 FAIL; 후속 collect는 API 세션 전 차단 (`ADR 008`)
- [x] **현재 데이터 이관**: v1/v2 원본을 삭제하지 않고 계층 경로로 연결, checksum·lineage·DQ 결과 생성
- [x] **구현 검증**: 단위·오프라인 통합 14건 + AGENTS §2 회귀 게이트 + v1/v2/v3 manifest 재검산 통과
- [x] **sip MECE 검증**: 냉독·외부 팩트체크·독립성/SSOT 감사, Windows UTF-8 회귀 수정과 게이트 통과
- [x] **sip 교정 승인 반영**: v2 분모 미확보, R2 프록시·평가 풀 11, v3 내부 holdout 100명·prior match 제외; 10/10·TESTMATCH·v1/v2 DQ 통과 (`ADR 005`, `ADR 006`)
- [x] **v3 실 API 실험**: 425/425 처리·DQ PASS·1차 REVIEW 0/24·2차 0/80; 사전 59명·150건 미달로 `INTERMEDIATE` 동결 (`ADR 007`)
- [x] **사람 판독**: v1 REVIEW 7건을 Bronze 원문과 교차대조. R2 2건은 피해량 0 DBNO 계수,
  R3 5건은 DBNO 정산 문맥을 확인했고 자동 판정은 유지 (`docs/adr/009-v1-human-review.md`)
- [x] **사람 판독 개선 protocol**: R2 양수 피해·attackId 연결, R3 groggy 행동 시각, AI 유형 층화를
  `rules-event-context-2`로 구현하고 기존 3판을 7→0건으로 재처리 (`ADR 010`)
- [x] **protocol 계보 보존**: v2 legacy와 완료된 v3 protocol 2는 재작성하지 않고, 새 v3 실행을
  `v3-r2-top100-3`으로 분리; protocol 2 artifact 631개 checksum PASS
- [x] **v3 protocol 3 독립 snapshot**: prior 466개·교집합 0, API 12회; source 31·owner 30·후보 119로
  preflight 네 조건 FAIL, collect 미실행 (`ADR 011`)
- [x] **독립 참조 first-nail 계약**: 서로 다른 player-match 양성 20·음성 20, 출처 눈가림,
  동결 룰 혼동행렬과 민감도·특이도 양측 95% 정확 이항구간을 PLANNING §8.5에 고정
- [x] **라벨 원천 감사와 중단**: 기존 player 응답 200행(고유 105명)·공식 API/공지·공개 연구를
  대조했으나 엄격 적격 양성 0/20·음성 0/20. 일반화 계획 폐기, 추가 API 0회·검증기 미구현 (`ADR 012`)

## 이번 구현 순서

1. 정본·방법론·ADR에 Why/What/How와 외부 근거를 먼저 고정한다.
2. 공통 atomic/write-once/checksum 경로를 추가하고 기존 v1 흐름을 Medallion에 연결한다.
3. v1/v2 legacy 이관기와 DQ manifest를 구현해 현재 데이터를 실제 계층화한다.
4. v3 `init → collect → evaluate`를 구현하고 네트워크 없는 합성 테스트로 split·통계·재개를 검증한다.
5. AGENTS §2 합성 회귀 게이트와 전체 테스트를 통과한 뒤 README·상태·LOG를 동기화한다.

## 승인 질문 — 2026-09-01 sip 감사 (사용자 `진행`으로 권고안 승인·반영)

1. [x] v2는 후보 기록 0건·후보율 산출 불가로 정정하고 다음 실행부터 배타 분모를 기록한다.
2. [x] v3는 내부 holdout 재현성, 새 시즌·지역·시점만 외부 검증으로 구분한다.
3. [x] 40/60을 폐기하고 top100 전원을 내부 holdout으로 사용한다.
4. [x] 탐지 호환 경계 8은 유지하되 후보율 평가 최소 풀은 11명으로 둔다.
5. [x] 현 R2를 `damage_events/attacks` 프록시로 명시하고 새 지표는 별도 승인 전 구현하지 않는다.

## 승인 질문 — 2026-09-02 사람 판독 (사용자 승인·반영)

1. [x] **R2 이벤트 유효성**: 분자를 `damage > 0`이면서 대상의 `LogPlayerAttack.attackId`와 연결된
   이벤트로 제한한다. 진단 재계산에서 기존 두 건의 z는 3.45·3.62에서 0.65·-0.32가 됐다.
2. [x] **R3 시간 의미**: DBNO가 있으면 대상이 만든 `LogPlayerMakeGroggy` 시각, 직접 종료면
   `LogPlayerKillV2` 시각을 사용한다. 기존 다섯 건은 이 행동 시각 기준 모두 12초 창을 벗어났다.
3. [x] **AI 층화**: 이벤트를 버리지 않고 피해 대상의 원시 `type=user_ai` 여부를 별도 층으로
   보고한다. 기존 R3 다섯 건 중 세 건이 이 층이었다.

## 승인 질문 — 2026-09-02 v3 protocol 3 독립성 (사용자 `진행`으로 승인·반영)

- 무호출 재현에서 현 정책은 protocol 2 후보 425/425를 다시 선택했고, 평가된 80건만 제외해도
  345건이 중복됐다. 이전 후보 425건 전체를 제외하면 같은 snapshot의 후보는 0건이었다.
- [x] **권고안**: protocol 3의 prior exposure를 v1/v2와 모든 이전 v3 동결 후보로 확장하고,
  이전 v3 후보와 교집합 0을 발행 게이트에 추가한다. 승인 시 현 시점 새 snapshot의 `init`
  12회까지만 실행하며 preflight FAIL이면 `collect` 없이 중단한다.
- 실행 결과: 12/12회 HTTP 200, 최소 간격 7.000127초, source 31·owner 30·후보 119로 FAIL;
  `collect`는 호출하지 않았다.

## 2026-09-02 독립 참조 first-nail — 사용자 지시로 실행·중단

- [x] 참조 적격성·40건 표본·눈가림·혼동행렬·정확 이항구간 계약을 API 호출 전에 동결했다.
- [x] 캐시와 공식·연구 원천을 감사했다. player-match에 직접 연결되는 독립 참조는 0건이다.
- [x] 양성 0/20·음성 0/20로 중단 조건을 발동했다. 추가 API 호출·평가 코드 구현·분모 없는 통계 산출을 하지 않았다.
- [ ] 재개 조건: 서로 다른 player·match의 적격 참조 양성 20건과 음성 20건을 외부에서 제공하고
  별도 실행 승인을 받는다. 충족 전에는 활성 작업이 아니다.
