import XCTest
@testable import ShopCore

@MainActor
final class AssistantViewModelTests: XCTestCase {
    func testSendAppendsOwnerAndNanaMessages() async {
        let h = Harness()
        h.transport.route("POST", "\(shopPrefix)/assistant/chat", fixture: "chat_reply")
        let vm = ShopAssistantViewModel(client: h.client, shopId: 1)
        await vm.send("Tóm tắt đơn hôm nay")
        XCTAssertEqual(vm.messages.map(\.role), ["owner", "nana"])
        XCTAssertTrue(vm.messages[1].text.contains("278.000đ"))
        XCTAssertFalse(vm.isSending)
        XCTAssertEqual(h.transport.bodyJSON(h.transport.recorded[0])["message"] as? String, "Tóm tắt đơn hôm nay")
    }

    func testFailureRestoresTheDraftAndRollsBackTheBubble() async {
        let h = Harness()
        h.transport.failure = URLError(.timedOut)
        let vm = ShopAssistantViewModel(client: h.client, shopId: 1)
        vm.draft = "Soạn bài đăng"
        await vm.send()
        XCTAssertTrue(vm.messages.isEmpty)
        XCTAssertEqual(vm.draft, "Soạn bài đăng")
        XCTAssertNotNil(vm.errorMessage)
    }

    func testBlankMessagesAreIgnoredAndHistoryLoads() async {
        let h = Harness()
        h.transport.route("GET", "\(shopPrefix)/assistant/history", fixture: "chat_history")
        let vm = ShopAssistantViewModel(client: h.client, shopId: 1)
        await vm.send("   ")
        XCTAssertTrue(h.transport.recorded.isEmpty)
        await vm.load()
        XCTAssertEqual(vm.messages.count, 2)
    }

    func testAuthFailureNotifiesSession() async {
        let h = Harness()
        h.transport.route("POST", "\(shopPrefix)/assistant/chat", status: 401, json: #"{"detail":"API key revoked"}"#)
        let vm = ShopAssistantViewModel(client: h.client, shopId: 1)
        var signedOut = false
        vm.onAuthFailure = { signedOut = true }
        await vm.send("hi")
        XCTAssertTrue(signedOut)
    }
}

@MainActor
final class InboxViewModelTests: XCTestCase {
    func testTakeoverTogglesAndRefreshesList() async throws {
        let h = Harness()
        h.transport.route("GET", "\(shopPrefix)/conversations", fixture: "conversations")
        h.transport.route("GET", "\(shopPrefix)/conversations/1", fixture: "thread")
        h.transport.route("PATCH", "\(shopPrefix)/conversations/1", fixture: "takeover_on")
        let vm = ShopInboxViewModel(client: h.client, shopId: 1)
        await vm.loadConversations()
        let human = try XCTUnwrap(vm.conversations.first { $0.needsHuman })
        await vm.open(human)
        XCTAssertEqual(vm.thread?.messages.count, 2)
        await vm.setTakeover(true)
        XCTAssertEqual(vm.thread?.conversation.botPaused, true)
        XCTAssertEqual(vm.thread?.messages.count, 2, "thread messages are kept")
        XCTAssertEqual(h.transport.requests("GET", "\(shopPrefix)/conversations").count, 2)
    }

    func testNeedsHumanFilterUsesServerStatus() async {
        let h = Harness()
        h.transport.route("GET", "\(shopPrefix)/conversations", fixture: "conversations_needs_human")
        let vm = ShopInboxViewModel(client: h.client, shopId: 1)
        vm.filter = .needsHuman
        await vm.loadConversations()
        XCTAssertEqual(h.transport.recorded[0].query, "status=needs_human")
        XCTAssertTrue(vm.conversations.allSatisfy(\.needsHuman))
    }

    func testManualReplyReloadsThreadAndReportsServerRefusal() async throws {
        let h = Harness()
        h.transport.route("GET", "\(shopPrefix)/conversations/1", fixture: "thread")
        h.transport.route("POST", "\(shopPrefix)/conversations/1/reply", fixture: "reply")
        let vm = ShopInboxViewModel(client: h.client, shopId: 1)
        vm.thread = try Fixture.decode(ShopThread.self, "thread")
        let ok = await vm.sendReply("  Dạ shop xác nhận ạ  ")
        XCTAssertTrue(ok)
        XCTAssertEqual(h.transport.bodyJSON(h.transport.requests("POST", "\(shopPrefix)/conversations/1/reply")[0])["text"] as? String, "Dạ shop xác nhận ạ")

        h.transport.route("POST", "\(shopPrefix)/conversations/1/reply", status: 409, json: #"{"detail":"Đã quá 24 giờ kể từ tin nhắn cuối của khách"}"#)
        let bad = await vm.sendReply("hello")
        XCTAssertFalse(bad)
        XCTAssertEqual(vm.errorMessage, "Đã quá 24 giờ kể từ tin nhắn cuối của khách")
        let none = await vm.sendReply("   ")
        XCTAssertFalse(none)
    }

    func testComments() async {
        let h = Harness()
        h.transport.route("GET", "\(shopPrefix)/comments", fixture: "comments")
        let vm = ShopInboxViewModel(client: h.client, shopId: 1)
        await vm.loadComments()
        XCTAssertEqual(vm.comments.count, 2)
    }
}

@MainActor
final class OrdersViewModelTests: XCTestCase {
    func testStatusUpdateReplacesRowAndValidatesStatus() async throws {
        let h = Harness()
        h.transport.route("GET", "\(shopPrefix)/orders", fixture: "orders")
        h.transport.route("PATCH", "\(shopPrefix)/orders/1", fixture: "order_patch")
        let vm = ShopOrdersViewModel(client: h.client, shopId: 1)
        await vm.load()
        let order = try XCTUnwrap(vm.orders.first)
        await vm.update(order, to: "teleported")
        XCTAssertTrue(h.transport.requests("PATCH", "\(shopPrefix)/orders/1").isEmpty, "invalid statuses never reach the server")
        await vm.update(order, to: "confirmed")
        XCTAssertEqual(vm.orders.first?.status, "confirmed")
        XCTAssertEqual(h.transport.bodyJSON(h.transport.requests("PATCH", "\(shopPrefix)/orders/1")[0])["status"] as? String, "confirmed")
    }

    func testRowLeavesAFilteredList() async throws {
        let h = Harness()
        h.transport.route("GET", "\(shopPrefix)/orders", fixture: "orders")
        h.transport.route("PATCH", "\(shopPrefix)/orders/1", fixture: "order_patch")
        let vm = ShopOrdersViewModel(client: h.client, shopId: 1)
        vm.statusFilter = "new"
        await vm.load()
        XCTAssertEqual(h.transport.recorded[0].query, "status=new")
        await vm.update(vm.orders[0], to: "confirmed")
        XCTAssertTrue(vm.orders.isEmpty)
    }
}

@MainActor
final class ContentViewModelTests: XCTestCase {
    func testScheduleWindowMatchesServerRule() async {
        let now = ShopDate.parse("2026-12-14T00:00:00Z")!
        XCTAssertNotNil(ShopContentViewModel.scheduleError(for: now.addingTimeInterval(5 * 60), now: now))
        XCTAssertNil(ShopContentViewModel.scheduleError(for: now.addingTimeInterval(11 * 60), now: now))
        XCTAssertNil(ShopContentViewModel.scheduleError(for: now.addingTimeInterval(29 * 86_400), now: now))
        XCTAssertNotNil(ShopContentViewModel.scheduleError(for: now.addingTimeInterval(31 * 86_400), now: now))
    }

    func testDraftPublishScheduleFlow() async throws {
        let h = Harness()
        h.transport.route("POST", "\(shopPrefix)/posts", fixture: "post_draft")
        h.transport.route("POST", "\(shopPrefix)/posts/1/publish", fixture: "post_publish")
        h.transport.route("POST", "\(shopPrefix)/posts/2/schedule", fixture: "post_schedule")
        let vm = ShopContentViewModel(client: h.client, shopId: 1)
        let ok = await vm.createDraft("Thanh lý tã quần 139k")
        XCTAssertTrue(ok)
        XCTAssertEqual(vm.posts.first?.status, "draft")
        await vm.publish(vm.posts[0])
        XCTAssertEqual(vm.posts.first?.status, "published")
        XCTAssertEqual(vm.notice, "Đã đăng lên Page.")

        vm.posts.append(try Fixture.decode(ShopPostEnvelope.self, "post_draft2").post)
        let soon = Date().addingTimeInterval(120)
        await vm.schedule(vm.posts[1], at: soon)
        XCTAssertTrue(h.transport.requests("POST", "\(shopPrefix)/posts/2/schedule").isEmpty, "too-soon schedules are rejected locally")
        XCTAssertNotNil(vm.errorMessage)
        await vm.schedule(vm.posts[1], at: Date().addingTimeInterval(3 * 3600))
        XCTAssertEqual(vm.posts[1].status, "scheduled")
        let blank = await vm.createDraft("   ")
        XCTAssertFalse(blank)
    }

    func testServerErrorOnPublishIsShownInVietnameseAndPostKept() async throws {
        let h = Harness()
        h.transport.route("POST", "\(shopPrefix)/posts/1/publish", status: 409, json: #"{"detail":"Chưa kết nối Page nào","code":"no_page"}"#)
        let vm = ShopContentViewModel(client: h.client, shopId: 1)
        vm.posts = [try Fixture.decode(ShopPostEnvelope.self, "post_draft").post]
        await vm.publish(vm.posts[0])
        XCTAssertEqual(vm.errorMessage, "Chưa kết nối Page nào")
        XCTAssertEqual(vm.posts.count, 1)
    }
}

@MainActor
final class AdsViewModelTests: XCTestCase {
    func testDraftsAreAlwaysPausedAndNothingElseIsEverCalled() async throws {
        let h = Harness()
        h.transport.route("GET", "\(shopPrefix)/ads/summary", fixture: "ads_summary")
        h.transport.route("POST", "\(shopPrefix)/ads/proposals", fixture: "ads_proposals")
        h.transport.route("POST", "\(shopPrefix)/ads/drafts", fixture: "ads_draft_create")
        h.transport.route("GET", "\(shopPrefix)/ads/drafts", fixture: "ads_drafts")
        let vm = ShopAdsViewModel(client: h.client, shopId: 1)
        await vm.loadSummary()
        XCTAssertEqual(vm.summary?.totals.messages, 30)
        await vm.generateProposals()
        await vm.createPausedDraft(vm.proposals[0])
        XCTAssertEqual(vm.drafts.first?.status, "PAUSED")
        let sent = h.transport.bodyJSON(h.transport.requests("POST", "\(shopPrefix)/ads/drafts")[0])
        XCTAssertEqual(sent["status"] as? String, "PAUSED")
        for r in h.transport.recorded {
            XCTAssertFalse(r.path.lowercased().contains("activate"))
            XCTAssertFalse(r.path.lowercased().contains("resume"))
            XCTAssertTrue(["GET", "POST"].contains(r.method))
        }
    }

    func testANonPausedProposalIsRefusedBeforeAnyRequest() async throws {
        let h = Harness()
        let vm = ShopAdsViewModel(client: h.client, shopId: 1)
        let p = try Fixture.decode(ShopAdProposalsResponse.self, "ads_proposals").proposals[0]
        let active = ShopAdProposal(name: p.name, objective: p.objective, dailyBudget: p.dailyBudget,
                                    targeting: p.targeting, copy: p.copy, status: "ACTIVE")
        await vm.createPausedDraft(active)
        XCTAssertTrue(h.transport.recorded.isEmpty)
        XCTAssertNotNil(vm.errorMessage)
    }

    func testPlanGateSurfacesServerMessage() async {
        let h = Harness()
        h.transport.route("GET", "\(shopPrefix)/ads/summary", status: 402, json: #"{"detail":"Trợ lý Quảng cáo cần gói Pro trở lên","code":"plan_required"}"#)
        let vm = ShopAdsViewModel(client: h.client, shopId: 1)
        await vm.loadSummary()
        XCTAssertEqual(vm.errorMessage, "Trợ lý Quảng cáo cần gói Pro trở lên")
        XCTAssertNil(vm.summary)
    }
}

@MainActor
final class KnowledgeViewModelTests: XCTestCase {
    func testEditPriceFaqAndSaveWholeDocument() async throws {
        let h = Harness()
        h.transport.route("GET", "\(shopPrefix)/knowledge", fixture: "knowledge")
        h.transport.route("PUT", "\(shopPrefix)/knowledge", fixture: "knowledge_saved")
        let vm = ShopKnowledgeViewModel(client: h.client, shopId: 1)
        await vm.load()
        XCTAssertFalse(vm.isDirty)
        vm.setPrice("135k", forProductAt: 1)
        vm.knowledge.setString("opening_hours", "8h-21h")
        vm.addFAQ()
        XCTAssertTrue(vm.isDirty)
        XCTAssertEqual(vm.knowledge.products[1].price, 135000)
        await vm.save()
        XCTAssertFalse(vm.isDirty)
        let body = h.transport.bodyJSON(h.transport.requests("PUT", "\(shopPrefix)/knowledge")[0])
        let k = try XCTUnwrap(body["knowledge"] as? [String: Any])
        XCTAssertNotNil(k["handoff_rules"], "fields the app does not edit are sent back untouched")
        XCTAssertNotNil(k["redirect_rules"])
        let products = try XCTUnwrap(k["products"] as? [[String: Any]])
        XCTAssertEqual(products[1]["price"] as? Int, 135000)
        XCTAssertNotNil(products[1]["aliases"], "unknown product keys survive")
    }

    func testAddRemoveProductAndFaq() async {
        let vm = ShopKnowledgeViewModel(client: Harness().client, shopId: 1)
        vm.addProduct()
        vm.addProduct()
        XCTAssertEqual(vm.knowledge.products.count, 2)
        vm.removeProducts(at: IndexSet(integer: 0))
        XCTAssertEqual(vm.knowledge.products.count, 1)
        vm.addFAQ()
        vm.removeFAQ(at: IndexSet(integer: 0))
        XCTAssertTrue(vm.knowledge.faq.isEmpty)
    }

    func testRowEditorsTouchOnlyTheirRow() async {
        let vm = ShopKnowledgeViewModel(client: Harness().client, shopId: 1)
        vm.knowledge = ShopKnowledge(raw: ["products": .array([.object(["name": .string("A"), "aliases": .array([.string("a1")])]), .object(["name": .string("B")])])])
        vm.updateProduct(at: 0) { $0.name = "A2"; $0.note = "hot" }
        vm.updateProduct(at: 9) { $0.name = "ignored" }
        XCTAssertEqual(vm.knowledge.products.map(\.name), ["A2", "B"])
        XCTAssertEqual(vm.knowledge.products[0].raw["aliases"], .array([.string("a1")]))
        vm.addFAQ()
        vm.updateFAQ(at: 0) { $0.question = "Ship?"; $0.answer = "Có" }
        XCTAssertEqual(vm.knowledge.faq, [ShopFAQEntry(question: "Ship?", answer: "Có")])
    }

    func testMissingPoliciesAreFlagged() async {
        var k = ShopKnowledge()
        XCTAssertEqual(k.missingPolicyKeys.count, 6)
        k.setString("shipping_policy", "Freeship nội thành")
        k.setString("return_policy", "   ")
        XCTAssertFalse(k.missingPolicyKeys.contains("shipping_policy"))
        XCTAssertTrue(k.missingPolicyKeys.contains("return_policy"))
    }
}

@MainActor
final class AddonsViewModelTests: XCTestCase {
    func testEnableTelegramThenDisable() async throws {
        let h = Harness()
        h.transport.route("GET", "\(shopPrefix)/addons", fixture: "addons")
        h.transport.route("PUT", "\(shopPrefix)/addons/telegram", fixture: "addon_set")
        h.transport.route("POST", "\(shopPrefix)/addons/telegram/test", fixture: "addon_test")
        let vm = ShopAddonsViewModel(client: h.client, shopId: 1)
        await vm.load()
        let tg = try XCTUnwrap(vm.addons.first { $0.key == "telegram" })
        XCTAssertFalse(tg.enabled)
        await vm.save(tg, enabled: true, config: ["bot_token": "123:ABC-secret", "chat_id": "-100"])
        XCTAssertTrue(vm.addons.first { $0.key == "telegram" }!.enabled)
        await vm.sendTest(vm.addons.first { $0.key == "telegram" }!)
        XCTAssertEqual(vm.notice, "Đã gửi tin nhắn thử.")
    }

    func testStubAddonsRefusedByServerSurfaceAMessage() async throws {
        let h = Harness()
        h.transport.route("PUT", "\(shopPrefix)/addons/zalo_oa", status: 409, json: #"{"detail":"Tiện ích này sắp ra mắt"}"#)
        let vm = ShopAddonsViewModel(client: h.client, shopId: 1)
        vm.addons = try Fixture.decode(ShopAddonsResponse.self, "addons").addons
        await vm.save(vm.addons.first { $0.key == "zalo_oa" }!, enabled: true, config: ["oa_id": "1", "access_token": "t"])
        XCTAssertEqual(vm.errorMessage, "Tiện ích này sắp ra mắt")
    }
}

@MainActor
final class BillingViewModelTests: XCTestCase {
    func testInvoiceThenPollingUpgradesAndNotifies() async throws {
        let h = Harness()
        h.transport.route("POST", "\(shopPrefix)/billing/invoices", fixture: "invoice_created")
        h.transport.route("GET", "\(shopPrefix)/billing/invoices/NANA234567", fixture: "invoice_pending")
        let vm = ShopBillingViewModel(client: h.client, shopId: 1)
        var paidCallbacks = 0
        vm.onPaid = { paidCallbacks += 1 }
        await vm.startUpgrade(plan: "pro")
        XCTAssertEqual(vm.invoice?.amount, 299000)
        XCTAssertTrue(vm.invoice?.qrUrl.contains("img.vietqr.io") == true)

        var sleeps = 0
        // payment webhook lands after the second poll
        await vm.pollUntilPaid(interval: 4, maxAttempts: 10, sleep: { _ in
            sleeps += 1
            if sleeps == 3 { h.transport.route("GET", "\(shopPrefix)/billing/invoices/NANA234567", fixture: "invoice_paid") }
        })
        XCTAssertEqual(sleeps, 3)
        XCTAssertEqual(vm.invoice?.status, "paid")
        XCTAssertTrue(vm.justPaid)
        XCTAssertEqual(paidCallbacks, 1)
        XCTAssertEqual(h.transport.requests("GET", "\(shopPrefix)/billing/invoices/NANA234567").count, 3)
    }

    func testPollingStopsAtMaxAttemptsAndWhenCancelled() async {
        let h = Harness()
        h.transport.route("POST", "\(shopPrefix)/billing/invoices", fixture: "invoice_created")
        h.transport.route("GET", "\(shopPrefix)/billing/invoices/NANA234567", fixture: "invoice_pending")
        let vm = ShopBillingViewModel(client: h.client, shopId: 1)
        await vm.startUpgrade(plan: "pro")
        var n = 0
        await vm.pollUntilPaid(interval: 1, maxAttempts: 4, sleep: { _ in n += 1 })
        XCTAssertEqual(n, 4)
        XCTAssertFalse(vm.justPaid)
        XCTAssertTrue(vm.invoice?.isPending == true)

        let task = Task { await vm.pollUntilPaid(interval: 0.01, maxAttempts: 1_000_000) }
        task.cancel()
        await task.value
    }

    func testVietQRCanBeSwitchedOffForAppStoreBuilds() async {
        ShopFeatureFlags.vietQRUpgradeEnabled = false
        defer { ShopFeatureFlags.vietQRUpgradeEnabled = true }
        let h = Harness()
        let vm = ShopBillingViewModel(client: h.client, shopId: 1)
        await vm.startUpgrade(plan: "pro")
        XCTAssertTrue(h.transport.recorded.isEmpty)
        XCTAssertNotNil(vm.errorMessage)
    }

    func testPlansLoad() async {
        let h = Harness(signedIn: false)
        h.transport.route("GET", "/v1/shop/plans", fixture: "plans")
        let vm = ShopBillingViewModel(client: h.client, shopId: 1)
        await vm.load()
        XCTAssertEqual(vm.plans.map(\.key), ["free", "pro", "pro_plus"])
    }
}

@MainActor
final class OverviewViewModelTests: XCTestCase {
    func testCapabilitiesLoad() async {
        let h = Harness()
        h.transport.route("GET", "\(shopPrefix)/facebook/capabilities", fixture: "capabilities")
        let vm = ShopOverviewViewModel(client: h.client, shopId: 1)
        await vm.loadCapabilities()
        XCTAssertEqual(vm.capabilities.count, 10)
    }
}
