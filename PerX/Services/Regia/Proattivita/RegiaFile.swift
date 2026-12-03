import CoreGraphics
import Foundation

// MARK: - File letto dal worker

struct RegiaPagina: Equatable {
    enum Fonte: String { case testo, ocr }
    let numero: Int
    let testo: String
    let fonte: Fonte
}

/// Che cosa risulta della firma sull'atto. «Rilevata» non vuol dire «valida»: è un indizio che il perito rivede.
struct RegiaFirma: Equatable {
    /// Il PDF contiene una firma digitale (`/ByteRange`); la validità crittografica non è verificata.
    var digitale = false
    /// Pagina in cui c'è inchiostro vicino a un'etichetta «firma».
    var paginaInchiostro: Int?
    /// Quota di pixel scuri nella zona migliore (0…1), per l'audit.
    var inchiostro = 0.0
    /// Etichette «firma» trovate nel testo.
    var etichette = 0

    var rilevata: Bool { digitale || paginaInchiostro != nil }
    var pagina: Int? { paginaInchiostro }
}

struct RegiaFile {
    let id: String
    let nome: String
    let mime: String
    /// Tag già applicato al file (dal perito o da un lavoro precedente).
    var tagEsistente: String?
    var pagine: [RegiaPagina] = []
    /// Etichette della classificazione visiva per le fotografie (nessun testo da leggere).
    var etichette: [String] = []
    var firma = RegiaFirma()

    var testo: String { pagine.map(\.testo).joined(separator: "\n") }
    var haTesto: Bool { pagine.contains { $0.testo.trimmingCharacters(in: .whitespacesAndNewlines).count >= 20 } }
    var eImmagine: Bool { mime.lowercased().hasPrefix("image/") }

    func pagina(_ numero: Int?) -> RegiaPagina? {
        guard let numero else { return nil }
        return pagine.first { $0.numero == numero }
    }
}

// MARK: - Inchiostro vicino alla firma

struct RegiaBitmapGrigio {
    let larghezza: Int
    let altezza: Int
    /// Un byte per pixel, riga 0 in alto.
    let pixel: [UInt8]
}

/// Indizio di firma a mano su una scansione: inchiostro in una zona attorno all'etichetta «firma», fuori
/// dal testo stampato. È un'euristica: una riga sottile (sottolineatura) o un bordo verticale non contano,
/// uno scarabocchio esteso sì. Sempre rivista dal perito.
enum RegiaInchiostro {
    static let sogliaScuro: UInt8 = 120
    static let sogliaFrazione = 0.003
    static let righeMinime = 8
    static let colonneMinime = 25

    struct Zona: Equatable {
        let frazione: Double
        let righe: Int
        let colonne: Int
        /// Dimensioni della pagina: una firma è alta almeno un centesimo di pagina; i residui dei bordi del testo no.
        var altezzaPagina = 0
        var larghezzaPagina = 0
        var firmaPlausibile: Bool {
            frazione >= RegiaInchiostro.sogliaFrazione
                && righe >= max(RegiaInchiostro.righeMinime, Int(Double(altezzaPagina) * 0.012))
                && colonne >= max(RegiaInchiostro.colonneMinime, Int(Double(larghezzaPagina) * 0.03))
        }
    }

    /// Le zone dove cercare per un'etichetta: a destra, sotto e sopra (la firma sta sopra la riga e l'etichetta sotto).
    static func zone(per etichetta: CGRect, in bitmap: RegiaBitmapGrigio) -> [CGRect] {
        let larghezza = CGFloat(bitmap.larghezza)
        let altezza = CGFloat(bitmap.altezza)
        let h = max(etichetta.height, 8)
        let limite = CGRect(x: 0, y: 0, width: larghezza, height: altezza)
        let candidate = [
            CGRect(x: etichetta.maxX + 4, y: etichetta.minY - h * 1.5, width: larghezza * 0.40, height: h * 4),
            CGRect(x: etichetta.minX, y: etichetta.maxY, width: larghezza * 0.45, height: h * 5),
            CGRect(x: etichetta.minX, y: etichetta.minY - h * 6, width: larghezza * 0.45, height: h * 6),
        ]
        return candidate.map { $0.intersection(limite) }.filter { !$0.isNull && $0.width > 4 && $0.height > 4 }
    }

    /// Una linea (sottolineatura, bordo di una tabella) è una sequenza dritta più lunga di così: non è una firma.
    static let lunghezzaLinea = 70

    static func misura(_ bitmap: RegiaBitmapGrigio, zona: CGRect, stampato: [CGRect]) -> Zona {
        let x0 = max(0, Int(zona.minX)), x1 = min(bitmap.larghezza, Int(zona.maxX))
        let y0 = max(0, Int(zona.minY)), y1 = min(bitmap.altezza, Int(zona.maxY))
        guard x1 > x0, y1 > y0 else { return Zona(frazione: 0, righe: 0, colonne: 0) }
        func risultato(_ frazione: Double, _ righe: Int, _ colonne: Int) -> Zona {
            Zona(frazione: frazione, righe: righe, colonne: colonne, altezzaPagina: bitmap.altezza, larghezzaPagina: bitmap.larghezza)
        }
        let larghezza = x1 - x0, altezza = y1 - y0
        let maschere = stampato.map { $0.insetBy(dx: -3, dy: -3) }
        var inchiostro = [Bool](repeating: false, count: larghezza * altezza)
        for y in y0..<y1 {
            for x in x0..<x1 where bitmap.pixel[y * bitmap.larghezza + x] < sogliaScuro {
                let punto = CGPoint(x: x, y: y)
                if maschere.contains(where: { $0.contains(punto) }) { continue }
                inchiostro[(y - y0) * larghezza + (x - x0)] = true
            }
        }
        // Via le linee dritte lunghe (sottolineatura, bordi): ciò che resta è tratto a mano o macchie.
        var daTogliere = [Bool](repeating: false, count: inchiostro.count)
        func segna(_ indici: [Int]) {
            if indici.count >= lunghezzaLinea { for i in indici { daTogliere[i] = true } }
        }
        for y in 0..<altezza {
            var corrente: [Int] = []
            for x in 0..<larghezza {
                let i = y * larghezza + x
                if inchiostro[i] { corrente.append(i) } else { segna(corrente); corrente = [] }
            }
            segna(corrente)
        }
        for x in 0..<larghezza {
            var corrente: [Int] = []
            for y in 0..<altezza {
                let i = y * larghezza + x
                if inchiostro[i] { corrente.append(i) } else { segna(corrente); corrente = [] }
            }
            segna(corrente)
        }
        var scuri = 0
        var righe = Set<Int>()
        var colonne = Set<Int>()
        for y in 0..<altezza {
            for x in 0..<larghezza where inchiostro[y * larghezza + x] && !daTogliere[y * larghezza + x] {
                scuri += 1
                righe.insert(y)
                colonne.insert(x)
            }
        }
        return risultato(Double(scuri) / Double(larghezza * altezza), righe.count, colonne.count)
    }

    /// La zona migliore fra tutte quelle attorno alle etichette (nil se non ce ne sono).
    static func migliore(
        bitmap: RegiaBitmapGrigio, etichette: [CGRect], stampato: [CGRect]
    ) -> Zona? {
        var migliore: Zona?
        for etichetta in etichette {
            // L'etichetta stessa è testo stampato: non conta come inchiostro.
            let maschera = stampato + [etichetta]
            for zona in zone(per: etichetta, in: bitmap) {
                let misura = misura(bitmap, zona: zona, stampato: maschera)
                if migliore == nil
                    || (misura.firmaPlausibile && !(migliore?.firmaPlausibile ?? false))
                    || (misura.firmaPlausibile == (migliore?.firmaPlausibile ?? false) && misura.frazione > (migliore?.frazione ?? 0)) {
                    migliore = misura
                }
            }
        }
        return migliore
    }
}
