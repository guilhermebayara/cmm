import SwiftUI

enum AppSection: String, CaseIterable, Identifiable {
    case scan
    case clean
    case undo
    case find

    var id: String { rawValue }

    var title: String {
        switch self {
        case .scan: return "Scan"
        case .clean: return "Clean"
        case .undo: return "Undo"
        case .find: return "Find"
        }
    }

    var symbol: String {
        switch self {
        case .scan: return "magnifyingglass"
        case .clean: return "trash"
        case .undo: return "arrow.uturn.backward"
        case .find: return "doc.text.magnifyingglass"
        }
    }
}

public struct RootView: View {
    @StateObject private var session = TidySession()
    @State private var section: AppSection = .scan

    public init() {}

    public var body: some View {
        NavigationSplitView {
            sidebar
                .environmentObject(session)
        } detail: {
            VStack(spacing: 0) {
                if session.isRunning, let label = session.activeLabel {
                    ProgressStrip(label: label) {
                        session.cancel()
                    }
                }
                detail
            }
            .environmentObject(session)
        }
        .navigationSplitViewStyle(.balanced)
        .frame(minWidth: 860, minHeight: 520)
        .environmentObject(session)
        .onAppear {
            session.refreshAvailability()
            AppActivation.bringForward()
        }
        .onReceive(NotificationCenter.default.publisher(for: NSApplication.didBecomeActiveNotification)) { _ in
            session.refreshAvailability()
        }
        .alert("Tidy", isPresented: errorPresented) {
            Button("OK", role: .cancel) {
                session.commandError = nil
            }
        } message: {
            Text(session.commandError ?? "")
        }
    }

    private var sidebar: some View {
        VStack(spacing: 0) {
            List(selection: $section) {
                Section("Cleanup") {
                    row(.scan)
                    row(.clean)
                    row(.undo)
                }
                Section("Lists") {
                    row(.find)
                }
            }
            .listStyle(.sidebar)
            footer
        }
        .navigationTitle("Tidy")
        .navigationSplitViewColumnWidth(min: 188, ideal: 220, max: 280)
    }

    private var footer: some View {
        VStack(alignment: .leading, spacing: 2) {
            Text("Trash only")
                .font(.caption.weight(.semibold))
            Text(session.availability.footer)
                .font(.caption)
                .foregroundStyle(.secondary)
                .lineLimit(3)
                .textSelection(.enabled)
        }
        .padding(12)
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    @ViewBuilder
    private var detail: some View {
        switch session.availability {
        case .checking:
            StatusMessage(
                systemImage: "clock",
                title: "Checking for tidy",
                message: "Looking up the cleanup command on PATH."
            )
        case .missing, .notCleanupCLI:
            StatusMessage(
                systemImage: "hand.raised",
                title: "Cleanup is off",
                message: session.availability.detail ?? "tidy is not on PATH."
            ) {
                Button("Check Again") {
                    session.refreshAvailability()
                }
            }
        case .ready:
            switch section {
            case .scan:
                ScanView()
            case .clean:
                CleanView()
            case .undo:
                UndoView()
            case .find:
                FindView()
            }
        }
    }

    private func row(_ item: AppSection) -> some View {
        Label(item.title, systemImage: item.symbol).tag(item)
    }

    private var errorPresented: Binding<Bool> {
        Binding(
            get: { session.commandError != nil },
            set: { if !$0 { session.commandError = nil } }
        )
    }
}
