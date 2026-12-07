import AppKit
import SwiftUI

struct CleanView: View {
    @EnvironmentObject private var session: TidySession
    @State private var confirming = false

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text("Preview stays a dry run until you confirm. Confirm runs tidy clean --yes, which moves matches to the Trash.")
                .font(.callout)
                .foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
            HStack(spacing: 12) {
                Button("Preview") {
                    session.previewClean()
                }
                .keyboardShortcut("r", modifiers: .command)
                .disabled(session.isRunning)
                Button("Move to Trash…", role: .destructive) {
                    confirming = true
                }
                .disabled(!canCommit)
            }
            if let result = session.cleanResult, !result.dryRun {
                resultCard(result)
            }
            if let plan = session.cleanPlan {
                planSummary(plan)
                ruleTable(plan.rules)
                if !plan.preview.isEmpty {
                    DisclosureGroup("Paths (\(plan.movableCount))") {
                        VStack(alignment: .leading, spacing: 4) {
                            ForEach(Array(plan.preview.enumerated()), id: \.offset) { _, item in
                                VStack(alignment: .leading, spacing: 1) {
                                    Text(item.path)
                                        .font(.caption.monospaced())
                                        .lineLimit(1)
                                        .truncationMode(.middle)
                                        .textSelection(.enabled)
                                    Text("\(item.category) · \(item.rule) · \(item.size)")
                                        .font(.caption2)
                                        .foregroundStyle(.secondary)
                                }
                            }
                            if plan.previewTruncated {
                                Text("Showing the first \(plan.preview.count) paths.")
                                    .font(.caption)
                                    .foregroundStyle(.secondary)
                            }
                        }
                        .padding(.top, 6)
                    }
                }
            } else if session.cleanResult == nil && !session.isRunning {
                Text("No preview yet. Preview measures the rules and moves nothing.")
                    .foregroundStyle(.secondary)
            }
            Spacer(minLength: 0)
        }
        .padding(20)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .navigationTitle("Clean")
        .alert("Move caches to the Trash?", isPresented: $confirming) {
            Button("Move to Trash", role: .destructive) {
                session.commitClean()
            }
            Button("Cancel", role: .cancel) {}
        } message: {
            Text(confirmMessage)
        }
    }

    private var canCommit: Bool {
        guard session.cleanResult == nil,
              let plan = session.cleanPlan,
              plan.dryRun,
              plan.movableCount > 0,
              !session.isRunning,
              session.availability.allowsCommands else {
            return false
        }
        return true
    }

    private var confirmMessage: String {
        let measured: String
        if let plan = session.cleanPlan {
            measured = "The last preview found \(plan.movableCount) path(s), \(plan.movableSize). "
        } else {
            measured = ""
        }
        return measured + "Tidy measures the rules again, then moves the current matches to the Trash. This runs tidy clean --yes. Files stay in the Trash, and the run id can restore them."
    }

    @ViewBuilder
    private func planSummary(_ plan: CleanReport) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            Text("Would move \(plan.movableCount) path(s), \(plan.movableSize).")
            if plan.refusedCount > 0 {
                Text("Refused \(plan.refusedCount) protected path(s).")
            }
            if session.cleanResult == nil {
                Text("Nothing has been moved.")
                    .foregroundStyle(.secondary)
            }
        }
        .font(.callout)
    }

    private func resultCard(_ result: CleanReport) -> some View {
        GroupBox("Trash run") {
            VStack(alignment: .leading, spacing: 8) {
                Text("Moved \(result.movedCount) path(s) to the Trash.")
                if let runID = result.runId, result.movedCount > 0 {
                    HStack(alignment: .firstTextBaseline) {
                        Text(runID)
                            .font(.body.monospaced())
                            .textSelection(.enabled)
                        Spacer()
                        Button("Copy") {
                            copy(runID)
                        }
                    }
                    Text("Restore this run from Undo. Logged in \(result.logFile).")
                        .font(.caption)
                        .foregroundStyle(.secondary)
                        .textSelection(.enabled)
                } else if result.movedCount == 0 {
                    Text("Nothing was moved.")
                        .foregroundStyle(.secondary)
                }
                if !result.errors.isEmpty {
                    Text(result.errors.joined(separator: "\n"))
                        .font(.callout)
                        .foregroundStyle(.red)
                        .textSelection(.enabled)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        }
    }

    private func ruleTable(_ rules: [CleanRule]) -> some View {
        Table(rules) {
            TableColumn("Category") { Text($0.category) }
            TableColumn("Rule") { Text($0.rule).font(.body.monospaced()) }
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
        }
        .tableStyle(.inset(alternatesRowBackgrounds: true))
        .frame(minHeight: 180)
    }

    private func copy(_ value: String) {
        NSPasteboard.general.clearContents()
        NSPasteboard.general.setString(value, forType: .string)
    }
}
