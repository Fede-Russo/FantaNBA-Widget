#!/usr/bin/env python3
"""Analisi della rosa e del mercato, tenendo conto degli infortuni NBA.

Per ogni squadra della lega (in particolare la tua):
  1. legge rosa, free agent e waiver da ESPN Fantasy (stessi Secrets del widget);
  2. legge l'elenco infortuni ufficiale ESPN (stato e data di rientro stimata);
  3. per ogni giocatore misura il rendimento CON e SENZA i compagni di squadra NBA oggi
     infortunati: se un giocatore rende di più perché manca una stella, la sua resa attuale
     dura solo fino al rientro della stella (es. Dosunmu senza Edwards);
  4. proietta il valore a partita sulle prossime `--giorni` (default 21): forma attuale finché il
     compagno è fuori, resa "con lui" dopo il rientro, e partite perse per i propri infortuni;
  5. propone gli scambi con i free agent (guadagno pesato sulle categorie che servono alla squadra
     e sulle partite che i due giocatori hanno nel resto della settimana e nelle due successive,
     limite dei centri, waiver segnalati).

Risultati: docs/analisi.html (la tua squadra), docs/analisi/<SIGLA>.html, docs/analisi.json,
e un riepilogo nel log. Uso:

  python analisi_squadra.py                 # dopo `fanta_nightly.py run`, con i Secrets ESPN
  python analisi_squadra.py --squadra AZZ --giorni 28
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
from datetime import date, datetime, timedelta

import fanta_nightly as fn

ESPN_INJURIES = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/injuries"
CATS = fn.CATEGORIES
LABEL = {"pts": "PTS", "reb": "REB", "ast": "AST", "stl": "STL", "blk": "BLK", "tpm": "3PM",
         "fg": "FG%", "ft": "FT%"}
SHRINK = 3            # partite "virtuali" di media stagionale per stabilizzare campioni piccoli
MIN_SPLIT = 3         # partite minime con e senza il compagno per fidarsi del confronto
KEY_MINUTES = 24      # un compagno conta se gioca almeno tanti minuti di media
NO_DATE_DAYS = 21     # infortunio senza data di rientro: lo si considera lungo


# ---------------------------------------------------------------- infortuni

def fetch_injuries() -> dict[str, dict]:
    """Infortunati NBA: id ESPN -> stato, data di rientro stimata, tipo e commento."""
    data = fn.http_json(ESPN_INJURIES)
    out = {}
    for team in data.get("injuries", []):
        for item in team.get("injuries", []):
            ath = item.get("athlete") or {}
            pid = None
            for link in ath.get("links", []):
                m = re.search(r"/id/(\d+)", link.get("href", ""))
                if m:
                    pid = m.group(1)
                    break
            if not pid:
                continue
            det = item.get("details") or {}
            ret = det.get("returnDate")
            out[pid] = {
                "name": ath.get("displayName", ""),
                "team": (ath.get("team") or {}).get("abbreviation", ""),
                "status": item.get("status", ""),                  # Out, Day-To-Day, Suspension
                "return": ret[:10] if ret else None,
                "type": " ".join(x for x in (det.get("type"), det.get("detail")) if x),
                "comment": item.get("shortComment", ""),
            }
    return out


def days_until(iso: str | None, today: date) -> int | None:
    if not iso:
        return None
    return max(0, (date.fromisoformat(iso) - today).days)


def availability(inj: dict | None, today: date, horizon: int) -> float:
    """Quota delle prossime `horizon` giornate in cui il giocatore dovrebbe esserci."""
    if not inj:
        return 1.0
    st = inj["status"].lower()
    if st.startswith("day"):
        return 0.9
    d = days_until(inj["return"], today)
    if d is None:
        d = NO_DATE_DAYS if st.startswith("out") else 7
    return max(0.0, 1 - d / horizon)


# ---------------------------------------------------------------- con / senza compagni

def _avg_z(rows: list[dict], b: dict) -> dict:
    z = {c: 0.0 for c in CATS}
    for r in rows:
        for c, v in fn.z_scores(r, b).items():
            z[c] += v
    return {c: v / len(rows) for c, v in z.items()} if rows else z


def _value(z: dict) -> float:
    return sum(z.values()) / len(z)


class History:
    """Storico organizzato per giocatore e per partita."""

    def __init__(self, log: list[dict], b: dict):
        self.b = b
        self.rows: dict[str, list[dict]] = {}
        for r in sorted(log, key=lambda r: r["date"]):
            self.rows.setdefault(str(r["player_id"]), []).append(r)
        self.games = {pid: {r["game_id"] for r in rs} for pid, rs in self.rows.items()}

    def team(self, pid: str) -> str | None:
        rs = self.rows.get(pid)
        return rs[-1]["team"] if rs else None

    def avg(self, pid: str, key: str) -> float:
        rs = self.rows.get(pid) or []
        return sum(r[key] for r in rs) / len(rs) if rs else 0.0

    def key_out_teammates(self, team: str, injuries: dict, exclude: str) -> list[str]:
        """Compagni della stessa squadra NBA oggi fuori (Out/Suspension) e importanti."""
        out = []
        for pid, inj in injuries.items():
            if pid == exclude or inj["status"].lower().startswith("day"):
                continue
            rs = self.rows.get(pid)
            if not rs or self.team(pid) != team or len(rs) < 3:
                continue
            if self.avg(pid, "min") >= KEY_MINUTES or self.avg(pid, "fga") >= 12:
                out.append(pid)
        return out

    def split(self, pid: str, mate: str) -> dict | None:
        """Rendimento di `pid` (con la squadra attuale) con e senza `mate` in campo."""
        team = self.team(pid)
        rows = [r for r in self.rows.get(pid, []) if r["team"] == team]
        with_ = [r for r in rows if r["game_id"] in self.games.get(mate, set())]
        without = [r for r in rows if r["game_id"] not in self.games.get(mate, set())]
        if len(with_) < MIN_SPLIT or len(without) < MIN_SPLIT:
            return None
        season = _avg_z(rows, self.b)
        zw, zo = _avg_z(with_, self.b), _avg_z(without, self.b)
        n = len(with_)
        zw_shrunk = {c: (n * zw[c] + SHRINK * season[c]) / (n + SHRINK) for c in CATS}
        return {"with_n": len(with_), "without_n": len(without),
                "with_z": zw_shrunk, "with_value": _value(zw_shrunk), "with_value_raw": _value(zw),
                "without_value": _value(zo),
                "with_min": sum(r["min"] for r in with_) / len(with_),
                "without_min": sum(r["min"] for r in without) / len(without)}


# ---------------------------------------------------------------- proiezione

def project(pid: str, form: dict, hist: History, injuries: dict, today: date, horizon: int,
            zero_z: dict) -> dict | None:
    """Valore atteso a partita sulle prossime `horizon` giornate, con le note che lo spiegano."""
    f = form.get(pid)
    if not f:
        return None
    z_now = dict(f["z"])
    notes, context = [], None
    team = hist.team(pid)
    if team:
        best = None
        for mate in hist.key_out_teammates(team, injuries, pid):
            sp = hist.split(pid, mate)
            if not sp:
                continue
            delta = sp["without_value"] - sp["with_value"]
            if abs(delta) >= 0.1 and (best is None or abs(delta) > abs(best[1])):
                best = (mate, delta, sp)
        if best:
            mate, delta, sp = best
            inj = injuries[mate]
            d = days_until(inj["return"], today)
            out_share = min(1.0, (d if d is not None else NO_DATE_DAYS) / horizon)
            z_proj = {c: out_share * z_now[c] + (1 - out_share) * sp["with_z"][c] for c in CATS}
            when = f"rientro stimato {inj['return'][8:10]}/{inj['return'][5:7]}" if inj["return"] \
                else "rientro senza data"
            mate_name = hist.rows[mate][-1]["short"]
            verb = "rende di più" if delta > 0 else "rende di meno"
            notes.append(
                f"{verb} senza {mate_name} ({inj['status'].upper()}, {when}): "
                f"{sp['without_value']:+.2f} a partita in {sp['without_n']} gare senza di lui, "
                f"{sp['with_value_raw']:+.2f} in {sp['with_n']} con lui "
                f"({sp['without_min']:.0f} contro {sp['with_min']:.0f} minuti).")
            context = {"mate": mate_name, "mate_status": inj["status"], "mate_return": inj["return"],
                       "delta": round(delta, 2), "with": round(sp["with_value_raw"], 2),
                       "without": round(sp["without_value"], 2),
                       "with_n": sp["with_n"], "without_n": sp["without_n"]}
            z_now = z_proj
    # minuti in crescita o in calo
    rec, sea = f["recent"], f["season"]
    if rec and rec["gp"] >= 3 and abs(rec["min"] - sea["min"]) >= 4:
        trend = "in crescita" if rec["min"] > sea["min"] else "in calo"
        notes.append(f"minuti {trend}: {rec['min']:.0f} negli ultimi 14 giorni, {sea['min']:.0f} in stagione.")
    # propri infortuni: le partite saltate valgono come una mezza serata a zero
    own = injuries.get(pid)
    a = availability(own, today, horizon)
    if own:
        when = f", rientro stimato {own['return'][8:10]}/{own['return'][5:7]}" if own["return"] else ""
        notes.insert(0, f"{own['status'].upper()}{' (' + own['type'] + ')' if own['type'] else ''}{when}.")
    z_h = {c: a * z_now[c] + (1 - a) * 0.5 * zero_z[c] for c in CATS}
    return {"z": z_h, "value": _value(z_h), "value_now": f["value"], "availability": round(a, 2),
            "notes": notes, "context": context, "injury": own}


# ---------------------------------------------------------------- analisi di una squadra

def analyse_team(tid: int, league: dict, form: dict, hist: History, injuries: dict,
                 free_agents: dict | None, profile: dict, schedule: dict | None, today: date,
                 horizon: int, max_centers: int, zero_z: dict) -> dict:
    w = profile["weight"]
    sched = (schedule or {}).get("teams", {})
    g_avg = (schedule or {}).get("avg")
    roster = league["rosters"].get(tid, [])
    centers = sum(1 for p in roster if p.get("pos") == fn.CENTER_POSITION)

    def info(pid, name_hint=""):
        f = form.get(pid)
        return {"player_id": pid, "name": f["name"] if f else name_hint,
                "short": f["short"] if f else name_hint, "team": f["team"] if f else ""}

    mine = []
    for p in roster:
        pr = project(p["pid"], form, hist, injuries, today, horizon, zero_z)
        mine.append({**info(p["pid"], p["name"]), "pos_c": p.get("pos") == fn.CENTER_POSITION,
                     "ir": p["slot"] == fn.IR_SLOT, "espn_injury": p.get("injury"),
                     "games": sched.get(form[p["pid"]]["team"]) if p["pid"] in form else None,
                     "proj": pr})
    # free agent candidati
    fas = []
    for pid, f in form.items():
        if pid in league["rostered"]:
            continue
        rec = f["recent"]
        if not rec or rec["gp"] < 2 or rec["min"] < 15:
            continue
        fa = (free_agents or {}).get(pid)
        if free_agents is not None and fa is None:
            continue
        pr = project(pid, form, hist, injuries, today, horizon, zero_z)
        if pr and pr["availability"] > 0.3:
            fas.append({**info(pid), "proj": pr, "pos_c": bool(fa and fa["pos"] == fn.CENTER_POSITION),
                        "waivers": bool(fa and fa["status"] == "WAIVERS"),
                        "games": sched.get(f["team"])})

    def gain(fa, d):
        return fn.schedule_gain(w, fa["proj"]["z"], d["proj"]["z"], zero_z,
                                sum(fa["games"]) if fa["games"] is not None else None,
                                sum(d["games"]) if d["games"] is not None else None, g_avg)

    droppable = [m for m in mine if m["proj"] and not m["ir"]]
    moves = []
    for fa in fas:
        options = []
        for d in droppable:
            if fa["pos_c"] and centers - d["pos_c"] + 1 > max_centers:
                continue
            options.append((gain(fa, d), d))
        options.sort(key=lambda x: -x[0])
        if options and options[0][0] > 0:
            g, d = options[0]
            delta = {c: round(fa["proj"]["z"][c] - d["proj"]["z"][c], 2) for c in CATS}
            moves.append({"fa": fa, "drop": d, "gain": round(g, 2), "delta": delta,
                          "alternatives": [{"short": o[1]["short"], "gain": round(o[0], 2)}
                                           for o in options[1:3] if o[0] > 0]})
    moves.sort(key=lambda m: -m["gain"])
    # per ogni tuo giocatore: il miglior free agent che lo sostituirebbe
    for m in mine:
        best = None
        if m["proj"] and not m["ir"]:
            for fa in fas:
                if fa["pos_c"] and centers - m["pos_c"] + 1 > max_centers:
                    continue
                g = gain(fa, m)
                if best is None or g > best[0]:
                    best = (g, fa)
        m["best_fa"] = {"short": best[1]["short"], "team": best[1]["team"], "gain": round(best[0], 2)} \
            if best else None
    mine.sort(key=lambda m: -(m["proj"]["value"] if m["proj"] else -9))
    watch = sorted((fa for fa in fas if fa["proj"]["context"]),
                   key=lambda fa: -abs(fa["proj"]["context"]["delta"]))[:8]
    return {"team_id": tid, "profile": profile, "centers": centers, "max_centers": max_centers,
            "roster": mine, "moves": moves[:10], "watch": watch,
            "games_labels": (schedule or {}).get("labels"), "games_days": (schedule or {}).get("days")}


# ---------------------------------------------------------------- uscite

def _fmt(v: float) -> str:
    return f"{v:+.2f}"


def _cats(delta: dict) -> str:
    pos = sorted((kv for kv in delta.items() if kv[1] >= 0.2), key=lambda kv: -kv[1])[:3]
    neg = sorted((kv for kv in delta.items() if kv[1] <= -0.3), key=lambda kv: kv[1])[:2]
    return " ".join([f"+{LABEL[k]}" for k, _ in pos] + [f"-{LABEL[k]}" for k, _ in neg])


def text_report(team_name: str, a: dict, horizon: int) -> str:
    out = [f"== Analisi {team_name} (prossimi {horizon} giorni) · centri {a['centers']}/{a['max_centers']}"
           + (f" · partite contate: {_glabel(a)}" if a.get("games_labels") else "")]
    out.append("Rosa (valore atteso a partita · ora):")
    for m in a["roster"]:
        p = m["proj"]
        if not p:
            out.append(f"  {m['short']:22} nessuna partita nello storico")
            continue
        alt = f" · miglior FA al suo posto: {m['best_fa']['short']} ({_fmt(m['best_fa']['gain'])})" \
            if m.get("best_fa") else ""
        out.append(f"  {m['short']:22} {_fmt(p['value'])} · ora {_fmt(p['value_now'])}{alt}")
        for n in p["notes"]:
            out.append(f"      - {n}")
    out.append("Mosse consigliate:")
    for mv in a["moves"][:6]:
        alts = ", ".join(f"{x['short']} {_fmt(x['gain'])}" for x in mv["alternatives"])
        gm = (f" · partite {_gfmt(mv['fa']['games'])} contro {_gfmt(mv['drop']['games'])}"
              if mv["fa"].get("games") is not None and mv["drop"].get("games") is not None else "")
        out.append(f"  {mv['fa']['short']} ({mv['fa']['team']}{', C' if mv['fa']['pos_c'] else ''}"
                   f"{', WAIVER' if mv['fa']['waivers'] else ''}) al posto di {mv['drop']['short']}: "
                   f"{_fmt(mv['gain'])} {_cats(mv['delta'])}{gm}" + (f" · in alternativa: {alts}" if alts else ""))
        for n in mv["fa"]["proj"]["notes"]:
            out.append(f"      - {n}")
    return "\n".join(out)


CSS = """
body{background:#101010;color:#eee;font:15px/1.45 -apple-system,Roboto,sans-serif;margin:0;padding:16px;max-width:760px}
h1{font-size:22px;margin:0 0 4px}h2{font-size:15px;letter-spacing:.08em;text-transform:uppercase;color:#d71921;margin:26px 0 8px}
.sub{color:#8c8c8c;font-size:13px}.card{background:#1b1b1b;border-radius:16px;padding:12px 14px;margin:8px 0}
.row{display:flex;justify-content:space-between;gap:8px;align-items:baseline}.name{font-weight:600}
.v{font-variant-numeric:tabular-nums;font-weight:700}.pos{color:#fff}.neg{color:#f03438}.mut{color:#8c8c8c}
.note{color:#bdbdbd;font-size:13px;margin-top:4px}.tag{font-size:11px;border:1px solid #444;border-radius:8px;padding:1px 6px;margin-left:6px;color:#bbb}
.red{border-color:#d71921;color:#ff5a5f}.cats{font-size:13px;margin-top:4px}
table{border-collapse:collapse;width:100%;font-size:13px}td,th{padding:4px 2px;text-align:center}th{color:#8c8c8c;font-weight:400}
.t8{font-size:11.5px}.t8 td,.t8 th{padding:4px 1px}
"""


def _cls(v: float) -> str:
    return "pos" if v >= 0.05 else "neg" if v <= -0.05 else "mut"


def _gfmt(g: list[int] | None) -> str:
    return f"{sum(g)} ({'+'.join(map(str, g))})" if g else "–"


def _glabel(a: dict) -> str:
    labels = a.get("games_labels") or []
    names = {"SETT.": "resto della settimana", "+1": "prossima", "+2": "quella dopo"}
    return " + ".join(names.get(x, x) for x in labels) or "prossime settimane"


def html_report(team_name: str, a: dict, horizon: int, night: str, generated: str, others: list) -> str:
    e = html.escape
    prof = a["profile"]
    top_w = [k for k in sorted(prof["weight"], key=lambda k: -prof["weight"][k])[:3]
             if prof["weight"][k] >= 1.1 and (prof.get("status") or {}).get(k, "bilico") == "bilico"]
    h = [f"<!doctype html><html lang=it><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
         f"<title>Analisi · {e(team_name)}</title><style>{CSS}</style><body>",
         f"<h1>{e(team_name)}</h1><div class=sub>Dati fino alla notte del {night[8:10]}/{night[5:7]} · "
         f"proiezione sui prossimi {horizon} giorni · aggiornato {e(generated)}</div>"]
    order = ("pts", "reb", "ast", "tpm", "stl", "blk", "fg", "ft")
    pc, st = prof.get("p_cat"), prof.get("status") or {}
    rows = ["<tr><th></th>" + "".join(f"<th>{LABEL[c]}</th>" for c in order) + "</tr>",
            "<tr><th>pos.</th>" + "".join(f"<td>{prof['rank'][c]}°</td>" for c in order) + "</tr>"]
    if pc:
        rows.append("<tr><th>vinta</th>" + "".join(
            f"<td class='{'mut' if st.get(c) == 'punt' else _cls(pc[c] - 0.5)}'><b>{pc[c] * 100:.0f}%</b></td>"
            for c in order) + "</tr>")
        rows.append("<tr><th>stato</th>" + "".join(
            f"<td class='{'neg' if c in top_w else 'mut'}'>{st.get(c, '')}</td>" for c in order) + "</tr>")
        rows.append("<tr><th>peso</th>" + "".join(f"<td class=mut>{prof['weight'][c]}</td>" for c in order) + "</tr>")
    intro = (f"Probabilità stimata di vincere il matchup (almeno 5 categorie su 8) contro una squadra "
             f"della lega: <b>{prof['p_win'] * 100:.0f}%</b>. " if pc else "")
    h.append("<h2>Strategia 5 su 8</h2><div class=card><div style='overflow-x:auto'><table class=t8>"
             + "".join(rows) + "</table></div>"
             f"<div class=note>{intro}I consigli puntano sulle categorie <b>in bilico</b> (in rosso le "
             "tre con più peso), proteggono quelle <b>sicure</b> e ignorano quelle <b>punt</b>, già perse in "
             "partenza: lì un free agent può anche peggiorare le cose senza danni. "
             f"Centri in rosa: {a['centers']}/{a['max_centers']}.</div></div>")
    h.append("<h2>Mosse consigliate</h2>")
    if a.get("games_labels"):
        h.append(f"<div class=note>Partite contate: {e(_glabel(a))} ({a['games_days']} giorni), "
                 "tra parentesi settimana per settimana.</div>")
    if not a["moves"]:
        h.append("<div class=card mut>Nessun free agent migliora la squadra.</div>")
    for mv in a["moves"][:8]:
        fa, d = mv["fa"], mv["drop"]
        tags = (" <span class=tag>C</span>" if fa["pos_c"] else "") + \
               (" <span class='tag red'>WAIVER</span>" if fa["waivers"] else "")
        alts = ", ".join(f"{e(x['short'])} {_fmt(x['gain'])}" for x in mv["alternatives"])
        gl = (f"<div class=note>Partite: {e(fa['short'])} <b>{_gfmt(fa['games'])}</b>, "
              f"{e(d['short'])} <b>{_gfmt(d['games'])}</b></div>"
              if fa.get("games") is not None and d.get("games") is not None else "")
        h.append(f"<div class=card><div class=row><span><span class=name>{e(fa['short'])}</span> "
                 f"<span class=mut>{e(fa['team'])}</span>{tags}</span>"
                 f"<span class='v {_cls(mv['gain'])}'>{_fmt(mv['gain'])}</span></div>"
                 f"<div class=cats>al posto di <b>{e(d['short'])}</b> · {e(_cats(mv['delta']))}</div>{gl}"
                 + (f"<div class=note>In alternativa al posto di: {alts}</div>" if alts else "")
                 + "".join(f"<div class=note>• {e(n)}</div>" for n in fa["proj"]["notes"]) + "</div>")
    h.append("<h2>La tua rosa</h2>")
    for m in a["roster"]:
        p = m["proj"]
        tags = (" <span class=tag>C</span>" if m["pos_c"] else "") + (" <span class=tag>IR</span>" if m["ir"] else "")
        if not p:
            h.append(f"<div class=card><span class=name>{e(m['short'] or m['name'])}</span>{tags}"
                     f"<div class=note>Nessuna partita nello storico.</div></div>")
            continue
        best = m.get("best_fa")
        h.append(f"<div class=card><div class=row><span><span class=name>{e(m['short'])}</span> "
                 f"<span class=mut>{e(m['team'])}</span>{tags}</span>"
                 f"<span><span class='v {_cls(p['value'])}'>{_fmt(p['value'])}</span> "
                 f"<span class=mut>ora {_fmt(p['value_now'])}</span></span></div>"
                 + "".join(f"<div class=note>• {e(n)}</div>" for n in p["notes"])
                 + (f"<div class=note>Partite: <b>{_gfmt(m['games'])}</b></div>"
                    if m.get("games") is not None and not m["ir"] else "")
                 + (f"<div class=note>Miglior free agent al suo posto: {e(best['short'])} ({e(best['team'])}) "
                    f"<span class='{_cls(best['gain'])}'>{_fmt(best['gain'])}</span></div>" if best else "")
                 + "</div>")
    if a["watch"]:
        h.append("<h2>Free agent legati agli infortuni</h2>")
        for fa in a["watch"]:
            p = fa["proj"]
            h.append(f"<div class=card><div class=row><span><span class=name>{e(fa['short'])}</span> "
                     f"<span class=mut>{e(fa['team'])}</span></span>"
                     f"<span class='v {_cls(p['value'])}'>{_fmt(p['value'])}</span></div>"
                     + "".join(f"<div class=note>• {e(n)}</div>" for n in p["notes"]) + "</div>")
    h.append("<h2>Come leggere</h2><div class='card note'>Valore = media degli impatti nelle 8 categorie "
             "per partita (0 ≈ giocatore medio tra i 150 più utili). Il primo numero è il valore atteso "
             f"nei prossimi {horizon} giorni: tiene conto della data di rientro stimata da ESPN per gli "
             "infortunati (la propria e quella dei compagni) e di come cambia il rendimento quando un "
             "compagno importante è assente. «ora» è la forma attuale (60% ultimi 14 giorni, 40% stagione). "
             "Il guadagno delle mosse è pesato sulle categorie che servono alla squadra e tiene conto delle "
             "partite che i due giocatori hanno nel resto della settimana e nelle due successive: ogni "
             "partita in più o in meno della media conta per metà, perché nelle serate piene non tutti "
             "entrano in formazione. Le date di rientro "
             "ESPN sono stime e spesso slittano.</div>")
    if others:
        h.append("<h2>Altre squadre</h2><div class=card>" + " · ".join(
            f"<a style='color:#ddd' href='{e(href)}'>{e(k)}</a>" for k, href in others) + "</div>")
    h.append("</body></html>")
    return "\n".join(h)


# ---------------------------------------------------------------- main

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--squadra", help="sigla della squadra da riassumere nel log (default: la tua)")
    ap.add_argument("--giorni", type=int, default=None, help="orizzonte della proiezione (default 21)")
    args = ap.parse_args()
    cfg = fn.load_config()
    horizon = args.giorni or cfg.get("analysis_days", 21)
    log = fn.read_log()
    if not log:
        print("Storico vuoto: lancia prima fanta_nightly.py", file=sys.stderr)
        return 1
    night = date.fromisoformat(max(r["date"] for r in log))
    today = datetime.now(fn.ET).date()
    season = night.year + 1 if night.month >= 8 else night.year
    b = json.loads(fn.BASELINES_FILE.read_text()) if fn.BASELINES_FILE.exists() else fn.compute_baselines(log)
    league = fn.fetch_league(season)
    if not league:
        print("Lega ESPN non collegata (servono ESPN_LEAGUE_ID, ESPN_S2, ESPN_SWID)", file=sys.stderr)
        return 0
    injuries = {}
    try:
        injuries = fetch_injuries()
    except RuntimeError as err:
        print(f"Attenzione: elenco infortuni non disponibile ({err})", file=sys.stderr)
    free_agents = None
    try:
        free_agents = fn.fetch_free_agents(season)
    except (RuntimeError, KeyError, TypeError, ValueError, AttributeError) as err:
        print(f"Attenzione: free agent ESPN non disponibili ({err!r})", file=sys.stderr)
    schedule = None
    try:
        pro = fn.fetch_pro_schedule(season)
        sp = fn.scoring_period_of(pro, {r["game_id"] for r in log if r["date"] == night.isoformat()})
        schedule = fn.team_games_ahead(pro, log, sp, night, fn._week_bounds(night)[1])
    except RuntimeError as err:
        print(f"Attenzione: calendario ESPN non disponibile ({err})", file=sys.stderr)

    form = fn.player_form(log, b, night)
    hist = History(log, b)
    profiles = fn.team_profiles(form, league["rosters"], fn.category_noise(log, b))
    zero = {k: 0 for k in fn.INT_FIELDS}
    zero_z = fn.z_scores(zero, b)
    max_c = cfg.get("max_centers", 4)
    keys = {}
    for t in sorted(league["teams"], key=lambda t: t["name"].lower()):
        k = "".join(ch for ch in t["abbrev"].upper() if ch.isascii() and ch.isalnum()) or f"T{t['id']}"
        keys[t["id"]] = k if k not in keys.values() else f"{k}{t['id']}"
    print(f"Infortuni ESPN: {len(injuries)} giocatori; free agent: "
          f"{len(free_agents) if free_agents is not None else 'n.d.'}; orizzonte {horizon} giorni")

    generated = datetime.now(fn.ZoneInfo("Europe/Rome")).strftime("%d/%m %H:%M")
    outdir = fn.OUT_DIR / "analisi"
    outdir.mkdir(parents=True, exist_ok=True)
    for old in outdir.glob("*.html"):
        old.unlink()
    names = {t["id"]: t["name"] for t in league["teams"]}
    results = {}
    for tid, key in keys.items():
        if tid not in profiles:
            continue
        results[tid] = analyse_team(tid, league, form, hist, injuries, free_agents, profiles[tid],
                                    schedule, today, horizon, max_c, zero_z)
    for tid, a in results.items():
        others = [(keys[o], f"{keys[o]}.html") for o in results if o != tid]
        (outdir / f"{keys[tid]}.html").write_text(
            html_report(names[tid], a, horizon, night.isoformat(), generated, others), encoding="utf-8")
    mine = league["my_team_id"]
    if mine in results:
        others = [(keys[o], f"analisi/{keys[o]}.html") for o in results if o != mine]
        (fn.OUT_DIR / "analisi.html").write_text(
            html_report(names[mine], results[mine], horizon, night.isoformat(), generated, others),
            encoding="utf-8")

    def slim(a):
        def pl(m):
            p = m.get("proj") or {}
            return {k: m.get(k) for k in ("short", "team", "pos_c", "games", "best_fa", "waivers", "ir")} | {
                "value": round(p["value"], 2) if p else None, "value_now": round(p["value_now"], 2) if p else None,
                "availability": p.get("availability"), "notes": p.get("notes", []), "context": p.get("context")}
        return {"centers": a["centers"], "max_centers": a["max_centers"], "profile": a["profile"],
                "games_labels": a["games_labels"], "games_days": a["games_days"],
                "roster": [pl(m) for m in a["roster"]],
                "moves": [{"fa": pl(mv["fa"]), "drop": mv["drop"]["short"], "gain": mv["gain"],
                           "delta": mv["delta"], "alternatives": mv["alternatives"]} for mv in a["moves"]],
                "watch": [pl(fa) for fa in a["watch"]]}
    (fn.OUT_DIR / "analisi.json").write_text(json.dumps(
        {"night": night.isoformat(), "horizon": horizon, "generated": generated,
         "teams": {keys[t]: slim(a) for t, a in results.items()}}, ensure_ascii=False, indent=1),
        encoding="utf-8")

    want = args.squadra.upper() if args.squadra else None
    tid = next((t for t, k in keys.items() if k == want), mine) if want else mine
    if tid in results:
        print(text_report(names[tid], results[tid], horizon))
    return 0


if __name__ == "__main__":
    sys.exit(main())
