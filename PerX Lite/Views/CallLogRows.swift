import SwiftUI

// MARK: - Righe condivise tra CallListView e CommunicationsView

/// Cerchio con icona SF Symbol tinto col tono semantico.
struct CallAvatar: View {
    let systemName: String
    let color: Color
    var body: some View {
        ZStack {
            Circle().fill(color.opacity(0.15))
            Image(systemName: systemName)
                .font(.callout.weight(.semibold))
                .foregroundStyle(color)
        }
        .frame(width: 40, height: 40)
        .accessibilityHidden(true)
    }
}

/// Chiamata in arrivo ancora viva (ringing): Rispondi / Rifiuta.
struct IncomingCallRow: View {
    let call: CallLogEntry
    let onAnswer: () -> Void
    let onReject: () -> Void

    var body: some View {
        HStack(spacing: 12) {
            HStack(spacing: 12) {
                CallAvatar(systemName: "phone.arrow.down.left.fill", color: .green)
                VStack(alignment: .leading, spacing: 2) {
                    Text(call.title)
                        .font(.headline)
                        .lineLimit(1)
                    Text(detail)
                        .font(.caption)
                        .foregroundStyle(.secondary)
                        .lineLimit(1)
                }
            }
            .accessibilityElement(children: .combine)

            Spacer(minLength: 8)

            HStack(spacing: 10) {
                Button(action: onReject) {
                    Image(systemName: "phone.down.fill")
                        .font(.callout.weight(.semibold))
                        .foregroundStyle(.white)
                        .frame(width: 38, height: 38)
                        .background(Color.red, in: Circle())
                }
                .buttonStyle(.plain)
                .accessibilityLabel("Rifiuta chiamata da \(call.title)")

                Button(action: onAnswer) {
                    Image(systemName: "phone.fill")
                        .font(.callout.weight(.semibold))
                        .foregroundStyle(.white)
                        .frame(width: 38, height: 38)
                        .background(Color.green, in: Circle())
                }
                .buttonStyle(.plain)
                .accessibilityLabel("Rispondi a \(call.title)")
            }
        }
    }

    private var detail: String {
        var parts = ["Chiamata in arrivo"]
        if let claim = CallLogPresentation.claimLabel(call) { parts.append(claim) }
        else if call.isInternal { parts.append("Interna") }
        return parts.joined(separator: " · ")
    }
}

/// Riga dello storico: icona per direzione/esito, nome, esito · durata · pratica, orario.
struct HistoryCallRow: View {
    let call: CallLogEntry
    let onRedial: (() -> Void)?

    var body: some View {
        let tone = CallLogPresentation.tone(call)
        HStack(spacing: 12) {
            HStack(spacing: 12) {
                CallAvatar(systemName: CallLogPresentation.iconName(call), color: tone.color)
                VStack(alignment: .leading, spacing: 2) {
                    Text(call.title)
                        .font(.body.weight(.semibold))
                        .foregroundStyle(tone == .missed ? Color.red : Color.primary)
                        .lineLimit(1)
                    Text(CallLogPresentation.subtitle(call))
                        .font(.caption)
                        .foregroundStyle(.secondary)
                        .lineLimit(2)
                    if let insured = call.insuredName, !insured.isEmpty {
                        Text(insured)
                            .font(.caption2)
                            .foregroundStyle(.tertiary)
                            .lineLimit(1)
                    }
                }
                Spacer(minLength: 4)
                Text(call.createdAt, style: .time)
                    .font(.caption.monospacedDigit())
                    .foregroundStyle(.secondary)
            }
            .accessibilityElement(children: .combine)

            if let onRedial {
                Button(action: onRedial) {
                    Image(systemName: "phone.fill")
                        .font(.footnote.weight(.semibold))
                        .foregroundStyle(Color.green)
                        .frame(width: 34, height: 34)
                        .background(Color.green.opacity(0.14), in: Circle())
                }
                .buttonStyle(.plain)
                .accessibilityLabel("Richiama \(call.title)")
            }
        }
        .contentShape(Rectangle())
    }
}

/// Stato vuoto / errore centrato con SF Symbol.
struct CallEmptyState: View {
    let systemName: String
    let title: String
    var message: String?
    var actionTitle: String?
    var action: (() -> Void)?

    var body: some View {
        VStack(spacing: 10) {
            Image(systemName: systemName)
                .font(.system(size: 38))
                .foregroundStyle(.tertiary)
                .accessibilityHidden(true)
            Text(title).font(.headline)
            if let message {
                Text(message)
                    .font(.subheadline)
                    .foregroundStyle(.secondary)
                    .multilineTextAlignment(.center)
            }
            if let actionTitle, let action {
                Button(actionTitle, action: action)
                    .buttonStyle(.bordered)
                    .padding(.top, 4)
            }
        }
        .frame(maxWidth: .infinity)
        .padding(.vertical, 28)
        .padding(.horizontal, 16)
    }
}
