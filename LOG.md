# 작업 로그

2026-09-01 | Codex | 실 API gzip·v1 공개 3판·v2 top10 기준선·README 인수 완료, 임계값 유지 | 게이트 통과
2026-09-01 | Codex | v1·v2·v3 목표·표본·지표·성공 조건을 PLANNING §8 정본으로 통합하고 ADR 002 기록 | 게이트 통과
2026-09-01 | Codex | v3 고정 통계 프로토콜·Medallion 원문/DQ 매니페스트·재개 실행기 구현, v1/v2 PASS·v3 합성 통합 검증 | 게이트 통과
2026-09-01 | Codex | sip MECE 감사로 v2 분모·R2 풀 경계·v3 외부성/실행성 질문을 격리하고 Windows UTF-8 읽기 회귀 수정 | 게이트 통과
2026-09-01 | Codex | v2 분모·R2 프록시/풀 경계와 v3 top100 내부 holdout protocol 2 구현, 실 snapshot 60회 체크포인트 | 게이트 통과
2026-09-01 | Codex | v3 두 번째 60회 수집으로 ready 27·pending 317, 간격 7초·partial DQ·checksum 검증 | 게이트 통과
2026-09-01 | Codex | v3 세 번째 60회 수집으로 ready 41·pending 257, 1,569,627 이벤트·partial DQ 검증 | 게이트 통과
2026-09-01 | Codex | v3 네 번째 60회 수집으로 ready 51·pending 197, 1,935,344 이벤트·partial DQ 검증 | 게이트 통과
2026-09-01 | Codex | v3 다섯 번째 60회 수집으로 ready 63·pending 137, 2,380,245 이벤트·partial DQ 검증 | 게이트 통과
2026-09-01 | Codex | v3 여섯 번째 60회 수집으로 ready 76·pending 77, 2,807,260 이벤트·partial DQ 검증 | 게이트 통과
2026-09-02 | Codex | v3 일곱 번째 60회 수집으로 ready 87·pending 17, 3,276,921 이벤트·partial DQ 검증 | 게이트 통과
2026-09-02 | Codex | v3 동결 425개 전량 수집·DQ PASS, 1차 0/24·2차 0/80을 INTERMEDIATE로 동결하고 ADR 007 기록 | 게이트 통과
2026-09-02 | Codex | v3 코호트 preflight로 source 92·owner 90 회고 FAIL을 기록하고 후속 collect를 API 세션 전 차단 | 게이트 통과
2026-09-02 | Codex | v1 REVIEW 7건 사람 판독으로 R2 피해량 0 DBNO 왜곡·R3 DBNO 정산 문맥을 확인하고 ADR 009·승인 질문 기록 | 게이트 통과
2026-09-02 | Codex | 승인된 R2 attackId·양수 피해, R3 groggy 시각, AI 층화를 protocol 2로 구현해 v1 7→0건 재처리·legacy 계보 보존 | 게이트 통과
2026-09-02 | Codex | v3 protocol 3 무호출 중복 감사를 수행해 기존 후보 425/425 재선택을 확인하고 독립 표본 정책을 승인 질문으로 기록 | 게이트 통과
2026-09-02 | Codex | 승인된 이전 v3 후보 제외를 구현하고 protocol 3 init 12회 후 source 31·owner 30·후보 119 preflight FAIL로 collect를 차단 | 게이트 통과
2026-09-02 | Codex | 독립 player-match 참조 first-nail에서 0/20·0/20 확인 후 일반화 계획 폐기·추가 API 0회·ADR 012 기록 | 게이트 통과
2026-09-02 | Codex | 공개 발행 준비로 실명과 공개에 무관한 문맥 이력 제거, README 표본·시각·API 제한·상표 고지 정리 | 게이트 통과
2026-09-03 | Codex | API 입력 검증·공개 TESTMATCH 18-test CI·legacy 결과 구분을 핵심 하드닝으로 구현 | 게이트 통과
2026-09-03 | Codex | 36장 HTML+inline SVG 연구 발표 덱을 제작하고 factchk·무맥락 냉독·렌더링 검증 완료 | 게이트 통과
2026-09-03 | Codex | 디자인 계약과 제3자용 38장 연구 발표 덱 재구성, 구조와 렌더링 검증 | 게이트 통과
2026-09-03 | Codex | Bronze 588파일과 telemetry 134판 5,053,469개 이벤트 EDA, 공식 스키마 교차검증 HTML 리포트 생성 | 게이트 통과
2026-09-03 | Codex | Silver 운영 파일 143개와 134판 9,237개 player-match EDA, 계보 재현과 protocol 및 key 계약 교차검증 HTML 리포트 생성 | 게이트 통과
2026-09-04 | Codex | Silver observation 93판 관계 graph에서 반복 pair 460개, key 경로 93/93, lineage DAG를 검증 | 게이트 통과
2026-09-04 | Codex | 관계 graph 구현 범위, schema, 질의, DQ, 테스트, 미구현 경계를 MECE 보고서로 정리 | 게이트 통과
2026-09-04 | Codex | v3 Silver를 in-memory SQLite로 투영해 복합 SQL과 Gold 교차검증 13/13, 전체 26개 테스트 완료 | 게이트 통과
