//
//  ShopKeychainStore.swift
//  NARNA
//
//  Stores the Nana Shop cloud API key in the iOS Keychain (same service as the pairing token,
//  different account), with the selected shop id. The home screen widget reads both: app and widget have
//  one keychain group (Shared.entitlements), and new items go to the first group in that list.
//

import Foundation
import Security

final class KeychainShopCredentialStore: ShopCredentialStore {
    private let service = "org.narna.mobile"
    private let keyAccount = "shop_api_key"
    private let shopAccount = "shop_selected_id"

    var apiKey: String? {
        get { read(keyAccount) }
        set {
            if let newValue, !newValue.isEmpty { write(newValue, keyAccount) } else { remove(keyAccount) }
        }
    }

    var selectedShopId: Int? {
        get { read(shopAccount).flatMap { Int($0) } }
        set {
            if let newValue { write(String(newValue), shopAccount) } else { remove(shopAccount) }
        }
    }

    private func baseQuery(_ account: String) -> [String: Any] {
        [kSecClass as String: kSecClassGenericPassword,
         kSecAttrService as String: service,
         kSecAttrAccount as String: account]
    }

    private func write(_ value: String, _ account: String) {
        guard let data = value.data(using: .utf8) else { return }
        SecItemDelete(baseQuery(account) as CFDictionary)
        var q = baseQuery(account)
        q[kSecValueData as String] = data
        q[kSecAttrAccessible as String] = kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly
        SecItemAdd(q as CFDictionary, nil)
    }

    private func read(_ account: String) -> String? {
        var q = baseQuery(account)
        q[kSecReturnData as String] = true
        q[kSecMatchLimit as String] = kSecMatchLimitOne
        var result: AnyObject?
        guard SecItemCopyMatching(q as CFDictionary, &result) == errSecSuccess,
              let data = result as? Data else { return nil }
        return String(data: data, encoding: .utf8)
    }

    private func remove(_ account: String) {
        SecItemDelete(baseQuery(account) as CFDictionary)
    }
}

extension ShopSession {
    /// Production wiring: Keychain credentials + the cloud API (`ShopConfig.baseURL`).
    @MainActor
    static func live() -> ShopSession {
        let store = KeychainShopCredentialStore()
        let client = ShopAPIClient(baseURL: ShopConfig.baseURL(), credentials: store)
        return ShopSession(client: client, credentials: store)
    }
}
