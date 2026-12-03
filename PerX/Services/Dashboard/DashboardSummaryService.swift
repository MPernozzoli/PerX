import Foundation
import CoreData

/// Dati di riepilogo per la dashboard (sinistri in gestione, assegnazioni, task per oggi).
@MainActor
final class DashboardSummaryService: ObservableObject {
    static let shared = DashboardSummaryService()
    
    private let lastDashboardOpenKey = "dashboardLastOpenDate"
    private let workSchedule = WorkScheduleManager.shared
    private let calendar = Calendar.current
    
    /// Data oltre cui contare le assegnazioni (ultimo accesso dashboard o inizio giornata).
    var lastOpenDate: Date? {
        get {
            UserDefaults.standard.object(forKey: lastDashboardOpenKey) as? Date
        }
        set {
            if let d = newValue {
                UserDefaults.standard.set(d, forKey: lastDashboardOpenKey)
            } else {
                UserDefaults.standard.removeObject(forKey: lastDashboardOpenKey)
            }
        }
    }
    
    /// Chiamare quando la dashboard viene chiusa / si cambia schermata, per aggiornare "dall'ultimo accesso".
    func markDashboardClosed() {
        lastOpenDate = Date()
    }
    
    /// Data di riferimento per contare le assegnazioni: lastOpenDate se valida, altrimenti inizio giornata.
    func referenceDateForAssignments() -> Date {
        if let last = lastOpenDate, calendar.isDate(last, inSameDayAs: Date()) {
            return last
        }
        return calendar.startOfDay(for: Date())
    }
    
    /// Conta su un contesto di background, così la dashboard non blocca il disegno.
    nonisolated func loadCounts(email: String?, assignmentsSince reference: Date) async -> (gestione: Int, assegnazioni: Int) {
        guard let email = email?.lowercased(), !email.isEmpty else { return (0, 0) }
        let chiusa = StatoManager.StatoSinistro.chiusa.descrizione
        let context = PersistenceController.shared.container.newBackgroundContext()
        return await context.perform {
            let gestione = NSFetchRequest<Sinistro>(entityName: "Sinistro")
            gestione.predicate = NSPredicate(
                format: "(assignedToUserEmail ==[c] %@ OR ownerEmail ==[c] %@) AND (stato != %@ OR stato == nil)",
                email, email, chiusa
            )
            gestione.includesSubentities = false
            let assegnazioni = NSFetchRequest<Sinistro>(entityName: "Sinistro")
            assegnazioni.predicate = NSPredicate(
                format: "(assignedToUserEmail ==[c] %@ OR ownerEmail ==[c] %@) AND dataAssegnazione >= %@",
                email, email, reference as NSDate
            )
            assegnazioni.includesSubentities = false
            return (
                (try? context.count(for: gestione)) ?? 0,
                (try? context.count(for: assegnazioni)) ?? 0
            )
        }
    }

    /// Sinistri attualmente in gestione per l'utente corrente (non chiusi, assegnati a me).
    func sinistriInGestione(context: NSManagedObjectContext, userEmail: String?) -> Int {
        guard let email = userEmail?.lowercased(), !email.isEmpty else { return 0 }
        let chiusa = StatoManager.StatoSinistro.chiusa.descrizione
        let request = NSFetchRequest<Sinistro>(entityName: "Sinistro")
        request.predicate = NSPredicate(
            format: "(assignedToUserEmail ==[c] %@ OR ownerEmail ==[c] %@) AND (stato != %@ OR stato == nil)",
            email, email, chiusa
        )
        request.includesSubentities = false
        return (try? context.count(for: request)) ?? 0
    }
    
    /// Numero di sinistri assegnati all'utente corrente con dataAssegnazione >= referenceDateForAssignments().
    func assegnazioniDallUltimoAccesso(context: NSManagedObjectContext, userEmail: String?) -> Int {
        guard let email = userEmail?.lowercased(), !email.isEmpty else { return 0 }
        let ref = referenceDateForAssignments()
        let request = NSFetchRequest<Sinistro>(entityName: "Sinistro")
        request.predicate = NSPredicate(
            format: "(assignedToUserEmail ==[c] %@ OR ownerEmail ==[c] %@) AND dataAssegnazione >= %@",
            email, email, ref as NSDate
        )
        request.includesSubentities = false
        return (try? context.count(for: request)) ?? 0
    }
    
    /// Task programmate per oggi (prioritarie, da ScheduleManager).
    func taskPerOggi() async -> [ScheduledTask] {
        await ScheduleManager.shared.previewTasks(for: Date())
    }
    
    /// Oggi è un giorno lavorativo?
    var isWorkingDay: Bool {
        workSchedule.isWorkingDay(Date())
    }
    
    /// Siamo oltre l'orario lavorativo di oggi? (true se non è lavorativo o se ora attuale > fine ultimo slot).
    var isPastWorkingHours: Bool {
        guard workSchedule.isWorkingDay(Date()) else { return true }
        let hours = workSchedule.getWorkingHours(for: Date())
        guard let lastSlot = hours.last else { return false }
        let now = Date()
        let comp = calendar.dateComponents([.hour, .minute], from: lastSlot.end)
        let endToday = calendar.date(bySettingHour: comp.hour ?? 18, minute: comp.minute ?? 0, second: 0, of: calendar.startOfDay(for: now)) ?? now
        return now > endToday
    }
    
    /// Contesto per il messaggio "carino": fine settimana / festivo / dopo orario.
    enum DashboardContext {
        case normal
        case nonWorkingDay
        case pastWorkingHours
    }
    
    var dashboardContext: DashboardContext {
        if !isWorkingDay { return .nonWorkingDay }
        if isPastWorkingHours { return .pastWorkingHours }
        return .normal
    }

    /// Riepilogo locale e deterministico da mostrare solo se il modello generativo non può
    /// rispondere. Mantiene utile la dashboard senza attribuire un testo euristico all'IA.
    func fallbackDailyMessage(
        sinistriInGestione: Int,
        assegnazioniRecenti: Int,
        taskTitles: [String],
        studioNewsTitles: [String]
    ) -> String {
        var sentences: [String] = []

        if taskTitles.isEmpty {
            sentences.append("Oggi non hai task programmate.")
        } else if taskTitles.count == 1, let title = taskTitles.first {
            sentences.append("Per oggi è prevista una task: \(title).")
        } else {
            let preview = taskTitles.prefix(2).joined(separator: "; ")
            sentences.append("Per oggi sono previste \(taskTitles.count) task, tra cui \(preview).")
        }

        let claimsText = sinistriInGestione == 1
            ? "Hai 1 sinistro in gestione"
            : "Hai \(sinistriInGestione) sinistri in gestione"
        let assignmentsText = assegnazioniRecenti == 1
            ? "1 nuova assegnazione dall'ultimo accesso"
            : "\(assegnazioniRecenti) nuove assegnazioni dall'ultimo accesso"
        sentences.append("\(claimsText) e \(assignmentsText).")

        if let news = studioNewsTitles.first, !news.isEmpty {
            sentences.append("Novità dello studio: \(news).")
        }

        return sentences.joined(separator: " ")
    }
}
