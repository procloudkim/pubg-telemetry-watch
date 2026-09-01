"""룰 기반 이상 신호. 신호는 검토 후보이지 치터 판정이 아니다.
R1 도보 속도(차량 제외) / R2 명중 효율 z-score / R3 킬 버스트"""
import argparse, json, statistics
from .common import DATA

SPEED_MS = 8.5; SPEED_WINDOW_S = 5
Z_HIT = 3.0; MIN_ATTACKS = 30
KILL_N = 3; KILL_WINDOW_S = 12

def in_vehicle(t, spans):
    return any(a - 2 <= t <= b + 2 for a, b in spans)

def r1_speed(name, p):
    pos = p["positions"]; out = []; i = 0
    for j in range(len(pos)):
        while pos[j][0] - pos[i][0] > SPEED_WINDOW_S: i += 1
        t0, x0, y0 = pos[i]; t1, x1, y1 = pos[j]
        dt = t1 - t0
        if dt < 2 or in_vehicle(t0, p["vehicle_spans"]) or in_vehicle(t1, p["vehicle_spans"]): continue
        v = ((x1-x0)**2 + (y1-y0)**2) ** 0.5 / dt
        if v > SPEED_MS:
            out.append({"rule": "R1_speed", "player": name, "value": round(v, 2), "threshold": SPEED_MS,
                        "evidence": {"t_start": round(t0,1), "t_end": round(t1,1),
                                     "from_m": [round(x0), round(y0)], "to_m": [round(x1), round(y1)]}})
    return [max(out, key=lambda s: s["value"])] if out else []

def r2_hit_ratio(players):
    ratios = {n: p["damage_events"]/p["attacks"] for n, p in players.items() if p["attacks"] >= MIN_ATTACKS}
    if len(ratios) < 8: return []
    mean = statistics.mean(ratios.values()); sd = statistics.pstdev(ratios.values()) or 1e-9
    out = []
    for n, r in ratios.items():
        z = (r - mean) / sd
        if z > Z_HIT:
            out.append({"rule": "R2_hit_ratio", "player": n, "value": round(r, 3),
                        "threshold": f"z>{Z_HIT} (mean {mean:.3f}, sd {sd:.3f})",
                        "evidence": {"attacks": players[n]["attacks"], "damage_events": players[n]["damage_events"], "z": round(z, 2)}})
    return out

def r3_kill_burst(name, p):
    ks = sorted(p["kills"])
    for i in range(len(ks) - KILL_N + 1):
        if ks[i+KILL_N-1] - ks[i] <= KILL_WINDOW_S:
            return [{"rule": "R3_kill_burst", "player": name, "value": KILL_N,
                     "threshold": f"{KILL_N} kills/{KILL_WINDOW_S}s",
                     "evidence": {"kill_times": [round(t, 1) for t in ks[i:i+KILL_N]]}}]
    return []

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--match")
    a = ap.parse_args()
    ids = [a.match] if a.match else [m["match_id"] for m in json.loads((DATA / "manifest.json").read_text())]
    all_signals = []
    for mid in ids:
        players = json.loads((DATA / f"{mid}.parsed.json").read_text())["players"]
        sig = []
        for n, p in players.items():
            sig += r1_speed(n, p) + r3_kill_burst(n, p)
        sig += r2_hit_ratio(players)
        for s in sig: s["match_id"] = mid
        all_signals += sig
        print(f"탐지: {mid} 신호 {len(sig)}건 (플레이어 {len(players)})")
    (DATA / "signals.json").write_text(json.dumps(all_signals, ensure_ascii=False, indent=1))

if __name__ == "__main__":
    main()
