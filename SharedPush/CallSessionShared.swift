import Foundation
import LiveKit
import Combine

/// Cross-platform call session that drives a LiveKit Room. Works on iOS,
/// iPadOS and macOS — the audio/video routing is handled by LiveKit.
@MainActor
public final class CallSessionShared: ObservableObject {
    public static let shared = CallSessionShared()

    @Published public private(set) var activeSessionId: String?
    @Published public private(set) var roomState: String = "disconnected"
    @Published public private(set) var participants: [String] = []
    @Published public private(set) var errorMessage: String?

    /// Provided by the target so the shared session can talk to the right backend.
    public var api: DevicePushAPI?

    private var room: Room?
    private var roomMonitor: Task<Void, Never>?
    private var answeringSessionId: String?
    private var cancelledAnswerSessionId: String?

    public func connect(toSessionId sessionId: String) async {
        guard activeSessionId == nil, answeringSessionId == nil else { return }
        guard let api else {
            errorMessage = "Push API non configurata"
            return
        }
        answeringSessionId = sessionId
        errorMessage = nil
        defer {
            if answeringSessionId == sessionId { answeringSessionId = nil }
            if cancelledAnswerSessionId == sessionId { cancelledAnswerSessionId = nil }
        }
        do {
            guard let lk = try await api.answerIncomingCall(sessionId: sessionId) else {
                throw NSError(domain: "perx.push", code: -1,
                              userInfo: [NSLocalizedDescriptionKey: "LiveKit token non disponibile"])
            }
            // End can arrive from CallKit while the backend is awarding the
            // answer. Only end remotely once this device has won that race.
            if cancelledAnswerSessionId == sessionId {
                try? await api.acknowledgeSessionAction(sessionId: sessionId, actionType: "end")
                return
            }
            _ = await join(sessionId: sessionId, token: lk, isOutbound: false)
        } catch {
            self.errorMessage = (error as? LocalizedError)?.errorDescription ?? error.localizedDescription
            if activeSessionId == sessionId { await endActive() }
            #if canImport(CallKit) && !os(macOS)
            CallProviderShared.shared.endCall(forSession: sessionId)
            #endif
        }
    }

    public var canStartCall: Bool { activeSessionId == nil && answeringSessionId == nil }

    public func dismissError() { errorMessage = nil }

    public func isAnsweringOrConnected(sessionId: String) -> Bool {
        answeringSessionId == sessionId || activeSessionId == sessionId
    }

    public func connectOutbound(sessionId: String, token: PushLiveKitToken) async -> Bool {
        guard canStartCall else {
            try? await api?.acknowledgeSessionAction(sessionId: sessionId, actionType: "end")
            return false
        }
        errorMessage = nil
        return await join(sessionId: sessionId, token: token, isOutbound: true)
    }

    private func join(sessionId: String, token: PushLiveKitToken, isOutbound: Bool) async -> Bool {
        let room = Room()
        self.room = room
        activeSessionId = sessionId
        roomState = "connecting"
        do {
            try await room.connect(
                url: token.url,
                token: token.token,
                connectOptions: ConnectOptions(autoSubscribe: true),
                roomOptions: RoomOptions(adaptiveStream: true, dynacast: true)
            )
            guard self.room === room else {
                await room.disconnect()
                return false
            }
            guard try await room.localParticipant.setMicrophone(enabled: true) != nil else {
                throw NSError(domain: "perx.call", code: -1,
                              userInfo: [NSLocalizedDescriptionKey: "Microfono non disponibile"])
            }
        } catch {
            if self.room === room {
                errorMessage = error.localizedDescription
                await endActive()
            }
            return false
        }
        guard self.room === room else { return false }
        roomState = isOutbound ? "ringing" : "connecting"
        refreshParticipants()
        roomMonitor = Task {
            await self.monitor(room, isOutbound: isOutbound, isPSTN: token.isPSTN)
        }
        return true
    }

    private func monitor(_ room: Room, isOutbound: Bool, isPSTN: Bool) async {
        // LiveKit owns the SIP state after PerX has accepted an inbound PSTN
        // call. A local 30 s watchdog must not hang up a valid pending INVITE.
        let deadline = isPSTN && !isOutbound
            ? nil
            : ContinuousClock.now.advanced(by: .seconds(isOutbound ? 90 : 30))
        var hadRemote = false
        while self.room === room && !Task.isCancelled {
            let remote = room.remoteParticipants.values
            if room.connectionState == .disconnected || (hadRemote && remote.isEmpty) { break }
            hadRemote = hadRemote || !remote.isEmpty
            let connected = remote.contains { participant in
                if let status = participant.attributes["sip.callStatus"] {
                    return status == "active" || status == "automation"
                }
                return true
            }
            if connected, roomState != "connected" {
                roomState = "connected"
            } else if roomState != "connected", let deadline, ContinuousClock.now >= deadline {
                errorMessage = isOutbound ? "Nessuna risposta" : "La chiamata non si è connessa"
                break
            }
            refreshParticipants()
            do { try await Task.sleep(for: .milliseconds(500)) } catch { return }
        }
        if self.room === room {
            roomMonitor = nil
            await endActive()
        }
    }

    public func endActive() async {
        cancelledAnswerSessionId = answeringSessionId
        let sid = activeSessionId
        await disconnectInternal()
        if let sid, let api {
            _ = try? await api.acknowledgeSessionAction(sessionId: sid, actionType: "end")
            #if canImport(CallKit) && !os(macOS)
            CallProviderShared.shared.endCall(forSession: sid)
            #endif
        }
    }

    public func endFromCallKit(sessionId: String) async {
        if activeSessionId == sessionId {
            await endActive()
        } else if answeringSessionId == sessionId {
            cancelledAnswerSessionId = sessionId
        } else if activeSessionId == nil {
            try? await api?.acknowledgeSessionAction(sessionId: sessionId, actionType: "end")
        }
    }

    private func disconnectInternal() async {
        roomMonitor?.cancel()
        roomMonitor = nil
        let previousRoom = room
        room = nil
        activeSessionId = nil
        roomState = "disconnected"
        participants = []
        await previousRoom?.disconnect()
    }

    private func refreshParticipants() {
        guard let room = room else { participants = []; return }
        let names = room.remoteParticipants.values.map { rp in
            rp.name ?? rp.identity?.stringValue ?? "Partecipante"
        }.sorted()
        if names != participants { participants = names }
    }
}
