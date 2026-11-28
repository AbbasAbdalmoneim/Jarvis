"""
VALORANT stats for the signed-in player, read through the Riot Client's local API
(the same way rank-checker tools do). Needs the Riot Client / VALORANT to be running.
Only reads your own data; nothing is changed.
"""
from __future__ import annotations

import base64
import json
import logging
import os
import re
import ssl
import time
import urllib.error
import urllib.request
from pathlib import Path

log = logging.getLogger("jarvis.valorant")

TIERS = {
    0: "Unranked", 1: "Unranked", 2: "Unranked",
    3: "Iron 1", 4: "Iron 2", 5: "Iron 3", 6: "Bronze 1", 7: "Bronze 2", 8: "Bronze 3",
    9: "Silver 1", 10: "Silver 2", 11: "Silver 3", 12: "Gold 1", 13: "Gold 2", 14: "Gold 3",
    15: "Platinum 1", 16: "Platinum 2", 17: "Platinum 3", 18: "Diamond 1", 19: "Diamond 2", 20: "Diamond 3",
    21: "Ascendant 1", 22: "Ascendant 2", 23: "Ascendant 3", 24: "Immortal 1", 25: "Immortal 2", 26: "Immortal 3",
    27: "Radiant",
}
MAP_CODES = {
    "ascent": "Ascent", "bonsai": "Split", "triad": "Haven", "duality": "Bind", "port": "Icebox", "foxtrot": "Breeze",
    "canyon": "Fracture", "pitt": "Pearl", "jam": "Lotus", "juliett": "Sunset", "infinity": "Abyss", "rook": "Corrode",
    "range": "The Range", "hurm_alley": "District", "hurm_yard": "Piazza", "hurm_bowl": "Kasbah",
    "hurm_helix": "Drift", "hurm_hightide": "Glitch",
}
QUEUES = {
    "competitive": "Competitive", "unrated": "Unrated", "swiftplay": "Swiftplay", "spikerush": "Spike Rush",
    "deathmatch": "Deathmatch", "ggteam": "Escalation", "hurm": "Team Deathmatch", "premier": "Premier",
    "newmap": "New Map", "onefa": "Replication", "snowball": "Snowball Fight", "": "Custom",
}
PLATFORM = base64.b64encode(json.dumps({
    "platformType": "PC", "platformOS": "Windows", "platformOSVersion": "10.0.19042.1.256.64bit", "platformChipset": "Unknown",
}).encode()).decode()
REGION_SHARD = {"na": "na", "latam": "na", "br": "na", "eu": "eu", "ap": "ap", "kr": "kr", "pbe": "pbe"}


class ValorantError(Exception):
    pass


def _local_appdata() -> Path:
    return Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))


def _get(url, headers=None, data=None, method=None, insecure=False, timeout=8):
    req = urllib.request.Request(url, headers=headers or {}, data=data, method=method)
    ctx = None
    if insecure:  # the Riot Client's local server uses a self-signed certificate on 127.0.0.1
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
    with urllib.request.urlopen(req, timeout=timeout, context=ctx) as r:
        return json.loads(r.read().decode("utf-8") or "null")


class Valorant:
    def __init__(self):
        self._session = None  # (expires, dict)
        self._agents = None
        self._maps = None

    # ------------------------------------------------------------- auth
    def _lockfile(self):
        p = _local_appdata() / "Riot Games" / "Riot Client" / "Config" / "lockfile"
        try:
            name, pid, port, password, proto = p.read_text().strip().split(":")
        except (OSError, ValueError):
            raise ValorantError("riot_client_not_running")
        return port, password

    def _local(self, path):
        port, pw = self._lockfile()
        auth = base64.b64encode(f"riot:{pw}".encode()).decode()
        try:
            return _get(f"https://127.0.0.1:{port}{path}", {"Authorization": f"Basic {auth}"}, insecure=True, timeout=4)
        except OSError:
            raise ValorantError("riot_client_not_running")

    def _log_info(self):
        p = _local_appdata() / "VALORANT" / "Saved" / "Logs" / "ShooterGame.log"
        region = shard = version = None
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
            m = re.search(r"https://glz-(.+?)-1\.(.+?)\.a\.pvp\.net", text)
            if m:
                region, shard = m.group(1), m.group(2)
            m = re.search(r"CI server version: (\S+)", text)
            if m:
                version = m.group(1)
                if "shipping" not in version:
                    parts = version.split("-")
                    parts.insert(2, "shipping")
                    version = "-".join(parts)
        except OSError:
            pass
        return region, shard, version

    def session(self):
        if self._session and self._session[0] > time.time():
            return self._session[1]
        ent = self._local("/entitlements/v1/token")
        if not ent or not ent.get("accessToken"):
            raise ValorantError("not_signed_in")
        region, shard, version = self._log_info()
        if not shard:
            try:
                rl = self._local("/riotclient/region-locale")
                shard = REGION_SHARD.get((rl or {}).get("region", "").lower())
            except ValorantError:
                pass
        if not shard:
            raise ValorantError("region_unknown_open_valorant_once")
        try:
            version = _get("https://valorant-api.com/v1/version")["data"]["riotClientVersion"]
        except Exception:
            pass
        s = {
            "puuid": ent["subject"], "shard": shard,
            "headers": {
                "Authorization": f"Bearer {ent['accessToken']}",
                "X-Riot-Entitlements-JWT": ent["token"],
                "X-Riot-ClientPlatform": PLATFORM,
                "X-Riot-ClientVersion": version or "",
                "Content-Type": "application/json",
            },
        }
        self._session = (time.time() + 600, s)
        return s

    def _pd(self, path, **kw):
        s = self.session()
        try:
            return _get(f"https://pd.{s['shard']}.a.pvp.net{path}", s["headers"], **kw)
        except urllib.error.HTTPError as e:
            if e.code in (400, 401, 403):
                self._session = None
            raise ValorantError(f"riot_api_error_{e.code}")

    # ------------------------------------------------------------ names
    def _agent_names(self):
        if self._agents is None:
            try:
                data = _get("https://valorant-api.com/v1/agents?isPlayableCharacter=true")["data"]
                self._agents = {a["uuid"].lower(): a["displayName"] for a in data}
            except Exception:
                self._agents = {}
        return self._agents

    def _map_name(self, map_id: str) -> str:
        if self._maps is None:
            try:
                data = _get("https://valorant-api.com/v1/maps")["data"]
                self._maps = {m["mapUrl"].lower(): m["displayName"] for m in data if m.get("mapUrl")}
            except Exception:
                self._maps = {}
        if not map_id:
            return "unknown"
        hit = self._maps.get(map_id.lower())
        if hit:
            return hit
        code = map_id.rstrip("/").split("/")[-1].lower()
        return MAP_CODES.get(code, code.title())

    def player_name(self):
        try:
            me = self._local("/chat/v1/session")
            if me.get("game_name"):
                return f"{me['game_name']}#{me.get('game_tag', '')}"
        except Exception:
            pass
        return None

    # ------------------------------------------------------------ stats
    def rank(self):
        s = self.session()
        data = self._pd(f"/mmr/v1/players/{s['puuid']}/competitiveupdates?startIndex=0&endIndex=10&queue=competitive")
        matches = (data or {}).get("Matches") or []
        out = {"player": self.player_name()}
        if not matches:
            out["rank"] = "Unranked"
            out["note"] = "no competitive games found"
            return out
        cur = matches[0]
        out["rank"] = TIERS.get(cur.get("TierAfterUpdate", 0), "Unknown")
        out["rr"] = cur.get("RankedRatingAfterUpdate")
        recent = [m.get("RankedRatingEarned", 0) for m in matches]
        out["last_games_rr_change"] = recent
        out["rr_change_total_recent"] = sum(recent)
        peak = max(m.get("TierAfterUpdate", 0) for m in matches)
        out["highest_recent_rank"] = TIERS.get(peak, "Unknown")
        return out

    def _match_summary(self, match_id):
        s = self.session()
        d = self._pd(f"/match-details/v1/matches/{match_id}", timeout=12)
        info = d.get("matchInfo", {})
        players = d.get("players", [])
        me = next((p for p in players if p.get("subject") == s["puuid"]), None)
        if not me:
            raise ValorantError("match_not_found")
        st = me.get("stats") or {}
        teams = {t.get("teamId"): t for t in d.get("teams") or []}
        my_team = teams.get(me.get("teamId"), {})
        other = next((t for tid, t in teams.items() if tid != me.get("teamId")), {})
        hs = body = legs = 0
        dmg = 0
        for rnd in d.get("roundResults") or []:
            for ps in rnd.get("playerStats") or []:
                if ps.get("subject") != s["puuid"]:
                    continue
                for hit in ps.get("damage") or []:
                    hs += hit.get("headshots", 0)
                    body += hit.get("bodyshots", 0)
                    legs += hit.get("legshots", 0)
                    dmg += hit.get("damage", 0)
        rounds = st.get("roundsPlayed") or 1
        ranked = sorted(players, key=lambda p: (p.get("stats") or {}).get("score", 0), reverse=True)
        place = next((i + 1 for i, p in enumerate(ranked) if p.get("subject") == s["puuid"]), None)
        qid = (info.get("queueID") or "").lower()
        result = "win" if my_team.get("won") else ("draw" if my_team.get("won") is False and other.get("won") is False else "loss")
        return {
            "map": self._map_name(info.get("mapId", "")),
            "mode": QUEUES.get(qid, qid or "Custom"),
            "result": result,
            "score": f"{my_team.get('roundsWon', '?')}-{other.get('roundsWon', '?')}",
            "agent": self._agent_names().get((me.get("characterId") or "").lower(), "unknown"),
            "kills": st.get("kills"), "deaths": st.get("deaths"), "assists": st.get("assists"),
            "kd": round(st.get("kills", 0) / max(1, st.get("deaths", 0)), 2),
            "acs": round(st.get("score", 0) / rounds),
            "adr": round(dmg / rounds),
            "headshot_percent": round(100 * hs / max(1, hs + body + legs)),
            "scoreboard_place": f"{place} of {len(players)}" if place else None,
            "minutes": round((info.get("gameLengthMillis") or 0) / 60000),
        }

    def recent_matches(self, count=1):
        s = self.session()
        count = max(1, min(int(count or 1), 5))
        hist = self._pd(f"/match-history/v1/history/{s['puuid']}?startIndex=0&endIndex={count}")
        ids = [h["MatchID"] for h in (hist or {}).get("History", [])][:count]
        if not ids:
            return {"matches": [], "note": "no recent matches"}
        out = []
        for mid in ids:
            try:
                out.append(self._match_summary(mid))
            except ValorantError as e:
                log.warning("match %s: %s", mid, e)
        res = {"player": self.player_name(), "matches": out}
        if len(out) > 1:
            res["wins"] = sum(1 for m in out if m["result"] == "win")
            res["avg_kd"] = round(sum(m["kd"] for m in out) / len(out), 2)
            res["avg_acs"] = round(sum(m["acs"] for m in out) / len(out))
        return res
