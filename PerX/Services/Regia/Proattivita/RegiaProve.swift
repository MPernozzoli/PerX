import Foundation

// MARK: - Prove sul testo letto
//
// Il modello locale legge e propone; il worker controlla che ciò che il modello afferma sia scritto
// davvero nei file (IBAN, importi, nomi, frasi di polizza). Funzioni pure, senza dipendenze dall'app:
// il backend riapplica le sue regole all'esito (`regia_proattivita.py`), queste evitano di inviargli
// dati che il testo non sostiene.
// Riferimento: Documentation/Funzionalita/Regia-Agenti-e-Tenant-Chiari.md

enum RegiaProve {
    /// Minuscole, senza accenti, spazi compattati: per confrontare testi OCR e dichiarazioni del modello.
    static func normalizza(_ testo: String) -> String {
        testo
            .folding(options: [.diacriticInsensitive, .caseInsensitive], locale: Locale(identifier: "it_IT"))
            .replacingOccurrences(of: "\\s+", with: " ", options: .regularExpression)
            .trimmingCharacters(in: .whitespacesAndNewlines)
    }

    /// Solo lettere e cifre maiuscole: gli IBAN si scrivono a gruppi, con spazi e a capo diversi.
    static func compatta(_ testo: String) -> String {
        String(testo.uppercased().unicodeScalars.filter { CharacterSet.alphanumerics.contains($0) && $0.isASCII })
    }

    /// Controllo mod-97 di un IBAN (lo stesso del backend, `iban_mod97_ok`).
    static func ibanValido(_ iban: String) -> Bool {
        let c = compatta(iban)
        guard c.count >= 15, c.count <= 34 else { return false }
        var resto = 0
        for carattere in String(c.dropFirst(4)) + String(c.prefix(4)) {
            guard let ascii = carattere.asciiValue else { return false }
            if ascii >= 48, ascii <= 57 {
                resto = (resto * 10 + Int(ascii) - 48) % 97
            } else if ascii >= 65, ascii <= 90 {
                resto = (resto * 100 + Int(ascii) - 55) % 97
            } else {
                return false
            }
        }
        return resto == 1
    }

    /// Gli IBAN italiani (27 caratteri) scritti nel testo che superano il mod-97, in qualunque spaziatura.
    /// Trascrivere cifre non è un compito da modello: qui basta una regola.
    static func ibanItalianiNelTesto(_ testo: String) -> [String] {
        let c = compatta(testo)
        var risultato: [String] = []
        var da = c.startIndex
        while da < c.endIndex,
              let trovato = c.range(of: "IT[0-9]{2}[A-Z][0-9]{10}[0-9A-Z]{12}", options: .regularExpression, range: da..<c.endIndex) {
            let candidato = String(c[trovato])
            if ibanValido(candidato), !risultato.contains(candidato) { risultato.append(candidato) }
            da = c.index(after: trovato.lowerBound)
        }
        return risultato
    }

    /// Quota delle parole (3+ lettere o cifre) di `frase` che compaiono in `testo`: 1 se è tutta scritta lì, 0 se nulla.
    static func quotaNelTesto(_ frase: String, _ testo: String) -> Double {
        let parole = normalizza(frase).split(whereSeparator: { !$0.isLetter && !$0.isNumber }).map(String.init).filter { $0.count >= 3 }
        guard !parole.isEmpty else { return 0 }
        let base = normalizza(testo)
        return Double(parole.filter { base.contains($0) }.count) / Double(parole.count)
    }

    /// Il testo nomina il punto della firma: «firma», o l'intestazione del rigo («per il Contraente», «per l'Assicurato»).
    static func nominaFirma(_ testo: String) -> Bool {
        let normale = normalizza(testo).replacingOccurrences(of: "’", with: "'")
        return ["firma", "per il contraente", "per l'assicurato"].contains { normale.contains($0) }
    }

    static func contieneIBAN(_ iban: String, in testo: String) -> Bool {
        let cercato = compatta(iban)
        guard cercato.count >= 15 else { return false }
        return compatta(testo).contains(cercato)
    }

    /// Tutte le parole del nome (almeno 2 lettere) compaiono nel testo, in qualunque ordine.
    static func contieneNome(_ nome: String, in testo: String) -> Bool {
        let parole = normalizza(nome)
            .split(whereSeparator: { !$0.isLetter })
            .map(String.init)
            .filter { $0.count >= 2 }
        guard !parole.isEmpty else { return false }
        let haystack = normalizza(testo)
        return parole.allSatisfy { haystack.contains($0) }
    }

    /// Stessi nomi a meno di desinenze («fenomeno elettrico» ~ «FENOMENI ELETTRICI»): per riconoscere una garanzia.
    static func nomiSimili(_ a: String, _ b: String) -> Bool {
        func parole(_ testo: String) -> [String] {
            normalizza(testo).split(whereSeparator: { !$0.isLetter }).map(String.init).filter { $0.count >= 3 }
        }
        let prime = parole(a), seconde = parole(b)
        guard !prime.isEmpty, !seconde.isEmpty else { return false }
        return prime.allSatisfy { parola in
            let radice = String(parola.prefix(max(4, parola.count - 2)))
            return seconde.contains { $0.hasPrefix(radice) || parola.hasPrefix(String($0.prefix(max(4, $0.count - 2)))) }
        }
    }

    /// I pezzi di testo che seguono il nome di una voce (partita, garanzia) fino al nome della voce successiva:
    /// un importo vale per quella voce solo se sta lì, non nel blocco accanto. I nomi valgono a meno della
    /// desinenza («Fenomeno elettrico» si trova anche come «FENOMENI ELETTRICI»).
    static func blocchi(dopo nome: String, fino altriNomi: [String], in testo: String, massimo: Int = 260) -> [String] {
        let base = normalizza(testo)
        let chiave = normalizza(nome)
        guard !chiave.isEmpty, let schema = schemaNome(chiave) else { return [] }
        let altri = altriNomi
            .filter { !nomiSimili(nome, $0) }
            .map(normalizza)
            .filter { !$0.isEmpty && $0 != chiave && !chiave.contains($0) && !$0.contains(chiave) }
            .compactMap(schemaNome)
        var risultato: [String] = []
        var inizio = base.startIndex
        while let trovato = base.range(of: schema, options: .regularExpression, range: inizio..<base.endIndex) {
            let da = trovato.upperBound
            var fine = base.index(da, offsetBy: massimo, limitedBy: base.endIndex) ?? base.endIndex
            for altro in altri {
                if let prossimo = base.range(of: altro, options: .regularExpression, range: da..<fine),
                   prossimo.lowerBound < fine {
                    fine = prossimo.lowerBound
                }
            }
            risultato.append(String(base[da..<fine]))
            inizio = da
        }
        return risultato
    }

    /// Il nome (già normalizzato) come espressione regolare: le parole di 5+ lettere perdono le ultime due,
    /// punteggiatura e spazi fra le parole sono intercambiabili.
    private static func schemaNome(_ nome: String) -> String? {
        let parole = nome.split(whereSeparator: { !$0.isLetter && !$0.isNumber }).map(String.init)
        guard !parole.isEmpty else { return nil }
        let corpo = parole.map { parola -> String in
            guard parola.count >= 5 else { return NSRegularExpression.escapedPattern(for: parola) }
            return NSRegularExpression.escapedPattern(for: String(parola.prefix(parola.count - 2))) + "[a-z]*"
        }.joined(separator: "[^a-z0-9]+")
        return "(?<![a-z0-9])" + corpo
    }

    /// Un passaggio citato dal modello (clausola di polizza) deve essere una frase del testo, non una parafrasi.
    static func contienePassaggio(_ frase: String, in testo: String) -> Bool {
        let cercato = normalizza(frase)
        guard cercato.count >= 12 else { return false }
        return normalizza(testo).contains(cercato)
    }

    // MARK: Importi

    /// Importo in euro da un numero o da un testo all'italiana («1.234,56», «€ 99,9»). Negativi e non numeri → nil.
    static func importo(da valore: Any?) -> Decimal? {
        guard let valore, !(valore is NSNull) else { return nil }
        if let numero = valore as? NSNumber {
            if CFGetTypeID(numero) == CFBooleanGetTypeID() { return nil }
            return arrotonda(numero.decimalValue)
        }
        guard var testo = valore as? String else { return nil }
        testo = testo.replacingOccurrences(of: "€", with: "")
            .replacingOccurrences(of: "eur", with: "", options: .caseInsensitive)
            .trimmingCharacters(in: .whitespacesAndNewlines)
            .replacingOccurrences(of: " ", with: "")
        guard !testo.isEmpty, testo.first != "-" else { return nil }
        if testo.contains(",") {
            testo = testo.replacingOccurrences(of: ".", with: "").replacingOccurrences(of: ",", with: ".")
        } else if testo.filter({ $0 == "." }).count > 1 {
            testo = testo.replacingOccurrences(of: ".", with: "")
        } else if let punto = testo.firstIndex(of: ".") {
            // «1.234» è mille duecento trentaquattro, «12.5» è dodici e mezzo.
            if testo[testo.index(after: punto)...].count == 3 { testo = testo.replacingOccurrences(of: ".", with: "") }
        }
        guard let numero = Decimal(string: testo, locale: Locale(identifier: "en_US_POSIX")) else { return nil }
        return arrotonda(numero)
    }

    static func arrotonda(_ valore: Decimal) -> Decimal? {
        guard valore >= 0, valore.isFinite else { return nil }
        var origine = valore
        var risultato = Decimal()
        NSDecimalRound(&risultato, &origine, 2, .plain)
        return risultato
    }

    /// Le scritture con cui un importo può comparire in un documento italiano.
    static func formati(_ importo: Decimal) -> [String] {
        var base = NSDecimalNumber(decimal: importo).stringValue
        if !base.contains(".") {
            base += ".00"
        } else if let punto = base.firstIndex(of: "."), base[base.index(after: punto)...].count == 1 {
            base += "0"
        }
        let parti = base.split(separator: ".", omittingEmptySubsequences: false).map(String.init)
        guard parti.count == 2 else { return [] }
        let migliaia = raggruppa(parti[0], con: ".")
        let migliaiaInglese = raggruppa(parti[0], con: ",")
        return Array(Set([
            "\(parti[0]),\(parti[1])", "\(migliaia),\(parti[1])",
            "\(parti[0]).\(parti[1])", "\(migliaiaInglese).\(parti[1])",
        ]))
    }

    private static func raggruppa(_ intero: String, con separatore: String) -> String {
        var risultato = ""
        for (indice, cifra) in intero.reversed().enumerated() {
            if indice > 0, indice % 3 == 0 { risultato.append(contentsOf: separatore.reversed()) }
            risultato.append(cifra)
        }
        return String(risultato.reversed())
    }

    /// Una percentuale (scoperto, aliquota) scritta come «10%» o «10,5 %».
    static func contienePercentuale(_ valore: Decimal, in testo: String) -> Bool {
        let base = NSDecimalNumber(decimal: valore).stringValue
        for numero in Set([base, base.replacingOccurrences(of: ".", with: ",")]) {
            let escape = NSRegularExpression.escapedPattern(for: numero)
            if testo.range(of: "(?<![0-9.,])\(escape)(?:[.,]0+)?\\s*%", options: .regularExpression) != nil { return true }
        }
        return false
    }

    /// L'importo compare nel testo come numero a sé (non come parte di un numero più lungo).
    static func contieneImporto(_ importo: Decimal, in testo: String) -> Bool {
        !occorrenze(importo, in: testo).isEmpty
    }

    /// Dove un importo compare nel testo, nelle scritture di un documento italiano.
    static func occorrenze(_ importo: Decimal, in testo: String) -> [Range<String.Index>] {
        var trovate: [Range<String.Index>] = []
        for formato in formati(importo) {
            let escape = NSRegularExpression.escapedPattern(for: formato)
            let schema = "(?<![0-9.,])\(escape)(?![0-9]|[.,][0-9])"
            trovate += intervalli(schema, in: testo)
        }
        // «Euro 40»: un importo intero senza decimali vale come prova solo accanto a «€», «euro» o «eur».
        var origine = importo
        var intero = Decimal()
        NSDecimalRound(&intero, &origine, 0, .plain)
        if intero == importo {
            let cifre = NSDecimalNumber(decimal: importo).stringValue
            let dopo = "(?![0-9]|[.,][0-9])"
            trovate += intervalli("(?i)(?:€|\\beuro|\\beur)\\s*\(cifre)\(dopo)", in: testo)
            trovate += intervalli("(?i)(?<![0-9.,])\(cifre)\\s*(?:€|euro\\b|eur\\b)", in: testo)
        }
        return trovate.sorted { $0.lowerBound < $1.lowerBound }
    }

    private static func intervalli(_ schema: String, in testo: String) -> [Range<String.Index>] {
        var risultato: [Range<String.Index>] = []
        var da = testo.startIndex
        while da < testo.endIndex, let trovato = testo.range(of: schema, options: .regularExpression, range: da..<testo.endIndex) {
            risultato.append(trovato)
            da = trovato.upperBound > trovato.lowerBound ? trovato.upperBound : testo.index(after: trovato.lowerBound)
        }
        return risultato
    }

    /// Parole che, davanti a un importo, dicono che non è né una franchigia né un limite (premio, totali…).
    static let etichetteAltre = ["imponibile", "premio", "imposte", "tasse", "totale", "lordo", "netto", "rata", "scoperto"]

    /// L'importo vale per ciò che gli si attribuisce solo se ha davanti (entro 45 caratteri) una delle etichette,
    /// oppure — nelle tabelle, dove l'etichetta è l'intestazione della colonna — se è il primo importo del blocco
    /// e non porta l'etichetta di un'altra cosa (imponibile, premio, totale…). Una riga accanto non basta.
    static func importoEtichettato(_ importo: Decimal, etichette: [String], in blocco: String) -> Bool {
        let base = normalizza(blocco)
        let cercate = etichette.map(normalizza)
        for posizione in occorrenze(importo, in: base) {
            let prima = String(base[..<posizione.lowerBound])
            let vicino = String(prima.suffix(45))
            if cercate.contains(where: { vicino.contains($0) }) { return true }
            if etichetteAltre.contains(where: { vicino.contains($0) }) { continue }
            let altro = "(?i)(?:€|\\beuro\\b|\\beur\\b)\\s*[0-9]|[0-9]{1,3}(?:\\.[0-9]{3})*,[0-9]{2}"
            if prima.range(of: altro, options: .regularExpression) == nil { return true }
        }
        return false
    }
}

// MARK: - Risposte del modello

enum RegiaRisposta {
    /// L'oggetto JSON in una risposta del modello, anche se ha messo recinti ``` o testo attorno.
    static func oggetto(_ testo: String) -> [String: Any]? {
        guard let inizio = testo.firstIndex(of: "{"), let fine = testo.lastIndex(of: "}"), inizio < fine else {
            return nil
        }
        let ritaglio = String(testo[inizio...fine])
        guard let dati = ritaglio.data(using: .utf8),
              let oggetto = try? JSONSerialization.jsonObject(with: dati) as? [String: Any] else { return nil }
        return oggetto
    }

    static func testo(_ valore: Any?) -> String? {
        guard let testo = valore as? String else { return nil }
        let pulito = testo.trimmingCharacters(in: .whitespacesAndNewlines)
        return pulito.isEmpty || pulito.lowercased() == "null" ? nil : pulito
    }

    static func numero(_ valore: Any?) -> Double? {
        if let numero = valore as? NSNumber, CFGetTypeID(numero) != CFBooleanGetTypeID() {
            let valore = numero.doubleValue
            return valore.isFinite ? valore : nil
        }
        if let testo = valore as? String {
            return importo(testo).map { NSDecimalNumber(decimal: $0).doubleValue }
        }
        return nil
    }

    static func intero(_ valore: Any?) -> Int? {
        guard let numero = numero(valore), numero == numero.rounded(), abs(numero) < 1_000_000 else { return nil }
        return Int(numero)
    }

    static func booleano(_ valore: Any?) -> Bool? {
        if let numero = valore as? NSNumber, CFGetTypeID(numero) == CFBooleanGetTypeID() { return numero.boolValue }
        if let testo = (valore as? String)?.lowercased() {
            if ["true", "si", "sì", "yes"].contains(testo) { return true }
            if ["false", "no"].contains(testo) { return false }
        }
        return nil
    }

    static func importo(_ valore: Any?) -> Decimal? { RegiaProve.importo(da: valore) }

    static func elenco(_ valore: Any?) -> [[String: Any]] {
        (valore as? [Any])?.compactMap { $0 as? [String: Any] } ?? []
    }

    /// Confidenza in [0, 1]; qualunque altra cosa vale «non lo so» (nil).
    static func confidenza(_ valore: Any?) -> Double? {
        guard let numero = numero(valore), numero >= 0, numero <= 1 else { return nil }
        return numero
    }
}
