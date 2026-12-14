//
//  ShopKeychainStore.swift
//  NARNA
//
//  Stores the Nana Shop cloud API key in the iOS Keychain (same service as the pairing token,
//  different account) and the selected shop id in UserDefaults.
//

import Foundation
import Security

final class KeychainShopCredentialStore: ShopCredentialStore {
    private let service = "org.narna.mobile"
    private let account = "shop_api_key"
    private let shopIdKey = "shop_selected_id"

    var apiKey: String? {
        get { read() }
        set {
            if let newValue, !newValue.isEmpty { write(newValue) } else { remove() }
        }
    }

    var selectedShopId: Int? {
        get {
            let v = UserDefaults.standard.integer(forKey: shopIdKey)
            return v == 0 ? nil : v
        }
        set { UserDefaults.standard.set(newValue ?? 0, forKey: shopIdKey) }
    }

    private func baseQuery() -> [String: Any] {
        [kSecClass as String: kSecClassGenericPassword,
         kSecAttrService as String: service,
         kSecAttrAccount as String: account]
    }

    private func write(_ value: String) {
        guard let data = value.data(using: .utf8) else { return }
        SecItemDelete(baseQuery() as CFDictionary)
        var q = baseQuery()
        q[kSecValueData as String] = data
        q[kSecAttrAccessible as String] = kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly
        SecItemAdd(q as CFDictionary, nil)
    }

    private func read() -> String? {
        var q = baseQuery()
        q[kSecReturnData as String] = true
        q[kSecMatchLimit as String] = kSecMatchLimitOne
        var result: AnyObject?
        guard SecItemCopyMatching(q as CFDictionary, &result) == errSecSuccess,
              let data = result as? Data else { return nil }
        return String(data: data, encoding: .utf8)
    }

    private func remove() {
        SecItemDelete(baseQuery() as CFDictionary)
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
