#!/usr/bin/env python3
"""Fanta NBA nightly: migliori e peggiori prestazioni della notte, valutate a 8 categorie.

Fonte dati: API pubbliche (non documentate) di ESPN, solo libreria standard Python.

Uso:
  python fanta_nightly.py run                 # notte appena passata (data USA/Eastern di ieri)
  python fanta_nightly.py run --date 2026-12-02
  python fanta_nightly.py backfill --from 2026-10-20 --to 2026-12-02   # popola lo storico stagionale

Variabili d'ambiente opzionali (lega ESPN privata):
  ESPN_LEAGUE_ID, ESPN_S2, ESPN_SWID   -> legge i roster: segna i tuoi giocatori e i free agent
  ESPN_TEAM_ID                         -> forza l'id della tua squadra (altrimenti dedotto da SWID)
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import shutil
import statistics
import sys
import time
import unicodedata
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
OUT_DIR = ROOT / "docs"
SEASON_LOG = DATA_DIR / "season_log.csv"
BASELINES_FILE = DATA_DIR / "baselines.json"
CONFIG_FILE = ROOT / "config.json"

ESPN_SCOREBOARD = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard?dates={d}"
ESPN_SUMMARY = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/summary?event={gid}"
ESPN_FANTASY_SEASON = "https://lm-api-reads.fantasy.espn.com/apis/v3/games/fba/seasons/{season}"
ESPN_FANTASY = ESPN_FANTASY_SEASON + "/segments/0/leagues/{league}?view=mRoster&view=mTeam"
ESPN_MATCHUPS = (ESPN_FANTASY_SEASON + "/segments/0/leagues/{league}"
                 "?view=mMatchupScore&view=mScoreboard&view=mSettings&view=mStatus")
# Calendario NBA nelle "giornate" (scoring period) di ESPN Fantasy: serve per sapere
# a quale settimana di matchup appartiene la notte.
ESPN_PRO_SCHEDULE = ESPN_FANTASY_SEASON + "?view=proTeamSchedules_wl"
# Free agent e waiver della lega, con posizione e infortuni (la lista "Giocatori" di ESPN).
ESPN_FREE_AGENTS = ESPN_FANTASY_SEASON + "/segments/0/leagues/{league}?view=kona_player_info"
CENTER_POSITION = 5                # defaultPositionId del centro (1 PG, 2 SG, 3 SF, 4 PF, 5 C)
# id delle statistiche ESPN Fantasy basket -> nostre categorie
ESPN_STAT_IDS = {"0": "pts", "6": "reb", "3": "ast", "2": "stl", "1": "blk", "17": "tpm",
                 "19": "fg", "20": "ft"}

ET = ZoneInfo("America/New_York")
USER_AGENT = "fanta-nba-nightly/1.0"

# Categorie della lega: 8-cat (niente palle perse).
COUNTING = ["pts", "reb", "ast", "stl", "blk", "tpm"]
PCT = {"fg": ("fgm", "fga"), "ft": ("ftm", "fta")}
CATEGORIES = COUNTING + list(PCT)
CAT_LABELS = {"pts": "PTS", "reb": "REB", "ast": "AST", "stl": "STL", "blk": "BLK",
              "tpm": "3PM", "fg": "FG%", "ft": "FT%"}

LOG_FIELDS = ["date", "game_id", "player_id", "name", "short", "team", "opp", "min",
              "pts", "reb", "ast", "stl", "blk", "tpm", "tpa", "fgm", "fga", "ftm", "fta", "to"]
INT_FIELDS = LOG_FIELDS[7:]

# Baseline di riserva (media e dev. std delle singole partite dei ~150 giocatori più utili,
# misurate sulla stagione 2026-27 fino al 2 dicembre). Si usano solo se lo storico è troppo corto.
DEFAULT_BASELINES = {
    "source": "default",
    "players": 0,
    "pool_size": 150,
    "mean": {"pts": 16.29, "reb": 5.58, "ast": 3.84, "stl": 1.08, "blk": 0.66, "tpm": 1.76,
             "fg": 0.0, "ft": 0.0},
    "sd": {"pts": 8.60, "reb": 3.53, "ast": 2.86, "stl": 1.13, "blk": 0.96, "tpm": 1.66,
           "fg": 1.76, "ft": 0.83},
    "pct": {"fg": 0.473, "ft": 0.801},
}


# ---------------------------------------------------------------- utilità

def http_json(url: str, cookies: dict | None = None, retries: int = 3,
              headers: dict | None = None) -> dict:
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json", **(headers or {})}
    if cookies:
        headers["Cookie"] = "; ".join(f"{k}={v}" for k, v in cookies.items())
    last_err: Exception | None = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.load(resp)
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as err:
            last_err = err
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"Richiesta fallita: {url}: {last_err}")


def norm_name(name: str) -> str:
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    for suffix in (" jr.", " jr", " sr.", " iii", " ii", " iv"):
        if s.endswith(suffix):
            s = s[: -len(suffix)]
    return "".join(ch for ch in s if ch.isalnum())


def to_int(value: str) -> int:
    try:
        return int(str(value).replace("+", ""))
    except ValueError:
        return 0


def split_made(value: str) -> tuple[int, int]:
    made, _, att = str(value).partition("-")
    return to_int(made), to_int(att)


def last_night_et() -> date:
    return (datetime.now(ET) - timedelta(days=1)).date()


def load_config() -> dict:
    if CONFIG_FILE.exists():
        return json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    return {}


# ---------------------------------------------------------------- dati ESPN

def fetch_games(night: date) -> list[dict]:
    data = http_json(ESPN_SCOREBOARD.format(d=night.strftime("%Y%m%d")))
    games = []
    for ev in data.get("events", []):
        comp = ev["competitions"][0]
        teams = {c["homeAway"]: c for c in comp["competitors"]}
        games.append({
            "id": ev["id"],
            "away": teams["away"]["team"]["abbreviation"],
            "home": teams["home"]["team"]["abbreviation"],
            "away_score": to_int(teams["away"].get("score", 0)),
            "home_score": to_int(teams["home"].get("score", 0)),
            "final": ev["status"]["type"].get("completed", False),
            "status": ev["status"]["type"].get("shortDetail", ""),
        })
    return games


def fetch_box(game: dict, night: date) -> list[dict]:
    data = http_json(ESPN_SUMMARY.format(gid=game["id"]))
    rows = []
    teams = [p["team"]["abbreviation"] for p in data["boxscore"]["players"]]
    for side in data["boxscore"]["players"]:
        team = side["team"]["abbreviation"]
        opp = next((t for t in teams if t != team), "")
        stat_block = side["statistics"][0]
        keys = stat_block["keys"]
        for a in stat_block["athletes"]:
            if a.get("didNotPlay") or not a.get("stats"):
                continue
            s = dict(zip(keys, a["stats"]))
            minutes = to_int(s.get("minutes", 0))
            if minutes <= 0:
                continue
            fgm, fga = split_made(s.get("fieldGoalsMade-fieldGoalsAttempted", "0-0"))
            tpm, tpa = split_made(s.get("threePointFieldGoalsMade-threePointFieldGoalsAttempted", "0-0"))
            ftm, fta = split_made(s.get("freeThrowsMade-freeThrowsAttempted", "0-0"))
            ath = a["athlete"]
            rows.append({
                "date": night.isoformat(), "game_id": game["id"], "player_id": ath["id"],
                "name": ath["displayName"], "short": ath.get("shortName", ath["displayName"]),
                "team": team, "opp": opp, "min": minutes,
                "pts": to_int(s.get("points")), "reb": to_int(s.get("rebounds")),
                "ast": to_int(s.get("assists")), "stl": to_int(s.get("steals")),
                "blk": to_int(s.get("blocks")), "tpm": tpm, "tpa": tpa,
                "fgm": fgm, "fga": fga, "ftm": ftm, "fta": fta,
                "to": to_int(s.get("turnovers")),
            })
    return rows


def espn_credentials() -> tuple[str, dict] | None:
    league = os.environ.get("ESPN_LEAGUE_ID")
    s2 = os.environ.get("ESPN_S2")
    swid = os.environ.get("ESPN_SWID")
    if not (league and s2 and swid):
        return None
    return league, {"espn_s2": s2, "SWID": swid}


def fetch_league(season: int) -> dict | None:
    """Roster della lega ESPN privata. Ritorna None se mancano le credenziali."""
    cred = espn_credentials()
    if not cred:
        return None
    league, cookies = cred
    swid = cookies["SWID"]
    data = http_json(ESPN_FANTASY.format(season=season, league=league), cookies=cookies)
    teams = data.get("teams", [])
    forced_team = os.environ.get("ESPN_TEAM_ID")
    swid_norm = swid.strip().upper()
    if forced_team:
        my_team_id = int(forced_team)
    else:
        my_team_id = next((t["id"] for t in teams
                           if swid_norm in [o.upper() for o in t.get("owners", [])]), None)
    rostered: dict[str, int] = {}     # id giocatore -> id squadra fantasy
    mine: set[str] = set()
    rosters: dict[int, list[dict]] = {}   # id squadra -> giocatori (anche chi non gioca)
    team_info = []
    for team in teams:
        tname = team.get("name") or f"{team.get('location', '')} {team.get('nickname', '')}".strip()
        entries = team.get("roster", {}).get("entries", [])
        team_info.append({"id": team["id"], "name": tname or f"Squadra {team['id']}",
                          "abbrev": team.get("abbrev") or tname[:4].upper(),
                          "roster_size": len(entries)})
        rosters[team["id"]] = []
        for entry in entries:
            player = entry["playerPoolEntry"]["player"]
            pid = str(player["id"])
            rostered[pid] = team["id"]
            rosters[team["id"]].append({
                "pid": pid, "name": player.get("fullName", ""),
                "slot": entry.get("lineupSlotId"),
                "pos": player.get("defaultPositionId"),
                "injury": player.get("injuryStatus") or entry.get("injuryStatus") or "ACTIVE"})
            if team["id"] == my_team_id:
                mine.add(pid)
    my_name = next((t["name"] for t in team_info if t["id"] == my_team_id), None)
    return {"teams": team_info, "rostered": rostered, "mine": mine, "rosters": rosters,
            "my_team_id": my_team_id, "my_team": my_name}


def fetch_free_agents(season: int, limit: int = 400) -> dict[str, dict] | None:
    """Free agent e giocatori in waiver della lega: posizione, stato e infortunio."""
    cred = espn_credentials()
    if not cred:
        return None
    league, cookies = cred
    flt = {"players": {"filterStatus": {"value": ["FREEAGENT", "WAIVERS"]}, "limit": limit,
                       "sortPercOwned": {"sortPriority": 1, "sortAsc": False}}}
    data = http_json(ESPN_FREE_AGENTS.format(season=season, league=league), cookies=cookies,
                     headers={"x-fantasy-filter": json.dumps(flt)})
    out = {}
    for item in data.get("players", []):
        player = item.get("player") or {}
        pid = item.get("id") or player.get("id")
        if pid is None:
            continue
        out[str(pid)] = {"pos": player.get("defaultPositionId"),
                         "status": (item.get("status") or "FREEAGENT").upper(),
                         "injury": player.get("injuryStatus") or "ACTIVE"}
    return out


def _week_bounds(night: date, sp_night: int | None = None,
                 first_sp: int | None = None) -> tuple[date, date]:
    """Primo e ultimo giorno della settimana di matchup (fuso USA).

    L'inizio viene dalla prima giornata già conteggiata da ESPN nel matchup; senza dati ESPN
    è il lunedì. La fine è la domenica (le settimane lunghe, es. All-Star, finiscono più tardi).
    """
    if sp_night and first_sp:
        start = night - timedelta(days=sp_night - first_sp)
    else:
        start = night - timedelta(days=night.weekday())
    last = max(night, start + timedelta(days=6))
    return start, last + timedelta(days=6 - last.weekday())


def fetch_pro_schedule(season: int) -> list[dict]:
    """Squadre NBA con le loro partite divise per giornata ESPN Fantasy (scoring period)."""
    return http_json(ESPN_PRO_SCHEDULE.format(season=season)).get("settings", {}).get("proTeams", [])


def scoring_period_of(pro: list[dict] | None, game_ids: set[str]) -> int | None:
    """Giornata ESPN Fantasy che contiene le partite della notte."""
    for team in pro or []:
        for sp, games in (team.get("proGamesByScoringPeriod") or {}).items():
            if any(str(g.get("id")) in game_ids for g in games):
                return int(sp)
    return None


def _matchup_side(side: dict | None) -> dict | None:
    if not side:
        return None
    score = side.get("cumulativeScore") or {}
    live = side.get("cumulativeScoreLive") or {}
    if live.get("scoreByStat"):          # punteggio in tempo reale, se ESPN lo fornisce
        score = live
    stats, results = {}, {}
    for sid, v in (score.get("scoreByStat") or {}).items():
        cat = ESPN_STAT_IDS.get(str(sid))
        if cat and isinstance(v, dict) and v.get("score") is not None:
            stats[cat] = v["score"]
            results[cat] = (v.get("result") or "").upper() or None
    return {"team_id": side.get("teamId"), "wins": score.get("wins") or 0,
            "losses": score.get("losses") or 0, "ties": score.get("ties") or 0,
            "stats": stats, "results": results}


def _settle(home: dict, away: dict | None) -> None:
    """Esito di ogni categoria (se ESPN non lo indica) e conteggio vinte/perse/pari."""
    if not away:
        return
    w = l = t = 0
    for cat in CATEGORIES:
        a, b = home["stats"].get(cat), away["stats"].get(cat)
        if a is None or b is None:
            continue
        if not home["results"].get(cat) or not away["results"].get(cat):
            r = "WIN" if a > b else "LOSS" if a < b else "TIE"
            home["results"][cat] = r
            away["results"][cat] = {"WIN": "LOSS", "LOSS": "WIN"}.get(r, "TIE")
        r = home["results"][cat]
        w, l, t = w + (r == "WIN"), l + (r == "LOSS"), t + (r == "TIE")
    if not (home["wins"] or home["losses"] or home["ties"]):
        home.update(wins=w, losses=l, ties=t)
        away.update(wins=l, losses=w, ties=t)


def fetch_matchups(season: int, night: date, sp_night: int | None) -> dict | None:
    """Matchup ufficiali ESPN della settimana che contiene la notte (categorie e punteggio)."""
    cred = espn_credentials()
    if not cred:
        return None
    league, cookies = cred
    data = http_json(ESPN_MATCHUPS.format(season=season, league=league), cookies=cookies)
    schedule = data.get("schedule", [])

    def played_days(period) -> list[int]:
        """Giornate già conteggiate nel matchup (chiavi di pointsByScoringPeriod)."""
        out = set()
        for m in schedule:
            if m.get("matchupPeriodId") != period:
                continue
            for side in (m.get("home"), m.get("away")):
                for k in ((side or {}).get("pointsByScoringPeriod") or {}):
                    if str(k).isdigit():
                        out.add(int(k))
        return sorted(out)

    # La settimana corrente per ESPN; il lunedì mattina ESPN può essere già passato alla
    # settimana nuova mentre la notte appena finita (domenica) appartiene alla precedente.
    period = data.get("status", {}).get("currentMatchupPeriod")
    days = played_days(period)
    if sp_night and period and period > 1 and (not days or min(days) > sp_night):
        prev = played_days(period - 1)
        if prev and min(prev) <= sp_night:
            period, days = period - 1, prev
    days = [x for x in days if sp_night and sp_night - 14 <= x <= sp_night]   # al massimo 2 settimane
    start, end = _week_bounds(night, sp_night, min(days) if (days and sp_night) else None)
    games = []
    for m in schedule:
        if m.get("matchupPeriodId") != period:
            continue
        home, away = _matchup_side(m.get("home")), _matchup_side(m.get("away"))
        if not home:
            continue
        _settle(home, away)
        games.append({"home": home, "away": away})
    # Riepilogo nel log di GitHub Actions (nessun dato riservato) per controllare il formato.
    sample = next((m for m in schedule if m.get("matchupPeriodId") == period), {})
    print(f"Matchup ESPN: settimana {period}, giornata {sp_night}, giornate {days}, {start}..{end}, "
          f"{len(games)} sfide; campi: {sorted(sample)}; "
          f"lato: {sorted((sample.get('home') or {}))}; "
          f"categorie: {sorted(((sample.get('home') or {}).get('cumulativeScore') or {}).get('scoreByStat') or {})}")
    h = sample.get("home") or {}
    for label in ("cumulativeScore", "cumulativeScoreLive"):
        cs = h.get(label) or {}
        print(f"  {label}: V-P-N {cs.get('wins')}-{cs.get('losses')}-{cs.get('ties')}, "
              f"punti {(cs.get('scoreByStat') or {}).get('0', {}).get('score')}")
    if not games:
        return None
    # Calendario delle settimane successive: per ognuna, le coppie di squadre (id ESPN).
    upcoming: dict[int, list[list]] = {}
    for m in schedule:
        p = m.get("matchupPeriodId")
        if not isinstance(p, int) or p <= period:
            continue
        h, a = (m.get("home") or {}).get("teamId"), (m.get("away") or {}).get("teamId")
        if h is not None:
            upcoming.setdefault(p, []).append([h, a])
    return {"source": "espn", "period": period, "start": start.isoformat(),
            "end": end.isoformat(), "games": games,
            "upcoming": [{"period": p, "pairs": upcoming[p]} for p in sorted(upcoming)]}


# ---------------------------------------------------------------- storico stagionale

def read_log() -> list[dict]:
    if not SEASON_LOG.exists():
        return []
    with SEASON_LOG.open(newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    for r in rows:
        for f in INT_FIELDS:
            r[f] = to_int(r[f])
    return rows


def write_log(rows: list[dict]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    rows = sorted(rows, key=lambda r: (r["date"], r["game_id"], r["team"], -r["min"]))
    with SEASON_LOG.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=LOG_FIELDS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def merge_log(existing: list[dict], new_rows: list[dict]) -> list[dict]:
    by_key = {(r["game_id"], r["player_id"]): r for r in existing}
    for r in new_rows:
        by_key[(r["game_id"], r["player_id"])] = r
    return list(by_key.values())


# ---------------------------------------------------------------- valutazione

def z_scores(line: dict, b: dict) -> dict:
    z = {}
    for cat in COUNTING:
        z[cat] = (line[cat] - b["mean"][cat]) / b["sd"][cat]
    for cat, (made, att) in PCT.items():
        impact = line[made] - b["pct"][cat] * line[att]
        z[cat] = (impact - b["mean"][cat]) / b["sd"][cat]
    return z


def compute_baselines(log: list[dict], pool_size: int = 150, min_games: int = 5) -> dict:
    """Baseline per valutare una singola partita, stile Basketball Monster.

    1. Si sceglie il pool dei ~150 giocatori più utili in stagione (prima per minuti,
       poi iterando sul valore 8-cat delle loro medie).
    2. Media e dev. std si calcolano sulle *singole partite* di quel pool, così ogni
       categoria pesa allo stesso modo in una notte (5 rubate non valgono il doppio di 45 punti).
    """
    games_by_player: dict[str, list[dict]] = {}
    for r in log:
        games_by_player.setdefault(r["player_id"], []).append(r)
    avgs = {}
    for pid, games in games_by_player.items():
        if len(games) >= min_games:
            avgs[pid] = {f: sum(g[f] for g in games) / len(games) for f in INT_FIELDS}
    if len(avgs) < pool_size:
        return dict(DEFAULT_BASELINES)

    def stats_for(lines: list[dict]) -> dict:
        b = {"mean": {}, "sd": {}, "pct": {}}
        for cat in COUNTING:
            vals = [p[cat] for p in lines]
            b["mean"][cat] = statistics.fmean(vals)
            b["sd"][cat] = statistics.pstdev(vals) or 1.0
        for cat, (made, att) in PCT.items():
            pct = sum(p[made] for p in lines) / max(sum(p[att] for p in lines), 1e-9)
            impacts = [p[made] - pct * p[att] for p in lines]
            b["pct"][cat] = pct
            b["mean"][cat] = statistics.fmean(impacts)
            b["sd"][cat] = statistics.pstdev(impacts) or 1.0
        return b

    ids = sorted(avgs, key=lambda i: avgs[i]["min"], reverse=True)[:pool_size]
    b = stats_for([avgs[i] for i in ids])
    for _ in range(3):
        ids = sorted(avgs, key=lambda i: sum(z_scores(avgs[i], b).values()), reverse=True)[:pool_size]
        b = stats_for([avgs[i] for i in ids])
    b = stats_for([g for i in ids for g in games_by_player[i]])
    return {"source": "season", "players": len(avgs), "pool_size": pool_size,
            "pool_games": sum(len(games_by_player[i]) for i in ids),
            "mean": {k: round(v, 4) for k, v in b["mean"].items()},
            "sd": {k: round(v, 4) for k, v in b["sd"].items()},
            "pct": {k: round(v, 4) for k, v in b["pct"].items()}}


def impact_color(z: float, scale: float = 2.5) -> str:
    """Colore dell'impatto di una statistica: grigio se neutra, verde/rosso sempre più accesi.

    Con |z| >= scale il colore è pieno (es. 17/17 ai liberi = verde pieno, 1/10 = rosso pieno).
    """
    t = max(-1.0, min(1.0, z / scale))
    neutral = (0xC4, 0xC9, 0xD2)
    target = (0x2E, 0xE0, 0x7A) if t >= 0 else (0xFF, 0x3B, 0x30)
    a = abs(t) ** 0.8
    return "#{:02X}{:02X}{:02X}".format(*(round(n + (g - n) * a) for n, g in zip(neutral, target)))


def stat_strings(r: dict) -> dict:
    return {"pts": str(r["pts"]), "reb": str(r["reb"]), "ast": str(r["ast"]),
            "stl": str(r["stl"]), "blk": str(r["blk"]), "tpm": str(r["tpm"]),
            "fg": f"{r['fgm']}/{r['fga']}", "ft": f"{r['ftm']}/{r['fta']}"}


def stat_line(r: dict) -> str:
    extras = []
    if r["stl"]:
        extras.append(f"{r['stl']}stl")
    if r["blk"]:
        extras.append(f"{r['blk']}blk")
    if r["tpm"]:
        extras.append(f"{r['tpm']}×3")
    core = f"{r['pts']}/{r['reb']}/{r['ast']}"
    shots = f"{r['fgm']}-{r['fga']} FG, {r['ftm']}-{r['fta']} FT"
    return " ".join([core, *extras]) + f" · {shots}"


def compact_line(r: dict) -> str:
    extras = "".join(f" {r[k]}{s}" for k, s in (("stl", "s"), ("blk", "b"), ("tpm", "t")) if r[k])
    return f"{r['pts']}/{r['reb']}/{r['ast']}{extras} {r['fgm']}-{r['fga']}"


def evaluate(rows: list[dict], b: dict, league: dict | None, my_names: set[str],
             my_ids: set[str], min_minutes: int = 20) -> list[dict]:
    out = []
    for r in rows:
        z = z_scores(r, b)
        pid = str(r["player_id"])
        mine = (pid in my_ids or norm_name(r["name"]) in my_names
                or bool(league and pid in league["mine"]))
        out.append({
            **{k: r[k] for k in ("player_id", "name", "short", "team", "opp", "min", "pts", "reb",
                                 "ast", "stl", "blk", "tpm", "tpa", "fgm", "fga", "ftm", "fta", "to")},
            "value": round(sum(z.values()) / len(z), 2),  # media degli z (scala tipo BBM)
            "z": {k: round(v, 2) for k, v in z.items()},
            "c": {k: impact_color(v) for k, v in z.items()},
            "s": stat_strings(r),
            "line": stat_line(r),
            "compact": compact_line(r),
            "mine": mine,
            "fa": (pid not in league["rostered"]) if league else None,
            "fteam": league["rostered"].get(pid) if league else None,  # squadra fantasy
        })
    out.sort(key=lambda p: p["value"], reverse=True)
    rank = 0
    for p in out:
        p["qualified"] = p["min"] >= min_minutes
        if p["qualified"]:
            rank += 1
        p["rank"] = rank if p["qualified"] else None
    return out


def week_players(log: list[dict], start: date, end: date, b: dict, league: dict | None,
                 my_names: set[str], my_ids: set[str]) -> list[dict]:
    """Classifica della settimana: somma dei valori di ogni partita giocata da `start` a `end`.

    Somma (non media): in un fanta a categorie conta anche quante partite gioca un giocatore.
    """
    rows = [r for r in log if start.isoformat() <= r["date"] <= end.isoformat()]
    agg: dict[str, dict] = {}
    for p in evaluate(rows, b, league, my_names, my_ids, 0):
        a = agg.get(p["player_id"])
        if a is None:
            a = agg[p["player_id"]] = {
                **{k: p[k] for k in ("player_id", "name", "short", "team", "mine", "fa", "fteam")},
                **{k: 0 for k in ("gp", "min", "pts", "reb", "ast", "stl", "blk", "tpm", "tpa",
                                  "fgm", "fga", "ftm", "fta", "to")},
                "value": 0.0, "zsum": {c: 0.0 for c in CATEGORIES}}
        a["gp"] += 1
        a["value"] += p["value"]
        for k in ("min", "pts", "reb", "ast", "stl", "blk", "tpm", "tpa", "fgm", "fga", "ftm", "fta", "to"):
            a[k] += p[k]
        for c in CATEGORIES:
            a["zsum"][c] += p["z"][c]
    out = []
    for a in agg.values():
        zsum = a.pop("zsum")
        a["value"] = round(a["value"], 2)
        a["z"] = {c: round(v / a["gp"], 2) for c, v in zsum.items()}      # impatto medio a partita
        a["c"] = {c: impact_color(v) for c, v in a["z"].items()}
        a["s"] = stat_strings(a)
        a["compact"] = compact_line(a)
        out.append(a)
    out.sort(key=lambda a: a["value"], reverse=True)
    for i, a in enumerate(out, 1):
        a["rank"] = i
    return out


def estimate_matchups(week: list[dict], league_teams: list[dict], start: date, end: date) -> dict | None:
    """Ripiego senza matchup ESPN: totali della settimana per squadra (roster attuali,
    panchina compresa), con la posizione nella lega per categoria."""
    sides = []
    for t in league_teams:
        ps = [p for p in week if p["fteam"] == t["id"]]
        tot = {k: sum(p[k] for p in ps) for k in ("pts", "reb", "ast", "stl", "blk", "tpm",
                                                   "fgm", "fga", "ftm", "fta")}
        stats = {k: tot[k] for k in COUNTING}
        stats["fg"] = tot["fgm"] / tot["fga"] if tot["fga"] else None
        stats["ft"] = tot["ftm"] / tot["fta"] if tot["fta"] else None
        sides.append({"team_id": t["id"], "wins": 0, "losses": 0, "ties": 0,
                      "stats": {k: v for k, v in stats.items() if v is not None}, "results": {}})
    if not sides:
        return None
    n = len(sides)
    for side in sides:
        side["rank"] = {}
    for cat in CATEGORIES:
        vals = [s["stats"].get(cat) for s in sides]
        for side, v in zip(sides, vals):
            side["rank"][cat] = (1 + sum(1 for w in vals if w is not None and w > v)) if v is not None else n
    sides.sort(key=lambda s: sum(s["rank"].values()))
    return {"source": "stima", "period": None, "start": start.isoformat(), "end": end.isoformat(),
            "games": [{"home": s, "away": None} for s in sides]}


# ---------------------------------------------------------------- mercato (free agent)

IR_SLOT = 13                       # slot "IR" di ESPN Fantasy basket
FORM_DAYS = 14                     # finestra della forma recente
AVG_KEYS = ("min", "pts", "reb", "ast", "stl", "blk", "tpm", "fgm", "fga", "ftm", "fta")


def player_form(log: list[dict], b: dict, night: date, days: int = FORM_DAYS) -> dict[str, dict]:
    """Per ogni giocatore: medie a partita in stagione e negli ultimi `days` giorni, e un
    impatto per categoria che mescola le due (60% forma recente, 40% stagione)."""
    since, until = (night - timedelta(days=days - 1)).isoformat(), night.isoformat()
    acc: dict[str, dict] = {}
    for r in log:
        if r["date"] > until:
            continue
        pid = str(r["player_id"])
        a = acc.get(pid)
        if a is None:
            a = acc[pid] = {"player_id": pid, "name": r["name"], "short": r["short"],
                            "team": r["team"], "last": "", "parts": {}}
        if r["date"] >= a["last"]:
            a.update(team=r["team"], last=r["date"])
        z = z_scores(r, b)
        for part in ("season", "recent") if r["date"] >= since else ("season",):
            t = a["parts"].setdefault(part, {"gp": 0, **{k: 0 for k in AVG_KEYS},
                                             "z": {c: 0.0 for c in CATEGORIES}})
            t["gp"] += 1
            for k in AVG_KEYS:
                t[k] += r[k]
            for c in CATEGORIES:
                t["z"][c] += z[c]
    out = {}
    for pid, a in acc.items():
        parts = a.pop("parts")
        for t in parts.values():
            for k in AVG_KEYS:
                t[k] = t[k] / t["gp"]
            t["z"] = {c: v / t["gp"] for c, v in t["z"].items()}
        season, recent = parts["season"], parts.get("recent")
        if recent and recent["gp"] >= 2:
            z = {c: 0.6 * recent["z"][c] + 0.4 * season["z"][c] for c in CATEGORIES}
        else:
            z = dict(season["z"])
        out[pid] = {**a, "season": season, "recent": recent, "z": z,
                    "value": sum(z.values()) / len(z)}
    return out


def _pro_team_abbrevs(pro: list[dict], log: list[dict]) -> dict[str, dict]:
    """Squadre ESPN Fantasy abbinate alle sigle dello storico attraverso gli id delle partite:
    {sigla: proGamesByScoringPeriod}."""
    teams_by_game: dict[str, set[str]] = {}
    for r in log:
        teams_by_game.setdefault(str(r["game_id"]), set()).add(r["team"])
    out: dict[str, dict] = {}
    for t in pro:
        games = t.get("proGamesByScoringPeriod") or {}
        votes: dict[str, int] = {}
        for gl in games.values():
            for g in gl:
                for abbr in teams_by_game.get(str(g.get("id")), ()):
                    votes[abbr] = votes.get(abbr, 0) + 1
        if votes:
            out[max(votes, key=votes.get)] = games
    return out


def _count_games(games: dict, first: int, last: int) -> int:
    return sum(len(gl) for sp, gl in games.items() if str(sp).isdigit() and first <= int(sp) <= last)


SCHEDULE_WEEKS = 2       # settimane intere dopo quella in corso considerate dal mercato
GAMES_FACTOR = 0.5       # quota delle partite in più (o in meno) che conta davvero: con 10 posti
                         # in formazione, nelle serate piene una partita in più finisce in panchina


def team_games_ahead(pro: list[dict] | None, log: list[dict], sp_night: int | None,
                     night: date, week_end: date, weeks: int = SCHEDULE_WEEKS) -> dict | None:
    """Partite di ogni squadra NBA nel resto della settimana di matchup e nelle `weeks`
    settimane successive: {"teams": {sigla: [resto, sett.+1, sett.+2]}, "labels": [...],
    "avg": media delle partite totali, "days": giorni coperti}."""
    if not pro or not sp_night:
        return None
    days_left = max(0, (week_end - night).days)
    segs = []
    if days_left:
        segs.append((sp_night + 1, sp_night + days_left, "SETT."))
    start = sp_night + days_left + 1
    for k in range(weeks):
        segs.append((start + 7 * k, start + 7 * k + 6, f"+{k + 1}"))
    teams = {abbr: [_count_games(g, a, b) for a, b, _ in segs]
             for abbr, g in _pro_team_abbrevs(pro, log).items()}
    if not teams:
        return None
    return {"teams": teams, "labels": [s[2] for s in segs],
            "avg": sum(sum(v) for v in teams.values()) / len(teams),
            "days": segs[-1][1] - segs[0][0] + 1}


def schedule_gain(w: dict, z_add: dict, z_drop: dict, zero_z: dict | None,
                  g_add: int | None, g_drop: int | None, g_avg: float | None) -> float:
    """Guadagno pesato di uno scambio, contando quante partite giocano i due nel periodo.

    Ogni partita vale la differenza tra la resa del giocatore e una serata a zero; le partite
    in più o in meno rispetto alla media contano per GAMES_FACTOR. A parità di partite (o senza
    calendario) è la semplice differenza pesata delle resa a partita."""
    n = len(CATEGORIES)
    if not g_avg or zero_z is None:
        return sum(w[c] * (z_add[c] - z_drop[c]) for c in CATEGORIES) / n
    ea = g_avg + GAMES_FACTOR * ((g_avg if g_add is None else g_add) - g_avg)
    ed = g_avg + GAMES_FACTOR * ((g_avg if g_drop is None else g_drop) - g_avg)
    return sum(w[c] * (ea * (z_add[c] - zero_z[c]) - ed * (z_drop[c] - zero_z[c]))
               for c in CATEGORIES) / (n * g_avg)


def _cat_weight(rank: int, n: int) -> float:
    """Peso di ripiego (senza modello di probabilità): più peso a metà classifica."""
    if n < 3:
        return 1.0
    if rank == 1:
        return 0.6
    if rank == n:
        return 0.8
    return 1.0 + 0.4 * (rank - 1) / (n - 1)


# Modello del matchup settimanale: ogni squadra schiera ~10 giocatori per ~3.5 partite.
ACTIVE_SLOTS = 10
GAMES_PER_WEEK = 3.5
CATS_TO_WIN = 5          # categorie da vincere su 8
PUNT_BELOW = 0.28        # sotto questa probabilità di vincerla, la categoria si lascia perdere
PUNT_BELOW_VOLATILE = 0.35   # ... soglia per le categorie più variabili (STL, FG%, FT%, ...)
SAFE_ABOVE = 0.85        # sopra, la categoria è considerata sicura


def category_noise(log: list[dict], b: dict, min_games: int = 8) -> dict[str, float]:
    """Variabilità di ogni categoria da una partita all'altra dello stesso giocatore
    (varianza media degli impatti a partita). Rubate, stoppate e percentuali oscillano
    molto più dei punti: lì un vantaggio piccolo conta poco."""
    per: dict[str, list[dict]] = {}
    for r in log:
        per.setdefault(str(r["player_id"]), []).append(z_scores(r, b))
    sums, n = {c: 0.0 for c in CATEGORIES}, 0
    for zs in per.values():
        if len(zs) < min_games:
            continue
        n += 1
        for c in CATEGORIES:
            vals = [z[c] for z in zs]
            sums[c] += statistics.variance(vals)
    return {c: round(sums[c] / n, 3) if n else 1.0 for c in CATEGORIES}


def _phi(x: float) -> float:
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def _win_matchup(ps: list[float], k: int = CATS_TO_WIN) -> float:
    """Probabilità di vincere almeno k categorie (pareggio 4-4 = mezza vittoria)."""
    dist = [1.0]
    for p in ps:
        new = [0.0] * (len(dist) + 1)
        for i, q in enumerate(dist):
            new[i] += q * (1 - p)
            new[i + 1] += q * p
        dist = new
    half = len(ps) / 2
    tie = dist[int(half)] if half == int(half) else 0.0
    return sum(dist[k:]) + 0.5 * tie


def _cat_probs(me: dict, opp: dict, noise: dict) -> dict[str, float]:
    g, n = GAMES_PER_WEEK, ACTIVE_SLOTS
    return {c: _phi(g * (me[c] - opp[c]) / math.sqrt(2 * g * n * noise[c])) for c in CATEGORIES}


def matchup_odds(me: dict, others: list[dict], noise: dict) -> tuple[float, dict[str, float]]:
    """Probabilità media di vincere il matchup contro le altre squadre e, per categoria,
    di vincere quella categoria."""
    wins, pc = [], {c: 0.0 for c in CATEGORIES}
    for o in others:
        ps = _cat_probs(me, o, noise)
        wins.append(_win_matchup([ps[c] for c in CATEGORIES]))
        for c in CATEGORIES:
            pc[c] += ps[c] / len(others)
    return sum(wins) / len(wins), pc


def team_profiles(form: dict[str, dict], rosters: dict[int, list[dict]],
                  noise: dict[str, float] | None = None) -> dict[int, dict]:
    """Forza di ogni squadra per categoria (somma degli impatti a partita dei 10 giocatori più
    utili, IR esclusi), posizione nella lega e peso di ogni categoria nei consigli.

    Con `noise` (variabilità delle categorie) il peso viene dal modello del matchup: quanto sale
    la probabilità di vincere almeno 5 categorie su 8 migliorando un po' quella categoria.
    Così pesano poco le categorie già sicure e quelle perse in partenza (punt), soprattutto se
    molto variabili, e molto quelle in bilico."""
    strength = {}
    for tid, roster in rosters.items():
        active = sorted((form[p["pid"]] for p in roster if p["pid"] in form and p["slot"] != IR_SLOT),
                        key=lambda f: -f["value"])[:ACTIVE_SLOTS]
        strength[tid] = {c: sum(f["z"][c] for f in active) for c in CATEGORIES}
    n = len(strength)
    out = {}
    for tid, st in strength.items():
        rank = {c: 1 + sum(1 for o in strength.values() if o[c] > st[c]) for c in CATEGORIES}
        prof = {"rank": rank, "n": n,
                "weight": {c: round(_cat_weight(rank[c], n), 2) for c in CATEGORIES}}
        others = [o for t, o in strength.items() if t != tid]
        if noise and others:
            win, pc = matchup_odds(st, others, noise)
            step = 0.5
            grad = {}
            for c in CATEGORIES:
                up, down = dict(st), dict(st)
                up[c] += step
                down[c] -= step
                grad[c] = (matchup_odds(up, others, noise)[0] - matchup_odds(down, others, noise)[0]) / (2 * step)
            # Strategia "5 su 8": si lasciano perdere le categorie compromesse (punt), con
            # soglia più alta per quelle molto variabili, dove investire rende poco e in modo
            # incostante; quelle già sicure si proteggono senza inseguirle.
            volatile = sorted(noise.values())[len(noise) // 2]
            status = {}
            for c in CATEGORIES:
                cut = PUNT_BELOW_VOLATILE if noise[c] >= volatile else PUNT_BELOW
                status[c] = "punt" if pc[c] < cut else "sicura" if pc[c] > SAFE_ABOVE else "bilico"
            factor = {"punt": 0.2, "sicura": 0.6, "bilico": 1.0}
            raw = {c: max(0.0, grad[c]) * factor[status[c]] for c in CATEGORIES}
            mean = sum(raw.values()) / len(raw)
            if mean > 0:
                prof["weight"] = {c: round(max(0.05, raw[c] / mean), 2) for c in CATEGORIES}
            prof["p_cat"] = {c: round(v, 2) for c, v in pc.items()}
            prof["p_win"] = round(win, 2)
            prof["status"] = status
        out[tid] = prof
    return out


def market_for_team(tid: int, form: dict[str, dict], league: dict, profile: dict,
                    schedule: dict | None, n: int = 4,
                    free_agents: dict[str, dict] | None = None, max_centers: int = 4,
                    zero_z: dict | None = None) -> dict:
    """Free agent consigliati per una squadra: per ognuno il giocatore da tagliare che dà il
    guadagno maggiore (impatto pesato sui bisogni della squadra e sulle partite che i due
    giocano nel resto della settimana e nelle due successive, da `team_games_ahead`).

    Limite di ruolo: al massimo `max_centers` centri in rosa (posizione principale ESPN).
    Con la rosa già piena di centri, un free agent centro si può prendere solo al posto di un
    altro centro. Con `free_agents` (lista ESPN) si escludono gli infortunati e si segnalano
    i giocatori in waiver."""
    w = profile["weight"]
    sched = (schedule or {}).get("teams", {})
    g_avg = (schedule or {}).get("avg")

    def games(team):
        g = sched.get(team)
        return sum(g) if g is not None else None

    roster = league["rosters"].get(tid, [])
    centers = sum(1 for p in roster if p.get("pos") == CENTER_POSITION)
    drops = [(p, form[p["pid"]]) for p in roster if p["pid"] in form and p["slot"] != IR_SLOT]
    picks = []
    for pid, f in form.items():
        rec = f["recent"]
        if pid in league["rostered"] or not rec or rec["gp"] < 2 or rec["min"] < 18:
            continue
        info = (free_agents or {}).get(pid)
        if free_agents is not None:
            if info is None or info["injury"] in ("OUT", "INJURY_RESERVE", "SUSPENSION"):
                continue
        is_center = bool(info and info["pos"] == CENTER_POSITION)
        best = None
        for p, d in drops:
            if is_center and centers - (p.get("pos") == CENTER_POSITION) + 1 > max_centers:
                continue                     # sarebbe un centro di troppo
            gain = schedule_gain(w, f["z"], d["z"], zero_z, games(f["team"]), games(d["team"]), g_avg)
            if best is None or gain > best[0]:
                best = (gain, p, d)
        if best and best[0] > 0:
            picks.append((best, f, info))
    picks.sort(key=lambda x: x[0][0], reverse=True)
    out = []
    for (gain, p, d), f, info in picks[:n]:
        rec = f["recent"]
        delta = {c: round(f["z"][c] - d["z"][c], 2) for c in CATEGORIES}
        out.append({
            "player_id": f["player_id"], "name": f["name"], "short": f["short"], "team": f["team"],
            "gp": rec["gp"], "min": round(rec["min"], 1),
            "avg": {k: round(rec[k], 1) for k in ("pts", "reb", "ast", "stl", "blk", "tpm")},
            "fg_pct": rec["fgm"] / rec["fga"] if rec["fga"] else None,
            "ft_pct": rec["ftm"] / rec["fta"] if rec["fta"] else None,
            "z": {c: round(v, 2) for c, v in rec["z"].items()},
            "value": round(f["value"], 2),
            "games": sched.get(f["team"]),
            "drop": {"player_id": d["player_id"], "name": d["name"], "short": d["short"],
                     "team": d["team"], "value": round(d["value"], 2), "injury": p["injury"],
                     "games": sched.get(d["team"])},
            "gain": round(gain, 2),
            "delta": delta,
            "center": bool(info and info["pos"] == CENTER_POSITION),
            "waivers": bool(info and info["status"] == "WAIVERS"),
        })
    return {"picks": out, "profile": profile,
            "games_labels": (schedule or {}).get("labels"), "games_days": (schedule or {}).get("days"),
            "days": FORM_DAYS, "centers": centers, "max_centers": max_centers,
            "positions_known": free_agents is not None}


def team_totals(players: list[dict]) -> dict:
    t = {k: sum(p[k] for p in players) for k in ("pts", "reb", "ast", "stl", "blk", "tpm",
                                                   "fgm", "fga", "ftm", "fta", "to")}
    t["fg_pct"] = round(t["fgm"] / t["fga"], 3) if t["fga"] else None
    t["ft_pct"] = round(t["ftm"] / t["fta"], 3) if t["fta"] else None
    t["value"] = round(sum(p["value"] for p in players), 2)
    t["z"] = {c: round(sum(p["z"][c] for p in players), 2) for c in CATEGORIES}
    t["c"] = {c: impact_color(v) for c, v in t["z"].items()}
    return t


def rank_league_categories(league_teams: list[dict]) -> None:
    """Posizione di ogni squadra in ogni categoria nella notte, e colore in base alla posizione.

    Sostituisce i colori dei totali: 1° = verde pieno, ultimo = rosso pieno.
    """
    ranked = [t for t in league_teams if t["totals"]]
    n = len(ranked)
    if n < 2:
        return

    def cat_value(tot: dict, cat: str):
        if cat in PCT:
            return tot[f"{cat}_pct"]
        return tot[cat]

    for t in ranked:
        t["totals"]["rank"] = {}
        t["totals"]["rank_of"] = n
    for cat in CATEGORIES:
        vals = [(cat_value(t["totals"], cat), t) for t in ranked]
        valid = sorted((v for v in vals if v[0] is not None), key=lambda v: v[0], reverse=True)
        for v, t in vals:
            if v is None:
                t["totals"]["rank"][cat] = None
                t["totals"]["c"][cat] = impact_color(0)
                continue
            r = 1 + sum(1 for w, _ in valid if w > v)          # a pari merito, stessa posizione
            t["totals"]["rank"][cat] = r
            t["totals"]["c"][cat] = impact_color((1 - 2 * (r - 1) / (n - 1)) * 2.5)


def site_url(cfg: dict) -> str | None:
    """Indirizzo pubblico della pagina: da config, oppure dedotto da GitHub Actions."""
    if cfg.get("site_url"):
        return cfg["site_url"].rstrip("/") + "/"
    repo = os.environ.get("GITHUB_REPOSITORY")
    if repo and "/" in repo:
        owner, name = repo.split("/", 1)
        return f"https://{owner.lower()}.github.io/{name}/"
    return None


def wplayer(p: dict, mine: bool) -> dict:
    return {"n": p["short"], "t": p["team"], "m": p["min"], "l": p["compact"],
            "v": f"{p['value']:+.2f}", "vc": impact_color(p["value"], scale=1.5),
            "s": p["s"], "c": p["c"], "mine": mine, "fa": bool(p["fa"])}


# ---------------------------------------------------------------- testo pronto per KWGT

MUTED = "#8B93A1"


def kc(text, color: str) -> str:
    """Testo colorato con i tag di Kustom."""
    return f"[c={color}]{text}[/c]"


def _pad(colored: str, plain: str, width: int) -> str:
    return colored + " " * max(0, width - len(plain))


def rich_row(p: dict, idx, mine: bool) -> str:
    """Una riga del widget: ogni numero colorato in base al suo impatto, colonne allineate."""
    c = p["c"]
    tag = "★" if mine else ("+" if p["fa"] else " ")
    name = p["short"].split(". ", 1)[-1][:10]
    core_plain = f"{p['pts']}/{p['reb']}/{p['ast']}"
    core = "/".join(kc(p[k], c[k]) for k in ("pts", "reb", "ast"))
    ex = [(f"{p[k]}{sfx}", c[k]) for k, sfx in (("stl", "s"), ("blk", "b"), ("tpm", "t")) if p[k]]
    ex_plain = "".join(t for t, _ in ex)
    extras = "".join(kc(t, col) for t, col in ex)
    fg_plain = f"{p['fgm']}-{p['fga']}"
    ft_plain = f"{p['ftm']}-{p['fta']}" if p["fta"] else ""
    head = f"{idx:>2}{tag}" if isinstance(idx, int) else f"{idx:>3}"
    return (f"{head}{name:<10} " + _pad(core, core_plain, 9) + _pad(extras, ex_plain, 7)
            + _pad(kc(fg_plain, c["fg"]), fg_plain, 6)
            + _pad(kc(ft_plain, c["ft"]) if ft_plain else "", ft_plain, 6)
            + kc(f"{p['value']:+.2f}", impact_color(p["value"], scale=1.5)))


def rich_team(team: dict | None, team_players: list[dict], totals: dict | None) -> list[str]:
    if not totals:
        return []
    name = team["name"] if team else "La mia squadra"
    roster = team["roster_size"] if team else len(team_players)
    out = [f"[b]{name}[/b] {kc(f'{len(team_players)}/{roster} in campo', MUTED)} "
           + kc(f"{totals['value']:+.2f}", impact_color(totals["value"] / 3, scale=1.5))]
    cc = totals["c"]
    fg = f"{totals['fg_pct'] * 100:.1f}" if totals["fg_pct"] is not None else "–"
    ft = f"{totals['ft_pct'] * 100:.1f}" if totals["ft_pct"] is not None else "–"
    cells = [("PTS", totals["pts"], "pts"), ("REB", totals["reb"], "reb"), ("AST", totals["ast"], "ast"),
             ("3PM", totals["tpm"], "tpm"), ("STL", totals["stl"], "stl"), ("BLK", totals["blk"], "blk"),
             ("FG%", fg, "fg"), ("FT%", ft, "ft")]
    for chunk in (cells[:4], cells[4:]):
        out.append("  ".join(f"{kc(lbl, MUTED)} {kc(v, cc[k])}" for lbl, v, k in chunk))
    return out


def build_widget(title: str, top: list[dict], flops: list[dict], is_mine, team: dict | None,
                 team_players: list[dict], totals: dict | None, team_rows: int) -> dict:
    """Contenuto del widget, con ★ e blocco squadra riferiti alla squadra indicata."""
    lines = [widget_row(p, i, is_mine(p)) for i, p in enumerate(top, 1)]
    if flops:
        f = flops[0]
        lines.append(f"Flop: {f['short']} {f['team']}  {f['compact']}  {f['value']:+.2f}")
    if team_players:
        label = team["name"] if team else "La mia squadra"
        lines.append(f"{label}: {len(team_players)} in campo, valore {totals['value']:+.2f}")
    team_block = None
    if team or team_players:
        team_block = {
            "id": team["id"] if team else None,
            "name": team["name"] if team else "La mia squadra",
            "abbrev": team["abbrev"] if team else "",
            "played": len(team_players),
            "roster_size": team["roster_size"] if team else len(team_players),
            "value": f"{totals['value']:+.2f}" if totals else None,
            "vc": impact_color(totals["value"] / 3, scale=1.5) if totals else impact_color(0),
            "totals": ({**{k: totals[k] for k in ("pts", "reb", "ast", "stl", "blk", "tpm",
                                                   "fgm", "fga", "ftm", "fta")},
                        "s": {"fg": f"{totals['fg_pct'] * 100:.1f}" if totals["fg_pct"] is not None else "–",
                              "ft": f"{totals['ft_pct'] * 100:.1f}" if totals["ft_pct"] is not None else "–"},
                        "c": totals["c"], "rank": totals.get("rank"), "rank_of": totals.get("rank_of")}
                       if totals else None),
            "players": [wplayer(p, True) for p in team_players[:team_rows]],
        }
    updated = datetime.now(ZoneInfo("Europe/Rome")).strftime("%H:%M")
    # Tutto il widget in un solo testo: basta un elemento Testo in KWGT.
    rich = [f"[b]{title}[/b]  " + kc(f"agg. {updated}", MUTED)]
    rich += [rich_row(p, i, is_mine(p)) for i, p in enumerate(top, 1)]
    if flops:
        rich.append(rich_row(flops[0], "▼", is_mine(flops[0])))
    team_lines = rich_team(team, team_players, totals)
    if team_lines:
        rich.append("")
        rich += team_lines
    plain = [f"{title}  agg. {updated}"] + lines
    return {
        "title": title,
        "updated": updated,
        "rich": "\n".join(rich),
        "text": "\n".join(plain),
        "lines": lines,
        "top": [wplayer(p, is_mine(p)) for p in top],
        "flop": wplayer(flops[0], is_mine(flops[0])) if flops else None,
        "team": team_block,
        # compatibilità con la versione precedente
        "my_value": team_block["value"] if team_block else None,
        "my_count": len(team_players),
    }


def render_images(stem: Path, cfg: dict, ctx: dict) -> None:
    """PNG del widget in stile Nothing, una per sezione e tema:
    <stem>-top.png, <stem>-flop.png, <stem>-squadre.png, <stem>-settimana.png (scuro) e
    <stem>-<sezione>-light.png (chiaro). <stem>.png resta la sezione top (indirizzo di prima)."""
    try:
        import render_widget
    except ImportError:
        print("Pillow non installato: immagini del widget saltate", file=sys.stderr)
        return
    for theme in cfg.get("widget_images", ["dark", "light"]):
        suffix = "" if theme == "dark" else f"-{theme}"
        for section, _ in render_widget.SECTIONS:
            render_widget.render(stem.with_name(f"{stem.name}-{section}{suffix}.png"), theme,
                                 section, ctx)
        shutil.copyfile(stem.with_name(f"{stem.name}-top{suffix}.png"),
                        stem.with_name(f"{stem.name}{suffix}.png"))


def image_context(t: dict | None, *, is_mine, players: list[dict], totals: dict | None,
                  base: dict) -> dict:
    """Dati per le immagini riferiti a una squadra (t=None: lega non collegata)."""
    return {**base, "is_mine": is_mine,
            "team_id": t["id"] if t else None,
            "team_name": t["name"] if t else ("La mia squadra" if players else None),
            "team_played": len(players),
            "team_roster": t["roster_size"] if t else len(players),
            "team_value": totals["value"] if totals else None,
            "totals": totals,
            "market": (base.get("market_by_team") or {}).get(t["id"]) if t else None}


def widget_row(p: dict, idx: int, mine: bool | None = None) -> str:
    mine = p["mine"] if mine is None else mine
    tag = "★" if mine else ("+" if p["fa"] else " ")
    return f"{idx:>2} {tag} {p['short']} {p['team']}  {p['compact']}  {p['value']:+.2f}"


# ---------------------------------------------------------------- comandi

def collect_night(night: date, verbose: bool = True) -> tuple[list[dict], list[dict]]:
    games = fetch_games(night)
    rows: list[dict] = []
    for g in games:
        if not g["final"]:
            continue
        rows.extend(fetch_box(g, night))
        time.sleep(0.3)
    if verbose:
        done = sum(g["final"] for g in games)
        print(f"{night}: {done}/{len(games)} partite finite, {len(rows)} prestazioni")
    return games, rows


def cmd_run(args: argparse.Namespace) -> int:
    cfg = load_config()
    night = date.fromisoformat(args.date) if args.date else last_night_et()
    games, rows = collect_night(night)

    log = merge_log(read_log(), rows)
    write_log(log)
    baselines = compute_baselines(log, pool_size=cfg.get("pool_size", 150))
    BASELINES_FILE.write_text(json.dumps(baselines, indent=2), encoding="utf-8")

    season = night.year + 1 if night.month >= 8 else night.year
    league = None
    try:
        league = fetch_league(season)
    except RuntimeError as err:
        print(f"Attenzione: roster ESPN non disponibili ({err})", file=sys.stderr)

    my_names = {norm_name(n) for n in cfg.get("my_players", [])}
    my_ids = {str(i) for i in cfg.get("my_player_ids", [])}
    min_minutes = cfg.get("min_minutes", cfg.get("flop_min_minutes", 20))
    players = evaluate(rows, baselines, league, my_names, my_ids, min_minutes)

    # Top, flop e free agent: solo chi ha giocato almeno `min_minutes` minuti.
    qualified = [p for p in players if p["qualified"]]
    top_n = cfg.get("top_n", 15)
    flops = sorted((p for p in qualified if p["value"] < 0),
                   key=lambda p: p["value"])[: cfg.get("flop_n", 5)]
    mine = [p for p in players if p["mine"]]
    free_agents = [p for p in qualified if p["fa"]][: cfg.get("fa_n", 5)] if league else []

    finals = [g for g in games if g["final"]]
    widget_top = qualified[: cfg.get("widget_rows", 8)]
    widget_lines = [widget_row(p, i) for i, p in enumerate(widget_top, 1)]
    if flops:
        f = flops[0]
        widget_lines.append(f"Flop: {f['short']} {f['team']}  {f['compact']}  {f['value']:+.2f}")
    if mine:
        widget_lines.append(f"La mia squadra: {len(mine)} in campo, valore {team_totals(mine)['value']:+.2f}")

    # Tutte le squadre della lega, per poterle scegliere nella pagina.
    league_teams = []
    if league:
        use_abbrev = cfg.get("team_label", "name") == "abbrev"
        used_keys: set[str] = set()
        for t in sorted(league["teams"], key=lambda t: t["name"].lower()):
            tp = [p for p in players if p["fteam"] == t["id"]]
            # Chiave corta e sicura per gli indirizzi (es. "SBB"): è la voce della lista in KWGT.
            key = "".join(ch for ch in t["abbrev"].upper() if ch.isascii() and ch.isalnum()) or f"T{t['id']}"
            if key in used_keys:
                key = f"{key}{t['id']}"
            used_keys.add(key)
            league_teams.append({
                "id": t["id"],
                "key": key,
                "name": t["abbrev"] if use_abbrev else t["name"],
                "abbrev": t["abbrev"],
                "roster_size": t["roster_size"],
                "players": tp,
                "totals": team_totals(tp) if tp else None,
            })
        rank_league_categories(league_teams)

    # Settimana: matchup ufficiali ESPN e migliori giocatori da inizio settimana.
    matchups = None
    pro = None
    sp_night = None
    if league:
        try:
            pro = fetch_pro_schedule(season)
            sp_night = scoring_period_of(pro, {str(g["id"]) for g in games})
        except RuntimeError as err:
            print(f"Attenzione: calendario ESPN non disponibile ({err})", file=sys.stderr)
        try:
            matchups = fetch_matchups(season, night, sp_night)
        except (RuntimeError, KeyError, TypeError, ValueError, AttributeError) as err:
            print(f"Attenzione: matchup ESPN non disponibili ({err!r})", file=sys.stderr)
    if matchups:
        week_start = date.fromisoformat(matchups["start"])
        week_end = date.fromisoformat(matchups["end"])
    else:
        week_start, week_end = _week_bounds(night, None, None)
    week = week_players(log, week_start, night, baselines, league, my_names, my_ids)
    if not matchups and league_teams:
        matchups = estimate_matchups(week, league_teams, week_start, week_end)
    # Mercato: free agent consigliati per ogni squadra della lega.
    market: dict[int, dict] = {}
    if league and league.get("rosters"):
        form = player_form(log, baselines, night)
        schedule = team_games_ahead(pro, log, sp_night, night, week_end)
        if schedule:
            print(f"Calendario: {schedule['days']} giorni ({' / '.join(schedule['labels'])}), "
                  f"media {schedule['avg']:.1f} partite a squadra")
        zero_z = z_scores({k: 0 for k in INT_FIELDS}, baselines)
        profiles = team_profiles(form, league["rosters"], category_noise(log, baselines))
        free_agents = None
        try:
            free_agents = fetch_free_agents(season)
            print(f"Free agent ESPN: {len(free_agents)} (in waiver: "
                  f"{sum(1 for v in free_agents.values() if v['status'] == 'WAIVERS')}, "
                  f"centri: {sum(1 for v in free_agents.values() if v['pos'] == CENTER_POSITION)})")
        except (RuntimeError, KeyError, TypeError, ValueError, AttributeError) as err:
            print(f"Attenzione: lista free agent ESPN non disponibile ({err!r}): "
                  "consigli senza limite dei centri", file=sys.stderr)
        for t in league_teams:
            if t["id"] in profiles:
                market[t["id"]] = market_for_team(
                    t["id"], form, league, profiles[t["id"]], schedule,
                    free_agents=free_agents, max_centers=cfg.get("max_centers", 4), zero_z=zero_z)
        mine_market = market.get(league["my_team_id"])
        if mine_market:
            print(f"Centri in rosa: {mine_market['centers']}/{mine_market['max_centers']}")
            pr = mine_market["profile"]
            if "p_cat" in pr:
                print(f"Matchup: vittoria stimata {pr['p_win']:.0%}; per categoria " + ", ".join(
                    f"{c} {pr['p_cat'][c]:.0%} (peso {pr['weight'][c]})" for c in CATEGORIES))
            def gl(g):
                return f" {'+'.join(map(str, g))} partite" if g else ""
            print("Mercato:", "; ".join(
                f"{m['short']}{gl(m['games'])} al posto di {m['drop']['short']}{gl(m['drop']['games'])} "
                f"({m['gain']:+.2f})" for m in mine_market["picks"]) or "nessun consiglio")
    if matchups:
        by_id = {t["id"]: t for t in league_teams}
        for m in matchups["games"]:
            for side in (m["home"], m["away"]):
                if side and side["team_id"] in by_id:
                    side["key"] = by_id[side["team_id"]]["key"]
                    side["name"] = by_id[side["team_id"]]["name"]

    output = {
        "night": night.isoformat(),
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "games_final": len(finals),
        "games_total": len(games),
        "categories": [CAT_LABELS[c] for c in CATEGORIES],
        "baseline": {"source": baselines["source"], "players": baselines["players"]},
        "league_connected": league is not None,
        "my_team_name": (league["my_team"] if cfg.get("team_label", "name") != "abbrev"
                         else next((t["abbrev"] for t in league["teams"]
                                    if t["id"] == league["my_team_id"]), None)) if league else None,
        "default_team_id": league["my_team_id"] if league else None,
        "league_teams": league_teams,
        "min_minutes": min_minutes,
        "games": games,
        "top": qualified[:top_n],
        "flops": flops,
        "my_team": {"players": mine, "totals": team_totals(mine) if mine else None},
        "free_agents": free_agents,
        "week": {"start": week_start.isoformat(), "end": night.isoformat(),
                 "week_end": week_end.isoformat(), "players": week[: cfg.get("week_n", 25)]},
        "matchups": matchups,
        "market": {t["key"]: market[t["id"]] for t in league_teams if t["id"] in market},
        "all": players,
        "widget": {
            "title": f"Notte {night.strftime('%d/%m')} · {len(finals)} partite",
            "lines": widget_lines,
            "text": "\n".join(widget_lines),
        },
    }
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "nightly.json").write_text(json.dumps(output, ensure_ascii=False, indent=1),
                                          encoding="utf-8")
    # Widget: widget.json per la tua squadra, più un file per ogni squadra della lega,
    # così in KWGT la squadra si sceglie da un Global di tipo lista.
    title = output["widget"]["title"]
    team_rows = cfg.get("widget_team_rows", 6)
    default_team = next((t for t in league_teams if t["id"] == output["default_team_id"]), None)
    widget = build_widget(title, widget_top, flops, lambda p: p["mine"], default_team, mine,
                          team_totals(mine) if mine else None, team_rows)
    if default_team:   # totali con le posizioni nella lega
        widget = build_widget(title, widget_top, flops, lambda p: p["mine"], default_team,
                              default_team["players"], default_team["totals"], team_rows)
    (OUT_DIR / "widget.json").write_text(json.dumps(widget, ensure_ascii=False, indent=1),
                                         encoding="utf-8")
    img_base = {"night": night.isoformat(), "games": len(finals),
                "updated": datetime.now(ZoneInfo("Europe/Rome")).strftime("%H:%M"),
                "top": qualified[:12],
                "flops": sorted((p for p in qualified if p["value"] < 0), key=lambda p: p["value"])[:12],
                "team_keys": {t["id"]: t["key"] for t in league_teams} if league else None,
                "matchups": matchups,
                "market_by_team": market,
                "week": {"start": week_start.isoformat(), "end": night.isoformat(),
                         "players": week[:12]}}
    if default_team:
        render_images(OUT_DIR / "widget", cfg, image_context(
            default_team, is_mine=lambda p: p["mine"], players=default_team["players"],
            totals=default_team["totals"], base=img_base))
    else:
        render_images(OUT_DIR / "widget", cfg, image_context(
            None, is_mine=lambda p: p["mine"], players=mine,
            totals=team_totals(mine) if mine else None, base=img_base))

    wdir = OUT_DIR / "widget"
    wdir.mkdir(exist_ok=True)
    for old in [*wdir.glob("*.json"), *wdir.glob("*.png")]:
        old.unlink()
    base = site_url(cfg)
    index = []
    for t in league_teams:
        fname = f"widget/{t['key']}.json"
        w = build_widget(title, widget_top, flops, lambda p, tid=t["id"]: p["fteam"] == tid,
                         t, t["players"], t["totals"], team_rows)
        (OUT_DIR / fname).write_text(json.dumps(w, ensure_ascii=False, indent=1), encoding="utf-8")
        render_images(wdir / t["key"], cfg, image_context(
            t, is_mine=lambda p, tid=t["id"]: p["fteam"] == tid, players=t["players"],
            totals=t["totals"], base=img_base))
        index.append({"key": t["key"], "id": t["id"], "name": t["name"], "abbrev": t["abbrev"],
                      "mine": t["id"] == output["default_team_id"],
                      "file": fname, "url": (base + fname) if base else None,
                      "image": (f"{base}widget/{t['key']}.png") if base else None,
                      "images": ({sec: f"{base}widget/{t['key']}-{sec}.png"
                                  for sec in ("top", "flop", "squadre", "settimana", "mercato")}
                                 if base else None),
                      "page": (f"{base}?squadra={t['key']}") if base else None})
    (wdir / "teams.json").write_text(json.dumps({"site": base, "teams": index},
                                                ensure_ascii=False, indent=1), encoding="utf-8")
    archive = OUT_DIR / "nights"
    archive.mkdir(exist_ok=True)
    (archive / f"{night.isoformat()}.json").write_text(
        json.dumps({k: v for k, v in output.items() if k != "all"}, ensure_ascii=False),
        encoding="utf-8")

    print(output["widget"]["title"])
    print(output["widget"]["text"])
    return 0


def cmd_backfill(args: argparse.Namespace) -> int:
    start, end = date.fromisoformat(args.from_), date.fromisoformat(args.to)
    log = read_log()
    known_dates = {r["date"] for r in log}
    d = start
    while d <= end:
        if d.isoformat() in known_dates and not args.force:
            d += timedelta(days=1)
            continue
        try:
            _, rows = collect_night(d)
            log = merge_log(log, rows)
            write_log(log)
        except RuntimeError as err:
            print(f"{d}: errore, salto ({err})", file=sys.stderr)
        d += timedelta(days=1)
    b = compute_baselines(log)
    BASELINES_FILE.write_text(json.dumps(b, indent=2), encoding="utf-8")
    print(f"Storico: {len(log)} prestazioni; baseline da {b['source']} ({b['players']} giocatori)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    run = sub.add_parser("run", help="calcola la notte e scrive docs/nightly.json")
    run.add_argument("--date", help="data della notte (fuso USA/Eastern), YYYY-MM-DD")
    run.set_defaults(func=cmd_run)
    bf = sub.add_parser("backfill", help="scarica le notti passate per lo storico stagionale")
    bf.add_argument("--from", dest="from_", required=True)
    bf.add_argument("--to", required=True)
    bf.add_argument("--force", action="store_true", help="riscarica anche le date già presenti")
    bf.set_defaults(func=cmd_backfill)
    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
