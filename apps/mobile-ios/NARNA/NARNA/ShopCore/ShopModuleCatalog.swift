//
//  ShopModuleCatalog.swift
//  ShopCore
//
//  Seller-web pages that the iOS shop can open from the same /v1/shop routes.
//

import Foundation

struct ShopModulePage: Equatable, Identifiable {
    let id: String
    let label: String
    let section: String
    let staffVisible: Bool
}

enum ShopModuleCatalog {
    static let pages: [ShopModulePage] = [
        .init(id: "company", label: "Thuê công ty", section: "Công ty AI", staffVisible: false),
        .init(id: "company_mine", label: "Công ty của tôi", section: "Công ty AI", staffVisible: false),
        .init(id: "company_command", label: "Trung tâm điều hành", section: "Công ty AI", staffVisible: false),
        .init(id: "company_ceo", label: "AI CEO", section: "Công ty AI", staffVisible: false),
        .init(id: "helpers", label: "Agent chuyên môn", section: "Agent phụ", staffVisible: false),
        .init(id: "skills", label: "Kỹ năng", section: "Không gian AI", staffVisible: false),
        .init(id: "automations", label: "Luồng việc", section: "Không gian AI", staffVisible: false),
        .init(id: "runs", label: "Nhật ký", section: "Không gian AI", staffVisible: false),
        .init(id: "approvals", label: "Duyệt", section: "Không gian AI", staffVisible: false),
        .init(id: "notifications", label: "Thông báo", section: "Không gian AI", staffVisible: true),
        .init(id: "ops", label: "Việc cần làm", section: "Vận hành", staffVisible: true),
        .init(id: "projects", label: "Dự án", section: "Vận hành", staffVisible: true),
        .init(id: "documents", label: "Tài liệu", section: "Vận hành", staffVisible: false),
        .init(id: "team", label: "Đội ngũ", section: "Vận hành", staffVisible: true),
        .init(id: "accounts", label: "Tài khoản", section: "Mạng xã hội", staffVisible: false),
        .init(id: "social", label: "Nội dung", section: "Mạng xã hội", staffVisible: false),
        .init(id: "calendar", label: "Lịch đăng", section: "Mạng xã hội", staffVisible: false),
        .init(id: "inbox", label: "Hộp thư", section: "Mạng xã hội", staffVisible: true),
        .init(id: "comments", label: "Bình luận", section: "Mạng xã hội", staffVisible: true),
        .init(id: "social_stats", label: "Hiệu quả", section: "Mạng xã hội", staffVisible: false),
        .init(id: "stores", label: "Cửa hàng", section: "Thương mại", staffVisible: true),
        .init(id: "products", label: "Sản phẩm", section: "Thương mại", staffVisible: true),
        .init(id: "inventory", label: "Tồn kho", section: "Thương mại", staffVisible: true),
        .init(id: "customers", label: "Khách hàng", section: "Thương mại", staffVisible: true),
        .init(id: "shipping", label: "Vận chuyển", section: "Thương mại", staffVisible: false),
        .init(id: "fulfillment", label: "Giao hàng", section: "Thương mại", staffVisible: true),
        .init(id: "business", label: "Hiệu suất", section: "Phân tích", staffVisible: false),
        .init(id: "sales", label: "Bán hàng", section: "Phân tích", staffVisible: false),
        .init(id: "marketing", label: "Marketing", section: "Phân tích", staffVisible: false),
        .init(id: "finance", label: "Tài chính", section: "Phân tích", staffVisible: false),
        .init(id: "memory", label: "Quyết định", section: "Phân tích", staffVisible: false),
        .init(id: "faq", label: "FAQ", section: "Kiến thức", staffVisible: true),
        .init(id: "policies", label: "Chính sách", section: "Kiến thức", staffVisible: true),
        .init(id: "health", label: "Sức khỏe kết nối", section: "Tích hợp", staffVisible: false),
        .init(id: "channels", label: "Kênh", section: "Tích hợp", staffVisible: false),
        .init(id: "workspace", label: "Workspace", section: "Cài đặt", staffVisible: false),
        .init(id: "members", label: "Thành viên", section: "Cài đặt", staffVisible: true),
        .init(id: "security", label: "Bảo mật", section: "Cài đặt", staffVisible: false),
    ]

    static func visible(role: String) -> [ShopModulePage] {
        if role == "staff" {
            let allowed = Set(["inbox", "comments", "inventory", "customers", "fulfillment"])
            return pages.filter { allowed.contains($0.id) }
        }
        if role == "manager" {
            return pages.filter { $0.id != "security" }
        }
        return pages
    }

    /// The five app tabs, the same as the web workspace menu: Chat, Việc, Đội AI, Bán hàng, Cài đặt.
    /// Every module page belongs to exactly one tab (Chat has none: it is the assistant chat).
    enum Tab: String, CaseIterable {
        case chat, work, team, sales, settings
    }

    static let tabOfPage: [String: Tab] = [
        "approvals": .work, "ops": .work, "automations": .work, "projects": .work, "runs": .work,
        "company": .team, "company_mine": .team, "company_command": .team, "company_ceo": .team,
        "helpers": .team, "skills": .team,
        "accounts": .sales, "social": .sales, "calendar": .sales, "inbox": .sales, "comments": .sales,
        "social_stats": .sales, "stores": .sales, "products": .sales, "inventory": .sales,
        "customers": .sales, "shipping": .sales, "fulfillment": .sales, "business": .sales,
        "sales": .sales, "marketing": .sales, "finance": .sales,
        "faq": .settings, "policies": .settings, "memory": .settings, "documents": .settings,
        "notifications": .settings, "health": .settings, "channels": .settings, "workspace": .settings,
        "members": .settings, "team": .settings, "security": .settings,
    ]

    static func tab(of pageId: String) -> Tab { tabOfPage[pageId] ?? .settings }

    static func page(_ id: String, role: String) -> ShopModulePage? {
        visible(role: role).first { $0.id == id }
    }

    /// Module pages of one tab, grouped by their section, for a role.
    static func sections(role: String, tab: Tab) -> [(String, [ShopModulePage])] {
        sections(role: role).compactMap { section, pages in
            let mine = pages.filter { self.tab(of: $0.id) == tab }
            return mine.isEmpty ? nil : (section, mine)
        }
    }

    static func sections(role: String) -> [(String, [ShopModulePage])] {
        let visible = visible(role: role)
        var order: [String] = []
        var grouped: [String: [ShopModulePage]] = [:]
        for page in visible {
            if grouped[page.section] == nil { order.append(page.section) }
            grouped[page.section, default: []].append(page)
        }
        return order.map { ($0, grouped[$0] ?? []) }
    }
}

struct ShopModuleRow: Equatable, Identifiable {
    let id: String
    let title: String
    let detail: String
    let badge: String
}

struct ShopModuleSection: Equatable, Identifiable {
    let id: String
    let title: String
    let rows: [ShopModuleRow]
}

enum ShopModuleRender {
    static func text(_ value: JSONValue?) -> String {
        guard let value else { return "" }
        switch value {
        case .null: return ""
        case .bool(let flag): return flag ? "Có" : "Không"
        case .int(let number): return String(number)
        case .double(let number): return String(number)
        case .string(let text): return text
        case .array(let items): return "\(items.count) mục"
        case .object: return ""
        }
    }

    static func row(from value: JSONValue, fallback: String) -> ShopModuleRow {
        let object = value.objectValue ?? [:]
        let title = first(object, ["title", "name", "display_name", "from_name", "customer_name", "product_name", "label", "key", "skill_key", "page_name", "provider", "templateId"])
        let detail = first(detailKeys: ["detail", "summary", "body", "message", "note", "trigger", "reply", "input_text", "phone", "address", "reason", "kind", "email", "tracking_code"], in: object)
        var badge = first(object, ["status", "role", "shipment_status", "category"])
        if badge.isEmpty, case .bool(let deployable) = object["deployable"] {
            badge = deployable ? "deployable" : "preview"
        }
        if badge.isEmpty, case .bool(let enabled) = object["enabled"] {
            badge = enabled ? "Đang bật" : "Tắt"
        }
        badge = healthLabel(badge)
        let id = first(object, ["id", "companyId", "templateId", "skillId", "order_id", "key", "customer_id"])
        return ShopModuleRow(
            id: id.isEmpty ? fallback : id,
            title: title.isEmpty ? fallback : title,
            detail: detail,
            badge: badge
        )
    }

    static func healthLabel(_ status: String) -> String {
        switch status {
        case "connected", "enabled": return "Đã kết nối"
        case "attention": return "Cần kiểm tra"
        case "not_connected", "disabled": return "Chưa kết nối"
        default: return status
        }
    }

    static func sections(page: String, payload: JSONValue) -> [ShopModuleSection] {
        let object = payload.objectValue ?? [:]
        switch page {
        case "business", "sales":
            return [kpiSection(object["kpis"], title: page == "sales" ? "Bán hàng" : "Hiệu suất")]
        case "finance":
            return [
                ShopModuleSection(id: "money", title: "Tài chính", rows: [
                    .init(id: "revenue", title: "Doanh thu", detail: text(object["revenue"]), badge: ""),
                    .init(id: "orders", title: "Đơn", detail: text(object["orders"]), badge: ""),
                    .init(id: "outstanding", title: "Còn phải thu", detail: text(object["receivables"]?["total_outstanding"]), badge: ""),
                    .init(id: "received", title: "Đã thu", detail: text(object["payments"]?["total_received_amount"]), badge: ""),
                ]),
            ]
        case "marketing", "social_stats":
            return [
                countSection(object["posts"], title: "Bài đăng", id: "posts"),
                countSection(object["comments"], title: "Bình luận", id: "comments"),
                countSection(object["inbox"], title: "Hộp thư", id: "inbox"),
            ]
        case "faq":
            let items = object["knowledge"]?["faq"]?.arrayValue ?? []
            return [ShopModuleSection(id: "faq", title: "FAQ", rows: items.enumerated().map { index, item in
                let q = item["q"]?.stringValue ?? item["question"]?.stringValue ?? "Câu hỏi"
                let a = item["a"]?.stringValue ?? item["answer"]?.stringValue ?? ""
                return ShopModuleRow(id: "faq-\(index)", title: q, detail: a, badge: "")
            })]
        case "policies":
            let knowledge = object["knowledge"]?.objectValue ?? [:]
            let keys = ["opening_hours", "shipping_policy", "payment_policy", "return_policy", "buyback_policy", "consignment_policy"]
            return [ShopModuleSection(id: "policies", title: "Chính sách", rows: keys.map { key in
                ShopModuleRow(id: key, title: key, detail: text(knowledge[key]).isEmpty ? "Chưa điền" : text(knowledge[key]), badge: "")
            })]
        case "products":
            let items = object["knowledge"]?["products"]?.arrayValue ?? []
            var sections = [listSection(items, title: "Sản phẩm", id: "products")]
            if let skus = object["skus"]?.objectValue {
                let rows = skus.keys.sorted().map { name in
                    ShopModuleRow(id: "sku-\(name)", title: name, detail: text(skus[name]), badge: "SKU")
                }
                sections.append(ShopModuleSection(id: "skus", title: "SKU", rows: rows))
            }
            return sections
        case "stores":
            return [listSection(object["shops"]?.arrayValue ?? [], title: "Cửa hàng", id: "shops")]
        case "health", "channels":
            return [
                listSection(object["channels"]?.arrayValue ?? [], title: "Kênh", id: "channels"),
                listSection(object["marketplaces"]?.arrayValue ?? [], title: "Sàn", id: "markets"),
                listSection(object["tiktok"]?.arrayValue ?? [], title: "TikTok", id: "tiktok"),
                listSection(object["shipping"]?.arrayValue ?? [], title: "Vận chuyển", id: "shipping"),
                listSection(object["addons"]?.arrayValue ?? [], title: "Tiện ích", id: "addons"),
            ]
        case "memory":
            return [
                listSection(object["documents"]?.arrayValue ?? [], title: "Tài liệu", id: "documents"),
                listSection(object["decisions"]?.arrayValue ?? [], title: "Quyết định", id: "decisions"),
            ]
        case "runs":
            return [
                listSection(object["runs"]?.arrayValue ?? [], title: "Lần chạy", id: "runs"),
                listSection(object["items"]?.arrayValue ?? [], title: "Hoạt động", id: "activity"),
            ]
        case "shipping":
            return [
                listSection(object["connections"]?.arrayValue ?? [], title: "Kết nối", id: "connections"),
                listSection(object["shipments"]?.arrayValue ?? [], title: "Vận đơn", id: "shipments"),
            ]
        case "security":
            return [ShopModuleSection(id: "security", title: "Bảo mật", rows: [
                .init(id: "role", title: "Vai trò", detail: text(object["role"]), badge: ""),
                .init(id: "email", title: "Email", detail: text(object["email"]), badge: ""),
                .init(id: "approval", title: "Duyệt bài trước khi đăng", detail: text(object["require_post_approval"]), badge: ""),
            ])]
        case "workspace":
            let shop = object["shop"] ?? payload
            return [ShopModuleSection(id: "workspace", title: "Workspace", rows: [
                .init(id: "name", title: "Tên shop", detail: text(shop["name"]), badge: ""),
                .init(id: "plan", title: "Gói", detail: text(shop["plan_name"]), badge: text(shop["plan"])),
                .init(id: "orders", title: "Đơn hôm nay", detail: text(object["today_orders"]), badge: ""),
            ])]
        default:
            let listKeys = ["templates", "companies", "departments", "skills", "automations", "runs", "approvals", "notifications", "reminders", "tasks", "projects", "documents", "members", "pages", "posts", "conversations", "comments", "customers", "products", "moves", "connections", "shipments", "items", "decisions"]
            var sections: [ShopModuleSection] = []
            for key in listKeys {
                if let items = object[key]?.arrayValue {
                    sections.append(listSection(items, title: key, id: key))
                }
            }
            if sections.isEmpty {
                sections.append(ShopModuleSection(id: "empty", title: "Dữ liệu", rows: []))
            }
            return sections
        }
    }

    private static func listSection(_ items: [JSONValue], title: String, id: String) -> ShopModuleSection {
        ShopModuleSection(id: id, title: title, rows: items.enumerated().map { index, item in
            row(from: item, fallback: "\(title) \(index + 1)")
        })
    }

    private static func kpiSection(_ value: JSONValue?, title: String) -> ShopModuleSection {
        let object = value?.objectValue ?? [:]
        let labels = [
            ("revenue", "Doanh thu"),
            ("orders", "Đơn"),
            ("avg_order_value", "Giá trị đơn trung bình"),
            ("conversations", "Hội thoại"),
            ("converted", "Đã chuyển đổi"),
            ("conversion_rate", "Tỷ lệ chuyển đổi"),
            ("new_customers", "Khách mới"),
        ]
        return ShopModuleSection(id: "kpis", title: title, rows: labels.map { key, label in
            ShopModuleRow(id: key, title: label, detail: text(object[key]), badge: "")
        })
    }

    private static func countSection(_ value: JSONValue?, title: String, id: String) -> ShopModuleSection {
        let object = value?.objectValue ?? [:]
        let rows = object.keys.sorted().map { key in
            ShopModuleRow(id: "\(id)-\(key)", title: key, detail: text(object[key]), badge: "")
        }
        return ShopModuleSection(id: id, title: title, rows: rows)
    }

    private static func first(_ object: [String: JSONValue], _ keys: [String]) -> String {
        for key in keys {
            let value = text(object[key])
            if !value.isEmpty { return value }
        }
        return ""
    }

    private static func first(detailKeys keys: [String], in object: [String: JSONValue]) -> String {
        first(object, keys)
    }
}
