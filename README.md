# Fanta NBA · La notte

- Pagina: https://fede-russo.github.io/FantaNBA-Widget/
- Widget (la tua squadra): https://fede-russo.github.io/FantaNBA-Widget/widget.json
- Lega di esempio, per le prove: https://fede-russo.github.io/FantaNBA-Widget/demo/

Ogni mattina calcola le migliori (e peggiori) prestazioni della notte NBA con un valore
**8 categorie** (PTS, REB, AST, STL, BLK, 3PM, FG%, FT%, senza palle perse), nello stile dei
post "top performers" basati su Basketball Monster. Pubblica:

- `docs/index.html`: pagina mobile con Top, La mia squadra, Free agent, Flop, Partite
- `docs/widget.json` e `docs/widget/<SIGLA>.json`: file piccoli per il widget Android (KWGT),
  uno per squadra, così la squadra si sceglie dalle impostazioni del widget
- `docs/nightly.json`: tutti i dati della notte (base per bot, notifiche, ecc.), compresi
  `week` (migliori della settimana) e `matchups` (matchup ESPN della settimana)
- `docs/nights/AAAA-MM-GG.json`: archivio delle notti (`index.html?notte=2026-12-02`)

## Come si calcola il valore

1. Ogni notte i box score finiscono in `data/season_log.csv` (storico della stagione).
2. Dallo storico si sceglie il pool dei 150 giocatori più utili (come fa BBM) e si misurano
   media e deviazione standard **delle loro singole partite** per ogni categoria.
3. Per ogni prestazione: z-score per categoria; FG% e FT% sono pesati sul volume
   (`realizzati − media_lega × tentati`), così 1/1 non vale come 12/15.
4. Valore = media degli 8 z-score. Indicativamente: oltre +1.0 = grande serata, +2 = enorme.
5. Top, Flop e Free agent considerano solo chi ha giocato almeno 20 minuti
   (`"min_minutes"` in `config.json`). La tua squadra mostra comunque tutti i tuoi giocatori;
   chi è sotto soglia non ha posizione in classifica.

**Colori**: ogni numero è colorato in base al suo impatto sulla categoria. Grigio = neutro,
verde/rosso sempre più accesi man mano che l'impatto cresce; il colore è pieno da ±2.5 z-score.
Esempio: 13/13 ai liberi è verde pieno, 0/4 rosso acceso, 0/0 grigio. Nella tua squadra i totali
sono colorati con la somma degli impatti dei tuoi giocatori.

Le baseline si ricalcolano ogni mattina, quindi si adattano alla stagione.

## Messa online (una volta sola)

1. Il progetto vive nel repository `Fede-Russo/FantaNBA-Widget` (pubblico).
2. **Settings → Pages**: "Deploy from a branch", branch **`gh-pages`**, cartella **`/ (root)`**.
   La pagina sarà su `https://fede-russo.github.io/FantaNBA-Widget/`.
   Il ramo `gh-pages` lo crea il workflow alla prima esecuzione e lo riscrive da zero ogni
   mattina: lì finiscono pagina, JSON e immagini del widget, mentre su `main` restano solo il
   codice, lo storico (`data/`) e l'archivio delle notti (`docs/nights/`). Così le ~90 immagini
   al giorno non si accumulano nel repository.
   Con un account gratuito Pages richiede un repository **pubblico**: i segreti restano
   comunque privati, ma la classifica (e chi sono i tuoi giocatori) è visibile a chi ha il link.
3. **Settings → Actions → General → Workflow permissions**: "Read and write permissions".
4. **Actions → Notte NBA → Run workflow** per la prima esecuzione manuale.

Da lì il job gira da solo ogni mattina alle 8:00 ora italiana (anche con l'ora legale) e calcola la notte.

## Collegare la lega ESPN privata

Serve per segnare **i tuoi giocatori** e per la lista dei **free agent** che hanno fatto bene.
Una lega privata richiede due cookie del tuo account ESPN:

1. Da computer, apri la lega su fantasy.espn.com dopo aver fatto il login.
2. Strumenti per sviluppatori (F12) → Application/Archiviazione → Cookies → `espn.com`.
3. Copia i valori di `espn_s2` e `SWID` (con le graffe `{...}`).
4. L'ID lega è il numero `leagueId=` nell'URL della lega.

Su GitHub: **Settings → Secrets and variables → Actions → New repository secret**:

| Segreto | Valore |
|---|---|
| `ESPN_LEAGUE_ID` | numero della lega |
| `ESPN_S2` | cookie `espn_s2` |
| `ESPN_SWID` | cookie `SWID` |
| `ESPN_TEAM_ID` | facoltativo: id della tua squadra, se non viene riconosciuta da SWID |

I cookie danno accesso al tuo account ESPN: non scriverli mai nei file del repository, solo nei
Secrets. Scadono dopo qualche mese: se la pagina mostra di nuovo "Collega la lega ESPN", rinnovali.

Con la lega collegata la scheda **Squadre** della pagina ha un menu per scegliere una qualsiasi
squadra della lega: totali della notte, posizione nella lega per ogni categoria (colore verde
per il 1° posto, rosso per l'ultimo) e i suoi giocatori. La scelta resta salvata sul telefono.
In Top, Flop e Free agent ogni giocatore mostra la sigla della squadra fantasy che lo possiede
(arancione = squadra selezionata, grigio = altre, blu FA = libero).
La squadra predefinita (e quella usata dal widget) è la tua, riconosciuta dal cookie SWID.

**Privacy**: in questo modo i nomi delle squadre e i roster della lega finiscono nei file
pubblici della pagina. Con `"team_label": "abbrev"` in `config.json` al posto dei nomi
compaiono solo le sigle ESPN.

**Senza lega collegata** puoi indicare i tuoi giocatori in `config.json`:

```json
{ "my_players": ["Nikola Jokic", "Cade Cunningham"] }
```

## Widget Android con KWGT

KWGT (Kustom Widget Maker, Play Store) legge i file JSON da internet e li impagini come vuoi.
Si costruisce tutto con la versione gratuita: il Pro serve per togliere la pubblicità e per
importare preset fatti da altri.

Nota sulla sintassi: in KWGT l'indirizzo e il percorso JSON vanno **tra virgolette**,
es. `$wg("https://…/widget.json", json, ".title")$`. I testi si uniscono con `+`, e `gv(squadra)`
va fuori dalle virgolette: `"https://…/widget/" + gv(squadra) + ".json"`.

### Il modo più semplice: il widget come immagine (stile Nothing)
Ogni mattina lo script disegna il widget già pronto come immagine PNG: card scura o chiara
con angoli arrotondati, font dot-matrix (Doto) e Space Mono, palette Nothing (bianco/grigio
per l'impatto positivo/neutro, rosso per quello negativo). Accanto al cognome c'è la colonna
**TEAM** con la sigla della squadra fantasy che possiede il giocatore (rossa, con il punto rosso,
se è la squadra scelta) oppure **FA** se è sul mercato. Se due giocatori hanno lo stesso cognome
si aggiunge l'inizio del nome: "MITCHELL DON" / "MITCHELL DAV".

| File | Contenuto |
|---|---|
| `widget.png` / `widget-light.png` | la tua squadra, tema scuro / chiaro |
| `widget/<SIGLA>.png` / `widget/<SIGLA>-light.png` | una squadra della lega |
| `demo/widget/<SIGLA>.png` | lega demo |

In KWGT:
1. Widget 4×4 (l'immagine è quasi quadrata) → editor → **+** → **Immagine**.
2. Nel campo dell'immagine (Bitmap) usa una formula con l'indirizzo, per la lega demo:

```
$"https://fede-russo.github.io/FantaNBA-Widget/demo/widget/" + gv(squadra) + ".png?h=" + df(yyyyMMddHH)$
```

   per la tua squadra senza Global:

```
$"https://fede-russo.github.io/FantaNBA-Widget/widget.png?h=" + df(yyyyMMddHH)$
```

3. Larghezza dell'immagine = larghezza del widget. Per il tema chiaro usa `-light.png`.

Non servono font sul telefono né sfondo: è tutto nell'immagine, leggibile su qualsiasi wallpaper.

### Widget a sezioni: un tocco per passare alla successiva
Per ogni squadra ci sono quattro immagini, tutte della stessa misura. In alto un indicatore
mostra la sezione attiva (`● TOP ○ FLOP ○ SQUADRE ○ SETTIMANA`):

| Sezione | Contenuto |
|---|---|
| `top` | migliori 8 della notte (almeno 20 minuti) e totali della squadra scelta con la posizione nella lega |
| `flop` | peggiori 12 della notte (almeno 20 minuti) |
| `squadre` | matchup ufficiali ESPN della settimana: le 8 categorie di ogni squadra, in bianco quelle vinte, e il punteggio V-P(-N). Prima c'è il matchup della squadra scelta |
| `settimana` | migliori 12 dall'inizio della settimana di matchup a ieri notte: totali, partite giocate (`3G`) e somma dei valori. Si aggiorna ogni mattina |

Indirizzi: `widget/<SIGLA>-<sezione>.png` (tema chiaro: `widget/<SIGLA>-<sezione>-light.png`),
per la tua squadra senza Global `widget-<sezione>.png`. `widget/<SIGLA>.png` resta uguale alla
sezione `top`, quindi un widget già fatto continua a funzionare.

In KWGT (sul widget immagine che hai già):
1. Scheda **Globals** → **+** → **Lista**, nome `sezione`. Voci, in quest'ordine:
   `top`, `flop`, `squadre`, `settimana`. Valore attuale: `top`.
2. Nell'elemento **Immagine**, campo Bitmap:

```
$"https://fede-russo.github.io/FantaNBA-Widget/widget/" + gv(squadra) + "-" + gv(sezione) + ".png?h=" + df(yyyyMMddHH)$
```

3. Sempre sull'immagine, scheda **Touch** → **+** → azione **Switch Global**, Global `sezione`,
   operazione **Next value** (valore successivo). Dopo `settimana` ricomincia da `top`.
4. Per aprire la pagina, al posto del tocco sull'immagine: aggiungi sopra l'intestazione (la
   zona "NBA … data") una **Forma** trasparente con Touch → **Open link**
   `$"https://fede-russo.github.io/FantaNBA-Widget/?squadra=" + gv(squadra)$`.

Senza lega ESPN collegata la sezione `squadre` mostra un messaggio. Se la lettura dei matchup
ESPN non riesce, mostra una **stima**: i totali della settimana dei roster attuali (panchina
compresa) e la posizione nella lega per categoria.

### Configurazione veloce: un solo elemento di testo
Ogni file widget contiene anche il widget **già impaginato in un unico testo**:
- `rich`: con i numeri colorati (tag colore di Kustom `[c=#RRGGBB]…[/c]`);
- `text`: lo stesso senza colori, se i tag non vengono interpretati.

1. Widget KWGT 4×3 → editor → **+** → **Testo**.
2. Nel campo del testo metti (squadra scelta dal Global `squadra`, lega demo):

```
$wg("https://fede-russo.github.io/FantaNBA-Widget/demo/widget/" + gv(squadra) + ".json?h=" + df(yyyyMMddHH), json, ".rich")$
```

   oppure, senza Global, la tua squadra:

```
$wg("https://fede-russo.github.io/FantaNBA-Widget/widget.json?h=" + df(yyyyMMddHH), json, ".rich")$
```

3. Font **monospazio** (es. Roboto Mono, Ubuntu Mono, Source Code Pro) per le colonne allineate;
   regola la dimensione finché le righe stanno nella larghezza.
4. Sfondo: nella scheda **Background** o con una forma (Shape) dietro al testo.

Se vedi comparire i `[c=#…]` come testo, sostituisci `.rich` con `.text`.

**Perché `?h=" + df(yyyyMMddHH)`**: KWGT conserva i file scaricati e non li riscarica subito.
Aggiungendo data e ora all'indirizzo, ogni ora l'indirizzo cambia e KWGT scarica i dati nuovi
(GitHub Pages ignora la parte dopo `?`). Senza, il widget può restare fermo alla notte prima.
Se KWGT dice "No results for path: $['rich']", sta usando una copia vecchia del file:
la formula con `?h=` risolve.

### Primo test (5 minuti)
1. Aggiungi un widget KWGT alla home e toccalo per aprire l'editor.
2. Aggiungi un elemento **Testo** con la formula:
   `$wg("https://fede-russo.github.io/FantaNBA-Widget/widget.json?h=" + df(yyyyMMddHH), json, ".title")$`
   Se compare "Notte … · N partite", funziona.
3. Aggiungi altri testi con `".lines[0]"`, `".lines[1]"`, … (font monospazio).

### File disponibili
- `widget.json`: la tua squadra (quella del cookie SWID).
- `widget/<SIGLA>.json`: uno per ogni squadra della lega (es. `widget/SBB.json`), stessa struttura.
- `widget/teams.json`: l'elenco delle squadre con sigla, nome e indirizzi.
- `demo/…`: gli stessi file per una **lega di fantasia** (4 squadre inventate, statistiche vere),
  per provare il widget senza collegare ESPN. Sigle: `DEMO`, `PIZZ`, `SBB`, `TOT`.
  Elenco: https://fede-russo.github.io/FantaNBA-Widget/demo/widget/teams.json

### Scegliere la squadra dalle impostazioni del widget
L'idea: un Global di tipo lista, `squadra`, contiene la **sigla** della squadra scelta; le
formule costruiscono l'indirizzo attaccando la sigla, es. `…/widget/` + `SBB` + `.json`.

**1. Crea il Global**
1. Apri l'editor del widget (tocca il widget).
2. Torna alla radice del layout (la prima schermata dell'editor) e apri la scheda **Globals**.
3. Tocca **+** e scegli il tipo **Lista** (List). Chiamalo `squadra`.
4. Nell'elenco delle voci aggiungi le sigle, una per voce: `DEMO`, `PIZZ`, `SBB`, `TOT`.
5. Scegli una voce come valore attuale, per esempio `SBB`.

**2. Usa il Global nelle formule**
Per la lega demo l'indirizzo è
`"https://fede-russo.github.io/FantaNBA-Widget/demo/widget/" + gv(squadra) + ".json"`.
Il titolo diventa:

```
$wg("https://fede-russo.github.io/FantaNBA-Widget/demo/widget/" + gv(squadra) + ".json?h=" + df(yyyyMMddHH), json, ".title")$
```

La prima riga della classifica:

```
$wg("https://fede-russo.github.io/FantaNBA-Widget/demo/widget/" + gv(squadra) + ".json?h=" + df(yyyyMMddHH), json, ".lines[0]")$
```

Prima prova di controllo, in un Testo: `$gv(squadra)$` deve mostrare la sigla scelta.
La riga con la ★ e l'ultima riga (`.lines[9]`) cambiano con la squadra; la top no.

**3. Tocco sul widget → pagina della stessa squadra**
Scheda **Touch** → **+** → azione **Open link** → indirizzo con formula:

```
$"https://fede-russo.github.io/FantaNBA-Widget/demo/?squadra=" + gv(squadra)$
```

**4. Cambiare squadra**
Apri l'editor → **Globals** → `squadra` → scegli un'altra sigla → salva.

**Con la tua lega ESPN collegata** togli `demo/` dagli indirizzi e metti nella lista le sigle
delle squadre della tua lega, che trovi in https://fede-russo.github.io/FantaNBA-Widget/widget/teams.json

### Campi per un layout curato
Le righe pronte (`.lines`) sono testo semplice: usa un font monospazio. Per i **numeri colorati**:
- `.top[0].n` nome, `.t` squadra NBA, `.m` minuti, `.v` valore, `.vc` colore del valore,
  `.mine` giocatore della squadra scelta, `.fa` free agent (lo stesso vale per `.flop`)
- `.top[0].s.pts`, `.s.reb`, `.s.ast`, `.s.stl`, `.s.blk`, `.s.tpm`, `.s.fg`, `.s.ft`: i numeri
- `.top[0].c.pts`, `.c.reb`, …: il colore esadecimale di ciascun numero (es. `#2EE07A`);
  in KWGT, colore del testo con formula: `$wg("https://fede-russo.github.io/FantaNBA-Widget/demo/widget/" + gv(squadra) + ".json?h=" + df(yyyyMMddHH), json, ".top[0].c.ft")$`
- `.team.name`, `.team.value`, `.team.played`, `.team.roster_size`: la squadra scelta
- `.team.totals.pts`, `.reb`, … e `.team.totals.s.fg` / `.s.ft` (percentuali già formattate),
  `.team.totals.c.<cat>` colore, `.team.totals.rank.<cat>` posizione nella lega stanotte
- `.team.players[0]`…: i giocatori della squadra scelta scesi in campo, stessi campi di `.top`

Nelle righe pronte: `★` = giocatore della squadra scelta, `+` = free agent;
`5s 1b 7t` = rubate, stoppate, triple; `13-25` = tiri dal campo.

## Uso da riga di comando

Serve solo Python 3.9+ e nessuna libreria esterna.

```bash
python fanta_nightly.py run                        # notte appena passata
python fanta_nightly.py run --date 2026-12-02      # una notte precisa (data USA)
python fanta_nightly.py backfill --from 2026-10-20 --to 2026-12-01
```

## Fonte dei dati

API pubbliche ma non documentate di ESPN (scoreboard e box score; per la lega l'API di
ESPN Fantasy). Possono cambiare senza preavviso. La CDN di nba.com rifiuta le richieste
dai server cloud, per questo non viene usata.

## Idee per i prossimi passi

- Notifica Telegram al mattino con la top 5 e i tuoi giocatori
- Classifica a 7 e 14 giorni (giocatori in forma) e alert sui free agent caldi
- App Android nativa (Jetpack Glance) che legge lo stesso `nightly.json`
