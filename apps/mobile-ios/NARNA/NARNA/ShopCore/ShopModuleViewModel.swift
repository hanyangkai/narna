//
//  ShopModuleViewModel.swift
//  ShopCore
//

import Foundation
#if canImport(Combine)
import Combine
#endif

@MainActor
final class ShopModuleViewModel: ShopViewModel {
    let page: ShopModulePage
    @Published var sections: [ShopModuleSection] = []
    @Published var role = "owner"
    @Published var draft = ""
    @Published var emailDraft = ""
    @Published var note: String?
    @Published var requireApproval = false
    @Published var skillEnabled: [String: Bool] = [:]

    var canManage: Bool { role != "staff" }
    var canCreate: Bool {
        canManage && ["projects", "documents", "members", "automations", "social", "company_ceo", "helpers"].contains(page.id)
    }

    init(client: ShopAPIClient, shopId: Int, page: ShopModulePage) {
        self.page = page
        super.init(client: client, shopId: shopId)
    }

    func load() async {
        isLoading = true
        errorMessage = nil
        defer { isLoading = false }
        do {
            let session = try await client.session(shopId: shopId)
            role = session.role
            requireApproval = session.requirePostApproval
            let payload = try await loadPayload()
            sections = ShopModuleRender.sections(page: page.id, payload: payload)
            if page.id == "skills" {
                skillEnabled = [:]
                for item in payload["skills"]?.arrayValue ?? [] {
                    if let key = item["key"]?.stringValue {
                        skillEnabled[key] = item["enabled"] != .bool(false)
                    }
                }
            }
        } catch {
            fail(error)
        }
    }

    func decide(approvalId: String, approved: Bool) async {
        guard canManage else { return }
        do {
            _ = try await client.sendShopJSON(
                shopId: shopId,
                method: "POST",
                path: "/approvals/\(approvalId)/decide",
                body: .object(["status": .string(approved ? "approved" : "rejected"), "note": .string(draft)])
            )
            draft = ""
            await load()
        } catch {
            fail(error)
        }
    }

    func toggleSkill(key: String, enabled: Bool) async {
        guard canManage else { return }
        do {
            _ = try await client.sendShopJSON(shopId: shopId, method: "PUT", path: "/skills/\(key)", body: .object(["enabled": .bool(enabled)]))
            await load()
        } catch {
            fail(error)
        }
    }

    func toggleAutomation(id: String, enabled: Bool) async {
        guard canManage else { return }
        do {
            _ = try await client.sendShopJSON(shopId: shopId, method: "PATCH", path: "/automations/\(id)", body: .object(["enabled": .bool(enabled)]))
            await load()
        } catch {
            fail(error)
        }
    }

    func createFromDraft() async {
        let text = draft.trimmingCharacters(in: .whitespacesAndNewlines)
        guard canCreate, !text.isEmpty else { return }
        do {
            switch page.id {
            case "projects":
                _ = try await client.sendShopJSON(shopId: shopId, method: "POST", path: "/projects", body: .object(["name": .string(text), "detail": .string("")]))
            case "documents":
                _ = try await client.sendShopJSON(shopId: shopId, method: "POST", path: "/documents", body: .object(["title": .string(text), "body": .string(""), "kind": .string("note")]))
            case "members":
                let email = emailDraft.trimmingCharacters(in: .whitespacesAndNewlines)
                guard email.contains("@") else {
                    errorMessage = "Cần email thành viên."
                    return
                }
                _ = try await client.sendShopJSON(shopId: shopId, method: "POST", path: "/members", body: .object([
                    "name": .string(text), "email": .string(email),
                    "role": .string("staff"), "status": .string("invited"), "note": .string(""),
                ]))
                emailDraft = ""
            case "automations":
                _ = try await client.sendShopJSON(shopId: shopId, method: "POST", path: "/automations", body: .object([
                    "name": .string(text), "trigger": .string("new_order"), "action": .string("create_task"), "enabled": .bool(true), "config": .object([:]),
                ]))
            case "social":
                _ = try await client.sendShopJSON(shopId: shopId, method: "POST", path: "/posts", body: .object(["message": .string(text)]))
            case "company_ceo":
                let listed = try await client.cloudJSON("/v1/companies")
                guard let companyId = listed["companies"]?.arrayValue?.first?["companyId"]?.stringValue else {
                    errorMessage = "Chưa có công ty để giao mục tiêu."
                    return
                }
                let created = try await client.sendCloudJSON("POST", "/v1/companies/\(companyId)/objectives", body: .object([
                    "title": .string(text), "detail": .string(""),
                ]))
                let objectiveId = created["objective"]?["objectiveId"]?.stringValue ?? ""
                _ = try await client.sendCloudJSON("POST", "/v1/companies/\(companyId)/delegate", body: .object([
                    "objectiveId": .string(objectiveId), "runWorkforce": .bool(true),
                ]))
            case "helpers":
                try await assignHelper(mission: text)
                return
            default:
                return
            }
            draft = ""
            note = "Đã lưu."
            await load()
        } catch {
            fail(error)
        }
    }

    func markRead(notificationId: String) async {
        do {
            _ = try await client.sendShopJSON(shopId: shopId, method: "POST", path: "/notifications/\(notificationId)/read", body: .object([:]))
            await load()
        } catch {
            fail(error)
        }
    }

    func setApprovalRequired(_ required: Bool) async {
        guard role == "owner" else { return }
        do {
            _ = try await client.sendShopJSON(shopId: shopId, method: "PUT", path: "/session/settings", body: .object(["require_post_approval": .bool(required)]))
            await load()
        } catch {
            fail(error)
        }
    }

    func renameShop() async {
        let name = draft.trimmingCharacters(in: .whitespacesAndNewlines)
        guard role == "owner", !name.isEmpty else { return }
        do {
            _ = try await client.sendShopJSON(shopId: shopId, method: "PATCH", path: "", body: .object(["name": .string(name)]))
            draft = ""
            note = "Đã đổi tên shop."
            await load()
        } catch {
            fail(error)
        }
    }

    func deployCompany(templateId: String) async {
        guard canManage, page.id == "company" else { return }
        do {
            _ = try await client.sendCloudJSON("POST", "/v1/companies", body: .object(["templateId": .string(templateId)]))
            note = "Đã triển khai công ty."
            await load()
        } catch {
            fail(error)
        }
    }

    func hireHelper(templateId: String) async {
        guard canManage, page.id == "helpers" else { return }
        do {
            let out = try await client.sendCloudJSON("POST", "/v1/agent/templates/\(templateId)/install", body: .object([:]))
            note = out["created"] == .bool(false) ? "Agent đã có trong workspace." : "Đã thuê agent."
            await load()
        } catch {
            fail(error)
        }
    }

    func assignHelper(mission: String) async throws {
        let templates = try await client.cloudJSON("/v1/agent/templates")
        let skills = try await client.cloudJSON("/v1/agent/skills")
        let rows = templates["templates"]?.arrayValue ?? []
        let hiredSkills = skills["skills"]?.arrayValue ?? []
        let template = rows.first { row in
            let name = row["name"]?.stringValue ?? ""
            return hiredSkills.contains { $0["name"]?.stringValue == name }
        } ?? rows.first
        guard let template else {
            errorMessage = "Chưa có mẫu agent."
            return
        }
        let templateId = template["templateId"]?.stringValue ?? ""
        let name = template["name"]?.stringValue ?? ""
        var skillId = hiredSkills.first { skill in
            skill["name"]?.stringValue == name
        }?["skillId"]?.stringValue ?? ""
        if skillId.isEmpty {
            let installed = try await client.sendCloudJSON("POST", "/v1/agent/templates/\(templateId)/install", body: .object([:]))
            skillId = installed["skill"]?["skillId"]?.stringValue ?? ""
        }
        _ = try await client.sendShopJSON(
            shopId: shopId,
            method: "POST",
            path: "/tasks",
            body: .object(["title": .string(String((name + ": " + mission).prefix(80))), "detail": .string(mission)])
        )
        let asked = try await client.sendCloudJSON("POST", "/v1/agent/ask", body: .object([
            "message": .string(mission), "skillId": .string(skillId),
        ]))
        if asked["ok"] == .bool(false) {
            errorMessage = asked["error"]?.stringValue ?? "Agent chưa trả lời được. Anh/chị gửi lại giúp em."
            return
        }
        draft = ""
        note = asked["answer"]?.stringValue ?? "Agent đã nhận việc."
        await load()
    }

    func adjustStock(product: String, delta: Int) async {
        guard canManage, delta != 0 else { return }
        do {
            _ = try await client.sendShopJSON(
                shopId: shopId,
                method: "POST",
                path: "/inventory/adjust",
                body: .object(["name": .string(product), "delta": .int(delta), "reason": .string("Điều chỉnh tồn")])
            )
            await load()
        } catch {
            fail(error)
        }
    }

    private func loadPayload() async throws -> JSONValue {
        switch page.id {
        case "company":
            return try await client.cloudJSON("/v1/company-templates")
        case "company_mine":
            return try await client.cloudJSON("/v1/companies")
        case "company_command", "company_ceo":
            let listed = try await client.cloudJSON("/v1/companies")
            guard let companyId = listed["companies"]?.arrayValue?.first?["companyId"]?.stringValue else {
                return listed
            }
            let detail = try await client.cloudJSON("/v1/companies/\(companyId)")
            return detail["company"] ?? detail
        case "helpers":
            let templates = try await client.cloudJSON("/v1/agent/templates")
            let skills = try await client.cloudJSON("/v1/agent/skills")
            return .object([
                "templates": templates["templates"] ?? .array([]),
                "skills": skills["skills"] ?? .array([]),
            ])
        case "skills": return try await client.shopJSON(shopId: shopId, path: "/skills")
        case "automations": return try await client.shopJSON(shopId: shopId, path: "/automations")
        case "runs":
            let workforce = try await client.shopJSON(shopId: shopId, path: "/workforce")
            let activity = try await client.shopJSON(shopId: shopId, path: "/activity")
            return .object([
                "runs": workforce["runs"] ?? .array([]),
                "items": activity["items"] ?? .array([]),
            ])
        case "approvals": return try await client.shopJSON(shopId: shopId, path: "/approvals")
        case "notifications": return try await client.shopJSON(shopId: shopId, path: "/notifications")
        case "ops":
            let reminders = try await client.shopJSON(shopId: shopId, path: "/crm/reminders")
            let tasks = try await client.shopJSON(shopId: shopId, path: "/tasks")
            return .object([
                "reminders": reminders["reminders"] ?? .array([]),
                "tasks": tasks["tasks"] ?? .array([]),
            ])
        case "projects": return try await client.shopJSON(shopId: shopId, path: "/projects")
        case "documents": return try await client.shopJSON(shopId: shopId, path: "/documents")
        case "team", "members": return try await client.shopJSON(shopId: shopId, path: "/members")
        case "accounts": return try await client.shopJSON(shopId: shopId, path: "/pages")
        case "social": return try await client.shopJSON(shopId: shopId, path: "/posts")
        case "inbox":
            let conversations = try await client.shopJSON(shopId: shopId, path: "/conversations")
            if conversations.arrayValue != nil { return .object(["conversations": conversations]) }
            return conversations
        case "calendar":
            let posts = try await client.shopJSON(shopId: shopId, path: "/posts")
            let scheduled = (posts["posts"]?.arrayValue ?? []).filter { $0["status"]?.stringValue == "scheduled" }
            return .object(["items": .array(scheduled)])
        case "comments":
            let comments = try await client.shopJSON(shopId: shopId, path: "/comments")
            if comments.arrayValue != nil { return .object(["comments": comments]) }
            return comments
        case "social_stats", "marketing": return try await client.shopJSON(shopId: shopId, path: "/analytics/social")
        case "stores":
            let shops = try await client.listShops()
            let rows = shops.map { shop in
                JSONValue.object(["id": .int(shop.id), "name": .string(shop.name), "status": .string(shop.planName)])
            }
            return .object(["shops": .array(rows)])
        case "products":
            var knowledge = try await client.shopJSON(shopId: shopId, path: "/knowledge")
            if role != "staff", let skus = try? await client.shopJSON(shopId: shopId, path: "/product-skus") {
                var object = knowledge.objectValue ?? [:]
                object["skus"] = skus["skus"] ?? .object([:])
                knowledge = .object(object)
            }
            return knowledge
        case "faq", "policies": return try await client.shopJSON(shopId: shopId, path: "/knowledge")
        case "inventory": return try await client.shopJSON(shopId: shopId, path: "/inventory")
        case "customers": return try await client.shopJSON(shopId: shopId, path: "/crm/customers")
        case "shipping":
            let connections = try await client.shopJSON(shopId: shopId, path: "/shipping/connections")
            let shipments = try await client.shopJSON(shopId: shopId, path: "/shipments")
            return .object([
                "connections": connections["connections"] ?? .array([]),
                "shipments": shipments["shipments"] ?? .array(shipments.arrayValue ?? []),
            ])
        case "fulfillment": return try await client.shopJSON(shopId: shopId, path: "/fulfillment")
        case "business", "sales": return try await client.shopJSON(shopId: shopId, path: "/dashboard")
        case "finance": return try await client.shopJSON(shopId: shopId, path: "/analytics/finance")
        case "memory": return try await client.shopJSON(shopId: shopId, path: "/memory")
        case "health", "channels": return try await client.shopJSON(shopId: shopId, path: "/integrations/health")
        case "workspace": return try await client.shopJSON(shopId: shopId, path: "")
        case "security": return try await client.shopJSON(shopId: shopId, path: "/session")
        default: return .object([:])
        }
    }
}
