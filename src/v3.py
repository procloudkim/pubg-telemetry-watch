"""v3 top100 고정 snapshot 수집과 독립 R2 holdout 평가."""
import argparse
import hashlib
import json
import math
import os
import random
import re
import statistics
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from urllib.parse import quote

import requests

from .common import API, BRONZE, GOLD, MANIFESTS, SILVER, api_key, atomic_write_json, sha256_file, write_once
from .detect import MIN_ATTACKS, Z_HIT, r2_observation
from .elite import current_season, top_players
from .fetch import download_telemetry, telemetry_url
from .medallion import _artifact, _check, _quality, verify_artifacts
from .parse import parse_match

PROTOCOL_VERSION = "v3-r2-top100-1"
COHORT_SIZE = 100
CALIBRATION_PER_DECILE = 4
HOLDOUT_PER_DECILE = 6
MATCHES_PER_PLAYER = 5
API_INTERVAL_S = 7
MIN_PRIMARY_PLAYERS = 59
MIN_SECONDARY_OBSERVATIONS = 150
REVIEW_RATE_GUARDRAIL = 0.05
BOOTSTRAP_REPLICATES = 2_000
TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}\Z")


class BudgetExhausted(RuntimeError):
    pass


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def validate_token(value, label):
    if not TOKEN.fullmatch(value):
        raise SystemExit(f"{label}은 영문·숫자·점·밑줄·하이픈 1~64자")
    return value


def stable_json(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode()


def digest(*parts):
    return hashlib.sha256("|".join(str(part) for part in parts).encode()).hexdigest()


def split_players(leaders, season_id):
    if len(leaders) != COHORT_SIZE:
        raise ValueError(f"top100 인원 불일치: {len(leaders)}")
    ranks = [(row.get("attributes") or {}).get("rank") for row in leaders]
    ids = [row.get("id") for row in leaders]
    if (any(not isinstance(rank, int) for rank in ranks)
            or sorted(ranks) != list(range(1, COHORT_SIZE + 1))
            or len(set(ids)) != COHORT_SIZE):
        raise ValueError("rank 1~100 또는 player ID 유일성 실패")
    by_decile = defaultdict(list)
    for row in leaders:
        rank = (row.get("attributes") or {}).get("rank")
        if not isinstance(rank, int) or not 1 <= rank <= COHORT_SIZE:
            raise ValueError(f"rank 범위 오류: {rank}")
        by_decile[(rank - 1) // 10 + 1].append(row)
    if set(by_decile) != set(range(1, 11)) or any(len(rows) != 10 for rows in by_decile.values()):
        raise ValueError("rank 10개 구간이 각 10명이 아님")
    split_by_id = {}
    for decile, rows in by_decile.items():
        ordered = sorted(rows, key=lambda row: digest(PROTOCOL_VERSION, season_id, row["id"]))
        for index, row in enumerate(ordered):
            split_by_id[row["id"]] = ("calibration" if index < CALIBRATION_PER_DECILE else "holdout", decile)
    return split_by_id


def make_cohort(leaders, player_payloads, season_id, started_at, completed_at, source_hashes):
    split_by_id = split_players(leaders, season_id)
    players_by_id = {row["id"]: row for payload in player_payloads for row in payload.get("data", [])}
    result = []
    for leader in sorted(leaders, key=lambda row: row["attributes"]["rank"]):
        player_id = leader["id"]
        if player_id not in players_by_id:
            raise ValueError("player batch에서 leaderboard ID 누락")
        split, decile = split_by_id[player_id]
        match_ids = [row["id"] for row in
                     players_by_id[player_id].get("relationships", {}).get("matches", {}).get("data", [])[:MATCHES_PER_PLAYER]]
        result.append({"player_key": digest(PROTOCOL_VERSION, season_id, player_id)[:24],
                       "rank": leader["attributes"]["rank"], "rank_decile": decile, "split": split,
                       "recent_match_ids": match_ids})
    return {"protocol_version": PROTOCOL_VERSION, "season_id": season_id,
            "snapshot_started_at": started_at, "snapshot_completed_at": completed_at,
            "source_sha256": source_hashes, "players": result}


def candidate_matches(cohort):
    contenders = defaultdict(dict)
    for player in cohort["players"]:
        for recent_index, match_id in enumerate(player["recent_match_ids"], 1):
            previous = contenders[match_id].get(player["player_key"])
            if previous is None or recent_index < previous["recent_index"]:
                contenders[match_id][player["player_key"]] = {
                    "match_id": match_id, "player_key": player["player_key"], "rank": player["rank"],
                    "rank_decile": player["rank_decile"], "split": player["split"],
                    "recent_index": recent_index}
    selected = []
    for match_id, by_player in contenders.items():
        owner = min(by_player.values(), key=lambda row: digest(PROTOCOL_VERSION, match_id, row["player_key"]))
        selected.append(owner)
    return sorted(selected, key=lambda row: (row["recent_index"], (row["rank"] - 1) % 10,
                                             row["rank_decile"], row["match_id"]))


def binomial_cdf(k, n, probability):
    if k < 0:
        return 0.0
    if k >= n:
        return 1.0
    return sum(math.comb(n, value) * probability ** value * (1 - probability) ** (n - value)
               for value in range(k + 1))


def _cdf_root(k, n, target):
    low, high = 0.0, 1.0
    for _ in range(80):
        middle = (low + high) / 2
        if binomial_cdf(k, n, middle) > target:
            low = middle
        else:
            high = middle
    return (low + high) / 2


def clopper_pearson_one_sided(successes, total, confidence=0.95):
    if total < 1 or not 0 <= successes <= total:
        raise ValueError("0 <= successes <= total, total >= 1 필요")
    alpha = 1 - confidence
    lower = 0.0 if successes == 0 else _cdf_root(successes - 1, total, 1 - alpha)
    upper = 1.0 if successes == total else _cdf_root(successes, total, alpha)
    return lower, upper


def wilson_interval(successes, total, z=1.959963984540054):
    if total < 1 or not 0 <= successes <= total:
        raise ValueError("0 <= successes <= total, total >= 1 필요")
    proportion = successes / total
    denominator = 1 + z * z / total
    center = (proportion + z * z / (2 * total)) / denominator
    radius = z * math.sqrt(proportion * (1 - proportion) / total + z * z / (4 * total * total)) / denominator
    lower = 0.0 if successes == 0 else max(0.0, center - radius)
    upper = 1.0 if successes == total else min(1.0, center + radius)
    return lower, upper


def cluster_bootstrap_interval(observations, seed, replicates=BOOTSTRAP_REPLICATES):
    groups = defaultdict(list)
    for row in observations:
        groups[row["player_key"]].append(row)
    keys = sorted(groups)
    if not keys:
        return None
    rng = random.Random(seed)
    rates = []
    for _ in range(replicates):
        sampled = [rng.choice(keys) for _ in keys]
        rows = [row for key in sampled for row in groups[key]]
        rates.append(sum(row["review_candidate"] for row in rows) / len(rows))
    rates.sort()
    return rates[int(0.025 * (replicates - 1))], rates[int(0.975 * (replicates - 1))]


def primary_decision(successes, total):
    if total < MIN_PRIMARY_PLAYERS:
        return {"status": "INSUFFICIENT_SAMPLE", "lower": None, "upper": None}
    lower, upper = clopper_pearson_one_sided(successes, total)
    if upper < REVIEW_RATE_GUARDRAIL:
        status = "CRITERION_SUPPORTED"
    elif lower >= REVIEW_RATE_GUARDRAIL:
        status = "CRITERION_NOT_SUPPORTED"
    else:
        status = "INCONCLUSIVE"
    return {"status": status, "lower": lower, "upper": upper}


class ApiSession:
    # ponytail: 단일 수집 프로세스 계약이다. 병렬 수집이 필요해질 때 OS file lock을 추가한다.
    def __init__(self, global_ledger, run_ledger, session_id, limit):
        if not 1 <= limit <= 60:
            raise SystemExit("--api-call-limit은 1~60")
        self.global_ledger = global_ledger
        self.run_ledger = run_ledger
        self.session_id = validate_token(session_id, "--session-id")
        self.limit = limit
        self.rows = []
        if global_ledger.exists():
            self.rows = [json.loads(line) for line in global_ledger.read_text().splitlines() if line.strip()]
        self.used = sum(row.get("session_id") == session_id and not row.get("cache_hit", False) for row in self.rows)

    def _append(self, row):
        body = json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n"
        for ledger in (self.global_ledger, self.run_ledger):
            ledger.parent.mkdir(parents=True, exist_ok=True)
            with ledger.open("a", encoding="utf-8") as stream:
                stream.write(body)
                stream.flush()
                os.fsync(stream.fileno())
        self.rows.append(row)

    def get(self, path, cache_path):
        if cache_path.exists():
            return json.loads(cache_path.read_text())
        if self.used >= self.limit:
            raise BudgetExhausted(f"API 호출 예산 소진: {self.used}/{self.limit}")
        network_rows = [row for row in self.rows if not row.get("cache_hit", False) and row.get("requested_at")]
        if network_rows:
            last = datetime.fromisoformat(network_rows[-1]["requested_at"])
            elapsed = (datetime.now(timezone.utc) - last).total_seconds()
            if elapsed < API_INTERVAL_S:
                time.sleep(API_INTERVAL_S - elapsed)
        requested_at = datetime.now(timezone.utc).isoformat(timespec="microseconds")
        key = api_key()
        self.used += 1
        try:
            response = requests.get(API + path, headers={"Authorization": f"Bearer {key}",
                                    "Accept": "application/vnd.api+json"}, timeout=30)
            status = response.status_code
            response.raise_for_status()
            write_once(cache_path, response.content)
            return response.json()
        finally:
            self._append({"session_id": self.session_id, "requested_at": requested_at,
                          "endpoint": path, "http_status": locals().get("status"), "cache_hit": False})


def run_paths(run_id):
    validate_token(run_id, "--run-id")
    return BRONZE / "v3" / run_id, SILVER / "v3" / run_id, GOLD / "v3" / run_id


def ensure_protocol(bronze):
    path = bronze / "protocol.json"
    if path.exists():
        protocol = json.loads(path.read_text())
        fixed = {"protocol_version": PROTOCOL_VERSION, "cohort_size": COHORT_SIZE,
                 "matches_per_player": MATCHES_PER_PLAYER, "mode": "squad-fpp",
                 "platform_region": "pc-as", "shard": "steam",
                 "r2": {"min_attacks": MIN_ATTACKS, "minimum_pool": 8, "z_threshold": Z_HIT},
                 "primary_guardrail": REVIEW_RATE_GUARDRAIL}
        if any(protocol.get(key) != value for key, value in fixed.items()):
            raise SystemExit("기존 run의 고정 protocol과 현재 코드 불일치")
        return protocol
    protocol = {"protocol_version": PROTOCOL_VERSION, "snapshot_started_at": utc_now(),
                "cohort_size": COHORT_SIZE, "matches_per_player": MATCHES_PER_PLAYER,
                "mode": "squad-fpp", "platform_region": "pc-as", "shard": "steam",
                "r2": {"min_attacks": MIN_ATTACKS, "minimum_pool": 8, "z_threshold": Z_HIT},
                "primary_guardrail": REVIEW_RATE_GUARDRAIL}
    write_once(path, stable_json(protocol))
    return protocol


def init_run(run_id, session_id, api_call_limit):
    bronze, silver, _ = run_paths(run_id)
    protocol = ensure_protocol(bronze)
    cohort_path = silver / "cohort.json"
    if cohort_path.exists():
        print(f"v3 init: frozen cohort 재사용 {run_id}")
        return json.loads(cohort_path.read_text())
    client = ApiSession(BRONZE / "v3" / "session-ledger.jsonl", bronze / "api-ledger.jsonl",
                        session_id, api_call_limit)
    seasons_path = bronze / "api" / "seasons.json"
    seasons = client.get("/shards/steam/seasons", seasons_path)
    season_id = current_season(seasons)
    leaderboard_path = bronze / "api" / "leaderboard.json"
    leaderboard = client.get(f"/shards/pc-as/leaderboards/{season_id}/squad-fpp", leaderboard_path)
    leaders = top_players(leaderboard, COHORT_SIZE)
    if sorted(row["attributes"]["rank"] for row in leaders) != list(range(1, COHORT_SIZE + 1)):
        raise ValueError("leaderboard rank 1~100 완전성 실패")
    player_payloads, player_paths = [], []
    ids = [row["id"] for row in leaders]
    for batch_index in range(0, COHORT_SIZE, 10):
        batch = ids[batch_index:batch_index + 10]
        path = bronze / "api" / "players" / f"{batch_index // 10 + 1:02d}.json"
        payload = client.get(f"/shards/steam/players?filter[playerIds]={quote(','.join(batch), safe=',')}", path)
        player_payloads.append(payload)
        player_paths.append(path)
    source_hashes = {"seasons": sha256_file(seasons_path), "leaderboard": sha256_file(leaderboard_path),
                     "player_batches": [sha256_file(path) for path in player_paths]}
    cohort = make_cohort(leaders, player_payloads, season_id, protocol["snapshot_started_at"], utc_now(), source_hashes)
    write_once(cohort_path, stable_json(cohort))
    print(f"v3 init: top{len(cohort['players'])} calibration=40 holdout=60 API={client.used}/{client.limit}")
    return cohort


def _match_cache(bronze, match_id):
    return bronze / "api" / "matches" / f"{match_id}.json"


def _has_telemetry(bronze, match_id):
    return any((bronze / "telemetry" / f"{match_id}{suffix}").exists() for suffix in (".json.gz", ".json"))


def collection_summary(cohort, bronze):
    counts = Counter()
    failed = set()
    ledger = bronze / "api-ledger.jsonl"
    if ledger.exists():
        for line in ledger.read_text().splitlines():
            row = json.loads(line)
            endpoint = row.get("endpoint", "")
            if "/matches/" in endpoint and (row.get("http_status") is None or row["http_status"] >= 400):
                failed.add(endpoint.rsplit("/", 1)[-1])
    for row in candidate_matches(cohort):
        cache = _match_cache(bronze, row["match_id"])
        if not cache.exists():
            counts["api_error" if row["match_id"] in failed else "pending"] += 1
            continue
        match = json.loads(cache.read_text())
        if match["data"]["attributes"].get("gameMode") != "squad-fpp":
            counts["mode_excluded"] += 1
        elif _has_telemetry(bronze, row["match_id"]):
            counts["ready"] += 1
        else:
            counts["telemetry_pending"] += 1
    counts["frozen_unique_references"] = sum(counts.values())
    return dict(counts)


def collect_run(run_id, session_id, api_call_limit):
    bronze, silver, _ = run_paths(run_id)
    cohort_path = silver / "cohort.json"
    if not cohort_path.exists():
        raise SystemExit("먼저 v3 init 실행 필요")
    cohort = json.loads(cohort_path.read_text())
    client = ApiSession(BRONZE / "v3" / "session-ledger.jsonl", bronze / "api-ledger.jsonl",
                        session_id, api_call_limit)
    for row in candidate_matches(cohort):
        match_id = row["match_id"]
        cache = _match_cache(bronze, match_id)
        changed = not cache.exists()
        try:
            match = client.get(f"/shards/steam/matches/{match_id}", cache)
        except BudgetExhausted as error:
            print(error)
            break
        except requests.RequestException:
            atomic_write_json(silver / "collection.json", collection_summary(cohort, bronze), indent=2)
            print(f"v3 collect: match 요청 실패, 다음 실행에서 재시도 ({match_id})")
            break
        if match.get("data", {}).get("id") != match_id:
            raise ValueError(f"match 응답 ID 불일치: {match_id}")
        if match["data"]["attributes"].get("gameMode") == "squad-fpp" and not _has_telemetry(bronze, match_id):
            try:
                download_telemetry(telemetry_url(match), match_id, version="v3", run_id=run_id,
                                   compatibility_copy=False)
                changed = True
            except requests.RequestException:
                atomic_write_json(silver / "collection.json", collection_summary(cohort, bronze), indent=2)
                print(f"v3 collect: telemetry 요청 실패, 다음 실행에서 재시도 ({match_id})")
                break
        if changed:
            atomic_write_json(silver / "collection.json", collection_summary(cohort, bronze), indent=2)
    summary = collection_summary(cohort, bronze)
    atomic_write_json(silver / "collection.json", summary, indent=2)
    print(f"v3 collect: {summary} API={client.used}/{client.limit}")
    return summary


def _identities(bronze, season_id):
    leaderboard = json.loads((bronze / "api" / "leaderboard.json").read_text())
    return {digest(PROTOCOL_VERSION, season_id, row["id"])[:24]:
            {"account_id": row["id"], "name": row["attributes"].get("name")}
            for row in top_players(leaderboard, COHORT_SIZE)}


def _snapshot_consistency(cohort, bronze):
    seasons_path = bronze / "api" / "seasons.json"
    leaderboard_path = bronze / "api" / "leaderboard.json"
    player_paths = sorted((bronze / "api" / "players").glob("*.json"))
    actual_hashes = {"seasons": sha256_file(seasons_path), "leaderboard": sha256_file(leaderboard_path),
                     "player_batches": [sha256_file(path) for path in player_paths]}
    leaderboard = json.loads(leaderboard_path.read_text())
    payloads = [json.loads(path.read_text()) for path in player_paths]
    expected = make_cohort(top_players(leaderboard, COHORT_SIZE), payloads, cohort["season_id"],
                           cohort["snapshot_started_at"], cohort["snapshot_completed_at"], actual_hashes)
    return actual_hashes == cohort.get("source_sha256"), expected["players"] == cohort.get("players")


def _pseudonymous_parsed(parsed, run_id):
    players = {}
    for name, player in parsed["players"].items():
        key = digest(run_id, player.get("account_id") or "", name)[:24]
        players[key] = {field: value for field, value in player.items() if field != "account_id"}
    return {"match_id": parsed["match_id"], "players": players, "event_count": parsed["event_count"]}


def _rate_summary(rows):
    total = len(rows)
    signals = sum(row["review_candidate"] for row in rows)
    interval = wilson_interval(signals, total) if total else (None, None)
    return {"review_candidates": signals, "evaluated": total,
            "review_candidate_rate": signals / total if total else None,
            "wilson_95": list(interval)}


def _subgroups(rows, field):
    groups = defaultdict(list)
    for row in rows:
        groups[str(row[field])].append(row)
    return {key: _rate_summary(values) for key, values in sorted(groups.items())}


def _status_groups(rows, field):
    groups = defaultdict(list)
    for row in rows:
        groups[str(row[field])].append(row)
    return {key: {"accepted": len(values), **dict(Counter(row["status"] for row in values))}
            for key, values in sorted(groups.items())}


def _v3_checks(cohort, candidates, observations, collection, data_errors, raw_identities,
               pseudonymous_errors, source_hashes_match, cohort_reproducible):
    players = cohort["players"]
    splits = Counter(row["split"] for row in players)
    states = Counter(row["status"] for row in observations)
    observed_text = json.dumps(observations, ensure_ascii=False)
    leaked = sum(bool(identity["account_id"] and identity["account_id"] in observed_text)
                 or bool(identity["name"] and identity["name"] in observed_text) for identity in raw_identities.values())
    return [
        _check("v3.cohort_size", "completeness", len(players) == 100, len(players), 100, "동결 cohort"),
        _check("v3.rank_unique", "uniqueness", {row["rank"] for row in players} == set(range(1, 101)),
               len({row["rank"] for row in players}), 100, "rank 1~100"),
        _check("v3.player_key_unique", "uniqueness",
               len({row["player_key"] for row in players}) == 100,
               len({row["player_key"] for row in players}), 100, "비식별 player_key"),
        _check("v3.split", "consistency", splits == {"calibration": 40, "holdout": 60}, dict(splits),
               {"calibration": 40, "holdout": 60}, "구간별 4/6 split"),
        _check("v3.snapshot_hashes", "integrity", source_hashes_match, source_hashes_match, True,
               "동결 source SHA-256 재검산"),
        _check("v3.cohort_reproducible", "consistency", cohort_reproducible, cohort_reproducible, True,
               "원 API payload에서 cohort·split 재생성"),
        _check("v3.snapshot_time", "timeliness",
               bool(cohort.get("snapshot_started_at") and cohort.get("snapshot_completed_at")
                    and cohort["snapshot_started_at"] <= cohort["snapshot_completed_at"]),
               {"started": cohort.get("snapshot_started_at"), "completed": cohort.get("snapshot_completed_at")},
               "started <= completed", "snapshot 구간"),
        _check("v3.candidate_unique", "uniqueness",
               len({row["match_id"] for row in candidates}) == len(candidates),
               len(candidates) - len({row["match_id"] for row in candidates}), 0, "공유 match 단일 귀속"),
        _check("v3.collection", "completeness", collection.get("pending", 0) == 0
               and collection.get("api_error", 0) == 0 and collection.get("telemetry_pending", 0) == 0,
               {key: collection.get(key, 0) for key in ("pending", "api_error", "telemetry_pending")},
               {"pending": 0, "api_error": 0, "telemetry_pending": 0}, "frozen reference 수집 완료"),
        _check("v3.collection_denominator", "consistency",
               collection.get("frozen_unique_references") == len(candidates),
               collection.get("frozen_unique_references"), len(candidates), "수집 상태 합계와 고정 후보"),
        _check("v3.data_errors", "validity", not data_errors, len(data_errors), 0, "target 식별·스키마 오류"),
        _check("v3.observation_denominator", "consistency",
               len(observations) == collection.get("ready", 0), len(observations),
               collection.get("ready", 0), "채택 mode ready와 Silver 관측 수"),
        _check("v3.observation_unique", "uniqueness",
               len({row["observation_id"] for row in observations}) == len(observations),
               len(observations) - len({row["observation_id"] for row in observations}), 0, "observation ID"),
        _check("v3.mode", "validity", all(row["mode"] == "squad-fpp" for row in observations),
               sum(row["mode"] != "squad-fpp" for row in observations), 0, "Silver 관측 mode"),
        _check("v3.status", "validity",
               set(states) <= {"target_below_min_attacks", "match_pool_below_8", "evaluated"},
               dict(states), "허용 상태만", "관측 상태 집합"),
        _check("v3.confidentiality", "confidentiality", leaked == 0, leaked, 0,
               "Silver observation 원 player ID·이름 노출"),
        _check("v3.parsed_pseudonym", "confidentiality", pseudonymous_errors == 0,
               pseudonymous_errors, 0, "Silver parsed key·account_id 검사"),
    ]


def _v3_manifest(run_id, protocol, artifacts, checks):
    manifest = {"schema_version": 1, "dataset_version": "v3", "run_id": run_id,
                "protocol_version": PROTOCOL_VERSION, "generated_at": utc_now(),
                "artifacts": sorted(artifacts, key=lambda row: row["path"]), "quality": _quality(checks)}
    atomic_write_json(MANIFESTS / "v3" / f"{run_id}.json", manifest, indent=2)
    return manifest


def evaluate_run(run_id):
    bronze, silver, gold = run_paths(run_id)
    protocol = ensure_protocol(bronze)
    cohort_path = silver / "cohort.json"
    if not cohort_path.exists():
        raise SystemExit("먼저 v3 init 실행 필요")
    cohort = json.loads(cohort_path.read_text())
    candidates = candidate_matches(cohort)
    identities = _identities(bronze, cohort["season_id"])
    source_hashes_match, cohort_reproducible = _snapshot_consistency(cohort, bronze)
    observations, data_errors, parsed_paths, parsed_counts = [], [], [], {}
    pseudonymous_errors = 0
    for row in candidates:
        match_id = row["match_id"]
        cache = _match_cache(bronze, match_id)
        if not cache.exists():
            continue
        match = json.loads(cache.read_text())
        attrs = match["data"]["attributes"]
        if attrs.get("gameMode") != "squad-fpp" or not _has_telemetry(bronze, match_id):
            continue
        parsed = parse_match(match_id, version="v3", run_id=run_id)
        identity = identities[row["player_key"]]
        try:
            try:
                measure = r2_observation(parsed["players"], account_id=identity["account_id"])
            except ValueError:
                measure = r2_observation(parsed["players"], name=identity["name"])
        except ValueError as error:
            data_errors.append({"match_id": match_id, "error": str(error)})
            continue
        parsed_path = silver / "parsed" / f"{match_id}.json"
        pseudonymous = _pseudonymous_parsed(parsed, run_id)
        pseudonymous_errors += int(len(pseudonymous["players"]) != len(parsed["players"]))
        pseudonymous_errors += sum(not re.fullmatch(r"[0-9a-f]{24}", key)
                                   or "account_id" in player for key, player in pseudonymous["players"].items())
        atomic_write_json(parsed_path, pseudonymous)
        parsed_paths.append(parsed_path)
        parsed_counts[match_id] = len(pseudonymous["players"])
        observations.append({"observation_id": digest(PROTOCOL_VERSION, match_id, row["player_key"])[:24],
                             **row, "season_id": cohort["season_id"], "mode": attrs.get("gameMode"),
                             "map": attrs.get("mapName"), **measure,
                             "skip_reason": None if measure["status"] == "evaluated" else measure["status"]})
    observation_path = silver / "observations.json"
    atomic_write_json(observation_path, observations, indent=1)
    error_path = silver / "data-errors.json"
    atomic_write_json(error_path, data_errors, indent=1)
    collection = collection_summary(cohort, bronze)
    atomic_write_json(silver / "collection.json", collection, indent=2)
    checks = _v3_checks(cohort, candidates, observations, collection, data_errors, identities,
                        pseudonymous_errors, source_hashes_match, cohort_reproducible)
    quality = _quality(checks)
    result = None
    if quality["status"] == "PASS":
        evaluated = [row for row in observations if row["status"] == "evaluated"]
        holdout = [row for row in evaluated if row["split"] == "holdout"]
        by_player = defaultdict(list)
        for row in holdout:
            by_player[row["player_key"]].append(row)
        primary = [min(rows, key=lambda row: (row["recent_index"], row["match_id"]))
                   for rows in by_player.values()]
        primary_signals = sum(row["review_candidate"] for row in primary)
        decision = primary_decision(primary_signals, len(primary))
        secondary = _rate_summary(holdout)
        secondary["player_cluster_bootstrap_95"] = cluster_bootstrap_interval(
            holdout, int(digest(PROTOCOL_VERSION, run_id)[:16], 16))
        calibration = [row for row in evaluated if row["split"] == "calibration"]
        calibration_summary = _rate_summary(calibration)
        calibration_ratios = [row["ratio"] for row in calibration]
        calibration_summary.update({"ratio_mean": statistics.mean(calibration_ratios) if calibration_ratios else None,
                                    "ratio_sd": statistics.pstdev(calibration_ratios) if len(calibration_ratios) > 1 else None})
        result = {"protocol_version": PROTOCOL_VERSION, "run_id": run_id, "generated_at": utc_now(),
                  "cohort": {"season_id": cohort["season_id"], "players": len(cohort["players"]),
                             "calibration_players": 40, "holdout_players": 60},
                  "denominators": {"frozen_unique_references": len(candidates), **collection,
                                   "accepted_observations": len(observations),
                                   "target_below_min_attacks": sum(row["status"] == "target_below_min_attacks" for row in observations),
                                   "match_pool_below_8": sum(row["status"] == "match_pool_below_8" for row in observations),
                                   "evaluated": len(evaluated)},
                  "primary": {"unit": "first_evaluated_match_per_holdout_player",
                              "review_candidates": primary_signals, "evaluated_players": len(primary),
                              "review_candidate_rate": primary_signals / len(primary) if primary else None,
                              "one_sided_95": {"lower": decision["lower"], "upper": decision["upper"]},
                              "guardrail": REVIEW_RATE_GUARDRAIL, "conclusion": decision["status"]},
                  "secondary": secondary,
                  "calibration": calibration_summary,
                  "by_rank_decile": _subgroups(holdout, "rank_decile"), "by_map": _subgroups(holdout, "map"),
                  "status_by_split": _status_groups(observations, "split"),
                  "status_by_rank_decile": _status_groups(observations, "rank_decile"),
                  "experiment_status": "COMPLETE" if len(primary) >= MIN_PRIMARY_PLAYERS
                  and len(holdout) >= MIN_SECONDARY_OBSERVATIONS else "INTERMEDIATE",
                  "threshold_changed": False, "human_review": "DEFERRED_UNTIL_USER_REQUEST"}
        atomic_write_json(gold / "validation.json", result, indent=2)
    artifacts = []
    event_counts = {path.stem: json.loads(path.read_text()).get("event_count") for path in parsed_paths}
    for path in sorted(bronze.rglob("*")):
        if path.is_file():
            if path.parent.name == "telemetry":
                match_id = path.name[:-8] if path.name.endswith(".json.gz") else path.name[:-5]
                records = event_counts.get(match_id)
                encoding = "gzip" if path.suffix == ".gz" else "json"
            elif path.suffix == ".jsonl":
                records = sum(1 for line in path.read_text().splitlines() if line.strip())
                encoding = None
            else:
                records, encoding = 1, None
            artifacts.append(_artifact(path, "bronze", path.parent.name, records, source_encoding=encoding))
    cohort_sources = [bronze / "api" / "seasons.json", bronze / "api" / "leaderboard.json",
                      *sorted((bronze / "api" / "players").glob("*.json"))]
    artifacts.append(_artifact(cohort_path, "silver", "frozen_cohort", len(cohort["players"]),
                               tuple(cohort_sources)))
    artifacts.append(_artifact(silver / "collection.json", "silver", "collection_state", 1,
                               tuple(_match_cache(bronze, row["match_id"]) for row in candidates
                                     if _match_cache(bronze, row["match_id"]).exists())))
    artifacts.append(_artifact(observation_path, "silver", "r2_observations", len(observations), parsed_paths))
    artifacts.append(_artifact(error_path, "silver", "data_errors", len(data_errors), parsed_paths))
    for path in parsed_paths:
        match_id = path.stem
        telemetry = next(bronze / "telemetry" / f"{match_id}{suffix}"
                         for suffix in (".json.gz", ".json")
                         if (bronze / "telemetry" / f"{match_id}{suffix}").exists())
        artifacts.append(_artifact(path, "silver", "parsed_players", parsed_counts[match_id], (telemetry,)))
    if result is not None:
        artifacts.append(_artifact(gold / "validation.json", "gold", "holdout_validation", 1,
                                   (observation_path, cohort_path)))
    manifest = _v3_manifest(run_id, protocol, artifacts, checks)
    if manifest["quality"]["status"] != "PASS":
        raise RuntimeError(f"v3 데이터 품질 게이트 FAIL: {manifest['quality']['error_count']} ERROR")
    verify_artifacts(manifest)
    print(f"v3 evaluate: {result['experiment_status']} primary={result['primary']['evaluated_players']} "
          f"secondary={result['secondary']['evaluated']} DQ=PASS")
    return result


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("init", "collect"):
        command = commands.add_parser(name)
        command.add_argument("--run-id", required=True)
        command.add_argument("--session-id", required=True)
        command.add_argument("--api-call-limit", required=True, type=int)
    evaluate = commands.add_parser("evaluate")
    evaluate.add_argument("--run-id", required=True)
    args = parser.parse_args()
    if args.command == "init":
        try:
            init_run(args.run_id, args.session_id, args.api_call_limit)
        except BudgetExhausted as error:
            print(error)
    elif args.command == "collect":
        collect_run(args.run_id, args.session_id, args.api_call_limit)
    else:
        evaluate_run(args.run_id)


if __name__ == "__main__":
    main()
