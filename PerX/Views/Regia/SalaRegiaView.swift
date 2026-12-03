import SwiftUI

struct SalaRegiaView: View {
    @State private var questions: [RegiaQuestionDTO] = []
    @State private var jobs: [RegiaJobDTO] = []
    @State private var portals: RegiaPortalsDTO?
    @State private var message: String?

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 20) {
                Text("Sala regia")
                    .font(.largeTitle.weight(.semibold))
                Text("Gli agenti lavorano le pratiche. Qui restano le decisioni: questioni, approvazioni e lo stato scelto a mano.")
                    .foregroundStyle(.secondary)

                portalsSection

                RegiaFatturazioneSection()

                RegiaRelazioneCheckSection()

                section(title: "In corso", isEmpty: jobs.isEmpty, empty: "Nessun lavoro aperto.") {
                    ForEach(jobs) { job in
                        VStack(alignment: .leading, spacing: 4) {
                            Text(job.job_type)
                                .font(.headline)
                            Text([job.phase, job.resource, job.model_level].compactMap { $0 }.joined(separator: " · "))
                                .font(.subheadline)
                                .foregroundStyle(.secondary)
                        }
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .padding(12)
                        .background(.quaternary.opacity(0.35), in: RoundedRectangle(cornerRadius: 10))
                    }
                }

                section(title: "Questioni", isEmpty: questions.isEmpty, empty: "Nessuna questione aperta.") {
                    ForEach(questions) { question in
                        VStack(alignment: .leading, spacing: 6) {
                            Text(question.question_type.replacingOccurrences(of: "_", with: " "))
                                .font(.headline)
                            Text(question.description)
                            if let recommendation = question.recommendation, !recommendation.isEmpty {
                                Text(recommendation)
                                    .font(.subheadline)
                                    .foregroundStyle(.secondary)
                            }
                        }
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .padding(12)
                        .background(.quaternary.opacity(0.35), in: RoundedRectangle(cornerRadius: 10))
                    }
                }

                if let message {
                    Text(message)
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                }
            }
            .padding(24)
            .frame(maxWidth: 760, alignment: .leading)
        }
        .task {
            while !Task.isCancelled {
                await reload()
                try? await Task.sleep(nanoseconds: 15_000_000_000)
            }
        }
    }

    /// Salesforce e ReClaim connessi? Senza login le pratiche non avanzano: va detto, con il login che manca.
    @ViewBuilder
    private var portalsSection: some View {
        if let portals {
            VStack(alignment: .leading, spacing: 10) {
                Text("Portali")
                    .font(.title3.weight(.semibold))
                HStack(spacing: 10) {
                    portalChip("Salesforce", active: portals.portali.salesforce.attiva)
                    portalChip("ReClaim", active: portals.portali.reclaim.attiva)
                    Spacer()
                    Text(portals.coda.sospesa ? "Coda in pausa" : modeLabel(portals.coda.segue))
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                }
                if let obstacle = portals.coda.ostacolo, !obstacle.nota.isEmpty {
                    VStack(alignment: .leading, spacing: 6) {
                        Label([obstacle.rif, obstacle.nota].compactMap { $0 }.filter { !$0.isEmpty }.joined(separator: " — "),
                              systemImage: "exclamationmark.triangle.fill")
                            .foregroundStyle(.orange)
                        Text("Accedi nel browser dell'estensione: la coda riparte da sola appena il login risulta attivo.")
                            .font(.footnote)
                            .foregroundStyle(.secondary)
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .padding(12)
                    .background(.orange.opacity(0.12), in: RoundedRectangle(cornerRadius: 10))
                }
                HStack(spacing: 8) {
                    Button(portals.coda.sospesa ? "Riprendi la coda" : "Metti in pausa la coda") {
                        Task { await queueCommand(portals.coda.sospesa ? "riprendi" : "sospendi") }
                    }
                    if portals.coda.ostacolo != nil {
                        Button("Procedi") { Task { await queueCommand("procedi") } }
                    }
                    Menu("Segue") {
                        ForEach(["entrambe", "aperture", "chiusure"], id: \.self) { mode in
                            Button(modeLabel(mode)) { Task { await queueCommand("segue", value: mode) } }
                        }
                    }
                }
                .buttonStyle(.bordered)
                .controlSize(.small)
            }
        }
    }

    private func portalChip(_ name: String, active: Bool) -> some View {
        Label(name + (active ? " connesso" : " non connesso"), systemImage: active ? "checkmark.circle.fill" : "xmark.circle.fill")
            .font(.subheadline.weight(.medium))
            .foregroundStyle(active ? Color.green : Color.orange)
            .padding(.horizontal, 10)
            .padding(.vertical, 5)
            .background((active ? Color.green : Color.orange).opacity(0.14), in: Capsule())
    }

    private func modeLabel(_ mode: String) -> String {
        switch mode {
        case "aperture": return "Solo aperture"
        case "chiusure": return "Solo chiusure"
        default: return "Aperture e chiusure"
        }
    }

    private func queueCommand(_ command: String, value: String? = nil) async {
        struct Body: Encodable { let comando: String; let valore: String? }
        do {
            portals = try await BackendAPIClient.shared.post("regia/coda", body: Body(comando: command, valore: value))
        } catch {
            message = "Comando non inviato: riprova quando il backend risponde."
        }
    }

    @ViewBuilder
    private func section(title: String, isEmpty: Bool, empty: String, @ViewBuilder content: () -> some View) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            Text(title)
                .font(.title3.weight(.semibold))
            if isEmpty {
                Text(empty)
                    .foregroundStyle(.secondary)
            } else {
                content()
            }
        }
    }

    private func reload() async {
        do {
            questions = try await BackendAPIClient.shared.get("regia/questioni", queryItems: [URLQueryItem(name: "stato", value: "aperta")])
            jobs = try await BackendAPIClient.shared.get("regia/lavori")
            portals = try? await BackendAPIClient.shared.get("regia/portali")
            message = nil
        } catch {
            message = "La sala regia si aggiorna quando il backend risponde."
        }
    }
}

private struct RegiaQuestionDTO: Decodable, Identifiable {
    let id: String
    let question_type: String
    let description: String
    let recommendation: String?
}

private struct RegiaJobDTO: Decodable, Identifiable {
    let id: String
    let job_type: String
    let phase: String?
    let resource: String?
    let model_level: String?
}

private struct RegiaPortalsDTO: Decodable {
    struct Portal: Decodable { let attiva: Bool }
    struct Portali: Decodable { let salesforce: Portal; let reclaim: Portal }
    struct Obstacle: Decodable { let rif: String?; let nota: String }
    struct Queue: Decodable { let sospesa: Bool; let segue: String; let ostacolo: Obstacle? }
    let portali: Portali
    let coda: Queue
}
