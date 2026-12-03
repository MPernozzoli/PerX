import Foundation

/// Logica pura (testabile) per mostrare il call log condiviso: filtri, etichette, durata, tipo di destinazione.
enum CallLogFilter: String, CaseIterable, Identifiable {
    case recenti = "Recenti"
    case perse = "Perse"
    case uscita = "In uscita"
    case ricevute = "Ricevute"

    var id: String { rawValue }

    func matches(_ entry: CallLogEntry) -> Bool {
        switch self {
        case .recenti: return true
        case .perse: return entry.isMissed
        case .uscita: return entry.direction == .outbound
        case .ricevute: return entry.direction == .inbound
        }
    }

    var emptyTitle: String {
        switch self {
        case .recenti: return "Nessuna chiamata"
        case .perse: return "Nessuna chiamata persa"
        case .uscita: return "Nessuna chiamata in uscita"
        case .ricevute: return "Nessuna chiamata ricevuta"
        }
    }
}

enum CallLogPresentation {
    /// Etichetta italiana dell'esito, coerente su Mac, iPad e Lite.
    static func outcomeLabel(_ entry: CallLogEntry) -> String {
        switch entry.outcome {
        case .ringing: return entry.direction == .inbound ? "In arrivo" : "Squillo in corso"
        case .active: return "In corso"
        case .answered: return entry.direction == .inbound ? "Risposta" : "Chiamata completata"
        case .missed: return entry.direction == .inbound ? "Persa" : "Senza risposta"
        case .handledElsewhere: return "Risposta da un altro dispositivo"
        case .rejected: return "Rifiutata"
        case .failed: return "Non riuscita"
        case .ended: return entry.direction == .outbound ? "Senza risposta" : "Terminata"
        }
    }

    /// "1 h 02 min", "3 min 05 s", "42 s". `nil` se non c'e' una durata significativa.
    static func durationText(_ seconds: Int?) -> String? {
        guard let seconds, seconds > 0 else { return nil }
        if seconds >= 3600 {
            return String(format: "%d h %02d min", seconds / 3600, (seconds % 3600) / 60)
        }
        if seconds >= 60 {
            return String(format: "%d min %02d s", seconds / 60, seconds % 60)
        }
        return "\(seconds) s"
    }

    /// Tipo di destinazione da usare per richiamare una voce del log.
    static func destinationType(for entry: CallLogEntry) -> CommunicationDestinationType {
        if let type = CommunicationDestinationType(rawValue: entry.destinationType) { return type }
        return entry.isInternal ? .internalExtension : .externalPhone
    }

    static func destinationType(forHint hint: String) -> CommunicationDestinationType {
        CommunicationDestinationType(rawValue: hint) ?? .externalPhone
    }

    static func transport(for type: CommunicationDestinationType) -> CommunicationTransport {
        switch type {
        case .externalPhone: return .telecomProvider
        case .internalTeam, .queue: return .routingEngine
        default: return .livekit
        }
    }

    /// Destinazione chiamabile costruita da un suggerimento del backend (rispetta `destination_type_hint`).
    static func destination(for item: ContactSuggestionItem, tenantId: String) -> CommunicationDestination {
        let type = destinationType(forHint: item.destinationTypeHint)
        let isExternal = type == .externalPhone
        return CommunicationDestination(
            destinationType: type,
            transport: transport(for: type),
            targetId: isExternal ? item.rawDestination : (item.targetId ?? item.rawDestination),
            displayName: item.displayName,
            tenantId: tenantId,
            suggestedCallerId: nil,
            contextClaimId: item.claimId,
            rawValue: item.rawDestination
        )
    }

    /// Destinazione per richiamare un numero esterno del log. Per gli interni serve la directory (vedi view).
    static func externalDestination(for entry: CallLogEntry, tenantId: String) -> CommunicationDestination? {
        guard !entry.isInternal, let number = entry.redialValue else { return nil }
        return CommunicationDestination(
            destinationType: .externalPhone,
            transport: .telecomProvider,
            targetId: number,
            displayName: entry.title,
            tenantId: tenantId,
            suggestedCallerId: nil,
            contextClaimId: entry.claimId,
            rawValue: number
        )
    }

    /// Voce della directory interna che corrisponde a un interno del log (per estensione o nome).
    static func directoryMatch(for entry: CallLogEntry, in directory: [ContactSuggestionItem]) -> ContactSuggestionItem? {
        let number = entry.redialValue
        return directory.first { item in
            guard item.isInternal else { return false }
            if let number, item.extension == number || item.rawDestination == number { return true }
            if let name = entry.counterpartName, !name.isEmpty {
                return item.displayName.compare(name, options: .caseInsensitive) == .orderedSame
            }
            return false
        }
    }

    static func belongs(_ entry: CallLogEntry, toClaimReference reference: String) -> Bool {
        [entry.claimReference, entry.claimNumber, entry.claimId].contains { $0 == reference }
    }
}
