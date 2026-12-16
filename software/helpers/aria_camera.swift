// Una foto dalla fotocamera, per leggere un'etichetta (MAC-12): di preferenza quella dell'iPhone vicino al Mac («Camera Continuità»), altrimenti quella del Mac.
// Parte SOLO quando glielo chiedi a voce e con «Leggere con la fotocamera» acceso nei Poteri; la foto resta in un file temporaneo che Aria cancella subito dopo averla letta.
// Uso: aria-camera --out /percorso/foto.jpg   ->   una riga JSON: {"ok":true,"device":"iPhone di …"} | {"ok":false,"why":"perm|nocamera|failed|timeout|args"}
// Compilazione: vedi app/install.sh
import AVFoundation
import AppKit
import Foundation

func finish(_ obj: [String: Any]) -> Never {
    if let d = try? JSONSerialization.data(withJSONObject: obj, options: []), let s = String(data: d, encoding: .utf8) {
        FileHandle.standardOutput.write((s + "\n").data(using: .utf8)!)
    }
    exit((obj["ok"] as? Bool) == true ? 0 : 1)
}

let args = CommandLine.arguments
guard let at = args.firstIndex(of: "--out"), at + 1 < args.count else { finish(["ok": false, "why": "args"]) }
let outPath = args[at + 1]

func pickDevice() -> AVCaptureDevice? {
    var types: [AVCaptureDevice.DeviceType] = [.builtInWideAngleCamera]
    if #available(macOS 14.0, *) { types = [.continuityCamera, .external, .builtInWideAngleCamera] }
    let found = AVCaptureDevice.DiscoverySession(deviceTypes: types, mediaType: .video, position: .unspecified).devices
    if #available(macOS 14.0, *), let iphone = found.first(where: { $0.deviceType == .continuityCamera }) { return iphone }
    return found.first ?? AVCaptureDevice.default(for: .video)
}

final class Shot: NSObject, AVCapturePhotoCaptureDelegate {
    let session = AVCaptureSession()
    let output = AVCapturePhotoOutput()
    var deviceName = ""

    func start() {
        guard let dev = pickDevice() else { finish(["ok": false, "why": "nocamera"]) }
        deviceName = dev.localizedName
        guard let input = try? AVCaptureDeviceInput(device: dev), session.canAddInput(input), session.canAddOutput(output) else { finish(["ok": false, "why": "failed"]) }
        session.beginConfiguration()
        session.sessionPreset = .photo
        session.addInput(input)
        session.addOutput(output)
        session.commitConfiguration()
        session.startRunning()
        // un attimo per l'esposizione e la messa a fuoco (la fotocamera dell'iPhone si collega in meno di un secondo)
        DispatchQueue.main.asyncAfter(deadline: .now() + 1.6) {
            self.output.capturePhoto(with: AVCapturePhotoSettings(), delegate: self)
        }
    }

    func photoOutput(_ output: AVCapturePhotoOutput, didFinishProcessingPhoto photo: AVCapturePhoto, error: Error?) {
        session.stopRunning()
        guard error == nil, let data = photo.fileDataRepresentation() else { finish(["ok": false, "why": "failed"]) }
        do {
            try data.write(to: URL(fileURLWithPath: outPath), options: .atomic)
        } catch {
            finish(["ok": false, "why": "failed"])
        }
        finish(["ok": true, "device": deviceName])
    }
}

let shot = Shot()
switch AVCaptureDevice.authorizationStatus(for: .video) {
case .authorized:
    shot.start()
case .notDetermined:
    AVCaptureDevice.requestAccess(for: .video) { ok in
        DispatchQueue.main.async {
            if !ok { finish(["ok": false, "why": "perm"]) }
            shot.start()
        }
    }
default:
    finish(["ok": false, "why": "perm"])
}
RunLoop.main.run(until: Date().addingTimeInterval(18))
finish(["ok": false, "why": "timeout"])
