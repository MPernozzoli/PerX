//
//  PerXTests.swift
//  PerXTests
//
//  Created by Massimo Pernozzoli on 13/11/24.
//

import Testing
@testable import PerX

struct PerXTests {

    @Test func example() async throws {
        // Write your test here and use APIs like `#expect(...)` to check expected conditions.
    }

    @Test func legacyChiariStatesAndVittoriaAreRecognized() {
        #expect(BackendStatoMapping.statoSinistro(forCloudSlug: "CHIUSO") == .chiusa)
        #expect(BackendStatoMapping.statoSinistro(forCloudSlug: "IN_ATTESA_DOC") == .inAttesaDocumentale)
        #expect(BackendStatoMapping.statoSinistro(forCloudSlug: "REVOCATO") == .revocata)
        #expect(Compagnia.from(nomeCompagnia: "Vittoria Assicurazioni S.p.A.") == .vittoriaAssicurazioni)
        #expect(Compagnia.detect(gruppo: nil, compagnia: "Vittoria") == .vittoriaAssicurazioni)
    }

}
