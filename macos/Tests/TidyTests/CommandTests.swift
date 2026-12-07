import XCTest
@testable import TidyCore

final class CommandTests: XCTestCase {
    func testCleanPreviewOmitsYes() {
        let preview = TidyInvocation.clean(commit: false)
        XCTAssertEqual(preview, ["clean", "--json"])
        XCTAssertFalse(preview.contains("--yes"))
    }

    func testCleanCommitIsTheOnlyYesCommand() {
        XCTAssertEqual(TidyInvocation.clean(commit: true), ["clean", "--yes", "--json"])
        XCTAssertFalse(TidyInvocation.scan().contains("--yes"))
        XCTAssertFalse(TidyInvocation.runs().contains("--yes"))
        XCTAssertFalse(TidyInvocation.big(over: "500MB", older: "180d", root: nil).contains("--yes"))
        XCTAssertFalse(TidyInvocation.dupes(folder: "/tmp/example").contains("clean"))
    }

    func testUndoRejectsFlagLikeIds() {
        XCTAssertNil(TidyInvocation.undo(runID: "--yes"))
        XCTAssertNil(TidyInvocation.undo(runID: ""))
        XCTAssertNil(TidyInvocation.undo(runID: "-rf"))
        XCTAssertNil(TidyInvocation.undo(runID: "abc/def"))
        XCTAssertEqual(TidyInvocation.undo(runID: "abc123"), ["undo", "abc123", "--json"])
    }

    func testBigOmitsRootUntilOneIsChosen() {
        XCTAssertEqual(
            TidyInvocation.big(over: "500MB", older: "180d", root: nil),
            ["big", "--over", "500MB", "--older", "180d", "--limit", "50", "--json"]
        )
        XCTAssertEqual(
            TidyInvocation.big(over: "1GB", older: "30d", root: "/Users/me/Downloads"),
            ["big", "--over", "1GB", "--older", "30d", "--limit", "50", "--json", "--root", "/Users/me/Downloads"]
        )
    }

    func testMissingTidyMessage() {
        let message = TidyAvailability.missing.detail ?? ""
        XCTAssertTrue(message.contains("tidy is not on PATH"))
        XCTAssertTrue(message.contains("stay off"))
    }

    func testWrongTidyMessageNamesTheBinary() {
        let message = TidyAvailability.notCleanupCLI("/usr/bin/tidy").detail ?? ""
        XCTAssertTrue(message.contains("/usr/bin/tidy"))
        XCTAssertTrue(message.contains("stay off"))
    }

    func testHTMLTidyOnPathIsRefused() throws {
        guard FileManager.default.isExecutableFile(atPath: "/usr/bin/tidy") else {
            throw XCTSkip("/usr/bin/tidy is not installed")
        }
        let result = TidySession.probe(searchPath: "/usr/bin:/bin")
        guard case .notCleanupCLI(let path) = result else {
            XCTFail("expected the HTML tidy binary to be refused, got \(result)")
            return
        }
        XCTAssertEqual(path, "/usr/bin/tidy")
    }

    func testEmptyPathRefusesCommands() {
        XCTAssertEqual(TidySession.probe(searchPath: "/bin:/usr/sbin"), .missing)
    }

    func testInstalledCleanupCLIIsAcceptedWhenItComesFirst() throws {
        let tidy = repoRoot().appendingPathComponent(".venv/bin/tidy")
        guard FileManager.default.isExecutableFile(atPath: tidy.path) else {
            throw XCTSkip("cleanup tidy is not installed in .venv")
        }
        let result = TidySession.probe(searchPath: "\(tidy.deletingLastPathComponent().path):/usr/bin:/bin")
        guard case .ready(let path) = result else {
            XCTFail("expected the cleanup CLI, got \(result)")
            return
        }
        XCTAssertEqual(path, tidy.path)
    }

    private func repoRoot() -> URL {
        URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .deletingLastPathComponent()
    }
}
