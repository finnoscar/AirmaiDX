import AVFoundation
import Accelerate
import Foundation
import Network

/// UI and game use the same capture path. No audio input, recording output or file.
final class CameraFeed: NSObject, AVCaptureVideoDataOutputSampleBufferDelegate, @unchecked Sendable {
    private let width: Int
    private let height: Int
    private var stride: Int { width * 4 }
    private let queue = DispatchQueue(label: "AirmaiDX.camera")
    private let capture = AVCaptureSession()
    private var scaled: Data
    private var listener: NWListener?
    private var peer: NWConnection?
    private var preview: ((CGImage) -> Void)?
    private var end: (() -> Void)?
    private var startup: ((String?) -> Void)?
    private var authenticated = false
    private var requested = false
    private var lastFrame: TimeInterval = 0
    private var lastRequest: TimeInterval = 0
    private var stopped = false
    private let token = UUID().uuidString.replacingOccurrences(of: "-", with: "").lowercased()
    private var now: TimeInterval { ProcessInfo.processInfo.systemUptime }

    // The shared stream keeps full photo resolution. Only a dedicated
    // scanner stream is resized here, before it crosses the process boundary.
    init(scanner: Bool = false) {
        width = scanner ? 640 : 1280
        height = scanner ? 480 : 960
        scaled = Data(count: width * height * 4)
        super.init()
    }

    static func devices() -> [AVCaptureDevice] {
        let session = AVCaptureDevice.DiscoverySession(
            deviceTypes: [.builtInWideAngleCamera, .external, .continuityCamera],
            mediaType: .video, position: .unspecified)
        return session.devices.filter { $0.isConnected && !$0.isSuspended }
    }

    static func device(_ id: String) -> AVCaptureDevice? {
        devices().first { id.isEmpty ? $0.deviceType == .builtInWideAngleCamera : $0.uniqueID == id }
    }

    func test(_ device: AVCaptureDevice, preview: @escaping (CGImage) -> Void, ended: @escaping () -> Void) {
        queue.async {
            guard !self.stopped else { return }
            self.end = ended
            self.preview = preview
            self.start(device)
        }
    }

    /// Bind only IPv4 loopback. The game receives the one-use endpoint in its
    /// environment. Camera access starts only after a matching local handshake.
    func listen(connected: @escaping () -> Void, ended: @escaping () -> Void,
                start: @escaping () -> Void) async -> String? {
        await withCheckedContinuation { continuation in
            queue.async { [self] in
                guard !self.stopped else { continuation.resume(returning: nil); return }
                self.startup = { continuation.resume(returning: $0) }
                self.end = ended
                let parameters = NWParameters.tcp
                parameters.requiredLocalEndpoint = .hostPort(host: .ipv4(.loopback), port: .any)
                do {
                    let listener = try NWListener(using: parameters)
                    self.listener = listener
                    listener.stateUpdateHandler = { [weak self, weak listener] state in
                        guard let self, !self.stopped else { return }
                        switch state {
                        case .ready:
                            guard let port = listener?.port else { self.finish(); return }
                            self.startup?("\(port.rawValue):\(self.token)")
                            self.startup = nil
                        case .failed: self.finish()
                        default: break
                        }
                    }
                    listener.newConnectionHandler = { [weak self] client in
                        guard let self, !self.stopped, self.peer == nil else { client.cancel(); return }
                        self.peer = client
                        client.stateUpdateHandler = { [weak self, weak client] state in
                            guard let self, let client, self.peer === client else { return }
                            if case .failed = state { self.drop(client) }
                        }
                        client.start(queue: self.queue)
                        client.receive(minimumIncompleteLength: 36, maximumLength: 36) { [weak self] data, _, done, error in
                            guard let self, self.peer === client else { return }
                            guard !done, error == nil, data == Data(("AC01" + self.token).utf8) else {
                                self.drop(client); return
                            }
                            self.authenticated = true
                            self.listener?.cancel()
                            self.listener = nil
                            self.requested = true
                            self.lastRequest = self.now
                            self.receiveAcknowledgement(client, connected: connected)
                            start()
                        }
                        self.queue.asyncAfter(deadline: .now() + 2) { [weak self, weak client] in
                            guard let self, let client, self.peer === client, !self.authenticated else { return }
                            self.drop(client)
                        }
                    }
                    listener.start(queue: self.queue)
                    self.queue.asyncAfter(deadline: .now() + 5) {
                        if self.startup != nil { self.finish() }
                    }
                } catch { self.finish() }
            }
        }
    }

    private func receiveAcknowledgement(_ client: NWConnection, connected: (() -> Void)?) {
        client.receive(minimumIncompleteLength: 1, maximumLength: 1) { [weak self] data, _, done, error in
            guard let self, self.peer === client else { return }
            guard !done, error == nil, data == Data([1]), !self.requested else {
                self.finish(); return
            }
            self.requested = true
            self.lastRequest = self.now
            connected?()
            self.receiveAcknowledgement(client, connected: nil)
        }
    }

    private func drop(_ client: NWConnection) {
        if authenticated { finish() }
        else { peer = nil; client.cancel() }
    }

    func start(_ device: AVCaptureDevice) {
        queue.async {
            guard !self.stopped else { return }
            guard AVCaptureDevice.authorizationStatus(for: .video) == .authorized,
                  device.isConnected, let input = try? AVCaptureDeviceInput(device: device),
                  self.capture.canAddInput(input) else { self.finish(); return }
            self.capture.addInput(input)
            if self.width == 1280 && self.capture.canSetSessionPreset(.hd1920x1080) { self.capture.sessionPreset = .hd1920x1080 }
            else if self.capture.canSetSessionPreset(.hd1280x720) { self.capture.sessionPreset = .hd1280x720 }
            else if self.capture.canSetSessionPreset(.vga640x480) { self.capture.sessionPreset = .vga640x480 }
            let output = AVCaptureVideoDataOutput()
            output.videoSettings = [kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32BGRA]
            output.alwaysDiscardsLateVideoFrames = true
            output.setSampleBufferDelegate(self, queue: self.queue)
            guard self.capture.canAddOutput(output) else { self.finish(); return }
            self.capture.addOutput(output)
            if let connection = output.connection(with: .video), connection.isVideoMirroringSupported {
                connection.automaticallyAdjustsVideoMirroring = false
                connection.isVideoMirrored = false
            }
            self.capture.startRunning()
            guard self.capture.isRunning else { self.finish(); return }
            self.monitor(first: true)
        }
    }

    private func monitor(first: Bool) {
        queue.asyncAfter(deadline: .now() + (first ? 6 : 1)) { [weak self] in
            guard let self, !self.stopped else { return }
            if self.now - self.lastFrame > 3 || (self.authenticated && self.now - self.lastRequest > 5) {
                self.finish()
            } else { self.monitor(first: false) }
        }
    }

    func captureOutput(_ output: AVCaptureOutput, didOutput sampleBuffer: CMSampleBuffer, from connection: AVCaptureConnection) {
        guard let pixelBuffer = CMSampleBufferGetImageBuffer(sampleBuffer) else { return }
        consume(pixelBuffer)
    }

    // Respect row padding. Fill the 4:3 frame without stretching QR codes.
    // Keep previews upright and convert wire frames to bottom-up RGBA for Unity.
    private func convert(_ buffer: CVPixelBuffer, bottomUp: Bool) -> Data? {
        guard CVPixelBufferGetPixelFormatType(buffer) == kCVPixelFormatType_32BGRA,
              CVPixelBufferLockBaseAddress(buffer, .readOnly) == kCVReturnSuccess else { return nil }
        defer { CVPixelBufferUnlockBaseAddress(buffer, .readOnly) }
        let width = CVPixelBufferGetWidth(buffer), height = CVPixelBufferGetHeight(buffer)
        let pitch = CVPixelBufferGetBytesPerRow(buffer), unit = min(width / 4, height / 3)
        guard unit > 0, let base = CVPixelBufferGetBaseAddress(buffer) else { return nil }
        let offset = (height - 3 * unit) / 2 * pitch + (width - 4 * unit) / 2 * 4
        var input = vImage_Buffer(data: base.advanced(by: offset), height: UInt(3 * unit),
                                  width: UInt(4 * unit), rowBytes: pitch)
        var data = Data(count: self.stride * self.height)
        let ok = scaled.withUnsafeMutableBytes { temp in
            data.withUnsafeMutableBytes { bytes in
                var output = vImage_Buffer(data: bytes.baseAddress, height: UInt(self.height),
                                           width: UInt(self.width), rowBytes: self.stride)
                var resized = output
                resized.data = temp.baseAddress
                guard vImageScale_ARGB8888(&input, &resized, nil, 0) == kvImageNoError else { return false }
                var source = resized
                if bottomUp {
                    guard vImageVerticalReflect_ARGB8888(&resized, &output, 0) == kvImageNoError else { return false }
                    source = output
                }
                return vImagePermuteChannels_ARGB8888(&source, &output, [2, 1, 0, 3], 0) == kvImageNoError
            }
        }
        return ok ? data : nil
    }

    func consume(_ buffer: CVPixelBuffer) {
        guard !stopped, now - lastFrame >= 1.0 / 16 else { return }
        lastFrame = now
        if let preview {
            guard let data = convert(buffer, bottomUp: false),
                  let provider = CGDataProvider(data: data as CFData),
                  let image = CGImage(width: self.width, height: self.height, bitsPerComponent: 8,
                    bitsPerPixel: 32, bytesPerRow: self.stride, space: CGColorSpaceCreateDeviceRGB(),
                    bitmapInfo: CGBitmapInfo(rawValue: CGImageAlphaInfo.noneSkipLast.rawValue),
                    provider: provider, decode: nil, shouldInterpolate: true, intent: .defaultIntent)
            else { finish(); return }
            preview(image)
        } else if let peer, authenticated, requested {
            guard let frame = convert(buffer, bottomUp: true) else { finish(); return }
            requested = false
            peer.send(content: frame, completion: .contentProcessed { [weak self] error in
                if error != nil { self?.finish() }
            })
        }
    }

    func stop() { queue.async { self.finish() } }

    private func finish() {
        guard !stopped else { return }
        stopped = true
        listener?.cancel()
        listener = nil
        peer?.cancel()
        peer = nil
        if capture.isRunning { capture.stopRunning() }
        scaled = Data()
        startup?(nil)
        startup = nil
        preview = nil
        end?()
        end = nil
    }
}
