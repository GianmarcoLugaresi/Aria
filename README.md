<p align="center"><img src="docs/icon.png" alt="Aria icon" width="104"></p>
<h1 align="center">Aria</h1>
<p align="center"><b>Control your Mac with your voice. Open source and 100% local.</b><br>
An open-source alternative to ChatGPT Skydive that runs entirely on your own Mac.<br>No cloud, no account, no subscription.</p>

<p align="center">
<a href="https://github.com/GianmarcoLugaresi/Aria/releases"><img src="https://img.shields.io/github/v/release/GianmarcoLugaresi/Aria?display_name=tag" alt="Release"></a>
<a href="https://github.com/GianmarcoLugaresi/Aria/releases"><img src="https://img.shields.io/github/downloads/GianmarcoLugaresi/Aria/total" alt="Downloads"></a>
<a href="https://github.com/GianmarcoLugaresi/Aria/stargazers"><img src="https://img.shields.io/github/stars/GianmarcoLugaresi/Aria?style=flat" alt="Stars"></a>
<a href="LICENSE"><img src="https://img.shields.io/github/license/GianmarcoLugaresi/Aria" alt="License: MIT"></a>
<img src="https://img.shields.io/badge/macOS-26%2B-black" alt="macOS 26+">
<img src="https://img.shields.io/badge/Apple%20silicon-MLX-blue" alt="Apple silicon">
<img src="https://img.shields.io/badge/tests-4700%2B-brightgreen" alt="4700+ tests">
</p>

<p align="center"><img src="docs/demo.gif" alt="Aria fills in a booking form by voice: she types the name, the last name and the message, then asks for a yes before clicking Send" width="820"></p>
<p align="center"><sub>A real recording: Aria's own engine moves the mouse and types in a demo window. The sentences were passed in as text instead of spoken, and the captions were added later.</sub></p>

<p align="center"><a href="#quickstart">Quickstart</a> · <a href="#what-you-can-say">What you can say</a> · <a href="#aria-and-chatgpt-skydive">Aria and Skydive</a> · <a href="#privacy-and-safety">Privacy and safety</a> · <a href="README.it.md">Italiano</a></p>

Say **"Hey Aria"** and tell your Mac what to do: click a button, fill in a form, dictate a message, or do several things in a row. Aria is also an everyday assistant for timers, reminders, calendar, weather, music and questions.

Speech recognition, the language model and the voice all run on your Mac's Apple silicon. Your voice and your screen are never uploaded. Aria speaks English and Italian.

## What you can say

| You say | Aria does |
|---|---|
| "Click Save" · "Click the second result" · "Right-click Report" | Clicks buttons, links, icons and menu items |
| "Type Luca in the name field and Rossi in the last name field" | Fills in several fields, one after the other |
| "Type here I can't come tomorrow, I'm at the dentist" | Dictates where your cursor is |
| "Open Safari, search for flights to Rome and click on the first result" | Up to 14 steps from one sentence |
| "Show the numbers", then "Click seven" | Puts a number on everything you can click, for icons without a name |
| "Scroll down" · "Press command C" · "Undo the last change" | Scrolling, keys and shortcuts |
| "Set a ten minute timer" · "Remind me to call Anna at six" | Everyday help, with no app to open |

## Aria and ChatGPT Skydive

On 14 December 2026 OpenAI announced [Skydive](https://openai.com/index/meet-skydive/), which lets ChatGPT use your Mac while you talk to it. Aria brings the same idea, talking to your Mac and watching it work, to open source and to your own hardware. The two are not equal, so here is an honest comparison:

| | Aria | ChatGPT Skydive |
|---|---|---|
| Where the AI runs | On your Mac | Your screen and microphone are streamed to OpenAI's model |
| Price | Free | Needs ChatGPT Pro or Business Premium, with weekly hour limits |
| Europe | Works everywhere | Not yet available to Pro users in the EEA, the UK and Switzerland |
| Source code | Open, MIT license | Closed |
| Offline | Yes, after the models are downloaded (weather, web search and news need internet) | No |
| How you use it | You say the steps and Aria does exactly those | You ask for a task, even a complex one, and it carries it out |
| Platform | Mac with Apple silicon, macOS 26 or later | ChatGPT desktop app for Mac |

**Choose Skydive** if you want an agent that takes on a whole task for you. **Choose Aria** if you want something private, free and predictable.

<sub>Skydive details come from OpenAI's announcement, read on 16 December 2026. Aria is an independent project and is not affiliated with or endorsed by OpenAI. ChatGPT and Skydive are names of OpenAI products.</sub>

## Quickstart

Requires an Apple silicon Mac with macOS 26 or later (16 GB RAM recommended) and about 7 GB of free disk space.

**Download the app** (no toolchain needed):

1. Download `Aria-0.5.0-macos-arm64.zip` from [Releases](https://github.com/GianmarcoLugaresi/Aria/releases), unzip it and move `Aria.app` to `/Applications`.
2. The app is not notarized, so macOS blocks it the first time. Once:

   ```bash
   xattr -dr com.apple.quarantine /Applications/Aria.app
   ```

3. Open it. The first launch downloads the models (about 3.5 GB) and asks for microphone access. When the menu bar icon says it is ready, say **"Hey Aria"** or press **⌥ Space**. Aria starts in your Mac's language (Italian if the Mac is in Italian, English otherwise); change it any time in **Settings ▸ Language**.
4. To let Aria click and type, give her the Accessibility permission: menu bar icon ▸ **Settings** ▸ **What Aria can do on your Mac** ▸ **Give permission…**, then turn Aria on in the list macOS opens.

**Or build it from source** (needs the Xcode command line tools):

```bash
git clone https://github.com/GianmarcoLugaresi/Aria.git
cd Aria
./app/install.sh
open ~/Applications/Aria.app
```

**Run the Python side on its own** (no audio, no microphone):

```bash
cd software
python -m pip install -e ".[test]"
python -m pytest -q                                          # 4700+ tests, no audio or real models needed
python -m aria.main --config config.example.yaml --text      # text chat; needs a reachable chatbot, see the config
```

Details, permissions and uninstall: [docs/installazione.md](docs/installazione.md) (Italian).

## Privacy and safety

- **The AI stays on your Mac.** The internet is used to download and check the models, and for things you ask for that live online, such as weather, web search and news. If you connect your own chatbot server in Settings, your questions go there instead.
- **Only your own sentence can move the mouse.** Clicks and typing never start from the chatbot, a web page or text on the screen.
- **Aria asks first.** Before Send, Delete, Buy, Pay or Publish she waits for a spoken "yes".
- **Some places are off-limits.** Aria never types in password fields, password managers, Terminal or system windows.
- **You can always stop her.** Move the mouse, press Esc or say "stop".
- **No guessing.** If she does not understand one of the steps, she does nothing and tells you which one.
- **One switch per power.** Turn off anything you don't want in Settings.

## Project status

Aria is a young project made by one person, and she has limits you should know about.

- **Tested:** more than 4,700 automated tests. Clicking and typing were also tried with a real mouse and keyboard, on 95 spoken-style sentences, in a test window made on purpose.
- **Not widely tested yet:** everyday apps such as Chrome, Spotify, Discord and VS Code, and features such as calls, messages, Mail, printing and the iPhone camera.

**The most useful thing you can do is try Aria in your apps.** If a sentence doesn't work, [open an issue](https://github.com/GianmarcoLugaresi/Aria/issues/new) with the app and the words you said. If you like the idea, a star helps other people find it.

## How Aria is built

Local voice assistants are easy to demo and hard to live with. A 4-billion-parameter model on a laptop is fast enough to talk to, but it makes things up, drifts off instructions and cannot be trusted with a tool-calling interface. Aria is built around that instead of waiting for a bigger model:

- **Rules first, model second.** Obvious requests (time, weather, timers, arithmetic, reminders, "remember that…") are recognised by rules in [`intent.py`](software/aria/intent.py) before the model sees the sentence, and the tool runs immediately. `"what's fifteen times eighteen"` (or `"quanto fa quindici per diciotto"`) becomes `CALCOLA(15*18)` without a single token generated.
- **The model cannot act on your computer.** Reminders, calendar, music, apps, Shortcuts and screen features start only from a request recognised in *your* sentence. If the model writes a tool call for one of them it is refused and logged. Every power has its own switch in Settings.
- **The output is cleaned before it is spoken.** No "Certainly!", no invented personal experiences, no markdown, no foreign-language filler; [`speech.py`](software/aria/speech.py) and [`speech_en.py`](software/aria/speech_en.py) rewrite what is *read* into what is *said* ("18°C" becomes "eighteen degrees Celsius", or "diciotto gradi" in Italian).
- **Two languages, one switch.** Italian came first and is the better tested; English has its own twin of every language-dependent module (`intent_en.py`, `timeparse_en.py`, `dialog_en.py`…), its own persona prompt and an English voice. Settings ▸ Language changes the app's text, what Aria understands and how she speaks, and restarts her. The wake phrase tolerates mispronunciations ("ehi aria", "hey area").

<details>
<summary><b>Everything new in version 0.5 (71 features)</b></summary>

Version 0.5 adds 71 features. The ones marked **proven** have automated tests; the ones **to try on a real Mac** are written and tested against a fake Mac, but nobody has seen them run for real yet (the [release notes](docs/whats-new-0.5.md) list every feature with its status).

- **Your day**: stopwatch, pomodoro, currency exchange, spoken expenses, habits and medicines, "good night" and "good morning" routines, double commands ("set a 10 minute timer and play music"), gentle alarm and heads-up before appointments, moving events and ticking off reminders.
- **Memory**: "where did I put…?", birthdays, spoken diary, "what did I tell you about…?", "earlier you said…", a private mode that saves nothing, answers the way you like them. A "What she knows about me" page in Settings to see, fix and delete.
- **More natural conversation**: she reacts, asks only for the part she did not catch, has opinions of her own, says goodbye like people do, suggests what to talk about, a character you can tune (ironic, direct, curious), a voice that follows your mood. In a difficult moment she says a fixed text with the emergency numbers.
- **Voice**: slower or faster speech, whispering at night, learns new words, and resumes where she was if you interrupt her.
- **On the Mac** (each with its own switch, and a spoken "yes" first for anything that leaves the Mac or cannot be undone): calling and sending messages, reading mail and preparing drafts (she never sends), closing apps, printing, finding files with Spotlight, using what you copied, clicking and typing in apps, looking through the iPhone camera (off by default), lights and home through Shortcuts or Home Assistant, your own commands.
- **Knowledge**: news by topic, radio and podcasts, step-by-step cooking, games, metronome and tuner, "read me this article" or an EPUB book, exam revision, English practice, Italian-English interpreter, song workshop.
- **New Settings**: character, how you want answers, your own commands, Home Assistant, backup and restore, MCP extensions (off by default), Liquid Glass on macOS 26.
- **Text only, and a new Mac overlay** (extra, added later): Settings → "Can Aria speak?" → "No, text only" makes her answer in writing and saves 0.5 GB of memory (2.1 GB with the natural voice); the overlay now drops down from under the notch ([details](docs/whats-new-0.5.md)).
- **New models, all off by default**: "Knows when you have finished speaking" (Smart Turn), live listening, a large natural voice (needs a Mac with at least 24 GB), a new standard voice ZONOS3-Mini (needs a newer mlx-audio: until then the previous voice stays).

Worth knowing up front: calls, messages, Mail, printing, the camera, radio and podcasts, reading web pages, live listening and Smart Turn **have not been tried on a real Mac yet**. Clicking and typing in apps were tried with a real mouse and keyboard only in a test window made on purpose, not yet in everyday apps such as Chrome, Spotify, Discord or VS Code. Smart Turn is off because it judges mostly by intonation and may cut you off mid-sentence. On Windows the Mac-only features answer as in 0.4 and the new Settings pages do not exist (see [windows/README.md](windows/README.md)).

Full details, what is proven and what is not: [docs/whats-new-0.5.md](docs/whats-new-0.5.md).

</details>

## Key features

- **Wake word without training a model.** A light voice-activity detector (Silero, single thread) listens; when it hears speech, Whisper transcribes it and looks for "hey aria". `Hey Aria, what's the weather tomorrow?` in one breath works. Global hotkey: ⌥ Space.
- **Barge-in with the speakers on.** The mic goes through macOS Voice Processing ([`aria_vpmic.swift`](software/helpers/aria_vpmic.swift)); while Aria talks, the last second and a half of audio is transcribed and compared with the words Aria is saying: those are echo and are ignored, "stop" or "wait" ("basta", "aspetta" in Italian) stops it ([`bargein.py`](software/aria/bargein.py)).
- **Everyday tools.** Time and date (also in other cities), weather (Open-Meteo), timers, arithmetic and unit conversion, Wikipedia, web search (`ddgs` or your own SearXNG). Memory of facts about you in a local SQLite file.
- **Files in one folder only.** It writes `.md` and `.txt` and reads text, CSV, PDF and Word, inside a single folder you choose. No hidden files, no deletion, no overwrite, 120 KB per file ([`workspace.py`](software/aria/workspace.py)).
- **Mac powers, one switch each.** Reminders, Calendar, Music and volume, open apps and sites, Shortcuts, and in 0.5 calls, messages, Mail drafts, printing, clicking and typing in apps, and more (anything that acts outside the Mac asks for a spoken "yes" first; clicks and typing only before what cannot be undone). Screen reading (Vision OCR, or a vision model) and pointing at a button (Accessibility plus a click-through overlay) exist but screen reading is off by default.
- **Italian and English.** Pick the language in Settings; the speech recogniser (Whisper, or the macOS recogniser with the matching locale), the voice (Pocket TTS, English weights downloaded the first time, about 0.2 GB), the persona, the date and number parsing and every spoken answer follow it. Imperial units when the Mac (or the Windows region) uses them.
- **Settings window.** Light, Medium and Heavy profiles, model manager (download and remove models), Ollama or any OpenAI-compatible server as an alternative to the built-in MLX chatbot.
- **Built for being left on.** Single-thread idle VAD, microphone closed when the display is asleep on battery (`audio.sleep_on_battery`), watchdog with backoff for the audio device.
- **Optional natural voice** (Qwen3-TTS on MLX), 25 Pocket TTS voices otherwise, system `say` as a no-download fallback.
- **Windows port (experimental).** Tray icon, hotkey, same Python backend with Ollama and faster-whisper, in Italian and English like the Mac app (Language in the tray menu, bilingual installer). It has never been run on a real Windows machine, see [windows/README.md](windows/README.md).

## How it works

```
mic ─► VAD ─► Whisper ("hey aria") ─► VAD ends turn ─► intent rules ──► tool ─┐
                                                          │ no match          │
                                                          ▼                   ▼
                                       Gemma 3 4B (MLX) + per-turn style hints ─► cleanup ─► Pocket TTS ─► speaker
```

The chatbot is `mlx-community/gemma-3-text-4b-it-4bit`, recognition is `whisper-large-v3-turbo-q4` on MLX (or the macOS 26 built-in speech recogniser), the voice is Pocket TTS. Per-turn style hints ([`style.py`](software/aria/style.py), [`rhythm.py`](software/aria/rhythm.py)) pick a move (an opinion, a layered explanation, a question about one detail), a word budget, and never two questions in a row. The model does not use function calling: when it needs data it writes a line such as `[[METEO: Roma domani]]`, which Aria runs and feeds back. More in [docs/come-funziona.md](docs/come-funziona.md).

## Limitations

- **English is newer than Italian.** The English rules cover the core tools (time, date, weather, timers, arithmetic, reminders, calendar, music and volume, apps, lists, notes, files, screen); anything else goes to the model. It was checked with unit tests and a round trip through real Whisper with the macOS system voice (9 of 9 phrases), not with many real speakers or accents. The natural voice (Qwen3-TTS) is Italian only, translations into other languages are read with the English voice, and the Raspberry Pi / Piper configs under `software/` still ship an Italian voice (the language switch is for the Mac app and the Windows build, which use Pocket TTS).
- **Apple silicon and macOS 26+.** The app uses Liquid Glass and the macOS 26 speech recogniser; MLX does not run elsewhere.
- **Tested on one Mac** (M2 Pro, 16 GB). Other setups may surprise you. Many 0.5 features were only tested against a fake Mac: the list is in the [release notes](docs/whats-new-0.5.md).
- **A 4B model is small.** It still says odd things now and then; text it writes for you needs rereading. A larger model in Settings answers better and uses much more memory.
- **The intent rules are regular expressions.** They score 195/195 on `tests/intent_corpus.py` and 190/194 on `tests/intent_corpus2.py` (`python scripts/eval_intents2.py`), but those sets were written by the author, so expect lower numbers on real speech.
- **Not notarized.** You have to remove the quarantine flag by hand (see Quickstart). Every new download is a "new app" to macOS and optional permissions (screen, Accessibility) must be granted again.
- Wake-phrase recognition can fail in a noisy room. With speakers, interruption by voice works better with headphones.

## Contributing

Issues and pull requests are welcome, in English or Italian. Start from the issues labelled [good first issue](https://github.com/GianmarcoLugaresi/Aria/labels/good%20first%20issue).

Ground rules:

- The model must never be able to trigger an action. A new power needs a recogniser in `intent.py`, a switch in Settings and a test where the model tries to call it by itself.
- New phrasings go into `software/tests/intent_corpus*.py`; `python scripts/eval_intents2.py` prints what is still misunderstood. See [docs/sviluppo.md](docs/sviluppo.md) (Italian).
- User-facing strings exist in both languages (`i18n.pick(italian, english)`, or the `_en` twin module); new Italian phrasings go to `intent_corpus*.py`, new English ones to `tests/test_intent_en.py`. Code comments and test names are in Italian, identifiers in English.

## License

Code: [MIT](LICENSE). Downloaded models keep their own licenses (Gemma has its own terms of use); see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
