"""Diagnóstico da Steam Web API. Nada é salvo nem exibido além do resultado."""
import json, urllib.request, urllib.parse, urllib.error
from getpass import getpass

q = {"key": getpass("Web API Key (oculta): ").strip(),
     "steamid": input("SteamID64: ").strip(),
     "steamidkey": getpass("Código de autenticação (oculto): ").strip(),
     "knowncode": input("Share code (CSGO-...): ").strip()}
url = "https://api.steampowered.com/ICSGOPlayers_730/GetNextMatchSharingCode/v1/?" + urllib.parse.urlencode(q)
try:
    with urllib.request.urlopen(url, timeout=15) as r:
        code = json.load(r).get("result", {}).get("nextcode")
        print(f"HTTP {r.status}. Próximo código: {code}")
        print("OK: credenciais aceitas." + (" Não há partida mais nova." if code == "n/a" else ""))
except urllib.error.HTTPError as e:
    hint = {403: "Confira a API Key e o código de autenticação.",
            412: "Share code não pertence a esta conta ou é inválido.",
            429: "Muitas requisições; espere e tente de novo."}.get(e.code, "Erro da Steam.")
    print(f"HTTP {e.code}. {hint}")
except urllib.error.URLError as e:
    print("Falha de rede:", e.reason)
