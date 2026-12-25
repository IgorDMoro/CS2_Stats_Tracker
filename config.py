"""Configurações centrais do CS2 Stats Tracker."""

from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent


def _load_dotenv(path: Path) -> None:
    """Leitor simples de .env sem depender de pacotes externos."""
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


_load_dotenv(BASE_DIR / ".env")

DB_PATH = Path(os.environ.get("CS2_STATS_DB", str(BASE_DIR / "cs2stats.db")))
MAX_UPLOAD_BYTES = int(os.environ.get("MAX_UPLOAD_BYTES", 1_500_000_000))  # 1.5 GB
MAX_EXTRACTED_BYTES = int(os.environ.get("MAX_EXTRACTED_BYTES", 2_000_000_000))  # 2.0 GB
DEFAULT_TRADE_WINDOW_S = float(os.environ.get("TRADE_WINDOW_S", 5.0))
DEFAULT_CACHE_TTL_HOURS = int(os.environ.get("CACHE_TTL_HOURS", 24))
STEAM_API_TIMEOUT_S = float(os.environ.get("STEAM_API_TIMEOUT_S", 15.0))

DEFAULT_REPLAYS_CANDIDATES = [
    os.environ.get("CS2_REPLAYS_DIR", ""),
    r"C:\Program Files (x86)\Steam\steamapps\common\Counter-Strike Global Offensive\game\csgo\replays",
    r"D:\SteamLibrary\steamapps\common\Counter-Strike Global Offensive\game\csgo\replays",
    r"E:\SteamLibrary\steamapps\common\Counter-Strike Global Offensive\game\csgo\replays",
]


def detect_default_replays_dir() -> str:
    """Retorna a primeira pasta de replays existente no Windows ou o caminho padrão."""
    for candidate in DEFAULT_REPLAYS_CANDIDATES:
        if candidate and Path(candidate).is_dir():
            return candidate
    return DEFAULT_REPLAYS_CANDIDATES[1]
