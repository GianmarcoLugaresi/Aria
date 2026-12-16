import AppKit
import SwiftUI
import UniformTypeIdentifiers

// Sezioni extra delle Impostazioni: memoria, carattere, preferenze, comandi, Home Assistant, backup.
// Parlano con `python -m aria.models` come il resto (contratto: CONTRATTO.md del blocco 8).

// MARK: - dialogo con Python: variante con stdin e risposta JSON

extension ModelsCLI {
    /// Come `run`, ma scrive `input` (+ a capo) su stdin e lo chiude. Il testo non finisce mai negli argomenti.
    static func run(_ args: [String], stdin input: String) async -> (Int32, Data) {
        await withCheckedContinuation { cont in
            DispatchQueue.global().async {
                let p = makeProcess(args)
                let out = Pipe()
                let inp = Pipe()
                p.standardOutput = out
                p.standardError = FileHandle.nullDevice
                p.standardInput = inp
                do { try p.run() } catch { cont.resume(returning: (-1, Data())); return }
                inp.fileHandleForWriting.write(Data((input + "\n").utf8))
                try? inp.fileHandleForWriting.close()
                let data = out.fileHandleForReading.readDataToEndOfFile()
                p.waitUntilExit()
                cont.resume(returning: (p.terminationStatus, data))
            }
        }
    }

    /// Risposta gia' letta: `error` e' pieno se qualcosa non e' andato (messaggio di Python o testo di ripiego).
    struct Reply {
        var obj: [String: Any] = [:]
        var error: String?
        var ok: Bool { error == nil }
    }

    static func decode(_ code: Int32, _ data: Data) -> Reply {
        let fallback = tr("Non sono riuscita a leggere la risposta di Aria.", "Couldn't read Aria's reply.")
        guard let obj = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any] else { return Reply(error: fallback) }
        if obj["ok"] as? Bool == true { return Reply(obj: obj) }
        let msg = obj["error"] as? String
        return Reply(obj: obj, error: (msg?.isEmpty == false) ? msg : fallback)
    }

    /// Esegue `args` (+ `--data` se c'e' un oggetto) e decodifica l'unico JSON stampato. `secret` va su stdin.
    static func call(_ args: [String], data: [String: Any]? = nil, secret: String? = nil) async -> Reply {
        var a = args
        if let d = data, let j = try? JSONSerialization.data(withJSONObject: d), let s = String(data: j, encoding: .utf8) { a += ["--data", s] }
        let (code, out) = secret != nil ? await run(a, stdin: secret!) : await run(a)
        return decode(code, out)
    }
}

// MARK: - modello

struct ExtraRow: Identifiable, Equatable {
    let id: String          // chiave per cancellare/modificare
    let label: String
    let value: String
}

struct StepItem: Identifiable, Equatable {
    let id = UUID()
    var text: String
}

struct PhraseItem: Identifiable {
    let phrase: String
    let steps: [String]
    let problems: [String]
    let readOnly: Bool              // source == "config": viene da config.yaml
    var id: String { phrase }
}

struct PrefItem: Identifiable {
    let id: String
    let label: String
    let on: Bool
}

struct RestorePlan: Identifiable {
    let id = UUID()
    let path: String
    let created: String
    let version: String
    let files: [String]
}

struct ExtPhrase: Identifiable {
    let phrase: String
    let tool: String
    let arg: String?
    let fixed: [String: Any]
    let ask: Bool
    var id: String { phrase }
}

struct ExtItem: Identifiable {
    let name: String
    let command: String
    let args: [String]
    let envKeys: [String]
    let on: Bool
    let found: Bool
    let phrases: [ExtPhrase]
    var id: String { name }
}

struct ToolItem: Identifiable {
    let name: String
    let title: String
    let description: String
    let readOnly: Bool?
    let textArgs: [String]
    let required: [String]
    var id: String { name }
}

@MainActor
final class ExtraModel: ObservableObject {
    /// Riavvio del cervello (arriva da SettingsModel.onApplied).
    var restart: (() -> Void)?
    private var restartTask: Task<Void, Never>?

    /// Messaggi per sezione: chiave = nome sezione.
    @Published var errors: [String: String] = [:]
    @Published var notices: [String: String] = [:]
    @Published var busy = false

    func flash(_ sec: String, error: String? = nil, notice: String? = nil) {
        errors[sec] = error
        notices[sec] = notice
    }

    /// Il cervello legge queste cose all'avvio: un solo riavvio, ~2 s dopo l'ultima modifica.
    func scheduleRestart() {
        restartTask?.cancel()
        restartTask = Task { [weak self] in
            try? await Task.sleep(nanoseconds: 2_000_000_000)
            if Task.isCancelled { return }
            self?.restart?()
        }
    }

    // memoria
    @Published var memPrivate = false
    @Published var profile: [ExtraRow] = []
    @Published var facts: [ExtraRow] = []
    @Published var places: [ExtraRow] = []
    @Published var dates: [ExtraRow] = []
    @Published var opinions: [ExtraRow] = []
    @Published var saidCount = 0
    @Published var memLoaded = false

    private static func rows(_ any: Any?, id: (([String: Any]) -> String?), label: (([String: Any]) -> String), value: (([String: Any]) -> String)) -> [ExtraRow] {
        ((any as? [[String: Any]]) ?? []).compactMap { d in
            guard let i = id(d) else { return nil }
            return ExtraRow(id: i, label: label(d), value: value(d))
        }
    }

    private static func str(_ v: Any?) -> String? {
        if let s = v as? String { return s }
        if let n = v as? NSNumber { return n.stringValue }
        return nil
    }

    func loadMemory() async {
        let r = await ModelsCLI.call(["memory", "status"])
        if let e = r.error { flash("memory", error: e); return }
        let o = r.obj
        memPrivate = o["private"] as? Bool ?? false
        profile = Self.rows(o["profile"], id: { Self.str($0["key"]) }, label: { Self.str($0["label"]) ?? Self.str($0["key"]) ?? "" }, value: { Self.str($0["value"]) ?? "" })
        facts = Self.rows(o["facts"], id: { Self.str($0["id"]) }, label: { Self.str($0["kind"]) ?? "" }, value: { Self.str($0["text"]) ?? "" })
        places = Self.rows(o["places"], id: { Self.str($0["key"]) }, label: { Self.str($0["item"]) ?? "" }, value: { Self.str($0["place"]) ?? "" })
        dates = Self.rows(o["dates"], id: { Self.str($0["who"]) }, label: { Self.str($0["who"]) ?? "" }, value: { d in
            let day = Self.str(d["day"]) ?? "?", month = Self.str(d["month"]) ?? "?"
            let year = Self.str(d["year"]).map { "/" + $0 } ?? ""
            let kind = Self.str(d["kind"]).map { " · " + $0 } ?? ""
            return "\(day)/\(month)\(year)\(kind)"
        })
        opinions = Self.rows(o["opinions"], id: { Self.str($0["key"]) }, label: { d in
            [Self.str(d["a"]), Self.str(d["b"])].compactMap { $0 }.joined(separator: " / ")
        }, value: { Self.str($0["pick"]) ?? "" })
        saidCount = o["said_count"] as? Int ?? 0
        memLoaded = true
        flash("memory")
    }

    /// Un comando di memoria e poi ricarico (la memoria non vuole riavvio).
    func memoryDo(_ args: [String], data: [String: Any]? = nil, notice: String? = nil) async {
        let r = await ModelsCLI.call(["memory"] + args, data: data)
        if let e = r.error { flash("memory", error: e) } else { flash("memory", notice: notice) }
        await loadMemory()
        if let e = r.error { errors["memory"] = e }
    }

    // carattere
    static let characterKeys = ["ironica", "diretta", "curiosa"]
    @Published var character: [String: Double] = [:]
    @Published var characterLabels: [String: [String]] = [:]

    private func applyCharacter(_ o: [String: Any]) {
        if let c = o["character"] as? [String: Any] {
            for k in Self.characterKeys { character[k] = (c[k] as? NSNumber)?.doubleValue ?? 0 }
        }
        if let l = o["labels"] as? [String: [String]] { characterLabels = l }
    }

    func loadCharacter() async {
        let r = await ModelsCLI.call(["character", "status"])
        if let e = r.error { flash("character", error: e); return }
        applyCharacter(r.obj)
    }

    func saveCharacter(_ values: [String: Double]? = nil) async {
        let v = values ?? character
        var d: [String: Any] = [:]
        for k in Self.characterKeys { d[k] = v[k] ?? 0 }
        let r = await ModelsCLI.call(["character", "set"], data: d)
        if let e = r.error { flash("character", error: e); return }
        flash("character")
        applyCharacter(r.obj)
        scheduleRestart()
    }

    // preferenze di risposta
    @Published var prefs: [PrefItem] = []

    private func applyPrefs(_ o: [String: Any]) {
        prefs = ((o["prefs"] as? [[String: Any]]) ?? []).compactMap { d in
            guard let id = d["id"] as? String else { return nil }
            return PrefItem(id: id, label: d["label"] as? String ?? id, on: d["on"] as? Bool ?? false)
        }
    }

    func loadPrefs() async {
        let r = await ModelsCLI.call(["prefs", "status"])
        if let e = r.error { flash("prefs", error: e); return }
        applyPrefs(r.obj)
    }

    func setPref(_ id: String, _ on: Bool) async {
        let r = await ModelsCLI.call(["prefs", "set", id, on ? "on" : "off"])
        if let e = r.error { flash("prefs", error: e); await loadPrefs(); return }
        flash("prefs")
        applyPrefs(r.obj)
        scheduleRestart()
    }

    // comandi tuoi
    @Published var phrases: [PhraseItem] = []

    private func applyPhrases(_ o: [String: Any]) {
        phrases = ((o["phrases"] as? [[String: Any]]) ?? []).compactMap { d in
            guard let p = d["phrase"] as? String else { return nil }
            return PhraseItem(phrase: p, steps: d["steps"] as? [String] ?? [], problems: d["problems"] as? [String] ?? [], readOnly: d["source"] as? String == "config")
        }
    }

    func loadPhrases() async {
        let r = await ModelsCLI.call(["phrases", "status"])
        if let e = r.error { flash("phrases", error: e); return }
        applyPhrases(r.obj)
    }

    /// Salva (o sostituisce `old`). Ritorna nil se ok, altrimenti (messaggio, indice del passo).
    func savePhrase(phrase: String, steps: [String], old: String?) async -> (String, Int?)? {
        let d: [String: Any] = ["phrase": phrase, "steps": steps, "old": old as Any? ?? NSNull()]
        let r = await ModelsCLI.call(["phrases", "set"], data: d)
        if let e = r.error { return (e, r.obj["step"] as? Int) }
        flash("phrases")
        applyPhrases(r.obj)
        scheduleRestart()
        return nil
    }

    func removePhrase(_ phrase: String) async {
        let r = await ModelsCLI.call(["phrases", "remove"], data: ["phrase": phrase])
        if let e = r.error { flash("phrases", error: e); return }
        flash("phrases")
        applyPhrases(r.obj)
        scheduleRestart()
    }

    // Home Assistant
    @Published var haLoaded = false
    @Published var haSupported = false
    @Published var haURL = ""
    @Published var haToken = "none"
    @Published var haTesting = false

    func loadHA() async {
        let r = await ModelsCLI.call(["ha", "status"])
        if let e = r.error { flash("ha", error: e); return }
        haSupported = r.obj["supported"] as? Bool ?? false
        haURL = r.obj["url"] as? String ?? ""
        haToken = r.obj["token"] as? String ?? "none"
        haLoaded = true
    }

    func saveURL(_ url: String) async {
        let r = await ModelsCLI.call(["ha", "set-url"], data: ["url": url])
        if let e = r.error { flash("ha", error: e); return }
        haURL = r.obj["url"] as? String ?? url
        flash("ha", notice: tr("Indirizzo salvato.", "Address saved."))
        scheduleRestart()
    }

    /// Il token va solo su stdin: non finisce in argomenti, log o messaggi.
    func saveToken(_ token: String) async {
        let r = await ModelsCLI.call(["ha", "set-token"], secret: token)
        if let e = r.error { flash("ha", error: e); return }
        haToken = r.obj["token"] as? String ?? "file"
        flash("ha", notice: tr("Token salvato.", "Token saved."))
        scheduleRestart()
    }

    func clearToken() async {
        let r = await ModelsCLI.call(["ha", "clear-token"])
        if let e = r.error { flash("ha", error: e); return }
        haToken = "none"
        flash("ha", notice: tr("Token tolto.", "Token removed."))
        scheduleRestart()
    }

    func testHA() async {
        haTesting = true
        let r = await ModelsCLI.call(["ha", "test"])
        haTesting = false
        if let e = r.error { flash("ha", error: e) }
        else { flash("ha", notice: r.obj["message"] as? String ?? tr("Collegata.", "Connected.")) }
    }

    // backup
    @Published var restorePlan: RestorePlan?

    func exportBackup() async {
        let panel = NSSavePanel()
        panel.allowedContentTypes = [.zip]
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.dateFormat = "yyyy-MM-dd"
        panel.nameFieldStringValue = "Aria-backup-\(f.string(from: Date())).zip"
        panel.canCreateDirectories = true
        guard panel.runModal() == .OK, let url = panel.url else { return }
        busy = true
        let r = await ModelsCLI.call(["backup", "export"], data: ["path": url.path])
        busy = false
        if let e = r.error { flash("backup", error: e); return }
        let n = r.obj["files"] as? Int ?? 0
        flash("backup", notice: tr("Backup salvato (\(n) file): \(url.path)", "Backup saved (\(n) files): \(url.path)"))
    }

    func pickBackup() async {
        let panel = NSOpenPanel()
        panel.allowedContentTypes = [.zip]
        panel.allowsMultipleSelection = false
        panel.canChooseDirectories = false
        guard panel.runModal() == .OK, let url = panel.url else { return }
        busy = true
        let r = await ModelsCLI.call(["backup", "inspect"], data: ["path": url.path])
        busy = false
        if let e = r.error { flash("backup", error: e); return }
        flash("backup")
        restorePlan = RestorePlan(path: url.path, created: r.obj["created"] as? String ?? "?",
                                  version: r.obj["version"] as? String ?? "?", files: r.obj["files"] as? [String] ?? [])
    }

    func restoreBackup(_ plan: RestorePlan) async {
        busy = true
        let r = await ModelsCLI.call(["backup", "import"], data: ["path": plan.path])
        busy = false
        if let e = r.error { flash("backup", error: e); return }
        let safety = r.obj["safety_copy"] as? String ?? ""
        var note = tr("Ripristinato. Copia di sicurezza di prima: \(safety)", "Restored. Safety copy of what you had: \(safety)")
        let skipped = (r.obj["skipped"] as? [Any] ?? []).map { ($0 as? String) ?? String(describing: $0) }
        if !skipped.isEmpty { note += "\n" + tr("Non ripristinati: ", "Not restored: ") + skipped.joined(separator: ", ") }
        if (r.obj["extensions_disabled"] as? Int ?? 0) > 0 {
            note += "\n" + tr("Le estensioni sono state spente: riaccendile tu se ti servono.", "Extensions were switched off: turn them back on if you need them.")
        }
        flash("backup", notice: note)
        restartTask?.cancel()
        restart?()                                                       // dati nuovi: il cervello riparte subito
        await loadAll()
    }


    // estensioni (MCP)
    @Published var extPower = false
    @Published var extPrivate = false
    @Published var extensions: [ExtItem] = []
    @Published var extTools: [String: [ToolItem]] = [:]
    @Published var extToolsBusy: Set<String> = []
    @Published var extErrors: [String: String] = [:]          // per nome di estensione

    private func applyExt(_ o: [String: Any]) {
        extPower = o["power"] as? Bool ?? false
        extPrivate = o["private"] as? Bool ?? false
        extensions = ((o["extensions"] as? [[String: Any]]) ?? []).compactMap { d in
            guard let n = d["name"] as? String else { return nil }
            let ph = ((d["phrases"] as? [[String: Any]]) ?? []).compactMap { p -> ExtPhrase? in
                guard let t = p["phrase"] as? String, let tool = p["tool"] as? String else { return nil }
                return ExtPhrase(phrase: t, tool: tool, arg: p["arg"] as? String, fixed: p["fixed"] as? [String: Any] ?? [:], ask: p["ask"] as? Bool ?? true)
            }
            return ExtItem(name: n, command: d["command"] as? String ?? "", args: d["args"] as? [String] ?? [], envKeys: d["env_keys"] as? [String] ?? [],
                           on: d["on"] as? Bool ?? false, found: d["found"] as? Bool ?? false, phrases: ph)
        }
    }

    func loadExt() async {
        let r = await ModelsCLI.call(["ext", "status"])
        if let e = r.error { flash("ext", error: e); return }
        applyExt(r.obj)
    }

    /// Comando `ext` che risponde con lo stato. Ritorna il messaggio d'errore (nil se ok); riavvio debounced.
    @discardableResult
    private func extCmd(_ args: [String], data: [String: Any]? = nil, name: String?) async -> String? {
        let r = await ModelsCLI.call(["ext"] + args, data: data)
        if let e = r.error { if let n = name { extErrors[n] = e }; return e }
        if let n = name { extErrors[n] = nil }
        applyExt(r.obj)
        scheduleRestart()
        return nil
    }

    func extAdd(name: String, command: String, args: [String], env: [String: String]) async -> String? {
        await extCmd(["add"], data: ["name": name, "command": command, "args": args, "env": env], name: nil)
    }

    /// `env` nil = tieni quelle di prima.
    func extSet(name: String, command: String, args: [String], env: [String: String]?) async -> String? {
        var d: [String: Any] = ["command": command, "args": args]
        if let env = env { d["env"] = env }
        let e = await extCmd(["set", name], data: d, name: nil)
        if e == nil { extTools[name] = nil }
        return e
    }

    func extRemove(_ name: String) async {
        if await extCmd(["remove", name], name: name) == nil { extTools[name] = nil; extErrors[name] = nil }
    }

    func extPowerSet(_ name: String, _ on: Bool) async {
        await extCmd(["power", name, on ? "on" : "off"], name: name)
    }

    func extPhraseSet(name: String, phrase: String, tool: String, arg: String?, fixed: [String: Any], ask: Bool, old: String?) async -> String? {
        let d: [String: Any] = ["phrase": phrase, "tool": tool, "arg": arg as Any? ?? NSNull(), "fixed": fixed, "ask": ask, "old": old as Any? ?? NSNull()]
        return await extCmd(["phrase-set", name], data: d, name: name)
    }

    func extPhraseRemove(name: String, phrase: String) async {
        await extCmd(["phrase-remove", name], data: ["phrase": phrase], name: name)
    }

    /// Avvia il programma e ne legge gli strumenti (fino a ~40 s): niente riavvio.
    func readTools(_ name: String) async {
        extToolsBusy.insert(name)
        extErrors[name] = nil
        let r = await ModelsCLI.call(["ext", "tools", name])
        extToolsBusy.remove(name)
        if let e = r.error { extErrors[name] = e; return }
        extTools[name] = ((r.obj["tools"] as? [[String: Any]]) ?? []).compactMap { d in
            guard let n = d["name"] as? String else { return nil }
            return ToolItem(name: n, title: d["title"] as? String ?? "", description: d["description"] as? String ?? "",
                            readOnly: d["read_only"] as? Bool, textArgs: d["text_args"] as? [String] ?? [], required: d["required"] as? [String] ?? [])
        }
    }

    func loadAll() async {
        memLoaded = false
        await loadCharacter()
        await loadPrefs()
        await loadPhrases()
        await loadHA()
        await loadExt()
    }
}

// MARK: - viste

/// Il permesso «Accessibilità»: senza, macOS non lascia cliccare ne' scrivere ad Aria (e al programma che lo fa per lei, che eredita il permesso dell'app).
enum HandsAccess {
    static var granted: Bool { AXIsProcessTrusted() }

    /// Solo quando premi il pulsante. La voce di una versione vecchia puo' sembrare accesa e non valere piu': si toglie (solo quella di Aria) e macOS ne mette una nuova.
    static func ask() {
        DispatchQueue.global(qos: .userInitiated).async {
            if let bid = Bundle.main.bundleIdentifier {
                let p = Process()
                p.executableURL = URL(fileURLWithPath: "/usr/bin/tccutil")
                p.arguments = ["reset", "Accessibility", bid]
                p.standardOutput = FileHandle.nullDevice
                p.standardError = FileHandle.nullDevice
                if (try? p.run()) != nil { p.waitUntilExit() }
            }
            DispatchQueue.main.async {
                _ = AXIsProcessTrustedWithOptions([kAXTrustedCheckOptionPrompt.takeUnretainedValue() as String: true] as CFDictionary)
                NSWorkspace.shared.open(URL(string: "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility")!)
            }
        }
    }
}

/// Sotto «Cliccare e scrivere nelle app»: il permesso c'e' o no, e qualche frase da provare. Si aggiorna da sola appena lo accendi.
struct HandsPermission: View {
    @State private var ok = HandsAccess.granted
    private let tick = Timer.publish(every: 1.5, on: .main, in: .common).autoconnect()

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            if ok {
                Label(tr("Permesso «Accessibilità» attivo", "“Accessibility” permission is on"), systemImage: "checkmark.circle.fill").font(.caption).foregroundStyle(.green)
                Text(tr("Prova a dire: «clicca su Salva» · «scrivi ciao nel campo nome» · «apri Safari, cerca i voli per Roma e clicca sul primo risultato» · «mostra i numeri» e poi «clicca il sette».",
                        "Try saying: “click Save” · “type hello in the name field” · “open Safari, search for flights to Rome and click the first result” · “show the numbers” and then “click number seven”."))
                    .font(.caption).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            } else {
                Label(tr("Manca il permesso «Accessibilità»: senza, Aria non può né cliccare né scrivere.", "The “Accessibility” permission is missing: without it Aria can neither click nor type."), systemImage: "exclamationmark.triangle.fill")
                    .font(.caption).foregroundStyle(.orange).fixedSize(horizontal: false, vertical: true)
                Button { HandsAccess.ask() } label: { Label(tr("Dai il permesso…", "Give permission…"), systemImage: "hand.tap") }
                Text(tr("Si apre l'elenco di macOS: accendi Aria. Qui diventa verde da solo.", "macOS's list opens: switch Aria on. This turns green by itself.")).font(.caption).foregroundStyle(.secondary)
            }
        }
        .onReceive(tick) { _ in ok = HandsAccess.granted }
        .padding(.bottom, 2)
    }
}

struct PersonalSections: View {
    @ObservedObject var m: SettingsModel
    @StateObject private var x = ExtraModel()
    @State private var openMemory = false
    @State private var openCharacter = false
    @State private var openPrefs = false
    @State private var openPhrases = false
    @State private var openHA = false
    @State private var openBackup = false
    @State private var openExt = false
    @State private var confirmForget = false
    @State private var confirmSaid = false
    @State private var editing: PhraseEditor?
    @State private var haURLText = ""
    @State private var haTokenText = ""

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            group(tr("Cosa sa di me", "What Aria knows about me"), tr("Quello che Aria ha imparato su di te: correggilo o cancellalo.", "What Aria has learned about you: fix it or delete it."), $openMemory, "memory") { memorySection }
            group(tr("Carattere", "Personality"), tr("Quanto Aria è ironica, diretta, curiosa.", "How playful, direct and curious Aria is."), $openCharacter, "character") { characterSection }
            group(tr("Come vuoi le risposte", "How you want answers"), tr("Brevi o lunghe, con o senza il tuo nome, e così via.", "Short or long, with or without your name, and so on."), $openPrefs, "prefs") { prefsSection }
            group(tr("Comandi tuoi", "Your commands"), tr("Una frase tua che fa partire più comandi di fila.", "A phrase of yours that runs several commands in a row."), $openPhrases, "phrases") { phrasesSection }
            group("Home Assistant", tr("Collega Aria alla tua casa intelligente.", "Connect Aria to your smart home."), $openHA, "ha") { haSection }
            group(tr("Estensioni (MCP)", "Extensions (MCP)"), tr("Programmi tuoi che Aria può usare, con una frase che colleghi tu.", "Programs of your own that Aria can use, through a phrase you link."), $openExt, "ext") { ExtSection(x: x) }
            group("Backup", tr("Salva o ripristina memoria e impostazioni.", "Save or restore memory and settings."), $openBackup, "backup") { backupSection }
        }
        .onAppear {
            let model = m
            x.restart = { [weak model] in model?.onApplied?() }
            Task { await x.loadAll() }
        }
        .onChange(of: openMemory) { if $0 { Task { await x.loadMemory() } } }
        .onChange(of: x.haURL) { haURLText = $0 }
        .sheet(item: $editing) { e in
            PhraseSheet(x: x, draft: e, close: { editing = nil })
        }
        .confirmationDialog(tr("Dimenticare tutto?", "Forget everything?"), isPresented: $confirmForget) {
            Button(tr("Dimentica tutto", "Forget everything"), role: .destructive) {
                Task { await x.memoryDo(["forget-all"], data: ["confirm": true], notice: tr("Fatto: ho dimenticato tutto.", "Done: I forgot everything.")) }
            }
            Button(tr("Annulla", "Cancel"), role: .cancel) {}
        } message: {
            Text(tr("Cancello ricordi, posti, date, opinioni, frasi e quello che so di te. Non si può annullare.", "This deletes memories, places, dates, opinions, phrases and what I know about you. It can't be undone."))
        }
        .confirmationDialog(tr("Cancellare le frasi conservate?", "Clear the kept phrases?"), isPresented: $confirmSaid) {
            Button(tr("Cancella", "Clear"), role: .destructive) { Task { await x.memoryDo(["said-clear"]) } }
            Button(tr("Annulla", "Cancel"), role: .cancel) {}
        }
        .confirmationDialog(tr("Ripristinare questo backup?", "Restore this backup?"), isPresented: Binding(get: { x.restorePlan != nil }, set: { if !$0 { x.restorePlan = nil } }), presenting: x.restorePlan) { plan in
            Button(tr("Ripristina", "Restore"), role: .destructive) { Task { await x.restoreBackup(plan) } }
            Button(tr("Annulla", "Cancel"), role: .cancel) {}
        } message: { plan in
            Text(tr("Backup del \(plan.created) (Aria \(plan.version)). File: \(plan.files.joined(separator: ", ")). Memoria e impostazioni di adesso verranno sostituite; prima ne salvo una copia di sicurezza.",
                    "Backup from \(plan.created) (Aria \(plan.version)). Files: \(plan.files.joined(separator: ", ")). Your current memory and settings will be replaced; a safety copy is saved first."))
        }
    }

    private func group<C: View>(_ title: String, _ hint: String, _ open: Binding<Bool>, _ sec: String, @ViewBuilder _ content: () -> C) -> some View {
        let inner = content()
        return DisclosureGroup(isExpanded: open) {
            VStack(alignment: .leading, spacing: 10) {
                inner
                if let e = x.errors[sec] { Label(e, systemImage: "exclamationmark.triangle.fill").foregroundStyle(.orange).fixedSize(horizontal: false, vertical: true) }
                if let n = x.notices[sec] { Label(n, systemImage: "checkmark.circle.fill").foregroundStyle(.green).fixedSize(horizontal: false, vertical: true) }
            }
            .padding(.top, 8)
            .frame(maxWidth: .infinity, alignment: .leading)
        } label: {
            VStack(alignment: .leading, spacing: 1) {
                Text(title).font(.headline)
                Text(hint).font(.caption).foregroundStyle(.secondary)
            }
        }
    }

    // 1. memoria
    @ViewBuilder private var memorySection: some View {
        if x.memPrivate {
            Label(tr("La modalità privata è accesa: in questo momento Aria non salva nulla di nuovo.", "Private mode is on: right now Aria isn't saving anything new."), systemImage: "eye.slash").font(.callout).foregroundStyle(.secondary)
        }
        if !x.memLoaded {
            ProgressView().controlSize(.small)
        } else {
            if x.profile.isEmpty && x.facts.isEmpty && x.places.isEmpty && x.dates.isEmpty && x.opinions.isEmpty {
                Text(tr("Per ora non so nulla di te.", "For now I don't know anything about you.")).font(.callout).foregroundStyle(.secondary)
            }
            if !x.profile.isEmpty {
                subtitle(tr("Su di te", "About you"))
                ForEach(x.profile) { r in
                    EditableRow(label: r.label, value: r.value, onSave: { v in Task { await x.memoryDo(["profile-set", r.id], data: ["value": v]) } },
                                onDelete: { Task { await x.memoryDo(["profile-delete", r.id]) } })
                }
            }
            if !x.facts.isEmpty {
                subtitle(tr("Cose che ricordo", "Things I remember"))
                ForEach(x.facts) { r in
                    EditableRow(label: r.label, value: r.value, onSave: { v in Task { await x.memoryDo(["fact-edit", r.id], data: ["text": v]) } },
                                onDelete: { Task { await x.memoryDo(["fact-delete", r.id]) } })
                }
            }
            deleteList(tr("Posti", "Places"), x.places) { id in ["place-delete", id] }
            deleteList(tr("Date", "Dates"), x.dates) { id in ["date-delete", id] }
            deleteList(tr("Opinioni", "Opinions"), x.opinions) { id in ["opinion-delete", id] }
            HStack {
                Text(tr("Frasi tue conservate: \(x.saidCount)", "Phrases of yours kept: \(x.saidCount)")).font(.callout)
                Spacer()
                Button(tr("Cancella", "Clear")) { confirmSaid = true }.disabled(x.saidCount == 0)
            }
            Button(tr("Dimentica tutto", "Forget everything"), role: .destructive) { confirmForget = true }
        }
    }

    private func subtitle(_ t: String) -> some View { Text(t).font(.subheadline.weight(.semibold)).padding(.top, 4) }

    @ViewBuilder private func deleteList(_ title: String, _ rows: [ExtraRow], _ cmd: @escaping (String) -> [String]) -> some View {
        if !rows.isEmpty {
            subtitle(title)
            ForEach(rows) { r in
                HStack {
                    Text(r.label).font(.callout)
                    if !r.value.isEmpty { Text(r.value).font(.callout).foregroundStyle(.secondary) }
                    Spacer()
                    Button { Task { await x.memoryDo(cmd(r.id)) } } label: { Image(systemName: "trash") }.buttonStyle(.borderless).help(tr("Cancella", "Delete"))
                }
            }
        }
    }

    // 2. carattere
    @ViewBuilder private var characterSection: some View {
        ForEach(ExtraModel.characterKeys, id: \.self) { k in
            let labels = x.characterLabels[k] ?? ["−", "+"]
            HStack {
                Text(labels.first ?? "").font(.caption).frame(width: 110, alignment: .trailing)
                Slider(value: Binding(get: { x.character[k] ?? 0 }, set: { x.character[k] = $0 }), in: -1...1, step: 0.25) { editing in
                    if !editing { Task { await x.saveCharacter() } }       // salvo al rilascio, non a ogni passo
                }
                Text(labels.last ?? "").font(.caption).frame(width: 110, alignment: .leading)
            }
        }
        Button(tr("Come sempre", "As usual")) {
            for k in ExtraModel.characterKeys { x.character[k] = 0 }
            Task { await x.saveCharacter() }
        }
    }

    // 3. preferenze
    @ViewBuilder private var prefsSection: some View {
        ForEach(x.prefs) { p in
            Toggle(p.label, isOn: Binding(get: { p.on }, set: { v in Task { await x.setPref(p.id, v) } }))
        }
    }

    // 4. comandi tuoi
    @ViewBuilder private var phrasesSection: some View {
        if x.phrases.isEmpty { Text(tr("Nessun comando tuo, per ora.", "No commands of yours yet.")).font(.callout).foregroundStyle(.secondary) }
        ForEach(x.phrases) { p in
            VStack(alignment: .leading, spacing: 2) {
                HStack {
                    Text("«\(p.phrase)»").font(.callout.weight(.semibold))
                    Spacer()
                    if p.readOnly {
                        Text(tr("da config.yaml", "from config.yaml")).font(.caption).foregroundStyle(.secondary)
                    } else {
                        Button(tr("Modifica", "Edit")) { editing = PhraseEditor(old: p.phrase, phrase: p.phrase, steps: p.steps.map { StepItem(text: $0) }) }.buttonStyle(.borderless)
                        Button { Task { await x.removePhrase(p.phrase) } } label: { Image(systemName: "trash") }.buttonStyle(.borderless).help(tr("Cancella", "Delete"))
                    }
                }
                Text(p.steps.joined(separator: "  →  ")).font(.caption).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
                ForEach(p.problems, id: \.self) { Text($0).font(.caption).foregroundStyle(.orange).fixedSize(horizontal: false, vertical: true) }
            }
        }
        Button(tr("Aggiungi…", "Add…")) { editing = PhraseEditor(old: nil, phrase: "", steps: [StepItem(text: "")]) }
    }

    // 5. Home Assistant
    @ViewBuilder private var haSection: some View {
        if !x.haLoaded {
            ProgressView().controlSize(.small)
        } else if !x.haSupported {
            Text(tr("Home Assistant non è disponibile su questo Mac.", "Home Assistant isn't available on this Mac.")).font(.callout).foregroundStyle(.secondary)
        } else {
            HStack {
                TextField("http://homeassistant.local:8123", text: $haURLText).textFieldStyle(.roundedBorder)
                Button(tr("Salva", "Save")) { Task { await x.saveURL(haURLText) } }
            }
            HStack {
                SecureField(tr("Token di accesso", "Access token"), text: $haTokenText).textFieldStyle(.roundedBorder)
                Button(tr("Salva token", "Save token")) {
                    let t = haTokenText
                    haTokenText = ""                                         // via subito dal campo
                    Task { await x.saveToken(t) }
                }.disabled(haTokenText.trimmingCharacters(in: .whitespaces).isEmpty)
                Button(tr("Togli token", "Remove token")) { Task { await x.clearToken() } }.disabled(x.haToken == "none")
            }
            Text(tokenWhere).font(.caption).foregroundStyle(.secondary)
            HStack {
                Button(tr("Prova collegamento", "Test connection")) { Task { await x.testHA() } }.disabled(x.haTesting)
                if x.haTesting { ProgressView().controlSize(.small) }
            }
        }
    }

    private var tokenWhere: String {
        switch x.haToken {
        case "keychain": return tr("Il token è nel Portachiavi di macOS.", "The token is kept in the macOS Keychain.")
        case "file": return tr("Il token è in un file protetto nella cartella di Aria.", "The token is kept in a protected file in Aria's folder.")
        default: return tr("Nessun token salvato.", "No token saved.")
        }
    }

    // 6. backup
    @ViewBuilder private var backupSection: some View {
        HStack {
            Button(tr("Esporta…", "Export…")) { Task { await x.exportBackup() } }
            Button(tr("Ripristina…", "Restore…")) { Task { await x.pickBackup() } }
            if x.busy { ProgressView().controlSize(.small) }
        }
        .disabled(x.busy)
    }
}

// MARK: - pezzi

/// Riga con valore modificabile (invio o fine modifica per salvare) e cestino.
private struct EditableRow: View {
    let label: String
    let value: String
    let onSave: (String) -> Void
    let onDelete: () -> Void
    @State private var text = ""

    var body: some View {
        HStack {
            if !label.isEmpty { Text(label).font(.callout).foregroundStyle(.secondary).frame(width: 90, alignment: .leading) }
            TextField("", text: $text, onCommit: commit).textFieldStyle(.roundedBorder)
            Button { onDelete() } label: { Image(systemName: "trash") }.buttonStyle(.borderless).help(tr("Cancella", "Delete"))
        }
        .onAppear { text = value }
        .onChange(of: value) { text = $0 }
    }

    private func commit() {
        let t = text.trimmingCharacters(in: .whitespacesAndNewlines)
        if t != value { onSave(t) }
    }
}

struct PhraseEditor: Identifiable {
    let id = UUID()
    let old: String?
    var phrase: String
    var steps: [StepItem]
}

struct PhraseSheet: View {
    @ObservedObject var x: ExtraModel
    @State var draft: PhraseEditor
    let close: () -> Void
    @State private var error: String?
    @State private var errorStep: Int?
    @State private var saving = false

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text(draft.old == nil ? tr("Nuovo comando", "New command") : tr("Modifica comando", "Edit command")).font(.headline)
            TextField(tr("Cosa dici (es. serata film)", "What you say (e.g. movie night)"), text: $draft.phrase).textFieldStyle(.roundedBorder)
            Text(tr("Cosa fa, un passo per riga:", "What it does, one step per line:")).font(.caption).foregroundStyle(.secondary)
            ForEach(Array(draft.steps.enumerated()), id: \.element.id) { i, s in
                VStack(alignment: .leading, spacing: 2) {
                    HStack {
                        TextField(tr("Passo \(i + 1)", "Step \(i + 1)"), text: Binding(get: { draft.steps.first { $0.id == s.id }?.text ?? "" },
                                                                                        set: { v in if let j = draft.steps.firstIndex(where: { $0.id == s.id }) { draft.steps[j].text = v } }))
                            .textFieldStyle(.roundedBorder)
                        Button { draft.steps.removeAll { $0.id == s.id } } label: { Image(systemName: "minus.circle") }
                            .buttonStyle(.borderless).disabled(draft.steps.count <= 1)
                    }
                    if errorStep == i, let e = error { Text(e).font(.caption).foregroundStyle(.orange) }
                }
            }
            Button(tr("Aggiungi passo", "Add step")) { draft.steps.append(StepItem(text: "")) }.buttonStyle(.borderless)
            if let e = error, errorStep == nil || errorStep! >= draft.steps.count {
                Label(e, systemImage: "exclamationmark.triangle.fill").foregroundStyle(.orange).fixedSize(horizontal: false, vertical: true)
            }
            HStack {
                Spacer()
                Button(tr("Annulla", "Cancel"), role: .cancel) { close() }
                Button(tr("Salva", "Save")) { save() }.keyboardShortcut(.defaultAction).disabled(saving)
            }
        }
        .padding(20)
        .frame(width: 460)
    }

    private func save() {
        saving = true
        let steps = draft.steps.map { $0.text.trimmingCharacters(in: .whitespaces) }
        Task {
            let res = await x.savePhrase(phrase: draft.phrase.trimmingCharacters(in: .whitespaces), steps: steps, old: draft.old)
            saving = false
            if let (e, step) = res { error = e; errorStep = step } else { close() }
        }
    }
}


// MARK: - estensioni (MCP)

struct ExtEditor: Identifiable {
    let id = UUID()
    let existing: ExtItem?           // nil = nuova
}

struct PhraseLink: Identifiable {
    let id = UUID()
    let ext: String
    let tool: ToolItem
    let old: ExtPhrase?
}

struct ExtSection: View {
    @ObservedObject var x: ExtraModel
    @State private var editor: ExtEditor?
    @State private var link: PhraseLink?
    @State private var removing: String?

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text(tr("Programmi che installi tu e che Aria usa con il protocollo standard MCP. Partono solo con una frase che colleghi qui, e di regola Aria chiede «sì» prima di usarli. Quello che chiedi passa a quel programma: se lui va su internet, esce dal Mac. In modalità privata non li usa.",
                    "Programs you install yourself and that Aria uses through the standard MCP protocol. They only run from a phrase you link here, and as a rule Aria asks for a “yes” before using them. What you ask is passed to that program: if it goes on the internet, it leaves your Mac. In private mode she doesn't use them."))
                .font(.caption).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            if !x.extPower {
                Label(tr("Per usarle accendi «Estensioni (MCP)» nella lista di cosa può fare Aria sul tuo Mac.", "To use them, turn on “Extensions (MCP)” in the list of what Aria can do on your Mac."), systemImage: "info.circle")
                    .font(.callout).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            }
            if x.extPrivate {
                Label(tr("La modalità privata è accesa: ora Aria non usa le estensioni.", "Private mode is on: right now Aria isn't using extensions."), systemImage: "eye.slash")
                    .font(.callout).foregroundStyle(.secondary)
            }
            if x.extensions.isEmpty { Text(tr("Nessuna estensione, per ora.", "No extensions yet.")).font(.callout).foregroundStyle(.secondary) }
            ForEach(x.extensions) { e in row(e); Divider() }
            Button(tr("Aggiungi estensione…", "Add extension…")) { editor = ExtEditor(existing: nil) }
        }
        .sheet(item: $editor) { ed in ExtSheet(x: x, existing: ed.existing, close: { editor = nil }) }
        .sheet(item: $link) { l in ToolPhraseSheet(x: x, link: l, close: { link = nil }) }
        .confirmationDialog(tr("Rimuovere «\(removing ?? "")»?", "Remove “\(removing ?? "")”?"), isPresented: Binding(get: { removing != nil }, set: { if !$0 { removing = nil } }), presenting: removing) { n in
            Button(tr("Rimuovi", "Remove"), role: .destructive) { Task { await x.extRemove(n) } }
            Button(tr("Annulla", "Cancel"), role: .cancel) {}
        } message: { _ in
            Text(tr("Si toglie da Aria insieme alle sue frasi. Il programma sul Mac resta dov'è.", "It is removed from Aria together with its phrases. The program stays on your Mac."))
        }
    }

    private func row(_ e: ExtItem) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack {
                Toggle(isOn: Binding(get: { e.on }, set: { v in Task { await x.extPowerSet(e.name, v) } })) {
                    Text(e.name).font(.callout.weight(.semibold))
                }
                .disabled(!e.found)
                if !e.found { Text(tr("Programma non trovato", "Program not found")).font(.caption).foregroundStyle(.orange) }
                Spacer()
                Button(tr("Modifica", "Edit")) { editor = ExtEditor(existing: e) }.buttonStyle(.borderless)
                Button(tr("Rimuovi", "Remove"), role: .destructive) { removing = e.name }.buttonStyle(.borderless)
            }
            Text(([e.command] + e.args).joined(separator: " ")).font(.system(.caption, design: .monospaced)).foregroundStyle(.secondary)
                .lineLimit(1).truncationMode(.middle)
            if !e.envKeys.isEmpty {
                Text(tr("Variabili: ", "Variables: ") + e.envKeys.joined(separator: ", ")).font(.caption).foregroundStyle(.secondary)
            }
            ForEach(e.phrases) { p in
                HStack {
                    Text("«\(p.phrase)» → \(p.tool)").font(.callout)
                    if !p.ask { badge(tr("senza chiedere", "no confirmation"), .orange) }
                    Spacer()
                    Button(tr("Modifica", "Edit")) { link = PhraseLink(ext: e.name, tool: toolFor(e, p), old: p) }.buttonStyle(.borderless)
                    Button { Task { await x.extPhraseRemove(name: e.name, phrase: p.phrase) } } label: { Image(systemName: "trash") }
                        .buttonStyle(.borderless).help(tr("Cancella", "Delete"))
                }
                .padding(.leading, 12)
            }
            HStack {
                Button(tr("Leggi gli strumenti", "Read the tools")) { Task { await x.readTools(e.name) } }.disabled(!e.found || x.extToolsBusy.contains(e.name))
                if x.extToolsBusy.contains(e.name) {
                    ProgressView().controlSize(.small)
                    Text(tr("Avvio il programma… può volerci un po'.", "Starting the program… it may take a while.")).font(.caption).foregroundStyle(.secondary)
                }
            }
            if let e = x.extErrors[e.name] { Label(e, systemImage: "exclamationmark.triangle.fill").foregroundStyle(.orange).fixedSize(horizontal: false, vertical: true) }
            if let tools = x.extTools[e.name] {
                if tools.isEmpty { Text(tr("Il programma non offre strumenti.", "The program offers no tools.")).font(.caption).foregroundStyle(.secondary) }
                ForEach(tools) { t in
                    VStack(alignment: .leading, spacing: 1) {
                        HStack {
                            Text(t.title.isEmpty ? t.name : t.title).font(.callout.weight(.medium))
                            if !t.title.isEmpty { Text(t.name).font(.system(.caption, design: .monospaced)).foregroundStyle(.secondary) }
                            if t.readOnly == true { badge(tr("solo lettura", "read only"), .green) }
                            Spacer()
                            Button(tr("Collega una frase…", "Link a phrase…")) { link = PhraseLink(ext: e.name, tool: t, old: nil) }.buttonStyle(.borderless)
                        }
                        if !t.description.isEmpty { Text(t.description).font(.caption).foregroundStyle(.secondary).lineLimit(3).fixedSize(horizontal: false, vertical: true) }
                    }
                    .padding(.leading, 12)
                }
            }
        }
    }

    /// Per modificare una frase uso lo strumento letto, se c'e'; altrimenti ne ricostruisco uno minimo dalla frase.
    private func toolFor(_ e: ExtItem, _ p: ExtPhrase) -> ToolItem {
        x.extTools[e.name]?.first { $0.name == p.tool }
            ?? ToolItem(name: p.tool, title: "", description: "", readOnly: nil, textArgs: p.arg.map { [$0] } ?? [], required: [])
    }

    private func badge(_ t: String, _ c: Color) -> some View {
        Text(t).font(.caption2).padding(.horizontal, 5).padding(.vertical, 1).ariaBadge(c).foregroundStyle(c)
    }
}

/// Aggiungi o modifica un'estensione.
struct ExtSheet: View {
    @ObservedObject var x: ExtraModel
    let existing: ExtItem?
    let close: () -> Void
    @State private var name = ""
    @State private var command = ""
    @State private var argsText = ""
    @State private var envText = ""
    @State private var error: String?
    @State private var saving = false

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text(existing == nil ? tr("Aggiungi estensione", "Add extension") : tr("Modifica estensione", "Edit extension")).font(.headline)
            TextField(tr("Nome", "Name"), text: $name).textFieldStyle(.roundedBorder).disabled(existing != nil)
            HStack {
                TextField(tr("Programma (percorso)", "Program (path)"), text: $command).textFieldStyle(.roundedBorder)
                Button(tr("Scegli…", "Choose…")) { choose() }
            }
            Text(tr("Argomenti: uno per riga (le righe vuote si ignorano)", "Arguments: one per line (empty lines are ignored)")).font(.caption).foregroundStyle(.secondary)
            editor($argsText)
            if let e = existing, !e.envKeys.isEmpty {
                Text(tr("Variabili d'ambiente di ora: ", "Current environment variables: ") + e.envKeys.joined(separator: ", ") + tr(" (i valori non si mostrano). Lascia vuoto qui sotto per tenerle; se scrivi, sostituisci tutte quelle di prima.", " (values are never shown). Leave empty below to keep them; if you type, you replace all the previous ones."))
                    .font(.caption).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            } else {
                Text(tr("Variabili d'ambiente (facoltative): NOME=valore, una per riga", "Environment variables (optional): NAME=value, one per line")).font(.caption).foregroundStyle(.secondary)
            }
            editor($envText)
            if let e = error { Label(e, systemImage: "exclamationmark.triangle.fill").foregroundStyle(.orange).fixedSize(horizontal: false, vertical: true) }
            if existing != nil {
                Text(tr("Dopo la modifica l'estensione si spegne: riaccendila tu.", "After the change the extension is switched off: turn it back on yourself.")).font(.caption).foregroundStyle(.secondary)
            }
            HStack {
                Spacer()
                Button(tr("Annulla", "Cancel"), role: .cancel) { close() }
                Button(tr("Salva", "Save")) { save() }.keyboardShortcut(.defaultAction).disabled(saving)
            }
        }
        .padding(20)
        .frame(width: 480)
        .onAppear {
            if let e = existing { name = e.name; command = e.command; argsText = e.args.joined(separator: "\n") }
        }
    }

    private func editor(_ t: Binding<String>) -> some View {
        TextEditor(text: t).font(.system(.callout, design: .monospaced)).frame(height: 60)
            .overlay(RoundedRectangle(cornerRadius: 4).stroke(Color.secondary.opacity(0.4)))
    }

    private func choose() {
        let panel = NSOpenPanel()
        panel.canChooseFiles = true
        panel.canChooseDirectories = false
        panel.allowsMultipleSelection = false
        if panel.runModal() == .OK, let u = panel.url { command = u.path }
    }

    /// NOME=valore per riga; nil + errore se una riga non va.
    private func parseEnv() -> [String: String]? {
        var env: [String: String] = [:]
        for line in envText.split(separator: "\n", omittingEmptySubsequences: true) {
            let l = line.trimmingCharacters(in: .whitespaces)
            if l.isEmpty { continue }
            guard let eq = l.firstIndex(of: "="), eq != l.startIndex else {
                error = tr("Variabile non valida: «\(l)». Scrivi NOME=valore.", "Invalid variable: “\(l)”. Write NAME=value.")
                return nil
            }
            env[String(l[l.startIndex..<eq]).trimmingCharacters(in: .whitespaces)] = String(l[l.index(after: eq)...])
        }
        return env
    }

    private func save() {
        error = nil
        guard let env = parseEnv() else { return }
        let args = argsText.split(separator: "\n").map { $0.trimmingCharacters(in: .whitespaces) }.filter { !$0.isEmpty }
        let n = name.trimmingCharacters(in: .whitespaces), c = command.trimmingCharacters(in: .whitespaces)
        saving = true
        Task {
            let e: String?
            if existing == nil { e = await x.extAdd(name: n, command: c, args: args, env: env) }
            else { e = await x.extSet(name: n, command: c, args: args, env: envText.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty ? nil : env) }
            saving = false
            if let e = e { error = e } else { close() }
        }
    }
}

/// Collega una frase a uno strumento.
struct ToolPhraseSheet: View {
    @ObservedObject var x: ExtraModel
    let link: PhraseLink
    let close: () -> Void
    @State private var phrase = ""
    @State private var arg = ""                 // "" = nessuno
    @State private var ask = true
    @State private var error: String?
    @State private var saving = false

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text(tr("Collega una frase a «\(link.tool.name)»", "Link a phrase to “\(link.tool.name)”")).font(.headline)
            if !link.tool.description.isEmpty { Text(link.tool.description).font(.caption).foregroundStyle(.secondary).lineLimit(4).fixedSize(horizontal: false, vertical: true) }
            TextField(tr("Cosa dici (es. cerca nelle note)", "What you say (e.g. search my notes)"), text: $phrase).textFieldStyle(.roundedBorder)
            Picker(tr("Il resto della frase va a", "The rest of the sentence goes to"), selection: $arg) {
                Text(tr("Nessuno", "None")).tag("")
                ForEach(link.tool.textArgs, id: \.self) { Text($0).tag($0) }
            }
            Toggle(tr("Chiedimi sempre «sì» prima", "Always ask me “yes” first"), isOn: $ask)
            if !ask {
                Label(tr("Partirà senza chiedere: fallo solo per strumenti che leggono e basta.", "It will run without asking: only do this for tools that just read."), systemImage: "exclamationmark.triangle.fill")
                    .foregroundStyle(.orange).fixedSize(horizontal: false, vertical: true)
            }
            if let e = error { Label(e, systemImage: "exclamationmark.triangle.fill").foregroundStyle(.orange).fixedSize(horizontal: false, vertical: true) }
            HStack {
                Spacer()
                Button(tr("Annulla", "Cancel"), role: .cancel) { close() }
                Button(tr("Salva", "Save")) { save() }.keyboardShortcut(.defaultAction).disabled(saving)
            }
        }
        .padding(20)
        .frame(width: 460)
        .onAppear {
            if let o = link.old { phrase = o.phrase; arg = o.arg ?? ""; ask = o.ask }
            else { arg = link.tool.required.first { link.tool.textArgs.contains($0) } ?? "" }      // il primo testo obbligatorio
        }
    }

    private func save() {
        saving = true
        Task {
            let e = await x.extPhraseSet(name: link.ext, phrase: phrase.trimmingCharacters(in: .whitespaces), tool: link.tool.name,
                                         arg: arg.isEmpty ? nil : arg, fixed: link.old?.fixed ?? [:], ask: ask, old: link.old?.phrase)
            saving = false
            if let e = e { error = e } else { close() }
        }
    }
}
