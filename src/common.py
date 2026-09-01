"""공통: .env 로더, API 클라이언트, 경로."""
import json
import os
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
REPORTS = ROOT / "reports"
API = "https://api.pubg.com"


def api_key() -> str:
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text().splitlines():
            if line.startswith("PUBG_API_KEY="):
                return line.split("=", 1)[1].strip()
    key = os.environ.get("PUBG_API_KEY", "")
    if not key:
        raise SystemExit("PUBG_API_KEY 없음 — .env에 'PUBG_API_KEY=...' 한 줄 필요")
    return key


def api_get(path: str):
    import requests
    r = requests.get(API + path, headers={
        "Authorization": f"Bearer {api_key()}",
        "Accept": "application/vnd.api+json",
    }, timeout=30)
    r.raise_for_status()
    return r.json()


def load_events(match_id: str) -> list:
    return json.loads((DATA / f"{match_id}.telemetry.json").read_text())
