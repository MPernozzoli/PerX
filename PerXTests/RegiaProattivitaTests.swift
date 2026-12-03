//
//  RegiaProattivitaTests.swift
//  PerXTests
//
//  Compiti proattivi del worker della Regia: prove sul testo letto, classificazione dei file, atto firmato e
//  IBAN, bozza di perizia con il motore di stima. Dati di fantasia. Il modello locale è sostituito da risposte
//  fisse: si verifica ciò che il worker accetta e ciò che scarta, non la qualità del modello.
//  Documentazione: Documentation/Funzionalita/Regia-Agenti-e-Tenant-Chiari.md
//

import CoreGraphics
import Foundation
import Testing
@testable import PerX

private func d(_ s: String) -> Decimal { Decimal(string: s)! }

// MARK: - Prove sul testo

struct RegiaProveTests {
    @Test func italianAmountsAreReadTheItalianWay() {
        #expect(RegiaProve.importo(da: "1.234,56") == d("1234.56"))
        #expect(RegiaProve.importo(da: "€ 99,9") == d("99.90"))
        #expect(RegiaProve.importo(da: "1.234") == d("1234"))
        #expect(RegiaProve.importo(da: "12.5") == d("12.5"))
        #expect(RegiaProve.importo(da: 250) == d("250"))
        #expect(RegiaProve.importo(da: "-5") == nil)
        #expect(RegiaProve.importo(da: "abc") == nil)
        #expect(RegiaProve.importo(da: NSNull()) == nil)
        #expect(RegiaProve.importo(da: true) == nil)
    }

    @Test func anAmountMustBeWrittenAsANumberOfItsOwn() {
        let testo = "Imponibile € 1.234,56 e acconto di 11.234,56 oltre a 450,00"
        #expect(RegiaProve.contieneImporto(d("1234.56"), in: testo))
        #expect(RegiaProve.contieneImporto(d("450"), in: testo))
        #expect(!RegiaProve.contieneImporto(d("234.56"), in: testo))  // pezzo di 1.234,56
        #expect(!RegiaProve.contieneImporto(d("45"), in: testo))
        #expect(RegiaProve.contieneImporto(d("1234.56"), in: "Totale 1234,56 euro"))
    }

    @Test func anIntegerAmountNeedsACurrencyNextToIt() {
        #expect(RegiaProve.contieneImporto(d("40"), in: "Sostituzione termostato Euro 40"))
        #expect(RegiaProve.contieneImporto(d("40"), in: "Sostituzione termostato 40 euro"))
        #expect(RegiaProve.contieneImporto(d("40"), in: "Termostato € 40"))
        #expect(!RegiaProve.contieneImporto(d("40"), in: "Preventivo n. 40 del 12/03"))
        #expect(!RegiaProve.contieneImporto(d("40"), in: "Euro 400"))
        #expect(!RegiaProve.contieneImporto(d("40.5"), in: "Euro 40"))
    }

    @Test func aBlockRunsFromTheNameToTheNextName() {
        let testo = "Incendio: massimale € 5.000,00 franchigia € 200,00\nFenomeno elettrico: massimale € 1.500,00 franchigia € 150,00"
        let blocchi = RegiaProve.blocchi(dopo: "Fenomeno elettrico", fino: ["Incendio", "Fenomeno elettrico"], in: testo)
        #expect(blocchi.count == 1)
        #expect(RegiaProve.contieneImporto(d("150"), in: blocchi[0]))
        #expect(!RegiaProve.contieneImporto(d("200"), in: blocchi[0]))
        let incendio = RegiaProve.blocchi(dopo: "Incendio", fino: ["Incendio", "Fenomeno elettrico"], in: testo)
        #expect(incendio.count == 1 && RegiaProve.contieneImporto(d("200"), in: incendio[0]))
        #expect(!RegiaProve.contieneImporto(d("150"), in: incendio[0]))
        #expect(RegiaProve.blocchi(dopo: "Furto", fino: [], in: testo).isEmpty)
    }

    @Test func anAmountNeedsItsLabelOrToBeTheFirstOneOfATable() {
        let etichetteFranchigia = ["franchigia"]
        let etichetteLimite = ["massimale", "somma assicurata"]
        // Tabella: la riga accanto (200) non è la franchigia di questa voce.
        let tabella = ": € 150,00 casa e famiglia - sezione incendio spese di ricerca dei guasti € 200,00"
        #expect(RegiaProve.importoEtichettato(d("150"), etichette: etichetteFranchigia, in: tabella))
        #expect(!RegiaProve.importoEtichettato(d("200"), etichette: etichetteFranchigia, in: tabella))
        // Certificato: il premio non è un limite, la somma assicurata sì; l'etichetta davanti vince.
        let certificato = ": imponibile annuo € 122,40 somma assicurata € 15.000,00"
        #expect(RegiaProve.importoEtichettato(d("15000"), etichette: etichetteLimite, in: certificato))
        #expect(!RegiaProve.importoEtichettato(d("122.40"), etichette: etichetteFranchigia, in: certificato))
        #expect(RegiaProve.importoEtichettato(d("200"), etichette: etichetteFranchigia, in: "limite di copertura franchigia € 200,00"))
        #expect(!RegiaProve.importoEtichettato(d("999"), etichette: etichetteFranchigia, in: tabella))
    }

    @Test func aBlockIsFoundWhateverTheEndingsOfTheName() {
        let testo = "FENOMENI ELETTRICI - somma assicurata € 15.000,00 con franchigia € 150,00; INCENDIO E SCOPPIO scoperto 10%"
        let blocchi = RegiaProve.blocchi(dopo: "Fenomeno elettrico", fino: ["Incendio e scoppio", "FENOMENI ELETTRICI"], in: testo)
        #expect(blocchi.count == 1)
        #expect(RegiaProve.contieneImporto(d("150"), in: blocchi[0]) && RegiaProve.contieneImporto(d("15000"), in: blocchi[0]))
        #expect(!blocchi[0].contains("scoperto"))
    }

    @Test func similarGuaranteeNamesDifferOnlyByEnding() {
        #expect(RegiaProve.nomiSimili("fenomeno elettrico", "FENOMENI ELETTRICI"))
        #expect(RegiaProve.nomiSimili("Incendio e scoppio", "INCENDIO E SCOPPIO"))
        #expect(!RegiaProve.nomiSimili("Contenuto", "Fenomeno elettrico"))
        #expect(!RegiaProve.nomiSimili("", "Fenomeno elettrico"))
    }

    @Test func anItalianIbanIsReadByRuleAndCheckedWithMod97() {
        #expect(RegiaProve.ibanValido("IT60X0542811101000000123456"))
        #expect(RegiaProve.ibanValido("it60 x054 2811 1010 0000 0123 456"))
        #expect(!RegiaProve.ibanValido("IT60X0542811101000000123457"))
        let testo = "Codice IBAN\nIT60 X054 2811 1010 0000 0123 456\n______\nFatto a Roma"
        #expect(RegiaProve.ibanItalianiNelTesto(testo) == ["IT60X0542811101000000123456"])
        #expect(RegiaProve.ibanItalianiNelTesto("IBAN IT60 X054 2811 1010 0000 0123 457").isEmpty)  // mod-97 non torna
        #expect(RegiaProve.ibanItalianiNelTesto("nessun iban qui").isEmpty)
    }

    @Test func aHandwritingReadAsTextIsNotInThePrintedText() {
        let pagina = "Fatto in Roma, il 24/11/2026 per il Contraente / Assicurato ( Mario Rossi )"
        #expect(RegiaProve.quotaNelTesto("per il Contraente / Assicurato", pagina) == 1)
        #expect(RegiaProve.quotaNelTesto("( Mario Rossi)", pagina) == 1)
        #expect(RegiaProve.quotaNelTesto("Sonatonal", pagina) == 0)  // la firma che Vision legge come parola
        #expect(RegiaProve.quotaNelTesto("a b", pagina) == 0)
    }

    @Test func theSignatureSpotIsNamedByTheLabelOrByTheLineHeading() {
        #expect(RegiaProve.nominaFirma("Firma dell'assicurato"))
        #expect(RegiaProve.nominaFirma("per il Contraente / Assicurato per Vittoria Assicurazioni S.p.A."))
        #expect(RegiaProve.nominaFirma("per l’Assicurato"))
        #expect(!RegiaProve.nominaFirma("Assicurato: Mario Rossi"))
    }

    @Test func anIbanIsFoundWhateverTheSpacing() {
        let testo = "Coordinate: IT60 X054 2811 1010\n0000 0123 456 intestato a Mario Rossi"
        #expect(RegiaProve.contieneIBAN("IT60X0542811101000000123456", in: testo))
        #expect(RegiaProve.contieneIBAN("it60 x054 2811 1010 0000 0123 456", in: testo))
        #expect(!RegiaProve.contieneIBAN("IT60X0542811101000000123457", in: testo))
        #expect(!RegiaProve.contieneIBAN("IT60", in: testo))
    }

    @Test func namesAndPassagesAreCheckedAgainstTheText() {
        #expect(RegiaProve.contieneNome("Rossi Mario", in: "Intestatario: MARIO ROSSI"))
        #expect(!RegiaProve.contieneNome("Luigi Bianchi", in: "Intestatario: MARIO ROSSI"))
        #expect(RegiaProve.contienePassaggio("sono esclusi i danni indiretti", in: "Art. 3 - Sono   esclusi i danni indiretti di ogni natura"))
        #expect(!RegiaProve.contienePassaggio("danni", in: "danni indiretti"))  // troppo breve per essere una prova
        #expect(RegiaProve.contienePercentuale(d("10"), in: "scoperto del 10% con minimo"))
        #expect(!RegiaProve.contienePercentuale(d("10"), in: "scoperto del 110%"))
    }

    @Test func theModelAnswerIsExtractedEvenWithFencesAndChatter() {
        let risposta = "Ecco:\n```json\n{\"tag\": \"fattura\", \"confidenza\": 0.9}\n```"
        #expect(RegiaRisposta.oggetto(risposta)?["tag"] as? String == "fattura")
        #expect(RegiaRisposta.oggetto("nessun json") == nil)
        let oggetto = RegiaRisposta.oggetto("{\"a\": true, \"n\": 1, \"s\": \"null\"}")
        #expect(RegiaRisposta.booleano(oggetto?["a"]) == true)
        #expect(RegiaRisposta.booleano(oggetto?["n"]) == nil)  // 1 non è «vero»
        #expect(RegiaRisposta.testo(oggetto?["s"]) == nil)
        #expect(RegiaRisposta.confidenza(1.4) == nil)
        #expect(RegiaRisposta.confidenza("0,8") == 0.8)
    }
}

// MARK: - Percorso A: classificazione

struct RegiaClassificaTests {
    private let ammessi: Set<String> = ["fattura", "polizza", "foto_bene", "altro"]

    private func documento(testo: String? = "Fattura n. 12 del cliente", fonte: RegiaPagina.Fonte = .testo, mime: String = "application/pdf", etichette: [String] = []) -> RegiaFile {
        var file = RegiaFile(id: "d1", nome: "scansione.pdf", mime: mime, tagEsistente: nil)
        if let testo { file.pagine = [RegiaPagina(numero: 1, testo: testo, fonte: fonte)] }
        file.etichette = etichette
        return file
    }

    @Test func aKnownTagFromReadTextKeepsItsSourceAndPage() {
        let riga = RegiaClassifica.riga(documento(fonte: .ocr), risposta: ["tag": "fattura", "confidenza": 0.9, "pagina": 1], ammessi: ammessi)
        #expect(riga?["tag"] as? String == "fattura")
        #expect(riga?["fonte"] as? String == "ocr")
        #expect(riga?["pagina"] as? Int == 1)
        #expect(riga?["document_id"] as? String == "d1")
    }

    @Test func aTagOutsideTheVocabularyIsDropped() {
        #expect(RegiaClassifica.riga(documento(), risposta: ["tag": "fattura_inventata", "confidenza": 0.9], ammessi: ammessi) == nil)
        #expect(RegiaClassifica.riga(documento(), risposta: ["confidenza": 0.9], ammessi: ammessi) == nil)
    }

    @Test func withoutReadableTextTheFileNameAloneNeverReachesTheThreshold() {
        let riga = RegiaClassifica.riga(documento(testo: nil), risposta: ["tag": "fattura", "confidenza": 0.99], ammessi: ammessi)
        #expect(riga?["fonte"] as? String == "nome_file")
        #expect((riga?["confidenza"] as? Double ?? 1) <= 0.6)
    }

    @Test func aPhotoNeedsAnImageWithVisualHintsToBeTrusted() {
        let foto = documento(testo: nil, mime: "image/jpeg", etichette: ["washing machine", "indoor"])
        let buona = RegiaClassifica.riga(foto, risposta: ["tag": "foto_bene", "confidenza": 0.99], ammessi: ammessi)
        #expect(buona?["fonte"] as? String == "immagine")
        #expect((buona?["confidenza"] as? Double ?? 1) <= 0.85)
        let senzaIndizi = RegiaClassifica.riga(documento(testo: nil, mime: "image/jpeg"), risposta: ["tag": "foto_bene", "confidenza": 0.99], ammessi: ammessi)
        #expect((senzaIndizi?["confidenza"] as? Double ?? 1) <= 0.5)
        // Un PDF non è una fotografia, qualunque cosa dica il modello.
        let pdf = RegiaClassifica.riga(documento(), risposta: ["tag": "foto_bene", "confidenza": 0.99], ammessi: ammessi)
        #expect((pdf?["confidenza"] as? Double ?? 1) <= 0.5)
    }

    @Test func theWholeTaskReportsRowsAndPostponesWhenTheModelIsAway() async {
        var ambiente = ambienteDiProva(file: [documento()])
        ambiente.modello = { _ in .risposta(["tag": "fattura", "confidenza": 0.9, "pagina": 1]) }
        let esito = await RegiaClassifica.esegui(ambiente, input: ["tag_ammessi": Array(ammessi)])
        #expect(esito.ok && !esito.rinviato)
        #expect((esito.output["classificazioni"] as? [[String: Any]])?.count == 1)

        ambiente.modello = { _ in .nonDisponibile }
        let rimandato = await RegiaClassifica.esegui(ambiente, input: ["tag_ammessi": Array(ammessi)])
        #expect(!rimandato.ok && rimandato.rinviato)

        let senzaVocabolario = await RegiaClassifica.esegui(ambiente, input: [:])
        #expect(!senzaVocabolario.ok && !senzaVocabolario.rinviato)
    }
}

// MARK: - Inchiostro della firma

struct RegiaInchiostroTests {
    private func bianco(_ l: Int = 600, _ a: Int = 400) -> (larghezza: Int, altezza: Int, pixel: [UInt8]) {
        (l, a, [UInt8](repeating: 255, count: l * a))
    }

    private func segna(_ p: inout [UInt8], larghezza: Int, rettangolo: CGRect) {
        for y in Int(rettangolo.minY)..<Int(rettangolo.maxY) {
            for x in Int(rettangolo.minX)..<Int(rettangolo.maxX) { p[y * larghezza + x] = 0 }
        }
    }

    private let etichetta = CGRect(x: 40, y: 200, width: 120, height: 20)

    private func misura(_ pixel: [UInt8], _ l: Int, _ a: Int, stampato: [CGRect] = []) -> RegiaInchiostro.Zona? {
        RegiaInchiostro.migliore(bitmap: RegiaBitmapGrigio(larghezza: l, altezza: a, pixel: pixel), etichette: [etichetta], stampato: stampato)
    }

    @Test func aScribbleAboveTheLabelIsASignature() {
        var (l, a, p) = bianco()
        // Uno scarabocchio: tratti diagonali sopra l'etichetta.
        for i in 0..<60 {
            let x = 60 + i * 2, y = 150 + (i % 6) * 6
            segna(&p, larghezza: l, rettangolo: CGRect(x: x, y: y, width: 3, height: 14))
        }
        #expect(misura(p, l, a)?.firmaPlausibile == true)
    }

    @Test func aBlankPageAThinUnderlineOrABorderIsNotASignature() {
        var (l, a, p) = bianco()
        #expect(misura(p, l, a)?.firmaPlausibile == false)
        segna(&p, larghezza: l, rettangolo: CGRect(x: 40, y: 195, width: 300, height: 2))  // sottolineatura
        #expect(misura(p, l, a)?.firmaPlausibile == false)
        segna(&p, larghezza: l, rettangolo: CGRect(x: 200, y: 120, width: 2, height: 90))  // bordo verticale
        #expect(misura(p, l, a)?.firmaPlausibile == false)
    }

    @Test func aFewRowsOfResidueOnALargePageAreNotASignature() {
        // Su una pagina alta 1584 px servono almeno ~19 righe di inchiostro: 9 righe sono il bordo di un testo stampato.
        let residuo = RegiaInchiostro.Zona(frazione: 0.0055, righe: 9, colonne: 153, altezzaPagina: 1584, larghezzaPagina: 1224)
        let firma = RegiaInchiostro.Zona(frazione: 0.0615, righe: 62, colonne: 265, altezzaPagina: 1584, larghezzaPagina: 1224)
        #expect(!residuo.firmaPlausibile && firma.firmaPlausibile)
    }

    @Test func printedTextIsNotCountedAsInk() {
        var (l, a, p) = bianco()
        // Una riga di «lettere»: blocchetti distanziati, come testo stampato.
        let testo = CGRect(x: 40, y: 150, width: 200, height: 18)
        for i in 0..<20 { segna(&p, larghezza: l, rettangolo: CGRect(x: 40 + i * 10, y: 150, width: 6, height: 18)) }
        #expect(misura(p, l, a)?.firmaPlausibile == true)  // senza maschera sembra inchiostro
        #expect(misura(p, l, a, stampato: [testo])?.firmaPlausibile == false)
    }
}

// MARK: - Percorso B: atto firmato

struct RegiaAttoTests {
    static let iban = "IT60X0542811101000000123456"
    static let atto = "ATTO DI LIQUIDAZIONE\nLiquidazione di € 1.200,00 a Mario Rossi.\nIBAN IT60 X054 2811 1010 0000 0123 456 intestato a Mario Rossi\nFirma dell'assicurato"

    private func file(id: String = "a1", testo: String = atto, firmato: Bool = true) -> RegiaFile {
        var f = RegiaFile(id: id, nome: "atto.pdf", mime: "application/pdf", tagEsistente: nil)
        f.pagine = [RegiaPagina(numero: 2, testo: testo, fonte: .ocr)]
        if firmato { f.firma.paginaInchiostro = 2; f.firma.inchiostro = 0.012 }
        return f
    }

    @Test func whatTheModelClaimsCountsOnlyIfItIsWrittenInTheFile() {
        let letta = RegiaAtto.lettura(
            da: ["tipo": "atto_di_liquidazione", "iban": Self.iban, "intestatario": "Mario Rossi", "importo": "1.200,00"], file: file()
        )
        #expect(letta.eAtto && letta.iban == Self.iban && letta.intestatario == "Mario Rossi" && letta.importo == d("1200"))

        let inventata = RegiaAtto.lettura(
            da: ["tipo": "atto_di_liquidazione", "iban": "IT60X0542811101000000999999", "intestatario": "Luigi Bianchi", "importo": "9.999,00"],
            file: file()
        )
        // L'IBAN inventato non vale; quello davvero scritto nel testo si legge con una regola, e lo si segnala.
        #expect(inventata.iban == Self.iban && inventata.avvisi.contains { $0.contains("con una regola") })
        #expect(inventata.intestatario == nil && inventata.importo == nil)

        // Un documento che non parla di liquidazione non è l'atto, anche se il modello lo dice.
        #expect(!RegiaAtto.lettura(da: ["tipo": "atto_di_liquidazione"], file: file(testo: "Estratto conto del mese")).eAtto)
    }

    @Test func aSignedActWithOneIbanIsReadyForTheBackendToCheck() {
        let lettura = RegiaAtto.Lettura(eAtto: true, iban: Self.iban, intestatario: "Mario Rossi", importo: d("1200"))
        let uscita = RegiaAtto.unisci([(file(), lettura)], avvisi: [])
        #expect(uscita["e_atto"] as? Bool == true && uscita["firmato"] as? Bool == true)
        #expect(uscita["iban"] as? String == Self.iban && uscita["importo"] as? String == "1200")
        #expect(uscita["documento_id"] as? String == "a1" && uscita["pagina_firma"] as? Int == 2)
    }

    @Test func withoutADetectedSignatureTheActIsNotSigned() {
        let lettura = RegiaAtto.Lettura(eAtto: true, iban: Self.iban, intestatario: "Mario Rossi", importo: d("1200"))
        let uscita = RegiaAtto.unisci([(file(firmato: false), lettura)], avvisi: [])
        #expect(uscita["firmato"] as? Bool == false)
        #expect((uscita["avvisi"] as? [String])?.contains { $0.contains("Nessuna firma") } == true)
    }

    @Test func differentIbansAreNeverResolvedByTheWorker() {
        let atto = RegiaAtto.Lettura(eAtto: true, iban: Self.iban, intestatario: "Mario Rossi", importo: d("1200"))
        let altro = RegiaAtto.Lettura(eAtto: false, iban: "GB82WEST12345698765432", intestatario: "Luigi Bianchi")
        let uscita = RegiaAtto.unisci([(file(), atto), (file(id: "b1"), altro)], avvisi: [])
        #expect(uscita["iban"] == nil)
        #expect((uscita["avvisi"] as? [String])?.contains { $0.contains("IBAN diversi") } == true)
    }

    @Test func noRecognisedActMeansNoAct() {
        let altro = RegiaAtto.Lettura(eAtto: false, iban: Self.iban)
        let uscita = RegiaAtto.unisci([(file(), altro)], avvisi: [])
        #expect(uscita["e_atto"] as? Bool == false && uscita["firmato"] as? Bool == false)
    }

    @Test func theIbanCanComeFromASeparateIbanDocument() {
        let atto = RegiaAtto.Lettura(eAtto: true, iban: nil, intestatario: nil, importo: d("1200"))
        let documentoIban = RegiaAtto.Lettura(eAtto: false, iban: Self.iban, intestatario: "Mario Rossi")
        let uscita = RegiaAtto.unisci([(file(), atto), (file(id: "i1"), documentoIban)], avvisi: [])
        #expect(uscita["iban"] as? String == Self.iban && uscita["iban_documento_id"] as? String == "i1")
        #expect(uscita["intestatario"] as? String == "Mario Rossi")
    }

    @Test func theWholeTaskUsesOnlyReadableAttachments() async {
        var ambiente = ambienteDiProva(file: [file()], mail: RegiaMail(oggetto: "Atto firmato", da: "cliente@example.org", corpo: "In allegato"))
        ambiente.modello = { _ in
            .risposta(["tipo": "atto_di_liquidazione", "iban": Self.iban, "intestatario": "Mario Rossi", "importo": "1.200,00"])
        }
        let esito = await RegiaAtto.esegui(ambiente, input: ["email_id": "m1"])
        #expect(esito.ok)
        #expect(esito.output["iban"] as? String == Self.iban)
        ambiente.modello = { _ in .nonDisponibile }
        #expect(await RegiaAtto.esegui(ambiente, input: [:]).rinviato)
    }
}

// MARK: - Percorsi C e D: bozza di perizia

struct RegiaBozzaTests {
    static let polizza = """
    POLIZZA DI FANTASIA N. 000/TEST - Contraente: Mario Rossi
    Garanzia Fenomeno elettrico
    Partita Contenuto: somma assicurata € 20.000,00
    Fenomeno elettrico: massimale € 1.500,00 con franchigia € 150,00
    Art. 12 - Esclusioni: sono esclusi i danni indiretti di qualsiasi natura, quali il mancato uso o profitto.
    Criterio di indennizzo: valore a nuovo.
    """
    static let denuncia = "Denuncia di sinistro: a causa di un fulmine si è guastata la lavatrice della cucina."
    static let fattura = """
    Fattura n. 12 - Riparazione lavatrice
    Scheda elettronica € 300,00
    Manodopera € 80,00
    Ricerca guasto € 20,00
    Noleggio lavatrice sostitutiva € 50,00
    Imponibile € 450,00 IVA 22% € 99,00 Totale € 549,00
    """

    private func file(_ id: String, _ tag: String, _ testo: String) -> RegiaFile {
        var f = RegiaFile(id: id, nome: "\(tag).pdf", mime: "application/pdf", tagEsistente: tag)
        f.pagine = [RegiaPagina(numero: 1, testo: testo, fonte: .testo)]
        return f
    }

    private func voce(_ descrizione: String, _ importo: String, _ categoria: String) -> [String: Any] {
        ["descrizione": descrizione, "importo": importo, "categoria": categoria, "bene": "lavatrice", "pagina": 1]
    }

    private func risposte(totaleRighe: String = "450,00") -> (String) -> RegiaModello {
        { prompt in
            if prompt.contains("dati economici") {
                return .risposta([
                    "partite": [["nome": "Contenuto", "somma_assicurata": "20.000,00", "pagina": 1]],
                    "garanzie": [["nome": "Fenomeno elettrico", "massimale": "1.500,00", "franchigia": "150,00", "pagina": 1]],
                    "criterio": "valore a nuovo",
                ])
            }
            if prompt.contains("clausole che escludono") {
                return .risposta(["clausole": [[
                    "categoria": "danni_indiretti", "riferimento": "Art. 12", "pagina": 1,
                    "testo": "sono esclusi i danni indiretti di qualsiasi natura, quali il mancato uso o profitto",
                ]]])
            }
            if prompt.contains("beni danneggiati") {
                return .risposta(["beni": [["nome": "lavatrice", "genere": "f"]]])
            }
            return .risposta([
                "voci": [
                    voce("Scheda elettronica", "300,00", "ricambio_elettrico"),
                    voce("Manodopera", "80,00", "manodopera"),
                    voce("Ricerca guasto", "20,00", "ricerca_guasto"),
                    voce("Noleggio lavatrice sostitutiva", "50,00", "danno_immateriale"),
                ],
                "imponibile": totaleRighe, "iva": "99,00", "totale": "549,00", "iva_inclusa_negli_importi": false,
            ])
        }
    }

    private final class Registro {
        var revisioni: [(numero: Int, input: StimaInput, calcolo: StimaCalcolo)] = []
        var clausole: [[String: Any]] = []
    }

    private func ambiente(registro: Registro, polizze: [RegiaFile]? = nil, modello: @escaping (String) -> RegiaModello) -> RegiaAmbiente {
        var amb = ambienteDiProva(
            file: (polizze ?? [file("pol", "polizza", Self.polizza)]) + [file("den", "denuncia", Self.denuncia), file("fat", "fattura", Self.fattura)],
            pratica: RegiaPratica(riferimento: "FANTASIA-1", garanzia: "Fenomeno elettrico")
        )
        amb.modello = { modello($0) }
        amb.esclusioni = { voci, clausole in
            registro.clausole = clausole
            return voci.compactMap { voce in
                guard let id = voce["id"] as? String else { return nil }
                let immateriale = voce["categoria"] as? String == "danno_immateriale"
                return RegiaDecisioneEsclusione(
                    id: id, ammessa: !immateriale, motivo: immateriale ? "danno_indiretto" : nil,
                    regola: immateriale ? "ESC-IMMATERIALE" : nil, riferimento: immateriale ? "Art. 12" : nil,
                    confidenza: immateriale ? "alta" : "nessuna", nota: "", categoria: voce["categoria"] as? String ?? "altro"
                )
            }
        }
        amb.prossimaRevisione = { 1 }
        amb.salvaRevisione = { numero, input, calcolo, _ in registro.revisioni.append((numero, input, calcolo)) }
        return amb
    }

    private let input: [String: Any] = [
        "categorie_voce": ["ricambio_elettrico", "manodopera", "ricerca_guasto", "danno_immateriale", "altro"],
        "categorie_clausola": ["danni_indiretti", "usura_vetusta"],
    ]

    @Test func aCompleteDraftIsCalculatedByTheEngineAndSavedAsARevision() async throws {
        let registro = Registro()
        let esito = await RegiaBozza.esegui(ambiente(registro: registro, modello: risposte()), input: input)
        #expect(esito.ok && esito.output["parziale"] == nil)
        let revisione = try #require(registro.revisioni.first)
        #expect(revisione.numero == 1 && esito.output["revision_number"] as? Int == 1)

        // Imponibile ammesso 400 + IVA 22% (88) − franchigia 150 = 338: il noleggio (50) è un danno immateriale.
        #expect(revisione.calcolo.totali.liquidabile == d("338"))
        #expect(esito.output["liquidabile"] as? String == "338")
        #expect(revisione.input.garanzie.first?.massimale == d("1500"))
        #expect(revisione.input.garanzie.first?.franchigia == d("150"))
        #expect(revisione.input.partite.first?.sommaAssicurata == d("20000"))

        let escluse = try #require(esito.output["voci_escluse"] as? [[String: Any]])
        #expect(escluse.count == 1 && escluse.first?["motivo"] as? String == "danno_indiretto")
        #expect(escluse.first?["riferimento"] as? String == "Art. 12")
        let escluso = try #require(revisione.input.beni.first?.voci.first { !$0.ammessa })
        #expect(escluso.motivoEsclusione == .dannoIndiretto && escluso.descrizione.contains("Noleggio"))
        // Ogni dato porta il documento da cui viene.
        let fonti = try #require(esito.output["fonti"] as? [[String: Any]])
        #expect(fonti.allSatisfy { $0["documento_id"] != nil && $0["livello"] as? String == "L1" })
        // La clausola citata arriva alla tabella delle esclusioni, con la frase copiata dalla polizza.
        #expect(registro.clausole.first?["categoria"] as? String == "danni_indiretti")
    }

    @Test func rowsThatDoNotAddUpToTheTotalAreNotUsedAndNothingIsInvented() async {
        let registro = Registro()
        // Il modello «dimentica» tre righe: la somma (300) non torna con l'imponibile scritto nel testo (450).
        let righeIncomplete: (String) -> RegiaModello = { prompt in
            guard case .risposta(var r) = self.risposte()(prompt), r["voci"] != nil else { return self.risposte()(prompt) }
            r["voci"] = [self.voce("Scheda elettronica", "300,00", "ricambio_elettrico")]
            return .risposta(r)
        }
        let esito = await RegiaBozza.esegui(ambiente(registro: registro, modello: righeIncomplete), input: input)
        #expect(esito.ok && esito.output["parziale"] as? Bool == true)
        #expect((esito.output["mancanti"] as? [String])?.contains { $0.contains("riconciliata") } == true)
        #expect(registro.revisioni.isEmpty)
    }

    @Test func anAmountThatIsNotInTheDocumentDropsTheRow() async {
        let registro = Registro()
        let importoInventato: (String) -> RegiaModello = { prompt in
            guard case .risposta(var r) = self.risposte()(prompt), var voci = r["voci"] as? [[String: Any]] else { return self.risposte()(prompt) }
            voci[0]["importo"] = "310,00"
            r["voci"] = voci
            return .risposta(r)
        }
        let esito = await RegiaBozza.esegui(ambiente(registro: registro, modello: importoInventato), input: input)
        #expect(esito.output["parziale"] as? Bool == true && registro.revisioni.isEmpty)
        #expect((esito.output["avvisi"] as? [String])?.contains { $0.contains("non è nel testo") } == true)
    }

    @Test func aMissingPolicyLimitOrAnUnconfirmedAmountMakesTheDraftPartial() async {
        let registro = Registro()
        let conMassimaleInventato: (String) -> RegiaModello = { prompt in
            guard case .risposta(var r) = self.risposte()(prompt), r["garanzie"] != nil else { return self.risposte()(prompt) }
            r["partite"] = []
            r["garanzie"] = [["nome": "Fenomeno elettrico", "massimale": "9.999,00", "franchigia": "150,00"]]
            return .risposta(r)
        }
        let esito = await RegiaBozza.esegui(ambiente(registro: registro, modello: conMassimaleInventato), input: input)
        #expect(esito.output["parziale"] as? Bool == true)
        #expect((esito.output["mancanti"] as? [String])?.contains { $0.contains("massimale") } == true)
        #expect(registro.revisioni.isEmpty)
    }

    @Test func aPolicyClauseThatIsNotInTheTextIsDropped() async {
        let registro = Registro()
        let parafrasi: (String) -> RegiaModello = { prompt in
            if prompt.contains("clausole che escludono") {
                return .risposta(["clausole": [["categoria": "danni_indiretti", "riferimento": "Art. 99", "testo": "il danno indiretto non è mai risarcibile"]]])
            }
            return self.risposte()(prompt)
        }
        _ = await RegiaBozza.esegui(ambiente(registro: registro, modello: parafrasi), input: input)
        #expect(registro.clausole.isEmpty)
    }

    @Test func aValueTheModelClaimsButTheBlockDoesNotShowStaysOutAndKeepsTheDraftPartial() async {
        let registro = Registro()
        // «200,00» non è scritto in nessun punto della polizza: non diventa una franchigia, e nemmeno «nessuna franchigia».
        let franchigiaInventata: (String) -> RegiaModello = { prompt in
            guard case .risposta(var r) = self.risposte()(prompt), r["garanzie"] != nil else { return self.risposte()(prompt) }
            r["garanzie"] = [["nome": "Fenomeno elettrico", "massimale": "1.500,00", "franchigia": "200,00"]]
            return .risposta(r)
        }
        let esito = await RegiaBozza.esegui(ambiente(registro: registro, modello: franchigiaInventata), input: input)
        #expect(esito.output["parziale"] as? Bool == true && registro.revisioni.isEmpty)
        #expect((esito.output["mancanti"] as? [String])?.contains { $0.contains("franchigia") } == true)
    }

    @Test func anAmountCountsOnlyInsideTheBlockOfItsOwnGuarantee() {
        let polizza = file("pol", "polizza", """
        Incendio e scoppio: massimale € 5.000,00 franchigia € 200,00
        Fenomeno elettrico: massimale € 1.500,00 franchigia € 150,00
        """)
        var avvisi: [String] = []
        let letto = RegiaBozza.economia([
            "garanzie": [
                ["nome": "Incendio e scoppio", "massimale": "5.000,00", "franchigia": "200,00"],
                ["nome": "Fenomeno elettrico", "massimale": "1.500,00", "franchigia": "200,00"],  // la franchigia è quella accanto
            ],
        ], polizza: polizza, avvisi: &avvisi)
        #expect(letto.garanzie.count == 2)
        #expect(letto.garanzie[0].franchigia == d("200") && letto.garanzie[0].incerti.isEmpty)
        #expect(letto.garanzie[1].massimale == d("1500"))
        #expect(letto.garanzie[1].franchigia == 0 && letto.garanzie[1].incerti == ["franchigia"])
        #expect(avvisi.contains { $0.contains("non confermato nel blocco") })
    }

    @Test func aNeighbouringTableRowIsNotTheDeductible() {
        let condizioni = file("cga", "polizza", """
        Applicazione delle franchigie
        ACQUA CONDOTTA € 100,00
        FENOMENI ELETTRICI € 150,00
        SPESE DI RICERCA E RIPARAZIONE DEI GUASTI € 200,00
        """)
        var avvisi: [String] = []
        let sbagliata = RegiaBozza.economia([
            "garanzie": [["nome": "Fenomeno elettrico", "franchigia": "200,00"]],
        ], polizza: condizioni, avvisi: &avvisi)
        #expect(sbagliata.garanzie.first?.franchigia == 0 && sbagliata.garanzie.first?.incerti == ["franchigia"])
        var altri: [String] = []
        let giusta = RegiaBozza.economia([
            "garanzie": [["nome": "Fenomeno elettrico", "franchigia": "150,00"]],
        ], polizza: condizioni, avvisi: &altri)
        #expect(giusta.garanzie.first?.franchigia == d("150") && giusta.garanzie.first?.incerti.isEmpty == true)
    }

    @Test func aGuaranteeReadAsALotIsNotALot() {
        let polizza = file("pol", "polizza", "Fenomeni elettrici: somma assicurata € 15.000,00. Fenomeno elettrico: massimale € 15.000,00")
        var avvisi: [String] = []
        let letto = RegiaBozza.economia([
            "partite": [["nome": "FENOMENI ELETTRICI", "somma_assicurata": "15.000,00"]],
            "garanzie": [["nome": "Fenomeno elettrico", "massimale": "15.000,00"]],
        ], polizza: polizza, avvisi: &avvisi)
        #expect(letto.partite.isEmpty)
        #expect(letto.garanzie.first?.massimale == d("15000"))
        #expect(avvisi.contains { $0.contains("coincide con una garanzia") })
    }

    @Test func anEstimateWithOnlyATotalIsTakenVatIncludedAndSaysSo() {
        let preventivo = file("prev", "preventivo", "Preventivo frigorifero. Riparazione Euro 150 Termostato Euro 40 Totale Euro 190")
        var avvisi: [String] = []
        let letta = RegiaBozza.fatturaLetta([
            "voci": [voce("Riparazione", "150", "manodopera"), voce("Termostato", "40", "ricambio_elettrico")],
            "totale": "190",
        ], documento: preventivo, categorie: ["manodopera", "ricambio_elettrico", "altro"], avvisi: &avvisi)
        #expect(letta?.voci.count == 2 && letta?.ivaInclusa == true)
        #expect(avvisi.contains { $0.contains("IVA non indicata") })
        // Se le righe non tornano con il totale scritto, il documento non contribuisce.
        var altri: [String] = []
        let sbagliata = RegiaBozza.fatturaLetta([
            "voci": [voce("Riparazione", "150", "manodopera")], "totale": "190",
        ], documento: preventivo, categorie: ["manodopera", "altro"], avvisi: &altri)
        #expect(sbagliata == nil && altri.contains { $0.contains("righe non utilizzabili") })
    }

    @Test func theLotFollowsTheKindOfDamagedItemOnlyWhenTheRuleIsUnambiguous() {
        let fabbricato = RegiaBozza.Partita(nome: "FABBRICATO", somma: d("286000"), pagina: nil)
        let contenuto = RegiaBozza.Partita(nome: "CONTENUTO", somma: d("30000"), pagina: nil)
        let lastre = RegiaBozza.Partita(nome: "LASTRE", somma: d("2000"), pagina: nil)
        let tutte = [fabbricato, contenuto, lastre]
        #expect(RegiaBozza.partitaPerBeni(tutte, beni: ["frigorifero"]) == contenuto)
        #expect(RegiaBozza.partitaPerBeni(tutte, beni: ["portatile", "televisore"]) == contenuto)
        #expect(RegiaBozza.partitaPerBeni(tutte, beni: ["tetto", "intonaco del soffitto"]) == fabbricato)
        #expect(RegiaBozza.partitaPerBeni(tutte, beni: ["frigorifero", "tetto"]) == nil)  // beni di entrambi i tipi
        #expect(RegiaBozza.partitaPerBeni(tutte, beni: ["impianto audio"]) == nil)  // ambiguo: decide il perito
        #expect(RegiaBozza.partitaPerBeni([fabbricato, lastre], beni: ["frigorifero"]) == nil)  // nessuna partita di contenuto
        #expect(RegiaBozza.partitaPerBeni(tutte, beni: []) == nil)
    }

    @Test func withSeveralLotsTheRuleChoosesAndTheModelIsNotAskedToGuess() async throws {
        let registro = Registro()
        let polizza = file("pol", "polizza", """
        POLIZZA DI FANTASIA N. 000/TEST - Contraente: Mario Rossi
        Partita Fabbricato: somma assicurata € 286.000,00
        Partita Contenuto: somma assicurata € 20.000,00
        Fenomeno elettrico: massimale € 1.500,00 con franchigia € 150,00
        Art. 12 - Esclusioni: sono esclusi i danni indiretti di qualsiasi natura, quali il mancato uso o profitto.
        Criterio di indennizzo: valore a nuovo.
        """)
        let duePartite: (String) -> RegiaModello = { prompt in
            if prompt.contains("dati economici") {
                return .risposta([
                    "partite": [["nome": "Fabbricato", "somma_assicurata": "286.000,00"], ["nome": "Contenuto", "somma_assicurata": "20.000,00"]],
                    "garanzie": [["nome": "Fenomeno elettrico", "massimale": "1.500,00", "franchigia": "150,00"]],
                    "criterio": "valore a nuovo",
                ])
            }
            if prompt.contains("ha più partite") { return .risposta(["partita": "Fabbricato"]) }  // risposta sbagliata
            return self.risposte()(prompt)
        }
        let esito = await RegiaBozza.esegui(ambiente(registro: registro, polizze: [polizza], modello: duePartite), input: input)
        #expect(esito.output["parziale"] == nil)
        let revisione = try #require(registro.revisioni.first)
        #expect(revisione.input.partite.first?.nome == "Contenuto" && revisione.input.partite.first?.sommaAssicurata == d("20000"))
    }

    @Test func aLotPickedOnlyByTheModelKeepsTheDraftPartial() async {
        let registro = Registro()
        let polizza = file("pol", "polizza", """
        POLIZZA DI FANTASIA N. 000/TEST
        Partita Fabbricato: somma assicurata € 286.000,00
        Partita Lastre: somma assicurata € 2.000,00
        Fenomeno elettrico: massimale € 1.500,00 con franchigia € 150,00
        """)
        let modello: (String) -> RegiaModello = { prompt in
            if prompt.contains("dati economici") {
                return .risposta([
                    "partite": [["nome": "Fabbricato", "somma_assicurata": "286.000,00"], ["nome": "Lastre", "somma_assicurata": "2.000,00"]],
                    "garanzie": [["nome": "Fenomeno elettrico", "massimale": "1.500,00", "franchigia": "150,00"]],
                ])
            }
            if prompt.contains("ha più partite") { return .risposta(["partita": "Fabbricato"]) }
            return self.risposte()(prompt)
        }
        let esito = await RegiaBozza.esegui(ambiente(registro: registro, polizze: [polizza], modello: modello), input: input)
        #expect(esito.output["parziale"] as? Bool == true && registro.revisioni.isEmpty)
        #expect((esito.output["mancanti"] as? [String])?.contains { $0.contains("nessuna regola") || $0.contains("quale riguardi") } == true)
    }

    @Test func theExcerptKeepsThePageOfTheGuaranteeEvenWhenItIsWrittenInThePlural() {
        var condizioni = RegiaFile(id: "x", nome: "cga.pdf", mime: "application/pdf", tagEsistente: "polizza")
        condizioni.pagine = [
            RegiaPagina(numero: 1, testo: "Premessa generale senza importi", fonte: .testo),
            RegiaPagina(numero: 2, testo: "Tabella franchigie\nFENOMENI ELETTRICI" + String(repeating: " ", count: 80) + "€ 150,00", fonte: .testo),
        ]
        #expect(RegiaBozza.radici("Fenomeno elettrico") == ["fenome", "elettri"])
        let estratto = RegiaBozza.estratto(condizioni, parole: RegiaBozza.radici("Fenomeno elettrico") + ["franchigia"])
        #expect(estratto.contains("FENOMENI ELETTRICI € 150,00"))  // gli spazi delle tabelle sono compattati
        #expect(!estratto.contains("Premessa"))
    }

    @Test func theSnippetsAroundAGuaranteeComeFromAnyPageOfALongDocument() {
        var condizioni = RegiaFile(id: "x", nome: "cga.pdf", mime: "application/pdf", tagEsistente: "polizza")
        condizioni.pagine = (1...30).map {
            RegiaPagina(numero: $0, testo: "Pagina \($0). Il fenomeno elettrico è trattato nel capitolo dedicato, senza cifre.", fonte: .testo)
        }
        condizioni.pagine[24] = RegiaPagina(
            numero: 25, testo: "Franchigie\nFENOMENI ELETTRICI" + String(repeating: " ", count: 60) + "€ 150,00\nFURTO € 250,00", fonte: .testo
        )
        let brani = RegiaBozza.frammenti(condizioni, nome: "Fenomeno elettrico", indicatori: ["franchig", "massimale"])
        #expect(brani.contains("FENOMENI ELETTRICI € 150,00") && brani.contains("pagina 25"))
        #expect(!brani.contains("Pagina 3."))
        // Senza il nome della garanzia si torna all'estratto per pagine.
        #expect(!RegiaBozza.frammenti(condizioni, nome: nil, indicatori: ["franchig"]).isEmpty)
    }

    @Test func theCertificateAndTheGeneralConditionsCompleteEachOther() async throws {
        let registro = Registro()
        let certificato = file("cert", "polizza", """
        POLIZZA DI FANTASIA N. 000/TEST - Contraente: Mario Rossi
        Partita Contenuto: somma assicurata € 20.000,00
        Fenomeno elettrico: massimale € 1.500,00
        Art. 12 - Esclusioni: sono esclusi i danni indiretti di qualsiasi natura, quali il mancato uso o profitto.
        Criterio di indennizzo: valore a nuovo.
        """)
        let condizioni = file("cga", "polizza", "Condizioni generali di assicurazione. Fenomeno elettrico: franchigia € 150,00 per ogni sinistro.")
        let diviso: (String) -> RegiaModello = { prompt in
            if prompt.contains("dati economici") {
                if prompt.contains("Condizioni generali") {
                    return .risposta(["garanzie": [["nome": "Fenomeno elettrico", "franchigia": "150,00"]]])
                }
                return .risposta([
                    "partite": [["nome": "Contenuto", "somma_assicurata": "20.000,00"]],
                    "garanzie": [["nome": "Fenomeno elettrico", "massimale": "1.500,00"]],
                    "criterio": "valore a nuovo",
                ])
            }
            return self.risposte()(prompt)
        }
        let esito = await RegiaBozza.esegui(ambiente(registro: registro, polizze: [certificato, condizioni], modello: diviso), input: input)
        #expect(esito.output["parziale"] == nil)
        let revisione = try #require(registro.revisioni.first)
        #expect(revisione.input.garanzie.first?.massimale == d("1500"))
        #expect(revisione.input.garanzie.first?.franchigia == d("150"))
        #expect(revisione.calcolo.totali.liquidabile == d("338"))
    }

    @Test func theLocalModelBeingAwayPostponesTheJob() async {
        let registro = Registro()
        let esito = await RegiaBozza.esegui(ambiente(registro: registro, modello: { _ in .nonDisponibile }), input: input)
        #expect(!esito.ok && esito.rinviato && registro.revisioni.isEmpty)
    }
}

// MARK: - Ambiente di prova

private func ambienteDiProva(file: [RegiaFile], mail: RegiaMail? = nil, pratica: RegiaPratica = RegiaPratica()) -> RegiaAmbiente {
    let elementi = file.map {
        RegiaMateriale(
            kind: mail == nil ? "documento" : "allegato", id: $0.id, nome: $0.nome, mime: $0.mime,
            dimensione: 1000, tag: $0.tagEsistente
        )
    }
    let indice = Dictionary(uniqueKeysWithValues: file.map { ($0.id, $0) })
    return RegiaAmbiente(
        modello: { _ in .nonDisponibile },
        materiali: { RegiaMateriali(pratica: pratica, mail: mail, elementi: elementi) },
        leggi: { materiale in
            guard let letto = indice[materiale.id] else { throw BackendAPIError.invalidResponse }
            return letto
        },
        esclusioni: { _, _ in [] },
        prossimaRevisione: { 1 },
        salvaRevisione: { _, _, _, _ in }
    )
}
