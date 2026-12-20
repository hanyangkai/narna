//
//  ShopWorkspaceViewModels.swift
//  ShopCore
//
//  Agent home, roster, tasks, and team assignment. Staff can read agents and tasks.
//  Workforce, skills, and approvals stay optional because that role cannot open them.
//

import Foundation
#if canImport(Combine)
import Combine
#endif

@MainActor
class ShopWorkspaceViewModel: ShopViewModel {
    @Published var role = "owner"
    @Published var agents: [ShopCustomAgent] = []
    @Published var skills: [ShopSkillRef] = []
    @Published var skillSettings: [ShopSkillRef] = []
    @Published var tasks: [ShopTask] = []
    @Published var activity: [ShopActivityItem] = []
    @Published var approvals: [ShopApproval] = []
    @Published var runs: [ShopSkillRun] = []

    var isStaff: Bool { role == "staff" }
    var canManage: Bool { role != "staff" }
    var openTasks: [ShopTask] { tasks.filter { $0.status != "done" } }
    var pendingApprovals: [ShopApproval] { approvals.filter { $0.status == "pending" } }

    func loadWorkspace(includeActivity: Bool = false) async {
        isLoading = true
        errorMessage = nil
        defer { isLoading = false }
        do {
            let session = try await client.session(shopId: shopId)
            role = session.role
            let listed = try await client.agents(shopId: shopId)
            agents = listed.agents
            skills = listed.skills
            tasks = try await client.tasks(shopId: shopId)
            if includeActivity {
                activity = try await client.activity(shopId: shopId)
            }
            if !session.isStaff {
                skillSettings = (try? await client.skills(shopId: shopId)) ?? []
                approvals = (try? await client.approvals(shopId: shopId)) ?? []
                runs = (try? await client.workforce(shopId: shopId).runs) ?? []
            } else {
                skillSettings = []
                approvals = []
                runs = []
            }
        } catch {
            fail(error)
        }
    }

    func builtinEnabled(_ key: String) -> Bool {
        let keys = Set(skills.filter { $0.agent == key }.map(\.key))
        let rows = skillSettings.filter { keys.contains($0.key) }
        if rows.isEmpty { return true }
        return rows.contains { $0.enabled != false }
    }

    func openTasks(for agentId: Int) -> [ShopTask] {
        openTasks.filter { $0.assigneeAgentId == agentId }
    }
}

@MainActor
final class ShopAgentHomeViewModel: ShopWorkspaceViewModel {
    func load() async { await loadWorkspace(includeActivity: true) }
}

@MainActor
final class ShopAgentsViewModel: ShopWorkspaceViewModel {
    @Published var newName = ""
    @Published var selectedSkill = ""
    @Published var savedName: String?

    func load() async {
        await loadWorkspace()
        if selectedSkill.isEmpty { selectedSkill = skills.first?.key ?? "" }
    }

    func createFromTemplate() async {
        let name = newName.trimmingCharacters(in: .whitespacesAndNewlines)
        guard canManage, !name.isEmpty, !selectedSkill.isEmpty else { return }
        do {
            let agent = try await client.createAgent(shopId: shopId, name: name, skillKey: selectedSkill, purpose: name)
            savedName = agent.name
            newName = ""
            await loadWorkspace()
        } catch {
            fail(error)
        }
    }

    func setEnabled(_ agent: ShopCustomAgent, enabled: Bool) async {
        guard canManage else { return }
        do {
            _ = try await client.patchAgent(shopId: shopId, agentId: agent.id, enabled: enabled)
            await loadWorkspace()
        } catch {
            fail(error)
        }
    }
}

@MainActor
final class ShopAgentDetailViewModel: ShopWorkspaceViewModel {
    @Published var permissionLine = ""
    @Published var knowledgeLine = ""
    @Published var memoryLine = ""
    @Published var requireApproval = false
    @Published var healthRows: [ShopModuleRow] = []

    func setEnabled(_ agent: ShopCustomAgent, enabled: Bool) async {
        guard canManage else { return }
        do {
            _ = try await client.patchAgent(shopId: shopId, agentId: agent.id, enabled: enabled)
            await load()
        } catch {
            fail(error)
        }
    }

    func load() async {
        await loadWorkspace()
        do {
            let session = try await client.session(shopId: shopId)
            role = session.role
            requireApproval = session.requirePostApproval
            permissionLine = (session.permissions[session.role] ?? []).joined(separator: ", ")
            let knowledge = try await client.knowledge(shopId: shopId)
            knowledgeLine = "\(knowledge.products.count) sản phẩm · \(knowledge.faq.count) FAQ"
            if !session.isStaff {
                let memory = try await client.shopJSON(shopId: shopId, path: "/memory")
                let documents = memory["documents"]?.arrayValue?.count ?? 0
                let decisions = memory["decisions"]?.arrayValue?.count ?? 0
                memoryLine = "\(documents) tài liệu · \(decisions) quyết định"
                let health = try await client.shopJSON(shopId: shopId, path: "/integrations/health")
                healthRows = ShopModuleRender.sections(page: "health", payload: health).flatMap(\.rows)
            } else {
                memoryLine = ""
                healthRows = []
            }
        } catch {
            fail(error)
        }
    }
}

@MainActor
final class ShopTasksViewModel: ShopWorkspaceViewModel {
    @Published var title = ""
    @Published var detail = ""
    @Published var dueAt: Date?
    @Published var assigneeAgentId: Int?
    @Published var filter = "open"

    var visibleTasks: [ShopTask] {
        switch filter {
        case "done": return tasks.filter { $0.status == "done" }
        case "overdue": return tasks.filter { ShopTaskState.isOverdue(status: $0.status, dueAt: $0.dueAt) }
        case "all": return tasks
        default: return tasks.filter { $0.status != "done" }
        }
    }

    func load() async { await loadWorkspace() }

    func create() async {
        let clean = title.trimmingCharacters(in: .whitespacesAndNewlines)
        guard canManage, !clean.isEmpty else { return }
        do {
            _ = try await client.createTask(
                shopId: shopId,
                title: clean,
                detail: detail.trimmingCharacters(in: .whitespacesAndNewlines),
                dueAt: dueAt.map(ShopDate.iso),
                assigneeAgentId: assigneeAgentId
            )
            title = ""
            detail = ""
            dueAt = nil
            assigneeAgentId = nil
            await loadWorkspace()
        } catch {
            fail(error)
        }
    }

    func setDone(_ task: ShopTask, done: Bool) async {
        do {
            _ = try await client.patchTask(shopId: shopId, taskId: task.id, status: done ? "done" : "open")
            await loadWorkspace()
        } catch {
            fail(error)
        }
    }

    func runAgent(_ task: ShopTask) async {
        do {
            _ = try await client.runTaskAgent(shopId: shopId, taskId: task.id)
            await loadWorkspace()
        } catch {
            fail(error)
        }
    }
}

@MainActor
final class ShopCommandViewModel: ShopWorkspaceViewModel {
    @Published var mission = ""
    @Published var dueAt: Date?
    @Published var picked: Set<Int> = []
    @Published var note: String?

    var enabledAgents: [ShopCustomAgent] { agents.filter(\.enabled) }
    var teamTasks: [ShopTask] { tasks.filter { $0.assigneeAgentId != nil } }

    func load() async { await loadWorkspace() }

    func assign() async {
        let text = mission.trimmingCharacters(in: .whitespacesAndNewlines)
        guard canManage, !text.isEmpty, !picked.isEmpty else { return }
        note = nil
        do {
            for agentId in picked.sorted() {
                _ = try await client.createTask(
                    shopId: shopId,
                    title: text,
                    detail: text,
                    dueAt: dueAt.map(ShopDate.iso),
                    assigneeAgentId: agentId
                )
            }
            note = "Đã giao nhiệm vụ cho \(picked.count) agent. Mỗi agent chạy kỹ năng của mình."
            mission = ""
            dueAt = nil
            picked = []
            await loadWorkspace()
        } catch {
            fail(error)
        }
    }

    func runAgent(_ task: ShopTask) async {
        do {
            _ = try await client.runTaskAgent(shopId: shopId, taskId: task.id)
            await loadWorkspace()
        } catch {
            fail(error)
        }
    }
}
