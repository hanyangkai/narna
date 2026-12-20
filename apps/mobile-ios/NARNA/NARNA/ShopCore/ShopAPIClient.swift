//
//  ShopAPIClient.swift
//  ShopCore
//
//  Thin async client for /v1/shop. Auth reuses the existing cloud API key (Bearer uap_live_…).
//  There is deliberately NO method that activates/resumes ads: ads are read-only + PAUSED drafts.
//

import Foundation

final class ShopAPIClient {
    let baseURL: String
    private let transport: ShopTransport
    private let credentials: ShopCredentialStore

    init(baseURL: String = ShopConfig.defaultBaseURL, transport: ShopTransport = URLSessionShopTransport(),
         credentials: ShopCredentialStore) {
        self.baseURL = baseURL.hasSuffix("/") ? String(baseURL.dropLast()) : baseURL
        self.transport = transport
        self.credentials = credentials
    }

    // MARK: Core

    private func makeRequest(method: String, path: String, query: [(String, String)] = [],
                             body: Data? = nil, authenticated: Bool = true) throws -> URLRequest {
        guard var comps = URLComponents(string: baseURL + path) else { throw ShopAPIError.invalidURL }
        if !query.isEmpty { comps.queryItems = query.map { URLQueryItem(name: $0.0, value: $0.1) } }
        guard let url = comps.url else { throw ShopAPIError.invalidURL }
        var req = URLRequest(url: url)
        req.httpMethod = method
        req.timeoutInterval = 30
        req.setValue("application/json", forHTTPHeaderField: "Accept")
        if let body {
            req.httpBody = body
            req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        }
        if authenticated {
            guard let key = credentials.apiKey, !key.isEmpty else { throw ShopAPIError.notSignedIn }
            req.setValue("Bearer \(key)", forHTTPHeaderField: "Authorization")
        }
        return req
    }

    private func perform<T: Decodable>(_ req: URLRequest, as type: T.Type) async throws -> T {
        let data: Data
        let http: HTTPURLResponse
        do {
            (data, http) = try await transport.send(req)
        } catch let e as ShopAPIError {
            throw e
        } catch {
            throw ShopAPIError.transport(error.localizedDescription)
        }
        guard (200...299).contains(http.statusCode) else { throw Self.error(status: http.statusCode, data: data) }
        do {
            return try JSONDecoder().decode(T.self, from: data)
        } catch {
            throw ShopAPIError.decoding(String(describing: error))
        }
    }

    static func error(status: Int, data: Data) -> ShopAPIError {
        var message = ""
        var code: String?
        if let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any] {
            if let d = obj["detail"] as? String { message = d }
            else if obj["detail"] != nil { message = "Dữ liệu gửi lên không hợp lệ." }
            code = obj["code"] as? String
        }
        if status == 401 { return .unauthorized }
        return .server(status: status, message: message, code: code)
    }

    private func get<T: Decodable>(_ path: String, query: [(String, String)] = [], authenticated: Bool = true) async throws -> T {
        try await perform(makeRequest(method: "GET", path: path, query: query, authenticated: authenticated), as: T.self)
    }

    private func send<B: Encodable, T: Decodable>(_ method: String, _ path: String, body: B, authenticated: Bool = true) async throws -> T {
        let data = try JSONEncoder().encode(body)
        return try await perform(makeRequest(method: method, path: path, body: data, authenticated: authenticated), as: T.self)
    }

    private func sendEmpty<T: Decodable>(_ method: String, _ path: String) async throws -> T {
        try await perform(makeRequest(method: method, path: path, body: Data("{}".utf8)), as: T.self)
    }

    private func shopPath(_ shopId: Int, _ suffix: String = "") -> String { "/v1/shop/shops/\(shopId)\(suffix)" }

    // MARK: Account & shops

    /// Existing endpoint `POST /v1/auth/signup` (email -> org + API key shown once).
    func signUp(email: String, name: String) async throws -> ShopSignupResponse {
        struct Body: Encodable { let email: String; let name: String }
        return try await send("POST", "/v1/auth/signup", body: Body(email: email, name: name), authenticated: false)
    }

    /// `DELETE /v1/auth/account`: permanently deletes the account, its shops and all their data.
    func deleteAccount() async throws {
        struct Ack: Decodable { let ok: Bool? }
        let _: Ack = try await perform(makeRequest(method: "DELETE", path: "/v1/auth/account"), as: Ack.self)
    }

    func listShops() async throws -> [ShopSummary] {
        (try await get("/v1/shop/shops") as ShopListResponse).shops
    }

    func presets() async throws -> [ShopPreset] {
        (try await get("/v1/shop/presets", authenticated: false) as ShopPresetsResponse).presets
    }

    func createShop(preset: String) async throws -> ShopCreateResponse {
        struct Body: Encodable { let preset: String }
        return try await send("POST", "/v1/shop/shops", body: Body(preset: preset))
    }

    func createShop(name: String) async throws -> ShopCreateResponse {
        struct Body: Encodable { let name: String }
        return try await send("POST", "/v1/shop/shops", body: Body(name: name))
    }

    func overview(shopId: Int) async throws -> ShopOverview { try await get(shopPath(shopId)) }

    func capabilities(shopId: Int) async throws -> ShopCapabilitiesResponse {
        try await get(shopPath(shopId, "/facebook/capabilities"))
    }

    // MARK: Owner assistant

    func chat(shopId: Int, message: String) async throws -> ShopChatReply {
        struct Body: Encodable { let message: String }
        return try await send("POST", shopPath(shopId, "/assistant/chat"), body: Body(message: message))
    }

    func chatHistory(shopId: Int) async throws -> [ShopChatMessage] {
        (try await get(shopPath(shopId, "/assistant/history")) as ShopChatHistory).messages
    }

    // MARK: Inbox & comments

    func conversations(shopId: Int, status: String? = nil) async throws -> [ShopConversation] {
        let q = status.map { [("status", $0)] } ?? []
        return (try await get(shopPath(shopId, "/conversations"), query: q) as ShopConversationsResponse).conversations
    }

    func thread(shopId: Int, conversationId: Int) async throws -> ShopThread {
        try await get(shopPath(shopId, "/conversations/\(conversationId)"))
    }

    func setHumanTakeover(shopId: Int, conversationId: Int, takeover: Bool) async throws -> ShopConversation {
        struct Body: Encodable { let human_takeover: Bool }
        let env: ShopConversationEnvelope = try await send(
            "PATCH", shopPath(shopId, "/conversations/\(conversationId)"), body: Body(human_takeover: takeover))
        return env.conversation
    }

    func reply(shopId: Int, conversationId: Int, text: String) async throws -> ShopConversation {
        struct Body: Encodable { let text: String }
        let env: ShopConversationEnvelope = try await send(
            "POST", shopPath(shopId, "/conversations/\(conversationId)/reply"), body: Body(text: text))
        return env.conversation
    }

    func comments(shopId: Int) async throws -> [ShopComment] {
        (try await get(shopPath(shopId, "/comments")) as ShopCommentsResponse).comments
    }

    // MARK: Orders

    func orders(shopId: Int, status: String? = nil) async throws -> [ShopOrder] {
        let q = status.map { [("status", $0)] } ?? []
        return (try await get(shopPath(shopId, "/orders"), query: q) as ShopOrdersResponse).orders
    }

    func updateOrder(shopId: Int, orderId: Int, status: String) async throws -> ShopOrder {
        struct Body: Encodable { let status: String }
        let env: ShopOrderEnvelope = try await send("PATCH", shopPath(shopId, "/orders/\(orderId)"), body: Body(status: status))
        return env.order
    }

    // MARK: Pages & posts

    func pages(shopId: Int) async throws -> [ShopPageInfo] {
        struct R: Decodable { let pages: [ShopPageInfo] }
        return (try await get(shopPath(shopId, "/pages")) as R).pages
    }

    func connectPage(shopId: Int, pageId: String, accessToken: String) async throws -> ShopPageInfo {
        struct Body: Encodable { let page_id: String; let access_token: String }
        let env: ShopPageEnvelope = try await send("POST", shopPath(shopId, "/pages"),
                                                   body: Body(page_id: pageId, access_token: accessToken))
        return env.page
    }

    func posts(shopId: Int) async throws -> [ShopPost] {
        (try await get(shopPath(shopId, "/posts")) as ShopPostsResponse).posts
    }

    func createDraft(shopId: Int, message: String) async throws -> ShopPost {
        struct Body: Encodable { let message: String }
        let env: ShopPostEnvelope = try await send("POST", shopPath(shopId, "/posts"), body: Body(message: message))
        return env.post
    }

    func publish(shopId: Int, postId: Int) async throws -> ShopPost {
        let env: ShopPostEnvelope = try await sendEmpty("POST", shopPath(shopId, "/posts/\(postId)/publish"))
        return env.post
    }

    func schedule(shopId: Int, postId: Int, at date: Date) async throws -> ShopPost {
        struct Body: Encodable { let scheduled_at: String }
        let env: ShopPostEnvelope = try await send("POST", shopPath(shopId, "/posts/\(postId)/schedule"),
                                                   body: Body(scheduled_at: ShopDate.iso(date)))
        return env.post
    }

    // MARK: Ads (read-only summary + PAUSED drafts; no activation API exists)

    func connectAdAccount(shopId: Int, adAccountId: String, accessToken: String) async throws -> ShopAdAccountInfo {
        struct Body: Encodable { let ad_account_id: String; let access_token: String }
        let env: ShopAdAccountEnvelope = try await send("POST", shopPath(shopId, "/ads/account"),
                                                        body: Body(ad_account_id: adAccountId, access_token: accessToken))
        return env.adAccount
    }

    func adsSummary(shopId: Int, datePreset: String = "last_7d", level: String = "campaign") async throws -> ShopAdSummary {
        try await get(shopPath(shopId, "/ads/summary"), query: [("date_preset", datePreset), ("level", level)])
    }

    func adProposals(shopId: Int, goal: String = "") async throws -> [ShopAdProposal] {
        struct Body: Encodable { let goal: String }
        let r: ShopAdProposalsResponse = try await send("POST", shopPath(shopId, "/ads/proposals"), body: Body(goal: goal))
        return r.proposals
    }

    /// Creates PAUSED campaign + ad set + ad on the server. The proposal's status is always PAUSED.
    func createPausedAdDraft(shopId: Int, proposal: ShopAdProposal) async throws -> ShopAdDraft {
        let env: ShopAdDraftEnvelope = try await send("POST", shopPath(shopId, "/ads/drafts"), body: proposal)
        return env.draft
    }

    func adDrafts(shopId: Int) async throws -> [ShopAdDraft] {
        (try await get(shopPath(shopId, "/ads/drafts")) as ShopAdDraftsResponse).drafts
    }

    // MARK: Knowledge

    func knowledge(shopId: Int) async throws -> ShopKnowledge {
        let env: ShopKnowledgeEnvelope = try await get(shopPath(shopId, "/knowledge"))
        return ShopKnowledge(raw: env.knowledge)
    }

    func saveKnowledge(shopId: Int, _ knowledge: ShopKnowledge) async throws -> ShopKnowledge {
        let env: ShopKnowledgeEnvelope = try await send("PUT", shopPath(shopId, "/knowledge"),
                                                        body: ShopKnowledgeUpdate(knowledge: knowledge.raw))
        return ShopKnowledge(raw: env.knowledge)
    }

    // MARK: Add-ons

    func addons(shopId: Int) async throws -> [ShopAddon] {
        (try await get(shopPath(shopId, "/addons")) as ShopAddonsResponse).addons
    }

    func setAddon(shopId: Int, key: String, enabled: Bool, config: [String: String]?) async throws -> ShopAddon {
        struct Body: Encodable { let enabled: Bool; let config: [String: String]? }
        let env: ShopAddonEnvelope = try await send("PUT", shopPath(shopId, "/addons/\(key)"),
                                                    body: Body(enabled: enabled, config: config))
        return env.addon
    }

    func testAddon(shopId: Int, key: String) async throws {
        struct Ack: Decodable { let ok: Bool }
        let _: Ack = try await sendEmpty("POST", shopPath(shopId, "/addons/\(key)/test"))
    }

    // MARK: Billing

    func plans() async throws -> [ShopPlan] {
        (try await get("/v1/shop/plans", authenticated: false) as ShopPlansResponse).plans
    }

    func createInvoice(shopId: Int, plan: String) async throws -> ShopInvoice {
        struct Body: Encodable { let plan: String }
        let env: ShopInvoiceEnvelope = try await send("POST", shopPath(shopId, "/billing/invoices"), body: Body(plan: plan))
        return env.invoice
    }

    func invoice(shopId: Int, refCode: String) async throws -> ShopInvoiceStatus {
        try await get(shopPath(shopId, "/billing/invoices/\(refCode)"))
    }

    // MARK: Agent workspace (same routes as the seller web app)

    func session(shopId: Int) async throws -> ShopSessionInfo {
        try await get(shopPath(shopId, "/session"))
    }

    func agents(shopId: Int) async throws -> ShopAgentsResponse {
        try await get(shopPath(shopId, "/agents"))
    }

    func createAgent(shopId: Int, name: String, skillKey: String, purpose: String, instructions: String = "") async throws -> ShopCustomAgent {
        struct Body: Encodable {
            let name: String
            let skillKey: String
            let purpose: String
            let instructions: String
            enum CodingKeys: String, CodingKey {
                case name, purpose, instructions
                case skillKey = "skill_key"
            }
        }
        let env: ShopAgentEnvelope = try await send(
            "POST", shopPath(shopId, "/agents"),
            body: Body(name: name, skillKey: skillKey, purpose: purpose, instructions: instructions)
        )
        return env.agent
    }

    func patchAgent(shopId: Int, agentId: Int, enabled: Bool) async throws -> ShopCustomAgent {
        struct Body: Encodable { let enabled: Bool }
        let env: ShopAgentEnvelope = try await send("PATCH", shopPath(shopId, "/agents/\(agentId)"), body: Body(enabled: enabled))
        return env.agent
    }

    func tasks(shopId: Int) async throws -> [ShopTask] {
        (try await get(shopPath(shopId, "/tasks")) as ShopTasksResponse).tasks
    }

    func createTask(shopId: Int, title: String, detail: String, dueAt: String?, assigneeAgentId: Int?) async throws -> ShopTask {
        struct Body: Encodable {
            let title: String
            let detail: String
            let dueAt: String?
            let assigneeAgentId: Int?
            enum CodingKeys: String, CodingKey {
                case title, detail
                case dueAt = "due_at"
                case assigneeAgentId = "assignee_agent_id"
            }
        }
        let env: ShopTaskEnvelope = try await send(
            "POST", shopPath(shopId, "/tasks"),
            body: Body(title: title, detail: detail, dueAt: dueAt, assigneeAgentId: assigneeAgentId)
        )
        return env.task
    }

    func patchTask(shopId: Int, taskId: Int, status: String) async throws -> ShopTask {
        struct Body: Encodable { let status: String }
        let env: ShopTaskEnvelope = try await send("PATCH", shopPath(shopId, "/tasks/\(taskId)"), body: Body(status: status))
        return env.task
    }

    func runTaskAgent(shopId: Int, taskId: Int) async throws -> ShopRunAgentResponse {
        try await sendEmpty("POST", shopPath(shopId, "/tasks/\(taskId)/run-agent"))
    }

    func activity(shopId: Int) async throws -> [ShopActivityItem] {
        (try await get(shopPath(shopId, "/activity")) as ShopActivityResponse).items
    }

    func approvals(shopId: Int) async throws -> [ShopApproval] {
        (try await get(shopPath(shopId, "/approvals")) as ShopApprovalsResponse).approvals
    }

    func workforce(shopId: Int) async throws -> ShopWorkforce {
        try await get(shopPath(shopId, "/workforce"))
    }

    func skills(shopId: Int) async throws -> [ShopSkillRef] {
        (try await get(shopPath(shopId, "/skills")) as ShopSkillsResponse).skills
    }

    func shopJSON(shopId: Int, path: String) async throws -> JSONValue {
        try await get(shopPath(shopId, path))
    }

    /// Org-level routes used by Công ty AI and Agent phụ, same Bearer key as the shop.
    func cloudJSON(_ path: String) async throws -> JSONValue {
        try await get(path)
    }

    func sendCloudJSON(_ method: String, _ path: String, body: JSONValue) async throws -> JSONValue {
        try await send(method, path, body: body)
    }

    func sendShopJSON(shopId: Int, method: String, path: String, body: JSONValue) async throws -> JSONValue {
        try await send(method, shopPath(shopId, path), body: body)
    }

    func loginWithPassword(email: String, password: String) async throws -> String {
        struct Body: Encodable { let email: String; let password: String }
        struct Reply: Decodable { let apiKey: String }
        let reply: Reply = try await send("POST", "/v1/auth/login", body: Body(email: email, password: password), authenticated: false)
        return reply.apiKey
    }

    func loginMember(email: String, password: String) async throws -> String {
        struct Body: Encodable { let email: String; let password: String }
        struct Reply: Decodable { let apiKey: String }
        let reply: Reply = try await send("POST", "/v1/shop/member-login", body: Body(email: email, password: password), authenticated: false)
        return reply.apiKey
    }
}
