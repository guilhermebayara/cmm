import Foundation

/// Command lines for the cleanup `tidy` executable.
///
/// `clean(commit: true)` is the only list that includes `--yes`.
/// The app passes these as `Process` arguments and never through a shell.
enum TidyInvocation {
    /// Kept in sync with the Typer help string in `tidy.cli`.
    static let cleanupMarker = "does not delete files outright"

    static func scan() -> [String] {
        ["scan", "--json"]
    }

    static func clean(commit: Bool) -> [String] {
        commit ? ["clean", "--yes", "--json"] : ["clean", "--json"]
    }

    static func runs() -> [String] {
        ["runs", "--json"]
    }

    static func undo(runID: String) -> [String]? {
        guard isSafeRunID(runID) else { return nil }
        return ["undo", runID, "--json"]
    }

    static func big(over: String, older: String, root: String?) -> [String] {
        var args = ["big", "--over", over, "--older", older, "--limit", "50", "--json"]
        if let root, !root.isEmpty {
            args.append("--root")
            args.append(root)
        }
        return args
    }

    static func dupes(folder: String) -> [String] {
        ["dupes", folder, "--json"]
    }

    static func isSafeRunID(_ value: String) -> Bool {
        guard !value.isEmpty, value.count <= 128, !value.hasPrefix("-") else { return false }
        let allowed = CharacterSet(charactersIn: "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_")
        return value.unicodeScalars.allSatisfy { allowed.contains($0) }
    }
}
