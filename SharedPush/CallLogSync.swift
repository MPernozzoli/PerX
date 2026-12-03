import Foundation
import Combine

// MARK: - Shared call log + contact suggestions (Mac, Lite, iPad)
//
// The backend is the single source of truth. Every client of a user reads the same
// `GET /api/v1/communications/call-log`, so a call received or placed on one device
// (or handled by another client while this one was offline) appears everywhere after
// the next delta sync. Sync triggers: launch, foreground, reconnect, a
// `call_log_changed` / `call_ended` / `incoming_call` realtime event, and a slow poll.
//
// The cache is stored per tenant + user: switching account never leaks another
// user's calls, and the last known log is available offline.

// MARK: Transport

/// Each app target adapts its own authenticated HTTP client to this one-method protocol.
@MainActor
protocol CallLogHTTP: AnyObject {
    func callLogGet<T: Decodable>(_ path: String) async throws -> T
}

// MARK: DTOs (mirror backend `call_log_service.py`)

enum CallLogDirection: String, Codable, Hashable {
    case inbound, outbound
}

enum CallLogOutcome: String, Codable, Hashable {
    case ringing, active, answered, missed
    case handledElsewhere = "handled_elsewhere"
    case rejected, failed, ended
}

struct CallLogEntry: Codable, Identifiable, Hashable {
    let id: String                       // session id, identical on every client
    var callId: String?
    var direction: CallLogDirection
    var outcome: CallLogOutcome
    var isMissed: Bool
    var state: String
    var destinationType: String
    var transport: String
    var counterpartName: String?
    var counterpartNumber: String?
    var answeredByMe: Bool
    var answeredByUserId: String?
    var answeredByDeviceId: String?
    var claimId: String?
    var claimReference: String?
    var claimNumber: String?
    var claimStatus: String?
    var insuredName: String?
    var durationSeconds: Int?
    var startedAt: Date?
    var answeredAt: Date?
    var endedAt: Date?
    var createdAt: Date
    var updatedAt: Date

    enum CodingKeys: String, CodingKey {
        case id
        case callId = "call_id"
        case direction, outcome
        case isMissed = "is_missed"
        case state
        case destinationType = "destination_type"
        case transport
        case counterpartName = "counterpart_name"
        case counterpartNumber = "counterpart_number"
        case answeredByMe = "answered_by_me"
        case answeredByUserId = "answered_by_user_id"
        case answeredByDeviceId = "answered_by_device_id"
        case claimId = "claim_id"
        case claimReference = "claim_reference"
        case claimNumber = "claim_number"
        case claimStatus = "claim_status"
        case insuredName = "insured_name"
        case durationSeconds = "duration_seconds"
        case startedAt = "started_at"
        case answeredAt = "answered_at"
        case endedAt = "ended_at"
        case createdAt = "created_at"
        case updatedAt = "updated_at"
    }

    /// Name to show; falls back to the number, then to a neutral label.
    var title: String {
        if let name = counterpartName?.trimmingCharacters(in: .whitespaces), !name.isEmpty { return name }
        if let number = counterpartNumber, !number.isEmpty { return number }
        return "Numero privato"
    }

    var isInternal: Bool { destinationType.hasPrefix("internal") }
    var isLive: Bool { outcome == .ringing || outcome == .active }
    /// Number to redial (for internal calls this is the extension / raw destination).
    var redialValue: String? { counterpartNumber?.isEmpty == false ? counterpartNumber : nil }
}

struct CallLogResponse: Codable {
    var items: [CallLogEntry]
    var serverTime: Date
    var hasMore: Bool

    enum CodingKeys: String, CodingKey {
        case items
        case serverTime = "server_time"
        case hasMore = "has_more"
    }
}

enum ContactSection: String, Codable, Hashable {
    case recent, team, rubrica, claim
}

struct ContactSuggestionItem: Codable, Identifiable, Hashable {
    let id: String
    var section: ContactSection
    var kind: String
    var displayName: String
    var detail: String
    var rawDestination: String
    var destinationTypeHint: String      // internal_extension | internal_user | external_phone
    var targetId: String?
    var `extension`: String?
    var claimId: String?
    var claimReference: String?
    var callCount: Int
    var lastCalledAt: Date?

    enum CodingKeys: String, CodingKey {
        case id, section, kind
        case displayName = "display_name"
        case detail
        case rawDestination = "raw_destination"
        case destinationTypeHint = "destination_type_hint"
        case targetId = "target_id"
        case `extension`
        case claimId = "claim_id"
        case claimReference = "claim_reference"
        case callCount = "call_count"
        case lastCalledAt = "last_called_at"
    }

    var isInternal: Bool { destinationTypeHint.hasPrefix("internal") }
}

struct ContactSuggestionsResponse: Codable {
    var items: [ContactSuggestionItem]
}

// MARK: Date decoding (backend sends ISO-8601, with or without fractional seconds)

enum CallLogCoding {
    private static func parse(_ string: String) -> Date? {
        let fractional = ISO8601DateFormatter()
        fractional.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        if let date = fractional.date(from: string) { return date }
        let plain = ISO8601DateFormatter()
        plain.formatOptions = [.withInternetDateTime]
        if let date = plain.date(from: string) { return date }
        // Naive timestamps (no zone) are UTC on the server.
        let naive = DateFormatter()
        naive.locale = Locale(identifier: "en_US_POSIX")
        naive.timeZone = TimeZone(identifier: "UTC")
        for format in ["yyyy-MM-dd'T'HH:mm:ss.SSSSSS", "yyyy-MM-dd'T'HH:mm:ss"] {
            naive.dateFormat = format
            if let date = naive.date(from: string) { return date }
        }
        return nil
    }

    static func makeDecoder() -> JSONDecoder {
        let decoder = JSONDecoder()
        decoder.dateDecodingStrategy = .custom { decoder in
            let container = try decoder.singleValueContainer()
            let string = try container.decode(String.self)
            guard let date = parse(string) else {
                throw DecodingError.dataCorruptedError(in: container, debugDescription: "Bad date \(string)")
            }
            return date
        }
        return decoder
    }

    static func makeEncoder() -> JSONEncoder {
        let encoder = JSONEncoder()
        encoder.dateEncodingStrategy = .iso8601
        return encoder
    }

    static func iso(_ date: Date) -> String {
        let formatter = ISO8601DateFormatter()
        formatter.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        return formatter.string(from: date)
    }
}

// MARK: Store

@MainActor
final class CallLogStore: ObservableObject {
    static let shared = CallLogStore()

    @Published private(set) var entries: [CallLogEntry] = []
    @Published private(set) var isSyncing = false
    @Published private(set) var hasLoadedOnce = false
    @Published private(set) var canLoadMore = false
    @Published private(set) var lastError: String?

    /// Missed inbound calls newer than the last time the user opened the call list.
    @Published private(set) var unseenMissedCount = 0

    private weak var transport: CallLogHTTP?
    private var userKey: String?
    private var cursor: Date?
    private var lastSeenAt: Date?
    private var pollTask: Task<Void, Never>?
    private var syncInFlight = false
    private var pendingResync = false
    private let pageSize = 100
    /// Server clocks and client clocks differ: re-ask a small window to never miss a row.
    private let cursorOverlap: TimeInterval = 5

    private init() {}

    // MARK: Lifecycle

    /// Call after login (and on account switch). Loads the per-user cache, then syncs.
    func configure(userId: String, tenantId: String?, transport: CallLogHTTP) {
        let key = "\(tenantId ?? "-")_\(userId)"
        self.transport = transport
        if userKey != key {
            userKey = key
            entries = []
            cursor = nil
            lastSeenAt = nil
            hasLoadedOnce = false
            canLoadMore = false
            loadCache()
            recomputeUnseen()
        }
        startPolling()
        Task { await sync() }
    }

    /// Call on logout: stop syncing and forget the in-memory log (cache file is per user).
    func reset() {
        pollTask?.cancel()
        pollTask = nil
        transport = nil
        userKey = nil
        entries = []
        cursor = nil
        lastSeenAt = nil
        hasLoadedOnce = false
        canLoadMore = false
        unseenMissedCount = 0
    }

    /// Wire this to the realtime stream (`call_log_changed`, `call_ended`, `incoming_call`) and to
    /// app foreground / network-reachable notifications.
    func requestSync() {
        Task { await sync() }
    }

    func markMissedSeen() {
        lastSeenAt = Date()
        unseenMissedCount = 0
        saveCache()
    }

    // MARK: Sync

    func sync() async {
        guard let transport, userKey != nil else { return }
        if syncInFlight { pendingResync = true; return }
        syncInFlight = true
        isSyncing = true
        defer {
            syncInFlight = false
            isSyncing = false
        }
        do {
            var path = "/api/v1/communications/call-log?limit=\(pageSize)"
            if let cursor {
                path += "&updated_since=\(CallLogCoding.iso(cursor.addingTimeInterval(-cursorOverlap)).urlQueryEscaped)"
            }
            let response: CallLogResponse = try await transport.callLogGet(path)
            merge(response.items)
            cursor = response.serverTime
            if !hasLoadedOnce { canLoadMore = response.hasMore }
            hasLoadedOnce = true
            lastError = nil
            saveCache()
        } catch {
            lastError = (error as? LocalizedError)?.errorDescription ?? error.localizedDescription
        }
        if pendingResync {
            pendingResync = false
            await sync()
        }
    }

    func loadOlder() async {
        guard let transport, canLoadMore, let oldest = entries.last?.createdAt else { return }
        do {
            let path = "/api/v1/communications/call-log?limit=\(pageSize)&before=\(CallLogCoding.iso(oldest).urlQueryEscaped)"
            let response: CallLogResponse = try await transport.callLogGet(path)
            merge(response.items)
            canLoadMore = response.hasMore
            saveCache()
        } catch {
            lastError = (error as? LocalizedError)?.errorDescription ?? error.localizedDescription
        }
    }

    private func merge(_ incoming: [CallLogEntry]) {
        guard !incoming.isEmpty else { return }
        var byId = Dictionary(uniqueKeysWithValues: entries.map { ($0.id, $0) })
        for item in incoming {
            if let existing = byId[item.id], existing.updatedAt > item.updatedAt { continue }
            byId[item.id] = item
        }
        entries = byId.values.sorted { $0.createdAt > $1.createdAt }
        recomputeUnseen()
    }

    private func recomputeUnseen() {
        let seen = lastSeenAt ?? .distantPast
        unseenMissedCount = entries.filter { $0.isMissed && $0.createdAt > seen }.count
    }

    private func startPolling() {
        pollTask?.cancel()
        pollTask = Task { [weak self] in
            while !Task.isCancelled {
                try? await Task.sleep(nanoseconds: 60 * 1_000_000_000)
                await self?.sync()
            }
        }
    }

    // MARK: Cache (per tenant + user)

    private struct Cache: Codable {
        var entries: [CallLogEntry]
        var cursor: Date?
        var lastSeenAt: Date?
        var canLoadMore: Bool
    }

    private var cacheURL: URL? {
        guard let userKey else { return nil }
        let base = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask).first
        guard var dir = base?.appendingPathComponent("PerX", isDirectory: true) else { return nil }
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        dir.appendPathComponent("calllog-\(userKey.replacingOccurrences(of: "/", with: "_")).json")
        return dir
    }

    private func loadCache() {
        guard let url = cacheURL, let data = try? Data(contentsOf: url),
              let cache = try? CallLogCoding.makeDecoder().decode(Cache.self, from: data) else { return }
        entries = cache.entries
        cursor = cache.cursor
        lastSeenAt = cache.lastSeenAt
        canLoadMore = cache.canLoadMore
        hasLoadedOnce = true
    }

    private func saveCache() {
        guard let url = cacheURL else { return }
        let cache = Cache(entries: Array(entries.prefix(500)), cursor: cursor, lastSeenAt: lastSeenAt, canLoadMore: canLoadMore)
        if let data = try? CallLogCoding.makeEncoder().encode(cache) {
            try? data.write(to: url, options: .atomic)
        }
    }
}

// MARK: Suggestions client

/// Tenant- and user-aware dial suggestions (own recents, colleagues, rubrica, assigned claims).
/// Falls back to the last successful answer for the same query when offline.
@MainActor
final class ContactSuggestionsClient {
    static let shared = ContactSuggestionsClient()
    private weak var transport: CallLogHTTP?
    private var memo: [String: [ContactSuggestionItem]] = [:]
    private var memoOwner: String?

    private init() {}

    func configure(userId: String, tenantId: String?, transport: CallLogHTTP) {
        let owner = "\(tenantId ?? "-")_\(userId)"
        if memoOwner != owner { memo = [:]; memoOwner = owner }
        self.transport = transport
    }

    func reset() { memo = [:]; memoOwner = nil; transport = nil }

    func suggestions(matching query: String, limit: Int = 40) async -> [ContactSuggestionItem] {
        let trimmed = query.trimmingCharacters(in: .whitespacesAndNewlines)
        guard let transport else { return memo[trimmed] ?? [] }
        let path = "/api/v1/communications/contacts?limit=\(limit)&q=\(trimmed.urlQueryEscaped)"
        do {
            let response: ContactSuggestionsResponse = try await transport.callLogGet(path)
            memo[trimmed] = response.items
            return response.items
        } catch {
            return memo[trimmed] ?? []
        }
    }
}

private extension String {
    var urlQueryEscaped: String {
        addingPercentEncoding(withAllowedCharacters: CharacterSet.urlQueryAllowed.subtracting(CharacterSet(charactersIn: "+&=#"))) ?? self
    }
}
