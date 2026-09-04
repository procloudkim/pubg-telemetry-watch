"""동결 v3 Silver와 Gold를 in-memory SQLite로 교차검증한다."""
import argparse
import json
import sqlite3
from pathlib import Path

from .common import ROOT, atomic_write_bytes, sha256_file
from .v3 import validate_token


SQL_PATH = ROOT / "sql" / "v3_audit.sql"
LOAD_BOUNDARY = "-- @load-boundary"


def _load_json(path: Path, expected_type):
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, expected_type):
        raise ValueError(f"JSON 최상위 형식 오류: {path.name}")
    return value


def _artifact(manifest, dataset):
    matches = [row for row in manifest.get("artifacts", []) if row.get("dataset") == dataset]
    if len(matches) != 1:
        raise ValueError(f"manifest dataset은 정확히 1개여야 함: {dataset}={len(matches)}")
    return matches[0]


def _artifact_path(root: Path, artifact):
    relative = Path(artifact.get("path", ""))
    if relative.is_absolute() or not relative.parts or ".." in relative.parts:
        raise ValueError("manifest artifact 상대 경로 오류")
    path = root / relative
    if not path.is_file() or sha256_file(path) != artifact.get("sha256"):
        raise RuntimeError(f"소비 artifact checksum 불일치: {relative.as_posix()}")
    return path


def _schema_parts(sql_path: Path):
    sql = sql_path.read_text(encoding="utf-8")
    if sql.count(LOAD_BOUNDARY) != 1:
        raise ValueError("SQL load boundary는 정확히 1개여야 함")
    return sql.split(LOAD_BOUNDARY, 1)


def _insert_rows(connection, run_id, manifest, observations, source_hashes):
    connection.execute(
        "INSERT INTO run_meta VALUES (?, ?, ?, ?, ?, ?)",
        (run_id, manifest["protocol_version"], source_hashes["manifest"],
         source_hashes["observations"], source_hashes["validation"], "PASS"),
    )
    columns = (
        "run_id", "observation_id", "match_id", "player_key", "rank", "rank_decile",
        "split", "recent_index", "season_id", "mode", "map_name", "attacks",
        "damage_events", "ratio", "review_candidate", "minimum_signal_pool", "status",
        "eligible_players", "match_mean", "match_sd", "local_z", "skip_reason",
    )
    placeholders = ",".join("?" for _ in columns)
    connection.executemany(
        f"INSERT INTO stg_r2_observation ({','.join(columns)}) VALUES ({placeholders})",
        [
            (run_id, row["observation_id"], row["match_id"], row["player_key"], row["rank"],
             row["rank_decile"], row["split"], row["recent_index"], row["season_id"],
             row["mode"], row["map"], row["attacks"], row["damage_events"], row["ratio"],
             int(row["review_candidate"]), row["minimum_signal_pool"], row["status"],
             row["eligible_players"], row["match_mean"], row["match_sd"], row["local_z"],
             row["skip_reason"])
            for row in observations
        ],
    )
    artifacts = manifest.get("artifacts")
    if not isinstance(artifacts, list) or not artifacts:
        raise ValueError("manifest artifacts 형식 오류")
    connection.executemany(
        "INSERT INTO artifact VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        [(run_id, row["path"], row["layer"], row["dataset"], row["media_type"],
          row["bytes"], row["records"], row["sha256"]) for row in artifacts],
    )
    lineage = []
    for row in artifacts:
        sources = row.get("derived_from")
        if not isinstance(sources, list):
            raise ValueError("manifest derived_from 형식 오류")
        lineage.extend((run_id, row["path"], source) for source in sources)
    connection.executemany("INSERT INTO lineage_edge VALUES (?, ?, ?)", lineage)


def _row(connection, view):
    row = connection.execute(f"SELECT * FROM {view}").fetchone()
    if row is None:
        raise RuntimeError(f"SQL 결과 없음: {view}")
    return dict(row)


def _group_rows(connection, view, key):
    return {str(row[key]): dict(row) for row in connection.execute(f"SELECT * FROM {view} ORDER BY {key}")}


def _cross_check(summary, validation, manifest):
    funnel = summary["funnel"]
    denominators = validation.get("denominators") or {}
    primary = summary["primary"]
    gold_primary = validation.get("primary") or {}
    gold_secondary = validation.get("secondary") or {}
    checks = {
        "accepted_observations": funnel["accepted_observations"] == denominators.get("accepted_observations"),
        "evaluated": funnel["evaluated"] == denominators.get("evaluated") == gold_secondary.get("evaluated"),
        "target_below_min_attacks": funnel["target_below_min_attacks"] == denominators.get("target_below_min_attacks"),
        "match_pool_below_8": funnel["match_pool_below_8"] == denominators.get("match_pool_below_8"),
        "match_pool_below_signal_capable": (
            funnel["match_pool_below_signal_capable"]
            == denominators.get("match_pool_below_signal_capable")
        ),
        "secondary_review_candidates": funnel["review_candidates"] == gold_secondary.get("review_candidates"),
        "primary_evaluated_players": primary["evaluated_players"] == gold_primary.get("evaluated_players"),
        "primary_review_candidates": primary["review_candidates"] == gold_primary.get("review_candidates"),
        "managed_artifacts": summary["lineage"]["managed_artifacts"] == len(manifest["artifacts"]),
        "lineage_edges": summary["lineage"]["lineage_edges"] == sum(
            len(row.get("derived_from", ())) for row in manifest["artifacts"]
        ),
        "lineage_acyclic": summary["lineage"]["cyclic"] == 0,
    }
    sql_maps = {key: (row["evaluated"], row["review_candidates"])
                for key, row in summary["maps"].items()}
    gold_maps = {key: (row["evaluated"], row["review_candidates"])
                 for key, row in (validation.get("by_map") or {}).items()}
    checks["map_groups"] = sql_maps == gold_maps
    sql_deciles = {key: (row["evaluated"], row["review_candidates"])
                   for key, row in summary["deciles"].items() if row["evaluated"]}
    gold_deciles = {key: (row["evaluated"], row["review_candidates"])
                    for key, row in (validation.get("by_rank_decile") or {}).items()}
    checks["rank_decile_groups"] = sql_deciles == gold_deciles
    failed = [name for name, passed in checks.items() if not passed]
    if failed:
        raise RuntimeError(f"SQL과 Gold 교차검증 실패: {', '.join(failed)}")
    return [{"id": name, "status": "PASS"} for name in checks]


def _render(summary):
    funnel = summary["funnel"]
    primary = summary["primary"]
    lineage = summary["lineage"]
    maps = "\n".join(
        f"| {name} | {row['evaluated']} | {row['review_candidates']} |"
        for name, row in summary["maps"].items()
    )
    deciles = "\n".join(
        f"| {name} | {row['accepted_observations']} | {row['evaluated']} | {row['review_candidates']} |"
        for name, row in summary["deciles"].items()
    )
    checks = "\n".join(f"| `{row['id']}` | {row['status']} |" for row in summary["checks"])
    return f"""# SQL audit

> 결론: `PASS`. 동결 v3 Silver를 in-memory SQLite로 변환한 집계가 기존 Gold와 일치한다.

## 실행 범위

| 항목 | 값 |
|---|---:|
| run | `{summary['run_id']}` |
| protocol | `{summary['protocol_version']}` |
| API 호출 | 0 |
| SQLite 저장 방식 | `:memory:` |
| 원시 이벤트 재적재 | 0 |

## 관계형 모델

| 객체 | row |
|---|---:|
| player dimension | {summary['schema']['players']} |
| match dimension | {summary['schema']['matches']} |
| R2 observation fact | {summary['schema']['observations']} |
| manifest artifact | {lineage['managed_artifacts']} |
| lineage edge | {lineage['lineage_edges']} |

## 분모와 1차 표본

| 지표 | 값 |
|---|---:|
| accepted observations | {funnel['accepted_observations']} |
| evaluated | {funnel['evaluated']} |
| target attacks 미달 | {funnel['target_below_min_attacks']} |
| pool 8명 미달 | {funnel['match_pool_below_8']} |
| 신호 계산 가능 pool 미달 | {funnel['match_pool_below_signal_capable']} |
| 전체 REVIEW 후보 | {funnel['review_candidates']} |
| 첫 evaluated player | {primary['evaluated_players']} |
| 1차 REVIEW 후보 | {primary['review_candidates']} |

## map별 평가 결과

| map | evaluated | REVIEW 후보 |
|---|---:|---:|
{maps}

## rank decile 커버리지

| rank decile | accepted | evaluated | REVIEW 후보 |
|---:|---:|---:|---:|
{deciles}

## Lineage 재귀 질의

| 지표 | 값 |
|---|---:|
| Gold에서 도달 가능한 source | {lineage['reachable_sources']} |
| 최대 경로 깊이 | {lineage['maximum_depth']} |
| cycle | {lineage['cyclic']} |

## Gold 교차검증

| check | status |
|---|---:|
{checks}

## 재현 checksum

| 입력 | SHA-256 |
|---|---|
| manifest | `{summary['source_sha256']['manifest']}` |
| observations | `{summary['source_sha256']['observations']}` |
| validation | `{summary['source_sha256']['validation']}` |

- SQL: `sql/v3_audit.sql`
- 실행: `python -m src.sql_audit --run-id {summary['run_id']}`
- 경계: SQL은 완료된 protocol을 재검산하며 탐지 성능이나 모집단 일반화를 추가로 입증하지 않는다.
"""


def audit_run(run_id, *, root=ROOT, sql_path=SQL_PATH, report_path=None):
    validate_token(run_id, "--run-id")
    manifest_path = root / "data" / "manifests" / "v3" / f"{run_id}.json"
    manifest = _load_json(manifest_path, dict)
    if (manifest.get("dataset_version") != "v3" or manifest.get("run_id") != run_id
            or (manifest.get("quality") or {}).get("status") != "PASS"
            or not isinstance(manifest.get("protocol_version"), str)):
        raise RuntimeError("v3 manifest identity 또는 DQ 상태 오류")
    observation_artifact = _artifact(manifest, "r2_observations")
    validation_artifact = _artifact(manifest, "holdout_validation")
    observation_path = _artifact_path(root, observation_artifact)
    validation_path = _artifact_path(root, validation_artifact)
    observations = _load_json(observation_path, list)
    validation = _load_json(validation_path, dict)
    if validation.get("run_id") != run_id or validation.get("protocol_version") != manifest["protocol_version"]:
        raise RuntimeError("Gold validation identity 불일치")
    if any(not isinstance(row, dict) or "player_key" not in row or "player" in row or "name" in row
           for row in observations):
        raise RuntimeError("Silver observation 비식별 schema 오류")
    source_hashes = {"manifest": sha256_file(manifest_path),
                     "observations": observation_artifact["sha256"],
                     "validation": validation_artifact["sha256"]}
    schema, transform = _schema_parts(sql_path)
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    try:
        connection.executescript(schema)
        with connection:
            _insert_rows(connection, run_id, manifest, observations, source_hashes)
        connection.executescript(transform)
        summary = {
            "run_id": run_id,
            "protocol_version": manifest["protocol_version"],
            "source_sha256": source_hashes,
            "schema": {
                "players": connection.execute("SELECT COUNT(*) FROM dim_player").fetchone()[0],
                "matches": connection.execute("SELECT COUNT(*) FROM dim_match").fetchone()[0],
                "observations": connection.execute("SELECT COUNT(*) FROM fact_r2_observation").fetchone()[0],
            },
            "funnel": _row(connection, "v_observation_funnel"),
            "primary": _row(connection, "v_primary_first_evaluated"),
            "deciles": _group_rows(connection, "v_decile_coverage", "rank_decile"),
            "maps": _group_rows(connection, "v_map_coverage", "map_name"),
            "lineage": _row(connection, "v_lineage_reachability"),
        }
        summary["checks"] = _cross_check(summary, validation, manifest)
    finally:
        connection.close()
    target = report_path or root / "reports" / "sql-audit.md"
    atomic_write_bytes(target, _render(summary).encode("utf-8"))
    return summary


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-id", required=True)
    args = parser.parse_args()
    summary = audit_run(args.run_id)
    funnel = summary["funnel"]
    print(f"SQL audit: PASS observations={funnel['accepted_observations']} "
          f"evaluated={funnel['evaluated']} primary={summary['primary']['evaluated_players']} "
          f"candidates={funnel['review_candidates']}")


if __name__ == "__main__":
    main()
