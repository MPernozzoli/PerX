import SwiftUI

struct ActiveCallBanner: View {
    @ObservedObject private var session = CallSessionShared.shared
    @ObservedObject private var callLog = CallLogStore.shared

    /// Nome dell'interlocutore, se il registro condiviso conosce gia la sessione.
    private var counterpart: String? {
        guard let id = session.activeSessionId else { return nil }
        return callLog.entries.first { $0.id == id }?.title
    }

    var body: some View {
        if session.activeSessionId != nil {
            HStack(spacing: 10) {
                Image(systemName: "waveform.circle.fill")
                    .foregroundStyle(.white)
                    .font(.title3)
                VStack(alignment: .leading, spacing: 1) {
                    Text(statusTitle).font(.caption.bold()).foregroundStyle(.white)
                    if let counterpart {
                        Text(counterpart).font(.caption2).foregroundStyle(.white.opacity(0.85)).lineLimit(1)
                    }
                }
                Spacer()
                Button {
                    Task { await session.endActive() }
                } label: {
                    Image(systemName: "phone.down.fill")
                        .foregroundStyle(.white)
                        .padding(8)
                        .background(Color.red)
                        .clipShape(Circle())
                }
                .accessibilityLabel("Termina chiamata")
            }
            .padding(.horizontal, 12)
            .padding(.vertical, 8)
            .background(Color.green.gradient)
            .clipShape(RoundedRectangle(cornerRadius: 12))
            .padding(.horizontal, 8)
            .padding(.bottom, 2)
        }
    }

    private var statusTitle: String {
        switch session.roomState {
        case "connected": "Chiamata in corso"
        case "ringing": "In attesa di risposta…"
        default: "Connessione alla chiamata…"
        }
    }
}
