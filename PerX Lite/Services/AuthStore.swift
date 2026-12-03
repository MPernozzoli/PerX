import Foundation
import SwiftUI
import Combine

@MainActor
final class AuthStore: ObservableObject {
    @Published var isAuthenticated: Bool
    @Published var email: String?
    @Published var displayName: String?
    @Published var myExtension: String?
    @Published var myExtensionEnabled: Bool = false
    @Published var tenantId: String?
    @Published var userId: String?
    @Published var roles: [String] = []

    var isCATUser: Bool {
        roles.map { $0.trimmingCharacters(in: .whitespaces).lowercased() }.contains("cat")
    }

    // Identita dell'ultimo profilo caricato: permette di riaprire subito la cache del call log
    // (anche offline) senza aspettare `/profiles/me`. Rimossa al logout.
    private static let cachedUserKey = "lite_profile_user_id"
    private static let cachedTenantKey = "lite_profile_tenant_id"

    init() {
        self.isAuthenticated = APIClient.shared.isLoggedIn
        self.email = APIClient.shared.userEmail
        if isAuthenticated {
            if let uid = UserDefaults.standard.string(forKey: Self.cachedUserKey) {
                let tid = UserDefaults.standard.string(forKey: Self.cachedTenantKey)
                self.userId = uid
                self.tenantId = tid
                LiteCallLog.configure(userId: uid, tenantId: tid)
            }
            Task { await refreshProfile() }
        }
    }

    func login(email: String, password: String) async throws {
        try await APIClient.shared.login(email: email, password: password)
        self.email = APIClient.shared.userEmail
        self.isAuthenticated = true
        await refreshProfile()
    }

    func signInWithGoogle() async throws {
        let tokens = try await GoogleWorkspaceSignIn.shared.signIn(apiBaseURL: APIClient.shared.baseURL)
        APIClient.shared.storeSession(accessToken: tokens.access_token, refreshToken: tokens.refresh_token, email: nil)
        self.isAuthenticated = true
        await refreshProfile()
        if let email = self.email {
            APIClient.shared.storeSession(accessToken: tokens.access_token, refreshToken: tokens.refresh_token, email: email)
        }
    }

    func logout() async {
        await CallSessionShared.shared.endActive()
        await PushDispatcher.shared.unregisterAll()
        APIClient.shared.clearSession()
        LiteCallLog.reset()
        UserDefaults.standard.removeObject(forKey: Self.cachedUserKey)
        UserDefaults.standard.removeObject(forKey: Self.cachedTenantKey)
        self.userId = nil
        self.tenantId = nil
        self.email = nil
        self.displayName = nil
        self.myExtension = nil
        self.myExtensionEnabled = false
        self.roles = []
        self.isAuthenticated = false
    }

    func refreshProfile() async {
        do {
            let me: MeProfileDTO = try await APIClient.shared.get("/api/v1/profiles/me")
            self.myExtension = me.extension_number
            self.myExtensionEnabled = me.extension_enabled ?? false
            guard isAuthenticated else { return }   // logout avvenuto durante la richiesta
            self.tenantId = me.tenant_id
            self.userId = me.id
            UserDefaults.standard.set(me.id, forKey: Self.cachedUserKey)
            UserDefaults.standard.set(me.tenant_id, forKey: Self.cachedTenantKey)
            LiteCallLog.configure(userId: me.id, tenantId: me.tenant_id)
            self.roles = me.roles ?? []
            let full = [me.first_name, me.last_name]
                .compactMap { $0?.trimmingCharacters(in: .whitespaces) }
                .filter { !$0.isEmpty }
                .joined(separator: " ")
            self.displayName = full.isEmpty ? me.email : full
        } catch {
            // Silenzioso: l'UI fallback non mostra il badge se il profilo non è caricato.
        }
    }
}
