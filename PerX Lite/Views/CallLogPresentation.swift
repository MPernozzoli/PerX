import Foundation
import SwiftUI

// MARK: - Logica di presentazione del registro chiamate (pura, testabile)
//
// Nessun accesso a rete o stato globale: tutto cio che decide *come* mostrare `CallLogEntry`
// e `ContactSuggestionItem` vive qui, cosi i test unitari non hanno bisogno di UI.

/// Filtri del registro: Tutte / Perse / Ricevute / Uscita.
enum LiteCallFilter: String, CaseIterable, Identifiable {
    case all, missed, inbound, outbound
    var id: String { rawValue }

    var title: String {
        switch self {
        case .all: "Tutte"
        case .missed: "Perse"
        case .inbound: "Ricevute"
        case .outbound: "Uscita"
        }
    }

    func matches(_ entry: CallLogEntry) -> Bool {
        switch self {
        case .all: true
        case .missed: entry.isMissed
        case .inbound: entry.direction == .inbound
        case .outbound: entry.direction == .outbound
        }
    }
}

/// Tono semantico di una riga (mappato su colori di sistema dalla vista).
enum CallTone: Equatable {
    case missed        // rosso
    case normal        // neutro
    case live          // verde
    case elsewhere     // blu: gestita da un altro dispositivo/collega
    case failed        // arancio
}

/// Destinazione pronta per `POST /communications/start`.
struct LiteDialTarget: Equatable {
    var rawValue: String
    var displayName: String?
    /// internal_extension | internal_user | external_phone
    var destinationType: String
    var targetId: String?
    var claimId: String?

    /// Interno -> LiveKit, esterno -> provider telefonico.
    var transport: String { destinationType == "external_phone" ? "telecom_provider" : "livekit" }
}

enum CallLogPresentation {
    /// Una chiamata "ringing" piu vecchia di questo limite non e piu una chiamata in arrivo reale
    /// (il backend la chiudera come persa): non va mostrata con i pulsanti Rispondi/Rifiuta.
    static let ringingFreshness: TimeInterval = 90

    // MARK: Filtri e raggruppamenti

    /// Chiamate in arrivo ancora "vive": inbound + ringing + recenti, escluse quelle che questo
    /// dispositivo sta gia gestendo o che l'utente ha appena rifiutato.
    static func ringing(
        _ entries: [CallLogEntry],
        activeSessionId: String?,
        dismissed: Set<String> = [],
        now: Date = Date()
    ) -> [CallLogEntry] {
        entries
            .filter { entry in
                entry.direction == .inbound
                    && entry.outcome == .ringing
                    && entry.id != activeSessionId
                    && !dismissed.contains(entry.id)
                    && now.timeIntervalSince(entry.createdAt) < ringingFreshness
            }
            .sorted { $0.createdAt > $1.createdAt }
    }

    /// Storico = tutto tranne le righe mostrate nella sezione "In arrivo".
    static func history(_ entries: [CallLogEntry], excluding ringingIds: Set<String>, filter: LiteCallFilter) -> [CallLogEntry] {
        entries.filter { !ringingIds.contains($0.id) && filter.matches($0) }
    }

    struct DayGroup: Identifiable, Equatable {
        let day: Date
        let items: [CallLogEntry]
        var id: Date { day }
    }

    /// Raggruppa per giorno (ordine decrescente), mantenendo l'ordine delle righe.
    static func dayGroups(_ entries: [CallLogEntry], calendar: Calendar = .current) -> [DayGroup] {
        var order: [Date] = []
        var buckets: [Date: [CallLogEntry]] = [:]
        for entry in entries {
            let day = calendar.startOfDay(for: entry.createdAt)
            if buckets[day] == nil { order.append(day) }
            buckets[day, default: []].append(entry)
        }
        return order.sorted(by: >).map { DayGroup(day: $0, items: buckets[$0] ?? []) }
    }

    static func dayTitle(_ day: Date, now: Date = Date(), calendar: Calendar = .current) -> String {
        if calendar.isDate(day, inSameDayAs: now) { return "Oggi" }
        if let yesterday = calendar.date(byAdding: .day, value: -1, to: now), calendar.isDate(day, inSameDayAs: yesterday) {
            return "Ieri"
        }
        let sameYear = calendar.component(.year, from: day) == calendar.component(.year, from: now)
        let style: Date.FormatStyle = sameYear
            ? .dateTime.weekday(.wide).day().month(.wide)
            : .dateTime.day().month(.wide).year()
        return day.formatted(style).capitalized
    }

    // MARK: Testi

    /// Esito leggibile, coerente con gli altri client (Mac) dello stesso utente.
    static func outcomeLabel(_ entry: CallLogEntry) -> String {
        switch entry.outcome {
        case .ringing: return entry.direction == .inbound ? "In arrivo" : "Squilla…"
        case .active: return "In corso"
        case .missed: return "Persa"
        case .rejected: return "Rifiutata"
        case .failed: return "Non riuscita"
        case .handledElsewhere: return "Risposta da un altro dispositivo"
        case .answered: return entry.direction == .inbound ? "Risposta" : "In uscita"
        case .ended:
            // Uscita terminata senza risposta dall'altra parte.
            if entry.direction == .outbound, entry.answeredAt == nil, (entry.durationSeconds ?? 0) == 0 {
                return "Nessuna risposta"
            }
            return entry.direction == .inbound ? "Terminata" : "In uscita"
        }
    }

    static func tone(_ entry: CallLogEntry) -> CallTone {
        switch entry.outcome {
        case .missed, .rejected: return .missed
        case .failed: return .failed
        case .handledElsewhere: return .elsewhere
        case .ringing, .active: return .live
        case .answered, .ended: return .normal
        }
    }

    static func iconName(_ entry: CallLogEntry) -> String {
        if entry.outcome == .handledElsewhere { return "rectangle.portrait.and.arrow.right" }
        switch (entry.direction, entry.isMissed || entry.outcome == .rejected) {
        case (.inbound, true): return "phone.arrow.down.left"
        case (.inbound, false): return "phone.arrow.down.left.fill"
        case (.outbound, _): return "phone.arrow.up.right.fill"
        }
    }

    /// "42 s", "3 min 05 s", "1 h 02 min".
    static func durationText(_ seconds: Int?) -> String? {
        guard let s = seconds, s > 0 else { return nil }
        if s < 60 { return "\(s) s" }
        if s < 3600 { return String(format: "%d min %02d s", s / 60, s % 60) }
        return String(format: "%d h %02d min", s / 3600, (s % 3600) / 60)
    }

    /// Riga secondaria: esito · durata · pratica collegata.
    static func subtitle(_ entry: CallLogEntry) -> String {
        var parts = [outcomeLabel(entry)]
        if let d = durationText(entry.durationSeconds), entry.outcome != .handledElsewhere { parts.append(d) }
        if let ref = claimLabel(entry) { parts.append(ref) }
        return parts.joined(separator: " · ")
    }

    static func claimLabel(_ entry: CallLogEntry) -> String? {
        for candidate in [entry.claimReference, entry.claimNumber] {
            if let c = candidate?.trimmingCharacters(in: .whitespaces), !c.isEmpty { return "Pratica \(c)" }
        }
        return nil
    }

    // MARK: Destinazioni di chiamata

    private static func isShortExtension(_ value: String) -> Bool {
        value.count <= 4 && !value.isEmpty && value.allSatisfy(\.isNumber)
    }

    static func dialTarget(forNumber raw: String, name: String? = nil) -> LiteDialTarget? {
        let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return nil }
        return LiteDialTarget(
            rawValue: trimmed,
            displayName: name,
            destinationType: isShortExtension(trimmed) ? "internal_extension" : "external_phone",
            targetId: nil,
            claimId: nil
        )
    }

    /// Richiamare una riga dello storico.
    static func dialTarget(for entry: CallLogEntry) -> LiteDialTarget? {
        guard let number = entry.redialValue else { return nil }
        var target = dialTarget(forNumber: number, name: entry.counterpartName)
        target?.claimId = entry.claimId
        return target
    }

    /// Chiamare un suggerimento, rispettando `destination_type_hint` del backend.
    static func dialTarget(for item: ContactSuggestionItem) -> LiteDialTarget? {
        let raw = item.rawDestination.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !raw.isEmpty else { return nil }
        let allowed: Set<String> = ["internal_extension", "internal_user", "external_phone"]
        var type = allowed.contains(item.destinationTypeHint) ? item.destinationTypeHint : "external_phone"
        // internal_user richiede un target_id: senza, si ripiega sull'interno / numero.
        if type == "internal_user", item.targetId == nil {
            type = isShortExtension(raw) ? "internal_extension" : "external_phone"
        }
        return LiteDialTarget(
            rawValue: raw,
            displayName: item.displayName,
            destinationType: type,
            targetId: type == "internal_user" ? item.targetId : nil,
            claimId: item.claimId
        )
    }

    /// True se il testo cercato sembra un numero digitabile (cifre, +, spazi, trattini...).
    static func looksLikeNumber(_ text: String) -> Bool {
        let t = text.trimmingCharacters(in: .whitespaces)
        guard t.count >= 2 else { return false }
        let digits = t.filter(\.isNumber).count
        return digits >= 2 && t.allSatisfy { $0.isNumber || "+*# -.()".contains($0) }
    }

    static let sectionOrder: [ContactSection] = [.recent, .team, .rubrica, .claim]

    static func sectionTitle(_ section: ContactSection) -> String {
        switch section {
        case .recent: "Recenti"
        case .team: "Colleghi"
        case .rubrica: "Rubrica"
        case .claim: "Pratiche assegnate"
        }
    }

    static func sectionIcon(_ section: ContactSection) -> String {
        switch section {
        case .recent: "clock.arrow.circlepath"
        case .team: "person.2.fill"
        case .rubrica: "book.closed.fill"
        case .claim: "folder.fill"
        }
    }

    static func grouped(_ items: [ContactSuggestionItem]) -> [(section: ContactSection, items: [ContactSuggestionItem])] {
        sectionOrder.compactMap { section in
            let rows = items.filter { $0.section == section }
            return rows.isEmpty ? nil : (section, rows)
        }
    }
}

extension CallTone {
    var color: Color {
        switch self {
        case .missed: .red
        case .normal: .secondary
        case .live: .green
        case .elsewhere: .blue
        case .failed: .orange
        }
    }
}
