"""리더보드 top10 최근 매치로 R2 상위권 기준선을 측정한다."""
import argparse
import statistics
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from urllib.parse import quote

from .common import BRONZE, DATA, GOLD, SILVER, api_get, atomic_write_json
from .detect import MIN_ATTACKS, Z_HIT, r2_observation
from .fetch import download_telemetry, telemetry_url
from .parse import RULE_PROTOCOL_VERSION, parse_match

API_INTERVAL_S = 7


def current_season(payload):
    for row in payload.get("data", []):
        if (row.get("attributes") or {}).get("isCurrentSeason"):
            return row["id"]
    raise SystemExit("현재 시즌을 찾지 못함")


def top_players(payload, limit):
    players = [row for row in payload.get("included", []) if row.get("type") == "player"]
    players.sort(key=lambda row: (row.get("attributes") or {}).get("rank", 10**9))
    return players[:limit]


def round_robin_matches(match_ids_by_player, per_player):
    selected = []
    seen = set()
    for index in range(per_player):
        for match_ids in match_ids_by_player.values():
            if index < len(match_ids) and match_ids[index] not in seen:
                seen.add(match_ids[index])
                selected.append(match_ids[index])
    return selected


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--platform-region", default="pc-as")
    parser.add_argument("--shard", default="steam")
    parser.add_argument("--mode", default="squad-fpp")
    parser.add_argument("--top", type=int, default=10)
    parser.add_argument("--matches-per-player", type=int, default=5)
    parser.add_argument("--api-call-limit", type=int, default=60)
    args = parser.parse_args()
    if not 1 <= args.top <= 10 or args.matches_per_player < 1 or not 3 <= args.api_call_limit <= 60:
        raise SystemExit("--top은 1~10, --matches-per-player는 1 이상, --api-call-limit은 3~60이어야 함")

    calls = 0
    last_request = None

    api_run = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    api_dir = BRONZE / "v2" / "api" / api_run

    def get(path, raw_path):
        nonlocal calls, last_request
        if calls >= args.api_call_limit:
            raise SystemExit(f"API 호출 예산 소진: {calls}/{args.api_call_limit}")
        if last_request is not None:
            time.sleep(max(0, API_INTERVAL_S - (time.monotonic() - last_request)))
        last_request = time.monotonic()
        calls += 1
        return api_get(path, raw_path)

    season_id = current_season(get(f"/shards/{args.shard}/seasons", api_dir / "seasons.json"))
    leaderboard = get(f"/shards/{args.platform_region}/leaderboards/{season_id}/{args.mode}",
                      api_dir / "leaderboard.json")
    leaders = top_players(leaderboard, args.top)
    if len(leaders) != args.top:
        raise SystemExit(f"리더보드 인원 부족: {len(leaders)}/{args.top}")

    ids = [row["id"] for row in leaders]
    players = get(f"/shards/{args.shard}/players?filter[playerIds]={quote(','.join(ids), safe=',')}",
                  api_dir / "players.json")
    recent = {
        row["id"]: [match["id"] for match in row["relationships"]["matches"]["data"][:args.matches_per_player]]
        for row in players.get("data", [])
    }
    candidates = round_robin_matches({player_id: recent.get(player_id, []) for player_id in ids}, args.matches_per_player)
    selected = candidates[: args.api_call_limit - calls]
    if not selected:
        raise SystemExit("매치 API 호출 예산이 없음")

    names = {row["id"]: row["attributes"]["name"] for row in leaders}
    ranks = {row["id"]: row["attributes"]["rank"] for row in leaders}
    targets_by_match = defaultdict(list)
    for player_id in ids:
        for match_id in recent.get(player_id, []):
            if match_id in selected:
                targets_by_match[match_id].append(player_id)

    ratios = []
    observed_ranks = set()
    current_rule_signals = 0
    current_rule_statuses = []
    manifest = []
    DATA.mkdir(exist_ok=True)
    for index, match_id in enumerate(selected, 1):
        match = get(f"/shards/{args.shard}/matches/{match_id}", api_dir / "matches" / f"{match_id}.json")
        attributes = match["data"]["attributes"]
        encoding = download_telemetry(telemetry_url(match), match_id, version="v2")
        parsed = parse_match(match_id, version="v2")
        atomic_write_json(SILVER / "v2" / "parsed" / f"{match_id}.json", parsed)
        atomic_write_json(DATA / f"{match_id}.parsed.json", parsed)
        for player_id in targets_by_match[match_id]:
            try:
                observation = r2_observation(parsed["players"], account_id=player_id)
            except ValueError:
                try:
                    observation = r2_observation(parsed["players"], name=names[player_id])
                except ValueError:
                    observation = {"status": "target_not_observed", "review_candidate": False}
            if observation.get("attacks", 0) >= MIN_ATTACKS:
                ratios.append(observation["ratio"])
                observed_ranks.add(ranks[player_id])
            current_rule_statuses.append(observation["status"])
            current_rule_signals += observation["review_candidate"]
        manifest.append({
            "match_id": match_id,
            "map": attributes.get("mapName"),
            "mode": attributes.get("gameMode"),
            "duration_s": attributes.get("duration"),
            "telemetry": encoding,
        })
        print(f"엘리트 수집: {index}/{len(selected)} telemetry={encoding}")

    if len(ratios) < 2:
        raise SystemExit(f"R2 기준선 표본 부족: {len(ratios)}")
    mean = statistics.mean(ratios)
    sd = statistics.pstdev(ratios)
    z_scores = [(ratio - mean) / sd if sd else 0.0 for ratio in ratios]
    reference_signals = sum(z > Z_HIT for z in z_scores)
    coverage = [sum(match_id in selected for match_id in recent.get(player_id, [])) for player_id in ids]
    status_counts = Counter(current_rule_statuses)
    evaluated_observations = status_counts.pop("evaluated", 0)
    result = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "rule_protocol_version": RULE_PROTOCOL_VERSION,
        "cohort": {
            "platform_region": args.platform_region,
            "season_id": season_id,
            "mode": args.mode,
            "leaderboard_players": len(leaders),
            "target_matches_per_player": args.matches_per_player,
            "matches_per_player_min": min(coverage),
            "matches_per_player_mean": round(statistics.mean(coverage), 2),
            "matches_per_player_max": max(coverage),
            "unique_matches": len(selected),
            "qualified_observations": len(ratios),
            "qualified_players": len(observed_ranks),
        },
        "elite_reference": {
            "ratio_mean": round(mean, 4),
            "ratio_sd": round(sd, 4),
            "ratios": [round(ratio, 4) for ratio in ratios],
            "current_threshold_z": Z_HIT,
            "max_observed_z": round(max(z_scores), 4),
            "signals": reference_signals,
            "review_candidate_rate": round(reference_signals / len(ratios), 4),
        },
        "current_match_rule": {
            "signals": current_rule_signals,
            "target_observations": len(current_rule_statuses),
            "evaluated_observations": evaluated_observations,
            "skipped_observations": len(current_rule_statuses) - evaluated_observations,
            "skipped_by_reason": dict(sorted(status_counts.items())),
            "review_candidate_rate": (current_rule_signals / evaluated_observations
                                      if evaluated_observations else None),
            "denominator_status": "MEASURED",
        },
        "api_calls": calls,
        "threshold_changed": False,
    }
    atomic_write_json(SILVER / "v2" / "selection.json", manifest, indent=1)
    atomic_write_json(GOLD / "v2" / "baseline.json", result, indent=1)
    atomic_write_json(DATA / "elite-manifest.json", manifest, indent=1)
    atomic_write_json(DATA / "elite-baseline.json", result, indent=1)
    rate = result["current_match_rule"]["review_candidate_rate"]
    rate_text = f"{rate:.2%}" if rate is not None else "산출 불가"
    print(f"엘리트 기준선: top{len(leaders)} 매치 {len(selected)}판 관측 {len(ratios)}건 "
          f"R2 신호 {current_rule_signals}건 후보율 {rate_text} API {calls}회")


if __name__ == "__main__":
    main()
