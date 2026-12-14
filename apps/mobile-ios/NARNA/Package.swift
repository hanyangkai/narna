// swift-tools-version:5.9
//
// ShopCore: the Foundation-only part of the Nana Shop area (models, API client, session, view models).
// The same source files are compiled into the NARNA app target; this package lets them be built and
// unit-tested without a simulator:   cd apps/mobile-ios/NARNA && swift test
//
import PackageDescription

let package = Package(
    name: "ShopCore",
    platforms: [.iOS(.v16), .macOS(.v13)],
    products: [.library(name: "ShopCore", targets: ["ShopCore"])],
    targets: [
        .target(
            name: "ShopCore",
            path: "NARNA/ShopCore"
        ),
        .testTarget(
            name: "ShopCoreTests",
            dependencies: ["ShopCore"],
            path: "ShopCoreTests",
            exclude: ["Fixtures"]
        ),
    ]
)
