<p align="center"><img src="docs/icon.png" alt="Icona di Aria" width="104"></p>
<h1 align="center">Aria</h1>
<p align="center"><b>Comanda il Mac con la voce. Open source e 100% in locale.</b><br>
Un'alternativa open source a ChatGPT Skydive che gira tutta sul tuo Mac.<br>Niente cloud, niente account, niente abbonamento.</p>

<p align="center"><img src="docs/demo.gif" alt="Aria compila a voce un modulo di prenotazione: scrive nome, cognome e messaggio, poi chiede un sì prima di cliccare Send" width="820"></p>
<p align="center"><sub>Registrazione vera: il motore di Aria muove il mouse e scrive in una finestra dimostrativa. Le frasi le sono state passate come testo invece che a voce, e le didascalie sono state aggiunte dopo.</sub></p>

<p align="center"><a href="README.md">English</a> · <a href="#installare">Installare</a> · <a href="#cosa-puoi-dire">Cosa puoi dire</a> · <a href="#aria-e-chatgpt-skydive">Aria e Skydive</a> · <a href="#mouse-e-tastiera-le-regole">Sicurezza</a></p>

Di' **«Ehi Aria»** e racconta al Mac cosa fare: cliccare un pulsante, compilare un modulo, dettare un messaggio o fare più cose di fila. Aria è anche un'assistente per tutti i giorni: timer, promemoria, calendario, meteo, musica e domande.

Il riconoscimento della voce, il modello linguistico e la voce girano tutti sul chip Apple del tuo Mac. La tua voce e il tuo schermo non vengono mai caricati da nessuna parte. Aria parla italiano e inglese.

## Cosa puoi dire

| Tu dici | Aria fa |
|---|---|
| «Clicca su Salva» · «Clicca sul secondo risultato» | Clicca pulsanti, link, icone e voci di menu |
| «Scrivi Luca nel campo nome e Rossi nel cognome» | Compila più campi, uno dopo l'altro |
| «Scrivi qui domani non posso venire, ho il dentista» | Scrive dove hai il cursore |
| «Apri Safari, cerca i voli per Roma e clicca sul primo risultato» | Fino a 14 passi con una frase sola |
| «Mostra i numeri», poi «Clicca il sette» | Mette un numero su tutto ciò che si può cliccare, per le icone senza nome |
| «Scorri giù» · «Comando C» · «Annulla l'ultima modifica» | Scorrimento, tasti e scorciatoie |
| «Metti un timer di dieci minuti» · «Ricordami di chiamare Anna alle sei» | L'aiuto di tutti i giorni, senza aprire app |

## Aria e ChatGPT Skydive

Il 14 dicembre 2026 OpenAI ha annunciato [Skydive](https://openai.com/index/meet-skydive/), che permette a ChatGPT di usare il tuo Mac mentre gli parli. Aria porta la stessa idea nell'open source e sul tuo computer. Non sono la stessa cosa, quindi ecco un confronto onesto:

| | Aria | ChatGPT Skydive |
|---|---|---|
| Dove gira l'AI | Sul tuo Mac | Schermo e microfono vengono trasmessi al modello di OpenAI |
| Prezzo | Gratis | Serve ChatGPT Pro o Business Premium, con un limite di ore a settimana |
| In Europa | Funziona ovunque | Non ancora disponibile per gli utenti Pro di SEE, Regno Unito e Svizzera |
| Codice | Aperto, licenza MIT | Chiuso |
| Senza internet | Sì, dopo aver scaricato i modelli (meteo, ricerche e notizie hanno bisogno di internet) | No |
| Come si usa | Dici i passi e Aria fa esattamente quelli | Chiedi un compito, anche complesso, e lo porta a termine |
| Piattaforma | Mac con chip Apple, macOS 26 o successivo | App di ChatGPT per Mac |

**Scegli Skydive** se vuoi un agente che si occupi da solo di un compito intero. **Scegli Aria** se vuoi qualcosa di privato, gratuito e prevedibile.

<sub>I dati su Skydive vengono dall'annuncio di OpenAI, letto il 16 dicembre 2026. Aria è un progetto indipendente, non affiliato a OpenAI né approvato da OpenAI. ChatGPT e Skydive sono nomi di prodotti di OpenAI.</sub>

## Cosa serve

- **Mac con chip Apple** (M1 o successivi), 16 GB di RAM consigliati.
- **macOS 26 o successivo**: l'app usa il vetro Liquid Glass e il riconoscimento vocale integrato di macOS 26. Su versioni precedenti non si apre.
- Circa 7 GB liberi su disco (l'app pesa 1,6 GB una volta decompressa, i modelli altri 3,5 GB).
- Gli strumenti di Xcode da riga di comando (`xcode-select --install`) **solo se la compili tu** dai sorgenti.

Su **Windows** esiste una versione sperimentale (vedi sotto). Linux e Intel Mac non sono supportati dall'app, ma il «cervello» Python si può usare da terminale.

## Installare

### Scaricando l'app (il modo più semplice)

1. Dalla pagina delle [Release](https://github.com/GianmarcoLugaresi/Aria/releases) scarica `Aria-0.5.0-macos-arm64.zip` (circa 0,5 GB) e decomprimilo: dentro c'è `Aria.app`, con Python e tutte le librerie già dentro.
2. Trascina `Aria.app` nella cartella **Applicazioni**.
3. L'app non è firmata con un certificato Apple a pagamento (non è «notarizzata»), quindi la prima volta macOS non la apre. Dal Terminale, una volta sola:

   ```bash
   xattr -dr com.apple.quarantine /Applications/Aria.app
   ```

   (oppure: prova ad aprirla, poi Impostazioni di Sistema ▸ Privacy e sicurezza ▸ **Apri comunque**).
4. Aprila. Alla prima apertura scarica i modelli (circa 3,5 GB: nel menu in alto compare «Primo avvio: sto scaricando i modelli…») e macOS chiede il permesso per il microfono: concedilo. Quando il menu dice che è pronta, di' «Hey Aria». Parte nella lingua del Mac (italiano se il Mac è in italiano, altrimenti inglese): si cambia quando vuoi da **Impostazioni ▸ Lingua**.
5. Per farla cliccare e scrivere, dalle il permesso Accessibilità: icona nella barra dei menu ▸ **Impostazioni** ▸ **Cosa può fare Aria sul tuo Mac** ▸ **Dai il permesso…**, poi accendi Aria nell'elenco che macOS apre.

### Compilandola tu dai sorgenti

```bash
git clone https://github.com/GianmarcoLugaresi/Aria.git
cd Aria
./app/install.sh
open ~/Applications/Aria.app
```

Lo script crea un ambiente Python 3.12 nativo in `~/Library/Application Support/Aria`, installa le librerie, compila l'app, crea la configurazione (`config.yaml`) e il carattere (`persona.md`) e scarica i modelli. Si può rilanciare per aggiornare senza perdere la configurazione.

Per togliere tutto: `./app/uninstall.sh` (o, per l'app scaricata, vedi [docs/installazione.md](docs/installazione.md)). Altre istruzioni e i permessi facoltativi (schermo, Accessibilità, Automazione) sono nello stesso file.

## Usarla

| | |
|---|---|
| Svegliarla | «Hey Aria», anche tutto d'un fiato («Hey Aria, che tempo fa domani?»), oppure **⌥ Spazio** |
| Fermarla mentre parla | ⌥ Spazio di nuovo, oppure di' «basta» o «aspetta» |
| Cambiare voce, silenziare il microfono, avviarla all'accesso | menu dell'icona nella barra dei menu |
| Scegliere lingua, modelli e poteri | menu ▸ **Impostazioni…** |
| Capire cosa succede | menu ▸ **Mostra i log** |

Qualche frase: «che ore sono a Tokyo?», «mettimi un timer di dieci minuti», «scrivimi una poesia per mia madre» (la salva nella cartella che hai scelto), «ricordami domani alle nove di chiamare Marco», «secondo te meglio il mare o la montagna?», «dov'è il pulsante Esporta?».

## Mouse e tastiera: le regole

- **Solo le tue parole muovono il mouse.** I clic e la scrittura non partono mai dal chatbot, da una pagina web o da un testo sullo schermo.
- **Prima chiede.** Davanti a Invia, Elimina, Compra, Paga o Pubblica aspetta un «sì» a voce.
- **Alcuni posti sono vietati.** Aria non scrive mai nei campi password, nei gestori di password, nel Terminale o nelle finestre di sistema.
- **La fermi quando vuoi.** Muovi il mouse, premi Esc o di' «stop».
- **Non tira a indovinare.** Se non capisce un passo, non fa niente e ti dice quale.

## A che punto è

Aria è un progetto giovane, fatto da una persona sola.

- **Provato:** più di 4.700 prove automatiche. I clic e la scrittura sono stati provati anche con mouse e tastiera veri, con 95 frasi in stile parlato, in una finestra di prova fatta apposta.
- **Ancora da provare sul campo:** le app di tutti i giorni come Chrome, Spotify, Discord e VS Code, e funzioni come telefonate, messaggi, Mail, stampa e fotocamera dell'iPhone.

**La cosa più utile che puoi fare è provarla nelle tue app.** Se una frase non funziona, [apri una segnalazione](https://github.com/GianmarcoLugaresi/Aria/issues/new) con l'app e le parole che hai detto. Se l'idea ti piace, una stella aiuta altre persone a trovarla.

## Privacy

Audio, trascrizioni, memoria e modelli restano sul tuo computer. Si esce in rete solo per: i modelli (Hugging Face, la prima volta), il meteo (Open-Meteo: la città), Wikipedia e la ricerca web quando chiedi fatti che cambiano (il testo della domanda), le pagine che legge per scrivere un documento sui fatti. L'elenco completo, cosa viene salvato su disco e come cancellarlo sono in [docs/privacy.md](docs/privacy.md).

I poteri sul Mac (promemoria, calendario, musica, app, Scorciatoie, schermo) si accendono e spengono uno per uno dalle Impostazioni; quelli che guardano lo schermo, la fotocamera e le estensioni sono spenti di fabbrica. Tutto quello che esce dal Mac o tocca un'altra app (chiamate, messaggi, stampa, app con documenti non salvati) parte solo dopo un tuo «sì» a voce. Cliccare e scrivere nelle app parte subito con i comandi semplici; il «sì» si chiede solo prima di ciò che non si può annullare (pulsanti come Invia o Elimina, Invio che manda un messaggio, svuotare il Cestino, uscire dall'account). Le mail Aria non le manda mai: prepara solo bozze.

## Come funziona

```
microfono ─► «Hey Aria» ─► rilevamento voce ─► riconoscimento (Whisper) ─► chatbot locale ─► voce (Pocket TTS) ─► altoparlanti
                                                         │                     ▲
                                                         └─► strumenti: ora, meteo, timer, calcoli, ricerca, file, app…
```

- Il **chatbot** è un modello piccolo (Gemma 3 4B) che gira sul tuo Mac con Apple MLX; il riconoscimento vocale è Whisper (o quello integrato di macOS, se lo scegli); la voce è Pocket TTS. I modelli si scaricano la prima volta (circa 3,5 GB) e si gestiscono dalle Impostazioni.
- I modelli piccoli sbagliano facilmente, quindi Aria li guida: le richieste ovvie (ora, meteo, timer, calcoli, «ricordati che…») le riconosce il programma e non il chatbot; le risposte sono tenute corte e senza formule da assistente; ogni potere sul computer parte solo da una richiesta detta da te, mai da quello che scrive il modello.
- Dopo ogni risposta resta in ascolto qualche secondo: puoi continuare a parlare senza richiamarla, e puoi interromperla.

Più dettagli in [docs/come-funziona.md](docs/come-funziona.md).

<details>
<summary><b>Tutte le novità della versione 0.5 (71 funzioni)</b></summary>

La 0.5 aggiunge 71 funzioni. Quelle **provate** hanno prove automatiche; quelle **da provare sul Mac vero** sono scritte e provate con un Mac finto, ma nessuno le ha ancora viste girare davvero (sono segnate così nelle [note di versione](docs/novita-0.5.md), che le elencano tutte).

- **Il giorno**: cronometro, pomodoro, cambio valute, spese a voce, abitudini e medicine, routine «buonanotte» e «buongiorno», comandi doppi («metti un timer di 10 minuti e la musica»), sveglia gentile e avvisi prima degli impegni, spostare impegni e segnare fatti i promemoria.
- **Memoria**: «dove ho messo…?», compleanni, diario a voce, «cosa ti avevo detto di…?», «prima mi dicevi che…», modalità privata (non salva niente), risposte come le vuoi tu. Nelle Impostazioni una pagina «Cosa sa di me» per vedere, correggere e cancellare.
- **Conversazione più naturale**: reagisce, chiede solo il pezzo che non ha capito, ha pareri suoi, saluta come le persone, ti propone di cosa parlare, un carattere che regoli (ironica, diretta, curiosa), voce che segue l'umore. Davanti a un momento difficile dice un testo fisso con i numeri d'aiuto.
- **Voce**: parla più piano o più veloce, sottovoce di notte, impara parole nuove, se la interrompi poi riprende da dove era.
- **Sul Mac** (ognuno con il suo interruttore, e con un «sì» prima delle cose che non si possono annullare): telefonare e mandare messaggi, leggere la posta e preparare bozze (non spedisce mai), chiudere app, stampare, trovare file con Spotlight, usare quello che hai copiato, cliccare e scrivere nelle app, guardare con la fotocamera dell'iPhone (spenta di fabbrica), luci e casa con le Scorciatoie o con Home Assistant, comandi tuoi.
- **Sapere**: notizie per argomento, radio e podcast, cucina passo passo, giochi, metronomo e accordatore, «leggimi questo articolo» o un libro EPUB, ripasso per gli esami, pratica d'inglese, interprete italiano-inglese, laboratorio canzoni.
- **Nuove Impostazioni**: carattere, come vuoi le risposte, i tuoi comandi, Home Assistant, backup e ripristino, estensioni MCP (spente di fabbrica), vetro Liquid Glass su macOS 26.
- **Solo testo e schermatina nuova del Mac** (in più, chieste dopo): Impostazioni → «Aria può parlare?» → «No, solo testo» fa rispondere per iscritto e risparmia 0,5 GB di memoria (2,1 GB con la voce naturale); la schermatina ora scende da sotto il notch ([dettagli](docs/novita-0.5.md)).
- **Modelli nuovi, tutti spenti di fabbrica**: «Capisce quando hai finito di parlare» (Smart Turn), ascolto in diretta, voce naturale grande (serve un Mac con almeno 24 GB), voce di serie nuova ZONOS3-Mini (serve un mlx-audio più recente: finché manca resta la voce di prima).

Da sapere subito: telefonate, messaggi, Mail, stampa, fotocamera, radio e podcast, lettura di pagine, ascolto in diretta e Smart Turn **non sono ancora stati provati sul Mac vero**. Cliccare e scrivere nelle app è stato provato con mouse e tastiera veri solo in una finestra di prova fatta apposta, non ancora nelle app di tutti i giorni (Chrome, Spotify, Discord, VS Code compresi). Smart Turn è spento perché giudica soprattutto dall'intonazione e può tagliarti a metà frase. Su Windows le funzioni da Mac rispondono come nella 0.4 e le nuove pagine delle Impostazioni non ci sono (vedi [windows/README.it.md](windows/README.it.md)).

Tutti i dettagli, cosa è provato e cosa no: [docs/novita-0.5.md](docs/novita-0.5.md).

</details>

## Windows (sperimentale)

In [windows/](windows/) c'è una versione per Windows 10/11: stessa schermata e stesso cervello, in italiano e in inglese come l'app per Mac (menu *Lingua* dell'icona, installer in due lingue), con chatbot in Ollama e Whisper con faster-whisper. È stata provata solo in parte e senza un PC Windows vero: leggi lo [stato onesto](windows/README.it.md) prima di installarla.


## Sviluppo e test

```bash
cd software
python -m pip install -e ".[test]"
python -m pytest -q          # oltre 4000 prove, senza audio né modelli veri
```

I test usano un chatbot e una voce finti. `scripts/humanness.py` fa recitare ad Aria conversazioni di prova con il chatbot vero e misura i difetti tipici dei modelli piccoli (risposte lunghe, domanda in fondo a ogni frase, formule da psicologo…). Vedi [docs/sviluppo.md](docs/sviluppo.md).

## Limiti noti

- È sviluppata e provata su un solo Mac (M2 Pro, 16 GB, macOS 26). Altre configurazioni possono dare sorprese. Molte funzioni della 0.5 sono provate solo con un Mac finto: l'elenco è nelle [note di versione](docs/novita-0.5.md).
- Un chatbot da 4 miliardi di parametri resta piccolo: ogni tanto scrive una frase strana, e i testi che produce vanno riletti prima di usarli. Un modello più grande (nelle Impostazioni) risponde meglio ma usa molta più memoria.
- Con le casse del Mac il microfono sente anche Aria: l'interruzione a voce usa il filtro eco di macOS e funziona meglio con le cuffie.
- Il riconoscimento di «Hey Aria» può sbagliare in ambienti rumorosi. La scorciatoia ⌥ Spazio può essere già usata da un'altra app.
- L'inglese è più recente dell'italiano: le regole coprono gli strumenti principali, il resto passa dal chatbot; provato con test automatici e con Whisper vero sulla voce di sistema inglese, non con molte voci e accenti reali. La voce naturale (Qwen3-TTS) c'è solo in italiano, e le configurazioni per Raspberry Pi / Piper in `software/` hanno ancora una voce italiana (il cambio lingua vale per l'app Mac e per la versione Windows, che usano Pocket TTS).

## Licenza e modelli

Il codice è sotto [licenza MIT](LICENSE). I modelli scaricati hanno licenze proprie (Gemma ha le sue condizioni d'uso, Pocket TTS è CC-BY-4.0, Qwen3-TTS è Apache-2.0): l'elenco è in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
