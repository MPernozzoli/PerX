import AppKit
import Combine
import Foundation
import Network

/// Collega il call log condiviso (`CallLogStore`) all'app Mac:
/// - adapter `CallLogHTTP` sul trasporto autenticato cloud (stesso token di `CommunicationStartService`);
/// - configura/azzera store e suggerimenti al login, cambio account/tenant e logout;
/// - richiede una sync su avvio, app attiva, rete di nuovo raggiungibile ed eventi SSE.
@MainActor
final class MacCallLogCoordinator: CallLogHTTP {
    static let shared = MacCallLogCoordinator()

    private var cancellables = Set<AnyCancellable>()
    private var activeKey: String?
    private var started = false
    private let stream = CallRealtimeStream()
    private let monitor = NWPathMonitor()
    private var networkWasSatisfied = true

    private let session: URLSession = {
        let config = URLSessionConfiguration.default
        config.timeoutIntervalForRequest = 20
        config.timeoutIntervalForResource = 40
        return URLSession(configuration: config)
    }()

    private init() {}

    // MARK: Avvio

    func start() {
        guard !started else { return }
        started = true

        let auth = GoogleAuthService.shared
        auth.$isAuthenticated
            .merge(with: auth.$userEmail.map { _ in auth.isAuthenticated })
            .sink { [weak self] _ in Task { @MainActor in self?.reconcile() } }
            .store(in: &cancellables)

        NotificationCenter.default.publisher(for: .accountClaimScopeChanged)
            .sink { [weak self] _ in Task { @MainActor in self?.reconcile() } }
            .store(in: &cancellables)

        NotificationCenter.default.publisher(for: NSApplication.didBecomeActiveNotification)
            .sink { [weak self] _ in
                Task { @MainActor in
                    guard self?.activeKey != nil else { return }
                    CallLogStore.shared.requestSync()
                    IncomingCallPoller.shared.refreshNow()
                }
            }
            .store(in: &cancellables)

        monitor.pathUpdateHandler = { [weak self] path in
            let satisfied = path.status == .satisfied
            Task { @MainActor in
                guard let self else { return }
                let regained = satisfied && !self.networkWasSatisfied
                self.networkWasSatisfied = satisfied
                if regained, self.activeKey != nil {
                    CallLogStore.shared.requestSync()
                    IncomingCallPoller.shared.refreshNow()
                }
            }
        }
        monitor.start(queue: DispatchQueue(label: "perx.calllog.network"))

        stream.onEvent = { type in
            switch type {
            case "call_log_changed", "call_ended", "incoming_call":
                CallLogStore.shared.requestSync()
                IncomingCallPoller.shared.refreshNow()
            default:
                break
            }
        }
        stream.onConnected = {
            // Eventi persi mentre lo stream era giu': riallinea.
            CallLogStore.shared.requestSync()
        }

        reconcile()
    }

    /// Applica utente+tenant correnti agli store condivisi (idempotente).
    private func reconcile() {
        let auth = GoogleAuthService.shared
        let email = (auth.userEmail ?? "").trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        guard auth.isAuthenticated, !email.isEmpty else {
            guard activeKey != nil else { return }
            activeKey = nil
            stream.stop()
            CallLogStore.shared.reset()
            ContactSuggestionsClient.shared.reset()
            return
        }
        let tenant = AccountClaimScope.activeTenantId
        let key = "\(tenant)|\(email)"
        guard key != activeKey else { return }
        activeKey = key
        let tenantId: String? = tenant.isEmpty ? nil : tenant
        CallLogStore.shared.configure(userId: email, tenantId: tenantId, transport: self)
        ContactSuggestionsClient.shared.configure(userId: email, tenantId: tenantId, transport: self)
        stream.restart()
    }

    // MARK: CallLogHTTP

    func callLogGet<T: Decodable>(_ path: String) async throws -> T {
        let base = HubConfigService.shared.cloudAPIBaseURL.trimmingCharacters(in: .whitespacesAndNewlines)
        guard let url = URL(string: base + path) else { throw HubClientError.invalidURL }

        func perform(token: String) async throws -> (Data, HTTPURLResponse) {
            var request = URLRequest(url: url)
            request.httpMethod = "GET"
            request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
            request.setValue("application/json", forHTTPHeaderField: "Accept")
            let (data, response) = try await session.data(for: request)
            guard let http = response as? HTTPURLResponse else { throw HubClientError.invalidResponse }
            return (data, http)
        }

        var (data, http) = try await perform(token: try await HubAPIAdapterClient.shared.loginToCloud())
        if http.statusCode == 401 {
            (data, http) = try await perform(token: try await HubAPIAdapterClient.shared.loginToCloud(forceRefresh: true))
        }
        switch http.statusCode {
        case 200..<300: break
        case 401: throw HubClientError.unauthorized
        case 404: throw HubClientError.notFound
        default: throw HubClientError.httpError(http.statusCode)
        }
        do {
            return try CallLogCoding.makeDecoder().decode(T.self, from: data)
        } catch {
            throw HubClientError.decodingError(error.localizedDescription)
        }
    }
}

// MARK: - SSE

/// Client SSE minimale su `/api/v1/realtime/stream` (eventi `incoming_call`, `call_ended`, `call_log_changed`).
/// Si riconnette con backoff; ad ogni riconnessione notifica `onConnected` cosi' lo store puo' fare un delta sync.
@MainActor
final class CallRealtimeStream {
    var onEvent: ((String) -> Void)?
    var onConnected: (() -> Void)?

    private var task: Task<Void, Never>?

    func restart() {
        stop()
        task = Task { [weak self] in await self?.run() }
    }

    func stop() {
        task?.cancel()
        task = nil
    }

    private func run() async {
        var delay: UInt64 = 2
        while !Task.isCancelled {
            do {
                try await connectOnce()
                delay = 2
            } catch is CancellationError {
                return
            } catch {
                // rete assente / sessione scaduta: riprova con backoff
            }
            try? await Task.sleep(nanoseconds: delay * 1_000_000_000)
            delay = min(delay * 2, 30)
        }
    }

    private func connectOnce() async throws {
        let base = HubConfigService.shared.cloudAPIBaseURL.trimmingCharacters(in: .whitespacesAndNewlines)
        guard let url = URL(string: base + "/api/v1/realtime/stream") else { throw HubClientError.invalidURL }
        let token = try await HubAPIAdapterClient.shared.loginToCloud()

        var request = URLRequest(url: url)
        request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        request.setValue("text/event-stream", forHTTPHeaderField: "Accept")
        request.timeoutInterval = 120 // l'heartbeat arriva ogni 30s

        let config = URLSessionConfiguration.default
        config.timeoutIntervalForRequest = 120
        config.timeoutIntervalForResource = 24 * 3600
        let session = URLSession(configuration: config)
        defer { session.invalidateAndCancel() }

        let (bytes, response) = try await session.bytes(for: request)
        guard let http = response as? HTTPURLResponse else { throw HubClientError.invalidResponse }
        if http.statusCode == 401 {
            _ = try? await HubAPIAdapterClient.shared.loginToCloud(forceRefresh: true)
            throw HubClientError.unauthorized
        }
        guard (200..<300).contains(http.statusCode) else { throw HubClientError.httpError(http.statusCode) }

        onConnected?()
        for try await line in bytes.lines {
            if Task.isCancelled { throw CancellationError() }
            guard line.hasPrefix("data:") else { continue }
            let json = line.dropFirst(5).trimmingCharacters(in: .whitespaces)
            guard let data = json.data(using: .utf8),
                  let object = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
                  let type = object["type"] as? String else { continue }
            if type == "error" { throw HubClientError.unauthorized }
            onEvent?(type)
        }
    }
}
