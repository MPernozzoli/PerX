import SwiftUI

struct CommunicationLiveKitCallView: View {
    let token: CommunicationLiveKitToken
    let displayName: String
    var onHangup: () -> Void

    var body: some View {
        CommunicationLiveKitStage(token: token, displayName: displayName, onHangup: onHangup)
            .frame(minWidth: 360, minHeight: 280)
    }
}

#if canImport(LiveKit)
import LiveKit

private struct CommunicationLiveKitStage: View {
    let token: CommunicationLiveKitToken
    let displayName: String
    var onHangup: () -> Void

    @StateObject private var room = Room()
    @State private var connectionState = "Connessione..."
    @State private var muted = false

    var body: some View {
        VStack(spacing: 18) {
            Image(systemName: "phone.connection.fill")
                .font(.system(size: 56))
                .foregroundStyle(.green)

            VStack(spacing: 4) {
                Text(displayName)
                    .font(.title2.bold())
                Text(connectionState)
                    .font(.subheadline)
                    .foregroundStyle(.secondary)
                Text(token.roomName)
                    .font(.caption2)
                    .foregroundStyle(.tertiary)
            }

            HStack(spacing: 14) {
                Button {
                    muted.toggle()
                    Task { try? await room.localParticipant.setMicrophone(enabled: !muted) }
                } label: {
                    Label(muted ? "Riattiva" : "Mute", systemImage: muted ? "mic.slash.fill" : "mic.fill")
                }
                .buttonStyle(.bordered)

                Button(role: .destructive) {
                    Task { await room.disconnect() }
                    onHangup()
                } label: {
                    Label("Termina", systemImage: "phone.down.fill")
                }
                .buttonStyle(.borderedProminent)
            }
        }
        .padding(28)
        .task {
            do {
                try await room.connect(url: token.livekitUrl, token: token.token,
                                       connectOptions: ConnectOptions(autoSubscribe: true))
                guard try await room.localParticipant.setMicrophone(enabled: true) != nil else {
                    connectionState = "Microfono non disponibile"
                    await room.disconnect()
                    return
                }
                // Wait for at least one remote participant to confirm the call is live,
                // then watch for them leaving (other party hung up).
                var hadRemote = false
                while !Task.isCancelled, room.connectionState != .disconnected {
                    let participants = room.remoteParticipants.values
                    let hasRemote = !participants.isEmpty
                    let hasConnectedRemote = participants.contains { participant in
                        guard let status = participant.attributes["sip.callStatus"] else { return true }
                        return status == "active" || status == "automation"
                    }
                    if hasRemote { hadRemote = true }
                    if hadRemote && !hasRemote {
                        // Remote participant was present and just left → hang up our side
                        Task { await room.disconnect() }
                        onHangup()
                        return
                    }
                    connectionState = hasConnectedRemote ? "In chiamata PerX" : "Connessione alla chiamata…"
                    try await Task.sleep(for: .milliseconds(500))
                }
                // Room disconnected externally
                if !Task.isCancelled { onHangup() }
            } catch is CancellationError {
                return
            } catch {
                connectionState = "Connessione o microfono non disponibili"
                await room.disconnect()
                print("[Communication] LiveKit connect failed: \(error)")
            }
        }
        .onDisappear {
            Task { await room.disconnect() }
        }
    }
}
#else
private struct CommunicationLiveKitStage: View {
    let token: CommunicationLiveKitToken
    let displayName: String
    var onHangup: () -> Void

    var body: some View {
        VStack(spacing: 12) {
            Image(systemName: "phone.connection")
                .font(.system(size: 48))
                .foregroundStyle(.tint)
            Text("LiveKit non disponibile per questo target")
                .font(.headline)
            Text(token.roomName)
                .font(.caption)
                .foregroundStyle(.secondary)
            Button("Chiudi", action: onHangup)
        }
        .padding()
    }
}
#endif
