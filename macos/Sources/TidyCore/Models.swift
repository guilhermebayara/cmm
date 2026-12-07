import Foundation

struct CommandOutput: Sendable {
    var status: Int32
    var stdout: Data
    var stderr: Data
}

struct FailureReport: Decodable {
    var ok: Bool
    var error: String?
}

struct ScanReport: Decodable {
    var ok: Bool
    var command: String
    var logFile: String
    var projectRoot: String
    var rules: [ScanRule]
    var uniqueBytes: Int64
    var uniqueSize: String
}

struct ScanRule: Decodable, Identifiable {
    var id: String { rule }
    var category: String
    var rule: String
    var items: Int
    var bytes: Int64
    var size: String
    var needsFullDiskAccess: Bool
    var note: String
    var missing: Bool
    var unreadable: Int
    var skipped: String?
}

struct CleanReport: Decodable {
    var ok: Bool
    var command: String
    var dryRun: Bool
    var logFile: String
    var projectRoot: String
    var rules: [CleanRule]
    var movableCount: Int
    var movableBytes: Int64
    var movableSize: String
    var refusedCount: Int
    var movedCount: Int
    var runId: String?
    var errors: [String]
    var preview: [PathPreview]
    var previewTruncated: Bool
}

struct CleanRule: Decodable, Identifiable {
    var id: String { rule }
    var category: String
    var rule: String
    var items: Int
    var bytes: Int64
    var size: String
}

struct PathPreview: Decodable {
    var path: String
    var bytes: Int64
    var size: String
    var rule: String
    var category: String
}

struct UndoReport: Decodable {
    var ok: Bool
    var command: String
    var runId: String
    var logFile: String
    var restored: [String]
    var restoredCount: Int
    var errors: [String]
}

struct RunsReport: Decodable {
    var ok: Bool
    var command: String
    var logFile: String
    var projectRoot: String
    var runs: [RunRow]
}

struct RunRow: Decodable, Identifiable {
    var id: String { runId }
    var runId: String
    var timestamp: String
    var timestampDisplay: String
    var command: String
    var items: Int
    var bytes: Int64
    var size: String
}

struct BigReport: Decodable {
    var ok: Bool
    var command: String
    var over: String
    var older: String
    var root: String
    var shown: Int
    var total: Int
    var truncated: Bool
    var files: [BigFile]
}

struct BigFile: Decodable, Identifiable {
    var id: String { path }
    var bytes: Int64
    var size: String
    var modified: String
    var path: String
}

struct DupesReport: Decodable {
    var ok: Bool
    var command: String
    var folder: String
    var groups: [DupeGroup]
}

struct DupeGroup: Decodable, Identifiable {
    var id: Int { index }
    var index: Int
    var bytes: Int64
    var size: String
    var digest: String
    var copies: Int
    var paths: [String]
    var pathsTruncated: Bool
}

enum TidyJSON {
    static let decoder: JSONDecoder = {
        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        return decoder
    }()

    static func decode<T: Decodable>(_ type: T.Type, from output: CommandOutput) throws -> T {
        if !output.stdout.isEmpty, let value = try? decoder.decode(T.self, from: output.stdout) {
            return value
        }
        if !output.stdout.isEmpty,
           let failure = try? decoder.decode(FailureReport.self, from: output.stdout),
           failure.ok == false,
           let message = failure.error,
           !message.isEmpty {
            throw TidyClientError.failed(message)
        }
        let stderr = String(data: output.stderr, encoding: .utf8)?
            .trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        if !stderr.isEmpty {
            throw TidyClientError.failed(stderr)
        }
        let stdout = String(data: output.stdout, encoding: .utf8)?
            .trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        if !stdout.isEmpty {
            throw TidyClientError.failed(stdout)
        }
        throw TidyClientError.failed("tidy exited with status \(output.status) and no output.")
    }
}
