import XCTest
@testable import TidyCore

final class DecodingTests: XCTestCase {
    func testDecodesDryRunClean() throws {
        let json = """
        {"ok":true,"command":"clean","dry_run":true,"log_file":"/tmp/data/log.jsonl","project_root":"/tmp","rules":[{"category":"caches","rule":"sample","items":2,"bytes":4096,"size":"4.0 KB"}],"movable_count":2,"movable_bytes":4096,"movable_size":"4.0 KB","refused_count":0,"moved_count":0,"run_id":null,"errors":[],"preview":[{"path":"/tmp/sample","bytes":4096,"size":"4.0 KB","rule":"sample","category":"caches"}],"preview_truncated":false}
        """
        let report = try TidyJSON.decode(CleanReport.self, from: output(json))
        XCTAssertTrue(report.dryRun)
        XCTAssertNil(report.runId)
        XCTAssertEqual(report.movableCount, 2)
        XCTAssertEqual(report.rules.first?.rule, "sample")
        XCTAssertEqual(report.preview.first?.path, "/tmp/sample")
        XCTAssertFalse(report.previewTruncated)
    }

    func testFailureJSONBecomesAnError() {
        let json = #"{"ok": false, "error": "blocked"}"#
        XCTAssertThrowsError(try TidyJSON.decode(CleanReport.self, from: output(json))) { error in
            XCTAssertEqual(error.localizedDescription, "blocked")
        }
    }

    func testDecodesRuns() throws {
        let json = """
        {"ok":true,"command":"runs","log_file":"/repo/data/log.jsonl","project_root":"/repo","runs":[{"run_id":"abc123","timestamp":"2026-05-01T12:00:00+00:00","timestamp_display":"2026-05-01 09:00 -03","command":"clean","items":1,"bytes":3,"size":"3 B"}]}
        """
        let report = try TidyJSON.decode(RunsReport.self, from: output(json))
        XCTAssertEqual(report.runs.first?.runId, "abc123")
        XCTAssertEqual(report.runs.first?.command, "clean")
        XCTAssertEqual(report.logFile, "/repo/data/log.jsonl")
    }

    private func output(_ json: String) -> CommandOutput {
        CommandOutput(status: 0, stdout: Data(json.utf8), stderr: Data())
    }
}
