import AppKit
import QuartzCore
import WebKit

// La schermatina di Aria, sotto il notch:
//   - un cerchio di vetro con dentro i pallini (orb.html + neural.js: la stessa logica di sempre, si collegano da soli al cervello);
//   - sotto, un rettangolo di vetro con quello che Aria dice. Le parole si accendono mentre le pronuncia; in solo testo restano finche' le hai lette;
//   - se lo vuoi (Impostazioni → «Mostra anche quello che dico io»), in mezzo, un rettangolino azzurro con la frase che ha capito.
// Le scritte sono dell'app, non della pagina: nere sul vetro chiaro, che si schiarisce da solo sugli sfondi scuri. Da macOS 26 il vetro e' il Liquid Glass
// di Apple; prima, la sfocatura di sistema. Su uno schermo senza notch tutto parte dal bordo della barra dei menu.

/// Le misure, in punti (il notch del MacBook Pro e' largo 185 e alto 32): il cerchio e' largo la meta' del notch.
private enum Metrics {
    static let orb: CGFloat = 92, orbGap: CGFloat = 12                           // il cerchio, e quanto sta sotto il notch
    static let width: CGFloat = 350, wide: CGFloat = 440                         // il rettangolo di Aria: di solito, e per una risposta lunga da leggere
    static let minHeight: CGFloat = 54, radius: CGFloat = 25, gap: CGFloat = 14
    static let side: CGFloat = 22, pad: CGFloat = 15                             // i margini del testo
    static let mineGap: CGFloat = 12, afterMine: CGFloat = 9                     // il rettangolino con le tue parole
    static let panel = NSSize(width: 560, height: 640)
}

/// Una molla: segue `target` partendo da dov'e', anche se il bersaglio cambia a meta' strada (niente scatti se la chiami mentre sparisce).
private struct Spring {
    var value: CGFloat, target: CGFloat, velocity: CGFloat = 0
    var response: CGFloat, damping: CGFloat
    let epsilon: CGFloat

    init(_ v: CGFloat, response: CGFloat, damping: CGFloat, epsilon: CGFloat = 0.002) {
        value = v; target = v
        self.response = response; self.damping = damping; self.epsilon = epsilon
    }

    var settled: Bool { abs(target - value) < epsilon && abs(velocity) < epsilon * 20 }

    mutating func step(_ dt: CGFloat) {
        guard !settled else { value = target; velocity = 0; return }
        let k = pow(2 * .pi / response, 2), c = 4 * .pi * damping / response
        var left = dt
        while left > 0 {
            let h = min(left, 1 / 240)
            velocity += (k * (target - value) - c * velocity) * h
            value += velocity * h
            left -= h
        }
    }

    mutating func jump(_ v: CGFloat) { value = v; target = v; velocity = 0 }
}

private func lerp(_ a: CGFloat, _ b: CGFloat, _ t: CGFloat) -> CGFloat { a + (b - a) * t }
private func smooth(_ a: CGFloat, _ b: CGFloat, _ x: CGFloat) -> CGFloat { let t = max(0, min(1, (x - a) / (b - a))); return t * t * (3 - 2 * t) }

/// Le coordinate partono dall'alto, come il disegno.
private final class TopView: NSView { override var isFlipped: Bool { true } }

/// Il pannello non diventa mai la finestra attiva (non ruba la tastiera a quella che stai usando), e alle finestre non attive macOS spegne il vetro: niente
/// riflessi, niente lente sui bordi, tinte grigie. Qui si dichiara attivo, solo per l'aspetto. (E' una risposta di AppKit non documentata: se un domani
/// sparisse, resterebbe il vetro piatto.)
private final class GlassPanel: NSPanel {
    @objc(_hasActiveAppearance) func looksActive() -> Bool { true }
}

/// Un pezzo di vetro con gli angoli tondi: Liquid Glass da macOS 26, sfocatura di sistema prima.
private final class GlassPiece {
    let view: NSView
    let content: NSView = TopView()

    /// `tint`: il colore del vetro. Va dato al vetro e non steso sopra come una velatura, che coprirebbe la luce sui bordi.
    init(clear: Bool, tint: NSColor? = nil) {
        content.wantsLayer = true
        content.layer?.masksToBounds = true
        if #available(macOS 26.0, *), !Self.plain {
            let g = NSGlassEffectView()
            g.style = clear ? .clear : .regular
            g.tintColor = tint
            g.contentView = content
            view = g
        } else {
            if let t = tint { content.layer?.backgroundColor = t.cgColor }
            content.layer?.borderWidth = 1
            content.layer?.borderColor = NSColor(white: 1, alpha: 0.5).cgColor          // il filo di luce sul bordo
            let fx = NSVisualEffectView()
            fx.material = .popover
            fx.blendingMode = .behindWindow
            fx.state = .active
            fx.wantsLayer = true
            fx.layer?.masksToBounds = true
            fx.addSubview(content)
            view = fx
        }
        view.isHidden = true
    }

    /// Solo per le prove: l'aspetto di macOS 13, 14 e 15 anche su un Mac nuovo.
    static let plain = ProcessInfo.processInfo.environment["ARIA_PLAIN_GLASS"] != nil

    func place(_ r: NSRect, radius: CGFloat) {
        view.frame = r
        content.frame = NSRect(origin: .zero, size: r.size)
        content.layer?.cornerRadius = radius
        if #available(macOS 26.0, *), let g = view as? NSGlassEffectView { g.cornerRadius = radius } else { view.layer?.cornerRadius = radius }
    }
}

/// Il testo di Aria. La frase intera prende subito il suo posto e le parole si accendono man mano: cosi' non ballano mentre arrivano.
private final class CaptionView: NSView {
    struct Style: Equatable { var size: CGFloat; var left: Bool }

    private var label = CaptionView.makeLabel(), leaving = CaptionView.makeLabel()
    private(set) var text = ""
    private var style = Style(size: 20, left: false)
    private var lit = 0                                                           // fin dove si legge (unita' UTF-16)
    private var glow: [(range: NSRange, since: CFTimeInterval)] = []              // le parole appena arrivate, che si stanno accendendo
    override var isFlipped: Bool { true }

    override init(frame: NSRect) {
        super.init(frame: frame)
        addSubview(leaving); addSubview(label)
    }

    required init?(coder: NSCoder) { fatalError() }

    private static func makeLabel() -> NSTextField {
        let l = NSTextField(wrappingLabelWithString: "")
        l.isSelectable = false
        return l
    }

    private static func attributed(_ t: String, _ s: Style) -> NSMutableAttributedString {
        let p = NSMutableParagraphStyle()
        p.alignment = s.left ? .left : .center
        p.lineSpacing = s.size < 17 ? 1.5 : 0
        return NSMutableAttributedString(string: t, attributes: [.font: NSFont.systemFont(ofSize: s.size, weight: s.size > 14 ? .semibold : .medium),
                                                                 .foregroundColor: NSColor.black.withAlphaComponent(0.9), .paragraphStyle: p])
    }

    private static let ruler = makeLabel()

    static func height(_ t: String, _ s: Style, width: CGFloat) -> CGFloat {
        ruler.attributedStringValue = attributed(t, s)
        return ceil(ruler.cell!.cellSize(forBounds: NSRect(x: 0, y: 0, width: width, height: 10_000)).height)
    }

    static func lines(_ t: String, _ s: Style, width: CGFloat) -> Int {
        let one = height("Ag", s, width: width), two = height("Ag\nAg", s, width: width)
        return 1 + Int(((height(t, s, width: width) - one) / max(1, two - one)).rounded())
    }

    private static var balance: (text: String, style: Style, width: CGFloat, result: CGFloat)?

    /// Quanto largo tenere un testo centrato di poche righe: il meno possibile senza aggiungerne una, cosi' l'ultima non resta con una parola sola.
    static func balanced(_ t: String, _ s: Style, width: CGFloat) -> CGFloat {
        if let b = balance, b.text == t, b.style == s, b.width == width { return b.result }
        let n = lines(t, s, width: width)
        var low = width * 0.45, high = width
        if !s.left, (2...4).contains(n) {
            while high - low > 4 { let mid = (low + high) / 2; if lines(t, s, width: mid) <= n { high = mid } else { low = mid } }
        }
        balance = (t, s, width, ceil(high))
        return ceil(high)
    }

    /// Mostra `t` fino al carattere `n`. Un testo diverso entra in dissolvenza; lo stesso testo che si allunga resta fermo e si accende solo il pezzo nuovo.
    func show(_ t: String, lit n: Int, style s: Style, now: CFTimeInterval) {
        if t != text || s != style {
            if text.isEmpty || s != style || !t.hasPrefix(text) {
                swap(&label, &leaving)
                leaving.alphaValue = 1
                NSAnimationContext.runAnimationGroup { $0.duration = 0.16; leaving.animator().alphaValue = 0 }
                label.alphaValue = 1
                lit = 0; glow = []
            }
            text = t; style = s
        }
        let end = min(n, (t as NSString).length)
        if end > lit { glow.append((NSRange(location: lit, length: end - lit), now)); lit = end }
        draw(now)
    }

    func clear() { text = ""; lit = 0; glow = []; label.stringValue = ""; leaving.stringValue = "" }

    private func draw(_ now: CFTimeInterval) {
        let a = Self.attributed(text, style), whole = a.length
        if lit < whole { a.addAttribute(.foregroundColor, value: NSColor.clear, range: NSRange(location: lit, length: whole - lit)) }
        for g in glow where NSMaxRange(g.range) <= whole {
            a.addAttribute(.foregroundColor, value: NSColor.black.withAlphaComponent(0.9 * smooth(0, 0.28, now - g.since)), range: g.range)
        }
        label.attributedStringValue = a
    }

    /// Un passo dell'accensione delle parole; `false` quando e' tutto fermo.
    func tick(_ now: CFTimeInterval) -> Bool {
        guard !glow.isEmpty else { return false }
        draw(now)
        glow.removeAll { now - $0.since > 0.3 }
        return true
    }

    override func layout() {
        super.layout()
        for l in [label, leaving] { l.frame = bounds }
    }

    override func setFrameSize(_ s: NSSize) { super.setFrameSize(s); needsLayout = true }
}

/// La barra dei lavori lunghi (un documento, una ricerca): sta dentro al rettangolo, sotto al testo se c'e'.
private final class ProgressRow: NSView {
    private let name = NSTextField(labelWithString: ""), percent = NSTextField(labelWithString: "")
    private let track = CALayer(), fill = CAGradientLayer()
    private(set) var active = false                                              // c'e' qualcosa da mostrare
    private var running = false, unknown = true                                  // il lavoro e' in corso; non si sa quanto manca
    private var from: CGFloat = 0, until: CGFloat = 0, eta: CGFloat = 10, shown: CGFloat = 0
    private var since: CFTimeInterval = 0, seen: CFTimeInterval = 0, ended: CFTimeInterval = 0
    static let height: CGFloat = 26, gap: CGFloat = 10
    override var isFlipped: Bool { true }

    init() {
        super.init(frame: .zero)
        wantsLayer = true
        name.font = .systemFont(ofSize: 12.5, weight: .medium); percent.font = .monospacedDigitSystemFont(ofSize: 12, weight: .medium)
        name.textColor = NSColor.black.withAlphaComponent(0.8); percent.textColor = NSColor.black.withAlphaComponent(0.55)
        name.lineBreakMode = .byTruncatingTail; percent.alignment = .right
        addSubview(name); addSubview(percent)
        track.backgroundColor = NSColor.black.withAlphaComponent(0.13).cgColor
        track.cornerRadius = 2; track.masksToBounds = true
        fill.colors = [NSColor(srgbRed: 0.20, green: 0.70, blue: 0.95, alpha: 1).cgColor, NSColor(srgbRed: 0.60, green: 0.40, blue: 0.95, alpha: 1).cgColor, NSColor(srgbRed: 0.97, green: 0.42, blue: 0.68, alpha: 1).cgColor]
        fill.startPoint = CGPoint(x: 0, y: 0.5); fill.endPoint = CGPoint(x: 1, y: 0.5); fill.cornerRadius = 2
        track.addSublayer(fill)
        layer?.addSublayer(track)
    }

    required init?(coder: NSCoder) { fatalError() }

    /// Il messaggio del cervello: `fraction` = dove parte questa fase (assente = non si sa quanto manca), `until` = dove arriva, `eta` = in quanti secondi.
    func update(_ m: [String: Any], now: CFTimeInterval) {
        guard m["active"] as? Bool != false else { finish(now); return }
        if !running { shown = 0 }
        active = true; running = true; seen = now
        name.stringValue = (m["label"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? tr("Ci sto lavorando", "Working on it")
        if let f = (m["fraction"] as? NSNumber)?.doubleValue {
            unknown = false
            from = f; until = (m["until"] as? NSNumber)?.doubleValue ?? f; eta = max(1, (m["eta"] as? NSNumber)?.doubleValue ?? 10); since = now
        } else { unknown = true; percent.stringValue = "" }
    }

    /// Finito: la barra arriva in fondo e poi sparisce.
    func finish(_ now: CFTimeInterval) {
        guard running else { return }
        running = false; unknown = false; ended = now
        name.stringValue = tr("Fatto", "Done"); percent.stringValue = "100%"
    }

    func clear() { active = false; running = false; shown = 0 }

    func tick(_ now: CFTimeInterval, _ dt: CGFloat) {
        guard active else { return }
        if running, now - seen > 300 { finish(now) }                             // il cervello non si fa piu' sentire: la barra non resta appesa
        if !running, now - ended > 0.9 { clear(); return }
        let w = bounds.width
        var r = CGRect(x: 0, y: 0, width: 0, height: 4)
        if unknown, running {
            let t = CGFloat((now / 1.5).truncatingRemainder(dividingBy: 1))
            r.size.width = w * 0.34; r.origin.x = lerp(-0.36, 1.02, t * t * (3 - 2 * t)) * w
        } else {
            let goal = running ? from + (until - from) * (1 - exp(-CGFloat(now - since) / eta)) : 1       // si avvicina piano al fondo della fase, senza arrivarci prima del tempo
            shown += (max(shown, goal) - shown) * (1 - exp(-dt / (running ? 0.4 : 0.12)))
            r.size.width = w * shown
            if running { percent.stringValue = "\(Int((shown * 100).rounded()))%" }
        }
        CATransaction.begin(); CATransaction.setDisableActions(true)
        fill.frame = r
        CATransaction.commit()
    }

    override func layout() {
        super.layout()
        name.frame = NSRect(x: -2, y: 0, width: bounds.width - 50, height: 17)
        percent.frame = NSRect(x: bounds.width - 48, y: 0, width: 50, height: 17)
        track.frame = CGRect(x: 0, y: 22, width: bounds.width, height: 4)
    }
}

final class OverlayController: NSObject {
    /// Il rettangolino con quello che dici tu: spento di fabbrica (Impostazioni → Scritte sullo schermo).
    static let showsMeKey = "OverlayShowsMyWords"

    private let panel: NSPanel
    private let stage = TopView()
    private let orb = GlassPiece(clear: true, tint: NSColor(white: 0, alpha: 0.16))          // appena piu' scuro: i pallini bianchi si vedono anche su una pagina bianca
    private let mine = GlassPiece(clear: false, tint: NSColor(srgbRed: 0.35, green: 0.72, blue: 1, alpha: 0.32)), pill = GlassPiece(clear: false)
    private let web: WKWebView
    private let mutedBadge = NSView(), mutedIcon = NSImageView()                 // microfono spento: un distintivo arancione sul bordo del cerchio
    private static let badge: CGFloat = 24
    private let mineLabel = NSTextField(wrappingLabelWithString: "")
    private let caption = CaptionView(frame: .zero)
    private let bar = ProgressRow()

    private var link: AnyObject?                                                 // il battito delle animazioni: acceso solo mentre qualcosa si muove
    private var last: CFTimeInterval = 0
    private var hideWork: DispatchWorkItem?
    private(set) var visible = false
    private var top: CGFloat = 32                                                // il bordo da cui scende: sotto il notch, o sotto la barra dei menu
    private var hasNotch = true

    private var orbIn = Spring(0, response: 0.52, damping: 0.72), mineIn = Spring(0, response: 0.42, damping: 0.82), pillIn = Spring(0, response: 0.46, damping: 0.80)
    private var pillH = Spring(Metrics.minHeight, response: 0.36, damping: 0.9, epsilon: 0.2), pillW = Spring(Metrics.width, response: 0.36, damping: 0.9, epsilon: 0.2)
    private var mineH = Spring(34, response: 0.36, damping: 0.9, epsilon: 0.2), mineW = Spring(160, response: 0.36, damping: 0.9, epsilon: 0.2)
    private var captionH: CGFloat = 0, captionW: CGFloat = 0, innerW: CGFloat = 0
    private static let mineSide: CGFloat = 17, minePad: CGFloat = 8

    private var state = "idle", textOnly = false
    private var myWords = ""
    private var spoken: (id: Int, text: String, full: String)?                   // a voce: la frase che sta dicendo, e fin dove e' arrivata
    private var written: [String] = []                                           // in solo testo (o se le casse non dicono a che punto sono): le frasi, una dopo l'altra
    private var sizeStep = 0                                                     // la grandezza del testo: in una risposta puo' solo scendere (niente salti avanti e indietro)

    override init() {
        panel = GlassPanel(contentRect: NSRect(origin: .zero, size: Metrics.panel), styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: false)
        let cfg = WKWebViewConfiguration()
        if let ws = ProcessInfo.processInfo.environment["ARIA_WS"] {             // prove: un cervello finto su un'altra porta
            cfg.userContentController.addUserScript(WKUserScript(source: "window.ARIA_WS = '\(ws)';", injectionTime: .atDocumentStart, forMainFrameOnly: true))
        }
        web = WKWebView(frame: NSRect(x: 0, y: 0, width: Metrics.orb, height: Metrics.orb), configuration: cfg)
        super.init()
        panel.isFloatingPanel = true
        panel.level = .statusBar                                                 // sopra la barra dei menu: scende da li'
        panel.backgroundColor = .clear
        panel.isOpaque = false
        panel.hasShadow = false
        panel.hidesOnDeactivate = false
        panel.ignoresMouseEvents = true
        panel.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .ignoresCycle, .stationary]
        panel.appearance = NSAppearance(named: .aqua)                            // vetro chiaro e scritte nere, come nel disegno, anche col Mac in modalita' scura

        web.setValue(false, forKey: "drawsBackground")
        web.underPageBackgroundColor = .clear
        orb.content.addSubview(web)
        mutedIcon.image = NSImage(systemSymbolName: "mic.slash.fill", accessibilityDescription: tr("Microfono silenziato", "Microphone muted"))
        mutedIcon.symbolConfiguration = NSImage.SymbolConfiguration(pointSize: 11, weight: .bold)
        mutedIcon.contentTintColor = .white
        mutedIcon.frame = NSRect(x: 0, y: 0, width: Self.badge, height: Self.badge)
        mutedBadge.wantsLayer = true
        mutedBadge.layer?.backgroundColor = NSColor(srgbRed: 0.93, green: 0.45, blue: 0.10, alpha: 1).cgColor
        mutedBadge.layer?.cornerRadius = Self.badge / 2
        mutedBadge.isHidden = true
        mutedBadge.addSubview(mutedIcon)

        mineLabel.isSelectable = false
        mineLabel.font = .systemFont(ofSize: 13, weight: .medium)
        mineLabel.textColor = NSColor.black.withAlphaComponent(0.86)
        mineLabel.alignment = .center
        mineLabel.maximumNumberOfLines = 2
        mineLabel.cell?.truncatesLastVisibleLine = true
        mine.content.addSubview(mineLabel)
        pill.content.addSubview(caption)
        pill.content.addSubview(bar)

        let root = TopView(frame: NSRect(origin: .zero, size: Metrics.panel))
        stage.frame = root.bounds
        stage.autoresizingMask = [.width, .height]
        if #available(macOS 26.0, *), !GlassPiece.plain {
            let box = NSGlassEffectContainerView(frame: root.bounds)             // i vetri vicini si fondono: il rettangolo si stacca dal cerchio come una goccia
            box.spacing = 6
            box.autoresizingMask = [.width, .height]
            box.contentView = stage
            root.addSubview(box)
        } else { root.addSubview(stage) }
        for g in [pill, mine, orb] { stage.addSubview(g.view) }
        root.addSubview(mutedBadge)
        panel.contentView = root
        loadPage()
    }

    private func loadPage() {
        if let url = Bundle.main.url(forResource: "orb", withExtension: "html") {
            web.loadFileURL(url, allowingReadAccessTo: url.deletingLastPathComponent())
        } else {
            Paths.log(tr("orb.html non trovato nel bundle", "orb.html not found in the bundle"))
        }
    }

    // MARK: - quello che dice il cervello

    func handle(_ m: [String: Any]) {
        let type = m["type"] as? String
        if type == "level" { return }                                            // (i pallini lo ricevono da soli)
        let now = CACurrentMediaTime()
        if let v = m["speaks"] as? Bool { textOnly = !v }
        if let v = m["muted"] as? Bool { mutedBadge.isHidden = !v }
        if let s = m["state"] as? String { setState(s) }
        if type == "progress" { bar.update(m, now: now) }
        if type == "snapshot", let p = m["progress"] as? [String: Any] { bar.update(p, now: now) }
        if type == "transcript", let t = m["text"] as? String {
            if m["role"] as? String == "user" {
                myWords = t
                clearAnswer()
            } else if let id = (m["id"] as? NSNumber)?.intValue {
                written = []
                spoken = (id, t, m["full"] as? String ?? t)
            } else {
                spoken = nil
                written.append(t)
            }
        }
        refresh()
    }

    /// Il cervello si e' scollegato (si riavvia, o si e' chiuso): non resta niente a mezz'aria.
    func disconnected() {
        bar.finish(CACurrentMediaTime())
        state = "idle"
        hide(after: 0.6)
    }

    private func setState(_ s: String) {
        guard s != state else { return }
        let was = state
        state = s
        // A voce le scritte se ne vanno appena ti ascolta. In solo testo restano finche' non comincia la risposta dopo, o una conversazione nuova.
        if textOnly ? (was == "idle" || s == "speaking") : s == "listening" { clearAnswer() }
        if was == "idle" || (s == "listening" && !textOnly) { myWords = "" }
    }

    private func clearAnswer() { spoken = nil; written = []; sizeStep = 0 }

    // MARK: - cosa si legge

    /// Le grandezze, dalla piu' grande: si usa la prima con cui il testo sta in quelle righe (un «Ciao» riempie il rettangolo, una risposta lunga si legge comoda).
    private static let spokenSizes: [(size: CGFloat, lines: Int)] = [(22, 1), (17, 2), (14.5, 4), (13, 8)]
    private static let writtenSizes: [(size: CGFloat, lines: Int)] = [(17, 2), (14, 14)]         // l'ultima nel rettangolo largo: quanti caratteri ci stanno lo dice solotesto.ROOM

    private func refresh() {
        let now = CACurrentMediaTime()
        var text = "", lit = 0
        let reading = spoken == nil && textOnly, sizes = reading ? Self.writtenSizes : Self.spokenSizes
        var width = Metrics.width - 2 * Metrics.side
        if let s = spoken { (text, lit) = Self.passage(s.full, at: (s.text as NSString).length) }
        else if !written.isEmpty { text = written.joined(separator: " "); lit = (text as NSString).length }
        else if state == "error" { text = tr("Qualcosa non va", "Something is wrong"); lit = (text as NSString).length }

        if !text.isEmpty {
            let roomy = Metrics.wide - 2 * Metrics.side
            func fits(_ i: Int) -> Bool { CaptionView.lines(text, .init(size: sizes[i].size, left: false), width: reading && i == sizes.count - 1 ? roomy : width) <= sizes[i].lines }
            var i = min(sizeStep, sizes.count - 1)
            while i < sizes.count - 1, !fits(i) { i += 1 }
            while written.count > 1, !fits(i) { written.removeFirst(); text = written.joined(separator: " "); lit = (text as NSString).length }      // non ci sta piu': se ne vanno le frasi piu' vecchie
            sizeStep = i
            let long = reading && CaptionView.lines(text, .init(size: sizes[i].size, left: false), width: width) > 3           // da leggere con calma: piu' largo e allineato a sinistra
            let style = CaptionView.Style(size: sizes[i].size, left: long)
            if long || (reading && pillIn.target == 1 && pillW.target == Metrics.wide) { width = roomy }
            caption.show(text, lit: lit, style: style, now: now)
            captionW = CaptionView.balanced(text, style, width: width)
            captionH = CaptionView.height(text, style, width: captionW)
        }
        innerW = width
        let showText = !text.isEmpty
        if showText || bar.active {
            let body = (showText ? captionH : 0) + (bar.active ? ProgressRow.height + (showText ? ProgressRow.gap : 0) : 0)
            let h = max(showText ? Metrics.minHeight : 0, body + 2 * Metrics.pad)
            if pillIn.value < 0.02 { pillH.jump(h); pillW.jump(width + 2 * Metrics.side) } else { pillH.target = h; pillW.target = width + 2 * Metrics.side }
        }
        aim(&pillIn, showText || bar.active, 0.46, 0.80)

        let showMine = !myWords.isEmpty && UserDefaults.standard.bool(forKey: Self.showsMeKey)
        if showMine, mineLabel.stringValue != myWords {
            mineLabel.stringValue = myWords
            let fit = mineLabel.cell!.cellSize(forBounds: NSRect(x: 0, y: 0, width: Metrics.width - 2 * Self.mineSide, height: 36))
            let w = max(80, ceil(fit.width) + 2 * Self.mineSide), h = min(36, ceil(fit.height)) + 2 * Self.minePad
            if mineIn.value < 0.02 { mineW.jump(w); mineH.jump(h) } else { mineW.target = w; mineH.target = h }
        }
        aim(&mineIn, showMine, 0.42, 0.82)
        wake()
    }

    /// Entra con un piccolo rimbalzo, esce piu' svelto e senza.
    private func aim(_ s: inout Spring, _ on: Bool, _ response: CGFloat, _ damping: CGFloat) {
        s.target = on && visible ? 1 : 0
        s.response = s.target == 1 ? response : 0.30
        s.damping = s.target == 1 ? damping : 1
    }

    /// Di un testo molto lungo (un avviso, il buongiorno) il pezzo che sta dicendo adesso: si va a capo pagina alla fine di una frase.
    private static func passage(_ full: String, at n: Int, page: Int = 220) -> (String, Int) {
        let s = full as NSString
        guard s.length > page else { return (full, n) }
        var start = 0, end = 0, out = (full, n)
        s.enumerateSubstrings(in: NSRange(location: 0, length: s.length), options: .bySentences) { _, _, r, stop in
            if NSMaxRange(r) - start > page, end > start {
                if n <= end { stop.pointee = true; return }
                start = end
            }
            end = NSMaxRange(r)
        }
        let piece = s.substring(with: NSRange(location: start, length: max(0, end - start)))
        out = (piece.trimmingCharacters(in: .whitespacesAndNewlines), max(0, n - start))
        return out
    }

    // MARK: - dove sta e come si muove

    private func place() {
        let mouse = NSEvent.mouseLocation
        let screen = NSScreen.screens.first(where: { NSMouseInRect(mouse, $0.frame, false) }) ?? NSScreen.main ?? NSScreen.screens[0]
        let f = screen.frame
        hasNotch = screen.safeAreaInsets.top > 0 && screen.auxiliaryTopLeftArea != nil
        top = hasNotch ? screen.safeAreaInsets.top : max(0, f.maxY - screen.visibleFrame.maxY)
        let size = NSSize(width: Metrics.panel.width, height: min(Metrics.panel.height, f.height))
        panel.setFrame(NSRect(x: (f.midX - size.width / 2).rounded(), y: f.maxY - size.height, width: size.width, height: size.height), display: false)
    }

    func show() {
        hideWork?.cancel()
        if !visible {
            visible = true
            if orbIn.value < 0.02 { place() }
            panel.orderFrontRegardless()
        }
        aim(&orbIn, true, 0.52, 0.72)
        refresh()
    }

    /// Nasconde dopo `delay` secondi, a meno che nel frattempo non arrivi un nuovo `show()`.
    func hide(after delay: TimeInterval = 2.6) {
        hideWork?.cancel()
        let work = DispatchWorkItem { [weak self] in
            guard let self = self else { return }
            self.visible = false
            self.aim(&self.orbIn, false, 0.3, 1)
            self.clearAnswer(); self.myWords = ""; self.bar.clear()
            self.refresh()
        }
        hideWork = work
        DispatchQueue.main.asyncAfter(deadline: .now() + delay, execute: work)
    }

    private func wake() {
        guard link == nil, panel.isVisible else { return }
        last = CACurrentMediaTime()
        if #available(macOS 14.0, *) {
            let l = stage.displayLink(target: self, selector: #selector(tick))
            l.add(to: .main, forMode: .common)
            link = l
        } else {
            let t = Timer(timeInterval: 1.0 / 60, target: self, selector: #selector(tick), userInfo: nil, repeats: true)
            RunLoop.main.add(t, forMode: .common)
            link = t
        }
    }

    private func rest() {
        if #available(macOS 14.0, *) { (link as? CADisplayLink)?.invalidate() }
        (link as? Timer)?.invalidate()
        link = nil
    }

    @objc private func tick() {
        let now = CACurrentMediaTime(), dt = CGFloat(min(0.05, now - last))
        last = now
        if NSWorkspace.shared.accessibilityDisplayShouldReduceMotion {           // «Riduci movimento»: niente discese, solo dissolvenze
            for k in [\OverlayController.orbIn, \.mineIn, \.pillIn] { self[keyPath: k].damping = 1 }
        }
        orbIn.step(dt); mineIn.step(dt); pillIn.step(dt); pillH.step(dt); pillW.step(dt); mineH.step(dt); mineW.step(dt)
        let reading = caption.tick(now), busy = bar.active
        bar.tick(now, dt)
        if busy, !bar.active { refresh() }                                       // la barra ha finito: il rettangolo si stringe
        layout()
        let still = [orbIn, mineIn, pillIn, pillH, pillW, mineH, mineW].allSatisfy { $0.settled }
        if #available(macOS 14.0, *), let l = link as? CADisplayLink {           // con la sola barra che avanza bastano pochi passi al secondo
            l.preferredFrameRateRange = still && !reading ? CAFrameRateRange(minimum: 8, maximum: 24, preferred: 15) : .default
        }
        if still && !reading && !bar.active {
            rest()
            if !visible { panel.orderOut(nil) }
        }
    }

    private func layout() {
        let calm = NSWorkspace.shared.accessibilityDisplayShouldReduceMotion
        let cx = stage.bounds.midX
        // Il cerchio nasce dietro il notch (o dietro la barra dei menu) e scende crescendo.
        let p = orbIn.value, q = calm ? 1 : p
        let d = max(1, lerp(26, Metrics.orb, q)), y = lerp(top - 28, top + Metrics.orbGap, q)
        orb.view.isHidden = p < 0.01
        orb.view.alphaValue = calm ? p : smooth(0, hasNotch ? 0.12 : 0.5, p)
        orb.place(NSRect(x: cx - d / 2, y: y, width: d, height: d), radius: d / 2)
        web.frame = NSRect(x: (d - Metrics.orb) / 2, y: (d - Metrics.orb) / 2, width: Metrics.orb, height: Metrics.orb)
        web.alphaValue = smooth(0.35, 0.9, p)
        let edge = d / 2 * 0.707, b = Self.badge                                 // in basso a destra, a cavallo del bordo
        mutedBadge.frame = NSRect(x: cx + edge - b / 2, y: y + d / 2 + edge - b / 2, width: b, height: b)
        mutedBadge.alphaValue = web.alphaValue
        let under = y + d

        // Il rettangolino con le tue parole, poi quello di Aria: escono tutti e due da sotto il cerchio.
        let m = mineIn.value, mq = calm ? 1 : m
        let mw = lerp(Metrics.orb * 0.5, mineW.value, mq), mh = lerp(20, mineH.value, mq), my = lerp(under - 26, under + Metrics.mineGap, mq)
        mine.view.isHidden = m < 0.01
        mine.view.alphaValue = calm ? m : smooth(0, 0.35, m)
        mine.place(NSRect(x: cx - mw / 2, y: my, width: mw, height: mh), radius: min(17, mh / 2))
        mineLabel.frame = NSRect(x: (mw - mineW.target) / 2 + Self.mineSide, y: (mh - mineH.target) / 2 + Self.minePad, width: mineW.target - 2 * Self.mineSide, height: mineH.target - 2 * Self.minePad)
        mineLabel.alphaValue = smooth(0.5, 0.95, m)

        let s = pillIn.value, sq = calm ? 1 : s
        let restY = under + lerp(Metrics.gap, Metrics.mineGap + mineH.value + Metrics.afterMine, min(1, max(0, m)))
        let w = lerp(Metrics.orb * 0.5, pillW.value, sq), h = lerp(20, pillH.value, sq), py = lerp(under - 26, restY, sq)
        pill.view.isHidden = s < 0.01
        pill.view.alphaValue = calm ? s : smooth(0, 0.35, s)
        pill.place(NSRect(x: cx - w / 2, y: py, width: w, height: h), radius: min(Metrics.radius, h / 2))
        let hasText = !caption.text.isEmpty
        let block = (hasText ? captionH : 0) + (bar.active ? ProgressRow.height + (hasText ? ProgressRow.gap : 0) : 0), first = (h - block) / 2
        caption.isHidden = !hasText
        caption.frame = NSRect(x: (w - captionW) / 2, y: first, width: captionW, height: captionH)
        caption.alphaValue = smooth(0.5, 0.95, s)
        bar.isHidden = !bar.active
        bar.frame = NSRect(x: (w - innerW) / 2, y: first + block - ProgressRow.height, width: innerW, height: ProgressRow.height)
        bar.alphaValue = caption.alphaValue
        if s < 0.01, pillIn.target == 0, hasText { caption.clear() }             // sparito del tutto: la prossima risposta comincia pulita
    }
}
