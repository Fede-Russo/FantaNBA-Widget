# Fanta NBA · La notte

- Pagina: https://fede-russo.github.io/FantaNBA-Widget/
- Widget (la tua squadra): https://fede-russo.github.io/FantaNBA-Widget/widget.json
- Analisi rosa e mercato: https://fede-russo.github.io/FantaNBA-Widget/analisi.html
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

Da lì il job gira da solo. GitHub fa partire le esecuzioni programmate con molte ore di ritardo
(anche 15), quindi ce n'è una **ogni ora**: ognuna guarda su ESPN se le partite della notte americana
sono tutte finite e se la notte è già stata calcolata. La prima che le trova finite calcola e pubblica,
le altre escono in pochi secondi. Di solito i dati sono pronti tra le 7 e le 8 ora italiana.
Il repository è pubblico, quindi le esecuzioni non costano nulla.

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
caricare preset (anche quelli esportati da te).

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
Per ogni squadra ci sono cinque immagini, tutte della stessa misura. In alto un indicatore
mostra la sezione attiva (`● TOP ○ FLOP ○ SQUADRE ○ SETTIMANA ○ MERCATO`):

| Sezione | Contenuto |
|---|---|
| `top` | migliori 8 della notte (almeno 20 minuti) e totali della squadra scelta con la posizione nella lega |
| `flop` | peggiori 12 della notte (almeno 20 minuti) |
| `squadre` | matchup ufficiali ESPN della settimana: le 8 categorie di ogni squadra, in bianco quelle vinte, e il punteggio V-P(-N). Prima c'è il matchup della squadra scelta |
| `settimana` | migliori 12 dall'inizio della settimana di matchup a ieri notte: totali, partite giocate (`3G`) e somma dei valori. Si aggiorna ogni mattina |
| `mercato` | 4 free agent consigliati alla squadra scelta, in forma negli ultimi 14 giorni: medie a partita, **chi tagliare al loro posto**, in cosa cambia la squadra (`+BLK +REB -FT%`), partite sue e di chi esce nel resto della settimana e nelle due successive (`9 VS 7 PART.`) e guadagno. In fondo la posizione della rosa nella lega per categoria, in rosso le priorità |

Indirizzi: `widget/<SIGLA>-<sezione>.png` (tema chiaro: `widget/<SIGLA>-<sezione>-light.png`),
per la tua squadra senza Global `widget-<sezione>.png`. `widget/<SIGLA>.png` resta uguale alla
sezione `top`, quindi un widget già fatto continua a funzionare.

La costruzione in KWGT è nella guida passo passo qui sotto.

Senza lega ESPN collegata la sezione `squadre` mostra un messaggio. Se la lettura dei matchup
ESPN non riesce, mostra una **stima**: i totali della settimana dei roster attuali (panchina
compresa) e la posizione nella lega per categoria.

### Guida passo passo: il widget a sezioni sul telefono

Il widget è fatto di cinque immagini sovrapposte, una per sezione, già scaricate. Il tocco
cambia solo quale si vede, quindi è veloce. Serve KWGT (gratuito, Play Store); il Pro non serve.

**1. Metti un widget vuoto sulla home**
1. Tieni premuto su uno spazio vuoto della home → **Widget** → **KWGT**.
2. Scegli la misura **4×4** (l'immagine è quasi quadrata) e posizionala.
3. Tocca il widget appena messo: si apre KWGT. Scegli di **creare un widget nuovo/vuoto**
   (non un preset già pronto). Si apre l'editor.

**2. Crea i due Global** (nella radice dell'editor, la prima schermata)
1. Scheda **Globals** → **+** → tipo **Lista**, nome `squadra`.
   Voci, una per squadra: `AZZ`, `URBA`, `EET`, `FCRB`, `JAPO`, `LLT`, `CANI`, `TC`.
   Valore attuale: `AZZ` (la tua).
2. Ancora **+** → tipo **Lista**, nome `sezione`.
   Voci, in quest'ordine: `top`, `flop`, `squadre`, `settimana`, `mercato`. Valore attuale: `top`.

Tutto minuscolo per le sezioni, maiuscolo per le sigle, senza spazi: diventano parte
dell'indirizzo delle immagini.

**3. Il gruppo che riceve il tocco**
1. Scheda **Items** della radice → **+** → **Gruppo sovrapposto** (Overlap Group).
   Rinominalo `sezioni` (facoltativo, aiuta a orientarsi).
2. Apri il gruppo → scheda **Touch** → **+** → azione **Switch Global**,
   Global `sezione`, operazione **Next value**. Dopo `settimana` riparte da `top`.

**4. La prima sezione (top)**
1. Dentro il gruppo `sezioni` → **+** → **Gruppo sovrapposto**. Rinominalo `top`.
2. Apri il gruppo `top` → scheda **Layer** → riga **Visibilità** → tocca l'icona a destra
   della riga e scegli la calcolatrice (formula). Scrivi:

```
$if(gv(sezione) = "top", ALWAYS, NEVER)$
```

3. Dentro il gruppo `top` → **+** → **Immagine**. Nel campo **Bitmap** tocca l'icona della
   formula e scrivi:

```
$"https://fede-russo.github.io/FantaNBA-Widget/widget/" + gv(squadra) + "-top.png?d=" + df(yyyyMMdd) + if(df(H) >= 9, "b", "a")$
```

4. Sempre nell'immagine, aumenta la **Larghezza** finché l'immagine riempie il widget
   nell'anteprima in alto. Per il tema chiaro scrivi `-top-light.png` al posto di `-top.png`.

**5. Le altre sezioni**
1. Nella lista degli elementi seleziona il gruppo `top` (pressione lunga) → **copia** →
   **incolla** dentro `sezioni`. Ripeti fino ad avere cinque gruppi.
2. In ogni copia cambia `top` con `flop`, `squadre`, `settimana` e `mercato` in **due** punti:
   la formula di Visibilità del gruppo e il Bitmap dell'immagine al suo interno.
   Rinomina i gruppi di conseguenza.

**6. Salva**
1. Icona del **dischetto** in alto a destra.
2. Copia di sicurezza (facoltativa): menu **⋮** → **Esporta preset**, nome `FantaNBA`.
   Attenzione: con KWGT gratuito si può esportare ma **non ricaricare** un preset (serve il Pro).
   Senza Pro il widget va trattato con cura: non rimuoverlo dalla home, si modifica con la
   pressione lunga; se lo perdi va rifatto seguendo questa guida.

**Uso**
- **Tocco** sul widget: sezione successiva (il pallino rosso in alto si sposta).
- **Modificarlo**: siccome il tocco cambia sezione, l'editor si apre con la **pressione lunga**
  sul widget → **Modifica widget** (o Impostazioni widget / matita, dipende dal launcher).
- **Cambiare squadra**: editor → **Globals** → `squadra` → scegli la sigla → dischetto.
- **Aggiornamento**: i dati sono pronti di solito entro le 8; KWGT riscarica le immagini a
  mezzanotte e alle 9 (il pezzo `?d=…` della formula). Dopo un'esecuzione manuale del workflow,
  per vederla subito aggiungi `+ "x"` prima del `$` finale delle formule Bitmap.

**Se qualcosa non va**
- **Nessuna immagine**: apri nel browser `https://fede-russo.github.io/FantaNBA-Widget/widget/AZZ-top.png`.
  Se non si apre, il problema è su GitHub (Pages deve pubblicare dal ramo `gh-pages`).
  Se si apre, aggiungi un **Testo** con `$"[" + gv(squadra) + "] [" + gv(sezione) + "]"$`:
  deve mostrare `[AZZ] [top]`, senza spazi né valori vuoti.
- **Funziona nell'editor ma non sulla home**: salva, chiudi KWGT e riapri; se serve svuota la
  cache di KWGT dalle impostazioni dell'app.
- **Un'unica immagine con la formula `gv(sezione)`** nel Bitmap funziona anche, ma a ogni tocco
  scarica l'immagine nuova e quindi è più lenta.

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

## Come funzionano i consigli di mercato

1. **Forma**: per ogni giocatore l'impatto medio a partita per categoria, 60% ultimi 14 giorni
   e 40% stagione. Sono candidati i free agent con almeno 2 partite negli ultimi 14 giorni e
   almeno 18 minuti di media.
2. **Strategia 5 su 8**: l'obiettivo è vincere almeno 5 categorie su 8, non essere discreti in
   tutte. Per ogni categoria si stima la probabilità di vincerla contro ciascuna squadra della lega,
   dalla forza dei 10 giocatori più utili (IR esclusi) e dalla **variabilità** della categoria,
   misurata sullo storico (rubate, percentuali e stoppate oscillano molto più di punti, rimbalzi e
   assist). Da qui la probabilità di vincere il matchup e, per ogni categoria, quanto salirebbe
   migliorandola: è il suo peso nei consigli. Inoltre:
   - **punt**: categorie quasi perse (sotto il 28% di probabilità; 35% per le più variabili)
     pesano pochissimo: non conviene inseguirle, e un free agent può anche peggiorarle;
   - **sicure** (oltre l'85%): pesano meno, ma non si sacrificano;
   - **in bilico**: ricevono quasi tutto il peso, per portarle in alto e vincerle più spesso.
   Nel widget, in fondo: `VITTORIA 58%` e la probabilità di vincere ogni categoria
   (rosso = obiettivo, grigio = punt). Le soglie sono in cima a `fanta_nightly.py`.
3. **Scambio**: per ogni free agent si prova a metterlo al posto di ciascun giocatore della rosa;
   si tiene lo scambio con il guadagno pesato più alto. I 4 free agent con il guadagno maggiore
   finiscono nel widget.
   - **Partite**: il guadagno conta quante partite giocano i due nel resto della settimana di
     matchup e nelle due successive (calendario ESPN). Una partita in più o in meno della media
     vale per metà (`GAMES_FACTOR` in `fanta_nightly.py`): con 10 posti in formazione, nelle
     serate piene qualcuno resta comunque in panchina. Nel widget, a destra della seconda riga:
     `9 VS 7 PART.` = partite del free agent contro quelle di chi esce (bianco se ne ha di più,
     rosso se ne ha di meno). A parità di partite il guadagno è quello a partita.

4. **Limite dei centri**: al massimo 4 centri in rosa (`"max_centers"` in `config.json`),
   contati sulla posizione principale ESPN. Con la rosa già a 4 centri, un free agent centro
   (`C` accanto al nome) viene proposto solo al posto di un altro centro. In fondo al widget:
   `CENTRI 3/4`.
5. **Lista ESPN dei free agent**: esclude gli infortunati (OUT) e segnala chi è in **waiver**
   (`WAIVER` in rosso: si può reclamare ma non arriva subito). Se la lista non si legge, i
   consigli escono comunque, senza limite dei centri.

Le altre posizioni del lineup non sono considerate. `INF` accanto al giocatore da tagliare =
infortunato secondo ESPN.

## Analisi della rosa e del mercato (con gli infortuni)

Ogni mattina, dopo il widget, `analisi_squadra.py` pubblica una pagina di analisi:

- la tua squadra: https://fede-russo.github.io/FantaNBA-Widget/analisi.html
- le altre: `analisi/<SIGLA>.html` (link in fondo alla pagina); i dati in `analisi.json`

Cosa contiene:
1. **Mosse consigliate**: i free agent migliori per la tua squadra, al posto di chi, cosa cambia
   per categoria e due alternative per il taglio (se un giocatore vuoi tenerlo, guarda quelle).
2. **La tua rosa**, giocatore per giocatore: valore atteso nei prossimi 21 giorni e forma attuale,
   più il miglior free agent che lo sostituirebbe.
3. **Free agent legati agli infortuni**: chi rende di più (o di meno) perché manca un compagno.

**Come entrano gli infortuni** (elenco ufficiale ESPN, con la data di rientro stimata):
- *propri*: le partite che un giocatore salterà nei prossimi 21 giorni abbassano il suo valore;
- *dei compagni*: per ogni compagno di squadra NBA oggi fuori e importante (almeno 24 minuti o
  12 tiri di media) si confronta il rendimento del giocatore nelle partite **con** e **senza** di lui
  (almeno 3 per parte). Se la differenza è netta, il valore atteso usa la forma attuale fino alla
  data di rientro e la resa "con lui" dopo. Esempio: Dosunmu rende +0.08 senza Edwards e −0.28
  con lui; con Edwards stimato di ritorno il 21/12, il suo valore sulle 3 settimane scende.
- le date ESPN sono stime e spesso slittano; i campioni piccoli sono "ammorbiditi" verso la
  media stagionale.

Si lancia da solo nel workflow; a mano: `python analisi_squadra.py --squadra AZZ --giorni 28`
(servono i Secrets ESPN come variabili d'ambiente). L'orizzonte si cambia anche con
`"analysis_days"` in `config.json`.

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
