"""Integração isolada com a Steam Web API e decodificação local de share codes.

LIMITAÇÃO CONHECIDA E DOCUMENTADA:
- O endpoint oficial `ICSGOPlayers_730/GetNextMatchSharingCode/v1` retorna APENAS o
  próximo código de compartilhamento (`CSGO-xxxxx-xxxxx-xxxxx-xxxxx-xxxxx`).
- Ele NÃO retorna estatísticas completas nem a URL direta do arquivo `.dem.bz2`.
- Para baixar automaticamente a demo diretamente da Valve, é necessário consultar o
  Game Coordinator (GC) via ferramentas não oficiais (ex.: cs2-demo-fetcher / steam-user),
  o que exige autenticação completa da conta Steam. Por segurança e simplicidade, este
  módulo nunca solicita sua senha da Steam.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from config import STEAM_API_TIMEOUT_S

SHARECODE_ALPHABET = "ABCDEFGHJKLMNOPQRSTUVWXYZabcdefhijkmnopqrstuvwxyz23456789"
SHARECODE_REGEX = re.compile(r"^CSGO(?:-[A-Za-z0-9]{5}){5}$")


class SteamIntegrationError(Exception):
    """Erro estruturado para falhas da Steam Web API."""

    def __init__(self, message: str, status_code: int | None = None, hint: str = ""):
        super().__init__(message)
        self.status_code = status_code
        self.hint = hint


def decode_share_code(code: str) -> dict[str, Any]:
    """Decodifica localmente um CS2 Share Code em matchid, outcomeid e token."""
    cleaned = code.strip()
    if not SHARECODE_REGEX.match(cleaned):
        raise ValueError("Share code inválido. Formato esperado: CSGO-xxxxx-xxxxx-xxxxx-xxxxx-xxxxx")

    raw = cleaned.removeprefix("CSGO-").replace("-", "")
    value = 0
    base = len(SHARECODE_ALPHABET)
    for char in reversed(raw):
        idx = SHARECODE_ALPHABET.find(char)
        if idx < 0:
            raise ValueError(f"Caractere inválido no share code: {char!r}")
        value = value * base + idx

    data = value.to_bytes(18, byteorder="big")
    match_id = int.from_bytes(data[0:8], byteorder="little")
    outcome_id = int.from_bytes(data[8:16], byteorder="little")
    token = int.from_bytes(data[16:18], byteorder="little")

    return {
        "share_code": cleaned,
        "match_id": str(match_id),
        "outcome_id": str(outcome_id),
        "token": token,
        "demo_download_supported": False,
        "note": (
            "A Steam Web API não fornece a URL direta do arquivo .dem.bz2. "
            "Para analisar esta partida, baixe o replay pelo CS2 (Assistir -> Suas Partidas) "
            "e importe o arquivo na aba 'Replays Locais' ou via upload."
        ),
    }


def _map_steam_http_error(code: int) -> tuple[str, str]:
    hints = {
        403: ("Acesso negado pela Steam (HTTP 403).", "Confira a Web API Key e o Game Authentication Code."),
        412: ("Share code recusado (HTTP 412).", "Verifique se o share code pertence a esta conta Steam e está válido."),
        429: ("Limite de requisições atingido (HTTP 429).", "Aguarde alguns segundos antes de sincronizar novamente."),
        202: ("Sem partidas mais recentes disponíveis (HTTP 202).", "Aguarde ou jogue uma nova partida."),
    }
    return hints.get(code, (f"Erro da Steam (HTTP {code}).", "Tente novamente mais tarde."))


def fetch_next_share_code(
    *,
    api_key: str,
    steam_id64: str,
    auth_code: str,
    known_code: str,
    timeout_s: float = STEAM_API_TIMEOUT_S,
) -> dict[str, Any]:
    """Consulta `ICSGOPlayers_730/GetNextMatchSharingCode/v1`."""
    if not api_key or not steam_id64 or not auth_code or not known_code:
        raise SteamIntegrationError(
            "Credenciais Steam incompletas.",
            hint="Preencha SteamID64, Steam Web API Key, Game Auth Code e o share code conhecido.",
        )

    query = urllib.parse.urlencode(
        {
            "key": api_key.strip(),
            "steamid": steam_id64.strip(),
            "steamidkey": auth_code.strip(),
            "knowncode": known_code.strip(),
        }
    )
    url = f"https://api.steampowered.com/ICSGOPlayers_730/GetNextMatchSharingCode/v1/?{query}"

    try:
        with urllib.request.urlopen(url, timeout=timeout_s) as resp:
            status = getattr(resp, "status", 200)
            if status == 202:
                return {"next_code": "n/a", "has_more": False, "status": 202}
            payload = json.load(resp)
            next_code = payload.get("result", {}).get("nextcode", "n/a")
            return {
                "next_code": next_code,
                "has_more": bool(next_code and next_code != "n/a"),
                "status": status,
            }
    except urllib.error.HTTPError as e:
        msg, hint = _map_steam_http_error(e.code)
        raise SteamIntegrationError(msg, status_code=e.code, hint=hint) from e
    except urllib.error.URLError as e:
        raise SteamIntegrationError(
            f"Falha de rede ao consultar a Steam: {e.reason}",
            hint="Verifique sua conexão com a internet.",
        ) from e
    except TimeoutError as e:
        raise SteamIntegrationError(
            "Tempo esgotado ao consultar a Steam.",
            hint="A API da Steam demorou para responder. Tente novamente.",
        ) from e


def sync_match_codes(
    *,
    api_key: str,
    steam_id64: str,
    auth_code: str,
    known_code: str,
    max_matches: int = 10,
) -> dict[str, Any]:
    """Itera sequencialmente buscando share codes mais recentes (máx. seguro por chamada)."""
    codes: list[dict[str, Any]] = []
    current = known_code.strip()
    max_matches = max(1, min(25, max_matches))

    for _ in range(max_matches):
        res = fetch_next_share_code(
            api_key=api_key,
            steam_id64=steam_id64,
            auth_code=auth_code,
            known_code=current,
        )
        nxt = res["next_code"]
        if not nxt or nxt == "n/a":
            break
        try:
            decoded = decode_share_code(nxt)
        except ValueError:
            decoded = {"share_code": nxt, "match_id": None, "outcome_id": None, "token": None}
        codes.append(decoded)
        current = nxt

    return {
        "count": len(codes),
        "last_code": current,
        "matches": codes,
        "note": (
            "Share codes sincronizados com sucesso via Steam Web API. "
            "Para baixar automaticamente os arquivos .dem.bz2 seria necessário o Game Coordinator (não oficial)."
        ),
    }


def fetch_player_avatars(
    api_key: str,
    steam_ids: list[str],
    timeout_s: float = 8.0,
) -> dict[str, str]:
    """Busca avatares dos jogadores na Steam Web API (opcional; falha silenciosamente)."""
    if not api_key or not steam_ids:
        return {}
    clean_ids = [sid for sid in steam_ids if sid and sid.isdigit() and len(sid) >= 16]
    if not clean_ids:
        return {}

    query = urllib.parse.urlencode(
        {"key": api_key.strip(), "steamids": ",".join(clean_ids[:100])}
    )
    url = f"https://api.steampowered.com/ISteamUser/GetPlayerSummaries/v2/?{query}"
    try:
        with urllib.request.urlopen(url, timeout=timeout_s) as resp:
            data = json.load(resp)
        players = data.get("response", {}).get("players", [])
        return {
            str(p["steamid"]): p["avatarmedium"]
            for p in players
            if p.get("steamid") and p.get("avatarmedium")
        }
    except Exception:
        return {}
