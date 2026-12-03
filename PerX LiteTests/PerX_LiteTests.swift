//
//  PerX_LiteTests.swift
//  PerX LiteTests
//
//  Test della logica pura del registro chiamate (filtri, esiti, raggruppamenti, destinazioni).
//

import Foundation
import Testing
@testable import PerX_Lite

struct PerX_LiteTests {

    private func entry(
        id: String = "s1",
        direction: String = "inbound",
        outcome: String = "answered",
        number: String? = "0612345678",
        created: String = "2026-12-03T10:00:00Z",
        duration: Int? = nil,
        answeredAt: String? = nil,
        claimRef: String? = nil
    ) throws -> CallLogEntry {
        var json: [String: Any] = [
            "id": id, "direction": direction, "outcome": outcome,
            "is_missed": outcome == "missed", "state": "ended",
            "destination_type": "external_phone", "transport": "telecom_provider",
            "answered_by_me": false,
            "created_at": created, "updated_at": created
        ]
        if let number { json["counterpart_number"] = number }
        if let duration { json["duration_seconds"] = duration }
        if let answeredAt { json["answered_at"] = answeredAt }
        if let claimRef { json["claim_reference"] = claimRef }
        let data = try JSONSerialization.data(withJSONObject: json)
        return try CallLogCoding.makeDecoder().decode(CallLogEntry.self, from: data)
    }

    @Test func filtersSelectExpectedRows() throws {
        let missed = try entry(id: "a", outcome: "missed")
        let out = try entry(id: "b", direction: "outbound", outcome: "answered")
        #expect(LiteCallFilter.missed.matches(missed))
        #expect(!LiteCallFilter.missed.matches(out))
        #expect(LiteCallFilter.outbound.matches(out))
        #expect(LiteCallFilter.inbound.matches(missed))
        #expect(LiteCallFilter.all.matches(out))
    }

    @Test func ringingKeepsOnlyFreshInboundAndNotHandled() throws {
        let now = ISO8601DateFormatter().date(from: "2026-12-03T10:00:30Z")!
        let fresh = try entry(id: "fresh", outcome: "ringing", created: "2026-12-03T10:00:10Z")
        let stale = try entry(id: "stale", outcome: "ringing", created: "2026-12-03T09:50:00Z")
        let active = try entry(id: "mine", outcome: "ringing", created: "2026-12-03T10:00:20Z")
        let outbound = try entry(id: "out", direction: "outbound", outcome: "ringing", created: "2026-12-03T10:00:20Z")
        let all = [fresh, stale, active, outbound]
        let result = CallLogPresentation.ringing(all, activeSessionId: "mine", now: now)
        #expect(result.map(\.id) == ["fresh"])
        let dismissed = CallLogPresentation.ringing(all, activeSessionId: nil, dismissed: ["fresh"], now: now)
        #expect(dismissed.map(\.id) == ["mine"])
    }

    @Test func handledElsewhereBecomesHistoryRow() throws {
        let row = try entry(outcome: "handled_elsewhere")
        #expect(CallLogPresentation.outcomeLabel(row) == "Risposta da un altro dispositivo")
        #expect(CallLogPresentation.tone(row) == .elsewhere)
        let history = CallLogPresentation.history([row], excluding: [], filter: .all)
        #expect(history.count == 1)
    }

    @Test func outcomeLabelsAndTones() throws {
        #expect(CallLogPresentation.outcomeLabel(try entry(outcome: "missed")) == "Persa")
        #expect(CallLogPresentation.tone(try entry(outcome: "missed")) == .missed)
        #expect(CallLogPresentation.outcomeLabel(try entry(outcome: "rejected")) == "Rifiutata")
        #expect(CallLogPresentation.outcomeLabel(try entry(direction: "outbound", outcome: "ended")) == "Nessuna risposta")
        #expect(CallLogPresentation.outcomeLabel(try entry(direction: "outbound", outcome: "failed")) == "Non riuscita")
    }

    @Test func durationAndSubtitle() throws {
        #expect(CallLogPresentation.durationText(nil) == nil)
        #expect(CallLogPresentation.durationText(0) == nil)
        #expect(CallLogPresentation.durationText(42) == "42 s")
        #expect(CallLogPresentation.durationText(185) == "3 min 05 s")
        #expect(CallLogPresentation.durationText(3720) == "1 h 02 min")
        let row = try entry(outcome: "answered", duration: 65, claimRef: "AB123")
        #expect(CallLogPresentation.subtitle(row) == "Risposta · 1 min 05 s · Pratica AB123")
    }

    @Test func dayGroupsAreDescendingAndStable() throws {
        var cal = Calendar(identifier: .gregorian)
        cal.timeZone = TimeZone(identifier: "UTC")!
        let a = try entry(id: "a", created: "2026-12-03T10:00:00Z")
        let b = try entry(id: "b", created: "2026-12-03T08:00:00Z")
        let c = try entry(id: "c", created: "2026-12-01T08:00:00Z")
        let groups = CallLogPresentation.dayGroups([a, b, c], calendar: cal)
        #expect(groups.count == 2)
        #expect(groups[0].items.map(\.id) == ["a", "b"])
        #expect(groups[1].items.map(\.id) == ["c"])
    }

    @Test func dialTargetsRespectHintsAndFallbacks() throws {
        #expect(CallLogPresentation.dialTarget(forNumber: " 123 ")?.destinationType == "internal_extension")
        #expect(CallLogPresentation.dialTarget(forNumber: "+39061234")?.destinationType == "external_phone")
        #expect(CallLogPresentation.dialTarget(forNumber: "  ") == nil)
        #expect(CallLogPresentation.dialTarget(forNumber: "123")?.transport == "livekit")
        #expect(CallLogPresentation.dialTarget(forNumber: "0612345678")?.transport == "telecom_provider")

        func item(hint: String, target: String?) throws -> ContactSuggestionItem {
            var json: [String: Any] = [
                "id": "x", "section": "team", "kind": "user", "display_name": "Mario", "detail": "int. 12",
                "raw_destination": "12", "destination_type_hint": hint, "call_count": 0
            ]
            if let target { json["target_id"] = target }
            let data = try JSONSerialization.data(withJSONObject: json)
            return try CallLogCoding.makeDecoder().decode(ContactSuggestionItem.self, from: data)
        }
        let user = CallLogPresentation.dialTarget(for: try item(hint: "internal_user", target: "u-1"))
        #expect(user?.destinationType == "internal_user")
        #expect(user?.targetId == "u-1")
        // internal_user senza target_id: ripiega sull'interno.
        #expect(CallLogPresentation.dialTarget(for: try item(hint: "internal_user", target: nil))?.destinationType == "internal_extension")
    }

    @Test func numberDetection() {
        #expect(CallLogPresentation.looksLikeNumber("+39 06 1234"))
        #expect(CallLogPresentation.looksLikeNumber("201"))
        #expect(!CallLogPresentation.looksLikeNumber("Mario"))
        #expect(!CallLogPresentation.looksLikeNumber("5"))
    }
}
