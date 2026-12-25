import XCTest
@testable import ShopCore

final class ModuleCatalogTests: XCTestCase {
    func testStaffSeesOnlyTheWebStaffModules() {
        let ids = ShopModuleCatalog.visible(role: "staff").map(\.id)
        XCTAssertEqual(ids, ["inbox", "comments", "inventory", "customers", "fulfillment"])
    }

    func testManagerDoesNotSeeSecurity() {
        let ids = ShopModuleCatalog.visible(role: "manager").map(\.id)
        XCTAssertFalse(ids.contains("security"))
        XCTAssertTrue(ids.contains("approvals"))
        XCTAssertTrue(ids.contains("skills"))
        XCTAssertTrue(ids.contains("company"))
        XCTAssertTrue(ids.contains("helpers"))
        XCTAssertTrue(ids.contains("social"))
    }

    func testCompanyAndHelperPagesRenderLiveFields() throws {
        let company = try JSONDecoder().decode(JSONValue.self, from: Data(#"""
        {"templates":[{"templateId":"ai-growth-company","name":"AI Growth Company","deployable":true,"summary":"Năm phòng ban"}]}
        """#.utf8))
        let companyRows = ShopModuleRender.sections(page: "company", payload: company).flatMap(\.rows)
        XCTAssertEqual(companyRows.first?.id, "ai-growth-company")
        XCTAssertEqual(companyRows.first?.title, "AI Growth Company")
        XCTAssertEqual(companyRows.first?.badge, "deployable")

        let helpers = try JSONDecoder().decode(JSONValue.self, from: Data(#"""
        {"templates":[{"templateId":"executive-assistant","name":"Executive Assistant","summary":"Draft agendas","category":"Business"}]}
        """#.utf8))
        let helperRows = ShopModuleRender.sections(page: "helpers", payload: helpers).flatMap(\.rows)
        XCTAssertEqual(helperRows.first?.title, "Executive Assistant")
        XCTAssertEqual(helperRows.first?.detail, "Draft agendas")
    }

    func testFinanceAndHealthUseLiveFieldNames() throws {
        let finance = try JSONDecoder().decode(JSONValue.self, from: Data(#"""
        {"revenue":120000,"orders":2,"receivables":{"total_outstanding":30000},"payments":{"total_received_amount":90000}}
        """#.utf8))
        let financeRows = ShopModuleRender.sections(page: "finance", payload: finance).flatMap(\.rows)
        XCTAssertEqual(financeRows.first { $0.id == "outstanding" }?.detail, "30000")
        XCTAssertEqual(financeRows.first { $0.id == "received" }?.detail, "90000")

        let health = try JSONDecoder().decode(JSONValue.self, from: Data(#"""
        {"channels":[{"key":"facebook","title":"Facebook","status":"connected"}],"marketplaces":[{"key":"shopee","title":"Shopee","status":"attention"}],"tiktok":[],"shipping":[],"addons":[]}
        """#.utf8))
        let healthRows = ShopModuleRender.sections(page: "health", payload: health).flatMap(\.rows)
        XCTAssertEqual(healthRows.first { $0.title == "Facebook" }?.badge, "Đã kết nối")
        XCTAssertEqual(healthRows.first { $0.title == "Shopee" }?.badge, "Cần kiểm tra")
    }

    func testApprovalsKeepPendingStatusForTheDecideButtons() throws {
        let payload = try JSONDecoder().decode(JSONValue.self, from: Data(#"""
        {"approvals":[{"id":4,"title":"Bài sáng","status":"pending","note":""}],"require_post_approval":true}
        """#.utf8))
        let row = ShopModuleRender.sections(page: "approvals", payload: payload).flatMap(\.rows).first
        XCTAssertEqual(row?.id, "4")
        XCTAssertEqual(row?.title, "Bài sáng")
        XCTAssertEqual(row?.badge, "pending")
    }
}

@MainActor
final class ModuleViewModelTests: XCTestCase {
    func testApprovalDecidePostsApprovedStatus() async {
        let h = Harness()
        h.transport.route("GET", "\(shopPrefix)/session", fixture: "workspace_session")
        h.transport.route("GET", "\(shopPrefix)/approvals", json: #"{"approvals":[{"id":4,"subject_type":"post","subject_id":9,"title":"Bài sáng","status":"pending","note":"","created_at":null,"decided_at":null}],"require_post_approval":true}"#)
        h.transport.route("POST", "\(shopPrefix)/approvals/4/decide", json: #"{"approval":{"id":4,"status":"approved"}}"#)

        let page = ShopModuleCatalog.pages.first { $0.id == "approvals" }!
        let vm = ShopModuleViewModel(client: h.client, shopId: 1, page: page)
        await vm.load()
        vm.draft = "Đăng được"
        await vm.decide(approvalId: "4", approved: true)

        let body = h.transport.bodyJSON(h.transport.requests("POST", "\(shopPrefix)/approvals/4/decide")[0])
        XCTAssertEqual(body["status"] as? String, "approved")
        XCTAssertEqual(body["note"] as? String, "Đăng được")
    }

    func testStaffInventoryLoadDoesNotCallOwnerRoutes() async {
        let h = Harness()
        h.transport.route("GET", "\(shopPrefix)/session", json: #"{"role":"staff","email":"nv@example.com","require_post_approval":false,"permissions":{"staff":["Tồn kho"]}}"#)
        h.transport.route("GET", "\(shopPrefix)/inventory", json: #"{"products":[{"name":"Áo","stock":3,"price":120000}],"moves":[]}"#)

        let page = ShopModuleCatalog.pages.first { $0.id == "inventory" }!
        let vm = ShopModuleViewModel(client: h.client, shopId: 1, page: page)
        await vm.load()
        XCTAssertEqual(vm.role, "staff")
        XCTAssertEqual(vm.sections.first?.rows.first?.title, "Áo")
        XCTAssertTrue(h.transport.requests("GET", "\(shopPrefix)/memory").isEmpty)
        await vm.adjustStock(product: "Áo", delta: 1)
        XCTAssertTrue(h.transport.requests("POST", "\(shopPrefix)/inventory/adjust").isEmpty)
    }

    func testAgentDetailLoadsKnowledgeMemoryAndHealth() async {
        let h = Harness()
        h.transport.route("GET", "\(shopPrefix)/session", fixture: "workspace_session")
        h.transport.route("GET", "\(shopPrefix)/agents", fixture: "workspace_agents")
        h.transport.route("GET", "\(shopPrefix)/tasks", fixture: "workspace_tasks")
        h.transport.route("GET", "\(shopPrefix)/skills", fixture: "workspace_skills")
        h.transport.route("GET", "\(shopPrefix)/approvals", fixture: "workspace_approvals")
        h.transport.route("GET", "\(shopPrefix)/workforce", fixture: "workspace_workforce")
        h.transport.route("GET", "\(shopPrefix)/knowledge", fixture: "knowledge")
        h.transport.route("GET", "\(shopPrefix)/memory", json: #"{"documents":[{"id":1,"title":"Quy trình"}],"decisions":[{"id":"run-1","title":"consult_close"}]}"#)
        h.transport.route("GET", "\(shopPrefix)/integrations/health", json: #"{"channels":[{"key":"facebook","title":"Facebook","status":"not_connected"}],"marketplaces":[],"tiktok":[],"shipping":[],"addons":[]}"#)

        let vm = ShopAgentDetailViewModel(client: h.client, shopId: 1)
        await vm.load()
        XCTAssertFalse(vm.permissionLine.isEmpty)
        XCTAssertTrue(vm.knowledgeLine.contains("sản phẩm"))
        XCTAssertEqual(vm.memoryLine, "1 tài liệu · 1 quyết định")
        XCTAssertEqual(vm.healthRows.first?.badge, "Chưa kết nối")
        XCTAssertNil(vm.errorMessage)
    }

    func testCompanyPageLoadsTemplatesAndDeploys() async {
        let h = Harness()
        h.transport.route("GET", "\(shopPrefix)/session", fixture: "workspace_session")
        h.transport.route("GET", "/v1/company-templates", json: #"{"ok":true,"templates":[{"templateId":"ai-growth-company","name":"AI Growth Company","deployable":true,"summary":"Năm phòng ban"}]}"#)
        h.transport.route("POST", "/v1/companies", json: #"{"ok":true,"company":{"companyId":"co_1","name":"AI Growth Company"}}"#)

        let page = ShopModuleCatalog.pages.first { $0.id == "company" }!
        let vm = ShopModuleViewModel(client: h.client, shopId: 1, page: page)
        await vm.load()
        XCTAssertEqual(vm.sections.first?.rows.first?.title, "AI Growth Company")
        await vm.deployCompany(templateId: "ai-growth-company")
        let body = h.transport.bodyJSON(h.transport.requests("POST", "/v1/companies")[0])
        XCTAssertEqual(body["templateId"] as? String, "ai-growth-company")
    }

    func testHelperPageHiresAndAssignsWithSkill() async {
        let h = Harness()
        h.transport.route("GET", "\(shopPrefix)/session", fixture: "workspace_session")
        h.transport.route("GET", "/v1/agent/templates", json: #"{"ok":true,"templates":[{"templateId":"executive-assistant","name":"Executive Assistant","summary":"Draft agendas","category":"Business"}]}"#)
        h.transport.route("GET", "/v1/agent/skills", json: #"{"ok":true,"skills":[]}"#)
        h.transport.route("POST", "/v1/agent/templates/executive-assistant/install", json: #"{"ok":true,"created":true,"skill":{"skillId":"sk_1","name":"Executive Assistant"}}"#)
        h.transport.route("POST", "\(shopPrefix)/tasks", json: #"{"ok":true,"task":{"id":1}}"#)
        h.transport.route("POST", "/v1/agent/ask", json: #"{"ok":true,"answer":"Lịch họp đã soạn."}"#)

        let page = ShopModuleCatalog.pages.first { $0.id == "helpers" }!
        let vm = ShopModuleViewModel(client: h.client, shopId: 1, page: page)
        await vm.load()
        XCTAssertEqual(vm.sections.first { $0.id == "templates" }?.rows.first?.title, "Executive Assistant")
        await vm.hireHelper(templateId: "executive-assistant")
        XCTAssertEqual(h.transport.requests("POST", "/v1/agent/templates/executive-assistant/install").count, 1)

        vm.draft = "Soạn lịch họp"
        await vm.createFromDraft()
        let ask = h.transport.bodyJSON(h.transport.requests("POST", "/v1/agent/ask")[0])
        XCTAssertEqual(ask["skillId"] as? String, "sk_1")
        XCTAssertEqual(vm.note, "Lịch họp đã soạn.")

        // A slow answer that fails arrives as 200 with ok false.
        h.transport.route("POST", "/v1/agent/ask", json: #"  {"ok":false,"error":"Mô hình đang bận.","answer":"Mô hình đang bận."}"#)
        vm.draft = "Soạn lịch họp"
        await vm.createFromDraft()
        XCTAssertEqual(vm.errorMessage, "Mô hình đang bận.")
    }
}
