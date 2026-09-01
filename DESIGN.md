# 설계서 — PUBG Telemetry Watch

> 구현 인수인계용 정본. 기획 의도는 `PLANNING.md`. 코드는 이 설계와 일치하는 상태로 커밋돼 있다(스모크 통과).
> 버전별 목표·표본·검증 지표의 정본은 [`PLANNING.md` §8](PLANNING.md#8-버전별-실험-계약-목표방법론-정본)이며, 이 문서는 그 목표를 실행하는 구현 계약만 소유한다.

## 1. 아키텍처
```
[PUBG API]                         [Telemetry CDN (키 불요)]
    │ /players → matchIds               │ gzip JSON (매치당 수만~수십만 이벤트)
    │ /matches/{id} ──asset URL──────→  │
    ▼                                   ▼
src/fetch.py ──→ data/{matchId}.telemetry.json + data/manifest.json
                        │
src/parse.py  ──→ data/{matchId}.parsed.json   (플레이어별 시계열·집계)
                        │
src/detect.py ──→ data/signals.json            (룰 3종 신호 + 근거)
                        │
src/report.py ──→ reports/review-queue.md      (사람 검토 큐)

src/elite.py ──→ data/elite-manifest.json + data/elite-baseline.json
                 (top10 최근 매치의 R2 기준선·오탐 후보율, 임계값 변경 없음)
```
스택: Python ≥3.10, 의존성 `requests`뿐 (파싱·탐지·리포트는 stdlib). 실행은 저장소 루트에서 `python -m src.<모듈>`.

## 2. API 세부 (실측 기반 주의사항)
- 인증: `Authorization: Bearer <PUBG_API_KEY>` + `Accept: application/vnd.api+json`. 키는 `.env`의 `PUBG_API_KEY=` 줄 (`src/common.py`가 로드)
- 레이트리밋: 무료 키 10 RPM — fetch에서 매치 수를 `--limit`으로 제한(기본 3), API 요청 사이 7초 대기
- 플레이어 조회: `/shards/{shard}/players?filter[playerNames]=<닉>` — shard는 `steam` 또는 `kakao`(한국 카카오 계정)
- 닉네임 없이: `/shards/{shard}/samples` — 랜덤 공개 매치 목록 (`--sample`)
- 엘리트 기준선: 현재 시즌은 `/shards/steam/seasons`, 리더보드는 지역 플랫폼 `/shards/pc-as/leaderboards/{seasonId}/squad-fpp`, top10 상세는 `filter[playerIds]` 1회 일괄 조회
- 텔레메트리 URL은 매치 응답의 `included[type=asset].attributes.URL` — **CDN 다운로드는 키 불요**, `requests` 자동 디코딩을 끈 원문이 gzip이면 매직바이트(`\x1f\x8b`)로 감지해 해제하고 수집 로그에 `telemetry=gzip`을 남김

## 3. 텔레메트리 이벤트 스키마 (사용하는 것만)
| 이벤트 `_T` | 쓰는 필드 | 용도 |
|---|---|---|
| LogPlayerPosition | `character.name`, `character.location.{x,y}`, `_D` | 위치 시계열. **좌표는 cm — /100으로 m 변환** |
| LogVehicleRide / LogVehicleLeave | `character.name`, `_D` | 차량 탑승 구간 기록 (속도 룰 제외용) |
| LogPlayerAttack | `attacker.name` | 공격 시도 수 |
| LogPlayerTakeDamage | `attacker.name`, `damage` | 명중(피해) 이벤트 수·총 피해 |
| LogPlayerKillV2 | `killer.name`, `damageReason`(HeadShot 포함 여부), `_D` | 킬 타임스탬프·헤드샷 |
- `_D`는 ISO8601 `...Z` — `fromisoformat(x.replace("Z","+00:00"))`로 파싱 (구현됨)
- 필드는 매치 모드에 따라 결측 가능 — 전 필드 `.get()` 방어 접근 유지할 것
- 공식 사전(무기명·맵명 등)이 필요하면 github.com/pubg/api-assets `dictionaries/telemetry/` (샘플 텔레메트리 파일은 이 저장소에 **없음** — 실측 확인)

## 4. 탐지 룰 명세 (`src/detect.py` 상수)
| 룰 | 정의 | 임계값(근거) | 오탐 통제 |
|---|---|---|---|
| R1_speed | 5초 슬라이딩 창 평균 도보 속도 | > 8.5 m/s (전력질주+부스트 상한 근사, 보수적) | **차량 탑승 구간 ±2s 완충 제외** — 이 필터가 핵심. 낙하산·리바이브 이동은 미처리(알려진 한계, README 기재 후보) |
| R2_hit_ratio | 매치 내 damage_events/attacks 비율의 z-score | z > 3.0, 표본: 공격 ≥30회 플레이어 ≥8명일 때만 | 표본 조건 미달 매치는 룰 자체 스킵 |
| R3_kill_burst | N킬 시간창 | 3킬 / 12초 | 정상 상위권도 가능한 패턴 — REVIEW 등급 고정 |
- 같은 플레이어의 R1 연속 신호는 최고값 1건으로 압축 (구현됨)
- 임계값 튜닝은 실매치 돌린 뒤 오탐률 보고 조정 — 조정 시 이 표를 갱신할 것
- v2 구현은 top10의 최근 매치당 `damage_events/attacks` 분포와 기존 R2 신호 후보율을 함께 측정한다. 실험 해석은 [`PLANNING.md` §8.3](PLANNING.md#83-v2--top10-상위권-기준선-적합성)을 따르며 `Z_HIT`은 승인 전 변경하지 않는다.

## 5. 리포트 형식 (`reports/review-queue.md`)
상단에 `data/manifest.json` 기반 표본 구성(매치 수·모드·맵)을 적는다. 신호마다: 마스킹 닉네임(`pla***`) · 룰 한글 설명 · 관측값 vs 기준 · **근거 이벤트 원값 인용**(시각·좌표·수치) · 판정은 항상 `REVIEW`. 금지 어휘는 AGENTS.md §3을 따른다.

## 6. 실행 (인수자용 절차)
```bash
cd pubg-telemetry-watch
# .env에 PUBG_API_KEY=... 한 줄 (커밋 금지 — .gitignore 등록됨)
pip install requests
python -m src.fetch --player <닉네임> --shard steam --limit 3   # 또는 --sample
python -m src.parse && python -m src.detect && python -m src.report
python -m src.elite --platform-region pc-as --shard steam --mode squad-fpp --top 10 --matches-per-player 5
cat reports/review-queue.md
```
키 없이 로직만 검증: 스모크용 합성 텔레메트리 생성 스크립트가 git 이력에 없으므로, `data/TESTMATCH.telemetry.json`이 남아 있으면 그대로 parse→detect→report 실행 (기대 결과: fast_B R1 1건 + burst_D R3 1건, driver_C·normal_A 무신호).

## 7. 검증 상태 (2026-09-01)
- 합성 매치 스모크: R1 탐지 ✓ / 차량 제외 ✓ / R3 탐지 ✓ / 정상 플레이어 무신호 ✓ / 리포트 생성 ✓
- 실 API: `--sample --limit 1` asset URL·원시 gzip 해제 ✓ / 공개 3판 parse→detect→report ✓
- v2 엘리트 기준선: `pc-as` 현재 시즌 top10, 고유 38판, R2 적격 관측 30건, 현 매치별 R2의 top10 대상 기록 0건 ✓ (`PLANNING.md` §8.3 해석 경계 적용)

## 8. 남은 작업 (우선순위순)
1. (선택) README에 실행 결과 스크린샷 추가
2. v3는 [`PLANNING.md` §8.4](PLANNING.md#84-v3--top100-독립-재현성과-외부-타당성)의 캐시·재개·분할·분모 계약을 구현하고 별도 승인을 받은 뒤에만 수집
3. (선택) 표본을 다음 시즌까지 누적해 시즌 편향 재측정
