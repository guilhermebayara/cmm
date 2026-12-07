import AppKit
import SwiftUI
import TidyCore

@main
struct TidyApp: App {
    init() {
        NSApplication.shared.setActivationPolicy(.regular)
    }

    var body: some Scene {
        WindowGroup("Tidy") {
            RootView()
        }
        .defaultSize(width: 1020, height: 680)
    }
}
