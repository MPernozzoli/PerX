import SwiftUI

// MARK: - Composizione numero: suggerimenti tenant/utente + tastierino

struct DialerSheet: View {
    /// Avvia la chiamata reale; ritorna true se è partita (la sheet si chiude).
    let onCall: (LiteDialTarget) async -> Bool

    private enum Mode: String, CaseIterable, Identifiable {
        case suggestions = "Contatti"
        case keypad = "Tastierino"
        var id: String { rawValue }
    }

    @Environment(\.dismiss) private var dismiss
    @State private var mode: Mode = .suggestions
    @State private var query = ""
    @State private var phone = ""
    @State private var items: [ContactSuggestionItem] = []
    @State private var isLoading = false
    @State private var isCalling = false
    @FocusState private var searchFocused: Bool

    private var searchText: String { mode == .suggestions ? query : phone }

    var body: some View {
        NavigationStack {
            VStack(spacing: 0) {
                Picker("Modalità", selection: $mode) {
                    ForEach(Mode.allCases) { Text($0.rawValue).tag($0) }
                }
                .pickerStyle(.segmented)
                .padding(.horizontal, 16)
                .padding(.vertical, 8)

                switch mode {
                case .suggestions: suggestionsList
                case .keypad: keypadPane
                }
            }
            .background(Color(.systemGroupedBackground).ignoresSafeArea())
            .navigationTitle("Nuova chiamata")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Annulla") { dismiss() }
                }
            }
            .overlay {
                if isCalling {
                    ZStack {
                        Color.black.opacity(0.15).ignoresSafeArea()
                        ProgressView("Chiamata in corso…")
                            .padding(20)
                            .background(.regularMaterial, in: RoundedRectangle(cornerRadius: 14))
                    }
                }
            }
            .allowsHitTesting(!isCalling)
        }
        // Ricerca con debounce: il task precedente viene annullato a ogni cambio di testo/modalità.
        .task(id: "\(mode.rawValue)|\(searchText)") { await refreshSuggestions() }
    }

    // MARK: Suggerimenti

    private var suggestionsList: some View {
        List {
            Section {
                HStack(spacing: 8) {
                    Image(systemName: "magnifyingglass").foregroundStyle(.secondary)
                    TextField("Nome, numero o pratica", text: $query)
                        .focused($searchFocused)
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled()
                        .submitLabel(.search)
                    if !query.isEmpty {
                        Button { query = "" } label: {
                            Image(systemName: "xmark.circle.fill").foregroundStyle(.secondary)
                        }
                        .buttonStyle(.plain)
                        .accessibilityLabel("Cancella ricerca")
                    }
                }
            }

            if CallLogPresentation.looksLikeNumber(query),
               let target = CallLogPresentation.dialTarget(forNumber: query) {
                Section {
                    Button { call(target) } label: {
                        HStack(spacing: 12) {
                            CallAvatar(systemName: "phone.fill", color: .green)
                            VStack(alignment: .leading, spacing: 2) {
                                Text("Chiama \(target.rawValue)").font(.body.weight(.semibold))
                                Text(target.destinationType == "internal_extension" ? "Interno" : "Numero esterno")
                                    .font(.caption).foregroundStyle(.secondary)
                            }
                            Spacer()
                        }
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                }
            }

            if items.isEmpty {
                Section {
                    if isLoading {
                        HStack { Spacer(); ProgressView(); Spacer() }.padding(.vertical, 20)
                    } else {
                        CallEmptyState(
                            systemName: "person.crop.circle.badge.questionmark",
                            title: query.isEmpty ? "Nessun suggerimento" : "Nessun risultato",
                            message: query.isEmpty
                                ? "Qui compaiono recenti, colleghi, rubrica e pratiche assegnate a te."
                                : "Prova con un altro nome o digita il numero."
                        )
                    }
                }
            } else {
                ForEach(CallLogPresentation.grouped(items), id: \.section) { group in
                    Section {
                        ForEach(group.items) { item in suggestionRow(item) }
                    } header: {
                        Label(CallLogPresentation.sectionTitle(group.section),
                              systemImage: CallLogPresentation.sectionIcon(group.section))
                    }
                }
            }
        }
        .listStyle(.insetGrouped)
        .scrollDismissesKeyboard(.interactively)
    }

    private func suggestionRow(_ item: ContactSuggestionItem) -> some View {
        Button {
            if let target = CallLogPresentation.dialTarget(for: item) { call(target) }
        } label: {
            HStack(spacing: 12) {
                CallAvatar(systemName: CallLogPresentation.sectionIcon(item.section), color: item.isInternal ? .blue : .green)
                VStack(alignment: .leading, spacing: 2) {
                    Text(item.displayName).font(.body.weight(.semibold)).lineLimit(1)
                    Text(detail(for: item)).font(.caption).foregroundStyle(.secondary).lineLimit(1)
                }
                Spacer(minLength: 4)
                Image(systemName: "phone.fill")
                    .font(.footnote.weight(.semibold))
                    .foregroundStyle(Color.green)
                    .frame(width: 34, height: 34)
                    .background(Color.green.opacity(0.14), in: Circle())
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityLabel("Chiama \(item.displayName)")
    }

    private func detail(for item: ContactSuggestionItem) -> String {
        var parts: [String] = []
        if !item.detail.isEmpty { parts.append(item.detail) }
        if item.section == .recent, item.callCount > 1 { parts.append("\(item.callCount) chiamate") }
        if let ref = item.claimReference, !ref.isEmpty, item.section != .claim { parts.append("Pratica \(ref)") }
        return parts.joined(separator: " · ")
    }

    // MARK: Tastierino

    private var keypadPane: some View {
        VStack(spacing: 0) {
            ScrollView {
                VStack(spacing: 16) {
                    Text(phone.isEmpty ? "Componi numero" : phone)
                        .font(.system(size: 36, weight: .semibold, design: .rounded))
                        .monospacedDigit()
                        .minimumScaleFactor(0.5)
                        .lineLimit(1)
                        .foregroundStyle(phone.isEmpty ? .secondary : .primary)
                        .frame(maxWidth: .infinity, minHeight: 52)
                        .padding(.horizontal, 36)
                        .overlay(alignment: .trailing) {
                            if !phone.isEmpty {
                                Button { phone.removeLast() } label: {
                                    Image(systemName: "delete.left.fill")
                                        .font(.title2)
                                        .foregroundStyle(.secondary)
                                }
                                .simultaneousGesture(LongPressGesture(minimumDuration: 0.4).onEnded { _ in phone = "" })
                                .accessibilityLabel("Cancella cifra")
                            }
                        }

                    matchesStrip

                    Keypad { key in phone.append(key) } onLongZero: { phone.append("+") }
                }
                .padding(.horizontal, 24)
                .padding(.top, 8)
                .padding(.bottom, 24)
            }
            callBar
        }
    }

    @ViewBuilder
    private var matchesStrip: some View {
        let matches = Array(items.prefix(4))
        if phone.count >= 2, !matches.isEmpty {
            ScrollView(.horizontal, showsIndicators: false) {
                HStack(spacing: 8) {
                    ForEach(matches) { item in
                        Button {
                            if let target = CallLogPresentation.dialTarget(for: item) { call(target) }
                        } label: {
                            HStack(spacing: 6) {
                                Image(systemName: CallLogPresentation.sectionIcon(item.section))
                                    .font(.caption)
                                Text(item.displayName).font(.subheadline).lineLimit(1)
                            }
                            .padding(.horizontal, 12)
                            .padding(.vertical, 7)
                            .background(Color(.secondarySystemGroupedBackground), in: Capsule())
                        }
                        .buttonStyle(.plain)
                    }
                }
            }
        }
    }

    private var canCall: Bool { !phone.trimmingCharacters(in: .whitespaces).isEmpty && !isCalling }

    private var callBar: some View {
        VStack(spacing: 0) {
            Divider()
            Button {
                if let target = CallLogPresentation.dialTarget(forNumber: phone) { call(target) }
            } label: {
                HStack {
                    Image(systemName: "phone.fill")
                    Text("Chiama")
                }
                .font(.headline)
                .foregroundStyle(.white)
                .frame(maxWidth: .infinity, minHeight: 52)
                .background(canCall ? Color.green : Color.green.opacity(0.4), in: RoundedRectangle(cornerRadius: 14))
            }
            .disabled(!canCall)
            .padding(.horizontal, 20)
            .padding(.top, 10)
            .padding(.bottom, 16)
            .background(.thinMaterial)
        }
    }

    // MARK: Azioni

    private func call(_ target: LiteDialTarget) {
        guard !isCalling else { return }
        UIImpactFeedbackGenerator(style: .medium).impactOccurred()
        Task {
            isCalling = true
            let ok = await onCall(target)
            isCalling = false
            if ok { dismiss() }
        }
    }

    private func refreshSuggestions() async {
        let text = searchText.trimmingCharacters(in: .whitespacesAndNewlines)
        // Debounce solo quando si digita: il primo caricamento (testo vuoto) parte subito.
        if !text.isEmpty {
            try? await Task.sleep(nanoseconds: 300_000_000)
            if Task.isCancelled { return }
        }
        isLoading = true
        let result = await ContactSuggestionsClient.shared.suggestions(matching: text)
        if Task.isCancelled { return }
        items = result
        isLoading = false
    }
}

// MARK: - Tastierino numerico

private struct Keypad: View {
    let onKey: (String) -> Void
    let onLongZero: () -> Void

    private let keys: [[(String, String)]] = [
        [("1", ""), ("2", "ABC"), ("3", "DEF")],
        [("4", "GHI"), ("5", "JKL"), ("6", "MNO")],
        [("7", "PQRS"), ("8", "TUV"), ("9", "WXYZ")],
        [("✱", ""), ("0", "+"), ("#", "")]
    ]

    var body: some View {
        VStack(spacing: 14) {
            ForEach(0..<keys.count, id: \.self) { row in
                HStack(spacing: 22) {
                    ForEach(0..<keys[row].count, id: \.self) { col in
                        let (digit, letters) = keys[row][col]
                        Button {
                            onKey(digit == "✱" ? "*" : digit)
                            UIImpactFeedbackGenerator(style: .light).impactOccurred()
                        } label: {
                            VStack(spacing: 0) {
                                Text(digit)
                                    .font(.system(size: 30, weight: .regular, design: .rounded))
                                if !letters.isEmpty {
                                    Text(letters)
                                        .font(.system(size: 10, weight: .semibold))
                                        .tracking(1.5)
                                        .foregroundStyle(.secondary)
                                }
                            }
                            .frame(width: 72, height: 72)
                            .background(Color(.secondarySystemGroupedBackground), in: Circle())
                            .contentShape(Circle())
                        }
                        .buttonStyle(.plain)
                        .accessibilityLabel(digit == "✱" ? "asterisco" : digit == "#" ? "cancelletto" : digit)
                        .simultaneousGesture(
                            LongPressGesture(minimumDuration: 0.35).onEnded { _ in
                                if digit == "0" {
                                    onLongZero()
                                    UIImpactFeedbackGenerator(style: .medium).impactOccurred()
                                }
                            }
                        )
                    }
                }
            }
        }
        .frame(maxWidth: .infinity)
    }
}
