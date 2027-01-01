import XCTest

/// Parcourt chaque écran avec des comptes fictifs, et en garde une image.
final class UITests: XCTestCase {
    private func open(_ extra: [String] = [], lang: String = "fr", theme: String = "light") -> XCUIApplication {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments = ["-demo", "-langue", lang, "-theme", theme] + extra
        app.launch()
        return app
    }

    private func shot(_ name: String) {
        Thread.sleep(forTimeInterval: 0.7)
        try? FileManager.default.createDirectory(atPath: "/tmp/ecrans", withIntermediateDirectories: true)
        try? XCUIScreen.main.screenshot().pngRepresentation.write(to: URL(filePath: "/tmp/ecrans/\(name).png"))
    }

    func testEveryScreen() {
        let app = open()
        XCTAssertTrue(app.staticTexts["Camille"].waitForExistence(timeout: 20))
        shot("01-comptes")
        app.staticTexts["Camille"].tap()
        XCTAssertTrue(app.buttons["Mon QR d’entrée"].waitForExistence(timeout: 5))
        shot("02-qr")
        app.buttons["Mon QR d’entrée"].tap()
        XCTAssertTrue(app.buttons["Fermer"].waitForExistence(timeout: 5))
        shot("03-plein-ecran")
        app.buttons["Fermer"].tap()
        app.buttons["Séances"].tap()
        shot("04-seances")
        app.buttons["Amis"].tap()
        XCTAssertTrue(app.staticTexts["Léa Fontaine"].waitForExistence(timeout: 5))
        shot("05-amis")
        app.buttons["Compte"].tap()
        shot("06-compte")
        app.swipeUp()
        shot("07-compte-bas")
        app.buttons["Ouvrir sur un autre appareil"].tap()
        XCTAssertTrue(app.buttons["Copier le lien"].waitForExistence(timeout: 5))
        shot("08-partage")
        app.buttons["Fermer"].tap()
        app.buttons["Supprimer ce compte"].tap()
        XCTAssertTrue(app.alerts.buttons["Supprimer"].waitForExistence(timeout: 5))
        shot("09-question")
        app.alerts.buttons["Supprimer"].tap()
        XCTAssertTrue(app.staticTexts["Sacha"].waitForExistence(timeout: 5))
        XCTAssertFalse(app.staticTexts["Camille"].exists)
        app.buttons["Réglages"].tap()
        shot("10-reglages")
    }

    func testRenameFromTheList() {
        let app = open()
        XCTAssertTrue(app.staticTexts["Camille"].waitForExistence(timeout: 20))
        app.staticTexts["Camille"].press(forDuration: 1.2)
        XCTAssertTrue(app.buttons["Renommer"].waitForExistence(timeout: 5))
        shot("17-appui-long")
        app.buttons["Renommer"].tap()
        let field = app.alerts.textFields.firstMatch
        XCTAssertTrue(field.waitForExistence(timeout: 5))
        shot("18-renommer")
        field.tap()
        field.typeText(" B")
        app.alerts.buttons["Enregistrer"].tap()
        XCTAssertTrue(app.staticTexts["Camille B"].waitForExistence(timeout: 5))
    }

    func testDarkEnglish() {
        let app = open(lang: "en", theme: "dark")
        XCTAssertTrue(app.staticTexts["Sacha"].waitForExistence(timeout: 20))
        shot("11-sombre-comptes")
        app.staticTexts["Sacha"].tap()
        XCTAssertTrue(app.staticTexts["Your QR is no longer active"].waitForExistence(timeout: 5))
        shot("12-sombre-qr")
        app.buttons["Friends"].tap()
        XCTAssertTrue(app.staticTexts["Sign in to this account"].waitForExistence(timeout: 5))
        shot("13-sombre-amis")
        app.buttons["All accounts"].tap()
        XCTAssertTrue(app.staticTexts["Camille"].waitForExistence(timeout: 5))
    }

    func testFirstOpeningAndImport() {
        let app = open(["-vide"])
        XCTAssertTrue(app.buttons["Ajouter un compte"].waitForExistence(timeout: 20))
        shot("14-accueil")
        app.buttons["Ajouter un compte"].tap()
        let field = app.secureTextFields["lien"]
        XCTAssertTrue(field.waitForExistence(timeout: 5))
        shot("15-ajouter")
        field.tap()
        field.typeText("https://justr4mzi.github.io/basic-easy/#s.WlpaWlpaWlpaWlpaWlpaWlpaWlpaWlpaWlpaWlpaWlo.HU4VX2gih7t8h-byB8LKcyLpbbgCu0gfibpu3P0L-95WTQsWbnKhzFFQfFpq17m37er74lULUPkMBvm88-QTSZMWsxCACo-mPVGq2N0_jdGPstuC9cC1-F0C6wOeRXdNcl7-bZ7-Y24GdaMZNWfGvw6YYDCoJXzT9JZb_DrIaSsZHCaIokHg3KQdxqJjD8KflaIk2vlzsauPR3p5h-f0F_1Rk9tpQ5GkesgWwWFEEpIKcanF1LpGPPMopWPc1VRLF-fhamOAcdhYzpOG4qFHXq5n9xjT1fC6")
        app.buttons["Importer"].tap()
        XCTAssertTrue(app.buttons["Mon QR d’entrée"].waitForExistence(timeout: 10))
        shot("16-importe")
    }
}
