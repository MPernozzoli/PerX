//
//  PerXApp.swift
//  PerX
//
//  Created by Massimo Pernozzoli on 13/11/24.
//

import SwiftUI
import AppKit
import UserNotifications

@main
struct PerXApp: App {
    @NSApplicationDelegateAdaptor(AppDelegate.self) var appDelegate
    @StateObject private var authService = GoogleAuthService.shared
    @StateObject private var whatsNewService = WhatsNewService.shared
    @StateObject private var onboardingService = OnboardingService.shared
    @ObservedObject private var persistenceController = PersistenceController.shared
    @State private var showWhatsNew = false
    @State private var showOnboarding = false

    init() {
        // Registra il transport HTTP del Videoperizia service sulla piattaforma
        // corrente (macOS PerX → HubAPIAdapterClient).
        VideoperiziaService.configure(transport: HubAPIAdapterClient.shared)
        CommunicationStartService.configure(transport: HubAPIAdapterClient.shared)
        CommunicationNotificationService.shared.registerNotificationCategories()
        IncomingCallPoller.shared.start()
        // Call log condiviso: sync su avvio/attivazione/rete/SSE, store legati a utente+tenant
        MacCallLogCoordinator.shared.start()
    }
    
    var body: some Scene {
        WindowGroup {
            ZStack {
                // ContentView solo quando autenticato (così non è in memoria sulla splash)
                if authService.isAuthenticated {
                    ContentView()
                        .id("\(authService.userEmail ?? "")-\(ObjectIdentifier(persistenceController.viewContext).hashValue)")
                        .environment(\.managedObjectContext, persistenceController.viewContext)
                        .onAppear {
                            setupFolderScanning()
                            _ = FatturatoCacheInvalidator.shared
                            DispatchQueue.main.asyncAfter(deadline: .now() + 0.5) {
                                if whatsNewService.hasUnseenUpdates {
                                    showWhatsNew = true
                                }
                            }
                        }
                        .background(WindowTitleHider())
                }
                
                // Splash SEMPRE in albero così non viene mai distrutta e .task parte una sola volta
                    SplashScreenView()
                        .environment(\.managedObjectContext, persistenceController.viewContext)
                    .opacity(authService.isAuthenticated ? 0 : 1)
                    .allowsHitTesting(!authService.isAuthenticated)
                    .zIndex(authService.isAuthenticated ? 0 : 1)
                    .onAppear {
                        guard !authService.isAuthenticated else { return }
                        setupFolderScanning()
                        _ = FatturatoCacheInvalidator.shared
                    }
                
                // Onboarding overlay (priorità più alta)
                if showOnboarding {
                    OnboardingView(isPresented: $showOnboarding)
                        .transition(.opacity)
                        .zIndex(1000)
                }
                
                // WhatsNew overlay
                if showWhatsNew {
                    WhatsNewView(isPresented: $showWhatsNew)
                        .transition(.opacity)
                        .zIndex(999)
                }
            }
            .onChange(of: onboardingService.shouldShowOnboarding) { newValue in
                showOnboarding = newValue
            }
            .onChange(of: authService.isAuthenticated) { newValue in
                if newValue {
                    TenantAIKeysService.shared.purgeLegacyClientKeys()
                } else {
                    // Logout: ferma tutti i servizi, ma SEMPRE fuori dal ciclo di rendering SwiftUI
                    DispatchQueue.main.async {
                        handleLogout()
                    }
                }
            }
        }
        .commands {
            CommandGroup(after: .textEditing) {
                Button("Cerca") {
                    NotificationCenter.default.post(
                        name: NSNotification.Name("OpenSearch"),
                        object: nil
                    )
                }
                .keyboardShortcut("f", modifiers: .command)
            }
        }
    }
    
    // MARK: - Logout Handling
    
    private func handleLogout() {
        Task { @MainActor in
            print("[PerXApp] 🚪 Logout rilevato - pulizia servizi")
            
            // Ferma Hub heartbeat
            HubConfigService.shared.stopHeartbeatTimer()
            
            // Ferma monitoring email
            MailViewModel.shared.stopMonitoring()
            
            // Ferma sync claims
            ClaimSyncService.shared.stopBackgroundSync()
            
            // Ferma trigger passivi e canali non più dell'account
            AccountRuntime.stopAll()
            
            // Chiudi tutte le tab aperte
            AppState.shared.closeAllTabs()
            
            print("[PerXApp] ✅ Servizi fermati per logout")
        }
    }
    
    // MARK: - Setup Methods
    
    private func setupFolderScanning() {
        // Inizializza ImportService
        ImportService.configure(with: persistenceController.viewContext)
        
        // Esegui l'inizializzazione in modo asincrono per evitare blocchi
        Task {
            try? await Task.sleep(nanoseconds: 1_000_000_000) // Aspetta 1 secondo
            await CPUThrottler.shared.throttleIfNeeded()

            await MainActor.run {
                // Verifica dipendenze all'avvio
                Task {
                    await CPUThrottler.shared.runAtStartup {
                        print("[PerXApp] Verifica dipendenze sistema...")
                        await DependencyManager.shared.checkAllDependencies()
                    }
                }

                // I file sono ora gestiti internamente in Application Support
                print("[PerXApp] Gestione file interna attiva")

                // Avvia solo i servizi ammessi da questo account.
                if GoogleAuthService.shared.isAuthenticated {
                    Task {
                        await CPUThrottler.shared.runAtStartup {
                            AccountRuntime.applyCurrentProfile()
                        }
                    }
                }

                Task {
                    await CPUThrottler.shared.runAtStartup {
                        if BuildFeatures.localOllamaEnabled {
                            do {
                                try await LocalAIService.shared.startOllamaIfNeeded()
                            } catch {
                                print("[PerXApp] Ollama locale non disponibile: \(error.localizedDescription)")
                            }
                        } else {
                            print("[PerXApp] ℹ️ Ollama sospeso (Release/produzione)")
                        }
                    }
                }
            }
        }
    }
}

// MARK: - AppDelegate per gestire la chiusura dell'app e notifiche push
class AppDelegate: NSObject, NSApplicationDelegate, UNUserNotificationCenterDelegate {
    private var shutdownInProgress = false
    
    func applicationDidFinishLaunching(_ notification: Notification) {
        // Imposta il delegate per le notifiche locali
        UNUserNotificationCenter.current().delegate = self

        Task.detached(priority: .utility) {
            await CPUThrottler.shared.throttleIfNeeded()
            FileService.shared.cleanupClaimsRoot()
        }
        
        // Backfill solleciti consolidati sui sinistri esistenti (una tantum)
        Task { @MainActor in
            await CPUThrottler.shared.runAtStartup {
                await SollecitiBackfillService.shared.runBackfillIfNeeded()
            }
        }
        
        // Osserva notifiche di sleep/wake per gestire la memoria
        NSWorkspace.shared.notificationCenter.addObserver(
            self,
            selector: #selector(handleSystemWillSleep),
            name: NSWorkspace.screensDidSleepNotification,
            object: nil
        )
        
        NSWorkspace.shared.notificationCenter.addObserver(
            self,
            selector: #selector(handleSystemDidWake),
            name: NSWorkspace.screensDidWakeNotification,
            object: nil
        )
    }
    
    @objc private func handleSystemWillSleep() {
        print("[PerXApp] 💤 Sistema in standby - pulizia risorse")
        cleanupResourcesForBackground()
    }
    
    @objc private func handleSystemDidWake() {
        print("[PerXApp] ☀️ Sistema riattivato - ripristino risorse")
        restoreResourcesForForeground()
    }
    
    private func cleanupResourcesForBackground() {
        Task { @MainActor in
            // Pulisci cache media
            MediaCacheService.shared.clearCache()
            
            // Ferma i timer dell'account. La posta resta: la sincronizza il server.
            PassiveTriggerService.shared.stopMonitoring()
            WhatsAppNotificationService.shared.stopPolling()
            
            // Ferma prevenzione sleep
            BackgroundActivityManager.shared.stopPreventingSleep()
            BackgroundActivityManager.shared.stopMonitoring()
            
            // Ferma sync temporanee
            await ClaimSyncService.shared.pauseAllTemporarySyncs()
            
            // La sincronizzazione remota passa dal backend Supabase.
        }
    }
    
    private func restoreResourcesForForeground() {
        Task { @MainActor in
            // Ripristina monitoraggio trigger
            AccountRuntime.applyCurrentProfile()
            
            // Ripristina sync se necessario
            await ClaimSyncService.shared.resumeTemporarySyncsIfNeeded()
            
            // La sincronizzazione remota passa dal backend Supabase.
        }
    }
    
    // MARK: - User Notifications Delegate
    
    /// Mostra notifica anche quando l'app è in primo piano (per WhatsApp)
    func userNotificationCenter(_ center: UNUserNotificationCenter, willPresent notification: UNNotification, withCompletionHandler completionHandler: @escaping (UNNotificationPresentationOptions) -> Void) {
        let userInfo = notification.request.content.userInfo
        
        // Per notifiche WhatsApp, mostra solo se non è la chat attiva
        if let type = userInfo["type"] as? String, type == "whatsapp_message" {
            if let chatId = userInfo["chatId"] as? String {
                Task { @MainActor in
                    if WhatsAppNotificationService.shared.activeChatId == chatId {
                        // Chat attiva - non mostrare
                        completionHandler([])
                    } else {
                        // Chat diversa - mostra banner e suono
                        completionHandler([.banner, .sound])
                    }
                }
                return
            }
        }
        
        // Per altri tipi di notifica, mostra sempre
        completionHandler([.banner, .sound])
    }
    
    func userNotificationCenter(_ center: UNUserNotificationCenter, didReceive response: UNNotificationResponse, withCompletionHandler completionHandler: @escaping () -> Void) {
        let userInfo = response.notification.request.content.userInfo
        
        // Gestisci notifiche di file scaricati/aggiornati
        if let type = userInfo["type"] as? String,
           (type == "new_files" || type == "files_updated"),
           let riferimento = userInfo["riferimento"] as? String {
            
            print("[PerXApp] 📬 Tap su notifica file per sinistro: \(riferimento)")
            
            Task { @MainActor in
                await handleFileNotificationTap(riferimento: riferimento)
            }
        }
        
        // Gestisci notifiche di sinistro reclamato
        if let type = userInfo["type"] as? String,
           type == "sinistro_reclaimed",
           let riferimento = userInfo["riferimento"] as? String {
            
            print("[PerXApp] 📬 Tap su notifica reclamo sinistro: \(riferimento)")
            
            Task { @MainActor in
                await handleSinistroReclaimedTap(riferimento: riferimento)
            }
        }
        
        // Gestisci notifiche WhatsApp
        if let type = userInfo["type"] as? String,
           type == "whatsapp_message",
           let chatId = userInfo["chatId"] as? String {
            
            let chatName = userInfo["chatName"] as? String ?? chatId
            let phoneNumber = userInfo["phoneNumber"] as? String ?? ""
            let sinistroRef = userInfo["sinistroRef"] as? String
            
            print("[PerXApp] 📬 Tap su notifica WhatsApp: \(chatName)")
            
            Task { @MainActor in
                WhatsAppNotificationService.shared.openChatWindow(
                    chatId: chatId,
                    chatName: chatName,
                    phoneNumber: phoneNumber,
                    sinistroRef: sinistroRef?.isEmpty == true ? nil : sinistroRef
                )
            }
        }

        // Gestisci azioni rapide delle chiamate in arrivo
        if let type = userInfo["type"] as? String,
           type == "communication_incoming_call",
           let sessionId = userInfo["sessionId"] as? String {
            let actionType = CommunicationNotificationService.shared.actionType(for: response.actionIdentifier)
            let claimReference = userInfo["claimReference"] as? String

            Task { @MainActor in
                if let actionType {
                    do {
                        let result = try await CommunicationStartService.shared.performNotificationAction(
                            sessionId: sessionId,
                            actionType: actionType
                        )
                        #if os(macOS)
                        if let token = result?.livekitToken {
                            IncomingCallWindowManager.shared.dismiss()
                            RingbackPlayer.shared.stop()
                            CallWindowManager.shared.openCallWindow(
                                token: token,
                                displayName: userInfo["callerName"] as? String ?? "Chiamata in arrivo",
                                isIncoming: true
                            )
                        }
                        #endif
                        if result?.openClaim == true,
                           let claimReference,
                           !claimReference.isEmpty {
                            await handleFileNotificationTap(riferimento: claimReference)
                        }
                    } catch {
                        print("[PerXApp] Errore azione chiamata: \(error)")
                    }
                } else if let claimReference, !claimReference.isEmpty {
                    await handleFileNotificationTap(riferimento: claimReference)
                }
            }
        }
        
        completionHandler()
    }
    
    @MainActor
    private func handleFileNotificationTap(riferimento: String) async {
        let context = PersistenceController.shared.container.viewContext
        let fetchRequest = NSFetchRequest<Sinistro>(entityName: "Sinistro")
        fetchRequest.predicate = NSPredicate(format: "riferimento == %@", riferimento)
        
        guard let sinistro = try? context.fetch(fetchRequest).first else {
            print("[PerXApp] ⚠️ Sinistro \(riferimento) non trovato")
            return
        }
        
        // Attiva l'app prima di aprire il sinistro
        NSApp.activate(ignoringOtherApps: true)
        
        // Apri il sinistro (se già aperto, lo porta in primo piano)
        AppState.shared.openSinistro(sinistro)
        
        // Aspetta un attimo per permettere all'apertura di completarsi
        try? await Task.sleep(nanoseconds: 100_000_000) // 0.1 secondi
        
        // Evidenzia il sinistro aprendo la tab Cartella
        var found = false
        
        // Cerca nella finestra principale
        if let tab = AppState.shared.openTabs.first(where: { $0.sinistro.riferimento == riferimento }),
           let index = AppState.shared.openTabs.firstIndex(where: { $0.id == tab.id }) {
            AppState.shared.openTabs[index].selectedTab = "Cartella"
            AppState.shared.selectedTabId = tab.id
            AppState.shared.selectedView = "sinistri"
            AppState.shared.saveTabs()
            found = true
        } else {
            // Cerca nelle finestre detached
            for (windowId, var windowState) in AppState.shared.detachedWindows {
                if let tab = windowState.tabs.first(where: { $0.sinistro.riferimento == riferimento }),
                   let index = windowState.tabs.firstIndex(where: { $0.id == tab.id }) {
                    windowState.tabs[index].selectedTab = "Cartella"
                    windowState.selectedTabId = tab.id
                    AppState.shared.detachedWindows[windowId] = windowState
                    found = true
                    
                    // Porta la finestra in primo piano
                    if let window = WindowManager.shared.getWindow(identifier: windowId) {
                        window.makeKeyAndOrderFront(nil)
                    }
                    break
                }
            }
        }
        
        // Evidenzia il sinistro con una notifica (solo se trovato)
        if found {
            NotificationCenter.default.post(
                name: NSNotification.Name("HighlightSinistroFromNotification"),
                object: nil,
                userInfo: ["riferimento": riferimento]
            )
        }
    }
    
    @MainActor
    private func handleSinistroReclaimedTap(riferimento: String) async {
        let context = PersistenceController.shared.container.viewContext
        let fetchRequest = NSFetchRequest<Sinistro>(entityName: "Sinistro")
        fetchRequest.predicate = NSPredicate(format: "riferimento == %@", riferimento)
        
        guard let sinistro = try? context.fetch(fetchRequest).first else {
            print("[PerXApp] ⚠️ Sinistro \(riferimento) non trovato")
            return
        }
        
        // Attiva l'app e porta in primo piano
        NSApp.activate(ignoringOtherApps: true)
        
        // Apri il sinistro in una nuova finestra detached
        AppState.shared.openSinistro(sinistro, openInNewWindow: true)
        
        // Evidenzia il sinistro
        try? await Task.sleep(nanoseconds: 200_000_000) // 0.2 secondi
        NotificationCenter.default.post(
            name: NSNotification.Name("HighlightSinistroFromNotification"),
            object: nil,
            userInfo: ["riferimento": riferimento]
        )
    }
    
    // MARK: - App Termination
    
    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        // Se lo shutdown è già in corso, termina immediatamente
        if shutdownInProgress {
            return .terminateNow
        }
        
        print("[PerXApp] 🛑 Chiusura app rilevata")
        shutdownInProgress = true
        
        // WhatsApp Bridge è esterno, non richiede shutdown
        WhatsAppService.shared.stop()
        print("[PerXApp] ✅ Shutdown completato")
        
        return .terminateNow
    }
}

// ViewModifier per nascondere il titolo della finestra
struct WindowTitleHider: NSViewRepresentable {
    func makeNSView(context: Context) -> NSView {
        let view = NSView()
        return view
    }
    
    func updateNSView(_ nsView: NSView, context: Context) {
        DispatchQueue.main.async {
            if let window = nsView.window {
                window.titleVisibility = .hidden
                window.titlebarAppearsTransparent = true
            }
        }
    }
}
