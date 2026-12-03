//
//  CallLogPresentationTests.swift
//  PerXTests
//
//  Logica pura del registro chiamate condiviso: filtri, esiti, durata, destinazioni da suggerimenti reali.
//

import Foundation
import Testing
@testable import PerX

private func entry(
    id: String = "s1",
    direction: CallLogDirection = .inbound,
    outcome: CallLogOutcome = .answered,
    missed: Bool = false,
    destinationType: String = "external_phone",
    name: String? = "Mario",
    number: String? = "+390212345"
) -> CallLogEntry {
    let json: [String: Any] = [
        "id": id, "direction": direction.rawValue, "outcome": outcome.rawValue, "is_missed": missed,
        "state": "ended", "destination_type": destinationType, "transport": "telecom_provider",
        "counterpart_name": name as Any, "counterpart_number": number as Any, "answered_by_me": false,
        "created_at": "2026-12-03T10:00:00Z", "updated_at": "2026-12-03T10:00:00Z"
    ].compactMapValues { $0 is NSNull ? nil : $0 }
    let data = try! JSONSerialization.data(withJSONObject: json)
    return try! CallLogCoding.makeDecoder().decode(CallLogEntry.self, from: data)
}

private func suggestion(hint: String, raw: String, target: String? = nil, section: ContactSection = .team) -> ContactSuggestionItem {
    ContactSuggestionItem(
        id: "x", section: section, kind: "team_member", displayName: "Anna", detail: "", rawDestination: raw,
        destinationTypeHint: hint, targetId: target, extension: hint == "internal_extension" ? raw : nil,
        claimId: nil, claimReference: nil, callCount: 0, lastCalledAt: nil
    )
}

@Suite struct CallLogPresentationTests {
    @Test func filtriSeparanoPerseUscitaRicevute() {
        let missed = entry(outcome: .missed, missed: true)
        let out = entry(direction: .outbound)
        let inbound = entry()
        #expect(CallLogFilter.perse.matches(missed))
        #expect(!CallLogFilter.perse.matches(inbound))
        #expect(CallLogFilter.uscita.matches(out) && !CallLogFilter.uscita.matches(inbound))
        #expect(CallLogFilter.ricevute.matches(inbound) && CallLogFilter.ricevute.matches(missed))
        #expect(CallLogFilter.recenti.matches(out))
    }

    @Test func etichetteEsito() {
        #expect(CallLogPresentation.outcomeLabel(entry(outcome: .handledElsewhere)) == "Risposta da un altro dispositivo")
        #expect(CallLogPresentation.outcomeLabel(entry(outcome: .missed, missed: true)) == "Persa")
        #expect(CallLogPresentation.outcomeLabel(entry(direction: .outbound, outcome: .ended)) == "Senza risposta")
    }

    @Test func durata() {
        #expect(CallLogPresentation.durationText(nil) == nil)
        #expect(CallLogPresentation.durationText(0) == nil)
        #expect(CallLogPresentation.durationText(42) == "42 s")
        #expect(CallLogPresentation.durationText(185) == "3 min 05 s")
        #expect(CallLogPresentation.durationText(3720) == "1 h 02 min")
    }

    @Test func destinazioneDaSuggerimentoRispettaIlTipo() {
        let ext = CallLogPresentation.destination(for: suggestion(hint: "internal_extension", raw: "101", target: "u1"), tenantId: "t")
        #expect(ext.destinationType == .internalExtension && ext.transport == .livekit && ext.targetId == "u1")
        let phone = CallLogPresentation.destination(for: suggestion(hint: "external_phone", raw: "+39333", section: .rubrica), tenantId: "t")
        #expect(phone.destinationType == .externalPhone && phone.transport == .telecomProvider && phone.targetId == "+39333")
    }

    @Test func richiamaEsternoEMatchInterno() {
        let ext = entry(destinationType: "external_phone", number: "+39333")
        #expect(CallLogPresentation.externalDestination(for: ext, tenantId: "t")?.rawValue == "+39333")
        let internalCall = entry(destinationType: "internal_extension", name: "Anna", number: "101")
        #expect(CallLogPresentation.externalDestination(for: internalCall, tenantId: "t") == nil)
        let match = CallLogPresentation.directoryMatch(for: internalCall, in: [suggestion(hint: "internal_extension", raw: "101", target: "u1")])
        #expect(match?.targetId == "u1")
    }

    @Test func resolverUsaSoloDirectoryReale() {
        let context = CommunicationContext(tenantId: "t", claimId: nil, claimReference: nil, source: nil)
        let empty = CommunicationDestinationResolver().resolve(destination: "101", context: context)
        #expect(empty.candidates.isEmpty)
        let resolver = CommunicationDestinationResolver(directory: [suggestion(hint: "internal_extension", raw: "101", target: "u1")], tenantId: "t")
        let result = resolver.resolve(destination: "101", context: context)
        #expect(result.selected?.destinationType == .internalExtension)
    }
}
