//
//  ShopKnowledge.swift
//  ShopCore
//
//  The shop knowledge base is a backend-owned document (products, policies, FAQ, handoff rules, ...).
//  The app edits a handful of fields but must send the WHOLE document back, so it keeps the raw JSON
//  and only touches the keys the owner changed.
//

import Foundation

struct ShopProductEntry: Equatable {
    var raw: [String: JSONValue]

    init(raw: [String: JSONValue] = [:]) { self.raw = raw }

    var name: String {
        get { raw["name"]?.stringValue ?? "" }
        set { raw["name"] = .string(newValue) }
    }
    var note: String {
        get { raw["note"]?.stringValue ?? "" }
        set { raw["note"] = .string(newValue) }
    }
    var price: Int? {
        get { raw["price"]?.intValue }
        set { raw["price"] = newValue.map { JSONValue.int($0) } ?? .null }
    }
    var oldPrice: Int? {
        get { raw["old_price"]?.intValue }
        set { raw["old_price"] = newValue.map { JSONValue.int($0) } ?? .null }
    }
}

struct ShopFAQEntry: Equatable {
    var question: String
    var answer: String
}

struct ShopKnowledge: Equatable {
    var raw: [String: JSONValue]

    init(raw: [String: JSONValue] = [:]) { self.raw = raw }

    /// Policy fields that MUST be filled for the bot to answer; empty => the bot hands the question to a human.
    static let policyFields: [(key: String, label: String, hint: String)] = [
        ("opening_hours", "Giờ mở cửa", "Ví dụ: 8h–21h hằng ngày"),
        ("shipping_policy", "Vận chuyển / COD", "Phí ship, thời gian giao, có COD không"),
        ("payment_policy", "Thanh toán", "Chuyển khoản, COD, số tài khoản…"),
        ("return_policy", "Đổi trả / bảo hành", ""),
        ("buyback_policy", "Thu mua lại", ""),
        ("consignment_policy", "Ký gửi", ""),
    ]

    func string(_ key: String) -> String { raw[key]?.stringValue ?? "" }

    mutating func setString(_ key: String, _ value: String) { raw[key] = .string(value) }

    var shopName: String { string("shop_name") }

    var isService: Bool { string("business_type") == "service" }

    var products: [ShopProductEntry] {
        get { (raw["products"]?.arrayValue ?? []).compactMap { $0.objectValue }.map { ShopProductEntry(raw: $0) } }
        set { raw["products"] = .array(newValue.map { .object($0.raw) }) }
    }

    var promos: [String] {
        get { (raw["promos"]?.arrayValue ?? []).compactMap { $0.stringValue } }
        set { raw["promos"] = .array(newValue.map { .string($0) }) }
    }

    var faq: [ShopFAQEntry] {
        get {
            (raw["faq"]?.arrayValue ?? []).compactMap { v in
                guard let o = v.objectValue else { return nil }
                return ShopFAQEntry(question: o["q"]?.stringValue ?? "", answer: o["a"]?.stringValue ?? "")
            }
        }
        set {
            raw["faq"] = .array(newValue.map { .object(["q": .string($0.question), "a": .string($0.answer)]) })
        }
    }

    /// Keys of policy fields that are still empty.
    var missingPolicyKeys: [String] {
        Self.policyFields.map { $0.key }.filter { string($0).trimmingCharacters(in: .whitespacesAndNewlines).isEmpty }
    }
}

struct ShopKnowledgeEnvelope: Codable {
    let knowledge: [String: JSONValue]
}

struct ShopKnowledgeUpdate: Encodable {
    let knowledge: [String: JSONValue]
}
