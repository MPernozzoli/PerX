import Foundation
import Network

// MARK: - Adapter HTTP per il call log condiviso

/// Adatta `APIClient.shared` (autenticato, con refresh del token) al protocollo `CallLogHTTP`
/// di `SharedPush/CallLogSync.swift`. I DTO del call log hanno CodingKeys espliciti e date ISO-8601
/// con/senza frazioni: si decodificano i byte grezzi con `CallLogCoding.makeDecoder()`.
@MainActor
final class LiteCallLogTransport: CallLogHTTP {
    static let shared = LiteCallLogTransport()
    private init() {}

    func callLogGet<T: Decodable>(_ path: String) async throws -> T {
        let data = try await APIClient.shared.getData(path)
        do {
            return try CallLogCoding.makeDecoder().decode(T.self, from: data)
        } catch {
            throw APIError.decoding(error)
        }
    }
}

// MARK: - Configurazione tenant/utente + trigger di sincronizzazione

/// Punto unico in cui Lite lega call log e suggerimenti all'identita corrente (tenant + utente)
/// e dichiara i trigger di sync (rete raggiungibile, foreground, eventi realtime/push).
@MainActor
enum LiteCallLog {
    private static let monitor = NWPathMonitor()
    private static var monitorStarted = false
    private static var lastPathSatisfied = true

    /// Dopo login / cambio account / refresh profilo. Cambiare chiave svuota la cache in memoria.
    static func configure(userId: String, tenantId: String?) {
        CallLogStore.shared.configure(userId: userId, tenantId: tenantId, transport: LiteCallLogTransport.shared)
        ContactSuggestionsClient.shared.configure(userId: userId, tenantId: tenantId, transport: LiteCallLogTransport.shared)
        startReachabilityMonitor()
    }

    /// Al logout: dimentica tutto cio che appartiene all'utente uscente.
    static func reset() {
        CallLogStore.shared.reset()
        ContactSuggestionsClient.shared.reset()
    }

    /// Sync immediata e, dopo un attimo, un secondo passaggio: il backend finalizza durata/esito
    /// qualche istante dopo l'evento (chiusura stanza, webhook del provider).
    static func requestSync(followUp: Bool = false) {
        CallLogStore.shared.requestSync()
        guard followUp else { return }
        Task { @MainActor in
            try? await Task.sleep(nanoseconds: 2_500_000_000)
            CallLogStore.shared.requestSync()
        }
    }

    private static func startReachabilityMonitor() {
        guard !monitorStarted else { return }
        monitorStarted = true
        monitor.pathUpdateHandler = { path in
            let satisfied = path.status == .satisfied
            Task { @MainActor in
                // Solo sulla transizione offline -> online.
                if satisfied && !lastPathSatisfied { CallLogStore.shared.requestSync() }
                lastPathSatisfied = satisfied
            }
        }
        monitor.start(queue: DispatchQueue(label: "perx.lite.calllog.reachability"))
    }
}
