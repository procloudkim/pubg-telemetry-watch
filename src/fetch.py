"""매치 텔레메트리 수집.
사용:  python -m src.fetch --player <닉네임> [--shard steam] [--limit 3]
       python -m src.fetch --sample [--shard steam] [--limit 3]   # 랜덤 공개 매치"""
import argparse, gzip, json, time
from datetime import datetime, timezone
from urllib.parse import quote
import requests
from .common import BRONZE, DATA, SILVER, api_get, atomic_write_bytes, atomic_write_json, write_once

def telemetry_url(match):
    for item in match.get("included", []):
        if item.get("type") == "asset" and (item.get("attributes") or {}).get("URL"):
            return item["attributes"]["URL"]
    raise ValueError("match 응답에 telemetry asset URL 없음")

def download_telemetry(url, match_id, *, version="v1", run_id=None, compatibility_copy=True):
    with requests.get(url, headers={"Accept-Encoding": "gzip"}, timeout=60, stream=True) as r:
        r.raise_for_status()
        r.raw.decode_content = False
        body = r.raw.read()
    compressed = body[:2] == b"\x1f\x8b"
    base = BRONZE / version
    if run_id:
        base /= run_id
    write_once(base / "telemetry" / f"{match_id}{'.json.gz' if compressed else '.json'}", body)
    decoded = gzip.decompress(body) if compressed else body
    json.loads(decoded)
    if compatibility_copy:
        atomic_write_bytes(DATA / f"{match_id}.telemetry.json", decoded)
    return "gzip" if compressed else "json"

def match_ids_for_player(name, shard, raw_path=None):
    data = api_get(f"/shards/{shard}/players?filter[playerNames]={quote(name)}", raw_path)
    players = data.get("data", [])
    if not players:
        raise SystemExit(f"플레이어 없음: {name} (kakao 계정이면 --shard kakao)")
    return [m["id"] for m in players[0]["relationships"]["matches"]["data"]]

def match_ids_sample(shard, raw_path=None):
    data = api_get(f"/shards/{shard}/samples", raw_path)
    return [m["id"] for m in data["data"]["relationships"]["matches"]["data"]]

def main():
    p = argparse.ArgumentParser()
    source = p.add_mutually_exclusive_group(required=True)
    source.add_argument("--player"); source.add_argument("--sample", action="store_true")
    p.add_argument("--shard", default="steam"); p.add_argument("--limit", type=int, default=3)
    a = p.parse_args()
    if not 1 <= a.limit <= 59:
        raise SystemExit("--limit은 1~59 (선택 1회 포함 세션 60회 이하)")
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    api_dir = BRONZE / "v1" / "api" / run_id
    source_path = api_dir / ("player.json" if a.player else "sample.json")
    ids = match_ids_for_player(a.player, a.shard, source_path) if a.player else match_ids_sample(a.shard, source_path)
    manifest = []
    for mid in ids[: a.limit]:
        time.sleep(7)
        match = api_get(f"/shards/{a.shard}/matches/{mid}", api_dir / "matches" / f"{mid}.json")
        attrs = match["data"]["attributes"]
        encoding = download_telemetry(telemetry_url(match), mid)
        manifest.append({"match_id": mid, "map": attrs.get("mapName"), "mode": attrs.get("gameMode"),
                         "duration_s": attrs.get("duration"), "telemetry": encoding})
        print(f"수집: {mid} map={attrs.get('mapName')} mode={attrs.get('gameMode')} telemetry={encoding}")
    atomic_write_json(SILVER / "v1" / "selection.json", manifest, indent=1)
    atomic_write_json(DATA / "manifest.json", manifest, indent=1)

if __name__ == "__main__":
    main()
