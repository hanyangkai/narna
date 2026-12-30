import XCTest
@testable import ShopCore

final class TodayTests: XCTestCase {
    @MainActor
    func testCountsForTheWidget() async throws {
        let h = Harness()
        h.transport.route("GET", shopPrefix, fixture: "overview")
        h.transport.route("GET", shopPrefix + "/approvals", status: 403, json: "{\"detail\":\"no\"}")
        let none = try await ShopToday.load(client: h.client, credentials: h.credentials)
        XCTAssertNil(none, "no shop was chosen yet")
        XCTAssertTrue(h.transport.recorded.isEmpty)
        h.credentials.selectedShopId = 1
        let today = try await ShopToday.load(client: h.client, credentials: h.credentials)
        let overview = try Fixture.decode(ShopOverview.self, "overview")
        XCTAssertEqual(today, ShopToday(shop: overview.shop.name, newOrders: overview.newOrders, needsHuman: overview.needsHuman, approvals: 0))
    }

    func testLinksOpenOnlyKnownTabs() {
        for link in ShopWidgetLink.allCases { XCTAssertEqual(ShopWidgetLink(url: link.url), link) }
        XCTAssertEqual(ShopWidgetLink.approvals.tab, .work)
        XCTAssertEqual(ShopWidgetLink.inbox.tab, .sales)
        for bad in ["https://open/orders", "nanashop://open/security", "nanashop://other/orders", "nanashop://open"] {
            XCTAssertNil(ShopWidgetLink(url: URL(string: bad)!), bad)
        }
    }
}
