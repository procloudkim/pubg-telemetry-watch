"""매치 텔레메트리 수집.
사용:  python -m src.fetch --player <닉네임> [--shard steam] [--limit 3]
       python -m src.fetch --sample [--shard steam] [--limit 3]   # 랜덤 공개 매치"""
import argparse, gzip, json, time
import requests
from .common import DATA, api_get

def telemetry_url(match):
    return [i for i in match.get("included", []) if i.get("type") == "asset"][0]["attributes"]["URL"]

def download_telemetry(url, match_id):
    with requests.get(url, headers={"Accept-Encoding": "gzip"}, timeout=60, stream=True) as r:
        r.raise_for_status()
        r.raw.decode_content = False
        body = r.raw.read()
    compressed = body[:2] == b"\x1f\x8b"
    if compressed:
        body = gzip.decompress(body)
    DATA.mkdir(exist_ok=True)
    (DATA / f"{match_id}.telemetry.json").write_bytes(body)
    return "gzip" if compressed else "json"

def match_ids_for_player(name, shard):
    data = api_get(f"/shards/{shard}/players?filter[playerNames]={name}")
    players = data.get("data", [])
    if not players:
        raise SystemExit(f"플레이어 없음: {name} (kakao 계정이면 --shard kakao)")
    return [m["id"] for m in players[0]["relationships"]["matches"]["data"]]

def match_ids_sample(shard):
    data = api_get(f"/shards/{shard}/samples")
    return [m["id"] for m in data["data"]["relationships"]["matches"]["data"]]

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--player"); p.add_argument("--sample", action="store_true")
    p.add_argument("--shard", default="steam"); p.add_argument("--limit", type=int, default=3)
    a = p.parse_args()
    ids = match_ids_for_player(a.player, a.shard) if a.player else match_ids_sample(a.shard)
    manifest = []
    for mid in ids[: a.limit]:
        time.sleep(7)
        match = api_get(f"/shards/{a.shard}/matches/{mid}")
        attrs = match["data"]["attributes"]
        encoding = download_telemetry(telemetry_url(match), mid)
        manifest.append({"match_id": mid, "map": attrs.get("mapName"), "mode": attrs.get("gameMode"), "duration_s": attrs.get("duration")})
        print(f"수집: {mid} map={attrs.get('mapName')} mode={attrs.get('gameMode')} telemetry={encoding}")
    (DATA / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1))

if __name__ == "__main__":
    main()
