import json
import math
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from src.common import atomic_write_json, sha256_file, write_once
from src.detect import r2_observation
from src.v3 import (ApiSession, BudgetExhausted, candidate_matches, clopper_pearson_one_sided,
                    evaluate_run, make_cohort, primary_decision, run_paths, split_players,
                    wilson_interval)


class V3ProtocolTest(unittest.TestCase):
    def test_decile_split_is_complete_disjoint_and_deterministic(self):
        leaders = [{"id": f"player-{rank}", "attributes": {"rank": rank}}
                   for rank in range(100, 0, -1)]
        first = split_players(leaders, "season")
        second = split_players(list(reversed(leaders)), "season")
        self.assertEqual(first, second)
        for decile in range(1, 11):
            values = [split_name for split_name, group in first.values() if group == decile]
            self.assertEqual(values.count("calibration"), 4)
            self.assertEqual(values.count("holdout"), 6)

    def test_shared_match_has_exactly_one_owner(self):
        cohort = {"players": [
            {"player_key": "a", "rank": 1, "rank_decile": 1, "split": "calibration",
             "recent_match_ids": ["shared", "only-a"]},
            {"player_key": "b", "rank": 11, "rank_decile": 2, "split": "holdout",
             "recent_match_ids": ["shared", "only-b"]},
        ]}
        rows = candidate_matches(cohort)
        self.assertEqual({row["match_id"] for row in rows}, {"shared", "only-a", "only-b"})
        self.assertEqual(sum(row["match_id"] == "shared" for row in rows), 1)

    def test_predeclared_binomial_bound(self):
        lower, upper = clopper_pearson_one_sided(0, 59)
        self.assertEqual(lower, 0.0)
        self.assertAlmostEqual(upper, 1 - math.pow(0.05, 1 / 59), places=10)
        self.assertLess(upper, 0.05)
        self.assertEqual(primary_decision(0, 58)["status"], "INSUFFICIENT_SAMPLE")
        self.assertEqual(primary_decision(0, 59)["status"], "CRITERION_SUPPORTED")

    def test_wilson_zero_event_reference(self):
        lower, upper = wilson_interval(0, 150)
        self.assertEqual(lower, 0.0)
        self.assertAlmostEqual(upper, 0.02497, places=4)

    def test_r2_statuses_are_exclusive(self):
        low = {"target": {"account_id": "id", "attacks": 29, "damage_events": 29}}
        self.assertEqual(r2_observation(low, account_id="id")["status"], "target_below_min_attacks")
        small_pool = {f"p{i}": {"account_id": str(i), "attacks": 30, "damage_events": i}
                      for i in range(7)}
        self.assertEqual(r2_observation(small_pool, account_id="0")["status"], "match_pool_below_8")
        evaluated = {f"p{i}": {"account_id": str(i), "attacks": 100,
                                "damage_events": 100 if i == 0 else 10} for i in range(11)}
        result = r2_observation(evaluated, account_id="0")
        self.assertEqual(result["status"], "evaluated")
        self.assertTrue(result["review_candidate"])


class BronzeWriteOnceTest(unittest.TestCase):
    def test_write_once_reuses_equal_bytes_and_rejects_change(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "raw.json"
            write_once(path, b"{}")
            write_once(path, b"{}")
            with self.assertRaises(RuntimeError):
                write_once(path, b"[]")

    def test_api_budget_is_shared_across_run_ledgers(self):
        class Response:
            status_code = 200
            content = b"{}"

            def raise_for_status(self):
                return None

            def json(self):
                return {}

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            global_ledger = root / "session.jsonl"
            with patch("src.v3.api_key", return_value="secret"), patch("src.v3.requests.get", return_value=Response()):
                first = ApiSession(global_ledger, root / "run-a.jsonl", "same-session", 1)
                first.get("/one", root / "one.json")
                second = ApiSession(global_ledger, root / "run-b.jsonl", "same-session", 1)
                with self.assertRaises(BudgetExhausted):
                    second.get("/two", root / "two.json")
            self.assertNotIn("secret", global_ledger.read_text())

    def test_api_session_waits_from_last_global_request(self):
        class Response:
            status_code = 200
            content = b"{}"

            def raise_for_status(self):
                return None

            def json(self):
                return {}

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            global_ledger = root / "session.jsonl"
            global_ledger.write_text(json.dumps({"session_id": "earlier", "cache_hit": False,
                                     "requested_at": datetime.now(timezone.utc).isoformat(timespec="microseconds")}) + "\n")
            with patch("src.v3.api_key", return_value="secret"), \
                    patch("src.v3.requests.get", return_value=Response()), \
                    patch("src.v3.time.sleep") as sleeper:
                ApiSession(global_ledger, root / "run.jsonl", "new-session", 1).get("/one", root / "one.json")
            self.assertGreaterEqual(sleeper.call_args.args[0], 6.9)


class V3OfflinePipelineTest(unittest.TestCase):
    def test_evaluate_publishes_only_pseudonymous_intermediate_result(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bronze_root, silver_root = root / "data/bronze", root / "data/silver"
            gold_root, manifests = root / "data/gold", root / "data/manifests"
            patches = [patch("src.v3.BRONZE", bronze_root), patch("src.common.BRONZE", bronze_root),
                       patch("src.v3.SILVER", silver_root), patch("src.v3.GOLD", gold_root),
                       patch("src.v3.MANIFESTS", manifests), patch("src.medallion.ROOT", root)]
            for active in patches:
                active.start()
            try:
                bronze, silver, _ = run_paths("synthetic")
                leaders = [{"type": "player", "id": f"account-{rank}",
                            "attributes": {"rank": rank, "name": f"name-{rank}"}}
                           for rank in range(1, 101)]
                atomic_write_json(bronze / "api" / "seasons.json", {"data": []})
                atomic_write_json(bronze / "api" / "leaderboard.json", {"included": leaders})
                payloads, player_paths = [], []
                for batch in range(10):
                    rows = [{"id": f"account-{rank}", "relationships": {"matches": {"data": [
                        {"id": f"match-{rank}"}]}}} for rank in range(batch * 10 + 1, batch * 10 + 11)]
                    payload, path = {"data": rows}, bronze / "api" / "players" / f"{batch + 1:02d}.json"
                    atomic_write_json(path, payload)
                    payloads.append(payload)
                    player_paths.append(path)
                source_hashes = {"seasons": sha256_file(bronze / "api" / "seasons.json"),
                                 "leaderboard": sha256_file(bronze / "api" / "leaderboard.json"),
                                 "player_batches": [sha256_file(path) for path in player_paths]}
                cohort = make_cohort(leaders, payloads, "season", "2026-01-01T00:00:00+00:00",
                                     "2026-01-01T00:01:00+00:00", source_hashes)
                atomic_write_json(silver / "cohort.json", cohort)
                for rank in range(1, 101):
                    match_id = f"match-{rank}"
                    atomic_write_json(bronze / "api" / "matches" / f"{match_id}.json",
                                      {"data": {"id": match_id, "attributes": {
                                          "gameMode": "squad-fpp", "mapName": "Map"}}})
                    actors = [(f"name-{rank}", f"account-{rank}")] + [
                        (f"other-{rank}-{index}", f"other-account-{rank}-{index}") for index in range(10)]
                    events = [{"_T": "LogPlayerAttack", "attacker": {"name": name, "accountId": account}}
                              for name, account in actors for _ in range(30)]
                    events += [{"_T": "LogPlayerTakeDamage", "attacker": {"name": name,
                               "accountId": account}, "damage": 1} for name, account in actors for _ in range(3)]
                    write_once(bronze / "telemetry" / f"{match_id}.json", json.dumps(events).encode())
                result = evaluate_run("synthetic")
                self.assertEqual(result["experiment_status"], "INTERMEDIATE")
                self.assertEqual(result["primary"]["evaluated_players"], 60)
                self.assertEqual(result["secondary"]["evaluated"], 60)
                self.assertEqual(json.loads((manifests / "v3" / "synthetic.json").read_text())
                                 ["quality"]["status"], "PASS")
                silver_text = (silver / "observations.json").read_text()
                self.assertNotIn("name-1", silver_text)
                self.assertNotIn("account-1", silver_text)
            finally:
                for active in reversed(patches):
                    active.stop()


if __name__ == "__main__":
    unittest.main()
