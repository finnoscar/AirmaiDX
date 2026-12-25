import AVFoundation
import SwiftUI
import AirmaiCore

@MainActor final class GameCamera: ObservableObject {
    typealias Role = CameraSelection.Role
    static func enabledKey(_ id: String) -> String { "gameCamera." + id }
    @Published private(set) var preview: CGImage?
    @Published private(set) var previewRole: Role?
    @Published private(set) var gameID: String?
    @Published private(set) var connected = Set<Role>()
    @Published private(set) var error: String?
    private var feeds: [Role: CameraFeed] = [:]
    private var launched = false
    var testing: Bool { previewRole != nil }

    private func authorize() async throws {
        if AVCaptureDevice.authorizationStatus(for: .video) == .notDetermined {
            _ = await AVCaptureDevice.requestAccess(for: .video)
        }
        guard AVCaptureDevice.authorizationStatus(for: .video) == .authorized else {
            throw AirmaiError.message("请在「系统设置」的「隐私与安全性」中允许 AirmaiDX 使用摄像头。")
        }
    }

    private static func unavailable(_ role: Role) -> String {
        role == .player ? "玩家摄像头不可用，请检查连接或重新选择。" : "二维码摄像头不可用，请检查连接或重新选择。"
    }

    func test(_ role: Role, deviceID: String) async {
        guard gameID == nil, !testing else { return }
        let source = CameraFeed(scanner: role == .qr)
        feeds[role] = source
        error = nil
        previewRole = role
        do {
            try await authorize()
            guard feeds[role] === source else { return }
            guard let device = CameraFeed.device(deviceID) else {
                throw AirmaiError.message(Self.unavailable(role))
            }
            source.test(device, preview: { [weak self, weak source] image in
                Task { @MainActor in
                    guard let self, let source, self.feeds[role] === source else { return }
                    self.preview = image
                }
            }, ended: ended(source, role))
            try? await Task.sleep(for: .seconds(10))
            guard feeds[role] === source else { return }
            let missing = preview == nil
            stop()
            if missing { error = Self.unavailable(role) }
        } catch {
            if feeds[role] === source { stop(); self.error = error.localizedDescription }
        }
    }

    private func ended(_ source: CameraFeed, _ role: Role) -> () -> Void {
        { [weak self, weak source] in
            Task { @MainActor in
                guard let self, let source, self.feeds[role] === source else { return }
                if self.testing {
                    self.stop()
                } else {
                    self.feeds[role] = nil
                    self.connected.remove(role)
                }
                self.error = Self.unavailable(role)
            }
        }
    }

    private func listen(_ role: Role, deviceID: String) async throws -> String {
        let source = CameraFeed(scanner: role == .qr)
        feeds[role] = source
        let endpoint = await source.listen(connected: { [weak self, weak source] in
            Task { @MainActor in
                guard let self, let source, self.feeds[role] === source else { return }
                self.connected.insert(role)
            }
        }, ended: ended(source, role), start: { [weak source] in
            // A photo-only game never connects to the QR endpoint.
            guard let device = CameraFeed.device(deviceID) else { source?.stop(); return }
            source?.start(device)
        })
        guard let endpoint, feeds[role] === source else {
            throw AirmaiError.message("无法连接摄像头，请重试。")
        }
        return endpoint
    }

    func prepareLaunch(_ id: String) async throws -> String? {
        if testing { stop() }
        guard UserDefaults.standard.bool(forKey: Self.enabledKey(id)) else { return nil }
        guard gameID == nil else { throw AirmaiError.message("摄像头正在使用中。") }
        let selection = CameraSelection(game: id)
        gameID = id
        error = nil
        do {
            try await authorize()
            guard gameID == id else { throw CancellationError() }
            guard CameraFeed.device(selection.player) != nil else {
                throw AirmaiError.message(Self.unavailable(.player))
            }
            let player = try await listen(.player, deviceID: selection.player)
            if selection.sharesDevice { return player }
            let qr = try await listen(.qr, deviceID: selection.qr)
            return player + "," + qr
        } catch {
            stop()
            throw error
        }
    }

    func didLaunch(_ id: String) {
        guard gameID == id else { return }
        launched = true
        for (role, source) in feeds {
            Task { [weak self, weak source] in
                try? await Task.sleep(for: .seconds(180))
                guard let self, let source, self.feeds[role] === source, !self.connected.contains(role) else { return }
                self.feeds[role] = nil
                source.stop()
                if role == .player { self.error = Self.unavailable(role) }
            }
        }
    }

    func sessionStopped(_ id: String) {
        if launched && gameID == id { stop() }
    }

    func stop() {
        for source in feeds.values { source.stop() }
        feeds.removeAll()
        previewRole = nil
        preview = nil
        gameID = nil
        connected.removeAll()
        launched = false
        error = nil
    }
}

struct CameraPanel: View {
    @EnvironmentObject var model: AppModel
    @ObservedObject var camera: GameCamera
    @AppStorage private var player: String
    @AppStorage private var qr: String
    @AppStorage private var enabled: Bool
    @State private var devices: [AVCaptureDevice] = []

    init(camera: GameCamera, gameID: String?) {
        self.camera = camera
        let id = gameID ?? ""
        let selection = CameraSelection(game: id)
        _player = AppStorage(wrappedValue: selection.player, CameraSelection.key(.player, game: id))
        _qr = AppStorage(wrappedValue: selection.qr, CameraSelection.key(.qr, game: id))
        _enabled = AppStorage(wrappedValue: false, GameCamera.enabledKey(id))
    }

    private var locked: Bool { model.busy || model.running || camera.gameID != nil }

    private func row(_ role: GameCamera.Role, title: LocalizedStringKey, selection: Binding<String>) -> some View {
        let selected = selection.wrappedValue
        let followsPlayer = role == .qr && selected == CameraSelection.shared
        let deviceID = followsPlayer ? player : selected
        return HStack {
            Picker(title, selection: selection) {
                if role == .qr { Text("与玩家摄像头相同").tag(CameraSelection.shared) }
                Text("内置摄像头").tag("")
                ForEach(devices.filter { $0.deviceType != .builtInWideAngleCamera }, id: \.uniqueID) {
                    Text(verbatim: $0.localizedName).tag($0.uniqueID)
                }
                if !followsPlayer && !selected.isEmpty && !devices.contains(where: { $0.uniqueID == selected }) {
                    Text("设备已断开").tag(selected)
                }
            }
            .disabled(locked || camera.testing)
            if camera.previewRole == role {
                Button("结束预览") { camera.stop() }.airmaiActionStyle()
            } else {
                Button("预览 10 秒") { Task { await camera.test(role, deviceID: deviceID) } }
                    .airmaiActionStyle().disabled(locked || camera.testing)
            }
        }
    }

    var body: some View {
        Panel(title: "摄像头", symbol: "camera") {
            HStack {
                if model.game != nil {
                    Toggle("在游戏中启用", isOn: $enabled).disabled(locked)
                }
                Spacer()
                Button { refresh() } label: {
                    Label("刷新设备", systemImage: "arrow.clockwise")
                }.airmaiActionStyle().disabled(locked || camera.testing)
            }
            row(.player, title: "玩家摄像头", selection: $player)
            row(.qr, title: "二维码摄像头", selection: $qr)
            if let image = camera.preview {
                Image(decorative: image, scale: 1).resizable().aspectRatio(contentMode: .fit).frame(height: 192)
            }
            if camera.gameID != nil {
                HStack {
                    if !camera.connected.isEmpty { Label("摄像头使用中", systemImage: "video.fill") }
                    else if camera.error == nil { Text("正在等待游戏连接…") }
                    Spacer()
                    Button("停止使用摄像头") { camera.stop() }.airmaiActionStyle()
                }
            }
            if let error = camera.error { Text(L10n.text(error)).foregroundStyle(.orange) }
            Text("玩家摄像头用于拍照。支持扫码的游戏可单独选择二维码摄像头。")
                .foregroundStyle(.secondary)
            Text("使用摄像头时请保持 AirmaiDX 打开。AirmaiDX 不录音，也不保存画面。游戏可能保存或上传照片。")
                .font(.caption).foregroundStyle(.secondary)
        }
        .onAppear { refresh() }
        .onDisappear { if camera.testing { camera.stop() } }
    }

    private func refresh() { devices = CameraFeed.devices() }
}
