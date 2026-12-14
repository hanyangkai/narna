//
//  ShopTransport.swift
//  ShopCore
//

import Foundation

protocol ShopTransport {
    func send(_ request: URLRequest) async throws -> (Data, HTTPURLResponse)
}

struct URLSessionShopTransport: ShopTransport {
    var session: URLSession = .shared

    func send(_ request: URLRequest) async throws -> (Data, HTTPURLResponse) {
        let (data, response) = try await session.data(for: request)
        guard let http = response as? HTTPURLResponse else {
            throw ShopAPIError.transport("Phản hồi không hợp lệ")
        }
        return (data, http)
    }
}

/// Where the Shop API lives. Independent from the Desktop pairing URL used by the bot features.
enum ShopConfig {
    static let defaultBaseURL = "https://api.narna.org"
    static let baseURLDefaultsKey = "shop_api_base_url"

    static func baseURL(defaults: UserDefaults = .standard) -> String {
        let saved = defaults.string(forKey: baseURLDefaultsKey)?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        return saved.isEmpty ? defaultBaseURL : saved
    }
}

/// Feature switches. VietQR plan purchase can be turned off for App Store builds if review requires IAP.
enum ShopFeatureFlags {
    static var vietQRUpgradeEnabled = true
}

/// What this binary ships as. The App Store edition is the "Nana Shop" seller app only: it opens
/// straight into the shop workspace, hides the developer agent remote-control screens (desktop
/// pairing, shell approvals, voice) and never shows prices, payment details or links to buy a plan
/// (App Store guideline 3.1.1). Plans are managed outside the app; the app only shows the current one.
enum AppEdition {
    static let appStoreShopOnly = true

    /// Call once at launch.
    static func apply() {
        if appStoreShopOnly { ShopFeatureFlags.vietQRUpgradeEnabled = false }
    }
}

protocol ShopCredentialStore: AnyObject {
    var apiKey: String? { get set }
    var selectedShopId: Int? { get set }
}

final class InMemoryShopCredentialStore: ShopCredentialStore {
    var apiKey: String?
    var selectedShopId: Int?

    init(apiKey: String? = nil, selectedShopId: Int? = nil) {
        self.apiKey = apiKey
        self.selectedShopId = selectedShopId
    }
}
