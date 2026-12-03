import SwiftUI
#if os(macOS)
import AppKit
#else
import UIKit
#endif

/// Vista Telefono condivisa (Mac + iPad): registro chiamate sincronizzato dal backend (`CallLogStore`),
/// dialer e suggerimenti tenant/utente (`ContactSuggestionsClient`). Nessun dato locale/fittizio.
struct TelefonoCommunicationView: View {
    @ObservedObject private var store = CallLogStore.shared

    @State private var selectedFilter: CallLogFilter = .recenti
    @State private var searchText = ""
    @State private var resolution = CommunicationResolution(selected: nil, candidates: [], isAmbiguous: false)
    @State private var callState: CommunicationCallState = .pending
    @State private var activeCall: CommunicationCallLogItem?
    @State private var activeLiveKitToken: CommunicationLiveKitToken?
    @State private var errorMessage: String?
    @State private var showKeypad = false
    @State private var directory: [ContactSuggestionItem] = []
    @State private var suggestionItems: [ContactSuggestionItem] = []
    @State private var isLoadingSuggestions = false
    @State private var suggestionsLoaded = false
    @FocusState private var searchFocused: Bool

    private var isTouchIdiom: Bool {
        #if os(macOS)
        return false
        #else
        return true
        #endif
    }

    private let resolverOverride: CommunicationDestinationResolving?
    private let context: CommunicationContext
    private let myExtension: String?
    private let myExtensionEnabled: Bool
    private let onOpenClaim: ((_ claimId: String?, _ reference: String?) -> Void)?

    init(
        resolver: CommunicationDestinationResolving? = nil,
        context: CommunicationContext = CommunicationContext(tenantId: "default", claimId: nil, claimReference: nil, source: "telefono-ui"),
        myExtension: String? = nil,
        myExtensionEnabled: Bool = true,
        onOpenClaim: ((_ claimId: String?, _ reference: String?) -> Void)? = nil
    ) {
        self.resolverOverride = resolver
        self.context = context
        self.myExtension = myExtension
        self.myExtensionEnabled = myExtensionEnabled
        self.onOpenClaim = onOpenClaim
    }

    private var resolver: CommunicationDestinationResolving {
        resolverOverride ?? CommunicationDestinationResolver(directory: directory, tenantId: context.tenantId)
    }

    var body: some View {
        HStack(spacing: 0) {
            callList
                .frame(minWidth: 300, idealWidth: 360, maxWidth: 420)

            Divider()

            VStack(spacing: 0) {
                header
                Divider()
                dialerAndContacts
            }
        }
        .navigationTitle("Telefono")
        .onChange(of: searchText) { _, newValue in
            resolve(newValue)
        }
        .onChange(of: directory) { _, _ in
            if !searchText.isEmpty { resolve(searchText) }
        }
        .onChange(of: callState) { _, newState in
            switch newState {
            case .ringing:
                RingbackPlayer.shared.start()
            case .active, .failed, .completed:
                RingbackPlayer.shared.stop()
            default:
                break
            }
        }
        .onChange(of: selectedFilter) { _, newValue in
            if newValue == .perse { store.markMissedSeen() }
        }
        .task(id: searchText) {
            await loadSuggestions(for: searchText)
        }
        .onAppear {
            store.requestSync()
            if selectedFilter == .perse { store.markMissedSeen() }
        }
        .onDisappear {
            RingbackPlayer.shared.stop()
        }
        // macOS: open in floating window; iOS/iPadOS: keep modal sheet
        .onChange(of: activeLiveKitToken) { _, token in
            #if os(macOS)
            if let token {
                CallWindowManager.shared.openCallWindow(
                    token: token,
                    displayName: activeCall?.displayName ?? "Chiamata PerX"
                )
                activeLiveKitToken = nil
            }
            #endif
        }
        .sheet(item: $activeLiveKitToken) { token in
            CommunicationLiveKitCallView(token: token, displayName: activeCall?.displayName ?? "Chiamata PerX") {
                let sid = token.sessionId
                activeLiveKitToken = nil
                callState = .completed
                Task {
                    _ = try? await CommunicationStartService.shared.performNotificationAction(
                        sessionId: sid,
                        actionType: .end
                    )
                    store.requestSync()
                }
            }
        }
        .alert("Errore chiamata", isPresented: Binding(
            get: { errorMessage != nil },
            set: { if !$0 { errorMessage = nil } }
        )) {
            Button("OK", role: .cancel) {}
        } message: {
            Text(errorMessage ?? "")
        }
    }

    // MARK: - Registro chiamate

    /// Voci del registro; nella vista di una singola pratica restano solo quelle collegate.
    private var scopedEntries: [CallLogEntry] {
        guard let reference = context.claimReference, !reference.isEmpty else { return store.entries }
        return store.entries.filter { CallLogPresentation.belongs($0, toClaimReference: reference) }
    }

    private var filteredCalls: [CallLogEntry] {
        scopedEntries.filter { selectedFilter.matches($0) }
    }

    private var missedBadge: Int {
        scopedEntries.isEmpty ? 0 : min(store.unseenMissedCount, 99)
    }

    private var callList: some View {
        VStack(spacing: 0) {
            Picker("Filtro chiamate", selection: $selectedFilter) {
                ForEach(CallLogFilter.allCases) { filter in
                    if filter == .perse, missedBadge > 0 {
                        Text("Perse (\(missedBadge))").tag(filter)
                    } else {
                        Text(filter.rawValue).tag(filter)
                    }
                }
            }
            .labelsHidden()
            .pickerStyle(.segmented)
            .padding(.horizontal, 14)
            .padding(.vertical, 10)

            if store.lastError != nil, !store.entries.isEmpty {
                offlineBanner
            }

            Divider()

            callListContent
        }
    }

    private var offlineBanner: some View {
        HStack(spacing: 8) {
            Image(systemName: "icloud.slash")
                .foregroundStyle(.orange)
            Text("Offline: mostro le ultime chiamate salvate")
                .font(.caption)
                .foregroundStyle(.secondary)
            Spacer()
            Button("Riprova") { store.requestSync() }
                .font(.caption)
                .buttonStyle(.borderless)
        }
        .padding(.horizontal, 14)
        .padding(.vertical, 6)
        .background(Color.orange.opacity(0.1))
        .accessibilityElement(children: .combine)
    }

    @ViewBuilder
    private var callListContent: some View {
        if !store.hasLoadedOnce && store.entries.isEmpty {
            if let error = store.lastError {
                ContentUnavailableView {
                    Label("Registro non disponibile", systemImage: "wifi.exclamationmark")
                } description: {
                    Text(error)
                } actions: {
                    Button("Riprova") { store.requestSync() }
                        .buttonStyle(.borderedProminent)
                }
            } else {
                VStack(spacing: 10) {
                    ProgressView()
                    Text("Carico le chiamate...")
                        .font(.callout)
                        .foregroundStyle(.secondary)
                }
                .frame(maxWidth: .infinity, maxHeight: .infinity)
            }
        } else if filteredCalls.isEmpty {
            ContentUnavailableView(
                selectedFilter.emptyTitle,
                systemImage: selectedFilter == .perse ? "phone.badge.checkmark" : "phone",
                description: Text(selectedFilter == .recenti
                    ? "Le chiamate ricevute e fatte da tutti i tuoi dispositivi appariranno qui."
                    : "Nessuna voce corrisponde a questo filtro.")
            )
        } else {
            List {
                ForEach(filteredCalls) { call in
                    callRow(call)
                        .listRowSeparator(.visible)
                }
                if store.canLoadMore {
                    HStack {
                        Spacer()
                        Button("Carica chiamate precedenti") {
                            Task { await store.loadOlder() }
                        }
                        .buttonStyle(.borderless)
                        Spacer()
                    }
                    .listRowSeparator(.hidden)
                }
            }
            .listStyle(.plain)
            .refreshable { await store.sync() }
        }
    }

    private func callRow(_ call: CallLogEntry) -> some View {
        let tint = rowTint(call)
        return HStack(spacing: 12) {
            Image(systemName: callIcon(call))
                .font(.system(size: 14, weight: .semibold))
                .foregroundStyle(tint)
                .frame(width: 30, height: 30)
                .background(tint.opacity(0.12), in: Circle())
                .accessibilityHidden(true)

            VStack(alignment: .leading, spacing: 3) {
                HStack(spacing: 5) {
                    Text(call.title)
                        .font(.subheadline.weight(call.isMissed ? .bold : .semibold))
                        .foregroundStyle(call.isMissed ? Color.red : Color.primary)
                        .lineLimit(1)
                    if call.isInternal {
                        Text("PerX")
                            .font(.system(size: 9, weight: .semibold))
                            .padding(.horizontal, 4)
                            .padding(.vertical, 1)
                            .background(Color.accentColor.opacity(0.15), in: Capsule())
                            .foregroundStyle(Color.accentColor)
                    }
                }
                Text(subtitle(for: call))
                    .font(.caption)
                    .foregroundStyle(.secondary)
                    .lineLimit(1)
                if let reference = call.claimNumber ?? call.claimReference {
                    claimBadge(reference: reference, status: call.claimStatus, insured: call.insuredName)
                }
            }

            Spacer(minLength: 4)

            VStack(alignment: .trailing, spacing: 3) {
                Text(timeLabel(call.startedAt ?? call.createdAt))
                    .font(.caption)
                    .foregroundStyle(.secondary)
                if call.isLive {
                    Text(call.outcome == .active ? "In corso" : "Squilla")
                        .font(.caption2.weight(.semibold))
                        .foregroundStyle(.green)
                } else if let duration = CallLogPresentation.durationText(call.durationSeconds) {
                    Text(duration)
                        .font(.caption2)
                        .foregroundStyle(.tertiary)
                }
            }

            Button {
                Task { await redial(call) }
            } label: {
                Image(systemName: "phone.fill")
                    .font(.system(size: 12))
            }
            .buttonStyle(.borderless)
            .foregroundStyle(Color.accentColor)
            .help("Richiama")
            .disabled(call.redialValue == nil && !call.isInternal)
            .accessibilityLabel("Richiama \(call.title)")
        }
        .padding(.vertical, 4)
        .contentShape(Rectangle())
        .onTapGesture(count: 2) { Task { await redial(call) } }
        .contextMenu {
            Button { Task { await redial(call) } } label: { Label("Richiama", systemImage: "phone") }
                .disabled(call.redialValue == nil)
            if let number = call.redialValue {
                Button { copyToPasteboard(number) } label: { Label("Copia numero", systemImage: "doc.on.doc") }
            }
            if call.claimId != nil || call.claimReference != nil, onOpenClaim != nil {
                Button { onOpenClaim?(call.claimId, call.claimNumber ?? call.claimReference) } label: {
                    Label("Apri sinistro", systemImage: "folder")
                }
            }
        }
        .accessibilityElement(children: .combine)
    }

    private func subtitle(for call: CallLogEntry) -> String {
        var parts = [CallLogPresentation.outcomeLabel(call)]
        if let number = call.counterpartNumber, !number.isEmpty,
           call.counterpartName?.isEmpty == false, number != call.counterpartName {
            parts.append(number)
        }
        return parts.joined(separator: " - ")
    }

    private func rowTint(_ call: CallLogEntry) -> Color {
        switch call.outcome {
        case .missed where call.direction == .inbound: return .red
        case .failed, .rejected: return .orange
        case .handledElsewhere: return .indigo
        case .ringing, .active: return .green
        default: return call.direction == .outbound ? Color.accentColor : .secondary
        }
    }

    private func callIcon(_ call: CallLogEntry) -> String {
        switch call.outcome {
        case .handledElsewhere: return "person.crop.circle.badge.checkmark"
        case .failed: return "phone.down"
        case .rejected: return "phone.down.fill"
        case .ringing, .active: return "phone.fill"
        default:
            if call.isMissed { return "phone.arrow.down.left" }
            return call.direction == .inbound ? "phone.arrow.down.left" : "phone.arrow.up.right"
        }
    }

    private func timeLabel(_ date: Date) -> String {
        let calendar = Calendar.current
        if calendar.isDateInToday(date) {
            return date.formatted(date: .omitted, time: .shortened)
        }
        if calendar.isDateInYesterday(date) { return "Ieri" }
        if let days = calendar.dateComponents([.day], from: date, to: Date()).day, days < 7 {
            return date.formatted(.dateTime.weekday(.abbreviated))
        }
        return date.formatted(date: .numeric, time: .omitted)
    }

    private func claimBadge(reference: String, status: String?, insured: String?) -> some View {
        let presentation = CommunicationClaimStatusPresentation(status: status)
        return HStack(spacing: 4) {
            Image(systemName: presentation.icon)
            Text("Sinistro \(reference)")
            if let insured, !insured.isEmpty {
                Text("- \(insured)").foregroundStyle(.secondary)
            }
        }
        .font(.caption2)
        .foregroundStyle(presentation.color)
        .lineLimit(1)
    }

    // MARK: - Header

    @ViewBuilder
    private var myExtensionBanner: some View {
        if let myExtension, !myExtension.isEmpty {
            HStack(spacing: 8) {
                Image(systemName: myExtensionEnabled ? "number.circle.fill" : "number.circle")
                    .foregroundStyle(myExtensionEnabled ? Color.accentColor : .secondary)
                Text("Tuo interno:")
                    .font(.caption)
                    .foregroundStyle(.secondary)
                Text(myExtension)
                    .font(.caption.monospaced().weight(.semibold))
                    .padding(.horizontal, 6)
                    .padding(.vertical, 2)
                    .background(Color.accentColor.opacity(0.12))
                    .clipShape(RoundedRectangle(cornerRadius: 4))
                if !myExtensionEnabled {
                    Text("non attivo")
                        .font(.caption2)
                        .foregroundStyle(.orange)
                }
                Spacer()
            }
        }
    }

    private var header: some View {
        VStack(alignment: .leading, spacing: 10) {
            myExtensionBanner
            HStack(spacing: 12) {
                Image(systemName: activeCall == nil ? "phone.circle.fill" : "phone.connection.fill")
                    .font(.system(size: 36))
                    .foregroundStyle(activeCall == nil ? Color.accentColor : .green)
                    .symbolEffect(.pulse, isActive: callState == .ringing)

                VStack(alignment: .leading, spacing: 4) {
                    Text(activeCall?.displayName ?? "Pronto per chiamare")
                        .font(.title3.bold())
                    Text(statusText)
                        .font(.subheadline)
                        .foregroundStyle(.secondary)
                }

                Spacer()

                if let activeCall, activeCall.effectiveClaimId != nil, let onOpenClaim {
                    Button {
                        onOpenClaim(activeCall.effectiveClaimId, activeCall.claimReference)
                    } label: {
                        Label("Apri sinistro", systemImage: "folder")
                    }
                }
            }

            if let selected = resolution.selected {
                Label("\(selected.displayName) - \(selected.transportLabel)", systemImage: icon(for: selected.destinationType))
                    .font(.callout)
                    .foregroundStyle(.secondary)
            } else if resolution.isAmbiguous {
                Label("Destinazione ambigua: scegli una candidata", systemImage: "questionmark.circle")
                    .font(.callout)
                    .foregroundStyle(.orange)
            }
        }
        .padding()
    }

    // MARK: - Dialer e contatti

    private var dialerAndContacts: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 18) {
                dialInputRow
                    .padding(.top)

                if isTouchIdiom || showKeypad {
                    keypad
                }

                if !resolution.candidates.isEmpty {
                    sectionTitle("Destinazioni risolte")
                    LazyVGrid(columns: [GridItem(.adaptive(minimum: 220), spacing: 10)], spacing: 10) {
                        ForEach(resolution.candidates) { destination in
                            destinationCard(destination)
                        }
                    }
                }

                suggestionSections
            }
            .padding(.horizontal)
            .padding(.bottom)
        }
    }

    private var groupedSuggestions: [(ContactSection, [ContactSuggestionItem])] {
        let order: [ContactSection] = [.recent, .team, .rubrica, .claim]
        return order.compactMap { section in
            let items = suggestionItems.filter { $0.section == section }
            return items.isEmpty ? nil : (section, items)
        }
    }

    @ViewBuilder
    private var suggestionSections: some View {
        if groupedSuggestions.isEmpty {
            if isLoadingSuggestions && !suggestionsLoaded {
                HStack(spacing: 8) {
                    ProgressView().controlSize(.small)
                    Text("Carico i contatti...").font(.callout).foregroundStyle(.secondary)
                }
                .padding(.top, 8)
            } else {
                ContentUnavailableView(
                    searchText.isEmpty ? "Nessun contatto" : "Nessun risultato",
                    systemImage: "person.crop.circle.badge.questionmark",
                    description: Text(searchText.isEmpty
                        ? "Recenti, colleghi, rubrica e pratiche assegnate compariranno qui."
                        : "Nessun contatto corrisponde a \"\(searchText)\". Puoi comunque chiamare il numero digitato.")
                )
                .frame(maxWidth: .infinity)
            }
        } else {
            ForEach(groupedSuggestions, id: \.0) { section, items in
                sectionTitle(title(for: section), systemImage: symbol(for: section))
                contactGrid(items)
            }
        }
    }

    private func title(for section: ContactSection) -> String {
        switch section {
        case .recent: return "Recenti"
        case .team: return "Colleghi"
        case .rubrica: return "Rubrica"
        case .claim: return "Pratiche assegnate"
        }
    }

    private func symbol(for section: ContactSection) -> String {
        switch section {
        case .recent: return "clock"
        case .team: return "person.2"
        case .rubrica: return "book.closed"
        case .claim: return "folder"
        }
    }

    private var dialInputRow: some View {
        HStack(spacing: 10) {
            Image(systemName: "magnifyingglass")
                .foregroundStyle(.secondary)
            TextField("Numero, interno, contatto o link", text: $searchText)
                .textFieldStyle(.plain)
                .focused($searchFocused)
                #if os(macOS)
                .onSubmit {
                    Task { await callSelectedDestination() }
                }
                #endif

            if isLoadingSuggestions {
                ProgressView().controlSize(.small)
            }

            if !searchText.isEmpty {
                Button {
                    searchText = ""
                    resolution = CommunicationResolution(selected: nil, candidates: [], isAmbiguous: false)
                } label: {
                    Image(systemName: "xmark.circle.fill")
                        .foregroundStyle(.tertiary)
                }
                .buttonStyle(.plain)
                .accessibilityLabel("Cancella")
            }

            if !isTouchIdiom {
                Button {
                    showKeypad.toggle()
                } label: {
                    Image(systemName: showKeypad ? "circle.grid.3x3.fill" : "circle.grid.3x3")
                        .foregroundStyle(showKeypad ? Color.accentColor : .secondary)
                }
                .buttonStyle(.plain)
                .help(showKeypad ? "Nascondi tastierino" : "Mostra tastierino")
            }

            Button {
                Task { await callSelectedDestination() }
            } label: {
                Label("Chiama", systemImage: "phone.fill")
                    .labelStyle(.titleAndIcon)
            }
            .buttonStyle(.borderedProminent)
            .controlSize(.regular)
            .disabled(callableDestination == nil || callState == .ringing)
            .keyboardShortcut(.return, modifiers: [.command])
        }
        .padding(.horizontal, 12)
        .padding(.vertical, 8)
        .background(Color.secondary.opacity(0.08))
        .clipShape(RoundedRectangle(cornerRadius: 10))
    }

    private var keypad: some View {
        let buttonSize: CGFloat = isTouchIdiom ? 56 : 38
        let buttonFont: Font = isTouchIdiom ? .title2.bold() : .body.weight(.semibold)
        let spacing: CGFloat = isTouchIdiom ? 10 : 6

        return VStack(spacing: spacing) {
            LazyVGrid(columns: Array(repeating: GridItem(.flexible(), spacing: spacing), count: 3), spacing: spacing) {
                ForEach(["1", "2", "3", "4", "5", "6", "7", "8", "9", "+", "0", "#"], id: \.self) { value in
                    Button {
                        searchText.append(value)
                    } label: {
                        Text(value)
                            .font(buttonFont)
                            .frame(maxWidth: .infinity, minHeight: buttonSize)
                    }
                    .buttonStyle(.bordered)
                }
            }
            .frame(maxWidth: isTouchIdiom ? .infinity : 320, alignment: .leading)
        }
    }

    private func contactGrid(_ contacts: [ContactSuggestionItem]) -> some View {
        LazyVGrid(columns: [GridItem(.adaptive(minimum: 230), spacing: 10)], spacing: 10) {
            ForEach(contacts) { contact in
                HStack(spacing: 10) {
                    Button {
                        select(contact)
                    } label: {
                        HStack(spacing: 10) {
                            Image(systemName: icon(for: CallLogPresentation.destinationType(forHint: contact.destinationTypeHint)))
                                .frame(width: 28)
                                .foregroundStyle(Color.accentColor)
                            VStack(alignment: .leading, spacing: 2) {
                                Text(contact.displayName).font(.subheadline.bold()).lineLimit(1)
                                if !contact.detail.isEmpty {
                                    Text(contact.detail).font(.caption).foregroundStyle(.secondary).lineLimit(1)
                                }
                                if let claimReference = contact.claimReference {
                                    Text("Sinistro \(claimReference)").font(.caption2).foregroundStyle(.blue)
                                }
                            }
                            Spacer(minLength: 0)
                        }
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)

                    Button {
                        Task { await startCall(to: CallLogPresentation.destination(for: contact, tenantId: context.tenantId)) }
                    } label: {
                        Image(systemName: "phone.fill")
                    }
                    .buttonStyle(.borderless)
                    .foregroundStyle(Color.accentColor)
                    .help("Chiama \(contact.displayName)")
                    .accessibilityLabel("Chiama \(contact.displayName)")
                }
                .padding(10)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(Color.secondary.opacity(0.08))
                .clipShape(RoundedRectangle(cornerRadius: 8))
            }
        }
    }

    private func destinationCard(_ destination: CommunicationDestination) -> some View {
        Button {
            resolution = CommunicationResolution(selected: destination, candidates: resolution.candidates, isAmbiguous: false)
        } label: {
            VStack(alignment: .leading, spacing: 6) {
                HStack {
                    Image(systemName: icon(for: destination.destinationType))
                    Text(destination.displayName).font(.subheadline.bold())
                    Spacer()
                }
                Text(destination.transportLabel)
                    .font(.caption)
                    .foregroundStyle(.secondary)
                if destination.contextClaimId != nil {
                    Label("Contesto sinistro collegato", systemImage: "folder")
                        .font(.caption2)
                        .foregroundStyle(.blue)
                }
            }
            .padding(10)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(Color.accentColor.opacity(resolution.selected == destination ? 0.18 : 0.08))
            .clipShape(RoundedRectangle(cornerRadius: 8))
        }
        .buttonStyle(.plain)
    }

    private func sectionTitle(_ title: String, systemImage: String? = nil) -> some View {
        HStack(spacing: 6) {
            if let systemImage {
                Image(systemName: systemImage).foregroundStyle(.secondary)
            }
            Text(title).font(.headline)
        }
        .padding(.top, 4)
    }

    private var callableDestination: CommunicationDestination? {
        resolution.selected ?? (resolution.candidates.count == 1 ? resolution.candidates.first : nil)
    }

    private var statusText: String {
        if let activeCall {
            return "\(activeCall.state.rawValue) - \(activeCall.destination.transportLabel)"
        }
        return "Inserisci una destinazione: PerX risolve automaticamente il trasporto"
    }

    // MARK: - Azioni

    private func resolve(_ rawValue: String) {
        var result = resolver.resolve(destination: rawValue, context: context)
        // Contatti della rubrica / pratiche trovati dal backend: hanno gia' il tipo di destinazione corretto.
        let trimmed = rawValue.trimmingCharacters(in: .whitespacesAndNewlines)
        if !trimmed.isEmpty {
            var candidates = result.candidates
            for item in suggestionItems.prefix(6) where item.section != .team {
                let destination = CallLogPresentation.destination(for: item, tenantId: context.tenantId)
                if !candidates.contains(where: { $0.rawValue == destination.rawValue && $0.destinationType == destination.destinationType }) {
                    candidates.append(destination)
                }
            }
            if candidates.count != result.candidates.count {
                result = CommunicationResolution(
                    selected: candidates.count == 1 ? candidates.first : nil,
                    candidates: candidates,
                    isAmbiguous: candidates.count > 1
                )
            }
        }
        resolution = result
    }

    /// Suggerimenti tenant/utente dal backend, con debounce mentre si digita.
    private func loadSuggestions(for query: String) async {
        let trimmed = query.trimmingCharacters(in: .whitespacesAndNewlines)
        if !trimmed.isEmpty {
            try? await Task.sleep(nanoseconds: 250_000_000)
            if Task.isCancelled { return }
        }
        isLoadingSuggestions = true
        let items = await ContactSuggestionsClient.shared.suggestions(matching: trimmed)
        if Task.isCancelled { return }
        suggestionItems = items
        if trimmed.isEmpty { directory = items }
        suggestionsLoaded = true
        isLoadingSuggestions = false
        if trimmed == searchText.trimmingCharacters(in: .whitespacesAndNewlines), !trimmed.isEmpty,
           resolution.selected == nil {
            resolve(searchText)
        }
        // La directory dei colleghi serve al resolver anche mentre si cerca: caricala una volta.
        if directory.isEmpty && !trimmed.isEmpty {
            directory = await ContactSuggestionsClient.shared.suggestions(matching: "")
        }
    }

    private func select(_ contact: ContactSuggestionItem) {
        let destination = CallLogPresentation.destination(for: contact, tenantId: context.tenantId)
        searchText = contact.rawDestination
        // Il cambio di testo ricalcola le candidate: reimposta la scelta esplicita dopo.
        DispatchQueue.main.async {
            resolution = CommunicationResolution(selected: destination, candidates: [destination], isAmbiguous: false)
        }
    }

    private func redial(_ call: CallLogEntry) async {
        if let external = CallLogPresentation.externalDestination(for: call, tenantId: context.tenantId) {
            await startCall(to: external)
            return
        }
        if call.isInternal {
            if directory.isEmpty {
                directory = await ContactSuggestionsClient.shared.suggestions(matching: "")
            }
            if let match = CallLogPresentation.directoryMatch(for: call, in: directory) {
                await startCall(to: CallLogPresentation.destination(for: match, tenantId: context.tenantId))
                return
            }
        }
        // Destinazione non determinabile con certezza: precompila il campo, sceglie l'utente.
        if let value = call.redialValue { searchText = value }
        errorMessage = "Non riesco a risalire al contatto interno: controlla il numero e premi Chiama."
    }

    private func callSelectedDestination() async {
        guard let destination = callableDestination else { return }
        await startCall(to: destination)
    }

    private func startCall(to destination: CommunicationDestination) async {
        guard callState != .ringing else { return }
        var destination = destination
        if destination.contextClaimId == nil { destination.contextClaimId = context.claimId }
        callState = .ringing
        do {
            let (call, response) = try await CommunicationStartService.shared.startCommunication(destination: destination, context: context)
            activeCall = call
            callState = .active
            activeLiveKitToken = response?.livekitToken
            store.requestSync()
        } catch {
            callState = .failed
            errorMessage = error.localizedDescription
        }
    }

    private func copyToPasteboard(_ value: String) {
        #if os(macOS)
        NSPasteboard.general.clearContents()
        NSPasteboard.general.setString(value, forType: .string)
        #else
        UIPasteboard.general.string = value
        #endif
    }

    private func icon(for type: CommunicationDestinationType) -> String {
        switch type {
        case .externalPhone: return "phone"
        case .internalUser: return "person.wave.2"
        case .internalExtension: return "number"
        case .internalTeam: return "person.3"
        case .queue: return "list.bullet.rectangle"
        case .livekitRoom: return "video"
        case .externalGuestLink: return "link"
        case .crossTenantPerX: return "building.2"
        }
    }
}

private struct CommunicationClaimStatusPresentation {
    let icon: String
    let color: Color

    init(status: String?) {
        switch status {
        case .some("SV001"), .some("da_scaricare"):
            icon = "tray.and.arrow.down"
            color = .orange
        case .some("SV002"), .some("SV022"), .some("SV023"), .some("in_attesa"):
            icon = "hourglass.circle"
            color = .yellow
        case .some("SV003"), .some("SV005"), .some("SV010"), .some("perizia_da_eseguire"):
            icon = "doc.text.magnifyingglass"
            color = .cyan
        case .some("SV004"), .some("SV014"), .some("videoperizia"):
            icon = "video.circle"
            color = .orange.opacity(0.8)
        case .some("SV011"), .some("SV012"), .some("SV013"), .some("in_gestione"):
            icon = "gearshape"
            color = .blue
        case .some("SV020"), .some("SV031"), .some("SV032"), .some("SV033"), .some("atto"):
            icon = "envelope.badge"
            color = .purple
        case .some("SV021"), .some("SV030"), .some("esito"):
            icon = "megaphone"
            color = .mint
        case .some("SV040"), .some("SV041"), .some("SV042"), .some("SV043"), .some("controllo"):
            icon = "checklist"
            color = .mint.opacity(0.7)
        case .some("SV050"), .some("SV051"), .some("sopralluogo"):
            icon = "mappin.and.ellipse"
            color = .pink
        case .some("SV090"), .some("chiusa"):
            icon = "lock.circle"
            color = .green
        case .some("SV091"), .some("richiesta_revisione"):
            icon = "arrow.counterclockwise.circle"
            color = .red.opacity(0.8)
        case .some("SI001"), .some("revocata"):
            icon = "xmark.circle"
            color = .red
        case .some("SI002"), .some("annullata"):
            icon = "trash.circle"
            color = .gray
        default:
            icon = "folder"
            color = .blue
        }
    }
}
