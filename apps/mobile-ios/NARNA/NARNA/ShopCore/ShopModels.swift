//
//  ShopModels.swift
//  ShopCore
//
//  Codable mirrors of the /v1/shop JSON API. Keys are spelled out explicitly (snake_case on the wire).
//  Every shape here is pinned by backend contract fixtures (see ShopCoreTests/Fixtures).
//

import Foundation

// MARK: - Shops

struct ShopSummary: Codable, Equatable, Identifiable {
    let id: Int
    let name: String
    let preset: String
    let plan: String
    let effectivePlan: String
    let planName: String
    let planExpiresAt: String?
    let language: String?
    let currency: String?
    let timezone: String?

    enum CodingKeys: String, CodingKey {
        case id, name, preset, plan, language, currency, timezone
        case effectivePlan = "effective_plan"
        case planName = "plan_name"
        case planExpiresAt = "plan_expires_at"
    }
}

struct ShopListResponse: Codable { let shops: [ShopSummary] }
struct ShopCreateResponse: Codable { let shop: ShopSummary; let created: Bool }

struct ShopPreset: Codable, Equatable, Identifiable {
    let key: String
    let title: String
    let subtitle: String
    let pageId: String
    let pageUrl: String
    let primary: Bool
    var id: String { key }

    enum CodingKeys: String, CodingKey {
        case key, title, subtitle, primary
        case pageId = "page_id"
        case pageUrl = "page_url"
    }
}

struct ShopPresetsResponse: Codable { let presets: [ShopPreset] }

struct ShopQuotaWindow: Codable, Equatable {
    let percent: Double
    let resetAt: String
    let exhausted: Bool
    let key: String?

    enum CodingKeys: String, CodingKey {
        case percent, exhausted, key
        case resetAt = "reset_at"
    }
}

struct ShopQuota: Codable, Equatable {
    let period: String
    let used: Int
    let limit: Int
    let remaining: Int
    let percent: Double
    let exhausted: Bool
    let session: ShopQuotaWindow?
    let week: ShopQuotaWindow?
}

struct ShopPlanFeatures: Codable, Equatable {
    let ads: Bool
    let addons: Bool
}

struct ShopPlanSpec: Codable, Equatable {
    let key: String
    let name: String
    let priceUsdMonth: Double
    let priceUsdYear: Double
    let maxPages: Int
    let features: ShopPlanFeatures

    enum CodingKeys: String, CodingKey {
        case key, name, features
        case priceUsdMonth = "price_usd_month"
        case priceUsdYear = "price_usd_year"
        case maxPages = "max_pages"
    }
}

struct ShopPageInfo: Codable, Equatable, Identifiable {
    let id: Int
    let pageId: String
    let name: String
    let status: String
    let tokenLast4: String
    let lastError: String?

    var isConnected: Bool { status == "connected" }
    var needsReauth: Bool { status == "needs_reauth" }

    enum CodingKeys: String, CodingKey {
        case id, name, status
        case pageId = "page_id"
        case tokenLast4 = "token_last4"
        case lastError = "last_error"
    }
}

struct ShopAdAccountInfo: Codable, Equatable {
    let adAccountId: String
    let name: String
    let currency: String
    let status: String

    enum CodingKeys: String, CodingKey {
        case name, currency, status
        case adAccountId = "ad_account_id"
    }
}

struct ShopOverview: Codable, Equatable {
    let shop: ShopSummary
    let plan: ShopPlanSpec
    let quota: ShopQuota
    let todayOrders: Int
    let newOrders: Int
    let needsHuman: Int
    let pages: [ShopPageInfo]
    let adAccount: ShopAdAccountInfo?
    let mode: String

    var connectedPage: ShopPageInfo? { pages.first { $0.isConnected } }

    enum CodingKeys: String, CodingKey {
        case shop, plan, quota, pages, mode
        case todayOrders = "today_orders"
        case newOrders = "new_orders"
        case needsHuman = "needs_human"
        case adAccount = "ad_account"
    }
}

struct ShopCapability: Codable, Equatable, Identifiable {
    let key: String
    let title: String
    let description: String
    let status: String
    let mode: String?
    let planAllowed: Bool
    let connected: Bool
    let enabled: Bool
    var id: String { key }
    var isPlanned: Bool { status == "planned" }

    enum CodingKeys: String, CodingKey {
        case key, title, description, status, mode, connected, enabled
        case planAllowed = "plan_allowed"
    }
}

struct ShopCapabilitiesResponse: Codable {
    let mode: String
    let services: [ShopCapability]
}

// MARK: - Owner assistant

struct ShopChatReply: Codable, Equatable {
    let reply: String
    let action: String
}

struct ShopChatMessage: Codable, Equatable, Identifiable {
    var id = UUID()
    let role: String
    let text: String
    let createdAt: String?

    var isOwner: Bool { role == "owner" }

    init(role: String, text: String, createdAt: String? = nil) {
        self.role = role
        self.text = text
        self.createdAt = createdAt
    }

    static func == (a: ShopChatMessage, b: ShopChatMessage) -> Bool {
        a.role == b.role && a.text == b.text && a.createdAt == b.createdAt
    }

    enum CodingKeys: String, CodingKey {
        case role, text
        case createdAt = "created_at"
    }
}

struct ShopChatHistory: Codable { let messages: [ShopChatMessage] }

// MARK: - Inbox & comments

struct ShopConversation: Codable, Equatable, Identifiable {
    let id: Int
    let psid: String
    let customerName: String
    let channel: String
    let status: String
    let botPaused: Bool
    let handoffReason: String
    let lastMessageAt: String?
    let lastText: String?

    var needsHuman: Bool { status == "needs_human" }
    var displayName: String {
        customerName.isEmpty ? "Khách …" + String(psid.suffix(4)) : customerName
    }

    enum CodingKeys: String, CodingKey {
        case id, psid, channel, status
        case customerName = "customer_name"
        case botPaused = "bot_paused"
        case handoffReason = "handoff_reason"
        case lastMessageAt = "last_message_at"
        case lastText = "last_text"
    }
}

struct ShopConversationsResponse: Codable { let conversations: [ShopConversation] }

struct ShopThreadMessage: Codable, Equatable, Identifiable {
    let id: Int
    let role: String
    let text: String
    let createdAt: String?

    enum CodingKeys: String, CodingKey {
        case id, role, text
        case createdAt = "created_at"
    }
}

struct ShopThread: Codable, Equatable {
    let conversation: ShopConversation
    let messages: [ShopThreadMessage]
}

struct ShopConversationEnvelope: Codable { let conversation: ShopConversation }

struct ShopComment: Codable, Equatable, Identifiable {
    let id: Int
    let commentId: String
    let postId: String
    let fromName: String
    let message: String
    let status: String
    let replyText: String
    let dmText: String
    let dmSent: Bool
    let note: String
    let createdAt: String?

    enum CodingKeys: String, CodingKey {
        case id, message, status, note
        case commentId = "comment_id"
        case postId = "post_id"
        case fromName = "from_name"
        case replyText = "reply_text"
        case dmText = "dm_text"
        case dmSent = "dm_sent"
        case createdAt = "created_at"
    }
}

struct ShopCommentsResponse: Codable { let comments: [ShopComment] }

// MARK: - Orders

struct ShopOrderItem: Codable, Equatable {
    let name: String
    let qty: Int
    let unitPrice: Int?

    enum CodingKeys: String, CodingKey {
        case name, qty
        case unitPrice = "unit_price"
    }
}

struct ShopOrder: Codable, Equatable, Identifiable {
    let id: Int
    let customerName: String
    let phone: String
    let address: String
    let items: [ShopOrderItem]
    let totalAmount: Int
    let notes: String
    let status: String
    let source: String
    let createdAt: String?

    var isTest: Bool { source == "playground" }

    enum CodingKeys: String, CodingKey {
        case id, phone, address, items, notes, status, source
        case customerName = "customer_name"
        case totalAmount = "total_amount"
        case createdAt = "created_at"
    }
}

struct ShopOrdersResponse: Codable { let orders: [ShopOrder] }
struct ShopOrderEnvelope: Codable { let order: ShopOrder }

// MARK: - Posts

struct ShopPost: Codable, Equatable, Identifiable {
    let id: Int
    let message: String
    let status: String
    let fbPostId: String
    let scheduledAt: String?
    let publishedAt: String?
    let error: String
    let createdAt: String?

    enum CodingKeys: String, CodingKey {
        case id, message, status, error
        case fbPostId = "fb_post_id"
        case scheduledAt = "scheduled_at"
        case publishedAt = "published_at"
        case createdAt = "created_at"
    }
}

struct ShopPostsResponse: Codable { let posts: [ShopPost] }
struct ShopPostEnvelope: Codable { let post: ShopPost }
struct ShopPageEnvelope: Codable { let page: ShopPageInfo }

// MARK: - Ads (read-only summary + PAUSED drafts)

struct ShopAdRow: Codable, Equatable {
    let name: String
    let spend: Double
    let impressions: Int
    let clicks: Int
    let messages: Int
    let costPerMessage: Int?

    enum CodingKeys: String, CodingKey {
        case name, spend, impressions, clicks, messages
        case costPerMessage = "cost_per_message"
    }
}

struct ShopAdTotals: Codable, Equatable {
    let spend: Double
    let impressions: Int
    let clicks: Int
    let messages: Int
    let orders: Int
    let costPerMessage: Int?
    let costPerOrder: Int?

    enum CodingKeys: String, CodingKey {
        case spend, impressions, clicks, messages, orders
        case costPerMessage = "cost_per_message"
        case costPerOrder = "cost_per_order"
    }
}

struct ShopAdSummary: Codable, Equatable {
    let level: String
    let datePreset: String
    let currency: String
    let rows: [ShopAdRow]
    let totals: ShopAdTotals
    let summaryVi: String

    enum CodingKeys: String, CodingKey {
        case level, currency, rows, totals
        case datePreset = "date_preset"
        case summaryVi = "summary_vi"
    }
}

struct ShopAdCopy: Codable, Equatable {
    let headline: String
    let primaryText: String
    let description: String
    let link: String

    enum CodingKeys: String, CodingKey {
        case headline, description, link
        case primaryText = "primary_text"
    }
}

/// A proposal is sent back verbatim when the owner asks for a draft, so every field round-trips.
struct ShopAdProposal: Codable, Equatable, Identifiable {
    let name: String
    let objective: String
    let dailyBudget: Int
    let targeting: JSONValue
    let copy: ShopAdCopy
    let status: String
    var id: String { name + objective }

    enum CodingKeys: String, CodingKey {
        case name, objective, targeting, copy, status
        case dailyBudget = "daily_budget"
    }
}

struct ShopAdProposalsResponse: Codable { let proposals: [ShopAdProposal] }

struct ShopAdDraft: Codable, Equatable, Identifiable {
    let id: Int
    let name: String
    let objective: String
    let dailyBudget: Int
    let status: String
    let fbCampaignId: String
    let fbAdsetId: String
    let fbAdId: String
    let createdAt: String?

    enum CodingKeys: String, CodingKey {
        case id, name, objective, status
        case dailyBudget = "daily_budget"
        case fbCampaignId = "fb_campaign_id"
        case fbAdsetId = "fb_adset_id"
        case fbAdId = "fb_ad_id"
        case createdAt = "created_at"
    }
}

struct ShopAdDraftsResponse: Codable { let drafts: [ShopAdDraft] }
struct ShopAdDraftEnvelope: Codable { let draft: ShopAdDraft }
struct ShopAdAccountEnvelope: Codable {
    let adAccount: ShopAdAccountInfo

    enum CodingKeys: String, CodingKey { case adAccount = "ad_account" }
}

// MARK: - Add-ons

struct ShopAddonField: Codable, Equatable {
    let name: String
    let label: String
    let secret: Bool
}

struct ShopAddon: Codable, Equatable, Identifiable {
    let key: String
    let title: String
    let description: String
    let implemented: Bool
    let enabled: Bool
    let configured: Bool
    let planAllowed: Bool
    let config: [String: String]
    let configFields: [ShopAddonField]
    var id: String { key }

    enum CodingKeys: String, CodingKey {
        case key, title, description, implemented, enabled, configured, config
        case planAllowed = "plan_allowed"
        case configFields = "config_fields"
    }
}

struct ShopAddonsResponse: Codable { let addons: [ShopAddon] }
struct ShopAddonEnvelope: Codable { let addon: ShopAddon }

// MARK: - Billing

struct ShopPlan: Codable, Equatable, Identifiable {
    let key: String
    let name: String
    let priceUsdMonth: Double
    let priceUsdYear: Double
    let priceVndMonth: Int?
    let maxPages: Int
    let perks: [String]
    var id: String { key }

    enum CodingKeys: String, CodingKey {
        case key, name, perks
        case priceUsdMonth = "price_usd_month"
        case priceUsdYear = "price_usd_year"
        case priceVndMonth = "price_vnd_month"
        case maxPages = "max_pages"
    }
}

struct ShopPlansResponse: Codable { let plans: [ShopPlan] }

struct ShopInvoice: Codable, Equatable {
    let refCode: String
    let plan: String
    let planName: String
    let amount: Int
    let status: String
    let qrUrl: String
    let transferContent: String
    let bankId: String
    let accountNo: String
    let accountName: String
    let expiresAt: String?
    let paidAt: String?

    var isPaid: Bool { status == "paid" }
    var isPending: Bool { status == "pending" }

    enum CodingKeys: String, CodingKey {
        case plan, amount, status
        case refCode = "ref_code"
        case planName = "plan_name"
        case qrUrl = "qr_url"
        case transferContent = "transfer_content"
        case bankId = "bank_id"
        case accountNo = "account_no"
        case accountName = "account_name"
        case expiresAt = "expires_at"
        case paidAt = "paid_at"
    }
}

struct ShopInvoiceEnvelope: Codable { let invoice: ShopInvoice }
struct ShopInvoiceStatus: Codable { let invoice: ShopInvoice; let shop: ShopSummary }

// MARK: - Auth (existing cloud endpoint)

struct ShopSignupResponse: Codable, Equatable {
    let apiKey: String
    let email: String
    let name: String
    let plan: String
}
