import XCTest
@testable import ShopCore

@MainActor
final class APIClientTests: XCTestCase {
    func testSendsBearerKeyAndQuery() async throws {
        let h = Harness()
        h.transport.route("GET", "\(shopPrefix)/conversations", fixture: "conversations_needs_human")
        let convs = try await h.client.conversations(shopId: 1, status: "needs_human")
        XCTAssertFalse(convs.isEmpty)
        let r = try XCTUnwrap(h.transport.recorded.first)
        XCTAssertEqual(r.auth, "Bearer uap_live_testkey")
        XCTAssertEqual(r.query, "status=needs_human")
        XCTAssertEqual(r.path, "\(shopPrefix)/conversations")
    }

    func testNotSignedInNeverTouchesTheNetwork() async {
        let h = Harness(signedIn: false)
        do {
            _ = try await h.client.listShops()
            XCTFail("expected notSignedIn")
        } catch {
            XCTAssertEqual(error as? ShopAPIError, .notSignedIn)
        }
        XCTAssertTrue(h.transport.recorded.isEmpty)
    }

    func testPublicEndpointsSendNoKey() async throws {
        let h = Harness(signedIn: false)
        h.transport.route("GET", "/v1/shop/presets", fixture: "presets")
        h.transport.route("GET", "/v1/shop/plans", fixture: "plans")
        _ = try await h.client.presets()
        _ = try await h.client.plans()
        XCTAssertTrue(h.transport.recorded.allSatisfy { $0.auth == nil })
    }

    func testErrorMapping() async {
        let h = Harness()
        h.transport.route("GET", "/v1/shop/shops", status: 401, json: #"{"detail":"invalid API key"}"#)
        await assertThrows(try await h.client.listShops(), .unauthorized)

        h.transport.route("GET", "\(shopPrefix)/ads/summary", status: 402, json: #"{"detail":"Trợ lý Quảng cáo cần gói Pro trở lên","code":"plan_required"}"#)
        do {
            _ = try await h.client.adsSummary(shopId: 1)
            XCTFail()
        } catch let e as ShopAPIError {
            XCTAssertEqual(e, .server(status: 402, message: "Trợ lý Quảng cáo cần gói Pro trở lên", code: "plan_required"))
            XCTAssertEqual(e.userMessage, "Trợ lý Quảng cáo cần gói Pro trở lên")
        } catch { XCTFail("\(error)") }

        h.transport.route("POST", "\(shopPrefix)/assistant/chat", status: 422, json: #"{"detail":[{"loc":["body","message"],"msg":"too short"}]}"#)
        do {
            _ = try await h.client.chat(shopId: 1, message: "")
            XCTFail()
        } catch let e as ShopAPIError {
            XCTAssertEqual(e.userMessage, "Dữ liệu gửi lên không hợp lệ.")
        } catch { XCTFail("\(error)") }

        h.transport.failure = URLError(.notConnectedToInternet)
        do {
            _ = try await h.client.overview(shopId: 1)
            XCTFail()
        } catch let e as ShopAPIError {
            XCTAssertTrue(e.userMessage.hasPrefix("Không kết nối được máy chủ"))
        } catch { XCTFail("\(error)") }
    }

    func testBadJSONIsADecodingErrorNotACrash() async {
        let h = Harness()
        h.transport.route("GET", shopPrefix, json: #"{"unexpected":true}"#)
        do {
            _ = try await h.client.overview(shopId: 1)
            XCTFail()
        } catch let e as ShopAPIError {
            if case .decoding = e {} else { XCTFail("\(e)") }
        } catch { XCTFail("\(error)") }
    }

    func testRequestBodiesMatchTheServerContract() async throws {
        let h = Harness()
        h.transport.route("PATCH", "\(shopPrefix)/conversations/7", fixture: "takeover_on")
        h.transport.route("POST", "\(shopPrefix)/posts/3/schedule", fixture: "post_schedule")
        h.transport.route("PUT", "\(shopPrefix)/addons/telegram", fixture: "addon_set")
        h.transport.route("POST", "\(shopPrefix)/pages", fixture: "page_connect")
        h.transport.route("POST", "\(shopPrefix)/billing/invoices", fixture: "invoice_created")

        _ = try await h.client.setHumanTakeover(shopId: 1, conversationId: 7, takeover: true)
        XCTAssertEqual(h.transport.bodyJSON(h.transport.requests("PATCH", "\(shopPrefix)/conversations/7")[0])["human_takeover"] as? Bool, true)

        let when = ShopDate.parse("2026-12-20T10:00:00Z")!
        _ = try await h.client.schedule(shopId: 1, postId: 3, at: when)
        XCTAssertEqual(h.transport.bodyJSON(h.transport.requests("POST", "\(shopPrefix)/posts/3/schedule")[0])["scheduled_at"] as? String, "2026-12-20T10:00:00Z")

        _ = try await h.client.setAddon(shopId: 1, key: "telegram", enabled: true, config: ["bot_token": "1:T", "chat_id": "5"])
        let addonBody = h.transport.bodyJSON(h.transport.requests("PUT", "\(shopPrefix)/addons/telegram")[0])
        XCTAssertEqual(addonBody["enabled"] as? Bool, true)
        XCTAssertEqual((addonBody["config"] as? [String: String])?["chat_id"], "5")

        _ = try await h.client.connectPage(shopId: 1, pageId: "61597278750535", accessToken: "EAAB")
        let pageBody = h.transport.bodyJSON(h.transport.requests("POST", "\(shopPrefix)/pages")[0])
        XCTAssertEqual(pageBody["page_id"] as? String, "61597278750535")
        XCTAssertEqual(pageBody["access_token"] as? String, "EAAB")

        _ = try await h.client.createInvoice(shopId: 1, plan: "pro_plus")
        XCTAssertEqual(h.transport.bodyJSON(h.transport.requests("POST", "\(shopPrefix)/billing/invoices")[0])["plan"] as? String, "pro_plus")
    }

    func testBaseURLNormalisationAndConfigDefault() async {
        let c = ShopAPIClient(baseURL: "https://api.test/", transport: MockTransport(), credentials: InMemoryShopCredentialStore())
        XCTAssertEqual(c.baseURL, "https://api.test")
        let d = UserDefaults(suiteName: "shopcore-tests")!
        d.removePersistentDomain(forName: "shopcore-tests")
        XCTAssertEqual(ShopConfig.baseURL(defaults: d), "https://api.narna.org")
        d.set("  https://staging.narna.org ", forKey: ShopConfig.baseURLDefaultsKey)
        XCTAssertEqual(ShopConfig.baseURL(defaults: d), "https://staging.narna.org")
    }

    private func assertThrows<T>(_ expr: @autoclosure () async throws -> T, _ expected: ShopAPIError,
                                 file: StaticString = #filePath, line: UInt = #line) async {
        do {
            _ = try await expr()
            XCTFail("expected \(expected)", file: file, line: line)
        } catch {
            XCTAssertEqual(error as? ShopAPIError, expected, file: file, line: line)
        }
    }
}
