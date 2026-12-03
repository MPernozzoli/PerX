import PDFKit
import SwiftUI
import UniformTypeIdentifiers

/// Fatturato del mese (25 € a sinistro, 5 € senza seguito) e importo fuori standard per una pratica.
struct RegiaFatturazioneSection: View {
    @State private var month: BillingMonthDTO?
    @State private var reference = ""
    @State private var amount = ""
    @State private var reason = ""
    @State private var feedback: String?

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text("Fatturazione")
                .font(.title3.weight(.semibold))
            if let month {
                HStack(spacing: 18) {
                    figure("Fatturato", Self.euro(month.fatturato))
                    figure("Chiusi", "\(month.chiusi)")
                    figure("Senza seguito", "\(month.senza_seguito)")
                    figure("Fuori standard", "\(month.fuori_standard)")
                }
                Text("Standard \(Self.euro(month.tariffa_standard)) a sinistro, \(Self.euro(month.tariffa_senza_seguito)) se chiuso senza seguito.")
                    .font(.footnote)
                    .foregroundStyle(.secondary)
            }
            DisclosureGroup("Importo fuori standard per una pratica") {
                VStack(alignment: .leading, spacing: 8) {
                    HStack {
                        TextField("Riferimento", text: $reference)
                        TextField("Importo €", text: $amount).frame(width: 90)
                    }
                    TextField("Motivo (obbligatorio)", text: $reason)
                    HStack {
                        Button("Imposta") { Task { await save() } }
                            .disabled(reference.isEmpty || amount.isEmpty || reason.isEmpty)
                        Button("Torna allo standard") { Task { await reset() } }
                            .disabled(reference.isEmpty)
                    }
                    .buttonStyle(.bordered)
                    .controlSize(.small)
                    if let feedback {
                        Text(feedback).font(.footnote).foregroundStyle(.secondary)
                    }
                }
                .textFieldStyle(.roundedBorder)
                .padding(.top, 6)
            }
        }
        .task { month = try? await BackendAPIClient.shared.get("regia/fatturazione") }
    }

    private func figure(_ title: String, _ value: String) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(value).font(.title2.weight(.semibold))
            Text(title).font(.footnote).foregroundStyle(.secondary)
        }
    }

    private static func euro(_ value: Double) -> String {
        value.formatted(.currency(code: "EUR").locale(Locale(identifier: "it_IT")))
    }

    private func claimId() async throws -> String? {
        let page: ClaimLookupDTO = try await BackendAPIClient.shared.get(
            "claims", queryItems: [URLQueryItem(name: "search", value: reference), URLQueryItem(name: "page_size", value: "5")])
        return (page.items.first { $0.external_ref == reference } ?? page.items.first)?.id
    }

    private func save() async {
        struct Body: Encodable { let importo: Double; let motivo: String }
        guard let value = Double(amount.replacingOccurrences(of: ",", with: ".")) else {
            feedback = "Importo non valido."
            return
        }
        do {
            guard let id = try await claimId() else { feedback = "Pratica non trovata."; return }
            let _: BillingClaimDTO = try await BackendAPIClient.shared.post(
                "regia/pratiche/\(id)/fatturazione", body: Body(importo: value, motivo: reason))
            feedback = "Importo fuori standard salvato."
            month = try? await BackendAPIClient.shared.get("regia/fatturazione")
        } catch {
            feedback = "Non salvato: serve la sessione del perito e un motivo."
        }
    }

    private func reset() async {
        do {
            guard let id = try await claimId() else { feedback = "Pratica non trovata."; return }
            try await BackendAPIClient.shared.delete("regia/pratiche/\(id)/fatturazione")
            feedback = "Tariffa standard ripristinata."
            month = try? await BackendAPIClient.shared.get("regia/fatturazione")
        } catch {
            feedback = "Non ripristinato."
        }
    }
}

/// Controllo del PDF della relazione SF prima di allegarla: il testo viene estratto in locale, il controllo è sul backend.
struct RegiaRelazioneCheckSection: View {
    @State private var importing = false
    @State private var negativa = false
    @State private var collegati = false
    @State private var beniComuni = false
    @State private var result: ReportCheckDTO?
    @State private var feedback: String?

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text("Controllo relazione")
                .font(.title3.weight(.semibold))
            HStack(spacing: 14) {
                Toggle("Negativa", isOn: $negativa)
                Toggle("Collegati", isOn: $collegati)
                Toggle("Beni comuni", isOn: $beniComuni)
                Spacer()
                Button("Scegli il PDF…") { importing = true }
                    .buttonStyle(.bordered)
                    .controlSize(.small)
            }
            .toggleStyle(.checkbox)
            if let result {
                if result.ok {
                    Label("Relazione a posto.", systemImage: "checkmark.circle.fill").foregroundStyle(.green)
                } else {
                    VStack(alignment: .leading, spacing: 4) {
                        ForEach(result.problemi, id: \.self) { problem in
                            Label(problem, systemImage: "exclamationmark.triangle.fill").foregroundStyle(.orange)
                        }
                    }
                }
            }
            if let feedback {
                Text(feedback).font(.footnote).foregroundStyle(.secondary)
            }
        }
        .fileImporter(isPresented: $importing, allowedContentTypes: [.pdf]) { picked in
            guard case .success(let url) = picked else { return }
            Task { await check(url) }
        }
    }

    private func check(_ url: URL) async {
        struct Body: Encodable { let testo: String; let negativa: Bool; let collegati: Bool; let beni_comuni: Bool }
        let scoped = url.startAccessingSecurityScopedResource()
        defer { if scoped { url.stopAccessingSecurityScopedResource() } }
        guard let text = PDFDocument(url: url)?.string, !text.isEmpty else {
            feedback = "Non riesco a leggere il testo del PDF."
            return
        }
        do {
            result = try await BackendAPIClient.shared.post(
                "regia/relazione/controlla",
                body: Body(testo: text, negativa: negativa, collegati: collegati, beni_comuni: beniComuni))
            feedback = nil
        } catch {
            feedback = "Controllo non eseguito: riprova quando il backend risponde."
        }
    }
}

struct BillingMonthDTO: Decodable {
    let fatturato: Double
    let chiusi: Int
    let senza_seguito: Int
    let fuori_standard: Int
    let tariffa_standard: Double
    let tariffa_senza_seguito: Double
}

struct BillingClaimDTO: Decodable { let importo: Double; let fuori_standard: Bool }
struct ClaimLookupDTO: Decodable {
    struct Item: Decodable { let id: String; let external_ref: String? }
    let items: [Item]
}
struct ReportCheckDTO: Decodable { let ok: Bool; let problemi: [String] }
