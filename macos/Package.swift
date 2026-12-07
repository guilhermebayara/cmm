// swift-tools-version: 5.9
import PackageDescription

let package = Package(
    name: "Tidy",
    platforms: [
        .macOS(.v13),
    ],
    targets: [
        .target(name: "TidyCore"),
        .executableTarget(
            name: "Tidy",
            dependencies: ["TidyCore"]
        ),
        .testTarget(
            name: "TidyTests",
            dependencies: ["TidyCore"]
        ),
    ]
)
