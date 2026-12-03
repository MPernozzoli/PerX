import Foundation

/// Identificativo opaco e stabile per questa installazione di PerX Lite. Non e un identificativo
/// hardware: serve solo al backend per assegnare "chi ha risposto" alla chiamata (answer lease)
/// e per distinguere questo dispositivo dagli altri client dello stesso utente.
/// Stessa chiave/semantica di `Shared/Communication/CommunicationModels.swift`, che il target
/// Lite non compila.
enum CommunicationDeviceIdentity {
    private static let storageKey = "perx.communication.device-id.v1"

    static var current: String {
        if let value = UserDefaults.standard.string(forKey: storageKey), !value.isEmpty {
            return value
        }
        let value = UUID().uuidString.lowercased()
        UserDefaults.standard.set(value, forKey: storageKey)
        return value
    }
}
