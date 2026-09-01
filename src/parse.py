"""텔레메트리 이벤트 → 플레이어별 시계열/집계. 좌표 cm→m. 차량 구간 기록(속도 룰 제외용)."""
import argparse, json
from datetime import datetime
from .common import DATA, load_events

def ts(ev):
    return datetime.fromisoformat(ev["_D"].replace("Z", "+00:00")).timestamp()

def parse_match(match_id):
    events = load_events(match_id)
    players = {}
    def P(name):
        return players.setdefault(name, {"positions": [], "vehicle_spans": [], "_veh": None,
            "attacks": 0, "damage_events": 0, "damage_dealt": 0.0, "kills": [], "headshot_kills": 0})
    for ev in events:
        t = ev.get("_T")
        if t == "LogPlayerPosition":
            ch = ev.get("character") or {}
            if ch.get("name"):
                loc = ch.get("location") or {}
                P(ch["name"])["positions"].append((ts(ev), loc.get("x", 0)/100, loc.get("y", 0)/100))
        elif t == "LogVehicleRide":
            ch = ev.get("character") or {}
            if ch.get("name"): P(ch["name"])["_veh"] = ts(ev)
        elif t == "LogVehicleLeave":
            ch = ev.get("character") or {}
            if ch.get("name"):
                p = P(ch["name"])
                if p["_veh"] is not None:
                    p["vehicle_spans"].append((p["_veh"], ts(ev))); p["_veh"] = None
        elif t == "LogPlayerAttack":
            at = ev.get("attacker") or {}
            if at.get("name"): P(at["name"])["attacks"] += 1
        elif t == "LogPlayerTakeDamage":
            at = ev.get("attacker") or {}
            if at.get("name"):
                p = P(at["name"]); p["damage_events"] += 1; p["damage_dealt"] += float(ev.get("damage") or 0)
        elif t == "LogPlayerKillV2":
            kl = ev.get("killer") or {}
            if kl.get("name"):
                p = P(kl["name"]); p["kills"].append(ts(ev))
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
    ids = [a.match] if a.match else [m["match_id"] for m in json.loads((DATA / "manifest.json").read_text())]
    for mid in ids:
        out = parse_match(mid)
        (DATA / f"{mid}.parsed.json").write_text(json.dumps(out, ensure_ascii=False))
        print(f"파싱: {mid} 이벤트 {out['event_count']:,} 플레이어 {len(out['players'])}")

if __name__ == "__main__":
    main()
