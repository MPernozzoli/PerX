#if os(macOS)
import SwiftUI
import AVFoundation
#if canImport(LiveKit)
import LiveKit
#endif

// MARK: - Floating call window

/// Standalone call window used on macOS. Opened via CallWindowManager.
/// On iOS/iPadOS the TelefonoCommunicationView drives the sheet/banner instead.
struct CallFloatingWindowView: View {
    let token: CommunicationLiveKitToken
    let displayName: String
    let isIncoming: Bool
    /// Called when the user taps Termina or call ends — close the host window.
    var onClose: (() -> Void)?

    @EnvironmentObject private var windowManager: CallWindowManager
    @StateObject private var vm = CallFloatingViewModel()

    var body: some View {
        VStack(spacing: 0) {
            toolbar
            Divider()
            callBody
        }
        .background(Color(.windowBackgroundColor))
        .onAppear { vm.connect(token: token, isIncoming: isIncoming) }
        .onDisappear { vm.hangup() }
        .task(id: vm.phase) {
            guard vm.phase == .ended || vm.phase == .failed else { return }
            do { try await Task.sleep(for: .seconds(5)) } catch { return }
            onClose?()
        }
    }

    // MARK: Toolbar

    private var toolbar: some View {
        HStack(spacing: 8) {
            // Always-on-top pin
            Button {
                windowManager.updateAlwaysOnTop(!windowManager.isAlwaysOnTop)
            } label: {
                Image(systemName: windowManager.isAlwaysOnTop ? "pin.fill" : "pin")
                    .foregroundStyle(windowManager.isAlwaysOnTop ? Color.accentColor : .secondary)
            }
            .buttonStyle(.plain)
            .help(windowManager.isAlwaysOnTop ? "Disattiva Sempre in primo piano" : "Tieni sempre in primo piano")

            Spacer()

            Text(displayName)
                .font(.subheadline.weight(.semibold))
                .lineLimit(1)

            Spacer()

            // Duration
            Text(vm.durationText)
                .font(.caption.monospacedDigit())
                .foregroundStyle(.secondary)
                .frame(minWidth: 42, alignment: .trailing)
        }
        .padding(.horizontal, 12)
        .padding(.vertical, 8)
    }

    // MARK: Body

    private var callBody: some View {
        VStack(spacing: 20) {
            // Avatar / state icon
            ZStack {
                Circle()
                    .fill(phaseColor.opacity(0.12))
                    .frame(width: 80, height: 80)
                Image(systemName: phaseIcon)
                    .font(.system(size: 36, weight: .light))
                    .foregroundStyle(phaseColor)
            }
            .padding(.top, 20)

            // Status text
            Text(vm.statusText)
                .font(.callout)
                .foregroundStyle(.secondary)

            // Controls grid
            controlsGrid

            Spacer(minLength: 0)
        }
        .padding(.horizontal, 16)
        .padding(.bottom, 20)
        .frame(maxWidth: .infinity, maxHeight: .infinity)
    }

    // MARK: Controls

    private var controlsGrid: some View {
        VStack(spacing: 12) {
            // Row 1: secondary actions
            HStack(spacing: 12) {
                callControlButton(
                    icon: vm.isVideoEnabled ? "video.fill" : "video.slash",
                    label: "Video",
                    active: vm.isVideoEnabled,
                    disabled: vm.phase != .active
                ) { vm.toggleVideo() }

                callControlButton(
                    icon: "rectangle.on.rectangle",
                    label: "Condividi",
                    active: false,
                    disabled: true   // screen share: future feature, placeholder
                ) {}

                callControlButton(
                    icon: "person.badge.plus",
                    label: "Aggiungi",
                    active: false,
                    disabled: true   // add participant: future feature, placeholder
                ) {}

                callControlButton(
                    icon: "arrow.triangle.2.circlepath.phone",
                    label: "Inoltra",
                    active: false,
                    disabled: true   // call transfer: future feature, placeholder
                ) {}
            }

            // Row 2: primary actions
            HStack(spacing: 24) {
                // Mute
                Button {
                    vm.toggleMute()
                } label: {
                    VStack(spacing: 4) {
                        Image(systemName: vm.isMuted ? "mic.slash.fill" : "mic.fill")
                            .font(.system(size: 22))
                            .frame(width: 52, height: 52)
                            .background(vm.isMuted ? Color.orange.opacity(0.18) : Color.secondary.opacity(0.12))
                            .clipShape(Circle())
                            .foregroundStyle(vm.isMuted ? .orange : .primary)
                        Text(vm.isMuted ? "Riattiva" : "Mute")
                            .font(.caption2)
                            .foregroundStyle(.secondary)
                    }
                }
                .buttonStyle(.plain)
                .disabled(vm.phase != .active)

                // Hang up
                Button {
                    vm.hangup()
                    onClose?()
                } label: {
                    VStack(spacing: 4) {
                        Image(systemName: "phone.down.fill")
                            .font(.system(size: 22))
                            .frame(width: 64, height: 64)
                            .background(Color.red)
                            .clipShape(Circle())
                            .foregroundStyle(.white)
                        Text("Termina")
                            .font(.caption2)
                            .foregroundStyle(.secondary)
                    }
                }
                .buttonStyle(.plain)
            }
        }
    }

    private func callControlButton(
        icon: String,
        label: String,
        active: Bool,
        disabled: Bool,
        action: @escaping () -> Void
    ) -> some View {
        Button(action: action) {
            VStack(spacing: 4) {
                Image(systemName: icon)
                    .font(.system(size: 18))
                    .frame(width: 44, height: 44)
                    .background(active ? Color.accentColor.opacity(0.2) : Color.secondary.opacity(0.1))
                    .clipShape(Circle())
                    .foregroundStyle(active ? Color.accentColor : (disabled ? Color.secondary.opacity(0.4) : .secondary))
                Text(label)
                    .font(.caption2)
                    .foregroundStyle(disabled ? Color.secondary.opacity(0.4) : .secondary)
            }
        }
        .buttonStyle(.plain)
        .disabled(disabled)
        .help(disabled ? "\(label): disponibile prossimamente" : label)
    }

    // MARK: Helpers

    private var phaseColor: Color {
        switch vm.phase {
        case .connecting: return .yellow
        case .ringing:    return .orange
        case .active:     return .green
        case .ended:      return .secondary
        case .failed:     return .red
        }
    }

    private var phaseIcon: String {
        switch vm.phase {
        case .connecting: return "phone.arrow.up.right"
        case .ringing:    return "phone.arrow.up.right.fill"
        case .active:     return "phone.connection.fill"
        case .ended:      return "phone.down"
        case .failed:     return "exclamationmark.triangle"
        }
    }
}

// MARK: - ViewModel

enum CallPhase { case connecting, ringing, active, ended, failed }

@MainActor
final class CallFloatingViewModel: ObservableObject {
    @Published private(set) var phase: CallPhase = .connecting
    @Published private(set) var statusText = "Connessione..."
    @Published private(set) var durationText = "00:00"
    @Published private(set) var isMuted = false
    @Published private(set) var isVideoEnabled = false

#if canImport(LiveKit)
    private var room: Room?
#endif
    private var sessionId: String?
    private var startDate: Date?
    private var timer: Timer?

    func connect(token: CommunicationLiveKitToken, isIncoming: Bool) {
        sessionId = token.sessionId
        RingbackPlayer.shared.stop()
        #if canImport(LiveKit)
        let r = Room()
        self.room = r
        Task {
            do {
                guard await AVCaptureDevice.requestAccess(for: .audio) else {
                    await self.failSetup(
                        "Consenti il microfono in Impostazioni di Sistema",
                        room: r
                    )
                    return
                }
                guard self.room === r else { return }
                try await r.connect(url: token.livekitUrl, token: token.token, connectOptions: ConnectOptions(autoSubscribe: true))
                guard self.room === r else {
                    await r.disconnect()
                    return
                }
                do {
                    guard try await r.localParticipant.setMicrophone(enabled: true) != nil else {
                        await self.failSetup("Microfono non disponibile per la chiamata", room: r)
                        return
                    }
                } catch {
                    await self.failSetup("Impossibile attivare il microfono", room: r)
                    return
                }
                await MainActor.run {
                    self.phase = isIncoming ? .connecting : .ringing
                    self.statusText = isIncoming ? "Connessione alla chiamata…" : "In chiamata..."
                    if !isIncoming { RingbackPlayer.shared.start(incoming: false) }
                }
                // A SIP participant joins while the telephone is still ringing.
                // Only its LiveKit `sip.callStatus` confirms the PSTN side has
                // answered; ordinary internal LiveKit calls keep the old
                // "any remote participant" behavior.
                // A SIP caller is already a room participant while the PSTN
                // INVITE is ringing. LiveKit marks it active only after this
                // client publishes/subscribes to audio. Do not locally time
                // out a valid inbound SIP transaction before that signal.
                let deadline: Date? = token.isPSTN == true && isIncoming
                    ? nil
                    : Date().addingTimeInterval(90)
                var sawRemoteParticipant = false
                while !Task.isCancelled, r.connectionState != .disconnected {
                    try await Task.sleep(nanoseconds: 500_000_000)
                    guard self.room === r else { return }
                    let hasRemoteParticipant = !r.remoteParticipants.isEmpty
                    if hasRemoteParticipant { sawRemoteParticipant = true }
                    if sawRemoteParticipant && !hasRemoteParticipant {
                        self.hangup()
                        return
                    }
                    if hasAnsweredRemoteParticipant(in: r) {
                        await MainActor.run {
                            RingbackPlayer.shared.stop()
                            self.phase = .active
                            self.statusText = "In chiamata"
                            self.startDate = Date()
                            self.startTimer()
                        }
                        return
                    }
                    if let deadline, Date() >= deadline {
                        await self.failSetup(
                            isIncoming ? "La chiamata non si è connessa" : "Nessuna risposta",
                            room: r
                        )
                        return
                    }
                }
                if !Task.isCancelled {
                    self.hangup()
                }
            } catch {
                await self.failSetup("Connessione non riuscita", room: r)
            }
        }
        #else
        phase = .failed
        statusText = "LiveKit non disponibile"
        #endif
    }

    func hangup() {
        #if canImport(LiveKit)
        let closingRoom = room
        room = nil
        Task { await closingRoom?.disconnect() }
        #endif
        stopTimer()
        RingbackPlayer.shared.stop()
        phase = .ended
        statusText = "Chiamata terminata"
        endSessionOnBackend()
    }

    #if canImport(LiveKit)
    private func failSetup(_ message: String, room: Room) async {
        guard self.room === room else { return }
        self.room = nil
        await room.disconnect()
        stopTimer()
        RingbackPlayer.shared.stop()
        phase = .failed
        statusText = message
        endSessionOnBackend()
    }
    #endif

    private func endSessionOnBackend() {
        guard let sid = sessionId else { return }
        sessionId = nil
        // Notify backend so the session moves to "ended" and disappears from
        // incoming polls on other devices. In PSTN this also removes the SIP
        // participant, rather than leaving DIDWW to terminate a stale INVITE.
        Task {
            _ = try? await CommunicationStartService.shared.performNotificationAction(
                sessionId: sid,
                actionType: .end
            )
        }
    }

    func toggleMute() {
        #if canImport(LiveKit)
        isMuted.toggle()
        Task { try? await room?.localParticipant.setMicrophone(enabled: !isMuted) }
        #endif
    }

    func toggleVideo() {
        #if canImport(LiveKit)
        isVideoEnabled.toggle()
        Task { try? await room?.localParticipant.setCamera(enabled: isVideoEnabled) }
        #endif
    }

    // MARK: Timer

    private func startTimer() {
        timer = Timer.scheduledTimer(withTimeInterval: 1, repeats: true) { [weak self] _ in
            Task { @MainActor [weak self] in self?.tick() }
        }
    }

    private func stopTimer() {
        timer?.invalidate()
        timer = nil
    }

    private func tick() {
        if let start = startDate {
            let elapsed = Int(Date().timeIntervalSince(start))
            durationText = String(format: "%02d:%02d", elapsed / 60, elapsed % 60)
        }
        // Detect remote hangup: active call but no remote participants → other party left
        #if canImport(LiveKit)
        if phase == .active, let r = room, r.remoteParticipants.isEmpty {
            hangup()
        }
        #endif
    }

    #if canImport(LiveKit)
    private func hasAnsweredRemoteParticipant(in room: Room) -> Bool {
        let participants = Array(room.remoteParticipants.values)
        let sipParticipants = participants.filter { $0.attributes["sip.callStatus"] != nil }
        if sipParticipants.isEmpty {
            return !participants.isEmpty
        }
        return sipParticipants.contains {
            let status = $0.attributes["sip.callStatus"]
            return status == "active" || status == "automation"
        }
    }
    #endif
}
#endif
