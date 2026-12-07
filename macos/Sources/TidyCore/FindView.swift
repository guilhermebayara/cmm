import AppKit
import SwiftUI

enum FindMode: String, CaseIterable, Identifiable {
    case big = "Big files"
    case dupes = "Duplicates"

    var id: String { rawValue }
}

struct FindView: View {
    @EnvironmentObject private var session: TidySession
    @State private var mode: FindMode = .big
    @State private var over = "500MB"
    @State private var older = "180d"
    @State private var root: URL?
    @State private var folder: URL?

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text("Large files and duplicates. Lists only. Nothing is moved.")
                .font(.callout)
                .foregroundStyle(.secondary)
            Picker("List", selection: $mode) {
                ForEach(FindMode.allCases) { item in
                    Text(item.rawValue).tag(item)
                }
            }
            .pickerStyle(.segmented)
            .frame(maxWidth: 320)
            switch mode {
            case .big:
                bigControls
                bigResults
            case .dupes:
                dupesControls
                dupesResults
            }
            Spacer(minLength: 0)
        }
        .padding(20)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .navigationTitle("Find")
    }

    private var bigControls: some View {
        HStack(spacing: 8) {
            TextField("Size", text: $over)
                .frame(width: 90)
            TextField("Age", text: $older)
                .frame(width: 70)
            Text(root?.path ?? "Home folder")
                .font(.callout)
                .lineLimit(1)
                .truncationMode(.middle)
                .foregroundStyle(.secondary)
            Button("Choose Folder…") {
                root = FolderPicker.choose(message: "Tidy only lists files in this folder.")
            }
            if root != nil {
                Button("Home") { root = nil }
            }
            Button("List") {
                session.findBig(over: over.trimmingCharacters(in: .whitespaces), older: older.trimmingCharacters(in: .whitespaces), root: root?.path)
            }
            .disabled(session.isRunning || over.trimmingCharacters(in: .whitespaces).isEmpty || older.trimmingCharacters(in: .whitespaces).isEmpty)
        }
    }

    @ViewBuilder
    private var bigResults: some View {
        if let report = session.bigReport {
            Text("\(report.root) · at least \(report.over), unmodified for \(report.older).")
                .font(.caption)
                .foregroundStyle(.secondary)
                .textSelection(.enabled)
            if report.files.isEmpty {
                Text("No matching files.")
                    .foregroundStyle(.secondary)
            } else {
                Table(report.files) {
                    TableColumn("Size") {
                        Text($0.size)
                            .monospacedDigit()
                            .frame(maxWidth: .infinity, alignment: .trailing)
                    }
                    .width(min: 72, ideal: 96)
                    TableColumn("Modified") { Text($0.modified).monospacedDigit() }
                        .width(min: 150, ideal: 190)
                    TableColumn("Path") {
                        Text($0.path)
                            .lineLimit(1)
                            .truncationMode(.middle)
                            .help($0.path)
                    }
                }
                .tableStyle(.inset(alternatesRowBackgrounds: true))
                .frame(minHeight: 240)
                if report.truncated {
                    Text("Showing \(report.shown) of \(report.total) files.")
                        .font(.callout)
                        .foregroundStyle(.secondary)
                }
            }
        }
    }

    private var dupesControls: some View {
        HStack(spacing: 8) {
            Text(folder?.path ?? "Choose a folder")
                .font(.callout)
                .lineLimit(1)
                .truncationMode(.middle)
                .foregroundStyle(.secondary)
            Button("Choose Folder…") {
                folder = FolderPicker.choose(message: "Tidy only lists duplicate files in this folder.")
            }
            Button("Find Duplicates") {
                if let folder {
                    session.findDupes(folder: folder.path)
                }
            }
            .disabled(session.isRunning || folder == nil)
        }
    }

    @ViewBuilder
    private var dupesResults: some View {
        if let report = session.dupesReport {
            Text(report.folder)
                .font(.caption)
                .foregroundStyle(.secondary)
                .textSelection(.enabled)
            if report.groups.isEmpty {
                Text("No duplicate files.")
                    .foregroundStyle(.secondary)
            } else {
                ScrollView {
                    LazyVStack(alignment: .leading, spacing: 12) {
                        ForEach(report.groups) { group in
                            VStack(alignment: .leading, spacing: 4) {
                                Text("\(group.copies) copies · \(group.size) · \(group.digest.prefix(16))")
                                    .font(.callout.weight(.semibold))
                                ForEach(Array(group.paths.enumerated()), id: \.offset) { _, path in
                                    Text(path)
                                        .font(.caption.monospaced())
                                        .lineLimit(1)
                                        .truncationMode(.middle)
                                        .textSelection(.enabled)
                                        .help(path)
                                }
                                if group.pathsTruncated {
                                    Text("More paths were omitted.")
                                        .font(.caption)
                                        .foregroundStyle(.secondary)
                                }
                            }
                        }
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                }
                .frame(minHeight: 240)
            }
        }
    }
}

enum FolderPicker {
    static func choose(message: String) -> URL? {
        let panel = NSOpenPanel()
        panel.canChooseFiles = false
        panel.canChooseDirectories = true
        panel.allowsMultipleSelection = false
        panel.prompt = "Choose"
        panel.message = message
        guard panel.runModal() == .OK else { return nil }
        return panel.url
    }
}
