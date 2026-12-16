# Configurazione

Ci sono tre livelli, dal più «fisso» al più «vivo»:

1. **`config.yaml`** (`~/Library/Application Support/Aria/config.yaml`): la configurazione di base, modificabile a mano. Dopo averla cambiata, esci da Aria dal menu e riaprila. Il modello è `app/config.app.yaml`, che ha un commento per ogni voce.
2. **`settings.json`** (stessa cartella): le scelte fatte dalla finestra Impostazioni (lingua, versione, modelli, poteri, cartella, frase di attivazione). Si *sovrappone* a `config.yaml` senza riscriverlo: per tornare indietro basta scegliere «Media» o cancellare il file.
3. **`persona.md`** (stessa cartella): il carattere di Aria, il prompt che le dice come parlare. Puoi cambiarlo a piacere; il modello per i modelli piccoli è `anima/persona_compatta.md`, quello esteso `anima/persona.md`. In inglese Aria usa `persona.en.md` (stessa cartella; se manca, quello che c'è dentro l'app): cambiare lingua non riscrive mai i tuoi file.

## Le voci principali di `config.yaml`

| Voce | Cosa fa |
|---|---|
| `language` | `it` o `en`: la lingua di Aria. Senza questa voce vale la lingua del Mac (italiano solo se il Mac è in italiano); la scelta fatta nelle Impostazioni vale più di questa |
| `units` | `auto`, `metric` o `imperial`: gradi e distanze in inglese (di fabbrica `auto`: come il Mac; in italiano è sempre metrico) |
| `wake.phrase` | la frase di attivazione (di fabbrica «hey aria»; si cambia anche dalle Impostazioni) |
| `audio.input_device` / `output_device` | microfono e altoparlante (`null` = quelli predefiniti; un numero o parte del nome; `python -m aria.main --list-devices` li elenca) |
| `audio.voice_processing` | il microfono passa dal filtro eco di macOS: permette di interrompere Aria a voce anche con le casse |
| `audio.barge_in_words` | l'interruzione a parole (riascolta il microfono mentre parla e si ferma con «basta», «aspetta»…) |
| `audio.save_utterances` | salva come file audio le ultime 40 frasi che dici (spento di fabbrica: serve solo per capire errori di riconoscimento) |
| `audio.sleep_on_battery` | a batteria, con lo schermo spento da un minuto, smette di ascoltare e lascia dormire il Mac |
| `turn.end_silence_ms`, `turn.follow_up_timeout_s` | quanto silenzio chiude la tua frase; quanto resta in ascolto dopo una risposta |
| `turn.smart_pause_ms` (256) | 0.5, solo se accendi «Capisce quando hai finito di parlare» (Smart Turn): dopo quanta pausa Aria chiede al modello «ha finito?» |
| `turn.smart_wait_ms` (2000, al massimo 4000) | se il modello dice «sta ancora pensando», il silenzio massimo prima di chiudere comunque |
| `turn.smart_threshold` (0,5) | da quale probabilità in su vale «ha finito» |
| `turn.filler_after_ms` (0) | se maggiore di 0, quando la risposta tarda Aria dice un breve riempitivo («Mh, vediamo.»). Spento di fabbrica (0) perché con la voce di serie le frasi cortissime cambiano timbro; da provare a orecchio, con circa 900 |
| `brains` | chatbot, riconoscimento vocale e voce (vedi sotto) |
| `tools.web_search` | motore di ricerca (`ddgs`, oppure un tuo SearXNG) |
| `tools.news_feed` | feed delle notizie per il briefing (ANSA; `""` lo spegne) |
| `memory` | `enabled`, quanti fatti mettere nel prompt, quanti turni ricordare |
| `human.*` | le «finezze» da conversazione: ognuna si spegne (`greet`, `dialog_acts`, `hints`, `rhythm`, `clean_replies`, `pauses`, `ask_again`, e nella 0.5 `voice_mood`: con `false` la voce non segue più l'umore, cioè non rallenta se sei giù né si ravviva se sei contento) e i tetti di lunghezza (`max_sentences`, `max_sentences_long`) |
| `human.read_chars_per_s` (18) | solo con «No, solo testo»: quanti caratteri al secondo si legge una frase; decide quanto resta sullo schermo e quanto si allunga l'ascolto |
| `routines` | 0.5: `routines: {attive: false}` spegne «buonanotte» e «buongiorno» come routine (di fabbrica sono accese). I passi si cambiano dalle Impostazioni |
| `frasi` | 0.5: i tuoi comandi, una frase che esegue più passi: `frasi: {"serata film": ["abbassa il volume al 30", "apri Netflix"]}`. La frase deve avere almeno due parole e non può essere «sì», «no» o «stop»; telefonate e messaggi non partono mai da soli. Dalle Impostazioni (pagina «Comandi tuoi») si aggiungono altre frasi: se la stessa frase è in tutti e due i posti vale quella delle Impostazioni |
| `estensioni` | 0.5: le estensioni MCP collegate (solo programmi sul computer, trasporto stdio). Di norma si collegano dalle Impostazioni, che scrivono qui; se ne hai collegate dalle Impostazioni, valgono quelle. Servono anche il potere «Estensioni (MCP)» acceso (spento di fabbrica) e un «sì» a voce prima di ogni uso |
| `tools.homeassistant.url` | 0.5: l'indirizzo del tuo Home Assistant (per esempio `http://homeassistant.local:8123`; fuori casa serve `https`). Sul Mac lo scrivi dalle Impostazioni, che lo mettono qui; su Windows si toglie il `#` alla riga già presente in `config.yaml`. Il token **non** sta qui: è nel Portachiavi (servizio «Aria Home Assistant») o nel file `~/.aria/homeassistant_token` (Windows: `%USERPROFILE%\.aria\homeassistant_token`), leggibile solo da te |
| `powers` | 0.5: accende o spegne un potere da `config.yaml`, senza le Impostazioni: `powers: {extensions: true}`. Vale più di quanto scelto nelle Impostazioni, per i poteri che usano gli strumenti (per esempio `extensions`, `calls`, `mail`, `home`, `reading`, `print`, `night_voice`) e per `smart_turn`. Quelli che riguardano solo l'app del Mac (`live_listen`, `voice_natural`, `voice_natural_large`, `voice_zonos`, `battery_rest`) si leggono dalle Impostazioni o da `python -m aria.models power NOME on --config …` (vedi «Da terminale»). Su Windows, che non ha la finestra Impostazioni, si usa questo. Gli ID sono quelli dei poteri (vedi sotto) |
| `location` | città, latitudine e longitudine per meteo e ora (di fabbrica vuoto: Aria te lo chiede) |

## Chatbot, riconoscimento, voce

```yaml
brains:
  - name: mac
    llm:
      kind: mlx-lm                                       # dentro Aria, con Apple MLX
      model: "mlx-community/gemma-3-text-4b-it-4bit"
      temperature: 0.65                                  # sotto 0.7 un modello piccolo resta coerente
    stt: {kind: mlx-whisper, model: "mlx-community/whisper-large-v3-turbo-q4"}
    tts: {kind: pocket, language: italian, voice: lola}
```

Queste sono le voci per l'italiano: quando la lingua è l'inglese Aria le adatta da sola in memoria (`stt.language: en`, `tts.language: english`, voce `alba` se non ne hai scelta un'altra) senza toccare il file.

- **Chatbot**: `kind: mlx-lm` (MLX, dentro Aria) oppure un server compatibile OpenAI (`base_url`, `model`): Ollama, llama.cpp, LM Studio… Per i modelli che «ragionano» prima di rispondere (Qwen 3.5, Gemma 4) Aria imposta `reasoning_effort: none`, altrimenti consumano tutti i token senza rispondere.
- **Riconoscimento**: `mlx-whisper` (Mac), `apple` (riconoscimento integrato di macOS 26, scelto dalle Impostazioni), `faster-whisper` (CPU/GPU NVIDIA, usato su Windows), o un server compatibile OpenAI.
- **Voce**: `pocket` (Pocket TTS, 25 voci, solo CPU), `say` (la voce di sistema, nessun download), Piper o Kokoro. La «voce naturale» (Qwen3-TTS) è un potere a parte.
- Si possono elencare **più cervelli** per stadio: vince il primo raggiungibile e si passa al successivo se cade.

## I poteri (Impostazioni ▸ «Cosa può fare Aria sul tuo Mac»)

Ognuno ha un interruttore. Accesi di fabbrica: Scorciatoie, Promemoria, Calendario, Musica e volume, App e siti, Documenti, Briefing, indicare le cose sullo schermo, Accessibilità, riposo a batteria e, nella 0.5, avvisi prima degli impegni, voce bassa di notte, suono quando scrive (conta solo con «No, solo testo»), leggere articoli e libri, e quelli del Mac che chiedono sempre un «sì» prima di agire: telefonate e messaggi, posta, casa, chiudere le app, appunti, trovare file, stampare. Cliccare e scrivere nelle app (`press_type`) è acceso di fabbrica, non usa nessun modello AI né memoria in più, e chiede il «sì» solo prima di ciò che non si può annullare.

**Spenti** di fabbrica: leggere lo schermo (con l'OCR o con un modello che vede; uno solo alla volta), la voce naturale, e i poteri nuovi della 0.5 `voice_natural_large` (voce naturale grande, solo con almeno 24 GB di memoria), `voice_zonos` (voce di serie nuova: serve un mlx-audio più recente), `smart_turn` (capisce quando hai finito di parlare), `live_listen` (ascolto in diretta), `camera` (leggere con la fotocamera) ed `extensions` (estensioni MCP).

Gli ID per `powers:` sono questi: `shortcuts`, `reminders`, `calendar`, `music`, `apps`, `documents`, `briefing`, `screen_mac`, `screen_model`, `screen_point`, `screen_ax`, `voice_natural`, `voice_natural_large`, `voice_zonos`, `battery_rest`, `event_alerts`, `night_voice`, `write_sound`, `smart_turn`, `live_listen`, `calls`, `mail`, `home`, `apps_quit`, `clipboard`, `spotlight`, `print`, `press_type`, `camera`, `reading`, `extensions`.

Regole che valgono sempre, scritte nel programma e non affidate al chatbot:

- i poteri partono solo da una richiesta riconosciuta nella tua frase; se il chatbot prova a lanciarne uno, viene rifiutato e finisce nel log;
- i tuoi testi arrivano agli script come argomenti separati, mai dentro il testo dello script;
- si aprono solo app installate e solo indirizzi `https` di siti pubblici (mai `file://`, indirizzi IP o `localhost`);
- le Scorciatoie chiedono prima «Vuoi che esegua…?»; si possono limitare a un elenco (`tools: {shortcuts: {allow: ["Buonanotte"]}}`);
- nessun potere cancella file o esegue comandi di terminale; telefonate, messaggi, stampa, chiusura di app con documenti non salvati ed estensioni partono solo dopo un tuo «sì» a voce, subito dopo la domanda; cliccare e scrivere nelle app partono subito per i comandi semplici e chiedono il «sì» solo prima di pulsanti come Invia o Elimina; la posta resta in bozze, Aria non spedisce mai una mail.

## La cartella di Aria

Impostazioni ▸ «Cartella di Aria». Aria legge e scrive solo lì dentro: solo file di testo (`.md`, `.txt`; in lettura anche `.csv`, PDF e Word), mai file nascosti, niente cancellazioni né sovrascritture (se il nome esiste crea `… (2).md`), massimo 120 KB per file. Non accetta la Home intera, il disco, le cartelle di sistema o la Libreria.

## Da terminale

```bash
cd ~/Library/Application\ Support/Aria/software
PYTHONPATH=. ../venv/bin/python -m aria.models status --config ../config.yaml
PYTHONPATH=. ../venv/bin/python -m aria.models power screen_mac on --config ../config.yaml
PYTHONPATH=. ../venv/bin/python -m aria.models speaks off --config ../config.yaml      # solo testo (on = torna a parlare; senza argomento mostra lo stato)
PYTHONPATH=. ../venv/bin/python -m aria.models workspace set ~/Documents/Aria --config ../config.yaml
PYTHONPATH=. ../venv/bin/python -m aria.main --config ../config.yaml --text      # chat testuale, senza audio
```
