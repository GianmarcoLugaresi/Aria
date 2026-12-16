# Come funziona

## Il ciclo

```
attesa ──► «Hey Aria» ──► ascolto ──► pensiero ──► parola ──► (resta in ascolto ~8 s) ──► attesa
              │                         │              │
          VAD + Whisper            intenzioni      frasi inviate alla voce
          cercano la frase         + chatbot       appena sono complete
```

1. **Attesa.** Un rilevatore di voce leggero (Silero, su un solo thread) guarda il microfono; quando sente parlare, il riconoscimento vocale trascrive e cerca la frase «hey aria» (anche storpiata: «ehi aria»). Se la frase continua («Hey Aria, che tempo fa?»), il resto è già il comando.
2. **Ascolto.** Il rilevatore segue la tua frase e chiude il turno dopo ~0,8 s di silenzio (più a lungo se ti fermi dopo un «e poi…»).
3. **Intenzioni** (`intent.py`). Le richieste ovvie le riconosce il programma con regole, prima del chatbot: ora e data, meteo, timer, calcoli, «ricordati che…», file, app, musica, schermo… Lo strumento parte subito e, per i più semplici, la risposta è letta così com'è.
4. **Chatbot.** Il resto lo risponde il chatbot, con un prompt breve (carattere + data + cosa sa di te) e, per ogni frase, poche «note di regia» (`style.py`, `rhythm.py`, `examples.py`): come sembri stare, quanto lunga la risposta, che tipo di mossa (un parere netto, una spiegazione a strati, una domanda su un dettaglio…), niente due domande di fila. L'output è ripulito prima di essere detto: via «Certamente!», le esperienze inventate («ho letto che…»), il markdown, le parole inglesi.
5. **Strumenti.** Il modello non usa il «function calling» (inaffidabile sui modelli piccoli): se serve un dato scrive una riga come `[[METEO: Roma domani]]`, Aria la esegue e gli ridà il risultato per la risposta a voce. I poteri sul computer (`powers.py`, `filetools.py`, `screen.py`) non possono essere lanciati dal modello: partono solo da una richiesta riconosciuta nella tua frase.
6. **Voce.** Le frasi vanno alla sintesi appena complete, spezzate dove si respira. `speech.py` trasforma ciò che si *legge* in ciò che si *dice* («18°C» → «diciotto gradi»). Dopo la sintesi si controlla che la frase non sia stata tagliata (`voicecheck.py`).

## Italiano e inglese

Aria parla due lingue, **italiano** e **inglese**, e si cambia da Impostazioni ▸ *Lingua* (oppure `python -m aria.models language set it|en|auto`). Una sola lingua alla volta, per tutto il programma (`i18n.py`): all'avvio vale la scelta fatta nelle Impostazioni, poi `language:` di `config.yaml`, poi la lingua del Mac (italiano solo se il Mac è in italiano, altrimenti inglese).

Cosa cambia con la lingua:

- **le scritte dell'app**: menu, Impostazioni, schermatina (`L10n.swift`, `tr("italiano", "english")`; la pagina `overlay.html` (Windows e browser) si aggiorna da sola con `ariaLang()`);
- **cosa capisce**: Whisper ascolta nella lingua scelta (`stt.language`, suggerimento in `stt.prompt()`), il riconoscimento di Apple parte con `--locale en-US`, e le regole che riconoscono le richieste sono due serie parallele (`intent.py` / `intent_en.py`, `timeparse.py` / `timeparse_en.py`, `phrasing.py` / `phrasing_en.py`…) scelte da funzioni «di smistamento» con gli stessi nomi: il resto del programma non sa che lingua sta usando;
- **cosa dice**: il carattere (`persona.md` / `persona.en.md`), le «note di regia», le frasi di saluto e di cortesia (`dialog_en.py`, `style_en.py`, `rhythm_en.py`), le risposte degli strumenti (`i18n.pick(italiano, inglese)` nel punto in cui nascono), `speech_en.py` che trasforma ciò che si *legge* in ciò che si *dice* («18°C» → «eighteen degrees Celsius»);
- **la voce**: Pocket TTS con i pesi inglesi (`language: english`, voce di fabbrica `alba`; scaricati la prima volta, circa 0,2 GB). La voce naturale (Qwen3-TTS) c'è solo in italiano;
- **le unità di misura**: in inglese, gradi Fahrenheit e miglia se il Mac è impostato così (`units: auto|metric|imperial` in `config.yaml`).

I nomi interni degli strumenti (`METEO`, `TIMER`, `CALCOLA`…) e il formato dei loro argomenti non cambiano con la lingua: sono lo stesso protocollo, scritto una volta sola.

## Interrompere Aria

Il microfono, durante la risposta, sente anche la sua voce. Sul Mac si risolve in due modi, secondo la configurazione:

- con il **filtro eco di macOS** (Voice Processing, `software/helpers/aria_vpmic.swift`) la voce di Aria sparisce dal microfono e ciò che resta è l'utente: ogni ~0,2 s, se c'è voce, si trascrive e si guardano le *parole* (`bargein.py`);
- senza, un filtro adattivo (`aec.py`) toglie l'eco e/o si ascolta nelle pause tra una frase e l'altra.

Le parole che coincidono con quelle che Aria sta dicendo sono eco e si ignorano; «basta», «aspetta», «stop», «fermati» fermano subito (in inglese «stop», «wait», «hold on», «enough»…).

## Mappa dei moduli (`software/aria/`)

| | |
|---|---|
| `conversation.py` | il ciclo: attesa, ascolto, pensiero, parola; interruzioni; strumenti |
| `main.py`, `config.py`, `persona.py` | avvio, configurazione (YAML + Impostazioni), prompt di sistema |
| `intent.py`, `phrasing.py`, `llmintent.py`, `timeparse.py` | capire le richieste: regole, forme di cortesia, ultima rete col chatbot, date e orari in italiano |
| `i18n.py`, `intent_en.py`, `phrasing_en.py`, `timeparse_en.py`, `speech_en.py`, `dialog_en.py`, `style_en.py`, `rhythm_en.py`, `learn_en.py`, `everyday_en.py`, `ui_en.py`, `data/persona_en.md` | la lingua scelta e le «gemelle» inglesi dei moduli italiani (vedi sopra) |
| `tools.py`, `everyday.py`, `worldclock.py` | ora, meteo, Wikipedia, ricerca, timer, calcoli, conversioni, fusi orari |
| `powers.py`, `macos.py`, `winos.py` | promemoria, calendario, musica, app, Scorciatoie (macOS); app e volume (Windows) |
| `filetools.py`, `workspace.py`, `docs.py` | scrivere e leggere file nella sola cartella di Aria; testo da PDF e Word |
| `screen.py`, `vision.py` | guardare lo schermo (OCR, Accessibilità, modello che vede) e indicare cose |
| `intent_mani.py`, `bersagli.py`, `mani.py` | cliccare e scrivere nelle app: capisce la frase e la divide in passi, trova il pulsante o il campo che hai nominato, fa i passi uno dopo l'altro (mouse e tastiera: `software/helpers/aria_ax.swift`; i numeri: `aria_pointer.swift`) |
| `style.py`, `rhythm.py`, `examples.py`, `dialog.py`, `learn.py`, `memory.py`, `lexicon.py` | tono, ritmo, saluti, memoria, vocabolario |
| `stt.py`, `llm.py`, `tts.py`, `router.py`, `mlxpool.py`, `ollama.py`, `qwentts_server.py` | adattatori per riconoscimento, chatbot e voce; failover tra «cervelli» |
| `audio.py`, `vad.py`, `aec.py`, `bargein.py`, `wake.py`, `power.py` | microfono, altoparlante, rilevamento voce, eco, interruzione, batteria |
| `display.py`, `state.py`, `leds.py` | stato e WebSocket per l'overlay, il display e l'anello LED |
| `models.py`, `profiles.py` | Impostazioni: versioni (Leggera/Media/Pesante), modelli installati, poteri |

## Cervelli con failover (`router.py`)

Per ogni stadio (chatbot, riconoscimento, voce) la configurazione elenca più «cervelli» in ordine di preferenza; vince il primo raggiungibile e, se uno cade a metà, si passa al successivo. È pensato per l'oggetto fisico (un computer di casa veloce e un Raspberry di scorta), ma sul Mac basta un cervello solo.

## L'app (`app/`)

È un'app Swift senza finestre (`LSUIElement`): icona nella barra dei menu, scorciatoia globale (⌥ Spazio con `RegisterEventHotKey`), schermatina (su Mac è `Overlay.swift`, testo e vetro dell'app, più `orb.html` e `neural.js` per i soli pallini, con le opzioni `round` e `dot`; `overlay.html` serve a Windows e al browser) e la finestra delle Impostazioni (SwiftUI). Avvia il backend Python come processo figlio, lo riavvia se cade e parla con lui per WebSocket locale (`127.0.0.1:8765`: stato, livello della voce, sottotitoli, comandi `wake`, `stop`, `mute`, `voice`). Le Impostazioni usano gli stessi moduli Python (`python -m aria.models …`). Le prove con un cervello finto: `ARIA_WS=ws://…` fa collegare l'app e i pallini a un altro cervello; `ARIA_PLAIN_GLASS=1` mostra l'aspetto di macOS 13-15.
