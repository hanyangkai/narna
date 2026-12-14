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
