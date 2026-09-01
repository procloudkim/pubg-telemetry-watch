# v3 통계 검증 방법론

## Why — 무엇을 검증하는가

v2는 top10의 혼합 모드 최근 경기에서 현 R2가 상위권 플레이를 과도하게 `REVIEW`로 보내는지
탐색했다. 그러나 같은 관측으로 기준 분포를 만들고 결과를 기술했으며, 적격·평가·스킵 분모도
완전히 분리하지 못했다. v3의 목적은 숫자 확대가 아니라 다음 세 가지 불확실성을 분리하는 것이다.

1. 모드 차이: 리더보드 모드와 실제 최근 매치 모드가 달랐던 영향
2. 표본 재사용: 기준을 살핀 표본과 평가 표본이 같았던 영향
3. 반복 관측: 같은 플레이어와 공유 매치가 여러 번 등장한 영향

top100은 독립 정답이 아니라 **정상 상위권 참조군이라는 운영 가정**이다. 사람 판독 전에는
`REVIEW` 후보율만 측정할 수 있고 실제 오탐률을 확정할 수 없다. 이 경계 때문에 v3 완료와 사람
판독을 분리하며, 후자는 실험 종료 뒤 사용자가 요청할 때 수행한다.

## What — 사전 고정 프로토콜

### 1. 코호트와 split

| 항목 | 고정값 |
|---|---|
| 프로토콜 | `v3-r2-top100-1` |
| 모집단 대용 | snapshot 시점 `pc-as` 현재 시즌 `squad-fpp` leaderboard rank 1~100 |
| 순위 구간 | 1~10부터 91~100까지 10개, 각 10명 |
| split | 각 구간에서 SHA-256 정렬 앞 4명 calibration, 뒤 6명 holdout |
| 최근 매치 | API 반환 순서 앞 5개, 사후 교체 없음 |
| 채택 모드 | match metadata의 `gameMode == squad-fpp` |
| 공유 매치 | 결정론적 hash가 가장 작은 한 플레이어에게만 귀속 |
| 현 룰 | `MIN_ATTACKS=30`, 적격 풀 8명 이상, `Z_HIT=3.0` |

split hash 입력은 `protocol_version|season_id|player_id`다. 동일 season과 protocol에서는 항상
같은 결과가 나오며, rank 구간마다 4/6을 강제하므로 calibration 40명과 holdout 60명은 겹치지
않고 top100 전체를 덮는다. 이름과 경기 결과는 split에 쓰지 않는다.

### 2. 상태 분류와 분모

모든 동결 match reference는 아래 경로 중 정확히 하나에 속한다.

```text
reference
├─ pending
├─ api_error
└─ cached
   ├─ mode_excluded
   └─ squad-fpp
      ├─ target_below_min_attacks
      ├─ match_pool_below_8
      ├─ evaluated / no_candidate
      └─ evaluated / review_candidate
```

target 식별 실패, JSON 손상, 필수 필드 불일치는 분석 스킵으로 흡수하지 않고 `data_error`로
분리해 Gold 발행을 중단한다. 보고서의 분모는 다음 등식을 만족해야 한다.

```text
frozen_unique_references = pending + api_error + cached
cached = mode_excluded + accepted_mode
accepted_mode = target_below_min_attacks + match_pool_below_8 + evaluated
evaluated = no_candidate + review_candidate
```

### 3. 1차·2차 분석

1차 분석은 holdout 플레이어당 API 순서상 첫 `evaluated` 매치 1건이다. 직접적인 플레이어 반복을
제거한 이진 관측에서 후보율과 단측 95% Clopper–Pearson 정확 경계를 계산한다. 운영 기준 5%는
외부 보편값이 아니라 수동 큐 부담을 제한하기 위해 이 프로젝트가 사전 고정한 기준이다.

| 조건 | 통계 결론 | 후속 조치 |
|---|---|---|
| 1차 평가 플레이어 `<59` | 표본 부족 | 조건을 낮추지 않고 새 표본을 수집 |
| `n>=59`이고 정확 상한 `<0.05` | 기준 지지 | 현 임계값 유지 |
| `n>=59`이고 정확 하한 `>=0.05` | 기준 비지지 | 변경 제안만 작성, 현 임계값 유지 |
| 그 밖 | 불확정 | 현 임계값 유지, 새 season/외부 holdout 지정 |

후보 0건이면 단측 95% 정확 상한은 `1 - 0.05^(1/n)`이다. `n=59`에서 약 4.951%이므로 59명이
최소다. 2차 분석은 holdout의 모든 평가 완료 관측을 쓰며 최소 150건, 누적 권장 300건이다.
양측 95% Wilson 구간, 순위 구간·맵·플레이어별 후보율, 스킵률을 보고한다.

### 4. 반복 관측과 holdout 보호

- 1차 분석: 플레이어당 1건과 공유 매치 단일 귀속으로 직접 중복을 제거한다.
- 2차 분석: 플레이어를 복원추출하고 선택된 플레이어의 모든 관측을 함께 가져오는 고정 seed
  군집 bootstrap 2,000회를 사용한다. 후보 0건이면 구간이 0으로 퇴화한다는 한계를 명시하고
  1차 정확 상한을 우선한다.
- calibration은 기술통계와 향후 제안에만 사용한다. holdout 결과를 본 뒤 같은 표본으로 규칙을
  다시 맞추지 않는다.
- 변경이 필요해도 PLAN 질문과 ADR 제안까지만 만들며, 승인된 변경은 새 외부 holdout에서 검증한다.

## How — 계산과 재현성

### 신뢰구간

- 1차: 이항 CDF를 이분 탐색해 단측 Clopper–Pearson 하한·상한을 계산한다. 추가 의존성은 없다.
- 2차: `z=1.959963984540054`인 양측 Wilson score 구간을 계산한다.
- 사용하지 않음: 단순 Wald 구간. 작은 표본과 0 또는 1에 가까운 비율에서 coverage가 불안정하다.
- 후보율은 소수와 `k/n`을 함께 기록하고 모든 스킵은 사유별 원수치로 남긴다.
- 순위 구간·맵별 결과는 탐색적 기술통계다. 여러 subgroup 중 유리한 결과를 1차 결론으로
  승격하지 않으며, 후속 가설 검정이 필요하면 새 protocol에서 비교군과 다중 비교 통제를 고정한다.
- 공격 30회 조건과 적격 풀 조건은 결측이 무작위라는 보장이 없다. 값을 대입하지 않고 스킵률을
  split·구간별로 함께 보고해 생존시간·플레이스타일 선택 편향을 드러낸다.

### 외부 근거 팩트체크

| 확인한 주장 | 1차 출처 | 이 프로젝트의 적용 |
|---|---|---|
| Wald 구간은 작은 표본에서 불안정하고 Wilson 계열이 낫다 | [Brown, Cai, DasGupta (2001)](https://projecteuclid.org/journals/statistical-science/volume-16/issue-2/Interval-Estimation-for-a-Binomial-Proportion/10.1214/ss/1009213286.pdf), [Newcombe (1998)](https://onlinelibrary.wiley.com/doi/abs/10.1002/%28SICI%291097-0258%2819980430%2917%3A8%3C857%3A%3AAID-SIM777%3E3.0.CO%3B2-E) | 2차 기술 구간에 Wilson 사용 |
| 정확 이항 경계는 극단 count에서도 정의된다 | [Clopper & Pearson (1934)](https://doi.org/10.1093/biomet/26.4.404) | 1차 5% 운영 기준의 보수적 단측 경계 |
| bootstrap은 경험 분포 재표집으로 불확실성을 추정한다 | [Efron (1979)](https://doi.org/10.1214/aos/1176344552) | 플레이어를 cluster로 재표집하는 2차 보조 구간 |
| holdout의 반복 적응 사용은 허위 발견 위험을 높인다 | [Dwork et al. (2015)](https://pubmed.ncbi.nlm.nih.gov/26250683/) | protocol 사전 고정과 변경 후 새 holdout 요구 |
| 두 개 이상 비중첩 cluster가 있으면 일반 독립 추론이 맞지 않을 수 있다 | [Cameron, Gelbach, Miller (2011)](https://doi.org/10.1198/jbes.2010.07136) | 공유 매치 단일 귀속, 플레이어 cluster 보조 분석 |

Clopper–Pearson은 보수적 coverage라는 trade-off가 있다. 여기서는 1차 경계가 작은 `n`과 0건을
다루는 운영 중단 규칙이므로 보수성을 선택하고, 효과 크기 기술에는 Wilson을 함께 제공한다.
cluster bootstrap은 60명 규모에서 점근 보증을 대신하지 않으며 민감도 확인용이다.

### API 계약 교차검증

- PUBG 공식 문서는 기본 rate limit을 10 RPM으로 설명하며 `/matches`와 telemetry는 공식 제한에서
  제외한다고 명시한다. 이 저장소는 사용자 실행 계약이 더 엄격하므로 인증 endpoint 전체에
  7초 간격과 세션 60회 상한을 적용한다.
- leaderboard 응답은 현재 top 500까지 제공하므로 rank 1~100만 결정론적으로 자른다.
- player endpoint는 ID를 한 요청에 최대 10개 받을 수 있으므로 top100 snapshot은 10개 batch로
  고정한다. 과거의 “top100 조회만 10분 이상” 추정은 이 계약으로 정정한다.
- telemetry URL은 match asset 관계에서 얻고 CDN 응답은 인증 없이 받을 수 있으며 gzip 원문을
  먼저 Bronze에 저장한 뒤 해제한다.

출처: [PUBG Rate Limits](https://documentation.pubg.com/en/rate-limits.html),
[Leaderboards](https://documentation.pubg.com/en/leaderboards-endpoint.html),
[Getting Started](https://documentation.pubg.com/en/getting-started.html),
[Telemetry](https://documentation.pubg.com/en/telemetry.html).

## 완료와 해석 경계

v3 완료에는 top100/40·60 split/원문 보존/호출 원장/DQ PASS와 함께 1차 59명 및 2차 150건이
모두 필요하다. 통계 결론이 `기준 지지`일 필요는 없다. `기준 비지지`나 `불확정`도 프로토콜대로
도달했다면 유효한 실험 결과다. 사람 판독, 다른 지역·season 재현, 규칙 변경은 별도 후속 작업이다.
