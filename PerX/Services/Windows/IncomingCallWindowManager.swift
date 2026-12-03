import SwiftUI
import AppKit
import CoreData

/// Apre e gestisce la finestra flottante della chiamata in arrivo su macOS.
/// Viene richiamata da `IncomingCallPoller` (poll + eventi SSE) quando compare una nuova sessione.
/// Se un altro client risponde (o il chiamante riaggancia) la sessione sparisce da `/incoming`:
/// il poller chiama `dismiss(sessionId:)` e la finestra si chiude da sola.
@MainActor
final class IncomingCallWindowManager {
    static let shared = IncomingCallWindowManager()
    static let windowIdentifier = "IncomingCall"

    private var presentedSessionId: String?

    private init() {}

    func present(item: CommunicationIncomingCallItem) {
        // Non impilare due finestre di chiamata in arrivo
        guard !WindowManager.shared.isWindowOpen(identifier: Self.windowIdentifier) else { return }
        presentedSessionId = item.sessionId

        let config = WindowConfiguration(
            identifier: Self.windowIdentifier,
            title: "Chiamata in arrivo",
            minSize: CGSize(width: 300, height: 410),
            defaultSize: CGSize(width: 320, height: 430),
            isAlwaysOnTop: true,           // le chiamate in arrivo stanno sempre sopra
            styleMask: [.titled, .closable],
            onClose: { [weak self] in
                RingbackPlayer.shared.stop()
                self?.presentedSessionId = nil
            }
        )

        let content = IncomingCallWindowView(item: item) {
            IncomingCallWindowManager.shared.dismiss()
        }

        WindowManager.shared.openWindow(
            identifier: Self.windowIdentifier,
            content: content,
            configuration: config
        )
        positionTopRight()
    }

    func dismiss() {
        presentedSessionId = nil
        WindowManager.shared.closeWindow(identifier: Self.windowIdentifier)
    }

    /// Chiude la finestra solo se mostra proprio questa sessione (es. risposta da un altro client).
    func dismiss(sessionId: String) {
        guard presentedSessionId == sessionId else { return }
        dismiss()
    }

    private func positionTopRight() {
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.05) {
            guard let win = WindowManager.shared.getWindow(identifier: Self.windowIdentifier),
                  let screen = NSScreen.main else { return }
            let margin: CGFloat = 20
            let frame = screen.visibleFrame
            let winSize = win.frame.size
            win.setFrameOrigin(NSPoint(
                x: frame.maxX - winSize.width - margin,
                y: frame.maxY - winSize.height - margin
            ))
        }
    }
}

// MARK: - Incoming call view

struct IncomingCallWindowView: View {
    let item: CommunicationIncomingCallItem
    let onDismiss: () -> Void

    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var isBusy = false
    @State private var errorText: String?
    @State private var pulse = false

    private var isInternal: Bool {
        switch item.destinationType {
        case .some(.externalPhone): return false
        case .some: return true
        case .none: return item.transport == "livekit"
        }
    }

    private var callerTitle: String {
        let name = item.displayName?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        return name.isEmpty ? "Numero privato" : name
    }

    var body: some View {
        VStack(spacing: 18) {
            Spacer(minLength: 0)

            ZStack {
                Circle()
                    .fill(Color.green.opacity(0.14))
                    .frame(width: 96, height: 96)
                    .scaleEffect(pulse ? 1.22 : 1.0)
                    .opacity(pulse ? 0.0 : 1.0)
                Circle()
                    .fill(Color.green.opacity(0.18))
                    .frame(width: 76, height: 76)
                Image(systemName: isInternal ? "person.wave.2.fill" : "phone.fill")
                    .font(.system(size: 30, weight: .medium))
                    .foregroundStyle(.green)
                    .symbolRenderingMode(.hierarchical)
            }
            .accessibilityHidden(true)

            VStack(spacing: 5) {
                Text(callerTitle)
                    .font(.title2.weight(.semibold))
                    .multilineTextAlignment(.center)
                    .lineLimit(2)
                Label(isInternal ? "Chiamata interna PerX" : "Chiamata telefonica",
                      systemImage: isInternal ? "building.2" : "phone.arrow.down.left")
                    .font(.subheadline)
                    .foregroundStyle(.secondary)
                    .labelStyle(.titleAndIcon)
                if item.claimId != nil {
                    Label("Collegata a una pratica", systemImage: "folder")
                        .font(.caption)
                        .foregroundStyle(.blue)
                }
            }
            .accessibilityElement(children: .combine)

            if let errorText {
                Text(errorText)
                    .font(.caption)
                    .foregroundStyle(.orange)
                    .multilineTextAlignment(.center)
                    .padding(.horizontal, 6)
                    .transition(.opacity)
            }

            Spacer(minLength: 0)

            if item.claimId != nil {
                Button {
                    answer(openClaim: true)
                } label: {
                    Label("Rispondi e apri sinistro", systemImage: "folder.badge.person.crop")
                        .frame(maxWidth: .infinity)
                }
                .buttonStyle(.borderedProminent)
                .tint(.blue)
                .controlSize(.large)
                .disabled(isBusy)
            }

            HStack(spacing: 12) {
                Button(role: .destructive, action: reject) {
                    Label("Rifiuta", systemImage: "phone.down.fill")
                        .frame(maxWidth: .infinity)
                }
                .buttonStyle(.bordered)
                .tint(.red)
                .controlSize(.large)
                .disabled(isBusy)
                .keyboardShortcut(.cancelAction)

                Button(action: { answer(openClaim: false) }) {
                    HStack {
                        if isBusy { ProgressView().controlSize(.small) }
                        Label("Rispondi", systemImage: "phone.fill")
                    }
                    .frame(maxWidth: .infinity)
                }
                .buttonStyle(.borderedProminent)
                .tint(.green)
                .controlSize(.large)
                .disabled(isBusy)
                .keyboardShortcut(.defaultAction)
            }
        }
        .padding(20)
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(.regularMaterial)
        .animation(.easeInOut(duration: 0.2), value: errorText)
        .onAppear {
            RingbackPlayer.shared.start(incoming: true)
            guard !reduceMotion else { return }
            withAnimation(.easeOut(duration: 1.4).repeatForever(autoreverses: false)) { pulse = true }
        }
    }

    private func reject() {
        RingbackPlayer.shared.stop()
        let sessionId = item.sessionId
        Task {
            _ = try? await CommunicationStartService.shared.performNotificationAction(
                sessionId: sessionId,
                actionType: .end
            )
            CallLogStore.shared.requestSync()
        }
        onDismiss()
    }

    private func answer(openClaim: Bool) {
        isBusy = true
        errorText = nil
        Task {
            do {
                let result = try await CommunicationStartService.shared.performNotificationAction(
                    sessionId: item.sessionId,
                    actionType: .answer
                )
                RingbackPlayer.shared.stop()
                onDismiss()
                if openClaim { Self.openLinkedClaim(for: item) }
                if let token = result?.livekitToken {
                    CallWindowManager.shared.openCallWindow(
                        token: token,
                        displayName: item.displayName ?? "Chiamata PerX",
                        isIncoming: true
                    )
                }
                CallLogStore.shared.requestSync()
            } catch {
                isBusy = false
                if Self.isAlreadyHandled(error) {
                    // Un altro client ha gia' risposto (o il chiamante ha riagganciato).
                    errorText = "Chiamata gestita da un altro dispositivo"
                    RingbackPlayer.shared.stop()
                    CallLogStore.shared.requestSync()
                    try? await Task.sleep(nanoseconds: 1_500_000_000)
                    onDismiss()
                } else {
                    errorText = error.localizedDescription
                }
            }
        }
    }

    /// Apre il sinistro collegato alla chiamata (riferimento dal registro condiviso, altrimenti claim id).
    private static func openLinkedClaim(for item: CommunicationIncomingCallItem) {
        let reference = CallLogStore.shared.entries.first { $0.id == item.sessionId }?.claimReference
        var predicates: [NSPredicate] = []
        if let reference, !reference.isEmpty { predicates.append(NSPredicate(format: "riferimento == %@", reference)) }
        if let claimId = item.claimId, !claimId.isEmpty { predicates.append(NSPredicate(format: "riferimento == %@", claimId)) }
        guard !predicates.isEmpty else { return }
        let request = NSFetchRequest<Sinistro>(entityName: "Sinistro")
        request.predicate = NSCompoundPredicate(orPredicateWithSubpredicates: predicates)
        request.fetchLimit = 1
        let context = PersistenceController.shared.container.viewContext
        guard let sinistro = try? context.fetch(request).first else { return }
        AppState.shared.openSinistro(sinistro)
        AppState.shared.selectedView = "sinistri"
        NSApp.activate(ignoringOtherApps: true)
    }

    private static func isAlreadyHandled(_ error: Error) -> Bool {
        switch error as? HubClientError {
        case .notFound: return true
        case .httpError(let code), .httpErrorDetail(let code, _): return code == 409 || code == 410
        default: return false
        }
    }
}
