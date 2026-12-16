// Gli elementi dell'interfaccia dell'app in primo piano (pulsanti, menu, campi, icone con descrizione) con la loro POSIZIONE ESATTA, letti con l'API Accessibilita' di macOS.
// Serve a Aria per indicare anche le icone senza scritta e le voci di menu. Tutto locale, solo quando glielo chiedi.
// Protocollo (una riga per richiesta, su stdin/stdout; all'avvio scrive «READY»):
//   «PERM»  -> {"ax":true|false}            (Aria ha il permesso «Accessibilita»?)
//   «ASK»   -> {"ax":true|false}            (lo chiede: macOS mostra la finestra / apre il pannello)
//   «DUMP»  -> {"ax":true,"app":"Finder","win":"build","n":N,"elements":[{"r":"AXButton","t":["Condividi"],"x":0.86,"y":0.06,"w":0.02,"h":0.03,"m":"File"}, ...]}
//             x,y = centro, w,h = dimensioni, da 0 a 1 sullo schermo PRINCIPALE (origine in alto a sinistra); "m" = il menu in alto a cui appartiene (se e' una voce di menu)
//
// Le mani (0.5, correzione 4): mouse e tastiera. Una riga JSON «{"fai":"…", …}» -> una riga JSON {"ok":true, …} | {"ok":false,"why":"…"}
//   Le misure sono in PUNTI dello schermo, origine in alto a sinistra dello schermo principale (come CGEvent): riquadro = [x, y, larghezza, altezza].
//   ciao                              -> {"ax":bool,"ascolto":"eventi|giro|no"}: il permesso, e come si accorge che l'utente riprende il mouse
//   inizio {attento}                  -> comincia un lavoro (azzera «preso»). attento=true (piu' mosse): mouse, clic o tasti dell'utente lo fermano; false: solo Esc
//   fine                              -> finisce il lavoro e smette di ascoltare
//   davanti                           -> l'app davanti {app,bid,pid,win,campo:{r,t,testo,pw,n,web}} (nel Finder anche «doc»: la cartella della finestra)
//   segui {nomi:[…],ms}               -> aspetta che una di quelle app sia davanti con una finestra pronta, e il lavoro continua li' (senza nomi: quella che e' davanti adesso)
//   pagina {ms}                       -> aspetta che la pagina web davanti sia caricata
//   elenco {menu,dock,scrivania,ms}   -> {elementi:[{i,r,t:[…],f:[…],m:[menu…],off,pw,fuoco,v,web,fuori,dock,h,s,w,u}]}; «i» vale fino al prossimo elenco
//                                        (h = un titolo che e' anche un link; s = dentro un foglio o un menu aperto; w = in un'altra finestra dell'app; u = dove porta il link, in cifre)
//   punto {x,y}                       -> cosa c'e' in quel punto dell'app davanti
//   finestre                          -> le finestre dell'app davanti, dalla piu' vicina: [{id,f,l}]
//   clic {i | x,y | qui, b:"destro", n:1-3, tasti:["cmd"…]} · premi {i} (senza mouse: voci di menu) · trascina {da:[x,y]|i, a:[x,y]|j}
//   scrivi {testo, i, modo:"qui|sostituisci|aggiungi"} -> {letto:"si|no|boh"} · tasti {combo:"cmd+shift+t", n} · scorri {dove:"giu|su|destra|sinistra|fondo|cima", quanto}
//   Una riga «!» (letta anche mentre lavora, senza risposta) ferma quello che sta facendo.
//   Perche' no: perm (manca il permesso) · vietata (Terminale, password, Privacy, finestre di sistema) · cambiata (davanti c'e' un'altra app) · utente (hai ripreso tu il mouse o la
//   tastiera) · coperto · sparito · spento · password · nocampo · fuori · fermo (fermata) · solo (prove: non e' la finestra di prova) · fallito
//   Prove: ARIA_MANI_SOLO=<pid> — ogni azione e' rifiutata se davanti non c'e' quel processo.
// Compilazione: vedi app/install.sh
import AppKit
import ApplicationServices
import Carbon
import Foundation

func say(_ s: String) { FileHandle.standardOutput.write((s + "\n").data(using: .utf8)!) }
func jsonLine(_ obj: Any) -> String {
    guard let d = try? JSONSerialization.data(withJSONObject: obj, options: []), let s = String(data: d, encoding: .utf8) else { return "{\"error\":\"json\"}" }
    return s
}

func attr(_ el: AXUIElement, _ name: String) -> AnyObject? {
    var v: CFTypeRef?
    return AXUIElementCopyAttributeValue(el, name as CFString, &v) == .success ? (v as AnyObject?) : nil
}

func frameOf(_ el: AXUIElement) -> CGRect? {
    guard let pv = attr(el, kAXPositionAttribute), let sv = attr(el, kAXSizeAttribute) else { return nil }
    var p = CGPoint.zero, s = CGSize.zero
    guard AXValueGetValue(pv as! AXValue, .cgPoint, &p), AXValueGetValue(sv as! AXValue, .cgSize, &s) else { return nil }
    return CGRect(origin: p, size: s)
}

func labels(_ el: AXUIElement) -> [String] {
    var out: [String] = []
    for name in [kAXTitleAttribute, kAXDescriptionAttribute, kAXHelpAttribute, "AXPlaceholderValue", kAXValueAttribute, "AXLabel"] {
        if let s = attr(el, name) as? String {
            let t = s.trimmingCharacters(in: .whitespacesAndNewlines)
            if !t.isEmpty && t.count <= 90 && !out.contains(t) { out.append(t) }
        }
    }
    return out
}

func isTrusted(prompt: Bool) -> Bool {
    let opts = [kAXTrustedCheckOptionPrompt.takeUnretainedValue() as String: prompt] as CFDictionary
    return AXIsProcessTrustedWithOptions(opts)
}

func dump() -> String {
    guard isTrusted(prompt: false) else { return jsonLine(["ax": false]) }
    guard let app = NSWorkspace.shared.frontmostApplication else { return jsonLine(["ax": true, "n": 0, "elements": []]) }
    let axApp = AXUIElementCreateApplication(app.processIdentifier)
    AXUIElementSetMessagingTimeout(axApp, 0.4)
    _ = AXUIElementSetAttributeValue(axApp, "AXManualAccessibility" as CFString, kCFBooleanTrue)         // le app Chromium/Electron espongono cosi' anche il contenuto delle pagine
    let screen = NSScreen.screens.first?.frame.size ?? CGSize(width: 1, height: 1)
    let deadline = Date().addingTimeInterval(2.0)
    var elements: [[String: Any]] = []
    var winTitle = ""
    let interesting: Set<String> = ["AXButton", "AXMenuItem", "AXMenuBarItem", "AXMenuButton", "AXPopUpButton", "AXCheckBox", "AXRadioButton", "AXTextField", "AXTextArea", "AXLink", "AXTab",
                                    "AXTabGroup", "AXComboBox", "AXSlider", "AXSearchField", "AXImage", "AXStaticText", "AXCell", "AXRow", "AXDisclosureTriangle", "AXToolbar", "AXSegmentedControl", "AXGroup", "AXHeading"]

    func walk(_ el: AXUIElement, depth: Int, menu: String?) {
        if depth > 16 || elements.count >= 3500 || Date() > deadline { return }
        let role = (attr(el, kAXRoleAttribute) as? String) ?? ""
        var currentMenu = menu
        if depth == 1 && role == "AXMenuBarItem" { currentMenu = (attr(el, kAXTitleAttribute) as? String) ?? menu }
        if interesting.contains(role), let f = frameOf(el), f.width > 2, f.height > 2 {
            var t = labels(el)
            if role == "AXStaticText" || role == "AXGroup" || role == "AXCell" || role == "AXRow" { t = t.filter { $0.count <= 60 } }
            if !t.isEmpty {
                var d: [String: Any] = ["r": role, "t": t, "x": ((f.midX / screen.width) * 1000).rounded() / 1000, "y": ((f.midY / screen.height) * 1000).rounded() / 1000,
                                        "w": ((f.width / screen.width) * 1000).rounded() / 1000, "h": ((f.height / screen.height) * 1000).rounded() / 1000]
                if let m = currentMenu, role == "AXMenuItem" || role == "AXMenuBarItem" { d["m"] = m }
                if let en = attr(el, kAXEnabledAttribute) as? Bool, !en { d["off"] = true }
                elements.append(d)
            }
        }
        if let kids = attr(el, kAXChildrenAttribute) as? [AXUIElement] {
            for k in kids { walk(k, depth: depth + 1, menu: currentMenu) }
        }
    }
    if let wins = attr(axApp, kAXWindowsAttribute) as? [AXUIElement] {
        for (i, w) in wins.enumerated() where i < 4 {
            if i == 0 { winTitle = (attr(w, kAXTitleAttribute) as? String) ?? "" }
            walk(w, depth: 0, menu: nil)
        }
    }
    if let bar = attr(axApp, kAXMenuBarAttribute) {
        walk(bar as! AXUIElement, depth: 0, menu: nil)
    }
    return jsonLine(["ax": true, "app": app.localizedName ?? "", "win": winTitle, "n": elements.count, "elements": elements])
}

func hasPress(_ el: AXUIElement) -> Bool {
    var names: CFArray?
    guard AXUIElementCopyActionNames(el, &names) == .success, let arr = names as? [String] else { return false }
    return arr.contains(kAXPressAction as String)
}

// ================================================================================================ le mani (0.5, correzione 4)
let STAMP: Int64 = 0x4152_4941                                  // «ARIA»: il timbro sugli eventi fatti da qui. Quelli senza timbro li ha fatti l'utente

/// Quello che si dividono il filo che lavora, quello che legge le righe e quello che ascolta l'utente.
final class Stato {
    private let lock = NSLock()
    struct Dati { var attivo = false, attento = false, alt = false, muove = false; var preso: String?; var mosso = 0.0, quando = 0.0; var rotella = 0; var ultimo: CGPoint? }
    private var d = Dati()
    func con<T>(_ f: (inout Dati) -> T) -> T { lock.lock(); defer { lock.unlock() }; return f(&d) }
}
let stato = Stato()
let SOLO: pid_t? = ProcessInfo.processInfo.environment["ARIA_MANI_SOLO"].flatMap { pid_t($0) }
let sorgente: CGEventSource? = {
    let s = CGEventSource(stateID: .privateState)               // (privata: se l'utente tiene premuto un tasto, non si mescola ai nostri)
    s?.userData = STAMP
    s?.localEventsSuppressionInterval = 0                       // il mouse vero non si blocca mai mentre lavora: deve poterlo riprendere subito
    return s
}()

// ---------------------------------------------------------------- accorgersi dell'utente
var ascoltatore: CFMachPort?
var modoAscolto = "no"

func sentito(_ tipo: CGEventType, _ e: CGEvent) {
    stato.con { d in
        guard d.attivo, d.preso == nil else { return }
        switch tipo {
        case .keyDown:
            if e.getIntegerValueField(.keyboardEventKeycode) == 53 { d.preso = "esc" } else if d.attento { d.preso = "tasto" }
        case .leftMouseDown, .rightMouseDown, .otherMouseDown:
            if d.attento { d.preso = "clic" }
        case .scrollWheel:
            guard d.attento, e.getIntegerValueField(.scrollWheelEventMomentumPhase) == 0 else { return }       // (la coda di uno scorrimento gia' finito non conta)
            d.rotella += 1
            if d.rotella > 4 { d.preso = "mouse" }
        default:                                                // il mouse si muove: un tremolio sul trackpad non e' «lo riprendo io»
            guard d.attento else { return }
            let ora = ProcessInfo.processInfo.systemUptime
            if ora - d.quando > 0.8 { d.mosso = 0 }
            d.quando = ora
            d.mosso += hypot(e.getDoubleValueField(.mouseEventDeltaX), e.getDoubleValueField(.mouseEventDeltaY))
            if d.mosso > 45 { d.preso = "mouse" }
        }
    }
}

func avviaAscolto() {
    guard ascoltatore == nil, modoAscolto == "no" else { if let a = ascoltatore { CGEvent.tapEnable(tap: a, enable: true) }; return }
    var maschera: CGEventMask = 0
    for t in [CGEventType.keyDown, .leftMouseDown, .rightMouseDown, .otherMouseDown, .mouseMoved, .leftMouseDragged, .rightMouseDragged, .scrollWheel] { maschera |= 1 << CGEventMask(t.rawValue) }
    let cb: CGEventTapCallBack = { _, tipo, e, _ in
        if tipo == .tapDisabledByTimeout || tipo == .tapDisabledByUserInput {
            if let a = ascoltatore { CGEvent.tapEnable(tap: a, enable: true) }
        } else if e.getIntegerValueField(.eventSourceUserData) != STAMP {
            sentito(tipo, e)
        }
        return Unmanaged.passUnretained(e)                      // non si mangia mai niente: si guarda e basta
    }
    for modo in [CGEventTapOptions.defaultTap, .listenOnly] {   // il primo vuole l'Accessibilita' (che c'e' gia'), il secondo il «monitoraggio dell'input»
        if let a = CGEvent.tapCreate(tap: .cgSessionEventTap, place: .headInsertEventTap, options: modo, eventsOfInterest: maschera, callback: cb, userInfo: nil) {
            ascoltatore = a
            break
        }
    }
    if let a = ascoltatore {
        modoAscolto = "eventi"
        let giro = CFMachPortCreateRunLoopSource(kCFAllocatorDefault, a, 0)
        Thread.detachNewThread { CFRunLoopAddSource(CFRunLoopGetCurrent(), giro, .commonModes); CGEvent.tapEnable(tap: a, enable: true); CFRunLoopRun() }
        usleep(15000)
    } else {                                                    // niente ascoltatore: si controlla dov'e' il puntatore e se Esc e' premuto
        modoAscolto = "giro"
        Thread.detachNewThread {
            while true {
                usleep(30000)
                let dove = CGEvent(source: nil)?.location
                let esc = CGEventSource.keyState(.hidSystemState, key: 53)
                stato.con { d in
                    guard d.attivo, d.preso == nil, !d.muove else { return }
                    if esc { d.preso = "esc" }
                    if d.attento, let u = d.ultimo, let p = dove, hypot(p.x - u.x, p.y - u.y) > 40 { d.preso = "mouse" }
                }
            }
        }
    }
}

// ---------------------------------------------------------------- chi e' davanti, e cosa non si tocca mai
let NO_APP: Set<String> = ["com.apple.Terminal", "com.googlecode.iterm2", "dev.warp.Warp-Stable", "net.kovidgoyal.kitty", "org.alacritty", "io.alacritty", "com.github.wez.wezterm", "co.zeit.hyper",
                           "com.mitchellh.ghostty", "com.apple.Passwords", "com.apple.keychainaccess", "com.1password.1password", "com.agilebits.onepassword7", "com.agilebits.onepassword-osx",
                           "com.bitwarden.desktop", "org.keepassxc.keepassxc", "com.lastpass.LastPass", "com.dashlane.dashlanephonefinal", "me.proton.pass.electron", "com.apple.SecurityAgent",
                           "com.apple.LocalAuthentication.UIAgent", "com.apple.UserNotificationCenter", "com.apple.accessibility.universalAccessAuthWarn", "com.apple.coreservices.uiagent",
                           "com.apple.loginwindow", "com.apple.ScreenSaver.Engine"]
let NO_PANNELLO = try! NSRegularExpression(pattern: "privacy|sicurezza|security|password|touch id|utenti e gruppi|users & groups", options: [.caseInsensitive])

func pidOf(_ el: AXUIElement) -> pid_t { var p: pid_t = 0; return AXUIElementGetPid(el, &p) == .success ? p : 0 }

/// L'app che riceve i tasti. Si chiede all'Accessibilita': NSWorkspace, in un programma senza giro di eventi, resta fermo all'app che c'era quando e' partito.
func pidDavanti() -> pid_t {
    let sys = AXUIElementCreateSystemWide()
    AXUIElementSetMessagingTimeout(sys, 0.6)
    if let a = attr(sys, kAXFocusedApplicationAttribute) { let p = pidOf(a as! AXUIElement); if p > 0 { return p } }
    RunLoop.current.run(mode: .default, before: Date(timeIntervalSinceNow: 0.01))
    return NSWorkspace.shared.frontmostApplication?.processIdentifier ?? 0
}

func appAX(_ pid: pid_t, _ timeout: Float = 0.8) -> AXUIElement {
    let a = AXUIElementCreateApplication(pid)
    AXUIElementSetMessagingTimeout(a, timeout)
    return a
}

func finestraDavanti(_ ax: AXUIElement) -> AXUIElement? {
    for k in [kAXFocusedWindowAttribute, kAXMainWindowAttribute] { if let w = attr(ax, k) { return (w as! AXUIElement) } }
    return (attr(ax, kAXWindowsAttribute) as? [AXUIElement])?.first
}

func vietata(_ pid: pid_t) -> Bool {
    guard let bid = NSRunningApplication(processIdentifier: pid)?.bundleIdentifier else { return false }
    if NO_APP.contains(bid) { return true }
    if bid == "com.apple.systempreferences", let w = finestraDavanti(appAX(pid)), let t = attr(w, kAXTitleAttribute) as? String {       // Impostazioni di Sistema si', ma non «Privacy e sicurezza»
        return NO_PANNELLO.firstMatch(in: t, range: NSRange(t.startIndex..., in: t)) != nil
    }
    return false
}

var bersaglio: pid_t = 0                                        // l'app del lavoro in corso: se davanti ne compare un'altra ci si ferma

/// Il controllo prima di OGNI azione. nil = si puo'.
func divieto() -> String? {
    let (alt, preso) = stato.con { ($0.alt, $0.preso) }
    if alt { return "fermo" }
    if preso != nil { return "utente" }
    guard isTrusted(prompt: false) else { return "perm" }
    let p = pidDavanti()
    if let s = SOLO, p != s { return "solo" }
    if vietata(p) { return "vietata" }
    if bersaglio != 0 && p != bersaglio { return "cambiata" }
    return nil
}
func no(_ why: String, _ altro: [String: Any] = [:]) -> [String: Any] { altro.merging(["ok": false, "why": why]) { a, _ in a } }
func si(_ altro: [String: Any] = [:]) -> [String: Any] { altro.merging(["ok": true]) { a, _ in a } }

// ---------------------------------------------------------------- leggere gli elementi
/// Piu' attributi in una volta sola: dieci volte piu' veloce che uno alla volta (le pagine web hanno migliaia di elementi).
func tanti(_ el: AXUIElement, _ nomi: [String]) -> [String: AnyObject] {
    var v: CFArray?
    guard AXUIElementCopyMultipleAttributeValues(el, nomi as CFArray, AXCopyMultipleAttributeOptions(rawValue: 0), &v) == .success, let a = v as? [AnyObject], a.count == nomi.count else { return [:] }
    var out: [String: AnyObject] = [:]
    for (n, x) in zip(nomi, a) {
        if x is NSNull { continue }
        if CFGetTypeID(x) == AXValueGetTypeID(), AXValueGetType(x as! AXValue) == .axError { continue }
        out[n] = x
    }
    return out
}
func riquadro(_ d: [String: AnyObject]) -> CGRect? {
    guard let pv = d[kAXPositionAttribute], let sv = d[kAXSizeAttribute], CFGetTypeID(pv) == AXValueGetTypeID(), CFGetTypeID(sv) == AXValueGetTypeID() else { return nil }
    var p = CGPoint.zero, s = CGSize.zero
    guard AXValueGetValue(pv as! AXValue, .cgPoint, &p), AXValueGetValue(sv as! AXValue, .cgSize, &s), p.x.isFinite, p.y.isFinite, s.width.isFinite, s.height.isFinite else { return nil }
    return CGRect(origin: p, size: s)
}
func pulito(_ s: String, _ n: Int = 90) -> String {
    let t = s.split(whereSeparator: { $0.isWhitespace || $0.isNewline }).joined(separator: " ")
    return t.count <= n ? t : String(t.prefix(n))
}

let RUOLI_CAMPO: Set<String> = ["AXTextField", "AXTextArea", "AXComboBox", "AXSearchField", "AXSecureTextField"]
let RUOLI_PREMI: Set<String> = ["AXButton", "AXLink", "AXMenuButton", "AXPopUpButton", "AXCheckBox", "AXRadioButton", "AXTab", "AXDisclosureTriangle", "AXMenuItem", "AXMenuBarItem", "AXCell",
                                "AXRow", "AXDockItem", "AXSwitch", "AXToggle", "AXSegmentedControl", "AXIncrementor", "AXColorWell"]
let RUOLI_ALTRI: Set<String> = ["AXStaticText", "AXImage", "AXHeading", "AXSlider", "AXGroup", "AXTabGroup", "AXValueIndicator"]
let BASE = [kAXRoleAttribute, kAXSubroleAttribute, kAXPositionAttribute, kAXSizeAttribute, kAXTitleAttribute, kAXDescriptionAttribute, kAXEnabledAttribute, kAXChildrenAttribute]

struct Voce { let el: AXUIElement; let ruolo: String; var nomi: [String]; var f: CGRect; let vista: CGRect; let menu: [String]; let off: Bool; let pw: Bool; let web: Bool; let dock: Bool; var valore: Int?; var fuoco: Bool; var figli: [String]; var testa = false; var foglio = false; var finestra = 0; var meta = 0 }
var voci: [Voce] = []
var sveglie: Set<pid_t> = []                                    // le app a cui si e' gia' chiesto di mostrare le pagine web (lo fanno dopo un attimo, e solo la prima volta)

final class Raccolta {
    var visti = 0, vuoti = 0                                    // vuoti = riquadri grandi senza niente dentro: spesso una pagina web che non si e' ancora svegliata
    let fine: Date, massimo: Int
    init(ms: Double, massimo: Int) { fine = Date().addingTimeInterval(ms / 1000); self.massimo = massimo }
    var foglio = false, intesta = false, finestra = 0           // dove siamo adesso: dentro un foglio/una finestrella aperta sopra, dentro un titolo, e in quale finestra dell'app
    var collega: Int?                                           // il link in cui siamo
    var basta: Bool { visti > 14000 || voci.count >= massimo || Date() > fine }

    /// `vista` = la parte di schermo in cui l'elemento si vede davvero (la finestra, poi ogni riquadro che scorre). `padrone` = il pulsante/riga che lo contiene e che non ha un nome suo.
    func giro(_ el: AXUIElement, _ prof: Int, _ vista: CGRect, _ padrone: Int?, _ web: Bool) {
        if prof > 70 || basta { return }
        visti += 1
        let d = tanti(el, BASE)
        let ruolo = (d[kAXRoleAttribute] as? String) ?? ""
        let sotto = (d[kAXSubroleAttribute] as? String) ?? ""
        if ruolo == "AXScrollBar" || ruolo == "AXColumn" { return }
        let prima = (foglio, intesta, collega)
        defer { (foglio, intesta, collega) = prima }
        if ruolo == "AXSheet" || ruolo == "AXPopover" || ruolo == "AXMenu" { foglio = true }
        if ruolo == "AXHeading" { intesta = true; if let k = collega { voci[k].testa = true } }                     // (un risultato di ricerca, un video, un articolo: il titolo e' un link)
        let f = riquadro(d) ?? .zero
        if f.width > 200, f.height > 160, figliDi(d).isEmpty, ruolo == "AXGroup" || ruolo == "AXScrollArea" || ruolo == "AXUnknown" { vuoti += 1 }
        var v = vista, p = padrone
        let dentroWeb = web || ruolo == "AXWebArea"
        if ruolo == "AXScrollArea" || ruolo == "AXWebArea", f.width > 1, f.height > 1 { let x = vista.intersection(f); if !x.isNull { v = x } }
        let pw = ruolo == "AXSecureTextField" || sotto == "AXSecureTextField"
        var campo = RUOLI_CAMPO.contains(ruolo)
        let premi = RUOLI_PREMI.contains(ruolo)
        if campo, !pw, !dentroWeb, ruolo == "AXTextField", let k = p, voci[k].ruolo == "AXRow" || voci[k].ruolo == "AXCell",                       // nelle righe degli elenchi (il Finder, le tabelle) il nome sta in un «campo»: e' una scritta
           let t = attr(el, kAXValueAttribute) as? String, !pulito(t).isEmpty, (attr(el, kAXFocusedAttribute) as? Bool) != true {
            if voci[k].figli.count < 5 { voci[k].figli.append(pulito(t)) }
            campo = false
            return
        }
        if (campo || premi || RUOLI_ALTRI.contains(ruolo)), f.width > 2, f.height > 2, f.width < 6000 {
            var nomi: [String] = []
            func metti(_ o: AnyObject?, _ n: Int = 90) { if let s = o as? String { let t = pulito(s, n); if !t.isEmpty && !nomi.contains(t) { nomi.append(t) } } }
            metti(d[kAXTitleAttribute]); metti(d[kAXDescriptionAttribute])
            var valore: Int?, fuoco = false
            if ruolo == "AXStaticText" {
                metti(attr(el, kAXValueAttribute), 120)
            } else if campo {
                let e = tanti(el, ["AXPlaceholderValue", kAXHelpAttribute, kAXTitleUIElementAttribute, kAXFocusedAttribute])
                metti(e["AXPlaceholderValue"]); metti(e[kAXHelpAttribute])
                if let t = e[kAXTitleUIElementAttribute], CFGetTypeID(t) == AXUIElementGetTypeID() { let q = tanti(t as! AXUIElement, [kAXValueAttribute, kAXTitleAttribute]); metti(q[kAXValueAttribute]); metti(q[kAXTitleAttribute]) }
                fuoco = (e[kAXFocusedAttribute] as? Bool) ?? false
            } else if premi || ruolo == "AXImage" {
                let e = tanti(el, [kAXHelpAttribute, kAXValueAttribute])
                metti(e[kAXHelpAttribute])
                if ruolo == "AXCheckBox" || ruolo == "AXRadioButton" || ruolo == "AXSwitch" || ruolo == "AXToggle" { valore = (e[kAXValueAttribute] as? NSNumber)?.intValue }
                else if nomi.isEmpty || ruolo == "AXPopUpButton" { metti(e[kAXValueAttribute], 60) }
            }
            let contenitore = ruolo == "AXGroup" || ruolo == "AXTabGroup"
            if ruolo == "AXStaticText" || ruolo == "AXImage" || ruolo == "AXHeading", let k = p, let t = nomi.first {          // il testo dentro un pulsante, un link o una riga senza nome e' il nome di quello
                if voci[k].figli.count < 5 && !voci[k].figli.contains(t) { voci[k].figli.append(t) }
                if ruolo != "AXImage" { for c in figliDi(d) { giro(c, prof + 1, v, p, dentroWeb) }; return }
            }
            if campo || premi || (!nomi.isEmpty && !(contenitore && (nomi[0].count > 60 || f.width > 900))) {
                voci.append(Voce(el: el, ruolo: ruolo == "AXRadioButton" && sotto == "AXTabButton" ? "AXTab" : ruolo, nomi: nomi, f: f, vista: v, menu: [], off: (d[kAXEnabledAttribute] as? Bool) == false,
                                 pw: pw, web: dentroWeb, dock: false, valore: valore, fuoco: fuoco, figli: [], testa: intesta, foglio: foglio, finestra: finestra,
                                 meta: ruolo == "AXLink" ? ((attr(el, "AXURL") as? URL)?.absoluteString.hashValue ?? 0) : 0))
                if ruolo == "AXLink" { collega = voci.count - 1 }
                if premi && (nomi.isEmpty || ruolo == "AXRow" || ruolo == "AXCell") { p = voci.count - 1 } else if premi { p = nil }
            }
            if campo { return }                                 // (dentro un campo c'e' solo quello che ha scritto l'utente)
        }
        for c in figliDi(d) { giro(c, prof + 1, v, p, dentroWeb) }
    }
    func figliDi(_ d: [String: AnyObject]) -> [AXUIElement] { (d[kAXChildrenAttribute] as? [AXUIElement]) ?? [] }

    /// Molte app non dicono come si chiama un campo: il nome e' la scritta subito a sinistra («Nome:») o subito sopra.
    func vicini() {
        let scritte = voci.filter { $0.ruolo == "AXStaticText" && $0.menu.isEmpty && !$0.nomi.isEmpty && $0.nomi[0].count <= 40 }
        for k in voci.indices where RUOLI_CAMPO.contains(voci[k].ruolo) || voci[k].ruolo == "AXPopUpButton" || (voci[k].nomi.isEmpty && ["AXCheckBox", "AXSlider", "AXSwitch", "AXRadioButton"].contains(voci[k].ruolo)) {
            let f = voci[k].f
            var meglio: (Double, String)?
            for s in scritte {
                let g = s.f
                let accanto = min(f.maxY, g.maxY) - max(f.minY, g.minY) > 0.5 * min(g.height, 22) && g.maxX <= f.minX + 4 && g.midY < f.minY + 34
                let sopra = g.maxY <= f.minY + 4 && min(f.maxX, g.maxX) - max(f.minX, g.minX) > 0 && abs(g.minX - f.minX) < 40
                let dist = accanto ? Double(f.minX - g.maxX) : sopra ? Double(f.minY - g.maxY) * 4 : 1e9
                if dist < (accanto ? 160 : 100), dist < (meglio?.0 ?? 1e9) { meglio = (dist, s.nomi[0]) }
            }
            if let m = meglio { let t = pulito(m.1.trimmingCharacters(in: CharacterSet(charactersIn: " :*"))); if !t.isEmpty && !voci[k].nomi.contains(t) { voci[k].nomi.append(t) } }
        }
    }

    func menu(_ el: AXUIElement, _ prof: Int, _ via: [String]) {
        if prof > 8 || basta { return }
        visti += 1
        let d = tanti(el, [kAXRoleAttribute, kAXTitleAttribute, kAXEnabledAttribute, kAXChildrenAttribute, kAXPositionAttribute, kAXSizeAttribute])
        let ruolo = (d[kAXRoleAttribute] as? String) ?? "", nome = pulito((d[kAXTitleAttribute] as? String) ?? "")
        var qui = via
        if ruolo == "AXMenuBarItem" || ruolo == "AXMenuItem" {
            if nome.isEmpty && ruolo == "AXMenuItem" { return }                                              // una riga divisoria
            if ruolo == "AXMenuBarItem" && nome == "Apple" { return }                                        // Spegni, Riavvia, Esci dall'account: non da qui
            voci.append(Voce(el: el, ruolo: ruolo, nomi: [nome], f: riquadro(d) ?? .zero, vista: .infinite, menu: via, off: (d[kAXEnabledAttribute] as? Bool) == false, pw: false, web: false, dock: false, valore: nil, fuoco: false, figli: []))
            qui.append(nome)
        }
        for c in figliDi(d) { menu(c, prof + 1, qui) }
    }
}

func schermoDi(_ r: CGRect) -> CGRect {                          // lo schermo (in coordinate CGEvent) che contiene il centro di r
    let h = NSScreen.screens.first?.frame.height ?? 0
    let tutti = NSScreen.screens.map { CGRect(x: $0.frame.minX, y: h - $0.frame.maxY, width: $0.frame.width, height: $0.frame.height) }
    return tutti.first { $0.contains(CGPoint(x: r.midX, y: r.midY)) } ?? tutti.first ?? .infinite
}

func elenco(_ q: [String: Any]) -> [String: Any] {
    guard isTrusted(prompt: false) else { return no("perm") }
    let pid = pidDavanti()
    if let s = SOLO, pid != s { return no("solo") }
    if vietata(pid) { return no("vietata") }
    let ax = appAX(pid, 0.6)
    let chromium = attr(ax, "AXManualAccessibility") != nil || (NSRunningApplication(processIdentifier: pid)?.bundleIdentifier ?? "").range(of: "chrome|chromium|brave|edgemac|vivaldi|opera|electron|thebrowser", options: [.regularExpression, .caseInsensitive]) != nil
    _ = AXUIElementSetAttributeValue(ax, "AXManualAccessibility" as CFString, kCFBooleanTrue)               // le app fatte con Chromium mostrano cosi' il contenuto delle pagine
    let ms = (q["ms"] as? Double) ?? 2500
    let soloMenu = (q["soltanto"] as? String) == "menu"
    var titolo = "", visti = 0, raccolta = Raccolta(ms: ms, massimo: 4000)
    func finestre() {
        voci = []
        raccolta = Raccolta(ms: ms, massimo: 4000)
        let prima = finestraDavanti(ax)
        var tutte = (attr(ax, kAXWindowsAttribute) as? [AXUIElement]) ?? []
        if let p = prima { tutte.removeAll { CFEqual($0, p) }; tutte.insert(p, at: 0) }
        for (k, w) in tutte.enumerated() where k < 4 {
            let d = tanti(w, [kAXTitleAttribute, kAXPositionAttribute, kAXSizeAttribute, "AXMinimized"])
            if (d["AXMinimized"] as? Bool) == true { continue }
            if k == 0 { titolo = pulito((d[kAXTitleAttribute] as? String) ?? "", 120) }
            let f = riquadro(d) ?? .infinite
            raccolta.finestra = k
            raccolta.giro(w, 0, f.intersection(schermoDi(f)).isNull ? f : f.intersection(schermoDi(f)), nil, false)
        }
        if tutte.isEmpty, let k = attr(ax, kAXFocusedUIElementAttribute) { raccolta.giro(k as! AXUIElement, 0, .infinite, nil, false) }
    }
    if !soloMenu {
        finestre()
        if (chromium || raccolta.vuoti > 0) && !sveglie.contains(pid) {                                     // appena svegliate, le pagine compaiono dopo un attimo
            for _ in 0..<6 where voci.filter({ $0.web }).count < 4 { usleep(250_000); finestre() }
        }
        sveglie.insert(pid)
        raccolta.vicini()
        visti = raccolta.visti
    } else { voci = [] }
    if soloMenu || (q["menu"] as? Bool) == true, let b = attr(ax, kAXMenuBarAttribute) { raccolta = Raccolta(ms: ms, massimo: voci.count + 2500); raccolta.menu(b as! AXUIElement, 0, []) }
    if (q["dock"] as? Bool) == true, SOLO == nil, let dk = NSRunningApplication.runningApplications(withBundleIdentifier: "com.apple.dock").first {
        for lista in (attr(appAX(dk.processIdentifier), kAXChildrenAttribute) as? [AXUIElement]) ?? [] {
            for x in (attr(lista, kAXChildrenAttribute) as? [AXUIElement]) ?? [] {
                let d = tanti(x, [kAXTitleAttribute, kAXPositionAttribute, kAXSizeAttribute])
                if let t = d[kAXTitleAttribute] as? String, !t.isEmpty, let f = riquadro(d) {
                    voci.append(Voce(el: x, ruolo: "AXDockItem", nomi: [pulito(t)], f: f, vista: .infinite, menu: [], off: false, pw: false, web: false, dock: true, valore: nil, fuoco: false, figli: []))
                }
            }
        }
    }
    if (q["scrivania"] as? Bool) == true, SOLO == nil, let fi = NSRunningApplication.runningApplications(withBundleIdentifier: "com.apple.finder").first {
        let r = Raccolta(ms: 900, massimo: voci.count + 400)
        for c in (attr(appAX(fi.processIdentifier), kAXChildrenAttribute) as? [AXUIElement]) ?? [] where (attr(c, kAXRoleAttribute) as? String) == "AXScrollArea" { r.giro(c, 0, .infinite, nil, false) }
    }
    var fuori: [[String: Any]] = []
    for (i, v) in voci.enumerated() {
        var nomi = v.nomi
        if !v.figli.isEmpty { let t = pulito(v.figli.joined(separator: " "), 120); if nomi.isEmpty || v.ruolo == "AXRow" || v.ruolo == "AXCell" { if !nomi.contains(t) { nomi.insert(t, at: 0) } } }
        if nomi.isEmpty && !RUOLI_CAMPO.contains(v.ruolo) { continue }
        var d: [String: Any] = ["i": i, "r": v.ruolo, "t": nomi, "f": [v.f.minX, v.f.minY, v.f.width, v.f.height].map { ($0 * 10).rounded() / 10 }]
        if !v.menu.isEmpty { d["m"] = v.menu }
        if v.off { d["off"] = true }
        if v.pw { d["pw"] = true }
        if v.web { d["web"] = true }
        if v.dock { d["dock"] = true }
        if v.fuoco { d["fuoco"] = true }
        if v.testa { d["h"] = true }
        if v.foglio { d["s"] = true }
        if v.finestra > 0 { d["w"] = v.finestra }
        if v.meta != 0 { d["u"] = v.meta }
        if let x = v.valore { d["v"] = x }
        if v.menu.isEmpty && v.ruolo != "AXMenuBarItem" && !v.vista.insetBy(dx: -1, dy: -1).contains(CGPoint(x: v.f.midX, y: v.f.midY)) { d["fuori"] = true }
        fuori.append(d)
    }
    return si(["app": NSRunningApplication(processIdentifier: pid)?.localizedName ?? "", "win": titolo, "n": fuori.count, "visti": visti, "elementi": fuori])
}

// ---------------------------------------------------------------- il campo attivo
func fuocoDi(_ pid: pid_t) -> AXUIElement? {
    if let f = attr(appAX(pid), kAXFocusedUIElementAttribute) { return (f as! AXUIElement) }
    let sys = AXUIElementCreateSystemWide()
    AXUIElementSetMessagingTimeout(sys, 0.6)
    if let f = attr(sys, kAXFocusedUIElementAttribute), pidOf(f as! AXUIElement) == pid { return (f as! AXUIElement) }
    return nil
}
func impostabile(_ el: AXUIElement, _ nome: String) -> Bool { var s: DarwinBoolean = false; return AXUIElementIsAttributeSettable(el, nome as CFString, &s) == .success && s.boolValue }
func eCampo(_ el: AXUIElement) -> Bool {
    let r = (attr(el, kAXRoleAttribute) as? String) ?? ""
    return RUOLI_CAMPO.contains(r) || impostabile(el, kAXSelectedTextAttribute) || attr(el, "AXEditableAncestor") != nil
}
func ePassword(_ el: AXUIElement) -> Bool {
    (attr(el, kAXRoleAttribute) as? String) == "AXSecureTextField" || (attr(el, kAXSubroleAttribute) as? String) == "AXSecureTextField"
}
func eWeb(_ el: AXUIElement) -> Bool { attr(el, "AXDOMClassList") != nil || attr(el, "AXDOMIdentifier") != nil }
func lungo(_ el: AXUIElement) -> Int? { (attr(el, kAXNumberOfCharactersAttribute) as? NSNumber)?.intValue ?? (attr(el, kAXValueAttribute) as? String)?.utf16.count }

func campoAttivo(_ pid: pid_t) -> [String: Any]? {
    guard let f = fuocoDi(pid) else { return nil }
    var d: [String: Any] = ["r": (attr(f, kAXRoleAttribute) as? String) ?? "", "testo": eCampo(f), "pw": ePassword(f), "web": eWeb(f)]
    if let n = lungo(f) { d["n"] = n }
    var nomi: [String] = []
    for k in [kAXTitleAttribute, kAXDescriptionAttribute, "AXPlaceholderValue"] { if let s = attr(f, k) as? String { let t = pulito(s); if !t.isEmpty && !nomi.contains(t) { nomi.append(t) } } }
    if let t = attr(f, kAXTitleUIElementAttribute), let s = attr(t as! AXUIElement, kAXValueAttribute) as? String { nomi.append(pulito(s)) }
    d["t"] = nomi
    return d
}

func davanti() -> [String: Any] {
    guard isTrusted(prompt: false) else { return no("perm") }
    let p = pidDavanti()
    if let s = SOLO, p != s { return no("solo") }
    let a = NSRunningApplication(processIdentifier: p)
    var d: [String: Any] = ["app": a?.localizedName ?? "", "bid": a?.bundleIdentifier ?? "", "pid": Int(p), "file": a?.bundleURL?.deletingPathExtension().lastPathComponent ?? ""]
    if vietata(p) { d["vietata"] = true; return si(d) }
    let ax = appAX(p)
    if let w = finestraDavanti(ax) {
        d["win"] = pulito((attr(w, kAXTitleAttribute) as? String) ?? "", 120)
        if let f = frameOf(w) { d["f"] = [f.minX, f.minY, f.width, f.height] }
        if a?.bundleIdentifier == "com.apple.finder", let u = attr(w, kAXDocumentAttribute) as? String { d["doc"] = u }
    }
    if let c = campoAttivo(p) { d["campo"] = c }
    return si(d)
}

func stesso(_ s: String) -> String { s.folding(options: [.diacriticInsensitive, .caseInsensitive], locale: nil).filter { $0.isLetter || $0.isNumber } }

/// Aspetta davvero: l'app giusta davanti, con una finestra che non si muove piu'.
func segui(_ q: [String: Any]) -> [String: Any] {
    let nomi = ((q["nomi"] as? [String]) ?? []).map(stesso).filter { !$0.isEmpty }
    let fine = Date().addingTimeInterval(((q["ms"] as? Double) ?? 8000) / 1000)
    var ultima: CGRect?, ferma = 0, giusta = false
    while true {
        if stato.con({ $0.alt }) { return no("fermo") }
        if stato.con({ $0.preso }) != nil { return no("utente") }
        guard isTrusted(prompt: false) else { return no("perm") }
        let p = pidDavanti()
        if let a = NSRunningApplication(processIdentifier: p) {
            let suoi = [a.localizedName, a.bundleURL?.deletingPathExtension().lastPathComponent, a.executableURL?.lastPathComponent].compactMap { $0 }.map(stesso)
            giusta = nomi.isEmpty || suoi.contains { x in nomi.contains { $0 == x || (x.count > 3 && $0.count > 3 && (x.hasPrefix($0) || $0.hasPrefix(x))) } }
            if giusta && (SOLO == nil || SOLO == p) {
                let ax = appAX(p)
                if let w = finestraDavanti(ax), let f = frameOf(w), f.width > 40 {
                    if f == ultima { ferma += 1 } else { ferma = 0; ultima = f }
                    if ferma >= 2 { bersaglio = p; return davanti() }
                }
            }
        }
        if Date() > fine { break }
        usleep(90_000)
    }
    if giusta && (SOLO == nil || SOLO == pidDavanti()) { bersaglio = pidDavanti(); return davanti() }                  // davanti c'e', ma senza finestre (capita: sta ancora aprendo, o non ne ha)
    return no("cambiata")
}

func trovaWeb(_ el: AXUIElement, _ prof: Int, _ fine: Date) -> AXUIElement? {
    if prof > 25 || Date() > fine { return nil }
    let d = tanti(el, [kAXRoleAttribute, kAXChildrenAttribute])
    if (d[kAXRoleAttribute] as? String) == "AXWebArea" { return el }
    for c in (d[kAXChildrenAttribute] as? [AXUIElement]) ?? [] { if let w = trovaWeb(c, prof + 1, fine) { return w } }
    return nil
}
func pagina(_ q: [String: Any]) -> [String: Any] {
    let fine = Date().addingTimeInterval(((q["ms"] as? Double) ?? 8000) / 1000)
    var pronta = 0
    while Date() < fine {
        if let w = divieto() { return no(w) }
        let ax = appAX(pidDavanti())
        _ = AXUIElementSetAttributeValue(ax, "AXManualAccessibility" as CFString, kCFBooleanTrue)
        if let f = finestraDavanti(ax), let w = trovaWeb(f, 0, Date().addingTimeInterval(0.8)) {
            let caricata = (attr(w, "AXLoaded") as? Bool) ?? ((attr(w, "AXLoadingProgress") as? NSNumber).map { $0.doubleValue >= 0.99 } ?? true)
            let figli = (attr(w, kAXChildrenAttribute) as? [AXUIElement])?.count ?? 0
            if caricata && figli > 0 { pronta += 1; if pronta >= 3 { return si(["pagina": true]) } } else { pronta = 0 }
        }
        usleep(150_000)
    }
    return si(["pagina": false])
}

// ---------------------------------------------------------------- il mouse
func manda(_ t: CGEventType, _ p: CGPoint, _ b: CGMouseButton = .left, _ n: Int64 = 1, _ flag: CGEventFlags = []) {
    guard let e = CGEvent(mouseEventSource: sorgente, mouseType: t, mouseCursorPosition: p, mouseButton: b) else { return }
    if t != .mouseMoved { e.setIntegerValueField(.mouseEventClickState, value: n) }
    e.setIntegerValueField(.eventSourceUserData, value: STAMP)
    e.flags = flag
    e.post(tap: .cghidEventTap)
    stato.con { $0.ultimo = p }
}

/// Il puntatore ci va a vista, non con un salto: si capisce dove sta per cliccare (e le app vedono che ci e' passato sopra). Falso se l'utente lo riprende.
func vai(_ p: CGPoint, _ tipo: CGEventType = .mouseMoved, _ b: CGMouseButton = .left, _ n: Int64 = 1, durata: Double = 0.2) -> Bool {
    let da = CGEvent(source: nil)?.location ?? p
    let dist = hypot(p.x - da.x, p.y - da.y)
    let passi = dist < 3 ? 1 : max(4, Int(min(durata, 0.08 + dist / 4000) / 0.011))
    stato.con { $0.muove = true }
    defer { stato.con { $0.muove = false } }
    for k in 1...passi {
        let (preso, alt) = stato.con { ($0.preso, $0.alt) }
        if preso != nil || alt { return false }
        let t = Double(k) / Double(passi), u = t * t * (3 - 2 * t)                                           // parte piano, arriva piano
        manda(tipo, CGPoint(x: da.x + (p.x - da.x) * u, y: da.y + (p.y - da.y) * u), b, n)
        usleep(11_000)
    }
    return true
}

/// Di chi e' la finestra che riceverebbe un clic in quel punto (quelle che lasciano passare i clic, come la schermatina di Aria, non contano).
let appKit: Bool = { _ = NSApplication.shared; return true }()  // senza questo collegamento, la prima volta «che finestra c'e' li'?» risponde zero
func chiRiceve(_ p: CGPoint) -> pid_t {
    _ = appKit
    let h = NSScreen.screens.first?.frame.height ?? 0
    let n = NSWindow.windowNumber(at: NSPoint(x: p.x, y: h - p.y), belowWindowWithWindowNumber: 0)
    guard n > 0, let l = CGWindowListCopyWindowInfo([.optionIncludingWindow], CGWindowID(n)) as? [[String: Any]], let w = l.first, let q = w[kCGWindowOwnerPID as String] as? Int else { return 0 }
    return pid_t(q)
}

func parente(_ a: AXUIElement, _ b: AXUIElement, _ gradini: Int) -> Bool {          // a e' b, o sta dentro b
    var x = a
    for _ in 0...gradini { if CFEqual(x, b) { return true }; guard let p = attr(x, kAXParentAttribute) else { return false }; x = p as! AXUIElement }
    return false
}

/// In quel punto dell'app c'e' proprio quell'elemento (o una sua parte)?
func cePropio(_ ax: AXUIElement, _ p: CGPoint, _ v: Voce) -> Bool {
    var h: AXUIElement?
    guard AXUIElementCopyElementAtPosition(ax, Float(p.x), Float(p.y), &h) == .success, let hit = h else { return true }          // l'app non lo sa dire: ci si fida del riquadro
    if parente(hit, v.el, 14) || parente(v.el, hit, 6) { return true }
    guard let f = frameOf(hit) else { return true }
    return f.insetBy(dx: -2, dy: -2).contains(v.f) && f.width * f.height < 6 * max(v.f.width * v.f.height, 1)
}

func bottoni(_ q: [String: Any]) -> (CGMouseButton, CGEventType, CGEventType) {
    (q["b"] as? String) == "destro" ? (.right, .rightMouseDown, .rightMouseUp) : (.left, .leftMouseDown, .leftMouseUp)
}
func bandiere(_ t: [String]) -> CGEventFlags? {
    var f: CGEventFlags = []
    for x in t {
        switch x {
        case "cmd": f.insert(.maskCommand)
        case "shift": f.insert(.maskShift)
        case "alt": f.insert(.maskAlternate)
        case "ctrl": f.insert(.maskControl)
        case "fn": f.insert(.maskSecondaryFn)
        default: return nil
        }
    }
    return f
}

/// Rilegge l'elemento adesso: se non c'e' piu', se ha cambiato nome o se e' spento, niente.
func rileggi(_ i: Int) -> (Voce?, String?) {
    guard i >= 0, i < voci.count else { return (nil, "sparito") }
    var v = voci[i]
    guard let f = frameOf(v.el), (attr(v.el, kAXRoleAttribute) as? String) != nil else { return (nil, "sparito") }
    if let t = v.nomi.first, v.figli.isEmpty, !RUOLI_CAMPO.contains(v.ruolo) {
        let d = tanti(v.el, [kAXTitleAttribute, kAXDescriptionAttribute, kAXHelpAttribute, kAXValueAttribute])
        let ora = d.values.compactMap { ($0 as? String).map { pulito($0, 120) } }
        if !ora.contains(where: { $0 == t || $0.hasPrefix(t) || t.hasPrefix($0) && !$0.isEmpty }) { return (nil, "sparito") }
    }
    if (attr(v.el, kAXEnabledAttribute) as? Bool) == false { return (nil, "spento") }
    v.f = f
    voci[i].f = f
    return (v, nil)
}

func clicIn(_ p: CGPoint, _ q: [String: Any]) -> [String: Any] {
    let (b, giu, su) = bottoni(q)
    guard let f = bandiere((q["tasti"] as? [String]) ?? []) else { return no("fallito") }
    let n = max(1, min(3, (q["n"] as? Int) ?? 1))
    guard vai(p) else { return no(stato.con { $0.alt } ? "fermo" : "utente") }
    usleep(45_000)
    if let w = divieto() { return no(w) }
    tenendo(f) { g in
        for k in 1...n {                                        // giu' e su sempre insieme: un pulsante del mouse non resta mai premuto a meta'
            manda(giu, p, b, Int64(k), g)
            usleep(28_000)
            manda(su, p, b, Int64(k), g)
            if k < n { usleep(55_000) }
        }
    }
    usleep(60_000)
    return si(["x": p.x, "y": p.y])
}

func clic(_ q: [String: Any]) -> [String: Any] {
    if let w = divieto() { return no(w) }
    let pid = pidDavanti()
    if let i = q["i"] as? Int {
        var (v, perche) = rileggi(i)
        guard v != nil else { return no(perche ?? "sparito") }
        if v!.pw && (q["b"] as? String) != "destro" { return no("password") }
        if !v!.menu.isEmpty || v!.ruolo == "AXMenuItem" { return premi(q) }
        func punto(_ v: Voce) -> CGPoint? {
            let r = v.f.intersection(v.vista)
            return r.isNull || r.width < 2 || r.height < 2 ? nil : CGPoint(x: r.midX, y: r.midY)
        }
        var p = punto(v!)
        if p == nil {                                           // c'e' ma non si vede: prima la si fa scorrere in vista
            AXUIElementPerformAction(v!.el, "AXScrollToVisible" as CFString)
            usleep(350_000)
            (v, perche) = rileggi(i)
            guard v != nil else { return no(perche ?? "sparito") }
            p = punto(v!)
        }
        let padrone = v!.dock ? pidOf(v!.el) : pid
        if let p = p, v!.dock || (chiRiceve(p) == padrone && cePropio(appAX(pid), p, v!)) { return clicIn(p, q) }
        if (q["n"] as? Int) ?? 1 == 1 && (q["b"] as? String) != "destro" && hasPress(v!.el) {                // coperto o fuori vista: si preme senza mouse
            return AXUIElementPerformAction(v!.el, kAXPressAction as CFString) == .success ? si(["senza": true]) : no("coperto")
        }
        return no(p == nil ? "fuori" : "coperto")
    }
    var p = CGPoint.zero
    if (q["qui"] as? Bool) == true {                            // «clicca qui»: dov'e' gia' il puntatore
        guard let ora = CGEvent(source: nil)?.location else { return no("fallito") }
        p = ora
    } else {
        guard let x = q["x"] as? Double, let y = q["y"] as? Double, x.isFinite, y.isFinite else { return no("fallito") }
        p = CGPoint(x: x, y: y)
    }
    let chi = chiRiceve(p)
    if chi != pid { return no(chi == 0 ? "fuori" : "coperto") }
    var h: AXUIElement?
    if AXUIElementCopyElementAtPosition(appAX(pid), Float(p.x), Float(p.y), &h) == .success, let hit = h, ePassword(hit) { return no("password") }
    return clicIn(p, q)
}

func premi(_ q: [String: Any]) -> [String: Any] {
    if let w = divieto() { return no(w) }
    guard let i = q["i"] as? Int else { return no("fallito") }
    let (v, perche) = rileggi(i)
    guard let v = v else { return no(perche ?? "sparito") }
    if v.pw { return no("password") }
    let r = AXUIElementPerformAction(v.el, kAXPressAction as CFString)
    usleep(60_000)
    return r == .success || r == .cannotComplete ? si(["senza": true]) : no("fallito")                       // (cannotComplete: il menu ha aperto una finestra e non risponde finche' non si chiude)
}

func trascina(_ q: [String: Any]) -> [String: Any] {
    if let w = divieto() { return no(w) }
    let pid = pidDavanti()
    func dove(_ punto: String, _ indice: String) -> CGPoint? {
        if let a = q[punto] as? [Double], a.count == 2 { return CGPoint(x: a[0], y: a[1]) }
        if let i = q[indice] as? Int, let v = rileggi(i).0 { return CGPoint(x: v.f.midX, y: v.f.midY) }
        return nil
    }
    guard let a = dove("da", "i"), let b = dove("a", "j") else { return no("sparito") }
    if chiRiceve(a) != pid || chiRiceve(b) == 0 { return no("coperto") }
    guard vai(a) else { return no("utente") }
    if let w = divieto() { return no(w) }
    manda(.leftMouseDown, a)
    usleep(140_000)
    let finito = vai(b, .leftMouseDragged, durata: 0.45)
    usleep(120_000)
    manda(.leftMouseUp, CGEvent(source: nil)?.location ?? b)    // il pulsante si rilascia SEMPRE, anche se a meta' l'hai ripreso tu
    usleep(80_000)
    return finito ? si() : no("utente")
}

func scorri(_ q: [String: Any]) -> [String: Any] {
    if let w = divieto() { return no(w) }
    let pid = pidDavanti(), dove = (q["dove"] as? String) ?? "giu"
    guard let w = finestraDavanti(appAX(pid)), let f = frameOf(w) else { return no("fuori") }
    let ora = CGEvent(source: nil)?.location ?? .zero
    var p = ora
    if let x = q["x"] as? Double, let y = q["y"] as? Double { p = CGPoint(x: x, y: y) }
    else if !f.contains(ora) || chiRiceve(ora) != pid { p = CGPoint(x: f.midX, y: f.midY + f.height * 0.08) }          // dove sta gia' il mouse, se e' su quella finestra; se no in mezzo
    if chiRiceve(p) != pid { return no("coperto") }
    if p != ora { guard vai(p) else { return no("utente") } }
    let quanto = max(1, min(30, (q["quanto"] as? Int) ?? 5)), tutto = dove == "fondo" || dove == "cima"
    let giri = tutto ? 45 : quanto * 2, px: Int32 = tutto ? 1600 : 45
    for _ in 0..<giri {
        if let w = divieto() { return no(w) }
        let v: Int32 = dove == "giu" || dove == "fondo" ? -px : dove == "su" || dove == "cima" ? px : 0
        let o: Int32 = dove == "destra" ? -px : dove == "sinistra" ? px : 0
        guard let e = CGEvent(scrollWheelEvent2Source: sorgente, units: .pixel, wheelCount: 2, wheel1: v, wheel2: o, wheel3: 0) else { return no("fallito") }
        e.setIntegerValueField(.eventSourceUserData, value: STAMP)
        e.location = p
        e.post(tap: .cghidEventTap)
        usleep(tutto ? 22_000 : 14_000)
    }
    usleep(120_000)
    return si()
}

// ---------------------------------------------------------------- la tastiera
let TASTI: [String: CGKeyCode] = ["return": 36, "enter": 76, "tab": 48, "space": 49, "delete": 51, "fwddelete": 117, "esc": 53, "left": 123, "right": 124, "down": 125, "up": 126, "home": 115, "end": 119,
                                  "pageup": 116, "pagedown": 121, "f1": 122, "f2": 120, "f3": 99, "f4": 118, "f5": 96, "f6": 97, "f7": 98, "f8": 100, "f9": 101, "f10": 109, "f11": 103, "f12": 111]

/// Che tasto fa quella lettera sulla tastiera scelta adesso (italiana, americana…): «cmd+z» deve premere il tasto della z.
func tastoDi(_ c: Character) -> (CGKeyCode, Bool)? {
    guard let src = TISCopyCurrentKeyboardLayoutInputSource()?.takeRetainedValue(), let p = TISGetInputSourceProperty(src, kTISPropertyUnicodeKeyLayoutData) else { return nil }
    let data = Unmanaged<CFData>.fromOpaque(p).takeUnretainedValue() as Data
    return data.withUnsafeBytes { (b: UnsafeRawBufferPointer) -> (CGKeyCode, Bool)? in
        guard let l = b.bindMemory(to: UCKeyboardLayout.self).baseAddress else { return nil }
        for shift in [false, true] {
            for k in 0..<UInt16(51) where k != 36 && k != 48 && k != 49 {
                var morto: UInt32 = 0, n = 0
                var u = [UniChar](repeating: 0, count: 4)
                let ok = UCKeyTranslate(l, k, UInt16(kUCKeyActionDown), shift ? UInt32(shiftKey >> 8) : 0, UInt32(LMGetKbdType()), OptionBits(kUCKeyTranslateNoDeadKeysMask), &morto, 4, &n, &u)
                if ok == noErr, n > 0, String(utf16CodeUnits: u, count: n).lowercased() == String(c).lowercased() { return (CGKeyCode(k), shift) }
            }
        }
        return nil
    }
}

let SPECIALI: [(CGEventFlags, CGKeyCode)] = [(.maskControl, 59), (.maskAlternate, 58), (.maskShift, 56), (.maskCommand, 55)]
func tasto(_ k: CGKeyCode, _ giu: Bool, _ f: CGEventFlags) {
    guard let e = CGEvent(keyboardEventSource: sorgente, virtualKey: k, keyDown: giu) else { return }
    e.flags = f                                                 // scritti tutti, mai «quelli di prima piu' questi»: l'evento nuovo si porta dietro il cmd di quello vecchio, e un tab diventa cmd+tab
    e.setIntegerValueField(.eventSourceUserData, value: STAMP)
    e.post(tap: .cghidEventTap)
    usleep(7_000)
}
/// Fa una cosa tenendo premuti cmd, shift… come una mano: giu', la cosa, su. Cosi' alla fine non resta premuto niente, nemmeno per il Mac.
func tenendo(_ f: CGEventFlags, _ cosa: (CGEventFlags) -> Void) {
    var ora: CGEventFlags = []
    for (b, k) in SPECIALI where f.contains(b) { ora.insert(b); tasto(k, true, ora) }
    cosa(ora)
    for (b, k) in SPECIALI.reversed() where f.contains(b) { ora.remove(b); tasto(k, false, ora) }
}
func batti(_ k: CGKeyCode, _ f: CGEventFlags) -> Bool {
    let lontano: CGEventFlags = [123, 124, 125, 126].contains(k) ? [.maskNumericPad, .maskSecondaryFn] : [115, 116, 117, 119, 121].contains(k) || (k >= 96 && k <= 122 && k != 110) ? .maskSecondaryFn : []
    tenendo(f) { g in tasto(k, true, g.union(lontano)); tasto(k, false, g.union(lontano)) }
    return true
}

func tasti(_ q: [String: Any]) -> [String: Any] {
    if let w = divieto() { return no(w) }
    let detto = ((q["combo"] as? String) ?? "").lowercased()
    let parti = detto.components(separatedBy: "+").filter { !$0.isEmpty } + (detto.hasSuffix("+") ? ["+"] : [])      // «cmd++»: l'ultimo piu' e' il tasto
    guard let ultimo = parti.last, var f = bandiere(Array(parti.dropLast())) else { return no("fallito") }
    var k = TASTI[ultimo]
    if k == nil, ultimo.count == 1, let (c, shift) = tastoDi(ultimo.first!) { k = c; if shift && !f.contains(.maskShift) && !f.contains(.maskCommand) { f.insert(.maskShift) } }
    guard let codice = k else { return no("fallito") }
    if let e = fuocoDi(pidDavanti()), ePassword(e), f.isEmpty, ultimo.count == 1 || ultimo == "space" { return no("password") }
    for _ in 0..<max(1, min(50, (q["n"] as? Int) ?? 1)) {
        if let w = divieto() { return no(w) }
        guard batti(codice, f) else { return no("fallito") }
        usleep(22_000)
    }
    usleep(50_000)
    return si()
}

func digita(_ testo: String) -> String? {                       // nil = fatto; altrimenti perche' no
    var pezzo: [UniChar] = []
    func via() -> String? {
        if pezzo.isEmpty { return nil }
        if let w = divieto() { return w }
        for giu in [true, false] {
            guard let e = CGEvent(keyboardEventSource: sorgente, virtualKey: 0, keyDown: giu) else { return "fallito" }
            e.flags = []
            e.keyboardSetUnicodeString(stringLength: pezzo.count, unicodeString: pezzo)
            e.setIntegerValueField(.eventSourceUserData, value: STAMP)
            e.post(tap: .cghidEventTap)
        }
        usleep(13_000)
        pezzo = []
        return nil
    }
    for c in testo {                                            // mai a meta' di un carattere (le faccine sono fatte di piu' pezzi)
        let u = Array(String(c).utf16)
        if pezzo.count + u.count > 16, let w = via() { return w }
        pezzo += u
    }
    return via()
}

func scrivi(_ q: [String: Any]) -> [String: Any] {
    if let w = divieto() { return no(w) }
    guard let grezzo = q["testo"] as? String, !grezzo.isEmpty, grezzo.count <= 4000 else { return no("fallito") }
    let pid = pidDavanti(), modo = (q["modo"] as? String) ?? "qui"
    if let i = q["i"] as? Int {                                 // prima ci si mette dentro, come farebbe una persona
        let (v, perche) = rileggi(i)
        guard let v = v else { return no(perche ?? "sparito") }
        if v.pw { return no("password") }
        let gia = fuocoDi(pid).map { CFEqual($0, v.el) } ?? false
        if !gia {
            var c = clic(["i": i])
            if (c["ok"] as? Bool) != true, impostabile(v.el, kAXFocusedAttribute), AXUIElementSetAttributeValue(v.el, kAXFocusedAttribute as CFString, kCFBooleanTrue) == .success { c = si() }
            if (c["ok"] as? Bool) != true { return c }
            var dentro = false
            for _ in 0..<12 { if let f = fuocoDi(pid), eCampo(f) { dentro = true; break }; usleep(60_000) }
            if !dentro { return no("nocampo") }
        }
    }
    let fuoco = fuocoDi(pid)
    if let f = fuoco {
        if ePassword(f) { return no("password") }
        if !eCampo(f) { return no("nocampo", ["r": (attr(f, kAXRoleAttribute) as? String) ?? ""]) }
    } else if (q["cieco"] as? Bool) != true { return no("nocampo", ["cieco": true]) }                        // l'app non dice dove sta il cursore
    else if IsSecureEventInputEnabled() { return no("password") }
    let ruolo = fuoco.flatMap { attr($0, kAXRoleAttribute) as? String } ?? "", web = fuoco.map(eWeb) ?? false
    let aRighe = ruolo == "AXTextArea" && !web
    if let f = fuoco, modo != "qui", let n = lungo(f), n > 0 {
        var r = modo == "sostituisci" ? CFRange(location: 0, length: n) : CFRange(location: n, length: 0)
        if !web, impostabile(f, kAXSelectedTextRangeAttribute), let v = AXValueCreate(.cfRange, &r), AXUIElementSetAttributeValue(f, kAXSelectedTextRangeAttribute as CFString, v) == .success { usleep(30_000) }
        else { _ = modo == "sostituisci" ? tastoDi("a").map { batti($0.0, .maskCommand) } : batti(125, .maskCommand); usleep(60_000) }
    }
    let testo = aRighe ? grezzo : grezzo.replacingOccurrences(of: "[\\r\\n\\t]+", with: " ", options: .regularExpression)         // un «a capo» in una chat spedirebbe il messaggio
    let prima = fuoco.flatMap { attr($0, kAXValueAttribute) as? String }
    let tutto = modo == "sostituisci" && fuoco != nil
    if let f = fuoco, !web, !testo.isEmpty, (attr(f, kAXSelectedTextAttribute) as? String) == testo {          // c'e' gia' scritto proprio questo, ed e' selezionato: riscriverlo lo raddoppierebbe soltanto
        return si(["letto": "si", "app": NSRunningApplication(processIdentifier: pid)?.localizedName ?? ""])
    }
    func letto() -> String {
        guard let f = fuocoDi(pid), let v = attr(f, kAXValueAttribute) as? String else { return "boh" }
        if tutto && (v == testo || (!stesso(testo).isEmpty && stesso(v) == stesso(testo))) { return "si" }
        if stesso(v).contains(stesso(testo)) && v != prima { return "si" }
        return v == prima ? "no" : "boh"
    }
    var esito = "no"
    if let f = fuoco, !web, impostabile(f, kAXSelectedTextAttribute), AXUIElementSetAttributeValue(f, kAXSelectedTextAttribute as CFString, testo as CFTypeRef) == .success {
        for _ in 0..<10 { usleep(40_000); esito = letto(); if esito == "si" { break } }                        // (alcune app lo mostrano dopo un attimo: scriverlo di nuovo lo raddoppierebbe)
    }
    if esito == "no" {                                          // (Chrome e le app fatte come lui dicono di si' ma non scrivono) -> come una tastiera
        if let w = digita(testo.replacingOccurrences(of: "\n", with: " ")) { return no(w) }
        for _ in 0..<10 { usleep(50_000); esito = letto(); if esito == "si" { break } }
    }
    if prima == nil && esito == "no" { esito = "boh" }
    return si(["letto": esito, "app": NSRunningApplication(processIdentifier: pid)?.localizedName ?? ""])
}

// ---------------------------------------------------------------- guardare un punto, e le finestre da fotografare
func punto(_ q: [String: Any]) -> [String: Any] {
    guard isTrusted(prompt: false) else { return no("perm") }
    guard let x = q["x"] as? Double, let y = q["y"] as? Double, x.isFinite, y.isFinite else { return no("fallito") }
    let pid = pidDavanti()
    if let s = SOLO, pid != s { return no("solo") }
    var d: [String: Any] = ["libero": chiRiceve(CGPoint(x: x, y: y)) == pid]
    var h: AXUIElement?
    if AXUIElementCopyElementAtPosition(appAX(pid), Float(x), Float(y), &h) == .success, var el = h {
        for _ in 0..<6 {                                        // risale fino a qualcosa che si preme o che ha un nome
            let r = (attr(el, kAXRoleAttribute) as? String) ?? ""
            let t = RUOLI_CAMPO.contains(r) ? [] : labels(el)
            if RUOLI_PREMI.contains(r) || RUOLI_CAMPO.contains(r) || !t.isEmpty {
                d["r"] = r; d["t"] = t; d["pw"] = ePassword(el)
                if let f = frameOf(el) { d["f"] = [f.minX, f.minY, f.width, f.height] }
                if (attr(el, kAXEnabledAttribute) as? Bool) == false { d["off"] = true }
                break
            }
            guard let p = attr(el, kAXParentAttribute) else { break }
            el = p as! AXUIElement
        }
    }
    return si(d)
}

func finestre() -> [String: Any] {
    let pid = pidDavanti()
    if let s = SOLO, pid != s { return no("solo") }
    if vietata(pid) { return no("vietata") }
    let l = (CGWindowListCopyWindowInfo([.optionOnScreenOnly, .excludeDesktopElements], kCGNullWindowID) as? [[String: Any]]) ?? []
    var out: [[String: Any]] = []
    for w in l where (w[kCGWindowOwnerPID as String] as? Int) == Int(pid) {
        guard let b = w[kCGWindowBounds as String] as? NSDictionary, let r = CGRect(dictionaryRepresentation: b), r.width > 60, r.height > 40, ((w[kCGWindowAlpha as String] as? Double) ?? 1) > 0.05 else { continue }
        out.append(["id": (w[kCGWindowNumber as String] as? Int) ?? 0, "f": [r.minX, r.minY, r.width, r.height], "l": (w[kCGWindowLayer as String] as? Int) ?? 0])
    }
    return si(["finestre": out])
}

func mani(_ riga: String) -> [String: Any] {
    guard let d = riga.data(using: .utf8), let q = (try? JSONSerialization.jsonObject(with: d)) as? [String: Any], let fai = q["fai"] as? String else { return no("fallito") }
    switch fai {
    case "ciao":
        let ax = isTrusted(prompt: false)
        if ax { avviaAscolto(); if let a = ascoltatore { CGEvent.tapEnable(tap: a, enable: false) } }
        return si(["v": 2, "ax": ax, "ascolto": modoAscolto])
    case "inizio":
        guard isTrusted(prompt: false) else { return no("perm") }
        avviaAscolto()
        bersaglio = pidDavanti()
        stato.con { $0.preso = nil; $0.alt = false; $0.mosso = 0; $0.rotella = 0; $0.ultimo = CGEvent(source: nil)?.location; $0.attento = (q["attento"] as? Bool) ?? false; $0.attivo = true }
        return davanti().merging(["ascolto": modoAscolto]) { a, _ in a }
    case "fine":
        let preso = stato.con { d -> String? in d.attivo = false; d.alt = false; return d.preso }
        if let a = ascoltatore { CGEvent.tapEnable(tap: a, enable: false) }
        bersaglio = 0
        voci = []
        return si(preso.map { ["preso": $0] } ?? [:])
    case "davanti": return davanti()
    case "segui": return segui(q)
    case "pagina": return pagina(q)
    case "elenco": return elenco(q)
    case "punto": return punto(q)
    case "finestre": return finestre()
    case "clic": return clic(q)
    case "premi": return premi(q)
    case "trascina": return trascina(q)
    case "scorri": return scorri(q)
    case "scrivi": return scrivi(q)
    case "tasti": return tasti(q)
    default: return no("fallito")
    }
}

// ================================================================================================ il giro: le righe si leggono in un filo a parte, cosi' «!» arriva anche mentre lavora
final class Coda {
    private let c = NSCondition()
    private var righe: [String] = [], chiusa = false
    func metti(_ s: String) { c.lock(); righe.append(s); c.signal(); c.unlock() }
    func chiudi() { c.lock(); chiusa = true; c.signal(); c.unlock() }
    func prendi() -> String? { c.lock(); defer { c.unlock() }; while righe.isEmpty && !chiusa { c.wait() }; return righe.isEmpty ? nil : righe.removeFirst() }
}
let coda = Coda()
Thread.detachNewThread {
    while let riga = readLine() { if riga == "!" { stato.con { $0.alt = true } } else { coda.metti(riga) } }
    stato.con { $0.alt = true }                                 // Aria si e' chiusa: quello che stava facendo si ferma
    coda.chiudi()
}
say("READY")
while let line = coda.prendi() {
    if line.hasPrefix("{") { autoreleasepool { say(jsonLine(mani(line))) }; continue }
    switch line {
    case "PERM": say(jsonLine(["ax": isTrusted(prompt: false)]))
    case "ASK": say(jsonLine(["ax": isTrusted(prompt: true)]))
    case "DUMP": say(dump())
    default: say(jsonLine(["error": "comando sconosciuto"]))
    }
}
