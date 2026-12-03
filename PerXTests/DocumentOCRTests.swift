import CoreGraphics
import Testing
@testable import PerX

/// Unione tra riconoscimento testo e tabelle (dati fittizi).
struct DocumentOCRTests {
    private func box(_ x: Double, _ y: Double, _ w: Double = 0.2, _ h: Double = 0.06) -> CGRect {
        CGRect(x: x, y: y, width: w, height: h)
    }

    private func riga(_ testo: String, _ x: Double, _ y: Double) -> OCRRiga {
        OCRRiga(testo: testo, riquadro: CGRect(x: x + 0.05, y: y + 0.02, width: 0.05, height: 0.02))
    }

    @Test func tabellaAlSuoPostoECellaRiempita() {
        let righe = [riga("Preventivo", 0.1, 0.9), riga("Scheda", 0.1, 0.5), riga("1", 0.4, 0.5),
                     riga("€ 10,00", 0.7, 0.5), riga("Totale imponibile", 0.1, 0.1)]
        let tabella = OCRTabella(righe: [[
            OCRCella(testo: "Scheda", riquadro: box(0.1, 0.5)),
            OCRCella(testo: "", riquadro: box(0.4, 0.5)),
            OCRCella(testo: "€ 10,00", riquadro: box(0.7, 0.5)),
        ]])
        #expect(DocumentOCRLayout.componi(righe: righe, tabelle: [tabella])
            == "Preventivo\nScheda | 1 | € 10,00\nTotale imponibile")
    }

    @Test func nulladiLettoSiPerde() {
        let righe = [riga("Scheda", 0.1, 0.5), riga("nota a margine", 0.4, 0.5)]
        let tabella = OCRTabella(righe: [[
            OCRCella(testo: "Scheda", riquadro: box(0.1, 0.5)),
            OCRCella(testo: "2", riquadro: box(0.4, 0.5)),
        ]])
        #expect(DocumentOCRLayout.componi(righe: righe, tabelle: [tabella]) == "Scheda | 2\nnota a margine")
    }

    @Test func senzaTabelleRestaIlTesto() {
        let righe = [riga("a", 0.1, 0.5), riga("b", 0.1, 0.4)]
        #expect(DocumentOCRLayout.componi(righe: righe, tabelle: []) == "a\nb")
    }
}
