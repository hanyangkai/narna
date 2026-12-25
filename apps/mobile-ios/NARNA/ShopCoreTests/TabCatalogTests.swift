import XCTest
@testable import ShopCore

final class TabCatalogTests: XCTestCase {
    func testEveryModulePageHasATab() {
        for page in ShopModuleCatalog.pages {
            XCTAssertNotNil(ShopModuleCatalog.tabOfPage[page.id], "page \(page.id) has no tab")
        }
    }

    func testTabSectionsCoverEveryVisiblePageOnce() {
        for role in ["owner", "manager", "staff"] {
            let visible = Set(ShopModuleCatalog.visible(role: role).map(\.id))
            var seen: [String] = []
            for tab in ShopModuleCatalog.Tab.allCases {
                for (_, pages) in ShopModuleCatalog.sections(role: role, tab: tab) {
                    seen += pages.map(\.id)
                }
            }
            XCTAssertEqual(Set(seen), visible, role)
            XCTAssertEqual(seen.count, visible.count, "a page shows in two tabs for \(role)")
        }
    }

    func testStaffSeesNoApprovals() {
        XCTAssertNil(ShopModuleCatalog.page("approvals", role: "staff"))
        XCTAssertNotNil(ShopModuleCatalog.page("approvals", role: "owner"))
    }
}
