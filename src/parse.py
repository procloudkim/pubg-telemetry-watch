"""텔레메트리 이벤트 → 플레이어별 시계열/집계. 좌표 cm→m. 차량 구간 기록(속도 룰 제외용)."""
import argparse, json
from datetime import datetime
from .common import DATA, SILVER, atomic_write_json, load_events

def ts(ev):
    return datetime.fromisoformat(ev["_D"].replace("Z", "+00:00")).timestamp()

def parse_match(match_id, *, version=None, run_id=None):
    events = load_events(match_id, version, run_id)
    players = {}
    def P(name, account_id=None):
        player = players.setdefault(name, {"account_id": account_id, "positions": [], "vehicle_spans": [], "_veh": None,
            "attacks": 0, "damage_events": 0, "damage_dealt": 0.0, "kills": [], "headshot_kills": 0})
        if account_id and not player["account_id"]:
            player["account_id"] = account_id
        return player
    for ev in events:
        t = ev.get("_T")
        if t == "LogPlayerPosition":
            ch = ev.get("character") or {}
            if ch.get("name"):
                loc = ch.get("location") or {}
                P(ch["name"], ch.get("accountId"))["positions"].append((ts(ev), loc.get("x", 0)/100, loc.get("y", 0)/100))
        elif t == "LogVehicleRide":
            ch = ev.get("character") or {}
            if ch.get("name"): P(ch["name"], ch.get("accountId"))["_veh"] = ts(ev)
        elif t == "LogVehicleLeave":
            ch = ev.get("character") or {}
            if ch.get("name"):
                p = P(ch["name"], ch.get("accountId"))
                if p["_veh"] is not None:
                    p["vehicle_spans"].append((p["_veh"], ts(ev))); p["_veh"] = None
        elif t == "LogPlayerAttack":
            at = ev.get("attacker") or {}
            if at.get("name"): P(at["name"], at.get("accountId"))["attacks"] += 1
        elif t == "LogPlayerTakeDamage":
            at = ev.get("attacker") or {}
            if at.get("name"):
                p = P(at["name"], at.get("accountId")); p["damage_events"] += 1; p["damage_dealt"] += float(ev.get("damage") or 0)
        elif t == "LogPlayerKillV2":
            kl = ev.get("killer") or {}
            if kl.get("name"):
                p = P(kl["name"], kl.get("accountId")); p["kills"].append(ts(ev))
                dr = str(ev.get("damageReason") or (ev.get("killerDamageInfo") or {}).get("damageReason", ""))
                if "HeadShot" in dr: p["headshot_kills"] += 1
    for p in players.values():
        if p["_veh"] is not None and p["positions"]:
            p["vehicle_spans"].append((p["_veh"], p["positions"][-1][0]))
        del p["_veh"]
    return {"match_id": match_id, "players": players, "event_count": len(events)}

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--match")
    a = ap.parse_args()
    selection = SILVER / "v1" / "selection.json"
    ids = [a.match] if a.match else [m["match_id"] for m in json.loads((selection if selection.exists() else DATA / "manifest.json").read_text())]
    for mid in ids:
        out = parse_match(mid, version="v1")
        atomic_write_json(SILVER / "v1" / "parsed" / f"{mid}.json", out)
        atomic_write_json(DATA / f"{mid}.parsed.json", out)
        print(f"파싱: {mid} 이벤트 {out['event_count']:,} 플레이어 {len(out['players'])}")

if __name__ == "__main__":
    main()
