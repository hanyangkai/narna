//
//  ShopToday.swift
//  ShopCore
//
//  What the home screen widget shows: counts only, never a customer's name or message.
//

import Foundation

struct ShopToday: Equatable {
    let shop: String
    let newOrders: Int
    let needsHuman: Int
    let approvals: Int

    /// Nil when nobody is signed in or no shop was chosen. Throws when the server cannot be reached.
    static func load(client: ShopAPIClient, credentials: ShopCredentialStore) async throws -> ShopToday? {
        guard !(credentials.apiKey ?? "").isEmpty, let shopId = credentials.selectedShopId else { return nil }
        let overview = try await client.overview(shopId: shopId)
        // Staff may not read approvals. The other numbers still count.
        let rows = (try? await client.approvals(shopId: shopId)) ?? []
        return ShopToday(shop: overview.shop.name, newOrders: overview.newOrders, needsHuman: overview.needsHuman,
                         approvals: rows.filter { $0.status == "pending" }.count)
    }
}

/// Where a tap on the widget leads. The link reaches only this app, and only these tabs open.
enum ShopWidgetLink: String, CaseIterable {
    case orders, inbox, approvals

    var url: URL { URL(string: "nanashop://open/\(rawValue)")! }

    var tab: ShopModuleCatalog.Tab { self == .approvals ? .work : .sales }

    init?(url: URL) {
        guard url.scheme == "nanashop", url.host == "open" else { return nil }
        self.init(rawValue: url.lastPathComponent)
    }
}
