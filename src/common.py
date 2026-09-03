"""공통: .env 로더, API 클라이언트, Medallion 경로와 원자적 파일 I/O."""
import gzip
import hashlib
import json
import os
import pathlib
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
REPORTS = ROOT / "reports"
BRONZE = DATA / "bronze"
SILVER = DATA / "silver"
GOLD = DATA / "gold"
MANIFESTS = DATA / "manifests"
API = "https://api.pubg.com"


def api_key() -> str:
    env = ROOT / ".env"
    key = ""
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            if line.startswith("PUBG_API_KEY="):
                key = line.split("=", 1)[1].strip()
                break
    key = key or os.environ.get("PUBG_API_KEY", "").strip()
    if not key:
        raise SystemExit("PUBG_API_KEY 없음 — .env에 'PUBG_API_KEY=...' 한 줄 필요")
    return key


def atomic_write_bytes(path: pathlib.Path, body: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(body)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def atomic_write_json(path: pathlib.Path, value, *, indent=None) -> None:
    body = json.dumps(value, ensure_ascii=False, indent=indent).encode()
    atomic_write_bytes(path, body)


def sha256_file(path: pathlib.Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_once(path: pathlib.Path, body: bytes) -> None:
    """Bronze cache: 같은 byte는 재사용하고 다른 byte의 덮어쓰기는 거부한다."""
    if path.exists():
        if sha256_file(path) != hashlib.sha256(body).hexdigest():
            display = path.relative_to(ROOT) if path.is_relative_to(ROOT) else path
            raise RuntimeError(f"write-once 내용 불일치: {display}")
        return
    atomic_write_bytes(path, body)


def api_get(path: str, raw_path: pathlib.Path | None = None):
    import requests
    r = requests.get(API + path, headers={
        "Authorization": f"Bearer {api_key()}",
        "Accept": "application/vnd.api+json",
    }, timeout=30)
    r.raise_for_status()
    if raw_path is not None:
        write_once(raw_path, r.content)
    return r.json()


def telemetry_path(match_id: str, version: str | None = None, run_id: str | None = None) -> pathlib.Path:
    bases = []
    if version:
        base = BRONZE / version
        if run_id:
            base /= run_id
        bases.append(base / "telemetry")
    else:
        bases.extend((BRONZE / name / "telemetry" for name in ("v1", "v2")))
    for base in bases:
        for suffix in (".json.gz", ".json"):
            candidate = base / f"{match_id}{suffix}"
            if candidate.exists():
                return candidate
    legacy = DATA / f"{match_id}.telemetry.json"
    if legacy.exists():
        return legacy
    raise FileNotFoundError(f"telemetry 없음: {match_id}")


def load_events(match_id: str, version: str | None = None, run_id: str | None = None) -> list:
    path = telemetry_path(match_id, version, run_id)
    body = path.read_bytes()
    if body[:2] == b"\x1f\x8b":
        body = gzip.decompress(body)
    events = json.loads(body)
    if not isinstance(events, list):
        raise ValueError(f"telemetry 최상위가 배열이 아님: {path.relative_to(ROOT)}")
    return events
