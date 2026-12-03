# Fanta NBA · La notte

- Pagina: https://fede-russo.github.io/FantaNBA-Widget/
- Widget (la tua squadra): https://fede-russo.github.io/FantaNBA-Widget/widget.json
- Lega di esempio, per le prove: https://fede-russo.github.io/FantaNBA-Widget/demo/

Ogni mattina calcola le migliori (e peggiori) prestazioni della notte NBA con un valore
**8 categorie** (PTS, REB, AST, STL, BLK, 3PM, FG%, FT%, senza palle perse), nello stile dei
post "top performers" basati su Basketball Monster. Pubblica:

- `docs/index.html`: pagina mobile con Top, La mia squadra, Free agent, Flop, Partite
- `docs/widget.json` e `docs/widget/team-<id>.json`: file piccoli per il widget Android (KWGT),
  uno per squadra, così la squadra si sceglie dalle impostazioni del widget
- `docs/nightly.json`: tutti i dati della notte (base per bot, notifiche, ecc.)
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
2. **Settings → Pages**: "Deploy from a branch", branch `main`, cartella `/docs`.
   La pagina sarà su `https://fede-russo.github.io/FantaNBA-Widget/`.
   Con un account gratuito Pages richiede un repository **pubblico**: i segreti restano
   comunque privati, ma la classifica (e chi sono i tuoi giocatori) è visibile a chi ha il link.
3. **Settings → Actions → General → Workflow permissions**: "Read and write permissions".
4. **Actions → Notte NBA → Run workflow** per la prima esecuzione manuale.

Da lì il job gira da solo alle 07:40 e alle 09:40 (ora italiana) e ricalcola la notte.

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
I colori calcolati e i Globals di tipo lista richiedono **KWGT Pro**.

Nota sulla sintassi: in KWGT l'indirizzo e il percorso JSON vanno **tra virgolette**,
es. `$wg("https://…/widget.json", json, ".title")$`. Se l'indirizzo arriva da un Global si scrive
`gv(squadra)` senza virgolette.

### Primo test (5 minuti)
1. Aggiungi un widget KWGT alla home e toccalo per aprire l'editor.
2. Aggiungi un elemento **Testo** con la formula:
   `$wg("https://fede-russo.github.io/FantaNBA-Widget/widget.json", json, ".title")$`
   Se compare "Notte … · N partite", funziona.
3. Aggiungi altri testi con `".lines[0]"`, `".lines[1]"`, … (font monospazio).

### Provare il cambio squadra senza ESPN: la lega demo
In `docs/demo/` c'è una lega **di fantasia** (4 squadre con roster inventati, statistiche vere
della notte). L'elenco con gli indirizzi da mettere nel Global `squadra` è in
https://fede-russo.github.io/FantaNBA-Widget/demo/widget/teams.json
La lega demo non si aggiorna da sola: serve solo per costruire e provare il widget.
Quando colleghi la tua lega usa gli indirizzi di `widget/teams.json` (senza `demo/`).

### File disponibili
- `widget.json`: la tua squadra (quella del cookie SWID).
- `widget/team-<id>.json`: uno per ogni squadra della lega, stessa struttura.
- `widget/teams.json`: l'elenco delle squadre con, per ciascuna, `url` (il file del widget)
  e `page` (la pagina già aperta su quella squadra). Aprilo nel browser per copiare gli indirizzi.

### Scegliere la squadra dalle impostazioni del widget
1. Aggiungi un widget KWGT 4×3 sulla home e toccalo per aprire l'editor.
2. Scheda **Globals** → **+** → tipo **Lista**, nome `squadra`.
   Per ogni squadra aggiungi una voce: etichetta = nome della squadra,
   valore = il suo `url` preso da `widget/teams.json`
   (es. `https://fede-russo.github.io/FantaNBA-Widget/widget/team-3.json`).
3. Aggiungi un secondo Global di tipo **Lista**, nome `pagina`, con le stesse voci ma come valore
   il campo `page` della squadra (serve per aprire la pagina giusta al tocco).
4. In tutte le formule usa `gv(squadra)` come indirizzo, per esempio:
   - titolo: `$wg(gv(squadra), json, ".title")$`
   - riga di classifica: `$wg(gv(squadra), json, ".lines[0]")$` (da `[0]` a `[9]`)
5. **Touch → Open link** con la formula `$gv(pagina)$`.

Per cambiare squadra: tieni premuto il widget → modifica (si apre KWGT) → **Globals** →
`squadra` e `pagina` → scegli la squadra → salva. Il widget si aggiorna con ★, totali e
giocatori della squadra scelta. Se trasformi il layout in un *Komponent* e ne esponi i due
Globals, la scelta compare anche nelle impostazioni rapide del componente.

### Campi per un layout curato
Le righe pronte (`.lines`) sono testo semplice: usa un font monospazio. Per i **numeri colorati**:
- `.top[0].n` nome, `.t` squadra NBA, `.m` minuti, `.v` valore, `.vc` colore del valore,
  `.mine` giocatore della squadra scelta, `.fa` free agent (lo stesso vale per `.flop`)
- `.top[0].s.pts`, `.s.reb`, `.s.ast`, `.s.stl`, `.s.blk`, `.s.tpm`, `.s.fg`, `.s.ft`: i numeri
- `.top[0].c.pts`, `.c.reb`, …: il colore esadecimale di ciascun numero (es. `#2EE07A`);
  in KWGT, colore del testo con formula: `$wg(gv(squadra), json, ".top[0].c.ft")$`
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
- Matchup della settimana ESPN: confronto categoria per categoria con l'avversario
- Classifica a 7 e 14 giorni (giocatori in forma) e alert sui free agent caldi
- App Android nativa (Jetpack Glance) che legge lo stesso `nightly.json`
