//
//  ShopViewModels.swift
//  ShopCore
//
//  One small view model per Shop screen. They hold no UI code, so they compile and are unit-tested
//  without an iOS simulator (see ShopCoreTests).
//

import Foundation
#if canImport(Combine)
import Combine
#endif

@MainActor
class ShopViewModel: ObservableObject {
    @Published var errorMessage: String?
    @Published var isLoading = false

    let client: ShopAPIClient
    let shopId: Int
    /// Called when the server rejects the API key so the session can send the owner back to sign-in.
    var onAuthFailure: (() -> Void)?

    init(client: ShopAPIClient, shopId: Int) {
        self.client = client
        self.shopId = shopId
    }

    func fail(_ error: Error) {
        if let e = error as? ShopAPIError, e.isAuthFailure { onAuthFailure?() }
        errorMessage = shopMessage(for: error)
    }
}

// MARK: - Trợ lý Nana

@MainActor
final class ShopAssistantViewModel: ShopViewModel {
    @Published var messages: [ShopChatMessage] = []
    @Published var draft = ""
    @Published var isSending = false

    static let suggestions = [
        "Tóm tắt đơn hôm nay",
        "Hội thoại nào cần người xử lý?",
        "Soạn bài đăng giới thiệu shop",
        "Hiệu quả quảng cáo 7 ngày qua",
        "Còn bao nhiêu tin nhắn AI tháng này?",
    ]

    func load() async {
        do { messages = try await client.chatHistory(shopId: shopId) } catch { fail(error) }
    }

    func send(_ text: String? = nil) async {
        let message = (text ?? draft).trimmingCharacters(in: .whitespacesAndNewlines)
        guard !message.isEmpty, !isSending else { return }
        isSending = true
        errorMessage = nil
        draft = ""
        messages.append(ShopChatMessage(role: "owner", text: message))
        defer { isSending = false }
        do {
            let reply = try await client.chat(shopId: shopId, message: message)
            messages.append(ShopChatMessage(role: "nana", text: reply.reply))
        } catch {
            draft = message
            messages.removeLast()
            fail(error)
        }
    }
}

// MARK: - Tổng quan

@MainActor
final class ShopOverviewViewModel: ShopViewModel {
    @Published var capabilities: [ShopCapability] = []

    func loadCapabilities() async {
        do { capabilities = try await client.capabilities(shopId: shopId).services } catch { fail(error) }
    }
}

// MARK: - Inbox & comments

@MainActor
final class ShopInboxViewModel: ShopViewModel {
    enum Filter: String, CaseIterable { case all, needsHuman }

    @Published var conversations: [ShopConversation] = []
    @Published var comments: [ShopComment] = []
    @Published var thread: ShopThread?
    @Published var filter: Filter = .all
    @Published var isSending = false

    func loadConversations() async {
        isLoading = true
        defer { isLoading = false }
        do {
            conversations = try await client.conversations(shopId: shopId, status: filter == .needsHuman ? "needs_human" : nil)
        } catch { fail(error) }
    }

    func loadComments() async {
        do { comments = try await client.comments(shopId: shopId) } catch { fail(error) }
    }

    func open(_ conversation: ShopConversation) async {
        do { thread = try await client.thread(shopId: shopId, conversationId: conversation.id) } catch { fail(error) }
    }

    func setTakeover(_ takeover: Bool) async {
        guard let t = thread else { return }
        do {
            let updated = try await client.setHumanTakeover(shopId: shopId, conversationId: t.conversation.id, takeover: takeover)
            thread = ShopThread(conversation: updated, messages: t.messages)
            await loadConversations()
        } catch { fail(error) }
    }

    func sendReply(_ text: String) async -> Bool {
        let body = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard let t = thread, !body.isEmpty, !isSending else { return false }
        isSending = true
        defer { isSending = false }
        do {
            _ = try await client.reply(shopId: shopId, conversationId: t.conversation.id, text: body)
            thread = try await client.thread(shopId: shopId, conversationId: t.conversation.id)
            return true
        } catch {
            fail(error)
            return false
        }
    }
}

// MARK: - Đơn hàng

@MainActor
final class ShopOrdersViewModel: ShopViewModel {
    @Published var orders: [ShopOrder] = []
    @Published var statusFilter: String?

    func load() async {
        isLoading = true
        defer { isLoading = false }
        do { orders = try await client.orders(shopId: shopId, status: statusFilter) } catch { fail(error) }
    }

    func update(_ order: ShopOrder, to status: String) async {
        guard status != order.status, ShopFormat.orderStatuses.contains(status) else { return }
        do {
            let updated = try await client.updateOrder(shopId: shopId, orderId: order.id, status: status)
            if let i = orders.firstIndex(where: { $0.id == order.id }) {
                if let f = statusFilter, f != updated.status { orders.remove(at: i) } else { orders[i] = updated }
            }
        } catch { fail(error) }
    }
}

// MARK: - Page & bài đăng

@MainActor
final class ShopContentViewModel: ShopViewModel {
    @Published var pages: [ShopPageInfo] = []
    @Published var posts: [ShopPost] = []
    @Published var notice: String?

    static let minLead: TimeInterval = 10 * 60
    static let maxLead: TimeInterval = 30 * 86_400

    /// Mirrors the server rule (Meta native scheduling: 10 minutes to 30 days ahead).
    static func scheduleError(for date: Date, now: Date = Date()) -> String? {
        if date < now.addingTimeInterval(minLead) || date > now.addingTimeInterval(maxLead) {
            return "Thời gian đăng phải từ 10 phút đến 30 ngày kể từ bây giờ."
        }
        return nil
    }

    func load() async {
        isLoading = true
        defer { isLoading = false }
        do {
            async let p = client.pages(shopId: shopId)
            async let q = client.posts(shopId: shopId)
            pages = try await p
            posts = try await q
        } catch { fail(error) }
    }

    func connectPage(pageId: String, token: String) async -> Bool {
        do {
            _ = try await client.connectPage(shopId: shopId, pageId: pageId.trimmingCharacters(in: .whitespaces),
                                             accessToken: token.trimmingCharacters(in: .whitespaces))
            notice = "Đã kết nối Page."
            await load()
            return true
        } catch { fail(error); return false }
    }

    func createDraft(_ text: String) async -> Bool {
        let body = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !body.isEmpty else { return false }
        do {
            posts.insert(try await client.createDraft(shopId: shopId, message: body), at: 0)
            notice = "Đã lưu bản nháp."
            return true
        } catch { fail(error); return false }
    }

    func publish(_ post: ShopPost) async {
        await replace(post) { try await self.client.publish(shopId: self.shopId, postId: post.id) }
        if errorMessage == nil { notice = "Đã đăng lên Page." }
    }

    func schedule(_ post: ShopPost, at date: Date, now: Date = Date()) async {
        if let e = Self.scheduleError(for: date, now: now) { errorMessage = e; return }
        await replace(post) { try await self.client.schedule(shopId: self.shopId, postId: post.id, at: date) }
        if errorMessage == nil { notice = "Đã lên lịch đăng." }
    }

    private func replace(_ post: ShopPost, _ op: () async throws -> ShopPost) async {
        errorMessage = nil
        do {
            let updated = try await op()
            if let i = posts.firstIndex(where: { $0.id == post.id }) { posts[i] = updated }
        } catch { fail(error) }
    }
}

// MARK: - Quảng cáo FB

@MainActor
final class ShopAdsViewModel: ShopViewModel {
    @Published var summary: ShopAdSummary?
    @Published var proposals: [ShopAdProposal] = []
    @Published var drafts: [ShopAdDraft] = []
    @Published var datePreset = "last_7d"
    @Published var notice: String?

    static let presets: [(key: String, label: String)] = [
        ("today", "Hôm nay"), ("yesterday", "Hôm qua"), ("last_7d", "7 ngày"), ("last_30d", "30 ngày"),
    ]

    func loadSummary() async {
        isLoading = true
        defer { isLoading = false }
        do { summary = try await client.adsSummary(shopId: shopId, datePreset: datePreset) } catch { fail(error) }
    }

    func loadDrafts() async {
        do { drafts = try await client.adDrafts(shopId: shopId) } catch { fail(error) }
    }

    func connect(adAccountId: String, token: String) async -> Bool {
        do {
            _ = try await client.connectAdAccount(shopId: shopId, adAccountId: adAccountId.trimmingCharacters(in: .whitespaces),
                                                  accessToken: token.trimmingCharacters(in: .whitespaces))
            notice = "Đã kết nối tài khoản quảng cáo."
            return true
        } catch { fail(error); return false }
    }

    func generateProposals() async {
        isLoading = true
        defer { isLoading = false }
        do { proposals = try await client.adProposals(shopId: shopId) } catch { fail(error) }
    }

    /// Only ever creates PAUSED drafts. There is no activate/resume operation anywhere in the client.
    func createPausedDraft(_ proposal: ShopAdProposal) async {
        guard proposal.status.uppercased() == "PAUSED" else {
            errorMessage = "Chỉ có thể tạo bản nháp ở trạng thái TẠM DỪNG."
            return
        }
        do {
            let d = try await client.createPausedAdDraft(shopId: shopId, proposal: proposal)
            drafts.insert(d, at: 0)
            notice = "Đã tạo bản nháp TẠM DỪNG. Hãy xem lại trong Meta Ads Manager trước khi bật."
        } catch { fail(error) }
    }
}

// MARK: - Kiến thức Shop

@MainActor
final class ShopKnowledgeViewModel: ShopViewModel {
    @Published var knowledge = ShopKnowledge()
    @Published var isSaving = false
    @Published var notice: String?
    private(set) var original = ShopKnowledge()

    var isDirty: Bool { knowledge != original }

    func load() async {
        isLoading = true
        defer { isLoading = false }
        do {
            let k = try await client.knowledge(shopId: shopId)
            knowledge = k
            original = k
        } catch { fail(error) }
    }

    func save() async {
        isSaving = true
        errorMessage = nil
        defer { isSaving = false }
        do {
            let saved = try await client.saveKnowledge(shopId: shopId, knowledge)
            knowledge = saved
            original = saved
            notice = "Đã lưu. Bot dùng kiến thức mới ngay."
        } catch { fail(error) }
    }

    func addProduct() { var p = knowledge.products; p.append(ShopProductEntry(raw: ["name": .string("")])); knowledge.products = p }
    func removeProducts(at offsets: IndexSet) { var p = knowledge.products; p.removeShopItems(at: offsets); knowledge.products = p }
    func addFAQ() { var f = knowledge.faq; f.append(ShopFAQEntry(question: "", answer: "")); knowledge.faq = f }
    func removeFAQ(at offsets: IndexSet) { var f = knowledge.faq; f.removeShopItems(at: offsets); knowledge.faq = f }

    func updateProduct(at index: Int, _ mutate: (inout ShopProductEntry) -> Void) {
        var p = knowledge.products
        guard p.indices.contains(index) else { return }
        mutate(&p[index])
        knowledge.products = p
    }

    func updateFAQ(at index: Int, _ mutate: (inout ShopFAQEntry) -> Void) {
        var f = knowledge.faq
        guard f.indices.contains(index) else { return }
        mutate(&f[index])
        knowledge.faq = f
    }

    func setPrice(_ text: String, forProductAt index: Int, old: Bool = false) {
        var p = knowledge.products
        guard p.indices.contains(index) else { return }
        let parsed = ShopFormat.parsePrice(text)
        if old { p[index].oldPrice = parsed } else { p[index].price = parsed }
        knowledge.products = p
    }
}

private extension Array {
    /// Local equivalent of SwiftUI's `remove(atOffsets:)` (kept private to avoid clashing with it).
    mutating func removeShopItems(at offsets: IndexSet) {
        for i in offsets.sorted(by: >) where indices.contains(i) { remove(at: i) }
    }
}

// MARK: - Tiện ích

@MainActor
final class ShopAddonsViewModel: ShopViewModel {
    @Published var addons: [ShopAddon] = []
    @Published var notice: String?

    func load() async {
        isLoading = true
        defer { isLoading = false }
        do { addons = try await client.addons(shopId: shopId) } catch { fail(error) }
    }

    /// `config` may contain the masked secret echoed back from the server; the server keeps the stored value then.
    func save(_ addon: ShopAddon, enabled: Bool, config: [String: String]?) async {
        errorMessage = nil
        do {
            let updated = try await client.setAddon(shopId: shopId, key: addon.key, enabled: enabled, config: config)
            if let i = addons.firstIndex(where: { $0.key == addon.key }) { addons[i] = updated }
            notice = enabled ? "Đã bật tiện ích." : "Đã tắt tiện ích."
        } catch { fail(error) }
    }

    func sendTest(_ addon: ShopAddon) async {
        errorMessage = nil
        do {
            try await client.testAddon(shopId: shopId, key: addon.key)
            notice = "Đã gửi tin nhắn thử."
        } catch { fail(error) }
    }
}

// MARK: - Gói dịch vụ

@MainActor
final class ShopBillingViewModel: ShopViewModel {
    @Published var plans: [ShopPlan] = []
    @Published var invoice: ShopInvoice?
    @Published var justPaid = false
    var onPaid: (() async -> Void)?

    func load() async {
        do { plans = try await client.plans() } catch { fail(error) }
    }

    func startUpgrade(plan: String) async {
        guard ShopFeatureFlags.vietQRUpgradeEnabled else {
            errorMessage = "Nâng cấp gói hiện chỉ khả dụng trên web: shop.narna.org"
            return
        }
        errorMessage = nil
        justPaid = false
        do { invoice = try await client.createInvoice(shopId: shopId, plan: plan) } catch { fail(error) }
    }

    /// One poll. Returns true once the SePay/Casso webhook has marked the invoice paid.
    @discardableResult
    func pollOnce() async -> Bool {
        guard let inv = invoice, inv.isPending else { return invoice?.isPaid ?? false }
        do {
            let status = try await client.invoice(shopId: shopId, refCode: inv.refCode)
            invoice = status.invoice
            if status.invoice.isPaid {
                justPaid = true
                await onPaid?()
                return true
            }
        } catch { fail(error) }
        return false
    }

    /// Poll every `interval` seconds until paid, cancelled, or `maxAttempts` is reached.
    func pollUntilPaid(interval: TimeInterval = 4, maxAttempts: Int = 450,
                       sleep: (TimeInterval) async -> Void = { seconds in _ = try? await Task.sleep(nanoseconds: UInt64(seconds * 1_000_000_000)) }) async {
        var attempts = 0
        while !Task.isCancelled, attempts < maxAttempts, invoice?.isPending == true {
            await sleep(interval)
            if Task.isCancelled { return }
            attempts += 1
            if await pollOnce() { return }
        }
    }
}
