"""Disegna il widget come immagine PNG in stile Nothing (card scura o chiara, font dot-matrix).

Richiede Pillow. Font: Doto e Space Mono (SIL Open Font License, cartella fonts/).
In KWGT basta un elemento Immagine con l'indirizzo del PNG.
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

W = 1080          # larghezza in pixel (piena larghezza di un telefono: resta nitida)
PAD = 44
RADIUS = 56
ROW_H = 54

# colonne statistiche: (chiave, etichetta, larghezza)
COLS = [("pts", "PTS", 60), ("reb", "REB", 60), ("ast", "AST", 60), ("stl", "STL", 50),
        ("blk", "BLK", 50), ("tpm", "3PM", 56), ("fg", "FG", 100), ("ft", "FT", 88)]
NAME_CHARS = 12
X_NAME = PAD + 70
X_TEAM = X_NAME + 204      # squadra fantasy (sigla) o FA
X_STATS = X_TEAM + 62


def _font(name: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONTS / f"{name}.ttf"), size)


def _lerp(a, b, t):
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def impact(z: float, th: dict, scale: float = 2.5):
    """Palette Nothing: grigio = neutro, sempre più bianco (o nero) se positivo, rosso se negativo."""
    t = max(-1.0, min(1.0, z / scale))
    a = abs(t) ** 0.8
    return _lerp(th["neutral"], th["fg"] if t >= 0 else th["neg"], a)


def _dotted(d: ImageDraw.ImageDraw, y: int, th: dict, x0: int = PAD, x1: int = W - PAD):
    for x in range(x0, x1, 12):
        d.ellipse((x, y - 2, x + 4, y + 2), fill=th["dim"])


def _text(d, xy, s, font, fill, anchor="ls"):
    d.text(xy, s, font=font, fill=fill, anchor=anchor)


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


def _display_name(p: dict, dup_surnames) -> str:
    """Cognome; se in lista c'è un altro giocatore con lo stesso cognome, anche l'inizio del
    nome di battesimo: "MITCHELL DON" / "MITCHELL DAV"."""
    name = _surname(p)
    if name in dup_surnames:
        first = p["name"].split(" ", 1)[0].upper()
        return f"{name[:NAME_CHARS - 4]} {first[:3]}"
    return name if len(name) <= NAME_CHARS else name[:NAME_CHARS - 1] + "."


def _player_row(d, y, p, rank_label, mine, th, f, dup_surnames=frozenset(), team_keys=None):
    _text(d, (PAD + 34, y), rank_label, f["row"], th["muted"], "rs")
    cx, cy = PAD + 50, y - 10
    if mine:
        d.ellipse((cx - 7, cy - 7, cx + 7, cy + 7), fill=th["accent"])
    _text(d, (X_NAME, y), _display_name(p, dup_surnames), f["name"], th["fg"])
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
    _dotnum(d, W - PAD, y, f"{p['value']:+.2f}", f["value"], impact(p["value"] * 1.6, th))


def render(path: Path, theme: str, *, night: str, games: int, updated: str,
           top: list[dict], flop: dict | None, is_mine, team_name: str | None,
           team_played: int = 0, team_roster: int = 0, team_value: float | None = None,
           totals: dict | None = None, team_keys: dict | None = None) -> None:
    """team_keys: id squadra fantasy -> sigla; se None (lega non collegata) niente colonna squadra."""
    th = THEMES[theme]
    f = {"big": _font("Doto-Black", 74), "value": _font("Doto-Black", 34),
         "teamval": _font("Doto-Black", 58),
         "row": _font("SpaceMono-Regular", 26), "name": _font("SpaceMono-Regular", 26),
         "tag": _font("SpaceMono-Bold", 22),
         "small": _font("SpaceMono-Regular", 21), "smallb": _font("SpaceMono-Bold", 21),
         "cell": _font("SpaceMono-Bold", 30)}

    rows = len(top) + (1 if flop else 0)
    names = [_surname(p) for p in top + ([flop] if flop else [])]
    dups = frozenset(n for n in names if names.count(n) > 1)
    h = PAD + 92 + 46 + 40 + rows * ROW_H + (36 if flop else 0)
    if totals:
        h += 40 + 70 + 104
    h += PAD - 10

    img = Image.new("RGBA", (W, h), (0, 0, 0, 0))
    card = Image.new("RGBA", (W, h), th["bg"] + (255,))
    mask = Image.new("L", (W, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, W - 1, h - 1), radius=RADIUS, fill=255)
    img.paste(card, (0, 0), mask)
    d = ImageDraw.Draw(img)

    # intestazione: punto rosso, "NBA" e data in dot-matrix
    y = PAD + 66
    d.ellipse((PAD, y - 40, PAD + 22, y - 18), fill=th["accent"])
    _text(d, (PAD + 38, y), "NBA", f["big"], th["fg"])
    dd, mm = night[8:10], night[5:7]
    _dotnum(d, W - PAD, y, f"{dd}.{mm}", f["big"], th["fg"])
    y += 42
    _text(d, (PAD, y), f"{games} PARTITE · AGG. {updated}", f["small"], th["muted"])
    if team_name:
        _text(d, (W - PAD, y), team_name.upper()[:26], f["smallb"], th["muted"], "rs")

    # intestazione colonne
    y += 50
    if team_keys is not None:
        _text(d, (X_TEAM, y), "TEAM", f["small"], th["muted"])
    x = X_STATS
    for _, label, width in COLS:
        _text(d, (x + width / 2, y), label, f["small"], th["muted"], "ms")
        x += width
    _text(d, (W - PAD, y), "VAL", f["small"], th["muted"], "rs")
    _dotted(d, y + 16, th)

    y += 22
    for i, p in enumerate(top, 1):
        y += ROW_H
        _player_row(d, y, p, str(i), is_mine(p), th, f, dups, team_keys)

    if flop:
        y += 30
        _dotted(d, y, th, PAD + 90)
        _text(d, (PAD, y + 8), "FLOP", f["smallb"], th["accent"], "lm")
        y += ROW_H
        _player_row(d, y, flop, "", is_mine(flop), th, f, dups, team_keys)

    if totals:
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
                col = impact((1 - 2 * (r - 1) / (n - 1)) * 2.5, th)
                label = f"{label} {r}°"
            else:
                col = impact(totals["z"][key], th)
            _text(d, (cx, y), label, f["small"], th["muted"], "ms")
            _text(d, (cx, y + 40), str(val), f["cell"], col, "ms")

    path.parent.mkdir(parents=True, exist_ok=True)
    # poche tinte (testo su fondo piatto): file piccolo senza perdita visibile
    img.quantize(colors=96, method=Image.Quantize.FASTOCTREE).save(path, optimize=True)
