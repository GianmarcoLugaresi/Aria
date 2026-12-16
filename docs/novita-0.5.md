# Novità della 0.5

[English version](whats-new-0.5.md)

La 0.5 aggiunge 71 funzioni. In più, chieste dopo, ci sono due novità che non rientrano in quel conto: «solo testo» e la schermatina nuova del Mac (sono segnate «in più»). Questa pagina elenca tutto, con lo stato di ciascuna cosa detto onestamente:

- **Provata**: funziona ed è coperta da prove automatiche (con un Mac, un chatbot e una voce finti).
- **Da provare**: è scritta e provata con i finti, ma non ancora sul Mac vero (o a orecchio). Dovrebbe funzionare; se qualcosa non torna, segnalalo.

Le frasi tra virgolette sono quelle con cui le funzioni sono state provate. Le sigle tra parentesi (CONV-01, MAC-05…) sono i nomi interni delle funzioni.

**Regole che valgono per tutto**

- Tutto quello che esce dal Mac o tocca un'altra app (telefonare, mandare messaggi, stampare, chiudere app con documenti non salvati, usare un'estensione) parte **solo dopo un «sì» pieno** detto subito dopo la domanda. Prima Aria ti rilegge cosa sta per fare. Qualunque altra risposta annulla tutto. Fa eccezione il cliccare e lo scrivere nelle app (MAC-10, MAC-11): i comandi semplici partono subito, e il «sì» pieno si chiede solo prima di ciò che non si può annullare (pulsanti come Invia, Elimina, Compra, Paga, Pubblica; Invio quando manderebbe un messaggio in chat o in posta; svuotare il Cestino; uscire dall'account).
- Aria **non manda mai mail**: prepara solo bozze.
- Questi strumenti non li può lanciare il chatbot, solo una frase detta da te.
- I testi scritti da altri (appunti copiati, mail, pagine web, notizie) Aria li legge ma non li prende mai come ordini, e non restano nella cronologia.
- Ogni potere nuovo ha il suo interruttore in Impostazioni. I poteri **spenti di fabbrica** sono segnati qui sotto.

## Il giorno

- **Cronometro** (GIORNO-01): giri, stato, azzera; resta anche dopo un riavvio. «Per dieci minuti» è un timer, non un cronometro. Provata.
- **Pomodoro** (GIORNO-02): 25 minuti di concentrazione e 5 di pausa, quattro volte o come scegli tu; salta la pausa, dice a che punto sei. «Metti il pomodoro» resta la cucina. Provata.
- **Cambio valute** (GIORNO-14): tassi della BCE, tenuti 6 ore; senza rete dice l'ultimo cambio che conosce. Bitcoin e rubli non li fa: passano alla ricerca. Provata.
- **Spese a voce** (GIORNO-11): un file «Spese AAAA-MM» nella cartella di Aria, totali per categoria, mese scorso o per nome, annulla l'ultima (con copia). Provata.
- **Togliere dalle liste** (GIORNO-05): solo dalle liste scritte da Aria; prima fa una copia di sicurezza (le ultime 20 stanno in `.aria-copie`); svuotare chiede conferma. Provata.
- **Abitudini e medicine** (GIORNO-12): richiami ogni N ore (dalle 8 alle 22), ogni giorno a un'ora o in certi giorni; per le medicine richiama dopo 15 minuti finché dici «fatto». Provata.
- **Sveglia gentile** (GIORNO-13): musica che sale piano o un suono che cresce, poi buongiorno, meteo e agenda. Da provare sul Mac vero (Musica e volume). Aria deve essere accesa e il Mac sveglio: con il Mac in stop la sveglia non suona.
- **Avvisi prima degli impegni** (GIORNO-07): dieci minuti prima, ma solo se Calendario è già aperto (controlla ogni mezz'ora e dopo ogni «cosa ho oggi?»). Da provare col Calendario vero.
- **Routine** (GIORNO-03): «buonanotte» (dalle 19 alle 4) ferma la musica solo se Musica o Spotify è aperta, abbassa il volume al 30% (mai lo alza), poi gestisce la sveglia: se domattina ce n'è già una te la dice, altrimenti chiede «A che ora ti sveglio domani?». «Buongiorno» (dalle 4 alle 12, come prima frase) fa il briefing dopo la musica. Una volta per notte e per mattina; si può spegnere (vedi [configurazione](configurazione.md)). Da provare: se il volume della sveglia (il Mac resta al 30%) basta.
- **Comandi doppi** (GIORNO-04): «apri Safari e vai su GitHub», «metti un timer di 10 minuti e la musica», «che ore sono e che tempo fa», fino a tre. Solo comandi senza testo libero; mai con telefonate, messaggi, casa, promemoria o liste. Provata.
- **Spostare impegni e togliere promemoria** (GIORNO-06): con conferma; il promemoria si segna fatto, non si cancella; per gli impegni ricorrenti o di tutto il giorno spiega cosa fare. Da provare (AppleScript di Calendario e Promemoria).

## La voce

- **Parla più piano / più veloce** (VOCE-03): da 0,8 a 1,3 volte, senza cambiare il tono. Provata; da ascoltare la qualità del rallentato.
- **Sottovoce di notte** (VOCE-04, potere «Voce bassa di notte»): dalle 22:30 alle 7 parla più piano; «parla sottovoce» la abbassa ancora; «alza il volume» la riporta piena fino alle 7. Da provare: la soglia di «stanza silenziosa» va tarata sul Mac vero.
- **Impara parole nuove** (VOCE-08): te la fa compitare; se sbaglia, «no» e la compiti tu; le forme sbagliate diventano correzioni automatiche. Da provare a voce: come il riconoscimento vero scrive le lettere compitate.
- **Interrotta, riprende** (VOCE-09): dopo «aspetta» o «scusa» dice «Scusa, dimmi.»; con «continua» o «dicevi?» risponde «Sì, dicevo.» e riparte dalla frase tagliata. Da provare a voce con le casse vere (il punto esatto del taglio).
- **Voce che segue l'umore** (CONV-13): se sei giù, stanco o ansioso, per il resto della conversazione parla un po' più piano e a volume più basso; se sei contento, un po' più vivace; dopo le 23 un po' più calma. Si spegne con `human.voice_mood: false`. Da ascoltare.
- **Solo testo** (in più, chiesta dopo): Impostazioni, prima voce in alto, «Aria può parlare?» → «Sì, parla a voce» / «No, solo testo». Con «No» Aria risponde solo per iscritto; tu continui a parlarle a voce. Nessun modello della voce viene caricato né scaricato: misurato il 16/12/2026 su un M2 Pro, 0,5 GB di memoria in meno con la voce di serie e 2,1 GB in meno con la voce naturale (ZONOS non misurata). Cambiando, Aria si riavvia (una decina di secondi). Ogni frase compare intera appena è pronta e resta il tempo di leggerla (18 caratteri al secondo, `human.read_chars_per_s` in `config.yaml`); l'ascolto si allunga di quanto ti manca da leggere. Un suono leggero, una bollicina, avvisa che ha scritto: la prima frase si sente, le altre appena, di notte più piano; si spegne con «Suono quando scrive», sotto la stessa scelta. Timer e avvisi suonano tre volte e il testo resta almeno otto secondi. I comandi sulla voce («cambia voce», «parla più piano») rispondono che adesso scrive soltanto. Senza la finestra delle Impostazioni (Windows, terminale): `python -m aria.models speaks off --config …` e `on` per tornare indietro; in `settings.json` è `"speaks": false`. Provata con le prove automatiche; **da provare dal vivo col microfono vero**.

## La memoria

- **Dove ho messo…?** (MEMO-01): ricorda dove hai messo le cose (vale l'ultima volta). Provata.
- **Compleanni e date importanti** (MEMO-02): dice quanti giorni mancano e l'età se c'è l'anno, al saluto e nel buongiorno. Provata.
- **Diario a voce** (MEMO-03): un file al mese «Diario AAAA-MM» nella cartella di Aria, un titolo per ogni giorno; sa rileggere un giorno. Provata.
- **Cosa ti avevo detto di…?** (MEMO-04): cita solo frasi tue, con la data; se non trova niente lo dice. Provata.
- **Modalità privata** (MEMO-06): finché è attiva non scrive niente (memoria, frasi, diario, spese, mazzi, letture) e nei log restano solo parole oscurate. Provata con una conversazione intera: zero byte cambiati.
- **Impara come vuoi le risposte** (MEMO-07): da un elenco fisso: brevi, complete, niente nome, niente domande, dare del Lei, niente battute. Provata.
- **«Prima mi dicevi che…»** (CONV-11): richiama una frase tua di tra 6 ore e 60 giorni fa, una volta a conversazione. Provata.
- **Cosa sa di me** (MEMO-05, Impostazioni): vedi e correggi profilo, fatti, luoghi, date, pareri e le frasi tue tenute per «prima mi dicevi»; «Dimentica tutto» chiede conferma. Provata.

## La conversazione

- **Prima parola entro un secondo** (CONV-02): un riempitivo adatto a cosa hai detto («Mh, vediamo.», «Mmh, fammi pensare.»…), mai lo stesso di fila. Spento di fabbrica (`turn.filler_after_ms: 0`: con la voce di serie le frasi cortissime cambiano timbro). Da provare a orecchio, con circa 900 ms.
- **Reagisce prima di rispondere** (CONV-03): nelle chiacchiere con un segno chiaro («Ma dai!», «Che bello!», «Mannaggia.», «Eh sì.»), circa una volta su due; mai su domande, richieste o momenti giù. Da provare.
- **Lunga quanto te** (CONV-05): in chiacchiera risponde di una lunghezza vicina alla tua, al massimo due frasi. Da provare. Limite noto: il modello a volte scrive una frase sola ma lunga, e non viene tagliata a metà frase.
- **Domande su quello che hai detto** (CONV-06): al massimo una domanda ogni tre turni (ogni due se è curiosa, ogni quattro se riservata); mai dopo un comando. Provata.
- **Ti propone di cosa parlare** (CONV-07): con «non so di cosa parlare», «dimmi tu», «mi annoio» propone un argomento (un impegno passato, una cosa che ti piace, una cosa leggera); con «raccontami qualcosa» parla lei. Da provare con il modello vero.
- **Chiede solo il pezzo che non ha capito** (CONV-08): «Scusa, a Corriva?» invece di farti ripetere tutto; usa la sicurezza parola per parola del riconoscimento di Apple. Da provare a voce: quanto spesso scatta con errori veri. Va rilanciato `app/install.sh` per ricompilare il programma di supporto.
- **Pareri suoi e disaccordo gentile** (CONV-09): «meglio X o Y?», «preferisci X o Y?»; ricorda cosa ha scelto e resta coerente (mai in modalità privata). Sui tuoi gusti può non essere d'accordo, con un motivo; mai su salute, scelte di vita o fatti. Provata.
- **Le parole del parlato, dosate** (CONV-10): al massimo una in testa alla risposta («Guarda,», «Mah,», «Beh,»), circa quattro risposte su dieci. Da provare; la dose è provvisoria.
- **Saluta come le persone** (CONV-12): «ok allora», «allora niente», «ci sentiamo domani» sono saluti; il congedo ricambia («ciao, a domani» → «A domani!»). Provata.
- **I momenti giù** (CONV-14): davanti a frasi di rischio dice un testo fisso (mai scritto dal chatbot) con il 112 e Telefono Amico (02 2327 2327), poi resta delicata: niente ironia, intercalari o domande personali. Provata; da ascoltare i numeri.
- **Scegli il carattere** (CONV-17, Impostazioni): tre cursori (ironica, diretta, curiosa) che cambiano umore del giorno, franchezza dei pareri e frequenza delle domande; «Come sempre» azzera. Provata.

## Il Mac

Tutte queste funzioni sono state provate **solo con un Mac finto** (AppleScript, stampa, `tel:`, Accessibilità e fotocamera finti); fa eccezione il cliccare e lo scrivere nelle app, provato con mouse e tastiera veri, ma solo in una finestra di prova (vedi sotto). **Da provare sul Mac vero**, salvo dove indicato. Di fabbrica sono accese (tranne la fotocamera) ma chiedono il «sì» prima di agire (per il cliccare e lo scrivere, solo prima di ciò che non si può annullare).

- **Impostazioni del Mac guidate** (MAC-06): apre il pannello giusto e dice i passi. Da provare: gli indirizzi dei pannelli.
- **Chiudere le app** (MAC-07): chiede solo se ci sono documenti non salvati; mai Aria stessa, mai «chiudi tutto».
- **Quello che hai copiato** (MAC-08, potere «Appunti»): lo legge, traduce o riassume; il testo è materiale, mai ordini.
- **Trova i file in tutto il Mac** (MAC-09): con Spotlight; apre il documento più recente, mai programmi.
- **Stampa** (MAC-13): dice cosa e su quale stampante, stampa dopo il «sì».
- **Telefonare dal Mac** (MAC-01): con iPhone o FaceTime; legge nome, tipo di numero e ultime tre cifre, poi aspetta il «sì»; due omonimi → chiede quale. Mai un'altra persona al posto di quella detta.
- **Messaggi dettati** (MAC-02): iMessage e SMS; rilegge parola per parola e manda dopo il «sì»; massimo 300 caratteri. WhatsApp, Telegram e mail restano «non lo so fare».
- **Mail** (MAC-03): mittenti e oggetti delle non lette; le risposte sono solo bozze che mandi tu.
- **Luci e casa** (MAC-04): con le tue Scorciatoie, con conferma; se manca la Scorciatoia dice come crearla.
- **Home Assistant** (MAC-05): solo luci, prese e scene; mai serrature, porte, tapparelle o riscaldamento. Provata con un Home Assistant finto: un server vero non è stato provato.
- **Cliccare e scrivere nelle app** (MAC-10 e MAC-11, che sostituiscono «Scrive dove sei» e «Clic per te»): Aria usa mouse e tastiera per te nell'app che hai davanti, fino a 14 passi di fila:
  - clic su pulsanti, link, icone, voci di menu e righe di elenco («clicca su Salva», «clicca sul secondo risultato», «fai doppio clic su…», «tasto destro su…», «dal menu File scegli Esporta»);
  - scrittura nei campi («scrivi Luca nel campo nome e Rossi nel campo cognome», «scrivi nella barra di ricerca gatti neri e premi invio»);
  - dettatura dove c'è il cursore: «scrivi qui domani non posso venire, ho il dentista» o «scrivi nel campo di testo…». Puoi fermarti mentre parli: le virgole e i punti messi dal riconoscimento non spezzano il testo. Se dici solo «scrivi nel campo di testo», Aria aspetta un momento e poi chiede «Cosa scrivo?»: la frase dopo è il testo, parola per parola;
  - tasti e scorciatoie («premi invio», «comando C», «annulla l'ultima modifica»), scorrimento («scorri giù», «vai in fondo alla pagina») e trascinamento («trascina X su Y»);
  - più cose in fila: «apri Safari, cerca i voli per Roma e clicca sul primo risultato». Per le icone senza nome, «mostra i numeri» mette un numero su tutto ciò che si può cliccare, poi «clicca il sette». Se l'app non dichiara i nomi delle cose e hai acceso uno dei due «Guardare lo schermo», Aria legge le scritte della finestra davanti e clicca quella che hai detto.

  Si ferma subito se muovi il mouse, clicchi o scrivi mentre fa più passi, se premi Esc o se dici «stop». Se non capisce un pezzo della frase, non fa nulla e dice quale pezzo. Se due elementi hanno lo stesso nome, mette i numeri e chiede quale. Mai nei campi password, nel Terminale e simili, nei gestori di password, nelle finestre di sistema e nel pannello «Privacy e sicurezza»; mai parte dal chatbot o da testi letti sullo schermo o sul web, solo da quello che dici tu. Serve il permesso Accessibilità: in Impostazioni, sotto «Cosa può fare Aria sul tuo Mac» ▸ «Cliccare e scrivere nelle app», una riga dice se c'è, e il pulsante «Dai il permesso…» apre l'elenco di macOS. Il potere è `press_type`, acceso di fabbrica; non usa nessun modello AI né memoria in più. Provato con mouse e tastiera veri su un Mac: 95 frasi in stile parlato e 49 controlli, solo dentro una finestra di prova fatta apposta (pulsanti e campi nativi, e una pagina web). **Non ancora provato nelle app di tutti i giorni**, in Chrome e in app fatte come Chrome (Spotify, Discord, VS Code).
- **Guarda con l'iPhone** (MAC-12, potere «Leggere con la fotocamera»): **spento di fabbrica**; la foto si cancella subito.
- **Fa vedere cosa ha fatto** (BASE-01): «fammelo vedere», «dove l'hai messo?» entro 10 minuti apre il file, il promemoria o l'impegno. Da provare.
- **Comandi tuoi** (BASE-02, Impostazioni): una frase tua che esegue due o più passi innocui, per esempio «serata film» → «abbassa il volume al 30», «apri Netflix». Almeno due parole; telefonate e messaggi mai da soli. Provata.

## Sapere

- **Notizie per argomento** (SAPERE-03): «notizie su Ferrari», «aggiornami sulle elezioni», o «le notizie» per i titoli del giorno; ogni notizia con la fonte («Da ANSA: …»). Provata.
- **Radio in diretta** (SAPERE-01): «metti Radio 2», «Rai Radio Tre», «spegni la radio»; se la stazione non c'è, fa come prima e cerca nella musica. Suona in Musica: da provare sul Mac vero (anche i flussi come Radio Deejay). Su Windows si apre nel programma predefinito.
- **Podcast** (SAPERE-02): «metti l'ultima puntata di Muschio Selvaggio», «riprendi il podcast»; ricorda a che minuto eri (mai in modalità privata). Da provare sul Mac vero la riproduzione in Musica.
- **Cucina passo passo** (SAPERE-07): «cuciniamo la carbonara», poi «avanti», «ripeti», «ingredienti»; offre il timer quando un passo ha una durata. Provata.
- **Giochi a voce** (SAPERE-11): indovinelli, quiz, catena di parole, venti domande, anche in inglese. Da provare con il modello vero (nelle venti domande le risposte dipendono dal modello).
- **Metronomo, nota di riferimento e accordatore** (SAPERE-09): «metronomo a 90», «dammi il la», «accordiamo la chitarra» (chitarra, violino, basso). Provato con onde finte; da provare: volume dei clic, se il microfono prende una corda pizzicata, effetto sull'attivazione «Hey Aria».
- **Leggimi un articolo o un libro** (SAPERE-10, potere «Leggere articoli e libri»): la pagina aperta in Safari o Chrome, una notizia appena detta o un libro EPUB della cartella di Aria, a pezzi; «ripeti», «indietro», «salta», «a che punto siamo», «riprendi la lettura» anche giorni dopo. Da provare sul Mac vero: il permesso di Automazione per il browser, pagine con login o paywall, EPUB veri.
- **Ripasso per gli esami** (SAPERE-04): «interrogami sugli appunti di storia», «ripassiamo», «cosa devo ripassare oggi?»; il chatbot scrive le schede dal tuo documento, e le date di ripasso si spostano da sole. Da provare con il modello vero: la qualità delle schede e quanto è severo il giudizio. I PDF fatti di scansioni non si leggono. In modalità privata non salva niente.
- **Allenamento d'inglese** (SAPERE-05): «facciamo pratica di inglese»; risponde solo in inglese e ti corregge alla fine («stop practice» per finire). Da provare sul Mac vero: la prima volta può scaricare la lingua inglese del riconoscimento e il modello della voce inglese.
- **Interprete italiano ↔ inglese** (SAPERE-06): «fammi da interprete»; traduce ogni frase nell'altra lingua (per finire: «basta interprete»). Da provare sul Mac vero: scelta della lingua su frasi corte, qualità delle traduzioni.
- **Laboratorio canzoni** (SAPERE-08): conta le sillabe di un verso, suggerisce rime, commenta un ritornello, tiene le versioni di una canzone in file «Canzone - Titolo.md». Da provare con il modello vero (rime e critiche).

## Voce e ascolto (modelli nuovi)

Tutti e tre i poteri sono **spenti di fabbrica**.

- **Capisce quando hai finito di parlare** (CONV-01, Smart Turn): un modello minuscolo (8,7 MB) che chiude il turno circa mezzo secondo prima. Provato col modello vero, ma **giudica soprattutto dall'intonazione**: con una pausa a metà frase può chiudere prima che tu abbia finito (nelle prove ha detto «ha finito» a 103 frasi tagliate su 120). Per questo è spento: se lo accendi e ti taglia, spegnilo. Da provare a voce.
- **Ascolto in diretta** (VOCE-06): con il riconoscimento di Apple trascrive mentre parli; guadagno piccolo (0,05–0,1 secondi). Con Whisper non cambia niente. Da provare nell'app vera; serve ricompilare il programma di supporto (`app/install.sh`).
- **Voce naturale grande** (VOCE-02, Qwen3-TTS 1.7B): scarica 3,1 GB e funziona solo con la versione Pesante e **solo su Mac con almeno 24 GB di memoria**; su un Mac da 16 GB resta la voce naturale normale. Da provare solo su un Mac da 24 GB in su.
- **Voce di serie nuova** (VOCE-01, ZONOS3-Mini): il motore è pronto, ma serve un mlx-audio più recente (0.6.6 o successivo, la versione inclusa è la 0.5.8). Finché non viene aggiornato, **resta la voce di prima**. Provata in un ambiente a parte. Non disponibile nella versione Leggera.

## Banchi di prova e taratura (per chi sviluppa)

- **Banco della naturalezza** (CONV-15): misure automatiche e ascolto alla cieca; ha fatto trovare e correggere un difetto (frasi come «Niente di che» facevano aspettare troppo). Provata.
- **Taratura KIParla** (CONV-16): lo script c'è, ma i dati non sono stati ancora scaricati (circa 22 MB, licenza CC BY-NC-SA 4.0): finché non lo fai resta la dose di prima. Da fare.
- **Banco dei modelli** (BASE-08): confronta due modelli di riconoscimento, chatbot o voce sulle tue frasi, senza scaricare niente e senza mostrare le frasi nel terminale. Provato solo il caricamento dei dati veri: un confronto vero richiede un secondo modello.

## Piattaforma e interfaccia

- **Cosa sa di me, carattere, come vuoi le risposte, comandi tuoi, routine, Home Assistant, backup, estensioni** (MEMO-05, CONV-17, MEMO-07, BASE-02, GIORNO-03, MAC-05, BASE-07, BASE-03): nuove pagine delle Impostazioni (solo Mac). Compilano e il dialogo con Python è provato, ma **l'aspetto non è stato visto**.
- **Home Assistant, dalle Impostazioni** (MAC-05): scrivi l'indirizzo e il token; il token va nel Portachiavi (provato con una voce di prova) oppure, se non c'è, in un file leggibile solo da te; non finisce mai nei log. C'è «Prova collegamento».
- **Backup** (BASE-07): esporta uno zip con memoria, impostazioni, configurazione, carattere, timer e voce (mai modelli, log, registrazioni, token o variabili delle estensioni) e lo ripristina. Prima di ripristinare salva una copia di quello che c'è; dopo il ripristino tutte le estensioni tornano spente. Provata.
- **Estensioni (MCP)** (BASE-03): programmi installati da te che Aria usa con il protocollo MCP. Potere **spento di fabbrica**. Solo programmi sul computer (stdio): niente HTTP/SSE, niente risorse né prompt. Partono solo da una frase che colleghi tu nelle Impostazioni, chiedono un «sì» (di regola) e non girano mai in modalità privata. Provata con un server finto e con uno vero scritto con l'SDK MCP ufficiale. Quello che chiedi passa a quel programma: se lui va su internet, esce dal computer.
- **Liquid Glass** (BASE-10): da macOS 26 le Impostazioni hanno un aspetto di vetro più chiaro; su macOS più vecchi resta la grafica di prima. Le Impostazioni sono state viste su macOS 27: il vetro sta dietro a schede e righe (messo sulle schede stesse le faceva sembrare vuote). Per la schermatina vedi la voce qui sotto.
- **Schermatina nuova, solo Mac** (in più, chiesta dopo): non sta più in basso, scende da sotto il notch (dal bordo della barra dei menu se il Mac non ha il notch). È un cerchio di vetro con dentro i pallini di sempre (si muovono con la stessa logica: ascolta, pensa, parla) e, sotto, un rettangolo di vetro con quello che dice Aria, in nero; a voce le parole si accendono mentre le dice. Quello che dici tu di serie non si vede più: Impostazioni → «Scritte sullo schermo» → «Mostra anche quello che dico io» aggiunge un secondo rettangolino azzurro con la trascrizione; vale subito, senza riavviare. La barra dei lavori lunghi sta dentro al rettangolo; col microfono silenziato c'è un distintivo arancione sul cerchio. Non ci sono più la scritta dello stato («Ti ascolto», «Ci penso») e il promemoria «⌥ Spazio per fermarla»: il tasto funziona come prima. Da macOS 26 è Liquid Glass vero, con i riflessi; su macOS 13, 14 e 15 è la sfocatura di sistema. Con «Riduci movimento» compare in dissolvenza. Su Windows e nel browser resta la schermatina di prima (`overlay.html`). Vista su un MacBook Pro con macOS 27, in una copia di prova; **da provare su macOS 13-15 e su un Mac senza notch**.

## Altre correzioni

- **«Cosa sai fare?»** rifatto: dice anche le cose nuove, solo quelle accese e che ci sono su quel computer, in sette frasi al massimo. Sul Mac non dice più «non so telefonare».
- **Un nome che somiglia soltanto al tuo resta com'è.** Prima, se ti chiami Mario, «chiama Marco» o «il compleanno di Marco» diventavano «Mario» (il riconoscimento «correggeva» verso il tuo nome). Ora il tuo nome quasi uguale si mette solo quando ti presenti («mi chiamo…», «sono…», «ciao…,»), e la tua città solo dove ci va un luogo («a…», «di…»), mai in una richiesta che nomina una persona. È un comportamento della 0.4 che cambia.
- **Quando qualcosa va storto** Aria dice una frase fissa («Non ci sono riuscita, scusa…») invece del messaggio d'errore del programma, che poteva contenere testo di una pagina o di un libro; nel registro restano solo il tipo d'errore e le righe del programma.
- **Permesso «Registrazione schermo» dopo un aggiornamento**: macOS lasciava nell'elenco la voce della versione vecchia, accesa ma non più riconosciuta, e Aria chiedeva il permesso anche se risultava attivo. Ora, la prima volta che il permesso manca, Aria toglie da sola la sua voce vecchia (una volta sola per ogni versione installata) e ti dice di riaccenderla. Per gli altri permessi (Accessibilità, Microfono) il rimedio è lo stesso a mano: nelle Impostazioni di Sistema togli Aria col meno e riaggiungila.
- **`install.sh` si fermava subito dopo la firma** («IDENTITY…: unbound variable») quando l'app si firma con un certificato («Aria Local» o
  «Apple Development») e lo lanci dal Terminale: la bash di macOS attaccava la «»» al nome della variabile. L'app era già installata e
  firmata, ma i passi dopo (chatbot e modelli) saltavano. C'era già prima della 0.5.
- **Windows**: le funzioni solo da Mac rispondono come nella 0.4 invece di «c'è solo sul Mac» o di rimandare a Impostazioni e Scorciatoie che lì non ci sono; Home Assistant si collega dal file di configurazione; `powers:` vale anche per Smart Turn.

## Da provare

In ordine di cosa conta di più:

1. Chiamate, messaggi, Mail, stampa, fotocamera: con il Mac vero e un iPhone vicino. Cliccare e scrivere nelle app (Accessibilità): nelle app di tutti i giorni, Chrome, Spotify, Discord e VS Code compresi.
2. Calendario e Promemoria (spostare impegni, avvisi prima degli impegni), sveglia gentile e routine «buonanotte» / «buongiorno».
3. Radio e podcast in Musica; «leggimi questo articolo» con Safari e Chrome (permesso Automazione).
4. Ascolto: Smart Turn (se ti taglia a metà frase, spegnilo), ascolto in diretta, interruzione e ripresa con le casse vere, chiedere solo il pezzo non capito.
5. A orecchio: riempitivi (`turn.filler_after_ms` a circa 900), voce che segue l'umore, voce rallentata, i numeri d'aiuto, il volume della sveglia.
6. Con il modello vero: giochi, ripasso, pratica d'inglese, interprete, laboratorio canzoni, proposte di argomenti.
7. Solo testo dal vivo col microfono vero; la schermatina nuova su macOS 13-15 e su un Mac senza notch; le Impostazioni con i tuoi dati veri (viste solo su una copia di prova, senza memoria).
8. Home Assistant vero, accordatore e metronomo con strumenti veri.

## Limiti

- **ZONOS3-Mini**: serve mlx-audio 0.6.6 o successivo (nell'app c'è la 0.5.8): finché non lo aggiorni resta la voce di prima. Aggiornarlo sposta anche mlx e va riprovata la voce naturale.
- **Voce naturale grande** (Qwen3-TTS 1.7B): solo Mac con almeno 24 GB di memoria.
- **Smart Turn** è spento di fabbrica perché giudica soprattutto dall'intonazione e può tagliarti a metà frase.
- **Taratura KIParla** non ancora fatta: resta la dose di prima delle parole del parlato.
- **Estensioni (MCP)**: solo programmi locali (stdio), niente HTTP/SSE.
- **Schermatina nuova**: solo Mac; il vetro vero (Liquid Glass) richiede macOS 26, su macOS 13-15 è la sfocatura di sistema. Su Windows e nel browser resta quella di prima.
- **Messaggi**: solo iMessage e SMS. «Scrivi a Luca che arrivo» da solo non è riconosciuto come messaggio: va detto «manda un messaggio a Luca che arrivo».
- **Home Assistant**: solo luci, prese e scene; mai serrature, porte, tapparelle o riscaldamento.
- **Le risposte del chatbot piccolo** restano quelle di un modello piccolo: può dire «pronto» al maschile di sé, o inventarsi esperienze.
- **Windows**: la 0.5 funziona anche lì dove ha senso (vedi [windows/README.it.md](../windows/README.it.md)); le funzioni solo da Mac rispondono come nella 0.4 e le nuove pagine delle Impostazioni non ci sono.
- **Tornare alla 0.4**: la memoria resta, ma se poi cambi versione o modelli dalle Impostazioni della 0.4, le scelte nuove della 0.5 (velocità e volume della voce, carattere, come vuoi le risposte, parole imparate, comandi tuoi, routine, Home Assistant, estensioni) si perdono: la 0.4 non le conosce.
