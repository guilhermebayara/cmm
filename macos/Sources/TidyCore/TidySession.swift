import Foundation

enum TidyAvailability: Equatable {
    case checking
    case ready(String)
    case missing
    case notCleanupCLI(String)

    var allowsCommands: Bool {
        if case .ready = self { return true }
        return false
    }

    /// Shown when scan, clean, and undo must stay off.
    var detail: String? {
        switch self {
        case .checking, .ready:
            return nil
        case .missing:
            return """
            tidy is not on PATH. Install this project with pip install -e . and open Tidy from a Terminal that can run the cleanup command. \
            macOS also includes HTML Tidy at /usr/bin/tidy, which is a different program. Scan, clean, and undo stay off.
            """
        case .notCleanupCLI(let path):
            return """
            The first tidy on PATH is \(path). That program is not this project's cleanup CLI. \
            macOS ships HTML Tidy at /usr/bin/tidy. Activate the virtualenv (source .venv/bin/activate) so the cleanup tidy comes first, \
            then launch Tidy from that Terminal. Scan, clean, and undo stay off.
            """
        }
    }

    var footer: String {
        switch self {
        case .checking:
            return "Checking PATH…"
        case .ready(let path):
            return path
        case .missing:
            return "tidy is not on PATH"
        case .notCleanupCLI:
            return "Cleanup tidy is not first on PATH"
        }
    }
}

enum TidyClientError: LocalizedError {
    case missing
    case notCleanupCLI(String)
    case cancelled
    case failed(String)

    var errorDescription: String? {
        switch self {
        case .missing:
            return TidyAvailability.missing.detail
        case .notCleanupCLI(let path):
            return TidyAvailability.notCleanupCLI(path).detail
        case .cancelled:
            return "Cancelled."
        case .failed(let message):
            return message
        }
    }
}

@MainActor
final class TidySession: ObservableObject {
    @Published private(set) var availability: TidyAvailability = .checking
    @Published private(set) var isRunning = false
    @Published private(set) var activeLabel: String?
    @Published var commandError: String?

    @Published var scanReport: ScanReport?
    @Published var cleanPlan: CleanReport?
    @Published var cleanResult: CleanReport?
    @Published var runsReport: RunsReport?
    @Published var undoResult: UndoReport?
    @Published var bigReport: BigReport?
    @Published var dupesReport: DupesReport?

    private var generation = 0
    private let runState = RunState()

    func refreshAvailability() {
        Task {
            let probed = await Task.detached(priority: .userInitiated) {
                Self.probe()
            }.value
            self.availability = probed
        }
    }

    func cancel() {
        generation += 1
        runState.terminate()
        isRunning = false
        activeLabel = nil
    }

    func refreshScan() {
        start(TidyInvocation.scan(), label: "Scanning rules…") { output in
            self.scanReport = try TidyJSON.decode(ScanReport.self, from: output)
        }
    }

    func previewClean() {
        cleanResult = nil
        start(TidyInvocation.clean(commit: false), label: "Previewing a dry run…") { output in
            let report = try TidyJSON.decode(CleanReport.self, from: output)
            self.cleanPlan = report
            if !report.errors.isEmpty {
                self.commandError = report.errors.joined(separator: "\n")
            }
        }
    }

    /// Runs `tidy clean --yes`. Call this only from the confirm button.
    func commitClean() {
        start(TidyInvocation.clean(commit: true), label: "Moving matches to the Trash…") { output in
            let report = try TidyJSON.decode(CleanReport.self, from: output)
            self.cleanResult = report
            if report.dryRun {
                self.commandError = "tidy returned a dry run, so nothing was moved."
            } else if !report.errors.isEmpty {
                self.commandError = report.errors.joined(separator: "\n")
            }
        }
    }

    func loadRuns() {
        start(TidyInvocation.runs(), label: "Reading data/log.jsonl…") { output in
            self.runsReport = try TidyJSON.decode(RunsReport.self, from: output)
        }
    }

    func undo(runID: String) {
        guard let arguments = TidyInvocation.undo(runID: runID) else {
            commandError = "That run id cannot be passed to tidy undo."
            return
        }
        start(arguments, label: "Restoring \(runID)…") { output in
            let report = try TidyJSON.decode(UndoReport.self, from: output)
            self.undoResult = report
            if !report.ok {
                let message = report.errors.isEmpty ? "Nothing was restored." : report.errors.joined(separator: "\n")
                self.commandError = message
            }
        }
    }

    func findBig(over: String, older: String, root: String?) {
        start(TidyInvocation.big(over: over, older: older, root: root), label: "Listing large files…") { output in
            self.bigReport = try TidyJSON.decode(BigReport.self, from: output)
        }
    }

    func findDupes(folder: String) {
        start(TidyInvocation.dupes(folder: folder), label: "Comparing files…") { output in
            self.dupesReport = try TidyJSON.decode(DupesReport.self, from: output)
        }
    }

    private func start(_ arguments: [String], label: String, apply: @escaping (CommandOutput) throws -> Void) {
        generation += 1
        let token = generation
        runState.terminate()
        isRunning = true
        activeLabel = label
        commandError = nil
        let state = runState
        Task {
            do {
                let probed = await Task.detached(priority: .userInitiated) {
                    Self.probe()
                }.value
                self.availability = probed
                guard token == self.generation else { return }
                let path = try Self.path(from: probed)
                let output = try await Task.detached(priority: .userInitiated) {
                    try Self.execute(path, arguments: arguments, state: state, timeout: nil)
                }.value
                guard token == self.generation else { return }
                try apply(output)
            } catch TidyClientError.cancelled {
                guard token == self.generation else { return }
            } catch let error as TidyClientError {
                guard token == self.generation else { return }
                switch error {
                case .missing, .notCleanupCLI, .cancelled:
                    break
                case .failed(let message):
                    self.commandError = message
                }
            } catch {
                guard token == self.generation else { return }
                self.commandError = error.localizedDescription
            }
            guard token == self.generation else { return }
            self.isRunning = false
            self.activeLabel = nil
        }
    }

    private static func path(from availability: TidyAvailability) throws -> String {
        switch availability {
        case .ready(let path):
            return path
        case .missing, .checking:
            throw TidyClientError.missing
        case .notCleanupCLI(let path):
            throw TidyClientError.notCleanupCLI(path)
        }
    }

    /// `searchPath` defaults to this process's PATH. Tests pass a fixed string.
    nonisolated static func probe(searchPath: String? = nil) -> TidyAvailability {
        let path = searchPath ?? ProcessInfo.processInfo.environment["PATH"] ?? ""
        guard let url = firstExecutable(named: "tidy", path: path) else { return .missing }
        do {
            let output = try execute(url.path, arguments: ["--help"], state: nil, timeout: 30)
            let text = String(data: output.stdout + output.stderr, encoding: .utf8) ?? ""
            let folded = text.replacingOccurrences(
                of: "\\s+",
                with: " ",
                options: .regularExpression
            )
            if folded.contains(TidyInvocation.cleanupMarker) {
                return .ready(url.path)
            }
        } catch {
            return .notCleanupCLI(url.path)
        }
        return .notCleanupCLI(url.path)
    }

    nonisolated private static func firstExecutable(named name: String, path: String) -> URL? {
        for directory in path.split(separator: ":") where !directory.isEmpty {
            let url = URL(fileURLWithPath: String(directory)).appendingPathComponent(name)
            var isDirectory: ObjCBool = false
            guard FileManager.default.fileExists(atPath: url.path, isDirectory: &isDirectory),
                  !isDirectory.boolValue,
                  FileManager.default.isExecutableFile(atPath: url.path) else {
                continue
            }
            return url
        }
        return nil
    }

    /// Runs `executable` with `arguments`. Standard input is `/dev/null`, so a command cannot wait for a prompt.
    nonisolated static func execute(
        _ executable: String,
        arguments: [String],
        state: RunState?,
        timeout: TimeInterval?
    ) throws -> CommandOutput {
        let process = Process()
        process.executableURL = URL(fileURLWithPath: executable)
        process.arguments = arguments
        process.standardInput = FileHandle.nullDevice
        process.qualityOfService = .userInitiated
        let stdoutPipe = Pipe()
        let stderrPipe = Pipe()
        process.standardOutput = stdoutPipe
        process.standardError = stderrPipe

        let stdoutBuffer = LockedBuffer()
        let stderrBuffer = LockedBuffer()
        let readers = DispatchGroup()
        readers.enter()
        DispatchQueue.global(qos: .userInitiated).async {
            stdoutBuffer.set(stdoutPipe.fileHandleForReading.readDataToEndOfFile())
            readers.leave()
        }
        readers.enter()
        DispatchQueue.global(qos: .userInitiated).async {
            stderrBuffer.set(stderrPipe.fileHandleForReading.readDataToEndOfFile())
            readers.leave()
        }

        let finished = DispatchSemaphore(value: 0)
        process.terminationHandler = { _ in
            finished.signal()
        }
        state?.store(process)
        defer { state?.clear(process) }

        do {
            try process.run()
        } catch {
            stdoutPipe.fileHandleForReading.closeFile()
            stderrPipe.fileHandleForReading.closeFile()
            readers.wait()
            throw error
        }

        if let timeout {
            if finished.wait(timeout: .now() + timeout) == .timedOut {
                process.terminate()
                _ = finished.wait(timeout: .now() + 5)
            }
        } else {
            finished.wait()
        }
        readers.wait()

        if process.terminationReason == .uncaughtSignal {
            throw TidyClientError.cancelled
        }
        return CommandOutput(
            status: process.terminationStatus,
            stdout: stdoutBuffer.get(),
            stderr: stderrBuffer.get()
        )
    }
}

final class RunState: @unchecked Sendable {
    private let lock = NSLock()
    private var process: Process?

    func store(_ process: Process) {
        lock.lock()
        self.process = process
        lock.unlock()
    }

    func clear(_ process: Process) {
        lock.lock()
        if self.process === process {
            self.process = nil
        }
        lock.unlock()
    }

    func terminate() {
        lock.lock()
        let process = self.process
        lock.unlock()
        process?.terminate()
    }
}

private final class LockedBuffer: @unchecked Sendable {
    private let lock = NSLock()
    private var data = Data()

    func set(_ data: Data) {
        lock.lock()
        self.data = data
        lock.unlock()
    }

    func get() -> Data {
        lock.lock()
        defer { lock.unlock() }
        return data
    }
}
