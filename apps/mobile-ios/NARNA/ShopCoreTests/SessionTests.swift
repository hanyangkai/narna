import XCTest
@testable import ShopCore

@MainActor
final class SessionTests: XCTestCase {
    func testBootstrapWithoutKeyStaysSignedOut() async {
        let h = Harness(signedIn: false)
        let s = h.session()
        await s.bootstrap()
        XCTAssertEqual(s.phase, .signedOut)
        XCTAssertTrue(h.transport.recorded.isEmpty)
    }

    func testSignInLoadsShopOverviewAndRemembersSelection() async {
        let h = Harness(signedIn: false)
        h.transport.route("GET", "/v1/shop/shops", fixture: "shops_list")
        h.transport.route("GET", shopPrefix, fixture: "overview")
        let s = h.session()
        await s.signIn(apiKey: "  uap_live_abc123  ")
        XCTAssertEqual(s.phase, .ready)
        XCTAssertEqual(h.credentials.apiKey, "uap_live_abc123")
        XCTAssertEqual(h.credentials.selectedShopId, 1)
        XCTAssertEqual(s.overview?.quota.session?.percent, 0.8)
        XCTAssertEqual(s.overview?.quota.week?.percent, 0.3)
        XCTAssertEqual(s.overview?.quota.exhausted, false)
        XCTAssertEqual(s.current?.name, "BEBE STORE")
    }

    func testMemberKeySignInOpensTheShop() async {
        let h = Harness(signedIn: false)
        h.transport.route("GET", "/v1/shop/shops", fixture: "shops_list")
        h.transport.route("GET", shopPrefix, fixture: "overview")
        let s = h.session()
        await s.signIn(apiKey: "nana_m_staffkey")
        XCTAssertEqual(s.phase, .ready)
        XCTAssertEqual(h.credentials.apiKey, "nana_m_staffkey")
        XCTAssertEqual(h.transport.recorded.first?.auth, "Bearer nana_m_staffkey")
    }

    func testPasswordLoginStoresTheReturnedKey() async {
        let h = Harness(signedIn: false)
        h.transport.route("POST", "/v1/auth/login", json: #"{"ok":true,"apiKey":"uap_live_from_password","email":"chu@example.com","plan":"free","message":"ok"}"#)
        h.transport.route("GET", "/v1/shop/shops", fixture: "shops_list")
        h.transport.route("GET", shopPrefix, fixture: "overview")
        let s = h.session()
        await s.signInWithPassword(email: "chu@example.com", password: "secret-pass")
        XCTAssertEqual(s.phase, .ready)
        XCTAssertEqual(h.credentials.apiKey, "uap_live_from_password")
        XCTAssertEqual(h.transport.bodyJSON(h.transport.requests("POST", "/v1/auth/login")[0])["email"] as? String, "chu@example.com")
    }

    func testMemberLoginStoresTheMemberKey() async {
        let h = Harness(signedIn: false)
        h.transport.route("POST", "/v1/shop/member-login", json: #"{"apiKey":"nana_m_member","shopId":1}"#)
        h.transport.route("GET", "/v1/shop/shops", fixture: "shops_list")
        h.transport.route("GET", shopPrefix, fixture: "overview")
        let s = h.session()
        await s.signInMember(email: "nv@example.com", password: "member-pass")
        XCTAssertEqual(s.phase, .ready)
        XCTAssertEqual(h.credentials.apiKey, "nana_m_member")
    }

    func testSignInRejectsKeysWithoutThePrefixLocally() async {
        let h = Harness(signedIn: false)
        let s = h.session()
        await s.signIn(apiKey: "sk-something")
        XCTAssertEqual(s.phase, .signedOut)
        XCTAssertNil(h.credentials.apiKey)
        XCTAssertTrue(s.errorMessage?.contains("uap_live_") == true)
        XCTAssertTrue(s.errorMessage?.contains("nana_m_") == true)
        XCTAssertTrue(h.transport.recorded.isEmpty)
    }

    func testRejectedKeyIsNotKept() async {
        let h = Harness(signedIn: false)
        h.transport.route("GET", "/v1/shop/shops", status: 401, json: #"{"detail":"invalid API key"}"#)
        let s = h.session()
        await s.signIn(apiKey: "uap_live_wrong")
        XCTAssertEqual(s.phase, .signedOut)
        XCTAssertNil(h.credentials.apiKey)
        XCTAssertEqual(s.errorMessage, ShopAPIError.unauthorized.userMessage)
    }

    func testNewAccountWithoutShopsGetsPresetsWithHuyenCoFirst() async {
        let h = Harness(signedIn: true)
        h.transport.route("GET", "/v1/shop/shops", json: #"{"shops":[]}"#)
        h.transport.route("GET", "/v1/shop/presets", fixture: "presets")
        let s = h.session()
        await s.bootstrap()
        XCTAssertEqual(s.phase, .needsShop)
        XCTAssertEqual(s.presets.first?.key, "huyenco")
        XCTAssertEqual(s.presets.first?.primary, true)
    }

    func testPublicPresetsHideThePilotBusiness() async {
        let h = Harness(signedIn: true)
        h.transport.route("GET", "/v1/shop/shops", json: #"{"shops":[]}"#)
        h.transport.route("GET", "/v1/shop/presets", fixture: "presets")
        let s = h.session()
        await s.bootstrap()
        XCTAssertFalse(s.publicPresets.contains { $0.key == "huyenco" })
        XCTAssertTrue(s.publicPresets.contains { $0.key == "bebe" })
    }

    func testDeleteAccountCallsServerThenSignsOut() async {
        let h = Harness(signedIn: true)
        h.transport.route("GET", "/v1/shop/shops", fixture: "shops_list")
        h.transport.route("GET", shopPrefix, fixture: "overview")
        h.transport.route("DELETE", "/v1/auth/account", json: #"{"ok":true,"deleted":true,"rows":{}}"#)
        let s = h.session()
        await s.bootstrap()
        let ok = await s.deleteAccount()
        XCTAssertTrue(ok)
        XCTAssertEqual(h.transport.requests("DELETE", "/v1/auth/account").count, 1)
        XCTAssertNil(h.credentials.apiKey)
        XCTAssertEqual(s.phase, .signedOut)
    }

    func testDeleteAccountFailureKeepsTheSession() async {
        let h = Harness(signedIn: true)
        h.transport.route("DELETE", "/v1/auth/account", status: 500, json: #"{"detail":"boom"}"#)
        let s = h.session()
        let ok = await s.deleteAccount()
        XCTAssertFalse(ok)
        XCTAssertNotNil(h.credentials.apiKey)
        XCTAssertNotNil(s.errorMessage)
    }

    func testCreatePresetShopThenReady() async {
        let h = Harness(signedIn: true)
        h.transport.route("GET", "/v1/shop/shops", fixture: "shops_list")
        h.transport.route("POST", "/v1/shop/shops", fixture: "create_shop_preset")
        h.transport.route("GET", shopPrefix, fixture: "overview")
        let s = h.session()
        await s.createShop(preset: "huyenco")
        XCTAssertEqual(h.transport.bodyJSON(h.transport.requests("POST", "/v1/shop/shops")[0])["preset"] as? String, "huyenco")
        XCTAssertEqual(s.phase, .ready)
    }

    func testSignUpStoresKeyAndHandlesExistingEmail() async {
        let h = Harness(signedIn: false)
        h.transport.route("POST", "/v1/auth/signup", fixture: "signup")
        h.transport.route("GET", "/v1/shop/shops", json: #"{"shops":[]}"#)
        h.transport.route("GET", "/v1/shop/presets", fixture: "presets")
        let s = h.session()
        await s.signUp(email: " Owner@Example.com ", name: "Chủ shop")
        XCTAssertEqual(h.credentials.apiKey, "uap_live_FIXTURE")
        XCTAssertEqual(s.phase, .needsShop)
        XCTAssertEqual(h.transport.recorded.first?.auth, nil, "signup is unauthenticated")
        XCTAssertEqual(h.transport.bodyJSON(h.transport.requests("POST", "/v1/auth/signup")[0])["email"] as? String, "Owner@Example.com")

        let h2 = Harness(signedIn: false)
        h2.transport.route("POST", "/v1/auth/signup", status: 409, json: #"{"detail":"email already registered — use recovery at /account"}"#)
        let s2 = h2.session()
        await s2.signUp(email: "a@b.co", name: "")
        XCTAssertNil(h2.credentials.apiKey)
        XCTAssertTrue(s2.errorMessage?.contains("API key") == true)
    }

    func testExpiredKeyDuringUseSendsOwnerBackToSignIn() async {
        let h = Harness()
        h.transport.route("GET", "/v1/shop/shops", fixture: "shops_list")
        h.transport.route("GET", shopPrefix, fixture: "overview")
        let s = h.session()
        await s.bootstrap()
        XCTAssertEqual(s.phase, .ready)
        h.transport.route("GET", shopPrefix, status: 401, json: #"{"detail":"API key revoked"}"#)
        await s.refreshOverview()
        XCTAssertEqual(s.phase, .signedOut)
        XCTAssertNil(h.credentials.apiKey)
    }

    func testOfflineKeepsCachedShopReady() async {
        let h = Harness()
        h.transport.route("GET", "/v1/shop/shops", fixture: "shops_list")
        h.transport.route("GET", shopPrefix, fixture: "overview")
        let s = h.session()
        await s.bootstrap()
        h.transport.failure = URLError(.notConnectedToInternet)
        await s.loadShops()
        XCTAssertEqual(s.phase, .ready, "a flaky network must not log the owner out")
        XCTAssertNotNil(h.credentials.apiKey)
    }

    func testSignOutClearsEverything() async {
        let h = Harness()
        h.transport.route("GET", "/v1/shop/shops", fixture: "shops_list")
        h.transport.route("GET", shopPrefix, fixture: "overview")
        let s = h.session()
        await s.bootstrap()
        s.signOut()
        XCTAssertEqual(s.phase, .signedOut)
        XCTAssertNil(h.credentials.apiKey)
        XCTAssertNil(h.credentials.selectedShopId)
        XCTAssertNil(s.overview)
    }
}

@MainActor
final class SessionOfflineTests: XCTestCase {
    func testColdStartOfflineShowsRetryNotLogin() async {
        let h = Harness()
        h.transport.failure = URLError(.notConnectedToInternet)
        let s = h.session()
        await s.bootstrap()
        XCTAssertEqual(s.phase, .failed)
        XCTAssertNotNil(h.credentials.apiKey, "the stored key is kept so a retry works")
        h.transport.failure = nil
        h.transport.route("GET", "/v1/shop/shops", fixture: "shops_list")
        h.transport.route("GET", shopPrefix, fixture: "overview")
        await s.bootstrap()
        XCTAssertEqual(s.phase, .ready)
    }

    func testSignInOfflineDoesNotKeepAnUnverifiedKey() async {
        let h = Harness(signedIn: false)
        h.transport.failure = URLError(.notConnectedToInternet)
        let s = h.session()
        await s.signIn(apiKey: "uap_live_typed")
        XCTAssertEqual(s.phase, .signedOut)
        XCTAssertNil(h.credentials.apiKey)
    }
}
