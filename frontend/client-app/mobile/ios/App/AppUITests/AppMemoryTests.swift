import XCTest

final class AppMemoryTests: AppUITestCase {
    private var sampler: URL?

    override func setUpWithError() throws {
        guard let port = ProcessInfo.processInfo.environment["IOS_MEMORY_PORT"] else {
            throw XCTSkip("Run mobile/ios/scripts/run-ui-tests.sh --memory to collect host footprints")
        }
        sampler = try XCTUnwrap(URL(string: "http://127.0.0.1:\(port)"))
        try prepareForLaunch()
    }

    func testLaunchAndRepeatedNavigationMemory() {
        mark("launch")
        launchToSignIn()
        mark("login")
        login()

        let options = XCTMeasureOptions()
        options.iterationCount = 1
        var cycle = 0
        // XCTest runs the block once to warm up, then once to record the metric.
        // The host samples both passes without restarting the app.
        measure(metrics: [XCTMemoryMetric(application: app)], options: options) {
            for _ in 0..<6 {
                cycle += 1
                mark("files/\(cycle)")
                navigate("Files")
                assertText("Harbor report.txt")

                mark("editor/\(cycle)")
                navigate("Documents")
                let title = element(.staticText, "Voyage notes")
                reveal(title)
                title.doubleTap()
                let editor = app.webViews.textViews.firstMatch
                XCTAssertTrue(editor.waitForExistence(timeout: 10))
                XCTAssertTrue((editor.value as? String ?? "").contains("Welcome aboard the harbor."))

                mark("return/\(cycle)")
                let documents = element(.link, "Documents")
                reveal(documents)
                documents.tap()
                XCTAssertTrue(app.buttons["New document"].waitForExistence(timeout: 10))
                XCTAssertTrue(editor.waitForNonExistence(timeout: 5))
            }
        }
        XCTAssertEqual(cycle, 12)
        mark("done")
    }

    private func mark(_ stage: String, file: StaticString = #filePath, line: UInt = #line) {
        guard let sampler else { return XCTFail("Missing host sampler", file: file, line: line) }
        let finished = expectation(description: "Host memory sampler: \(stage)")
        var request = URLRequest(url: sampler.appendingPathComponent(stage))
        request.httpMethod = "POST"
        URLSession.shared.dataTask(with: request) { data, response, error in
            let message = data.flatMap { String(data: $0, encoding: .utf8) } ?? ""
            XCTAssertNil(error, file: file, line: line)
            XCTAssertEqual((response as? HTTPURLResponse)?.statusCode, 200, message, file: file, line: line)
            finished.fulfill()
        }.resume()
        wait(for: [finished], timeout: 60)
    }
}
