"""Servidor FastAPI local para o CS2 Stats Tracker."""

from __future__ import annotations

import csv
import io
import logging
import os
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from config import BASE_DIR, DB_PATH, MAX_UPLOAD_BYTES
from db import (
    clear_cache,
    clear_secrets,
    get_cached_match,
    get_public_settings,
    get_raw_settings,
    init_db,
    set_cached_match,
    update_settings,
)
from alerts import router as alerts_router
from coach import router as coach_router
from goals import router as goals_router
from parser import analyze, sha256_file
from patterns import router as patterns_router
from review import router as review_router
from history import library, list_matches, load_match, save_match, set_date
from replay import replay_path, router as replay_router
from steam_integration import (
    SteamIntegrationError,
    decode_share_code,
    fetch_next_share_code,
    fetch_player_avatars,
    sync_match_codes,
)

STATIC_DIR = BASE_DIR / "static"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("cs2stats")

app = FastAPI(title="CS2 Stats Tracker", version="1.0.0")
init_db()

app.include_router(replay_router)
app.include_router(patterns_router)
app.include_router(alerts_router)
app.include_router(review_router)
app.include_router(goals_router)
app.include_router(coach_router)

if STATIC_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


class SettingsPayload(BaseModel):
    steam_id64: str | None = None
    steam_api_key: str | None = None
    steam_auth_code: str | None = None
    known_share_code: str | None = None
    replays_dir: str | None = None
    trade_window_s: float | None = Field(default=None, ge=1.0, le=15.0)
    cache_enabled: bool | None = None
    clear_steam_secrets: bool = False


class ReplayAnalyzePayload(BaseModel):
    filename: str
    trade: float | None = Field(default=None, ge=1.0, le=15.0)
    use_cache: bool = True


class ReplayBatchPayload(BaseModel):
    filenames: list[str] = Field(default_factory=list, max_length=50)
    trade: float | None = Field(default=None, ge=1.0, le=15.0)
    use_cache: bool = True


class ShareCodePayload(BaseModel):
    share_code: str


class SteamSyncPayload(BaseModel):
    max_matches: int = Field(default=10, ge=1, le=25)
    known_share_code: str | None = None


def _attach_avatars(payload: dict[str, Any]) -> dict[str, Any]:
    raw = get_raw_settings()
    api_key = raw.get("steam_api_key", "")
    if not api_key:
        return payload
    steam_ids = [p.get("steamid", "") for p in payload.get("players", [])]
    avatars = fetch_player_avatars(api_key, steam_ids)
    if avatars:
        for p in payload.get("players", []):
            sid = p.get("steamid", "")
            if sid in avatars:
                p["avatar"] = avatars[sid]
    return payload


def _analyze_with_cache(
    file_path: Path,
    *,
    source_name: str,
    trade_s: float,
    use_cache: bool = True,
    played_at: float | None = None,
) -> dict[str, Any]:
    raw = get_raw_settings()
    cache_enabled = bool(raw.get("cache_enabled", True)) and use_cache
    digest = sha256_file(file_path)
    rpath = replay_path(digest)
    cache_key = f"{digest}:trade={trade_s:.2f}:v4" if cache_enabled else None

    if cache_enabled and cache_key:
        cached = get_cached_match(cache_key)
        if cached is not None and rpath.is_file():
            cached["from_cache"] = True
            cached["replay_id"] = digest
            _save_history(cached, digest, source_name, played_at)
            return _attach_avatars(cached)

    result = analyze(
        file_path,
        trade_s=trade_s,
        source_name=source_name,
        replay_file=rpath,
    )
    result["from_cache"] = False
    result["replay_id"] = digest
    result["data_quality"] = {
        "has_players": bool(result.get("players")),
        "has_rounds": bool(result.get("rounds")),
        "has_map": bool(result.get("map")),
        "has_score": bool(result.get("score")),
        "replay_saved": rpath.is_file(),
    }
    logger.info("Demo analisada: source=%s map=%s replay_id=%s", source_name, result.get("map"), digest[:12])
    _save_history(result, digest, source_name, played_at)
    if cache_enabled and cache_key:
        set_cached_match(cache_key, result, filename=source_name)
    return _attach_avatars(result)


def _save_history(result, digest, source_name, played_at) -> None:
    try:
        save_match(result, digest, source_name, played_at)
    except Exception as e:  # o histórico não pode impedir a análise
        print(f"Não foi possível salvar no histórico: {e}")


@app.get("/api/history")
def api_history():
    """Partidas salvas do jogador definido em Configurações."""
    steamid = str(get_raw_settings().get("steam_id64") or "").strip()
    return {"steamid": steamid, "matches": list_matches(steamid) if steamid else []}


@app.get("/api/matches")
def api_matches():
    return library(str(get_raw_settings().get("steam_id64") or "").strip())


@app.get("/api/matches/{match_id}")
def api_match(match_id: str):
    result = load_match(match_id)
    if result is None:
        raise HTTPException(404, "Reimporte esta demo para poder reabri-la.")
    return _attach_avatars(result)


class HistoryDatePayload(BaseModel):
    played_at: float


@app.put("/api/history/{match_id}")
def api_history_date(match_id: str, payload: HistoryDatePayload):
    if not set_date(match_id, payload.played_at):
        raise HTTPException(404, "Partida não encontrada no histórico.")
    return {"ok": True}


@app.get("/")
def home():
    return FileResponse(str(STATIC_DIR / "index.html"))


@app.get("/api/health")
def health():
    return {"status": "ok", "version": app.version}


@app.get("/api/settings")
def api_get_settings():
    return get_public_settings()


@app.put("/api/settings")
def api_update_settings(payload: SettingsPayload):
    if payload.clear_steam_secrets:
        clear_secrets()
    updates = payload.model_dump(exclude_none=True, exclude={"clear_steam_secrets"})
    return update_settings(updates)


@app.post("/api/cache/clear")
def api_clear_cache():
    removed = clear_cache()
    return {"removed": removed, "cache_entries": 0}


@app.post("/api/demo")
@app.post("/api/demo/upload")
def api_upload_demo(
    file: UploadFile,
    trade: float | None = Query(default=None, ge=1.0, le=15.0),
    use_cache: bool = Query(default=True),
    modified: float | None = Query(default=None, gt=0),
):
    filename = file.filename or "match.dem"
    lower = filename.lower()
    if not (lower.endswith(".dem") or lower.endswith(".bz2")):
        raise HTTPException(400, "Formato não suportado. Envie um arquivo .dem ou .dem.bz2.")

    raw_settings = get_raw_settings()
    trade_s = float(trade if trade is not None else raw_settings.get("trade_window_s", 5.0))
    suffix = ".dem.bz2" if lower.endswith(".bz2") else ".dem"

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / f"upload{suffix}"
        size = 0
        with open(path, "wb") as f:
            while chunk := file.file.read(1 << 20):
                size += len(chunk)
                if size > MAX_UPLOAD_BYTES:
                    raise HTTPException(413, "Demo grande demais para o limite configurado.")
                f.write(chunk)
        if size == 0:
            raise HTTPException(400, "O arquivo enviado está vazio.")
        try:
            return _analyze_with_cache(
                path,
                source_name=filename,
                trade_s=trade_s,
                use_cache=use_cache,
                played_at=modified,
            )
        except ValueError as e:
            raise HTTPException(422, str(e)) from e
        except Exception as e:
            raise HTTPException(422, f"Não foi possível ler a demo: {e}") from e


@app.get("/api/replays")
def api_list_replays():
    raw = get_raw_settings()
    replays_dir = Path(raw.get("replays_dir", ""))
    if not replays_dir.is_dir():
        return {
            "directory": str(replays_dir),
            "exists": False,
            "files": [],
            "message": "Pasta de replays não encontrada. Ajuste o caminho em Configurações.",
        }

    files = []
    for entry in replays_dir.iterdir():
        if not entry.is_file():
            continue
        low = entry.name.lower()
        if not (low.endswith(".dem") or low.endswith(".bz2")):
            continue
        stat = entry.stat()
        files.append(
            {
                "filename": entry.name,
                "size_mb": round(stat.st_size / (1024 * 1024), 1),
                "modified_at": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M"),
                "mtime": stat.st_mtime,
                "compressed": low.endswith(".bz2"),
            }
        )
    files.sort(key=lambda item: item["mtime"], reverse=True)
    return {"directory": str(replays_dir), "exists": True, "files": files}


@app.post("/api/replays/analyze")
def api_analyze_replay(payload: ReplayAnalyzePayload):
    raw = get_raw_settings()
    replays_dir = Path(raw.get("replays_dir", "")).resolve()
    if not replays_dir.is_dir():
        raise HTTPException(404, "Pasta de replays configurada não existe.")

    # Proteção contra path traversal
    target = (replays_dir / payload.filename).resolve()
    if target.parent != replays_dir or not target.is_file():
        raise HTTPException(400, "Arquivo de replay inválido ou fora da pasta configurada.")

    trade_s = float(payload.trade if payload.trade is not None else raw.get("trade_window_s", 5.0))
    try:
        return _analyze_with_cache(
            target,
            source_name=target.name,
            trade_s=trade_s,
            use_cache=payload.use_cache,
            played_at=target.stat().st_mtime,
        )
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    except Exception as e:
        raise HTTPException(422, f"Não foi possível processar o replay: {e}") from e


@app.post("/api/replays/analyze-batch")
def api_analyze_replay_batch(payload: ReplayBatchPayload):
    raw = get_raw_settings()
    replays_dir = Path(raw.get("replays_dir", "")).resolve()
    if not replays_dir.is_dir():
        raise HTTPException(404, "Pasta de replays configurada não existe.")
    trade_s = float(payload.trade if payload.trade is not None else raw.get("trade_window_s", 5.0))
    results = []
    for name in payload.filenames:
        target = (replays_dir / name).resolve()
        if target.parent != replays_dir or not target.is_file():
            results.append({"filename": name, "ok": False, "error": "Arquivo inválido ou fora da pasta configurada."})
            continue
        try:
            res = _analyze_with_cache(
                target,
                source_name=target.name,
                trade_s=trade_s,
                use_cache=payload.use_cache,
                played_at=target.stat().st_mtime,
            )
            results.append({"filename": name, "ok": True, "from_cache": bool(res.get("from_cache")), "map": res.get("map")})
        except Exception as e:
            results.append({"filename": name, "ok": False, "error": str(e)})
    return {"total": len(results), "succeeded": sum(1 for r in results if r["ok"]), "results": results}


@app.get("/api/export/json")
def api_export_json(steamid: str = Query(default="")):
    sid = (steamid or get_raw_settings().get("steam_id64") or "").strip()
    if not sid:
        raise HTTPException(400, "Informe seu SteamID64 em Configurações.")
    matches = list_matches(sid)
    return JSONResponse(
        content={"steamid": sid, "count": len(matches), "matches": matches},
        headers={"Content-Disposition": 'attachment; filename="cs2stats_history.json"'},
    )


@app.get("/api/export/csv")
def api_export_csv(steamid: str = Query(default="")):
    sid = (steamid or get_raw_settings().get("steam_id64") or "").strip()
    if not sid:
        raise HTTPException(400, "Informe seu SteamID64 em Configurações.")
    matches = list_matches(sid)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "match_id", "date", "map", "rounds", "kills", "deaths", "assists",
        "adr", "kd", "rating_est", "kast", "hs", "open_k", "open_d",
        "trade_k", "clutches", "swing_est", "source",
    ])
    for m in matches:
        s = ((m.get("stats") or {}).get("all") or {}).get("summary") or {}
        ts = m.get("played_at") or m.get("imported_at") or 0
        date_str = datetime.fromtimestamp(float(ts)).strftime("%Y-%m-%d %H:%M") if ts else ""
        writer.writerow([
            m.get("id", ""), date_str, m.get("map", ""), m.get("rounds", ""),
            s.get("kills", ""), s.get("deaths", ""), s.get("assists", ""),
            s.get("adr", ""), s.get("kd", ""), s.get("rating_est", ""),
            s.get("kast_pct", m.get("kast", "")),
            s.get("hs_pct", m.get("hs", "")),
            s.get("opening_kills", m.get("open_k", "")),
            s.get("opening_deaths", m.get("open_d", "")),
            s.get("trade_kills", m.get("trade_k", "")),
            s.get("clutches", m.get("clutches", "")),
            s.get("round_swing_est", m.get("swing_est", "")),
            m.get("source", ""),
        ])
    return Response(
        content=buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="cs2stats_history.csv"'},
    )


@app.get("/api/backup")
def api_backup_db():
    if not DB_PATH.is_file():
        raise HTTPException(404, "Banco de dados não encontrado.")
    return FileResponse(str(DB_PATH), filename="cs2stats_backup.db", media_type="application/octet-stream")


@app.post("/api/backup/restore")
def api_restore_db(file: UploadFile):
    """Restaura um backup SQLite validando o cabeçalho antes de substituir."""
    data = file.file.read()
    if len(data) < 100 or not data.startswith(b"SQLite format 3\x00"):
        raise HTTPException(400, "Arquivo inválido: não é um banco de dados SQLite válido.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "Backup excede o limite de tamanho permitido.")
    tmp_path = DB_PATH.with_suffix(".restore.tmp")
    tmp_path.write_bytes(data)
    tmp_path.replace(DB_PATH)
    init_db()
    return {"restored": True, "size_bytes": len(data)}


@app.get("/api/replays/scan")
def api_scan_replays():
    """Detecta demos na pasta configurada que ainda não estão no histórico."""
    raw = get_raw_settings()
    replays_dir = Path(raw.get("replays_dir", ""))
    if not replays_dir.is_dir():
        return {"exists": False, "directory": str(replays_dir), "new_files": [], "total_files": 0}
    sid = str(raw.get("steam_id64") or "").strip()
    known_sources = {str(m.get("source") or "") for m in (list_matches(sid) if sid else [])}
    all_files = []
    new_files = []
    for entry in replays_dir.iterdir():
        if not entry.is_file():
            continue
        low = entry.name.lower()
        if not (low.endswith(".dem") or low.endswith(".bz2")):
            continue
        all_files.append(entry.name)
        if entry.name not in known_sources:
            stat = entry.stat()
            new_files.append({
                "filename": entry.name,
                "size_mb": round(stat.st_size / (1024 * 1024), 1),
                "modified_at": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M"),
            })
    return {
        "exists": True,
        "directory": str(replays_dir),
        "total_files": len(all_files),
        "new_count": len(new_files),
        "new_files": new_files,
    }


@app.post("/api/steam/decode")
def api_steam_decode(payload: ShareCodePayload):
    try:
        return decode_share_code(payload.share_code)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@app.post("/api/steam/test")
def api_steam_test():
    raw = get_raw_settings()
    try:
        res = fetch_next_share_code(
            api_key=raw.get("steam_api_key", ""),
            steam_id64=raw.get("steam_id64", ""),
            auth_code=raw.get("steam_auth_code", ""),
            known_code=raw.get("known_share_code", ""),
        )
        return {
            "ok": True,
            **res,
            "message": (
                "Credenciais aceitas! Há uma partida mais recente disponível."
                if res["has_more"]
                else "Credenciais aceitas! Não há partida mais nova após o código informado."
            ),
        }
    except SteamIntegrationError as e:
        raise HTTPException(
            400 if e.status_code in (None, 403, 412) else e.status_code,
            {"message": str(e), "hint": e.hint},
        ) from e


@app.post("/api/steam/sync")
def api_steam_sync(payload: SteamSyncPayload):
    raw = get_raw_settings()
    known = (payload.known_share_code or raw.get("known_share_code", "")).strip()
    try:
        result = sync_match_codes(
            api_key=raw.get("steam_api_key", ""),
            steam_id64=raw.get("steam_id64", ""),
            auth_code=raw.get("steam_auth_code", ""),
            known_code=known,
            max_matches=payload.max_matches,
        )
        if result["last_code"] and result["count"] > 0:
            update_settings({"known_share_code": result["last_code"]})
        return result
    except SteamIntegrationError as e:
        raise HTTPException(
            400 if e.status_code in (None, 403, 412) else e.status_code,
            {"message": str(e), "hint": e.hint},
        ) from e
