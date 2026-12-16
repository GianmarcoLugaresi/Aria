#!/usr/bin/env bash
# Compila l'app e assembla Aria.app.   Uso:  ./build_app.sh [cartella-di-destinazione]
set -euo pipefail
cd "$(dirname "$0")"
DEST="${1:-build}"
APP="$DEST/Aria.app"

swift build -c release --arch arm64
BIN="$(swift build -c release --arch arm64 --show-bin-path)/Aria"

rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
cp "$BIN" "$APP/Contents/MacOS/Aria"
cp Resources/orb.html Resources/neural.js "$APP/Contents/Resources/"                    # i pallini della schermatina (overlay.html e' la schermata di Windows)
[ -f Resources/AppIcon.icns ] && cp Resources/AppIcon.icns "$APP/Contents/Resources/"
cp Resources/MenuIcon.png Resources/MenuIconMuted.png "$APP/Contents/Resources/"        # logo nella barra dei menu

cat > "$APP/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>Aria</string>
  <key>CFBundleDisplayName</key><string>Aria</string>
  <key>CFBundleIdentifier</key><string>it.aria.assistente</string>
  <key>CFBundleExecutable</key><string>Aria</string>
  <key>CFBundleIconFile</key><string>AppIcon</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>0.5.0</string>
  <key>CFBundleVersion</key><string>6</string>
  <key>CFBundleDevelopmentRegion</key><string>en</string>
  <key>CFBundleLocalizations</key><array><string>en</string><string>it</string></array>
  <key>LSMinimumSystemVersion</key><string>13.0</string>
  <key>LSUIElement</key><true/>
  <key>NSHighResolutionCapable</key><true/>
  <key>NSAppleEventsUsageDescription</key><string>Aria controls Reminders, Calendar, Music, Contacts, Messages, Mail, your apps and your Shortcuts only when you ask her out loud.</string>
  <key>NSContactsUsageDescription</key><string>Aria looks up the name you say in your Contacts to call or text that person, only when you ask her. Your contacts stay on your Mac.</string>
  <key>NSCameraUsageDescription</key><string>Aria takes a photo only when you ask her to read a label, reads the text and deletes the photo right away. Nothing is sent to anyone.</string>
  <key>NSMicrophoneUsageDescription</key><string>Aria listens to your voice to answer you. The audio stays on your Mac and is not sent to anyone.</string>
  <key>LSApplicationCategoryType</key><string>public.app-category.productivity</string>
</dict></plist>
PLIST

# I testi che macOS mostra nelle richieste di permesso seguono la lingua del Mac: inglese di fabbrica (Info.plist), italiano per chi ha il Mac in italiano.
mkdir -p "$APP/Contents/Resources/en.lproj" "$APP/Contents/Resources/it.lproj"
cat > "$APP/Contents/Resources/en.lproj/InfoPlist.strings" <<'STRINGS'
"NSAppleEventsUsageDescription" = "Aria controls Reminders, Calendar, Music, Contacts, Messages, Mail, your apps and your Shortcuts only when you ask her out loud.";
"NSContactsUsageDescription" = "Aria looks up the name you say in your Contacts to call or text that person, only when you ask her. Your contacts stay on your Mac.";
"NSCameraUsageDescription" = "Aria takes a photo only when you ask her to read a label, reads the text and deletes the photo right away. Nothing is sent to anyone.";
"NSMicrophoneUsageDescription" = "Aria listens to your voice to answer you. The audio stays on your Mac and is not sent to anyone.";
STRINGS
cat > "$APP/Contents/Resources/it.lproj/InfoPlist.strings" <<'STRINGS'
"NSAppleEventsUsageDescription" = "Aria controlla Promemoria, Calendario, Musica, Contatti, Messaggi, Mail, le tue app e le tue Scorciatoie solo quando glielo chiedi a voce.";
"NSContactsUsageDescription" = "Aria cerca nei tuoi Contatti il nome che dici per chiamare o scrivere a quella persona, solo quando glielo chiedi. I contatti restano sul tuo Mac.";
"NSCameraUsageDescription" = "Aria scatta una foto solo quando le chiedi di leggere un'etichetta, legge il testo e cancella subito la foto. Non viene inviato niente a nessuno.";
"NSMicrophoneUsageDescription" = "Aria ascolta la tua voce per risponderti. L'audio resta sul tuo Mac e non viene inviato a nessuno.";
STRINGS

# Firma. Con la firma «ad hoc» l'identita' dell'app e' l'impronta del file: a OGNI ricompilazione macOS la considera un'app nuova e i permessi
# (microfono, Registrazione schermo, Accessibilita') vanno ridati, anche se nelle Impostazioni Aria sembra ancora attiva.
# Se nel portachiavi c'e' un certificato per firmare codice chiamato «Aria Local» (Accesso Portachiavi > Assistente Certificati > Crea un certificato,
# tipo «Firma del codice»), si usa quello: l'identita' resta la stessa tra una versione e l'altra e i permessi restano.
IDENTITY="${ARIA_SIGN_IDENTITY:-}"
if [ -z "$IDENTITY" ]; then                                       # «Aria Local», altrimenti il certificato «Apple Development» di Xcode (gratis con l'ID Apple)
  IDENTITY="$(security find-identity -v -p codesigning 2>/dev/null | grep -o '"Aria Local"' | head -1 | tr -d '"' || true)"
  [ -z "$IDENTITY" ] && IDENTITY="$(security find-identity -v -p codesigning 2>/dev/null | grep -o '"Apple Development: [^"]*"' | head -1 | tr -d '"' || true)"
fi
# ${IDENTITY} tra graffe prima di «»» o di una lettera accentata: la bash di macOS nel Terminale (UTF-8) attacca quel carattere al nome
# della variabile, e con set -u lo script si fermava qui, subito dopo la firma («IDENTITY…: unbound variable»)
if [ -n "$IDENTITY" ] && security find-identity -v -p codesigning 2>/dev/null | grep -q "\"$IDENTITY\""; then
  if codesign --force --deep --sign "$IDENTITY" "$APP" >/dev/null 2>&1; then
    echo "Firmata con «${IDENTITY}»: i permessi restano tra una versione e l'altra."
  else                                                                # (portachiavi rifiutato o certificato scaduto: si torna alla firma ad hoc)
    codesign --force --deep --sign - "$APP" >/dev/null 2>&1 || true
    echo "attenzione: firma con «${IDENTITY}» non riuscita: firmata ad hoc (i permessi di macOS vanno ridati dopo l'aggiornamento)"
  fi
else
  codesign --force --deep --sign - "$APP" >/dev/null 2>&1 || echo "attenzione: firma non riuscita"
  echo "Firma ad hoc: dopo l'aggiornamento i permessi di macOS (microfono, schermo, Accessibilità) vanno ridati."
fi
echo "Creata: $APP"
