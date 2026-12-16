// Riconoscimento vocale integrato nel Mac (Apple SpeechTranscriber, macOS 26+), come programma di supporto di Aria.
// Uso:  aria-apple-stt [--locale it-IT|en-US|...] [--confidence]      (senza argomento: it-IT, senza sicurezza)
// Protocollo (una riga per richiesta, su stdin/stdout):   «percorso.wav\n»  ->  «R\t<testo>\t<sicurezza>\n»      (all'avvio scrive «READY\n»)
// <sicurezza> (solo con --confidence, che passa l'Aria nuova): le parole con quanto Apple e' sicuro di ciascuna (0-1), come «parola=0.93|altra=0.41»
// (CONV-08: chiede solo la parola che non ha capito). Senza --confidence scrive solo «R\t<testo>», come prima: un'Aria vecchia non si confonde.
// VOCE-06 (ascolto in diretta), solo con --stream (all'avvio scrive «READY\tstream»: un programma vecchio scrive solo «READY» e Aria resta al file intero):
//   «S» apre una frase dal vivo, «A\t<base64 di PCM int16 16 kHz mono>» aggiunge un pezzo, «E» la chiude -> «R\t<testo>\t<sicurezza>» come sopra;
//   «X» la butta -> «C». Il riconoscimento lavora mentre parli: alla fine resta da finire solo l'ultimo pezzo. Niente testo parziale in uscita.
// Gira tutto sul Mac: il modello della lingua e' di sistema (non pesa sulla RAM di Aria). Compilazione: vedi app/install.sh
import AVFoundation
import Foundation
import Speech

/// La lingua richiesta con `--locale` (di fabbrica italiano).
let wantedLocale: String = {
    let a = CommandLine.arguments
    if let i = a.firstIndex(of: "--locale"), i + 1 < a.count { return a[i + 1] }
    return "it-IT"
}()

/// Con `--confidence` aggiunge la sicurezza parola per parola (vedi sopra).
let wantConfidence = CommandLine.arguments.contains("--confidence")

func isWanted(_ l: Locale) -> Bool {
    let id = wantedLocale.replacingOccurrences(of: "_", with: "-").lowercased()
    return l.identifier(.bcp47).lowercased() == id || l.identifier.replacingOccurrences(of: "_", with: "-").lowercased() == id
}

/// Il testo riconosciuto e, con --confidence, la sicurezza parola per parola (vedi sopra).
func collect(_ t: SpeechTranscriber) async throws -> (String, String) {
    var s = ""
    var conf: [String] = []
    for try await r in t.results {
        if !r.isFinal { continue }                          // (dal vivo arrivano anche risultati provvisori: non servono, conta solo il testo definitivo)
        s += String(r.text.characters)
        for run in r.text.runs {
            guard let c = run.transcriptionConfidence else { continue }
            for w in String(r.text[run.range].characters).split(whereSeparator: { $0.isWhitespace }) {
                let clean = w.replacingOccurrences(of: "|", with: " ").replacingOccurrences(of: "=", with: " ")
                conf.append(clean + "=" + String(format: "%.2f", c))
            }
        }
    }
    return (s, conf.joined(separator: "|"))
}

func transcribe(_ path: String, locale: Locale) async throws -> (String, String) {
    let file = try AVAudioFile(forReading: URL(fileURLWithPath: path))
    var preset = SpeechTranscriber.Preset.transcription
    if wantConfidence { preset.attributeOptions.insert(.transcriptionConfidence) }       // quanto e' sicuro di ogni pezzo di testo
    let t = SpeechTranscriber(locale: locale, preset: preset)
    let analyzer = SpeechAnalyzer(modules: [t])
    let collector = Task { () -> (String, String) in try await collect(t) }
    if let last = try await analyzer.analyzeSequence(from: file) { try await analyzer.finalizeAndFinish(through: last) } else { await analyzer.cancelAndFinishNow() }
    return try await collector.value
}


/// Con `--stream` accetta anche le frasi dal vivo (vedi il protocollo in cima).
let wantStream = CommandLine.arguments.contains("--stream")

/// Una frase dal vivo: i pezzi di audio entrano nell'analizzatore mentre parli; «E» chiude e aspetta solo la coda.
final class LiveSession {
    let analyzer: SpeechAnalyzer
    let cont: AsyncStream<AnalyzerInput>.Continuation
    let collector: Task<(String, String), Error>
    let inFormat: AVAudioFormat
    let format: AVAudioFormat
    let converter: AVAudioConverter?

    init(analyzer: SpeechAnalyzer, cont: AsyncStream<AnalyzerInput>.Continuation, collector: Task<(String, String), Error>,
         inFormat: AVAudioFormat, format: AVAudioFormat) {
        self.analyzer = analyzer
        self.cont = cont
        self.collector = collector
        self.inFormat = inFormat
        self.format = format
        self.converter = (format == inFormat) ? nil : AVAudioConverter(from: inFormat, to: format)
    }

    static func start(locale: Locale) async throws -> LiveSession {
        var preset = SpeechTranscriber.Preset.progressiveTranscription      // lavora mentre arriva l'audio: alla fine la frase e' pronta in 0,03-0,07 s (col file intero 0,06-0,15)
        if wantConfidence { preset.attributeOptions.insert(.transcriptionConfidence) }
        let t = SpeechTranscriber(locale: locale, preset: preset)
        let analyzer = SpeechAnalyzer(modules: [t])
        let inFormat = AVAudioFormat(commonFormat: .pcmFormatInt16, sampleRate: 16000, channels: 1, interleaved: true)!
        let format = await SpeechAnalyzer.bestAvailableAudioFormat(compatibleWith: [t]) ?? inFormat
        let (stream, cont) = AsyncStream<AnalyzerInput>.makeStream()
        let collector = Task { () -> (String, String) in try await collect(t) }
        try await analyzer.start(inputSequence: stream)
        return LiveSession(analyzer: analyzer, cont: cont, collector: collector, inFormat: inFormat, format: format)
    }

    func append(_ data: Data) {
        let n = data.count / 2
        guard n > 0, let buf = AVAudioPCMBuffer(pcmFormat: inFormat, frameCapacity: AVAudioFrameCount(n)) else { return }
        buf.frameLength = AVAudioFrameCount(n)
        data.withUnsafeBytes { raw in
            if let src = raw.baseAddress { memcpy(buf.int16ChannelData![0], src, n * 2) }
        }
        guard let conv = converter else { cont.yield(AnalyzerInput(buffer: buf)); return }
        let cap = AVAudioFrameCount(Double(n) * format.sampleRate / inFormat.sampleRate + 64)
        guard let out = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: cap) else { return }
        var given = false
        var err: NSError?
        let st = conv.convert(to: out, error: &err) { _, status in
            if given { status.pointee = .noDataNow; return nil }
            given = true
            status.pointee = .haveData
            return buf
        }
        if st != .error && out.frameLength > 0 { cont.yield(AnalyzerInput(buffer: out)) }
    }

    func finish() async throws -> (String, String) {
        cont.finish()
        try await analyzer.finalizeAndFinishThroughEndOfInput()
        return try await collector.value
    }

    func cancel() async {
        cont.finish()
        await analyzer.cancelAndFinishNow()
        collector.cancel()
    }
}

func say(_ s: String) { FileHandle.standardOutput.write((s + "\n").data(using: .utf8)!) }

@main struct Main {
    static func main() async {
        let locale = Locale(identifier: wantedLocale)
        do {
            if !(await SpeechTranscriber.installedLocales).contains(where: isWanted) {
                let probe = SpeechTranscriber(locale: locale, preset: .transcription)
                if let req = try await AssetInventory.assetInstallationRequest(supporting: [probe]) { try await req.downloadAndInstall() }
            }
        } catch {
            say("ERR\timpossibile preparare la lingua \(wantedLocale): \(error)")
            return
        }
        say(wantStream ? "READY\tstream" : "READY")
        var live: LiveSession? = nil
        while let line = readLine() {
            if wantStream {
                if line.hasPrefix("A\t") {
                    if let s = live, let d = Data(base64Encoded: String(line.dropFirst(2))) { s.append(d) }
                    continue
                }
                if line == "S" {
                    if let old = live { await old.cancel() }
                    live = nil
                    do { live = try await LiveSession.start(locale: locale) } catch { live = nil }
                    continue
                }
                if line == "X" {
                    if let old = live { await old.cancel() }
                    live = nil
                    say("C")
                    continue
                }
            }
            let path = line.trimmingCharacters(in: .whitespacesAndNewlines)
            if path.isEmpty { continue }
            do {
                let (raw, conf): (String, String)
                if wantStream && path == "E" {
                    guard let s = live else { say("E\tnessuna frase dal vivo aperta"); continue }
                    live = nil
                    (raw, conf) = try await s.finish()
                } else {
                    (raw, conf) = try await transcribe(path, locale: locale)
                }
                let text = raw.replacingOccurrences(of: "\t", with: " ").replacingOccurrences(of: "\n", with: " ")
                let tail = wantConfidence ? "\t" + conf.replacingOccurrences(of: "\t", with: " ").replacingOccurrences(of: "\n", with: " ") : ""
                say("R\t" + text.trimmingCharacters(in: .whitespaces) + tail)
            } catch {
                say("E\t\(error)")
            }
        }
    }
}
