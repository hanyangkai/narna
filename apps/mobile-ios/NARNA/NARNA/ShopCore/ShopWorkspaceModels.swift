//
//  ShopWorkspaceModels.swift
//  ShopCore
//
//  Agent workspace payloads already served by /v1/shop. These mirror the seller web app.
//

import Foundation

struct ShopSessionInfo: Codable, Equatable {
    let role: String
    let email: String?
    let requirePostApproval: Bool
    let permissions: [String: [String]]

    var isStaff: Bool { role == "staff" }
    var canManageAgents: Bool { role != "staff" }

    enum CodingKeys: String, CodingKey {
        case role, email, permissions
        case requirePostApproval = "require_post_approval"
    }
}

struct ShopSkillRef: Codable, Equatable, Identifiable {
    let key: String
    let name: String
    let agent: String
    let enabled: Bool?

    var id: String { key }
}

struct ShopCustomAgent: Codable, Equatable, Identifiable {
    let id: Int
    let name: String
    let purpose: String
    let instructions: String
    let skillKey: String
    let skillName: String
    let enabled: Bool
    let createdAt: String?

    enum CodingKeys: String, CodingKey {
        case id, name, purpose, instructions, enabled
        case skillKey = "skill_key"
        case skillName = "skill_name"
        case createdAt = "created_at"
    }
}

struct ShopAgentsResponse: Codable {
    let agents: [ShopCustomAgent]
    let skills: [ShopSkillRef]
}

struct ShopAgentEnvelope: Codable { let agent: ShopCustomAgent }

struct ShopTask: Codable, Equatable, Identifiable {
    let id: Int
    let title: String
    let detail: String
    let status: String
    let dueAt: String?
    let assigneeId: Int?
    let assigneeName: String
    let projectId: Int?
    let assigneeAgentId: Int?
    let source: String
    let createdAt: String?
    let doneAt: String?

    enum CodingKeys: String, CodingKey {
        case id, title, detail, status, source
        case dueAt = "due_at"
        case assigneeId = "assignee_id"
        case assigneeName = "assignee_name"
        case projectId = "project_id"
        case assigneeAgentId = "assignee_agent_id"
        case createdAt = "created_at"
        case doneAt = "done_at"
    }
}

struct ShopTasksResponse: Codable { let tasks: [ShopTask] }
struct ShopTaskEnvelope: Codable { let task: ShopTask }

struct ShopActivityItem: Codable, Equatable, Identifiable {
    let id: String
    let kind: String
    let title: String
    let detail: String
    let at: String?
    let tab: String
}

struct ShopActivityResponse: Codable { let items: [ShopActivityItem] }

struct ShopApproval: Codable, Equatable, Identifiable {
    let id: Int
    let subjectType: String
    let subjectId: Int
    let title: String
    let status: String
    let note: String
    let createdAt: String?
    let decidedAt: String?

    enum CodingKeys: String, CodingKey {
        case id, title, status, note
        case subjectType = "subject_type"
        case subjectId = "subject_id"
        case createdAt = "created_at"
        case decidedAt = "decided_at"
    }
}

struct ShopApprovalsResponse: Codable {
    let approvals: [ShopApproval]
    let requirePostApproval: Bool

    enum CodingKeys: String, CodingKey {
        case approvals
        case requirePostApproval = "require_post_approval"
    }
}

struct ShopBuiltinAgent: Codable, Equatable, Identifiable {
    let key: String
    let name: String
    let skills: [String]
    var id: String { key }
}

struct ShopSkillRun: Codable, Equatable, Identifiable {
    let id: Int
    let skillKey: String
    let agent: String
    let inputText: String
    let status: String
    let reply: String
    let createdAt: String?

    enum CodingKeys: String, CodingKey {
        case id, agent, status, reply
        case skillKey = "skill_key"
        case inputText = "input_text"
        case createdAt = "created_at"
    }
}

struct ShopWorkforce: Codable {
    let agents: [ShopBuiltinAgent]
    let skills: [ShopSkillRef]
    let runs: [ShopSkillRun]
}

struct ShopSkillsResponse: Codable {
    let skills: [ShopSkillRef]
}

struct ShopRunAgentResult: Codable {
    let replies: [String]?
    let reason: String?
}

struct ShopRunAgentResponse: Codable {
    let taskId: Int
    let agent: ShopCustomAgent
    let result: ShopRunAgentResult

    enum CodingKeys: String, CodingKey {
        case agent, result
        case taskId = "task_id"
    }
}

enum ShopTaskState {
    static func isOverdue(status: String, dueAt: String?, now: Date = Date()) -> Bool {
        if status == "done" { return false }
        guard let due = ShopDate.parse(dueAt) else { return false }
        return due < now
    }

    static func label(status: String, dueAt: String?, now: Date = Date()) -> String {
        if status == "done" { return "Xong" }
        if isOverdue(status: status, dueAt: dueAt, now: now) { return "Quá hạn" }
        return "Đang mở"
    }
}

enum ShopAgentCatalog {
    static let builtins: [(key: String, name: String)] = [
        ("sales", "Bán hàng"),
        ("care", "Chăm sóc khách hàng"),
    ]

    static func statusLabel(enabled: Bool, openTasks: Int) -> String {
        if !enabled { return "Tắt" }
        if openTasks > 0 { return "Đang có việc" }
        return "Sẵn sàng"
    }
}
