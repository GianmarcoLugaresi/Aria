# Privacy

Aria è pensata per non mandare in giro quello che dici. Questa pagina elenca, senza giri di parole, cosa resta sul tuo computer, cosa esce e cosa viene salvato.

## Cosa resta sul computer

- **L'audio**: il microfono è letto dal programma in locale; la trascrizione la fa Whisper (o il riconoscimento di macOS) sul tuo Mac. Nessuna registrazione viene inviata a nessuno.
- **Il chatbot e la voce** girano in locale.
- **La memoria**: fatti che hai detto di te (nome, città, impegni, gusti), il riassunto dell'ultima conversazione e i timer, in `~/.aria` (`memoria.db`, `timers.json`, `voce.txt`). Aria impara solo da ciò che dici, con regole esplicite, non con il chatbot.
- **Cosa Aria sa di te (0.5)**, sempre in `memoria.db`: oltre ai fatti e al profilo, i **luoghi** («dove ho messo…»), le **date** importanti (compleanni), i **pareri** che ha dato (quale delle due cose ha scelto), le **tue frasi** (solo frasi tue, non comandi, tenute fino a un anno per «prima mi dicevi» e «cosa ti avevo detto di…»), le preferenze sulle risposte e le parole che le hai insegnato. Nelle Impostazioni, «Cosa sa di me» le mostra e le cancella una per una, e «Dimentica tutto» (con conferma) toglie tutto.
- **Modalità privata**: finché è accesa Aria non salva niente di nuovo (né memoria né frasi tue né diario, spese, mazzi di ripasso, punto dei podcast e delle letture), e nei log al posto delle parole restano segni oscurati. Cancellare si può sempre.
- **Lo schermo**: se accendi la lettura dello schermo, lo cattura solo quando glielo chiedi; l'immagine sta in un file temporaneo cancellato subito dopo. Vale anche quando le dici di cliccare qualcosa che l'app non dichiara per nome: fotografa solo la finestra davanti, ne legge le scritte e cancella la foto. Mai in modalità privata, e mai se la lettura dello schermo è spenta.

## Cosa esce in rete

| Quando | Verso dove | Cosa |
|---|---|---|
| prima installazione, cambio modelli e cambio lingua (la voce inglese) | Hugging Face | il nome del modello (e l'indirizzo IP, come ogni download) |
| «che tempo fa?» | Open-Meteo | il nome della città (o le coordinate) |
| «cerca…», fatti che cambiano, ricerche e documenti sui fatti | DuckDuckGo e altri motori (via `ddgs`), Wikipedia, le pagine trovate | il testo della domanda; per i documenti, le pagine pubbliche lette |
| briefing del mattino | il feed delle notizie (ANSA di fabbrica) | una richiesta di quel feed |
| 0.5: «notizie su…» | DuckDuckGo (via `ddgs`) o il tuo SearXNG; senza argomento il feed (ANSA, BBC News) | l'argomento detto |
| 0.5: cambio valute | la Banca Centrale Europea | una richiesta dei tassi (tenuti 6 ore) |
| 0.5: radio | Radio Browser (per le stazioni che non sono Rai), poi lo stream della radio | il nome della stazione |
| 0.5: podcast | iTunes (ricerca) e il sito del podcast | il nome del podcast |
| 0.5: «leggimi questo articolo» | il sito dell'articolo (solo siti pubblici) | una richiesta di quella pagina |
| 0.5: Home Assistant (se lo colleghi) | il tuo Home Assistant, di solito in casa | i comandi per luci, prese e scene, con il tuo token |
| 0.5: estensioni (se le accendi) | il programma che hai collegato, sul tuo computer | quello che gli chiedi; se quel programma va su internet, esce dal computer |
| 0.5: voce inglese, voce naturale grande, Smart Turn, ZONOS3-Mini (solo se li accendi) | Hugging Face | il nome del modello, una volta |

Niente telemetria, niente account. Le chiamate, i messaggi, le mail e le stampe non passano da nessun servizio di Aria: partono dal tuo Mac con le app di sempre (Telefono, Messaggi, Mail, stampante), solo dopo il tuo «sì», e Aria non spedisce mai una mail.

## Cosa viene salvato su disco

| Cosa | Dove | Note |
|---|---|---|
| Configurazione e carattere | `~/Library/Application Support/Aria/` | `config.yaml`, `settings.json`, `persona.md` |
| Memoria, timer, voce scelta | `~/.aria/` | si cancella togliendo la cartella |
| Log | `~/Library/Logs/Aria/` (`app.log`, `backend.log`) | contengono le frasi trascritte e le risposte; si possono cancellare |
| Modelli | `~/.cache/huggingface/hub` | si tolgono dal cestino delle Impostazioni |
| Diario e spese | nella cartella di Aria, come file di testo: «Diario AAAA-MM» e «Spese AAAA-MM» (e le tue liste e canzoni) | sono file tuoi: apri, leggi e cancella come vuoi |
| Copie di sicurezza delle liste | nella cartella di Aria, in `.aria-copie` | le ultime 20, prima di togliere righe da una lista |
| Punto dei podcast e della radio, letture | `~/.aria/podcast.json`, `radio.json`, `letture.json` | l'ultimo punto e l'indirizzo o il nome del file; mai il testo né il titolo; non si scrivono in modalità privata |
| Mazzi di ripasso | `~/.aria/ripasso/` | domande e risposte brevi scritte dal chatbot dai tuoi documenti, e le date di ripasso |
| Backup | dove decidi tu, come file zip | contiene memoria, impostazioni, configurazione, carattere, timer e voce; mai modelli, log, registrazioni, token o variabili delle estensioni |
| Token di Home Assistant | Portachiavi di macOS (servizio «Aria Home Assistant»), oppure `~/.aria/homeassistant_token` leggibile solo da te | non finisce mai nei log |
| Registrazioni delle tue frasi | `~/.aria/utterances` | **solo** se accendi `audio.save_utterances` (spento di fabbrica) |

Nei log, i testi scritti da altri (appunti copiati, mail, pagine lette, notizie, risposte delle estensioni) non si scrivono: restano solo la lunghezza o il nome del sito. Le registrazioni fatte con l'accordatore aperto non si salvano mai.

## Permessi

Microfono (sempre); Registrazione schermo e Accessibilità (lettura dello schermo, e per cliccare e scrivere nelle app); Automazione (la prima volta che usa Calendario, Promemoria, Musica, Mail, Messaggi o il browser per «leggimi questo articolo»); Contatti e Messaggi (per telefonare e scrivere); Fotocamera (solo se accendi «Leggere con la fotocamera»). Ognuno si revoca dalle Impostazioni di Sistema. Cliccare e scrivere nelle app usa mouse e tastiera solo quando lo chiedi tu a voce; quello che legge nelle finestre (nomi di pulsanti e campi, testi) non si salva e non finisce nei log; la frase che hai detto, testo da scrivere compreso, resta nei log come tutte le altre (mai in modalità privata).

## Cancellare tutto

`./app/uninstall.sh` (e rispondi di sì), poi, se vuoi, `rm -rf ~/.cache/huggingface/hub/models--*`.
