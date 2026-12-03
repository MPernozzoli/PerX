import AppKit
import Foundation
import PDFKit
import Vision

/// Legge un file della pratica sul Mac, senza mandare nulla fuori: testo del PDF, altrimenti OCR
/// (`DocumentOCRService`: testo in italiano e tabelle), etichette visive per le fotografie, indizi di firma.
/// Il risultato è un `RegiaFile` che i compiti passano al modello locale e poi verificano.
enum RegiaLettore {
    /// Le condizioni generali di polizza sono lunghe: il testo nativo costa poco, l'OCR no (vedi `maxPagineOCR`).
    static let maxPagine = 80
    static let maxPagineOCR = 6
    static let maxCaratteriPagina = 8000

    static func leggi(dati: Data, id: String, nome: String, mime: String, tag: String?) async -> RegiaFile {
        var file = RegiaFile(id: id, nome: nome, mime: mime, tagEsistente: tag)
        let estensione = (nome as NSString).pathExtension.lowercased()
        let ePDF = mime.lowercased().contains("pdf") || estensione == "pdf" || dati.starts(with: Data("%PDF".utf8))
        let eImmagine = file.eImmagine || ["jpg", "jpeg", "png", "heic", "tif", "tiff"].contains(estensione)
        let eTesto = mime.lowercased().hasPrefix("text/") || ["txt", "eml", "csv"].contains(estensione)

        if eTesto, let testo = String(data: dati, encoding: .utf8) {
            file.pagine = [RegiaPagina(numero: 1, testo: String(testo.prefix(maxCaratteriPagina)), fonte: .testo)]
            return file
        }
        guard eImmagine || ePDF else { return file }

        // Le immagini si caricano da un file temporaneo, che sparisce subito dopo.
        let cartella = FileManager.default.temporaryDirectory.appendingPathComponent("regia-\(UUID().uuidString)")
        defer { try? FileManager.default.removeItem(at: cartella) }
        let url = cartella.appendingPathComponent(ePDF ? "file.pdf" : "file.\(estensione.isEmpty ? "jpg" : estensione)")
        do {
            try FileManager.default.createDirectory(at: cartella, withIntermediateDirectories: true)
            try dati.write(to: url)
        } catch {
            return file
        }

        if ePDF {
            await leggiPDF(&file, dati: dati)
        } else {
            await leggiImmagine(&file, url: url)
        }
        return file
    }

    // MARK: PDF

    private static func leggiPDF(_ file: inout RegiaFile, dati: Data) async {
        guard let documento = PDFDocument(data: dati) else { return }
        file.firma.digitale = dati.range(of: Data("/ByteRange".utf8)) != nil
        var ocrFatti = 0
        for indice in 0..<min(documento.pageCount, maxPagine) {
            guard let pagina = documento.page(at: indice) else { continue }
            let nativo = (pagina.string ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
            if nativo.count >= 40 {
                file.pagine.append(RegiaPagina(numero: indice + 1, testo: String(nativo.prefix(maxCaratteriPagina)), fonte: .testo))
            } else if ocrFatti < maxPagineOCR {
                ocrFatti += 1
                if let testo = await ocrPDF(pagina), !testo.isEmpty {
                    file.pagine.append(RegiaPagina(numero: indice + 1, testo: String(testo.prefix(maxCaratteriPagina)), fonte: .ocr))
                }
            }
        }
        // L'inchiostro si cerca solo dove il testo nomina una firma: la lettura costa un secondo OCR sulla pagina.
        for pagina in file.pagine where RegiaProve.nominaFirma(pagina.testo) {
            file.firma.etichette += 1
            guard let pdfPagina = documento.page(at: pagina.numero - 1),
                  let immagine = render(pdfPagina) else { continue }
            registraInchiostro(&file, pagina: pagina.numero, immagine: immagine, testoNativo: pagina.fonte == .testo ? pagina.testo : nil)
        }
    }

    private static func render(_ pagina: PDFPage) -> CGImage? {
        let area = pagina.bounds(for: .mediaBox)
        guard area.width > 0, area.height > 0 else { return nil }
        let immagine = pagina.thumbnail(of: CGSize(width: area.width * 2, height: area.height * 2), for: .mediaBox)
        return immagine.cgImage(forProposedRect: nil, context: nil, hints: nil)
    }

    // MARK: Immagini

    private static func leggiImmagine(_ file: inout RegiaFile, url: URL) async {
        guard let immagine = NSImage(contentsOf: url)?.cgImage(forProposedRect: nil, context: nil, hints: nil) else { return }
        if let testo = await DocumentOCRService.testo(di: immagine), !testo.isEmpty {
            file.pagine = [RegiaPagina(numero: 1, testo: String(testo.prefix(maxCaratteriPagina)), fonte: .ocr)]
        }
        file.etichette = etichetteVisive(immagine)
        if RegiaProve.nominaFirma(file.testo) {
            file.firma.etichette += 1
            registraInchiostro(&file, pagina: 1, immagine: immagine, testoNativo: nil)
        }
    }

    /// Classificazione visiva del sistema (Vision): parole che descrivono la scena, senza modello generativo.
    static func etichetteVisive(_ immagine: CGImage) -> [String] {
        let richiesta = VNClassifyImageRequest()
        let gestore = VNImageRequestHandler(cgImage: immagine, options: [:])
        guard (try? gestore.perform([richiesta])) != nil,
              let risultati = richiesta.results else { return [] }
        return risultati
            .filter { $0.confidence >= 0.15 }
            .sorted { $0.confidence > $1.confidence }
            .prefix(8)
            .map { $0.identifier.replacingOccurrences(of: "_", with: " ") }
    }

    // MARK: OCR dell'app

    private static func ocrPDF(_ pagina: PDFPage) async -> String? {
        guard let immagine = render(pagina) else { return nil }
        return await DocumentOCRService.testo(di: immagine)
    }

    // MARK: Firma

    private static func registraInchiostro(_ file: inout RegiaFile, pagina: Int, immagine: CGImage, testoNativo: String?) {
        guard let bitmap = bitmapGrigio(immagine) else { return }
        let osservazioni = riconosci(immagine)
        let altezza = CGFloat(immagine.height)
        let larghezza = CGFloat(immagine.width)
        func rettangolo(_ normalizzato: CGRect) -> CGRect {
            CGRect(
                x: normalizzato.minX * larghezza,
                y: (1 - normalizzato.maxY) * altezza,
                width: normalizzato.width * larghezza,
                height: normalizzato.height * altezza
            )
        }
        // Le etichette sono righe brevi che nominano la firma; il testo stampato (sicuro) non è inchiostro a mano.
        let etichette = osservazioni
            .filter { $0.testo.count <= 90 && RegiaProve.nominaFirma($0.testo) }
            .map { rettangolo($0.riquadro) }
        // Il testo stampato non è inchiostro a mano. Vision legge «testo» anche nelle firme, con confidenza alta: se la
        // pagina ha un testo nativo, è stampato solo ciò che il testo nativo contiene davvero; in una scansione si
        // escludono le righe molto più alte delle altre (grafia, non carattere tipografico).
        let altezze = osservazioni.map { rettangolo($0.riquadro).height }.sorted()
        let mediana = altezze.isEmpty ? 0 : altezze[altezze.count / 2]
        let stampato = osservazioni.filter { osservazione in
            guard osservazione.testo.count >= 3 else { return false }
            if let testoNativo { return RegiaProve.quotaNelTesto(osservazione.testo, testoNativo) >= 0.6 }
            return osservazione.confidenza >= 0.6 && rettangolo(osservazione.riquadro).height <= mediana * 2.2
        }.map { rettangolo($0.riquadro) }
        guard let zona = RegiaInchiostro.migliore(bitmap: bitmap, etichette: etichette, stampato: stampato) else { return }
        if zona.frazione > file.firma.inchiostro { file.firma.inchiostro = zona.frazione }
        if zona.firmaPlausibile, file.firma.paginaInchiostro == nil { file.firma.paginaInchiostro = pagina }
    }

    private struct Osservazione {
        let testo: String
        let confidenza: Float
        let riquadro: CGRect
    }

    private static func riconosci(_ immagine: CGImage) -> [Osservazione] {
        let richiesta = VNRecognizeTextRequest()
        richiesta.recognitionLevel = .accurate
        richiesta.recognitionLanguages = ["it-IT", "en-US"]
        richiesta.usesLanguageCorrection = true
        let gestore = VNImageRequestHandler(cgImage: immagine, options: [:])
        guard (try? gestore.perform([richiesta])) != nil, let risultati = richiesta.results else { return [] }
        return risultati.compactMap { osservazione in
            guard let candidato = osservazione.topCandidates(1).first else { return nil }
            return Osservazione(testo: candidato.string, confidenza: candidato.confidence, riquadro: osservazione.boundingBox)
        }
    }

    private static func bitmapGrigio(_ immagine: CGImage) -> RegiaBitmapGrigio? {
        let larghezza = immagine.width, altezza = immagine.height
        guard larghezza > 0, altezza > 0 else { return nil }
        var pixel = [UInt8](repeating: 255, count: larghezza * altezza)
        let disegnato = pixel.withUnsafeMutableBytes { buffer -> Bool in
            guard let contesto = CGContext(
                data: buffer.baseAddress, width: larghezza, height: altezza, bitsPerComponent: 8,
                bytesPerRow: larghezza, space: CGColorSpaceCreateDeviceGray(),
                bitmapInfo: CGImageAlphaInfo.none.rawValue
            ) else { return false }
            contesto.draw(immagine, in: CGRect(x: 0, y: 0, width: larghezza, height: altezza))
            return true
        }
        return disegnato ? RegiaBitmapGrigio(larghezza: larghezza, altezza: altezza, pixel: pixel) : nil
    }
}
