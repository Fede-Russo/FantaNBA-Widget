"""Disegna il widget come immagini PNG in stile Nothing (card scura o chiara, font dot-matrix).

Una immagine per sezione, tutte della stessa altezza, così in KWGT si passa dall'una all'altra
con un tocco senza che il widget cambi dimensione:
  top        migliori della notte e totali della squadra scelta
  flop       peggiori della notte
  squadre    matchup ufficiali ESPN della settimana, categoria per categoria
  settimana  migliori giocatori da inizio settimana (somma dei valori)
  mercato    free agent consigliati per la squadra scelta e chi tagliare

Richiede Pillow. Font: Doto e Space Mono (SIL Open Font License, cartella fonts/).
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

FONTS = Path(__file__).resolve().parent / "fonts"

THEMES = {
    "dark": {"bg": (16, 16, 16), "fg": (255, 255, 255), "muted": (140, 140, 140),
             "dim": (64, 64, 64), "neutral": (128, 128, 128), "neg": (240, 52, 56),
             "accent": (215, 25, 33)},
    "light": {"bg": (242, 242, 242), "fg": (0, 0, 0), "muted": (105, 105, 105),
              "dim": (196, 196, 196), "neutral": (138, 138, 138), "neg": (215, 25, 33),
              "accent": (215, 25, 33)},
}

SECTIONS = [("top", "TOP"), ("flop", "FLOP"), ("squadre", "SQUADRE"), ("settimana", "SETTIMANA"),
            ("mercato", "MERCATO")]

W = 1080          # larghezza in pixel (piena larghezza di un telefono: resta nitida)
H = 984           # altezza fissa, uguale per tutte le sezioni
PAD = 44
RADIUS = 56
ROW_H = 54
Y_TABS = 212      # riga con le sezioni
Y_COLS = 270      # intestazione delle colonne
Y_ROWS = 292      # sopra la prima riga
BOTTOM = H - 50   # ultima riga utile
TOP_ROWS = 8      # righe della top quando sotto c'è il blocco squadra
LIST_ROWS = 12    # righe di flop e settimana

# colonne statistiche dei giocatori: (chiave, etichetta, larghezza)
COLS = [("pts", "PTS", 60), ("reb", "REB", 60), ("ast", "AST", 60), ("stl", "STL", 50),
        ("blk", "BLK", 50), ("tpm", "3PM", 56), ("fg", "FG", 100), ("ft", "FT", 88)]
NAME_CHARS = 12
X_NAME = PAD + 70
X_TEAM = X_NAME + 204      # squadra fantasy (sigla) o FA
X_STATS = X_TEAM + 62

# colonne dei totali di squadra nei matchup
TCOLS = [("pts", "PTS", 78), ("reb", "REB", 66), ("ast", "AST", 66), ("stl", "STL", 56),
         ("blk", "BLK", 56), ("tpm", "3PM", 60), ("fg", "FG%", 80), ("ft", "FT%", 80)]
X_T0 = W - PAD - 136 - sum(w for _, _, w in TCOLS)


def _font(name: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONTS / f"{name}.ttf"), size)


def _fonts() -> dict:
    return {"big": _font("Doto-Black", 74), "value": _font("Doto-Black", 34),
            "teamval": _font("Doto-Black", 58),
            "row": _font("SpaceMono-Regular", 26), "name": _font("SpaceMono-Regular", 26),
            "key": _font("SpaceMono-Bold", 26), "tag": _font("SpaceMono-Bold", 22),
            "avg": _font("SpaceMono-Regular", 24),
            "small": _font("SpaceMono-Regular", 21), "smallb": _font("SpaceMono-Bold", 21),
            "cell": _font("SpaceMono-Bold", 30)}


def _lerp(a, b, t):
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def impact(z: float, th: dict, scale: float = 2.5):
    """Palette Nothing: grigio = neutro, sempre più bianco (o nero) se positivo, rosso se negativo."""
    t = max(-1.0, min(1.0, z / scale))
    a = abs(t) ** 0.8
    return _lerp(th["neutral"], th["fg"] if t >= 0 else th["neg"], a)


def rank_impact(r: int, n: int, th: dict):
    """Colore per una posizione in classifica: 1° = pieno, ultimo = rosso."""
    if not r or not n or n < 2:
        return th["neutral"]
    return impact((1 - 2 * (r - 1) / (n - 1)) * 2.5, th)


def _dotted(d: ImageDraw.ImageDraw, y: int, th: dict, x0: int = PAD, x1: int = W - PAD):
    for x in range(x0, x1, 12):
        d.ellipse((x, y - 2, x + 4, y + 2), fill=th["dim"])


def _text(d, xy, s, font, fill, anchor="ls"):
    d.text(xy, s, font=font, fill=fill, anchor=anchor)


def _fit(s: str, font, width: float) -> str:
    """Tronca il testo (con un punto finale) finché sta nella larghezza."""
    if font.getlength(s) <= width:
        return s
    while s and font.getlength(s + ".") > width:
        s = s[:-1]
    return s.rstrip() + "."


def _dotnum(d, x_right, y, s, font, fill):
    """Numero in Doto allineato a destra, con il punto decimale come singolo puntino
    (il punto del font è una crocetta di 5 punti e si legge male)."""
    if "." not in s:
        d.text((x_right, y), s, font=font, fill=fill, anchor="rs")
        return
    whole, dec = s.split(".", 1)
    unit = font.size * 0.1
    gap = unit * 2.4
    wdec = font.getlength(dec)
    d.text((x_right, y), dec, font=font, fill=fill, anchor="rs")
    cx = x_right - wdec - gap / 2
    d.rounded_rectangle((cx - unit / 2, y - unit, cx + unit / 2, y), radius=unit * 0.3, fill=fill)
    d.text((x_right - wdec - gap, y), whole, font=font, fill=fill, anchor="rs")


def _surname(p: dict) -> str:
    return p["short"].split(". ", 1)[-1].upper()


def _display_name(p: dict, dup_surnames, chars: int = NAME_CHARS) -> str:
    """Cognome; se in lista c'è un altro giocatore con lo stesso cognome, anche l'inizio del
    nome di battesimo: "MITCHELL DON" / "MITCHELL DAV"."""
    name = _surname(p)
    if name in dup_surnames:
        first = p["name"].split(" ", 1)[0].upper()
        return f"{name[:chars - 4]} {first[:3]}"
    return name if len(name) <= chars else name[:chars - 1] + "."


def _dups(players) -> frozenset:
    """Cognomi di giocatori diversi che compaiono più di una volta."""
    seen: dict[str, set] = {}
    for p in players:
        seen.setdefault(_surname(p), set()).add(p.get("player_id") or p["name"])
    return frozenset(n for n, ids in seen.items() if len(ids) > 1)


def _dd_mm(iso: str) -> str:
    return f"{iso[8:10]}.{iso[5:7]}"


# ---------------------------------------------------------------- parti comuni

def _card(th) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    card = Image.new("RGBA", (W, H), th["bg"] + (255,))
    mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, W - 1, H - 1), radius=RADIUS, fill=255)
    img.paste(card, (0, 0), mask)
    return img, ImageDraw.Draw(img)


def _header(d, th, f, night: str, subtitle: str, team_name: str | None, section: str):
    # punto rosso, "NBA" e data in dot-matrix
    y = PAD + 66
    d.ellipse((PAD, y - 40, PAD + 22, y - 18), fill=th["accent"])
    _text(d, (PAD + 38, y), "NBA", f["big"], th["fg"])
    _dotnum(d, W - PAD, y, _dd_mm(night), f["big"], th["fg"])
    y += 42
    _text(d, (PAD, y), subtitle, f["small"], th["muted"])
    if team_name:
        _text(d, (W - PAD, y), _fit(team_name.upper(), f["smallb"], 400), f["smallb"],
              th["muted"], "rs")
    _tabs(d, th, f, section)


def _tabs(d, th, f, active: str):
    """Indicatore delle sezioni: ● TOP  ○ FLOP  ○ SQUADRE  ○ SETTIMANA (tocco = successiva)."""
    font = f["smallb"]
    widths = [24 + font.getlength(lbl) for _, lbl in SECTIONS]
    gap = (W - 2 * PAD - sum(widths)) / (len(SECTIONS) - 1)
    x, cy = PAD, Y_TABS - 8
    for (key, lbl), w in zip(SECTIONS, widths):
        if key == active:
            d.ellipse((x, cy - 8, x + 16, cy + 8), fill=th["accent"])
            col = th["fg"]
        else:
            d.ellipse((x + 2, cy - 6, x + 14, cy + 6), outline=th["dim"], width=2)
            col = th["muted"]
        _text(d, (x + 24, Y_TABS), lbl, font, col)
        x += w + gap


def _player_header(d, th, f, team_keys, val_label="VAL"):
    y = Y_COLS
    if team_keys is not None:
        _text(d, (X_TEAM, y), "TEAM", f["small"], th["muted"])
    x = X_STATS
    for _, label, width in COLS:
        _text(d, (x + width / 2, y), label, f["small"], th["muted"], "ms")
        x += width
    _text(d, (W - PAD, y), val_label, f["small"], th["muted"], "rs")
    _dotted(d, y + 16, th)


def _player_row(d, y, p, rank_label, mine, th, f, dup_surnames=frozenset(), team_keys=None,
                games: int | None = None, value_scale: float = 1.6):
    _text(d, (PAD + 34, y), rank_label, f["row"], th["muted"], "rs")
    cx, cy = PAD + 50, y - 10
    if mine:
        d.ellipse((cx - 7, cy - 7, cx + 7, cy + 7), fill=th["accent"])
    if games is None:
        _text(d, (X_NAME, y), _display_name(p, dup_surnames), f["name"], th["fg"])
    else:   # settimana: cognome più corto e numero di partite ("3G")
        gw = f["small"].getlength(f"{games}G") + 8
        name = _display_name(p, dup_surnames)
        room = X_TEAM - 12 - X_NAME - gw
        if f["name"].getlength(name) > room:
            while name and f["name"].getlength(name + ".") > room:
                name = name[:-1]
            name = name.rstrip(" -") + "."
        _text(d, (X_NAME, y), name, f["name"], th["fg"])
        _text(d, (X_NAME + f["name"].getlength(name) + 8, y), f"{games}G", f["small"], th["muted"])
    if team_keys is not None:
        if p.get("fa"):
            tag, col = "FA", th["fg"]
        else:
            tag = team_keys.get(p.get("fteam"), "")
            col = th["accent"] if mine else th["muted"]
        _text(d, (X_TEAM, y), tag, f["tag"], col)
    x = X_STATS
    for key, _, width in COLS:
        if key == "fg":
            val = f"{p['fgm']}/{p['fga']}"
        elif key == "ft":
            val = f"{p['ftm']}/{p['fta']}" if p["fta"] else "–"
        else:
            val = str(p[key])
        col = impact(p["z"][key], th) if not (key == "ft" and not p["fta"]) else th["dim"]
        _text(d, (x + width / 2, y), val, f["row"], col, "ms")
        x += width
    _dotnum(d, W - PAD, y, f"{p['value']:+.2f}", f["value"], impact(p["value"] * value_scale, th))


def _empty(d, th, f, msg: str, y: int = Y_ROWS + 90):
    _text(d, (W / 2, y), msg, f["name"], th["muted"], "ms")


def _team_footer(d, y, th, f, team_name, team_played, team_roster, team_value, totals):
    y += 34
    _dotted(d, y, th)
    y += 64
    _text(d, (PAD, y), (team_name or "La mia squadra").upper()[:20], f["name"], th["fg"])
    _text(d, (PAD, y + 32), f"{team_played}/{team_roster} IN CAMPO", f["small"], th["muted"])
    if team_value is not None:
        _dotnum(d, W - PAD, y + 14, f"{team_value:+.2f}", f["teamval"], impact(team_value / 2, th))
    y += 70
    cw = (W - 2 * PAD) / 8
    ranks, n = totals.get("rank") or {}, totals.get("rank_of")
    cells = [("PTS", totals["pts"], "pts"), ("REB", totals["reb"], "reb"),
             ("AST", totals["ast"], "ast"), ("3PM", totals["tpm"], "tpm"),
             ("STL", totals["stl"], "stl"), ("BLK", totals["blk"], "blk"),
             ("FG%", f"{totals['fg_pct'] * 100:.1f}" if totals["fg_pct"] is not None else "–", "fg"),
             ("FT%", f"{totals['ft_pct'] * 100:.1f}" if totals["ft_pct"] is not None else "–", "ft")]
    for j, (label, val, key) in enumerate(cells):
        cx = PAD + cw * j + cw / 2
        r = ranks.get(key)
        if r and n and n > 1:
            col = rank_impact(r, n, th)
            label = f"{label} {r}°"
        else:
            col = impact(totals["z"][key], th)
        _text(d, (cx, y), label, f["small"], th["muted"], "ms")
        _text(d, (cx, y + 40), str(val), f["cell"], col, "ms")


# ---------------------------------------------------------------- sezioni

def _section_top(d, th, f, c):
    _player_header(d, th, f, c["team_keys"])
    top, totals = c["top"], c.get("totals")
    rows = top[:TOP_ROWS] if totals else top[:LIST_ROWS]
    dups = _dups(rows)
    y = Y_ROWS
    for i, p in enumerate(rows, 1):
        y += ROW_H
        _player_row(d, y, p, str(i), c["is_mine"](p), th, f, dups, c["team_keys"])
    if not rows:
        _empty(d, th, f, "NESSUNA PARTITA STANOTTE")
    if totals:
        _team_footer(d, Y_ROWS + TOP_ROWS * ROW_H, th, f, c["team_name"], c["team_played"],
                     c["team_roster"], c["team_value"], totals)


def _section_flop(d, th, f, c):
    _player_header(d, th, f, c["team_keys"])
    rows = c["flops"][:LIST_ROWS]
    dups = _dups(rows)
    y = Y_ROWS
    for i, p in enumerate(rows, 1):
        y += ROW_H
        _player_row(d, y, p, str(i), c["is_mine"](p), th, f, dups, c["team_keys"])
    if not rows:
        _empty(d, th, f, "NESSUN FLOP STANOTTE")


def _section_week(d, th, f, c):
    _player_header(d, th, f, c["team_keys"], "TOT")
    rows = (c.get("week") or {}).get("players", [])[:LIST_ROWS]
    dups = _dups(rows)
    y = Y_ROWS
    for i, p in enumerate(rows, 1):
        y += ROW_H
        _player_row(d, y, p, str(i), c["is_mine"](p), th, f, dups, c["team_keys"],
                    games=p["gp"], value_scale=1.6 / max(p["gp"], 1) ** 0.5)
    if not rows:
        _empty(d, th, f, "NESSUNA PARTITA QUESTA SETTIMANA")


def _fmt_stat(key: str, v) -> str:
    if v is None:
        return "–"
    if key in ("fg", "ft"):
        return f"{v * 100:.1f}" if v <= 1.5 else f"{v:.1f}"
    return str(int(round(v)))


def _team_row(d, y, side, th, f, selected: bool, n_teams: int, mode: str, position: int = 0):
    if selected:
        d.ellipse((PAD, y - 17, PAD + 14, y - 3), fill=th["accent"])
    key = side.get("key") or "?"
    _text(d, (PAD + 26, y), key, f["key"], th["accent"] if selected else th["fg"])
    x_name = max(PAD + 26 + 80, PAD + 26 + f["key"].getlength(key) + 14)
    name = (side.get("name") or "").upper()
    if name and name != key:
        _text(d, (x_name, y), _fit(name, f["small"], X_T0 - 14 - x_name), f["small"], th["muted"])
    x = X_T0
    for k, _, w in TCOLS:
        v = side["stats"].get(k)
        if mode == "espn":
            r = side["results"].get(k)
            col = th["fg"] if r == "WIN" else th["neutral"] if r == "TIE" else th["dim"] if v is None else th["muted"]
        else:
            col = rank_impact((side.get("rank") or {}).get(k), n_teams, th)
        _text(d, (x + w / 2, y), _fmt_stat(k, v), f["row"], col, "ms")
        x += w
    if mode == "espn":
        wv, lv, tv = side["wins"], side["losses"], side["ties"]
        score = f"{wv}-{lv}" + (f"-{tv}" if tv else "")
        col = th["fg"] if wv > lv else th["accent"] if wv < lv else th["neutral"]
    else:
        score, col = f"{position}", rank_impact(position, n_teams, th)
    _dotnum(d, W - PAD, y, score, f["value"], col)


def _section_teams(d, th, f, c):
    m = c.get("matchups")
    y = Y_COLS
    x = X_T0
    for _, label, w in TCOLS:
        _text(d, (x + w / 2, y), label, f["small"], th["muted"], "ms")
        x += w
    mode = (m or {}).get("source", "espn")
    _text(d, (W - PAD, y), "V-P" if mode == "espn" else "POS", f["small"], th["muted"], "rs")
    _dotted(d, y + 16, th)
    if not m or not m.get("games"):
        _empty(d, th, f, "COLLEGA LA LEGA ESPN" if not c["team_keys"] else "MATCHUP NON DISPONIBILI")
        return
    sel = c.get("team_id")
    if mode != "espn":   # stima: una riga per squadra, ordinate per posizione media
        sides = [g["home"] for g in m["games"]]
        n = len(sides)
        row_h = min(72, (BOTTOM - Y_ROWS) / max(n, 1))
        y = Y_ROWS
        for i, s in enumerate(sides, 1):
            y += row_h
            _team_row(d, y, s, th, f, s["team_id"] == sel, n, mode, i)
        return

    def has(g, tid):
        return tid in (g["home"]["team_id"], (g["away"] or {}).get("team_id"))

    games = sorted(m["games"], key=lambda g: not has(g, sel))   # prima il matchup della squadra scelta
    n_games = len(games)
    row_h = min(ROW_H, (BOTTOM - Y_ROWS) / (n_games * 2.4))
    sep = min(70, max(24, (BOTTOM - Y_ROWS - row_h - n_games * 2 * row_h) / max(n_games - 1, 1)))
    y = Y_ROWS
    for i, g in enumerate(games):
        a, b = g["home"], g["away"]
        if b and b["team_id"] == sel:
            a, b = b, a
        y += row_h
        _team_row(d, y, a, th, f, a["team_id"] == sel, 2, mode)
        y += row_h
        if b:
            _team_row(d, y, b, th, f, b["team_id"] == sel, 2, mode)
        else:
            _text(d, (PAD + 26, y), "RIPOSO", f["small"], th["muted"])
        if i < n_games - 1:
            _dotted(d, round(y + (sep + row_h - 20) / 2), th)
            y += sep


# colonne del mercato: medie a partita con un decimale
MCOLS = [("pts", "PTS", 56), ("reb", "REB", 68), ("ast", "AST", 68), ("stl", "STL", 58),
         ("blk", "BLK", 58), ("tpm", "3PM", 58), ("fg", "FG%", 78), ("ft", "FT%", 78)]
CAT_SHORT = {"pts": "PTS", "reb": "REB", "ast": "AST", "stl": "STL", "blk": "BLK",
             "tpm": "3PM", "fg": "FG%", "ft": "FT%"}
MARKET_BLOCK = 116


def _section_market(d, th, f, c):
    y = Y_COLS
    _text(d, (X_TEAM, y), "NBA", f["small"], th["muted"])
    x = X_STATS
    for _, label, w in MCOLS:
        _text(d, (x + w / 2, y), label, f["small"], th["muted"], "ms")
        x += w
    _text(d, (W - PAD, y), "GUAD.", f["small"], th["muted"], "rs")
    _dotted(d, y + 16, th)
    m = c.get("market")
    if not m:
        _empty(d, th, f, "COLLEGA LA LEGA ESPN" if not c["team_keys"] else "DATI NON DISPONIBILI")
        return
    picks = m["picks"]
    if not picks:
        _empty(d, th, f, "NESSUN FREE AGENT MIGLIORE DEI TUOI")
    dups = _dups(picks + [p["drop"] for p in picks])
    for i, p in enumerate(picks):
        y = Y_ROWS + ROW_H + i * MARKET_BLOCK
        _text(d, (PAD + 34, y), str(i + 1), f["row"], th["muted"], "rs")
        nm = _display_name(p, dups, NAME_CHARS - 1 if p.get("center") else NAME_CHARS)
        _text(d, (X_NAME, y), nm, f["name"], th["fg"])
        if p.get("center"):
            _text(d, (X_NAME + f["name"].getlength(nm) + 8, y), "C", f["small"], th["muted"])
        _text(d, (X_TEAM, y), p["team"], f["tag"], th["muted"])
        x = X_STATS
        for k, _, w in MCOLS:
            if k in ("fg", "ft"):
                v = p[f"{k}_pct"]
                val = f"{v * 100:.1f}" if v is not None else "–"
            elif k == "pts":
                val = f"{p['avg'][k]:.0f}"
            else:
                val = f"{p['avg'][k]:.1f}"
            col = impact(p["z"][k], th) if val != "–" else th["dim"]
            _text(d, (x + w / 2, y), val, f["avg"], col, "ms")
            x += w
        # guadagno a partita per la squadra scelta, pesato sulle sue priorità
        _dotnum(d, W - PAD, y, f"{p['gain']:+.2f}", f["value"], impact(p["gain"] * 1.6, th))
        # seconda riga: chi tagliare, cosa cambia, partite rimanenti
        y2 = y + 42
        x = X_NAME
        _text(d, (x, y2), "AL POSTO DI", f["small"], th["muted"])
        x += f["small"].getlength("AL POSTO DI ") + 2
        drop = p["drop"]
        dname = _display_name(drop, dups)
        _text(d, (x, y2), dname, f["smallb"], th["fg"])
        x += f["smallb"].getlength(dname) + 10
        if drop.get("injury") in ("OUT", "INJURY_RESERVE", "SUSPENSION"):
            _text(d, (x, y2), "INF", f["smallb"], th["accent"])
            x += f["smallb"].getlength("INF") + 10
        x = max(X_STATS + 10, x + 14)
        pos = sorted((kv for kv in p["delta"].items() if kv[1] >= 0.2), key=lambda kv: -kv[1])[:3]
        neg = sorted((kv for kv in p["delta"].items() if kv[1] <= -0.3), key=lambda kv: kv[1])[:2]
        for k, v in pos + neg:
            tag = ("+" if v > 0 else "-") + CAT_SHORT[k]
            _text(d, (x, y2), tag, f["smallb"], th["fg"] if v > 0 else th["neg"])
            x += f["smallb"].getlength(tag) + 16
        right = []
        if p.get("waivers"):
            right.append(("WAIVER", th["accent"]))
        g, gd = p.get("games"), (p.get("drop") or {}).get("games")
        if g is not None and gd is not None:
            # partite nel resto della settimana e nelle due successive: lui contro chi esce
            col = th["fg"] if sum(g) > sum(gd) else th["neg"] if sum(g) < sum(gd) else th["muted"]
            right.append((f"{sum(g)} VS {sum(gd)} PART.", col))
        xr = W - PAD
        for txt, col in reversed(right):
            _text(d, (xr, y2), txt, f["small"], col, "rs")
            xr -= f["small"].getlength(txt) + 14
        if i < len(picks) - 1:
            _dotted(d, y2 + 30, th, PAD + 60)
    # profilo della squadra: probabilità di vincere ogni categoria (strategia 5 su 8)
    prof = m.get("profile") or {}
    rank, n, weight = prof.get("rank") or {}, prof.get("n"), prof.get("weight") or {}
    if not rank:
        return
    pc, status = prof.get("p_cat"), prof.get("status") or {}
    y = Y_ROWS + 4 * MARKET_BLOCK + 34
    _dotted(d, y, th)
    y += 48
    title = f"VITTORIA {prof['p_win'] * 100:.0f}%" if pc else "LA TUA ROSA NELLA LEGA"
    if m.get("positions_known"):
        title += f" · CENTRI {m['centers']}/{m['max_centers']}"
    _text(d, (PAD, y), title, f["smallb"], th["fg"])
    _text(d, (W - PAD, y), "ROSSO = OBIETTIVO · GRIGIO = PUNT" if pc else "IN ROSSO LE PRIORITÀ",
          f["small"], th["accent"], "rs")
    top_w = [k for k in sorted(weight, key=lambda k: -weight[k])[:3]
             if weight[k] >= 1.1 and status.get(k, "bilico") == "bilico"]
    cw = (W - 2 * PAD) / 8
    y += 50
    for j, k in enumerate(("pts", "reb", "ast", "tpm", "stl", "blk", "fg", "ft")):
        cx = PAD + cw * j + cw / 2
        punt = status.get(k) == "punt"
        lcol = th["accent"] if k in top_w else th["dim"] if punt else th["muted"]
        _text(d, (cx, y), CAT_SHORT[k], f["small"], lcol, "ms")
        if pc:
            val, col = f"{pc[k] * 100:.0f}%", impact((pc[k] - 0.5) * 5, th)
            if punt:
                col = th["dim"]
        else:
            val, col = f"{rank.get(k, '–')}°", rank_impact(rank.get(k), n, th)
        _text(d, (cx, y + 40), val, f["cell"], col, "ms")

SECTION_DRAW = {"top": _section_top, "flop": _section_flop, "squadre": _section_teams,
                "settimana": _section_week, "mercato": _section_market}


def _subtitle(section: str, c: dict) -> str:
    if section in ("top", "flop"):
        return f"{c['games']} PARTITE · AGG. {c['updated']}"
    if section == "mercato":
        mk = c.get("market") or {}
        if mk.get("games_days"):
            return f"FORMA ULTIMI {mk.get('days', 14)} GG · PARTITE PROSSIMI {mk['games_days']} GG"
        return f"FREE AGENT · FORMA ULTIMI {mk.get('days', 14)} GIORNI"
    m, week = c.get("matchups"), c.get("week") or {}
    if section == "squadre":
        if not m:
            return "MATCHUP DELLA SETTIMANA"
        label = f"SETTIMANA {m['period']}" if m.get("period") else "STIMA SETTIMANA"
        return f"{label} · {_dd_mm(m['start'])}-{_dd_mm(m['end'])}"
    if week.get("start"):
        return f"{_dd_mm(week['start'])}-{_dd_mm(week['end'])} · VALORE TOTALE"
    return "VALORE TOTALE"


def render(path: Path, theme: str, section: str, c: dict) -> None:
    """Disegna una sezione. `c` contiene i dati della notte per la squadra scelta:
    night, games, updated, team_name, team_id, team_keys (id -> sigla, None senza lega), is_mine,
    top, flops, team_played, team_roster, team_value, totals, matchups, week."""
    th = THEMES[theme]
    f = _fonts()
    img, d = _card(th)
    _header(d, th, f, c["night"], _subtitle(section, c), c.get("team_name"), section)
    SECTION_DRAW[section](d, th, f, c)
    path.parent.mkdir(parents=True, exist_ok=True)
    # poche tinte (testo su fondo piatto): file piccolo senza perdita visibile
    img.quantize(colors=96, method=Image.Quantize.FASTOCTREE).save(path, optimize=True)
