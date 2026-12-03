import SwiftUI
import Combine

struct CommunicationsView: View {
    @EnvironmentObject private var auth: AuthStore
    @StateObject private var vm = CallListViewModel()
    @ObservedObject private var store = CallLogStore.shared
    @ObservedObject private var session = CallSessionShared.shared
    @State private var now = Date()

    private let clock = Timer.publish(every: 15, on: .main, in: .common).autoconnect()

    /// Chiamate in arrivo vive, dal registro condiviso (stessa fonte della lista Chiamate).
    private var ringing: [CallLogEntry] {
        CallLogPresentation.ringing(
            store.entries,
            activeSessionId: session.activeSessionId,
            dismissed: vm.dismissed,
            now: now
        )
    }

    var body: some View {
        NavigationStack {
            List {
                if let ext = auth.myExtension, !ext.isEmpty {
                    Section {
                        HStack(spacing: 10) {
                            Image(systemName: "number.circle.fill")
                                .foregroundStyle(auth.myExtensionEnabled ? Color.accentColor : .secondary)
                                .font(.title3)
                            VStack(alignment: .leading, spacing: 1) {
                                Text("Tuo interno")
                                    .font(.caption)
                                    .foregroundStyle(.secondary)
                                Text(ext)
                                    .font(.headline.monospaced())
                            }
                            Spacer()
                            if !auth.myExtensionEnabled {
                                Text("non attivo")
                                    .font(.caption2.weight(.semibold))
                                    .padding(.horizontal, 6)
                                    .padding(.vertical, 2)
                                    .background(Color.orange.opacity(0.18), in: Capsule())
                                    .foregroundStyle(.orange)
                            }
                        }
                    }
                }
                Section {
                    NavigationLink {
                        CallListView()
                    } label: {
                        HStack {
                            Label("Chiamate", systemImage: "phone.fill")
                            Spacer()
                            if store.unseenMissedCount > 0 {
                                Text("\(store.unseenMissedCount)")
                                    .font(.caption.weight(.bold))
                                    .foregroundStyle(.white)
                                    .padding(.horizontal, 7)
                                    .padding(.vertical, 2)
                                    .background(Color.red, in: Capsule())
                                    .accessibilityLabel("\(store.unseenMissedCount) chiamate perse non viste")
                            }
                        }
                    }
                    NavigationLink {
                        EmailListView()
                    } label: {
                        Label("Email", systemImage: "envelope.fill")
                    }
                    NavigationLink {
                        ChatListView()
                    } label: {
                        Label("Messaggi", systemImage: "message.fill")
                    }
                }

                if !ringing.isEmpty {
                    Section("Chiamate in arrivo") {
                        ForEach(ringing) { call in
                            IncomingCallRow(
                                call: call,
                                onAnswer: {
                                    UINotificationFeedbackGenerator().notificationOccurred(.success)
                                    Task { await vm.answer(sessionId: call.id) }
                                },
                                onReject: {
                                    UINotificationFeedbackGenerator().notificationOccurred(.warning)
                                    Task { await vm.reject(sessionId: call.id) }
                                }
                            )
                        }
                    }
                }
            }
            .listStyle(.insetGrouped)
            .navigationTitle("Comunicazioni")
            .refreshable {
                await store.sync()
                await auth.refreshProfile()
            }
            .task {
                await store.sync()
                await auth.refreshProfile()
            }
            .onReceive(clock) { now = $0 }
            .alert("Errore", isPresented: Binding(
                get: { vm.errorMessage != nil },
                set: { if !$0 { vm.errorMessage = nil } }
            ), actions: {
                Button("OK") { vm.errorMessage = nil }
            }, message: {
                Text(vm.errorMessage ?? "")
            })
        }
    }
}
