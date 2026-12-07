import SwiftUI

struct UndoView: View {
    @EnvironmentObject private var session: TidySession
    @State private var selected: RunRow.ID?
    @State private var confirming = false

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text("Runs recorded in data/log.jsonl. Restore runs tidy undo for the selected id.")
                .font(.callout)
                .foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
            if let report = session.runsReport {
                Text(report.logFile)
                    .font(.caption)
                    .foregroundStyle(.secondary)
                    .textSelection(.enabled)
                if report.runs.isEmpty {
                    Text("No Trash runs yet. A run id appears after a confirmed clean.")
                        .foregroundStyle(.secondary)
                } else {
                    Table(report.runs, selection: $selected) {
                        TableColumn("When") { Text($0.timestampDisplay).monospacedDigit() }
                            .width(min: 150, ideal: 190)
                        TableColumn("Command") { Text($0.command) }
                            .width(min: 80, ideal: 110)
                        TableColumn("Items") {
                            Text("\($0.items)")
                                .monospacedDigit()
                                .frame(maxWidth: .infinity, alignment: .trailing)
                        }
                        .width(min: 56, ideal: 72)
                        TableColumn("Size") {
                            Text($0.size)
                                .monospacedDigit()
                                .frame(maxWidth: .infinity, alignment: .trailing)
                        }
                        .width(min: 72, ideal: 96)
                        TableColumn("Run id") { Text($0.runId).font(.body.monospaced()) }
                    }
                    .tableStyle(.inset(alternatesRowBackgrounds: true))
                    .frame(minHeight: 220)
                }
            }
            HStack {
                Button("Restore") {
                    confirming = true
                }
                .disabled(selected == nil || session.isRunning)
            }
            if let result = session.undoResult {
                undoSummary(result)
            }
            Spacer(minLength: 0)
        }
        .padding(20)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .navigationTitle("Undo")
        .toolbar {
            ToolbarItem(placement: .primaryAction) {
                Button {
                    session.loadRuns()
                } label: {
                    Label("Refresh", systemImage: "arrow.clockwise")
                }
                .disabled(session.isRunning)
                .keyboardShortcut("r", modifiers: .command)
            }
        }
        .onAppear {
            if !session.isRunning {
                session.loadRuns()
            }
        }
        .alert("Restore this run?", isPresented: $confirming) {
            Button("Restore") {
                if let selected {
                    session.undo(runID: selected)
                }
            }
            Button("Cancel", role: .cancel) {}
        } message: {
            Text("This runs tidy undo \(selected ?? "") and moves those files back out of the Trash when they are still there.")
        }
    }

    @ViewBuilder
    private func undoSummary(_ result: UndoReport) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            if result.restored.isEmpty {
                Text(result.errors.first ?? "Nothing was restored.")
                    .foregroundStyle(.secondary)
            } else {
                Text("Restored \(result.restoredCount) path(s) for \(result.runId).")
                ForEach(result.restored, id: \.self) { path in
                    Text(path)
                        .font(.caption.monospaced())
                        .lineLimit(1)
                        .truncationMode(.middle)
                        .textSelection(.enabled)
                }
            }
            if !result.errors.isEmpty && !result.restored.isEmpty {
                Text(result.errors.joined(separator: "\n"))
                    .font(.callout)
                    .foregroundStyle(.red)
                    .textSelection(.enabled)
            }
        }
    }
}
