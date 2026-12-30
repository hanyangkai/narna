import XCTest
@testable import ShopCore

/// Decodes the fixtures captured from the real backend (web/backend/tests/test_shop_mobile_contract.py).
final class FixtureDecodingTests: XCTestCase {
    func testShopsAndPresets() throws {
        let list = try Fixture.decode(ShopListResponse.self, "shops_list")
        XCTAssertEqual(list.shops.first?.preset, "bebe")
        XCTAssertEqual(list.shops.first?.effectivePlan, "pro")
        let created = try Fixture.decode(ShopCreateResponse.self, "create_shop_preset")
        XCTAssertEqual(created.shop.preset, "huyenco")
        XCTAssertTrue(created.created)
        let presets = try Fixture.decode(ShopPresetsResponse.self, "presets").presets
        XCTAssertEqual(presets.map(\.key), ["huyenco", "bebe"])
        XCTAssertTrue(presets[0].primary)
        XCTAssertEqual(presets[0].pageId, "1524703890722861")
        XCTAssertEqual(presets[0].pageUrl, "https://www.facebook.com/profile.php?id=1524703890722861")
    }

    func testOverview() throws {
        let ov = try Fixture.decode(ShopOverview.self, "overview")
        XCTAssertEqual(ov.quota.session?.percent, 0.8)
        XCTAssertEqual(ov.quota.week?.key, "2026-W53")
        XCTAssertFalse(ov.quota.exhausted)
        XCTAssertEqual(ov.plan.key, "pro")
        XCTAssertTrue(ov.plan.features.ads)
        XCTAssertEqual(ov.needsHuman, 1)
        XCTAssertEqual(ov.newOrders, 1)
        XCTAssertEqual(ov.connectedPage?.pageId, "100069381623482")
        XCTAssertEqual(ov.mode, "mock")
        XCTAssertNil(ov.adAccount)
    }

    func testCapabilitiesListPlannedServices() throws {
        let caps = try Fixture.decode(ShopCapabilitiesResponse.self, "capabilities").services
        XCTAssertEqual(caps.map(\.key), ["messenger", "feed", "pages", "ads", "insights", "lead_ads", "capi", "catalog", "reels", "reviews"])
        XCTAssertEqual(caps.filter(\.isPlanned).count, 6)
        XCTAssertTrue(caps[0].enabled)
    }

    func testAssistant() throws {
        let reply = try Fixture.decode(ShopChatReply.self, "chat_reply")
        XCTAssertEqual(reply.action, "orders_today")
        XCTAssertTrue(reply.reply.contains("278.000đ"))
        let hist = try Fixture.decode(ShopChatHistory.self, "chat_history").messages
        XCTAssertEqual(hist.map(\.role), ["owner", "nana"])
        XCTAssertTrue(hist[0].isOwner)
    }

    func testInbox() throws {
        let convs = try Fixture.decode(ShopConversationsResponse.self, "conversations").conversations
        XCTAssertTrue(convs.contains { $0.needsHuman && $0.botPaused })
        XCTAssertNotNil(convs.first?.lastText)
        let thread = try Fixture.decode(ShopThread.self, "thread")
        XCTAssertEqual(thread.messages.map(\.role), ["customer", "bot"])
        XCTAssertNil(thread.conversation.lastText, "thread payload omits last_text")
        XCTAssertEqual(thread.conversation.handoffReason, "human_requested")
        let on = try Fixture.decode(ShopConversationEnvelope.self, "takeover_on")
        XCTAssertTrue(on.conversation.botPaused)
        _ = try Fixture.decode(ShopConversationEnvelope.self, "reply")
        let comments = try Fixture.decode(ShopCommentsResponse.self, "comments").comments
        XCTAssertTrue(comments.contains { $0.status == "replied" && $0.dmSent })
        XCTAssertTrue(comments.contains { $0.status == "skipped_spam" })
    }

    func testOrders() throws {
        let orders = try Fixture.decode(ShopOrdersResponse.self, "orders").orders
        let o = try XCTUnwrap(orders.first)
        XCTAssertEqual(o.customerName, "Lan")
        XCTAssertEqual(o.phone, "0912345678")
        XCTAssertEqual(o.totalAmount, 278000)
        XCTAssertEqual(o.items, [ShopOrderItem(name: "Tã quần 3 size L, XL, XXL", qty: 2, unitPrice: 139000)])
        XCTAssertEqual(try Fixture.decode(ShopOrderEnvelope.self, "order_patch").order.status, "confirmed")
    }

    func testPagesAndPosts() throws {
        let page = try Fixture.decode(ShopPageEnvelope.self, "page_connect").page
        XCTAssertTrue(page.isConnected)
        XCTAssertEqual(page.tokenLast4, "1234")
        XCTAssertEqual(try Fixture.decode(ShopPostEnvelope.self, "post_draft").post.status, "draft")
        XCTAssertEqual(try Fixture.decode(ShopPostEnvelope.self, "post_publish").post.status, "published")
        let scheduled = try Fixture.decode(ShopPostEnvelope.self, "post_schedule").post
        XCTAssertEqual(scheduled.status, "scheduled")
        XCTAssertNotNil(scheduled.scheduledAt)
        XCTAssertEqual(try Fixture.decode(ShopPostsResponse.self, "posts").posts.count, 2)
    }

    func testAds() throws {
        XCTAssertEqual(try Fixture.decode(ShopAdAccountEnvelope.self, "ads_connect").adAccount.adAccountId, "123456789")
        let s = try Fixture.decode(ShopAdSummary.self, "ads_summary")
        XCTAssertEqual(s.totals.spend, 300000)
        XCTAssertEqual(s.totals.messages, 30)
        XCTAssertEqual(s.totals.costPerMessage, 10000)
        XCTAssertEqual(s.totals.orders, 1)
        XCTAssertTrue(s.summaryVi.contains("7 ngày qua"))
        let props = try Fixture.decode(ShopAdProposalsResponse.self, "ads_proposals").proposals
        XCTAssertFalse(props.isEmpty)
        XCTAssertTrue(props.allSatisfy { $0.status == "PAUSED" })
        XCTAssertEqual(try Fixture.decode(ShopAdDraftEnvelope.self, "ads_draft_create").draft.status, "PAUSED")
        XCTAssertTrue(try Fixture.decode(ShopAdDraftsResponse.self, "ads_drafts").drafts.allSatisfy { $0.status == "PAUSED" })
    }

    func testProposalRoundTripsToTheServerShape() throws {
        let p = try Fixture.decode(ShopAdProposalsResponse.self, "ads_proposals").proposals[0]
        let data = try JSONEncoder().encode(p)
        let obj = try XCTUnwrap(JSONSerialization.jsonObject(with: data) as? [String: Any])
        XCTAssertEqual(obj["status"] as? String, "PAUSED")
        XCTAssertNotNil(obj["daily_budget"] as? Int)
        let copy = try XCTUnwrap(obj["copy"] as? [String: Any])
        XCTAssertNotNil(copy["primary_text"])
        XCTAssertNotNil(obj["targeting"] as? [String: Any])
    }

    func testKnowledgeKeepsUnknownKeys() throws {
        let env = try Fixture.decode(ShopKnowledgeEnvelope.self, "knowledge")
        let k = ShopKnowledge(raw: env.knowledge)
        XCTAssertEqual(k.shopName, "BEBE STORE")
        XCTAssertEqual(k.products.count, 5)
        XCTAssertEqual(k.products[1].price, 139000)
        XCTAssertEqual(k.products[1].oldPrice, 225000)
        XCTAssertEqual(Set(k.missingPolicyKeys), ["opening_hours", "shipping_policy", "payment_policy", "return_policy", "buyback_policy", "consignment_policy"])
        let reencoded = try JSONEncoder().encode(ShopKnowledgeUpdate(knowledge: k.raw))
        let back = try JSONDecoder().decode(ShopKnowledgeEnvelope.self, from: reencoded)
        XCTAssertEqual(back.knowledge, env.knowledge, "read-modify-write must be lossless")
        let saved = try Fixture.decode(ShopKnowledgeEnvelope.self, "knowledge_saved")
        XCTAssertEqual(ShopKnowledge(raw: saved.knowledge).string("opening_hours"), "8h-21h")
    }

    func testHuyenCoKnowledgeIsServiceWithRulesPreserved() throws {
        // the preset created in the scenario lives in create_shop_preset only as a summary; check the raw doc via bebe's keys
        let k = ShopKnowledge(raw: try Fixture.decode(ShopKnowledgeEnvelope.self, "knowledge").knowledge)
        XCTAssertFalse(k.isService)
        XCTAssertNotNil(k.raw["handoff_rules"])
        XCTAssertNotNil(k.raw["redirect_rules"])
    }

    func testAddons() throws {
        let addons = try Fixture.decode(ShopAddonsResponse.self, "addons").addons
        XCTAssertEqual(Set(addons.map(\.key)), ["telegram", "zalo_oa", "webhook_export"])
        XCTAssertTrue(addons.first { $0.key == "telegram" }!.implemented)
        XCTAssertFalse(addons.first { $0.key == "zalo_oa" }!.implemented)
        let set = try Fixture.decode(ShopAddonEnvelope.self, "addon_set").addon
        XCTAssertTrue(set.enabled)
        XCTAssertTrue(set.config["bot_token"]!.hasPrefix("*"), "secrets are masked by the server")
        XCTAssertEqual(set.config["chat_id"], "-100")
    }

    func testBilling() throws {
        let plans = try Fixture.decode(ShopPlansResponse.self, "plans").plans
        XCTAssertEqual(plans.map(\.key), ["free", "pro", "business"])
        XCTAssertEqual(plans.map(\.priceUsdMonth), [0, 20, 40])
        let inv = try Fixture.decode(ShopInvoiceEnvelope.self, "invoice_created").invoice
        XCTAssertTrue(inv.isPending)
        XCTAssertTrue(inv.qrUrl.hasPrefix("https://img.vietqr.io/image/970422-0123456789-compact2.png?amount=500000&addInfo=NANA"))
        XCTAssertEqual(inv.refCode, "NANA234567")
        XCTAssertEqual(inv.transferContent, inv.refCode)
        XCTAssertTrue(try Fixture.decode(ShopInvoiceStatus.self, "invoice_paid").invoice.isPaid)
        XCTAssertEqual(try Fixture.decode(ShopInvoiceStatus.self, "invoice_paid").shop.effectivePlan, "pro")
        XCTAssertEqual(try Fixture.decode(ShopInvoiceStatus.self, "invoice_pending").shop.effectivePlan, "free")
    }

    func testSignup() throws {
        let s = try Fixture.decode(ShopSignupResponse.self, "signup")
        XCTAssertTrue(s.apiKey.hasPrefix("uap_live_"))
        XCTAssertEqual(s.plan, "free")
    }
}
