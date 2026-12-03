import SwiftUI
import Combine

// MARK: - ViewModel (azioni; lo storico viene da CallLogStore)

@MainActor
final class CallListViewModel: ObservableObject {
    @Published var isDialing = false
    @Published var errorMessage: String?
    /// Chiamate appena rifiutate/risposte da qui: spariscono subito dalla sezione "In arrivo"
    /// senza attendere il prossimo sync.
    @Published private(set) var dismissed: Set<String> = []

    func dial(_ target: LiteDialTarget, tenantId: String?) async -> Bool {
        let session = CallSessionShared.shared
        guard !isDialing, session.canStartCall else {
            if !session.canStartCall { errorMessage = "C’è già una chiamata in corso." }
            return false
        }
        isDialing = true
        defer { isDialing = false }
        let tid = tenantId ?? "default"
        let req = CommunicationStartRequestDTO(
            destination: .init(
                destination_type: target.destinationType,
                transport: target.transport,
                target_id: target.targetId,
                raw_value: target.rawValue,
                display_name: target.displayName,
                tenant_id: tid
            ),
            context: .init(claim_id: target.claimId, tenant_id: tid)
        )
        do {
            let resp: CommunicationStartResponseDTO = try await APIClient.shared.post(
                "/api/v1/communications/start",
                body: req
            )
            guard let token = resp.livekit_token else {
                try? await LitePushAPI.shared.acknowledgeSessionAction(sessionId: resp.session_id, actionType: "end")
                errorMessage = "La chiamata non ha ricevuto un token LiveKit."
                LiteCallLog.requestSync()
                return false
            }
            let started = await session.connectOutbound(
                sessionId: resp.session_id,
                token: PushLiveKitToken(token: token.token, url: token.livekit_url, roomName: token.room_name)
            )
            if !started { errorMessage = session.errorMessage ?? "C’è già una chiamata in corso." }
            LiteCallLog.requestSync(followUp: true)
            return started
        } catch {
            errorMessage = (error as? LocalizedError)?.errorDescription ?? error.localizedDescription
            return false
        }
    }

    func answer(sessionId: String) async {
        dismissed.insert(sessionId)
        await CallSessionShared.shared.connect(toSessionId: sessionId)
        LiteCallLog.requestSync(followUp: true)
    }

    func reject(sessionId: String) async {
        dismissed.insert(sessionId)
        try? await LitePushAPI.shared.acknowledgeSessionAction(sessionId: sessionId, actionType: "end")
        LiteCallLog.requestSync(followUp: true)
    }
}

// MARK: - Lista chiamate

struct CallListView: View {
    @EnvironmentObject private var auth: AuthStore
    @StateObject private var vm = CallListViewModel()
    @ObservedObject private var store = CallLogStore.shared
    @ObservedObject private var session = CallSessionShared.shared
    @State private var showDial = false
    @State private var filter: LiteCallFilter = .all
    @State private var now = Date()

    private let clock = Timer.publish(every: 15, on: .main, in: .common).autoconnect()

    private var ringing: [CallLogEntry] {
        CallLogPresentation.ringing(
            store.entries,
            activeSessionId: session.activeSessionId,
            dismissed: vm.dismissed,
            now: now
        )
    }

    private var groups: [CallLogPresentation.DayGroup] {
        let rows = CallLogPresentation.history(store.entries, excluding: Set(ringing.map(\.id)), filter: filter)
        return CallLogPresentation.dayGroups(rows)
    }

    var body: some View {
        List {
            if store.lastError != nil, !store.entries.isEmpty {
                offlineBanner
            }
            myExtensionSection
            if !ringing.isEmpty { incomingSection }
            filterSection
            historyContent
            footer
        }
        .listStyle(.insetGrouped)
        .navigationTitle("Chiamate")
        .navigationBarTitleDisplayMode(.large)
        .overlay(alignment: .bottomTrailing) { dialButton }
        .sheet(isPresented: $showDial) {
            DialerSheet { target in
                await vm.dial(target, tenantId: auth.tenantId)
            }
            .presentationDetents([.large])
        }
        .refreshable {
            await store.sync()
            await auth.refreshProfile()
        }
        .task {
            // Aprire la lista = aver visto le perse.
            store.markMissedSeen()
            await store.sync()
        }
        .onChange(of: store.unseenMissedCount) { _, count in
            if count > 0 { store.markMissedSeen() }
        }
        .onReceive(clock) { now = $0 }
        .alert("Errore", isPresented: Binding(
            get: { vm.errorMessage != nil },
            set: { if !$0 { vm.errorMessage = nil } }
        ), actions: {
            Button("OK") { vm.errorMessage = nil }
        }, message: { Text(vm.errorMessage ?? "") })
    }

    // MARK: Sezioni

    @ViewBuilder
    private var offlineBanner: some View {
        Section {
            HStack(spacing: 10) {
                Image(systemName: "wifi.exclamationmark").foregroundStyle(.orange)
                VStack(alignment: .leading, spacing: 2) {
                    Text("Impossibile aggiornare").font(.subheadline.weight(.semibold))
                    Text("Mostro l’ultimo elenco salvato.").font(.caption).foregroundStyle(.secondary)
                }
                Spacer()
                Button("Riprova") { store.requestSync() }
                    .font(.subheadline)
                    .buttonStyle(.borderless)
            }
        }
    }

    @ViewBuilder
    private var myExtensionSection: some View {
        if let ext = auth.myExtension, !ext.isEmpty {
            Section {
                HStack(spacing: 14) {
                    CallAvatar(systemName: "number", color: auth.myExtensionEnabled ? .accentColor : .secondary)
                    VStack(alignment: .leading, spacing: 2) {
                        Text("Tuo interno").font(.caption).foregroundStyle(.secondary)
                        HStack(spacing: 6) {
                            Text(ext).font(.title3.monospaced().weight(.bold))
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
                    Spacer()
                }
                .accessibilityElement(children: .combine)
            }
        }
    }

    private var incomingSection: some View {
        Section {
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
                .padding(.vertical, 2)
            }
        } header: {
            Label("In arrivo", systemImage: "phone.arrow.down.left.fill")
                .foregroundStyle(.green)
        }
        .transition(.opacity)
    }

    private var filterSection: some View {
        Section {
            Picker("Filtro chiamate", selection: $filter) {
                ForEach(LiteCallFilter.allCases) { f in
                    Text(f.title).tag(f)
                }
            }
            .pickerStyle(.segmented)
            .listRowBackground(Color.clear)
            .listRowInsets(EdgeInsets(top: 4, leading: 0, bottom: 4, trailing: 0))
        }
    }

    @ViewBuilder
    private var historyContent: some View {
        if !store.hasLoadedOnce {
            Section {
                if let error = store.lastError, !store.isSyncing {
                    CallEmptyState(
                        systemName: "exclamationmark.triangle",
                        title: "Chiamate non disponibili",
                        message: error,
                        actionTitle: "Riprova",
                        action: { store.requestSync() }
                    )
                } else {
                    HStack(spacing: 10) {
                        ProgressView()
                        Text("Caricamento chiamate…").foregroundStyle(.secondary)
                    }
                    .frame(maxWidth: .infinity)
                    .padding(.vertical, 24)
                }
            }
        } else if groups.isEmpty {
            Section {
                CallEmptyState(
                    systemName: filter == .missed ? "phone.badge.checkmark" : "phone.down",
                    title: emptyTitle,
                    message: filter == .all ? "Le chiamate ricevute e fatte da tutti i tuoi dispositivi compariranno qui." : nil
                )
            }
        } else {
            ForEach(groups) { group in
                Section {
                    ForEach(group.items) { call in
                        row(for: call)
                    }
                } header: {
                    Text(CallLogPresentation.dayTitle(group.day, now: now))
                }
            }
        }
    }

    @ViewBuilder
    private var footer: some View {
        if store.hasLoadedOnce, store.canLoadMore {
            Section {
                HStack {
                    Spacer()
                    ProgressView()
                    Spacer()
                }
                .listRowBackground(Color.clear)
                .task(id: store.entries.count) { await store.loadOlder() }
            }
        }
    }

    private var emptyTitle: String {
        switch filter {
        case .all: "Nessuna chiamata"
        case .missed: "Nessuna chiamata persa"
        case .inbound: "Nessuna chiamata ricevuta"
        case .outbound: "Nessuna chiamata effettuata"
        }
    }

    // MARK: Riga storico

    @ViewBuilder
    private func row(for call: CallLogEntry) -> some View {
        let target = CallLogPresentation.dialTarget(for: call)
        HistoryCallRow(call: call, onRedial: target.map { t in { redial(t) } })
            .swipeActions(edge: .leading, allowsFullSwipe: true) {
                if let target {
                    Button { redial(target) } label: { Label("Richiama", systemImage: "phone.fill") }
                        .tint(.green)
                }
            }
            .contextMenu {
                if let target {
                    Button { redial(target) } label: { Label("Richiama", systemImage: "phone") }
                }
                if let number = call.redialValue {
                    Button { UIPasteboard.general.string = number } label: {
                        Label("Copia numero", systemImage: "doc.on.doc")
                    }
                }
            }
    }

    private func redial(_ target: LiteDialTarget) {
        UIImpactFeedbackGenerator(style: .medium).impactOccurred()
        Task { _ = await vm.dial(target, tenantId: auth.tenantId) }
    }

    private var dialButton: some View {
        Button {
            UIImpactFeedbackGenerator(style: .light).impactOccurred()
            showDial = true
        } label: {
            Image(systemName: "phone.fill")
                .font(.title2.weight(.semibold))
                .foregroundStyle(.white)
                .frame(width: 60, height: 60)
                .background(Color.green.gradient, in: Circle())
                .shadow(color: .black.opacity(0.18), radius: 8, x: 0, y: 4)
        }
        .padding(.trailing, 20)
        .padding(.bottom, 24)
        .accessibilityLabel("Nuova chiamata")
    }
}
