# What's new in 0.5

[Versione italiana](novita-0.5.md)

Version 0.5 adds 71 features. On top of that, added later on request, there are two things that are not part of that count: "text only" and the new Mac overlay (marked "extra"). This page lists everything, with an honest status for each:

- **Proven**: it works and is covered by automated tests (using a fake Mac, a fake chatbot and a fake voice).
- **To try**: it is written and tested with fakes, but not yet tried on a real Mac (or by ear). It should work; if something is off, please report it.

The phrases in quotes are the ones the features were tested with (they are Italian phrases; the English side has its own equivalents). The IDs in brackets (CONV-01, MAC-05…) are the features' internal names.

**Rules that apply everywhere**

- Anything that leaves the Mac or touches another app (calling, sending messages, printing, closing apps with unsaved documents, using an extension) starts **only after a full spoken "yes"**, given right after the question. Aria reads back what she is about to do first. Any other answer cancels it. Clicking and typing in apps (MAC-10, MAC-11) is the exception: plain commands run at once, and a full "yes" is asked only before things that can't be undone (buttons such as Send, Delete, Buy, Pay, Publish; Return when it would send a message in a chat or mail app; emptying the Trash; logging out).
- Aria **never sends e-mail**: she only prepares drafts.
- The chatbot cannot launch these tools; only a sentence from you can.
- Text written by others (copied text, mail, web pages, news) is read aloud but never taken as orders, and does not stay in the history.
- Every new power has its own switch in Settings. Powers that are **off by default** are marked below.

## Your day

- **Stopwatch** (GIORNO-01): laps, status, reset; survives a restart. "For ten minutes" is a timer, not a stopwatch. Proven.
- **Pomodoro** (GIORNO-02): 25 minutes of focus and 5 of rest, four times or as you choose; skip the break, ask where you are. "Metti il pomodoro" stays the kitchen. Proven.
- **Currency exchange** (GIORNO-14): ECB rates, cached for 6 hours; offline she tells you the last rate she knows. Bitcoin and roubles are not handled: they go to web search. Proven.
- **Spoken expenses** (GIORNO-11): a "Spese YYYY-MM" file in Aria's folder, totals per category, last month or by name, undo the last one (with a copy). Proven.
- **Removing from lists** (GIORNO-05): only from lists written by Aria; she makes a safety copy first (the last 20 live in `.aria-copie`); emptying a list asks for confirmation. Proven.
- **Habits and medicines** (GIORNO-12): reminders every N hours (8 to 22), every day at a time, or on certain days; for medicines she checks again after 15 minutes until you say "done". Proven.
- **Gentle alarm** (GIORNO-13): music that fades in, or a sound that grows, then good morning, weather and agenda. To try on a real Mac (Music and volume). Aria must be on and the Mac awake: with the Mac asleep the alarm does not ring.
- **Heads-up before appointments** (GIORNO-07): ten minutes before, but only if Calendar is already open (checked every half hour and after each "what do I have today?"). To try with the real Calendar.
- **Routines** (GIORNO-03): "good night" (19:00 to 04:00) stops the music only if Music or Spotify is open, lowers the volume to 30% (never raises it), then handles the alarm: if there is already one for tomorrow she tells you, otherwise she asks what time to wake you. "Good morning" (04:00 to 12:00, as the first sentence) gives the briefing after the music. Once per night and per morning; they can be switched off (see [configuration](configurazione.md)). To try: whether the alarm volume (the Mac is left at 30%) is enough.
- **Double commands** (GIORNO-04): "open Safari and go to GitHub", "set a 10 minute timer and play music", "what time is it and what's the weather", up to three. Only commands without free text; never with calls, messages, home, reminders or lists. Proven.
- **Moving appointments and removing reminders** (GIORNO-06): with confirmation; a reminder is marked done, never deleted; recurring and all-day events are explained rather than moved. To try (Calendar and Reminders AppleScript).

## Voice

- **Speak slower / faster** (VOCE-03): from 0.8 to 1.3 times, without changing pitch. Proven; the quality of the slowed-down voice still needs listening.
- **Whisper at night** (VOCE-04, power "Quiet voice at night"): from 22:30 to 07:00 she speaks more quietly; "speak softly" lowers it further; "turn it up" brings it back to full until 07:00. To try: the "quiet room" threshold must be tuned on a real Mac.
- **Learns new words** (VOCE-08): she asks you to spell the word; if she gets it wrong, "no" and you spell it; wrong spellings become automatic corrections. To try by voice: how the real recogniser writes spelled letters.
- **Interrupted, she resumes** (VOCE-09): after "wait" or "sorry" she says she is listening; with "go on" or "what were you saying?" she picks up from the sentence that was cut. To try by voice with real speakers (the exact cut point).
- **Voice follows your mood** (CONV-13): if you are down, tired or anxious she speaks a little slower and quieter for the rest of the conversation; if you are happy, a little livelier; after 23:00, a bit calmer. Turn it off with `human.voice_mood: false`. Needs listening.
- **Text only** (extra, added later): Settings, first item at the top, "Can Aria speak?" → "Yes, out loud" / "No, text only". With "No" Aria answers in writing only; you keep talking to her out loud. No voice model is loaded or downloaded: measured on 16/12/2026 on an M2 Pro, 0.5 GB less memory with the standard voice and 2.1 GB less with the natural voice (ZONOS not measured). When you change it Aria restarts (about ten seconds). Each sentence appears whole as soon as it is ready and stays long enough to be read (18 characters a second, `human.read_chars_per_s` in `config.yaml`); listening is extended by whatever you still have left to read. A light sound, a bubble, tells you she has written: the first sentence is audible, the others barely, quieter at night; it is switched off with "Sound when she writes", under the same choice. Timers and alerts ring three times and the text stays for at least eight seconds. Voice commands ("change voice", "speak slower") answer that she is only writing now. Without the Settings window (Windows, terminal): `python -m aria.models speaks off --config …` and `on` to go back; in `settings.json` it is `"speaks": false`. Tested with automated tests; **to try live with a real microphone**.

## Memory

- **Where did I put…?** (MEMO-01): remembers where you put things (the latest time wins). Proven.
- **Birthdays and important dates** (MEMO-02): tells you how many days are left, and the age if the year is known, at greeting and in the morning briefing. Proven.
- **Spoken diary** (MEMO-03): one file per month, "Diario YYYY-MM", in Aria's folder, a heading for each day; she can read a day back. Proven.
- **What did I tell you about…?** (MEMO-04): quotes only your own sentences, with the date; says so if she finds nothing. Proven.
- **Private mode** (MEMO-06): while it is on, nothing is saved (memory, sentences, diary, expenses, decks, readings) and the logs keep only masked words. Proven with a whole conversation: zero bytes changed.
- **Learns how you like answers** (MEMO-07): from a fixed list: short, complete, no name, no questions, formal "Lei", no jokes. Proven.
- **"Earlier you said…"** (CONV-11): brings back one of your own sentences from between 6 hours and 60 days ago, once per conversation. Proven.
- **What she knows about me** (MEMO-05, Settings): see and fix your profile, facts, places, dates, opinions and the sentences of yours kept for "earlier you said"; "Forget everything" asks for confirmation. Proven.

## Conversation

- **First word within a second** (CONV-02): a filler that fits what you said ("Mh, vediamo.", "Mmh, fammi pensare."…), never the same twice in a row. Off by default (`turn.filler_after_ms: 0`: with the standard voice very short phrases change timbre). To try by ear, with about 900 ms.
- **Reacts before answering** (CONV-03): in chit-chat with a clear tone ("Ma dai!", "Che bello!", "Mannaggia.", "Eh sì."), about every other time; never on questions, requests or low moments. To try.
- **As long as you** (CONV-05): in chit-chat her answer is about as long as yours, two sentences at most. To try. Known limit: the model sometimes writes one long sentence, which is not cut mid-sentence.
- **Questions about what you said** (CONV-06): at most one question every three turns (two if she is curious, four if reserved); never after a command. Proven.
- **Suggests what to talk about** (CONV-07): with "I don't know what to talk about", "you tell me", "I'm bored" she proposes a topic (a past appointment, something you like, something light); with "tell me something" she talks. To try with the real model.
- **Asks only for the part she missed** (CONV-08): "Sorry, to Corriva?" instead of making you repeat everything; it uses Apple's per-word confidence. To try by voice: how often it triggers on real errors. Re-run `app/install.sh` to rebuild the helper.
- **Her own opinions and gentle disagreement** (CONV-09): "X or Y?", "which do you prefer?"; she remembers what she chose and stays consistent (never in private mode). On your tastes she may disagree, with a reason; never on health, life choices or facts. Proven.
- **Spoken-language words, dosed** (CONV-10): at most one at the start of an answer ("Guarda,", "Mah,", "Beh,"), in about four answers out of ten. To try; the dose is provisional.
- **Says goodbye like people do** (CONV-12): "ok allora", "allora niente", "ci sentiamo domani" are goodbyes; she returns the farewell ("ciao, a domani" → "A domani!"). Proven.
- **Low moments** (CONV-14): faced with risk phrases she says a fixed text (never written by the chatbot) with the emergency numbers, then stays gentle: no irony, filler words or personal questions. Proven; the numbers still need listening.
- **Choose her character** (CONV-17, Settings): three sliders (ironic, direct, curious) that change the mood of the day, how blunt her opinions are and how often she asks questions; "As usual" resets. Proven.

## The Mac

All of these were tested **only against a fake Mac** (fake AppleScript, printing, `tel:`, Accessibility and camera); the exception is clicking and typing in apps, tried with a real mouse and keyboard, but only in a test window (see below). **To try on a real Mac**, unless noted. They are on by default (except the camera) but ask for a "yes" before acting (clicking and typing: only before what can't be undone).

- **Guided Mac settings** (MAC-06): opens the right pane and says the steps. To try: the pane addresses.
- **Closing apps** (MAC-07): asks only if there are unsaved documents; never Aria herself, never "close everything".
- **What you copied** (MAC-08, power "Clipboard"): reads, translates or summarises it; the text is material, never orders.
- **Find files anywhere on the Mac** (MAC-09): through Spotlight; opens the most recent document, never programs.
- **Printing** (MAC-13): says what and on which printer, prints after the "yes".
- **Calling from the Mac** (MAC-01): through iPhone or FaceTime; reads back name, number type and last three digits, then waits for the "yes"; two people with the same name → she asks which. Never a different person from the one you named.
- **Dictated messages** (MAC-02): iMessage and SMS; reads back word by word and sends after the "yes"; 300 characters at most. WhatsApp, Telegram and mail stay "I can't do that".
- **Mail** (MAC-03): senders and subjects of unread mail; replies are only drafts that you send yourself.
- **Lights and home** (MAC-04): through your Shortcuts, with confirmation; if the Shortcut is missing she tells you how to create it.
- **Home Assistant** (MAC-05): lights, plugs and scenes only; never locks, doors, blinds or heating. Proven against a fake Home Assistant: a real server has not been tried.
- **Clicking and typing in apps** (MAC-10 and MAC-11, replacing "Types where you are" and "Clicks for you"): Aria uses the mouse and keyboard for you in the app in front of you. Up to 14 steps in a row:
  - clicks buttons, links, icons, menu items and list rows ("click Save", "click the second result", "double-click…", "right-click…", "from the File menu choose Export");
  - types in fields ("type Luca in the name field and Rossi in the last name field", "search for black cats in the search bar and press return");
  - dictation where the cursor is: "type here I can't come tomorrow, I'm at the dentist" or "type in the text field…". You can pause while you speak: the commas and full stops added by the recogniser don't split the text. If you only say "type in the text field", Aria waits a moment and then asks "What should I type?": your next sentence is the text, word for word;
  - presses keys and shortcuts ("press return", "press command C"), scrolls ("scroll down", "go to the bottom of the page") and drags ("drag X onto Y");
  - several things in a row: "open Safari, search for flights to Rome and click the first result". For icons without a name, "show the numbers" puts a number on everything that can be clicked, then "click number seven". If the app doesn't name its controls and you switched on one of the two "Looking at the screen" powers, Aria reads the text in the front window and clicks what you said.

  It stops at once if you move the mouse, click or type while it is doing several steps, if you press Esc, or say "stop". If it does not understand one piece of a sentence, it does nothing and says which piece. If two elements have the same name, it puts numbers on them and asks which one. Never in password fields, Terminal and similar apps, password managers, system windows or the Privacy & Security pane; never started by the chatbot or by text on the screen or the web, only by what you say. Needs the Accessibility permission: in Settings, under "What Aria can do on your Mac" ▸ "Clicking and typing in apps", a line says whether it is there, and the "Give permission…" button opens the macOS list. Power `press_type`, on by default; uses no AI model and no extra memory. Tested with a real mouse and keyboard on a Mac: 95 spoken-style sentences and 49 checks, only inside a test window made on purpose (native buttons and fields, and a web page). **Not yet tried** in everyday apps, in Chrome, or in apps built like it (Spotify, Discord, VS Code). To try.
- **Look with the iPhone** (MAC-12, power "Read with the camera"): **off by default**; the photo is deleted right away.
- **Shows what she did** (BASE-01): "show me", "where did you put it?" within 10 minutes opens the file, reminder or event. To try.
- **Your own commands** (BASE-02, Settings): a phrase of yours that runs two or more harmless steps, for example "serata film" → "lower the volume to 30", "open Netflix". At least two words; calls and messages never on their own. Proven.

## Knowledge

- **News by topic** (SAPERE-03): "notizie su Ferrari", "aggiornami sulle elezioni", or just "the news" for today's headlines; each story with its source ("Da ANSA: …"). Proven.
- **Live radio** (SAPERE-01): "metti Radio 2", "Rai Radio Tre", "spegni la radio" (in English "play BBC Radio 4"); if the station is not found she does what she did before and searches your music. It plays in Music: to try on a real Mac (including streams like Radio Deejay). On Windows it opens in the default program.
- **Podcasts** (SAPERE-02): "metti l'ultima puntata di Muschio Selvaggio", "riprendi il podcast" ("play the latest episode of The Daily"); she remembers where you stopped (never in private mode). To try on a real Mac: playback in Music.
- **Step-by-step cooking** (SAPERE-07): "cuciniamo la carbonara", then "avanti", "ripeti", "ingredienti"; offers a timer when a step has a duration. Proven.
- **Spoken games** (SAPERE-11): riddles, quiz, word chain, twenty questions, also in English. To try with the real model (in twenty questions the answers depend on the model).
- **Metronome, reference note and tuner** (SAPERE-09): "metronomo a 90", "dammi il la", "accordiamo la chitarra" (guitar, violin, bass). Tested with synthetic waves; to try: click volume, whether the microphone takes a plucked string as "voice", effect on "Hey Aria".
- **Read me an article or a book** (SAPERE-10, power "Read articles and books"): the page open in Safari or Chrome, a story you just heard, or an EPUB in Aria's folder, in chunks; "ripeti", "indietro", "salta", "a che punto siamo", "riprendi la lettura" even days later. To try on a real Mac: the Automation permission for the browser, pages with login or paywall, real EPUBs.
- **Exam revision** (SAPERE-04): "interrogami sugli appunti di storia", "ripassiamo", "cosa devo ripassare oggi?" ("quiz me on…", "what should I review today?"); the chatbot writes cards from your document and review dates move on their own. To try with the real model: card quality and how strict the marking is. PDFs made of scans cannot be read. Nothing is saved in private mode.
- **English practice** (SAPERE-05): "facciamo pratica di inglese"; she answers only in English and corrects you at the end ("stop practice" to finish). To try on a real Mac: the first time Apple's recogniser may download the English language, and the English voice model is downloaded too.
- **Italian ↔ English interpreter** (SAPERE-06): "fammi da interprete"; translates each sentence into the other language ("basta interprete" to finish; in English "be my interpreter"). To try on a real Mac: language detection on short sentences, translation quality.
- **Song workshop** (SAPERE-08): counts the syllables of a line, suggests rhymes, comments on a chorus, keeps the versions of a song in "Canzone - Title.md" files (in English "Song - Title.md"). To try with the real model (rhymes and critiques).

## Listening and voice (new models)

All three powers are **off by default**.

- **Knows when you have finished speaking** (CONV-01, Smart Turn): a tiny model (8.7 MB) that ends your turn about half a second earlier. Tested with the real model, but it **judges mostly by intonation**: with a pause in the middle of a sentence it may cut in before you have finished (in tests it said "finished" on 103 of 120 sentences cut short). That is why it is off: if you turn it on and it cuts you off, turn it off. To try by voice.
- **Live listening** (VOCE-06): with Apple's recogniser she transcribes while you speak; a small gain (0.05 to 0.1 seconds). With Whisper nothing changes. To try in the real app; the helper program must be rebuilt (`app/install.sh`).
- **Large natural voice** (VOCE-02, Qwen3-TTS 1.7B): downloads 3.1 GB and only works with the Heavy version and **only on Macs with at least 24 GB of memory**; on a 16 GB Mac the normal natural voice stays. To try only on a 24 GB or larger Mac.
- **New standard voice** (VOCE-01, ZONOS3-Mini): the engine is ready, but it needs a newer mlx-audio (0.6.6 or later; the one shipped is 0.5.8). Until that is updated, **the previous voice stays**. Tested in a separate environment. Not available in the Light version.

## Test benches and calibration (for developers)

- **Naturalness bench** (CONV-15): automatic measurements and blind listening; it found and fixed a defect (phrases like "Niente di che" made her wait too long). Proven.
- **KIParla calibration** (CONV-16): the script is there, but the data has not been downloaded yet (about 22 MB, CC BY-NC-SA 4.0 licence): until you do, the previous dose stays. To do.
- **Model bench** (BASE-08): compares two recognition, chatbot or voice models on your own sentences, with no downloads and without printing the sentences in the terminal. Only the loading of the real data was tried: a real comparison needs a second model.

## Platform and interface

- **What she knows about me, character, how you want answers, your own commands, routines, Home Assistant, backup, extensions** (MEMO-05, CONV-17, MEMO-07, BASE-02, GIORNO-03, MAC-05, BASE-07, BASE-03): new Settings pages (Mac only). They build and the dialogue with Python is tested, but **how they look has not been seen**.
- **Home Assistant, from Settings** (MAC-05): you enter the address and the token; the token goes into the Keychain (tested with a test entry) or, failing that, into a file only you can read; it never ends up in the logs. There is a "Test connection" button.
- **Backup** (BASE-07): exports a zip with memory, settings, configuration, personality, timers and voice (never models, logs, recordings, tokens or extension variables) and restores it. Before restoring it saves a copy of what is there; after a restore all extensions are switched off again. Proven.
- **Extensions (MCP)** (BASE-03): programs you install and Aria uses through the MCP protocol. Power **off by default**. Local programs only (stdio): no HTTP/SSE, no resources or prompts. They start only from a phrase you link in Settings, they ask for a "yes" (by default) and never run in private mode. Tested with a fake server and with a real one built with the official MCP SDK. What you ask is passed to that program: if it goes on the internet, it leaves your computer.
- **Liquid Glass** (BASE-10): from macOS 26 Settings have a lighter glass look; older macOS keeps the previous look. Settings have been seen on macOS 27: the glass sits behind cards and rows (put on the cards themselves it made them look empty). For the overlay see the next item.
- **New overlay, Mac only** (extra, added later): it no longer sits at the bottom, it drops down from under the notch (from the edge of the menu bar if the Mac has no notch). It is a glass circle with the usual dots inside (they move with the same logic: listening, thinking, speaking) and, below it, a glass rectangle with what Aria says, in black; when she speaks aloud the words light up as she says them. What you say is not shown by default: Settings → "Text on screen" → "Show what I say too" adds a second, small blue rectangle with the transcript; it applies at once, without restarting. The long-task bar sits inside the rectangle; with the microphone muted there is an orange badge on the circle. The status text ("Listening", "Thinking") and the "⌥ Space to stop her" reminder are gone: the key works as before. From macOS 26 it is real Liquid Glass, with reflections; on macOS 13, 14 and 15 it is the system blur. With "Reduce Motion" it fades in. On Windows and in the browser the previous overlay stays (`overlay.html`). Seen on a MacBook Pro with macOS 27, on a test copy; **to try on macOS 13-15 and on a Mac without a notch**.

## Other fixes

- **"What can you do?"** rewritten: it now mentions the new things too, only those switched on and available on that computer, in seven sentences at most. On the Mac it no longer says "I can't make phone calls".
- **A name that only sounds like yours stays as it is.** Before, if your name was Mario, "call Marco" or "Marco's birthday" became "Mario" (speech recognition was "corrected" towards your name). Now your name is put in only when you introduce yourself ("my name is…", "I'm…", "hi…,"), and your city only where a place belongs ("in…", "to…"), never in a request that names a person. This changes a 0.4 behaviour.
- **When something goes wrong** Aria says a fixed sentence ("I couldn't do it, sorry…") instead of the program's error message, which could contain text from a page or a book; the log keeps only the error type and the program lines.
- **"Screen Recording" permission after an update**: macOS kept the old version's entry in the list, switched on but no longer recognised, and Aria kept asking for the permission even though it looked granted. Now, the first time the permission is missing, Aria removes its own old entry by itself (once per installed version) and tells you to switch it on again. For the other permissions (Accessibility, Microphone) the fix is the same by hand: in System Settings remove Aria with the minus and add it again.
- **`install.sh` stopped right after signing** ("IDENTITY…: unbound variable") when the app is signed with a certificate ("Aria Local" or
  "Apple Development") and you run it from Terminal: macOS's bash glued the closing guillemet (») to the variable name. The app was
  already installed and signed, but the later steps (chatbot and models) were skipped. This predates 0.5.
- **Windows**: Mac-only features answer as in 0.4 instead of "only on the Mac" or pointing to Settings and Shortcuts that don't exist there; Home Assistant is set up in the configuration file; `powers:` also covers Smart Turn.

## To try

In order of importance:

1. Calls, messages, Mail, printing, camera: on a real Mac with an iPhone nearby. Clicking and typing in apps (Accessibility): in everyday apps, including Chrome, Spotify, Discord and VS Code.
2. Calendar and Reminders (moving events, heads-up before appointments), gentle alarm and the "good night" / "good morning" routines.
3. Radio and podcasts in Music; "read me this article" with Safari and Chrome (Automation permission).
4. Listening: Smart Turn (if it cuts you off mid-sentence, turn it off), live listening, interruption and resume with real speakers, asking only for the missed part.
5. By ear: fillers (`turn.filler_after_ms` at about 900), the voice that follows your mood, the slowed-down voice, the emergency numbers, the alarm volume.
6. With the real model: games, revision, English practice, interpreter, song workshop, topic suggestions.
7. Text only live with a real microphone; the new overlay on macOS 13-15 and on a Mac without a notch; Settings with your real data (seen only on a test copy, with no memory).
8. A real Home Assistant, tuner and metronome with real instruments.

## Limits

- **ZONOS3-Mini**: needs mlx-audio 0.6.6 or later (0.5.8 is shipped): until you update it the previous voice stays. Updating it also moves mlx, and the natural voice would need re-testing.
- **Large natural voice** (Qwen3-TTS 1.7B): only Macs with at least 24 GB of memory.
- **Smart Turn** is off by default because it judges mostly by intonation and may cut you off in the middle of a sentence.
- **KIParla calibration** not done yet: the previous dose of spoken-language words stays.
- **Extensions (MCP)**: local programs only (stdio), no HTTP/SSE.
- **New overlay**: Mac only; real glass (Liquid Glass) needs macOS 26, on macOS 13-15 it is the system blur. On Windows and in the browser the previous one stays.
- **Messages**: iMessage and SMS only. A bare "scrivi a Luca che arrivo" is not recognised as a message: say "manda un messaggio a Luca che arrivo".
- **Home Assistant**: lights, plugs and scenes only; never locks, doors, blinds or heating.
- **A small chatbot's answers** stay those of a small model: it may call itself "pronto" in the masculine, or invent experiences.
- **Windows**: 0.5 also works there where it makes sense (see [windows/README.md](../windows/README.md)); Mac-only features answer as in 0.4 and the new Settings pages do not exist.
- **Going back to 0.4**: your memory stays, but if you then change version or models from 0.4's Settings, the new 0.5 choices (voice speed and volume, character, how you want replies, learned words, your commands, routines, Home Assistant, extensions) are lost: 0.4 does not know them.
