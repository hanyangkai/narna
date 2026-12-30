//
//  ShopSession.swift
//  ShopCore
//
//  Sign-in state + current shop. Reuses the cloud API key (from /signup or the web console).
//

import Foundation
#if canImport(Combine)
import Combine
#endif

@MainActor
final class ShopSession: ObservableObject {
    enum Phase: Equatable {
        case signedOut
        case loading
        case needsShop
        case ready
        /// Key is stored but the server could not be reached and nothing is cached.
        case failed
    }

    @Published var phase: Phase = .signedOut
    @Published var shops: [ShopSummary] = []
    @Published var current: ShopSummary?
    @Published var overview: ShopOverview?
    @Published var presets: [ShopPreset] = []
    @Published var errorMessage: String?
    @Published var isBusy = false
    /// The tab that a tap on the widget asked for, until the main view has opened it.
    @Published var askedTab: ShopModuleCatalog.Tab?

    let client: ShopAPIClient
    private let credentials: ShopCredentialStore

    init(client: ShopAPIClient, credentials: ShopCredentialStore) {
        self.client = client
        self.credentials = credentials
    }

    var hasKey: Bool { !(credentials.apiKey ?? "").isEmpty }

    // MARK: Lifecycle

    func bootstrap() async {
        guard hasKey else { phase = .signedOut; return }
        await loadShops()
    }

    func signIn(apiKey: String) async {
        let key = apiKey.trimmingCharacters(in: .whitespacesAndNewlines)
        guard key.hasPrefix("uap_live_") || key.hasPrefix("nana_m_") else {
            errorMessage = "API key phải bắt đầu bằng uap_live_ hoặc nana_m_…"
            return
        }
        credentials.apiKey = key
        await loadShops()
        if phase == .signedOut || phase == .failed {
            credentials.apiKey = nil
            phase = .signedOut
        }
    }

    func signInWithPassword(email: String, password: String) async {
        await signInUsing {
            try await client.loginWithPassword(
                email: email.trimmingCharacters(in: .whitespacesAndNewlines),
                password: password
            )
        }
    }

    func signInMember(email: String, password: String) async {
        await signInUsing {
            try await client.loginMember(
                email: email.trimmingCharacters(in: .whitespacesAndNewlines),
                password: password
            )
        }
    }

    private func signInUsing(_ login: () async throws -> String) async {
        isBusy = true
        errorMessage = nil
        defer { isBusy = false }
        do {
            credentials.apiKey = try await login()
            await loadShops()
            if phase == .signedOut || phase == .failed {
                credentials.apiKey = nil
                phase = .signedOut
            }
        } catch {
            credentials.apiKey = nil
            phase = .signedOut
            errorMessage = shopMessage(for: error)
        }
    }

    func signUp(email: String, name: String) async {
        isBusy = true
        errorMessage = nil
        defer { isBusy = false }
        do {
            let out = try await client.signUp(email: email.trimmingCharacters(in: .whitespacesAndNewlines),
                                              name: name.trimmingCharacters(in: .whitespacesAndNewlines))
            credentials.apiKey = out.apiKey
            await loadShops()
        } catch let e as ShopAPIError {
            if case .server(let status, _, _) = e, status == 409 {
                errorMessage = "Email này đã có tài khoản. Dán API key của bạn (hoặc khôi phục qua email trên narna.org/account)."
            } else {
                errorMessage = e.userMessage
            }
        } catch {
            errorMessage = shopMessage(for: error)
        }
    }

    func loadShops() async {
        phase = .loading
        errorMessage = nil
        do {
            let list = try await client.listShops()
            shops = list
            guard !list.isEmpty else {
                current = nil
                overview = nil
                phase = .needsShop
                await loadPresets()
                return
            }
            current = list.first { $0.id == credentials.selectedShopId } ?? list.first
            credentials.selectedShopId = current?.id
            phase = .ready
            await refreshOverview()
        } catch let e as ShopAPIError where e.isAuthFailure {
            errorMessage = e.userMessage
            phase = .signedOut
        } catch {
            errorMessage = shopMessage(for: error)
            phase = shops.isEmpty ? .failed : .ready
        }
    }

    func loadPresets() async {
        if let p = try? await client.presets() { presets = p }
    }

    func createShop(preset: String) async {
        isBusy = true
        defer { isBusy = false }
        do {
            let out = try await client.createShop(preset: preset)
            credentials.selectedShopId = out.shop.id
            await loadShops()
        } catch { errorMessage = shopMessage(for: error) }
    }

    func createBlankShop(name: String) async {
        isBusy = true
        defer { isBusy = false }
        do {
            let out = try await client.createShop(name: name.trimmingCharacters(in: .whitespacesAndNewlines))
            credentials.selectedShopId = out.shop.id
            await loadShops()
        } catch { errorMessage = shopMessage(for: error) }
    }

    func select(_ shop: ShopSummary) async {
        current = shop
        credentials.selectedShopId = shop.id
        overview = nil
        await refreshOverview()
    }

    func refreshOverview() async {
        guard let shop = current else { return }
        do {
            let ov = try await client.overview(shopId: shop.id)
            overview = ov
            current = ov.shop
        } catch let e as ShopAPIError where e.isAuthFailure {
            handleAuthFailure()
        } catch {
            errorMessage = shopMessage(for: error)
        }
    }

    func handleAuthFailure() {
        credentials.apiKey = nil
        phase = .signedOut
        errorMessage = ShopAPIError.unauthorized.userMessage
    }

    /// Deletes the account on the server, then clears everything stored on this iPhone.
    @discardableResult
    func deleteAccount() async -> Bool {
        isBusy = true
        errorMessage = nil
        defer { isBusy = false }
        do {
            try await client.deleteAccount()
            signOut()
            return true
        } catch let e as ShopAPIError {
            errorMessage = e.userMessage
        } catch {
            errorMessage = shopMessage(for: error)
        }
        return false
    }

    /// Presets offered to new owners: sample shops only, never a real pilot business's profile.
    var publicPresets: [ShopPreset] {
        presets.filter { !Self.privatePresetKeys.contains($0.key) }
    }

    static let privatePresetKeys: Set<String> = ["huyenco"]

    func signOut() {
        credentials.apiKey = nil
        credentials.selectedShopId = nil
        shops = []
        current = nil
        overview = nil
        phase = .signedOut
        errorMessage = nil
    }
}
