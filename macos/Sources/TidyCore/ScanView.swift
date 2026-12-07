import SwiftUI

struct ScanView: View {
    @EnvironmentObject private var session: TidySession

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text("Measures what each rule could free. Does not move files.")
                .font(.callout)
                .foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
            if let report = session.scanReport {
                Table(report.rules) {
                    TableColumn("Category") { Text($0.category) }
                    TableColumn("Rule") { Text($0.rule).font(.body.monospaced()) }
                    TableColumn("Items") { aligned($0.items) }
                        .width(min: 56, ideal: 72)
                    TableColumn("Size") { alignedText($0.size) }
                        .width(min: 72, ideal: 96)
                    TableColumn("Full Disk Access") { Text($0.needsFullDiskAccess ? "Needed" : "No") }
                        .width(min: 110, ideal: 140)
                    TableColumn("Note") { Text($0.note).lineLimit(2).help($0.note) }
                }
                .tableStyle(.inset(alternatesRowBackgrounds: true))
                .frame(minHeight: 260)
                Text("Unique size across rules: \(report.uniqueSize). Scan does not move files.")
                    .font(.callout)
                Text(report.projectRoot)
                    .font(.caption)
                    .foregroundStyle(.secondary)
                    .textSelection(.enabled)
            } else if !session.isRunning {
                Text("Scan did not finish.")
                    .foregroundStyle(.secondary)
            }
            Spacer(minLength: 0)
        }
        .padding(20)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .navigationTitle("Scan")
        .toolbar {
            ToolbarItem(placement: .primaryAction) {
                Button {
                    session.refreshScan()
                } label: {
                    Label("Refresh", systemImage: "arrow.clockwise")
                }
                .disabled(session.isRunning)
                .keyboardShortcut("r", modifiers: .command)
            }
        }
        .onAppear {
            if session.scanReport == nil && !session.isRunning {
                session.refreshScan()
            }
        }
    }

    private func aligned(_ value: Int) -> some View {
        Text("\(value)")
            .monospacedDigit()
            .frame(maxWidth: .infinity, alignment: .trailing)
    }

    private func alignedText(_ value: String) -> some View {
        Text(value)
            .monospacedDigit()
            .frame(maxWidth: .infinity, alignment: .trailing)
    }
}
