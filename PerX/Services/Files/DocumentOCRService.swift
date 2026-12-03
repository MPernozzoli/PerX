import CoreGraphics
import Foundation
import Vision

/// Riquadri normalizzati di Vision (0-1, origine in basso a sinistra).
struct OCRRiga: Sendable, Equatable {
    let testo: String
    let riquadro: CGRect
}

struct OCRCella: Sendable, Equatable {
    var testo: String
    /// `.null` o vuoto quando Vision non delimita la cella.
    let riquadro: CGRect
}

struct OCRTabella: Sendable, Equatable {
    var righe: [[OCRCella]]
}

/// Unisce le due letture di sistema: il riconoscimento testo (completo ma piatto) e quello dei documenti
/// (righe e colonne, ma può lasciare vuote celle con una cifra isolata). Logica pura.
nonisolated enum DocumentOCRLayout {
    static func componi(righe: [OCRRiga], tabelle: [OCRTabella]) -> String {
        var sostituzioni: [Int: [String]] = [:]
        var consumate = Set<Int>()
        for tabella in tabelle {
            guard let area = area(di: tabella) else { continue }
            let interne = righe.indices.filter { !consumate.contains($0) && area.contains(centro(righe[$0].riquadro)) }
            guard let prima = interne.first else { continue }
            var piena = tabella
            let usate = riempi(&piena, con: righe, candidate: interne)
            let blocco = piena.righe.map { $0.map(\.testo).joined(separator: " | ") }
            let reso = compatta(blocco.joined())
            // Ciò che il riconoscimento testo ha letto e la tabella non riporta non si perde: segue la tabella.
            let avanzi = interne
                .filter { !usate.contains($0) && !reso.contains(compatta(righe[$0].testo)) }
                .map { righe[$0].testo }
            sostituzioni[prima] = blocco + avanzi
            consumate.formUnion(interne)
        }
        var uscita: [String] = []
        for indice in righe.indices {
            if let blocco = sostituzioni[indice] {
                uscita.append(contentsOf: blocco)
            } else if !consumate.contains(indice) {
                uscita.append(righe[indice].testo)
            }
        }
        return uscita.joined(separator: "\n")
    }

    /// Riempie le celle vuote con le righe che cadono nell'incrocio tra la loro colonna e la loro riga.
    private static func riempi(_ tabella: inout OCRTabella, con righe: [OCRRiga], candidate: [Int]) -> Set<Int> {
        var usate = Set<Int>()
        for r in tabella.righe.indices {
            for c in tabella.righe[r].indices where tabella.righe[r][c].testo.isEmpty {
                guard let zona = zona(tabella, r, c) else { continue }
                let trovate = candidate.filter { indice in
                    let punto = centro(righe[indice].riquadro)
                    return !usate.contains(indice) && zona.contains(punto)
                }
                guard !trovate.isEmpty else { continue }
                tabella.righe[r][c].testo = trovate.map { righe[$0].testo }.joined(separator: " ")
                usate.formUnion(trovate)
            }
        }
        return usate
    }

    /// Il riquadro della cella; se Vision non lo dà, l'incrocio tra la sua colonna e la sua riga.
    private static func zona(_ tabella: OCRTabella, _ r: Int, _ c: Int) -> CGRect? {
        if let propria = unione([tabella.righe[r][c].riquadro]) { return propria }
        guard let colonna = unione(tabella.righe.compactMap { c < $0.count && !$0[c].testo.isEmpty ? $0[c].riquadro : nil }),
              let riga = unione(tabella.righe[r].filter { !$0.testo.isEmpty }.map(\.riquadro)) else { return nil }
        return CGRect(x: colonna.minX, y: riga.minY, width: colonna.width, height: riga.height)
    }

    private static func area(di tabella: OCRTabella) -> CGRect? {
        unione(tabella.righe.flatMap { $0.map(\.riquadro) })
    }

    private static func unione(_ riquadri: [CGRect]) -> CGRect? {
        let validi = riquadri.filter { !$0.isNull && $0.width > 0 && $0.height > 0 }
        guard let primo = validi.first else { return nil }
        return validi.dropFirst().reduce(primo) { $0.union($1) }
    }

    private static func centro(_ r: CGRect) -> CGPoint { CGPoint(x: r.midX, y: r.midY) }

    private static func compatta(_ testo: String) -> String {
        testo.filter { !$0.isWhitespace && $0 != "|" }.lowercased()
    }
}

/// OCR di sistema per i documenti: testo in italiano più tabelle ricostruite (macOS 26). Tutto in locale.
nonisolated enum DocumentOCRService {
    static let lingue = ["it-IT", "en-US"]

    static func testo(di immagine: CGImage) async -> String? {
        let righe = riconosciRighe(immagine)
        guard !righe.isEmpty else { return nil }
        let tabelle = rileggiCelleVuote(await riconosciTabelle(immagine), in: immagine)
        return DocumentOCRLayout.componi(righe: righe, tabelle: tabelle)
    }

    static let maxCelleRilette = 40

    static func riconosciRighe(_ immagine: CGImage, correzione: Bool = true) -> [OCRRiga] {
        let richiesta = VNRecognizeTextRequest()
        richiesta.recognitionLevel = .accurate
        richiesta.recognitionLanguages = lingue
        richiesta.usesLanguageCorrection = correzione
        let gestore = VNImageRequestHandler(cgImage: immagine, options: [:])
        guard (try? gestore.perform([richiesta])) != nil, let risultati = richiesta.results else { return [] }
        return risultati.compactMap { osservazione in
            osservazione.topCandidates(1).first.map { OCRRiga(testo: $0.string, riquadro: osservazione.boundingBox) }
        }
    }

    /// Se la lettura dei documenti non riesce resta il testo semplice: nessuna tabella, nessun errore.
    static func riconosciTabelle(_ immagine: CGImage) async -> [OCRTabella] {
        guard let osservazioni = try? await RecognizeDocumentsRequest().perform(on: immagine) else { return [] }
        return osservazioni.flatMap { osservazione in
            osservazione.document.tables.map { tabella in
                OCRTabella(righe: tabella.rows.map { riga in
                    riga.map { cella in
                        OCRCella(
                            testo: cella.content.text.transcript.replacingOccurrences(of: "\n", with: " "),
                            riquadro: cella.content.boundingRegion.boundingBox.cgRect
                        )
                    }
                })
            }
        }
    }

    /// Le cifre isolate (quantità) sfuggono a entrambe le letture sulla pagina intera: la cella vuota si rilegge
    /// ritagliata e ingrandita. Una cella davvero vuota non restituisce nulla.
    static func rileggiCelleVuote(_ tabelle: [OCRTabella], in immagine: CGImage) -> [OCRTabella] {
        var restanti = maxCelleRilette
        return tabelle.map { tabella in
            var nuova = tabella
            for r in nuova.righe.indices {
                for c in nuova.righe[r].indices where nuova.righe[r][c].testo.isEmpty && restanti > 0 {
                    guard let ritaglio = ingrandisci(immagine, nuova.righe[r][c].riquadro) else { continue }
                    restanti -= 1
                    let letto = riconosciRighe(ritaglio, correzione: false).map(\.testo).joined(separator: " ")
                    // Solo valori con almeno una cifra: sui ritagli vuoti Vision può inventare segni.
                    if letto.contains(where: \.isNumber) { nuova.righe[r][c].testo = letto }
                }
            }
            return nuova
        }
    }

    private static func ingrandisci(_ immagine: CGImage, _ riquadro: CGRect) -> CGImage? {
        guard !riquadro.isNull, riquadro.width > 0, riquadro.height > 0 else { return nil }
        let larghezza = CGFloat(immagine.width), altezza = CGFloat(immagine.height)
        // Un margine verso l'interno toglie i bordi della tabella.
        let area = CGRect(
            x: riquadro.minX * larghezza, y: (1 - riquadro.maxY) * altezza,
            width: riquadro.width * larghezza, height: riquadro.height * altezza
        ).insetBy(dx: 4, dy: 4)
        guard area.width > 4, area.height > 4, let ritaglio = immagine.cropping(to: area) else { return nil }
        let scala = 4, bordo = 100
        let w = ritaglio.width * scala, h = ritaglio.height * scala
        guard let contesto = CGContext(
            data: nil, width: w + bordo * 2, height: h + bordo * 2, bitsPerComponent: 8, bytesPerRow: 0,
            space: CGColorSpaceCreateDeviceRGB(), bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue
        ) else { return nil }
        contesto.setFillColor(CGColor(gray: 1, alpha: 1))
        contesto.fill(CGRect(x: 0, y: 0, width: contesto.width, height: contesto.height))
        contesto.interpolationQuality = .high
        contesto.draw(ritaglio, in: CGRect(x: bordo, y: bordo, width: w, height: h))
        return contesto.makeImage()
    }
}
