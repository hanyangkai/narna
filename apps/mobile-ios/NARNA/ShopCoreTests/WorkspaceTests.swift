import XCTest
@testable import ShopCore

final class WorkspaceDecodingTests: XCTestCase {
    func testWorkspaceFixturesDecode() throws {
        let agents = try Fixture.decode(ShopAgentsResponse.self, "workspace_agents")
        XCTAssertEqual(agents.agents.first?.name, "Kịch bản sáng")
        XCTAssertEqual(agents.skills.first?.agent, "sales")

        let tasks = try Fixture.decode(ShopTasksResponse.self, "workspace_tasks")
        XCTAssertEqual(tasks.tasks.first?.assigneeAgentId, 1)
        XCTAssertEqual(tasks.tasks.first?.status, "open")

        let session = try Fixture.decode(ShopSessionInfo.self, "workspace_session")
        XCTAssertEqual(session.role, "owner")
        XCTAssertFalse(session.requirePostApproval)
        XCTAssertEqual(session.permissions["staff"]?.isEmpty, false)

        let activity = try Fixture.decode(ShopActivityResponse.self, "workspace_activity")
        XCTAssertEqual(activity.items.first?.tab, "tasks")

        let approvals = try Fixture.decode(ShopApprovalsResponse.self, "workspace_approvals")
        XCTAssertFalse(approvals.requirePostApproval)

        let workforce = try Fixture.decode(ShopWorkforce.self, "workspace_workforce")
        XCTAssertEqual(workforce.agents.map(\.key), ["sales", "care"])
        XCTAssertEqual(workforce.runs.first?.skillKey, "consult_close")

        let skills = try Fixture.decode(ShopSkillsResponse.self, "workspace_skills")
        XCTAssertEqual(skills.skills.first?.enabled, true)

        let run = try Fixture.decode(ShopRunAgentResponse.self, "workspace_run_agent")
        XCTAssertEqual(run.taskId, 1)
        XCTAssertEqual(run.result.replies?.isEmpty, false)
    }

    func testOverdueLabelMatchesTheWebWorkspace() {
        let now = ShopDate.parse("2026-12-20T12:00:00Z")!
        XCTAssertEqual(ShopTaskState.label(status: "open", dueAt: "2020-01-01T08:00:00+00:00", now: now), "Quá hạn")
        XCTAssertEqual(ShopTaskState.label(status: "open", dueAt: "2026-12-21T08:00:00Z", now: now), "Đang mở")
        XCTAssertEqual(ShopTaskState.label(status: "done", dueAt: "2020-01-01T08:00:00Z", now: now), "Xong")
        XCTAssertEqual(ShopAgentCatalog.statusLabel(enabled: false, openTasks: 2), "Tắt")
        XCTAssertEqual(ShopAgentCatalog.statusLabel(enabled: true, openTasks: 1), "Đang có việc")
    }
}

@MainActor
final class WorkspaceViewModelTests: XCTestCase {
    func testHomeLoadsAgentsTasksAndActivity() async {
        let h = Harness()
        h.transport.route("GET", "\(shopPrefix)/session", fixture: "workspace_session")
        h.transport.route("GET", "\(shopPrefix)/agents", fixture: "workspace_agents")
        h.transport.route("GET", "\(shopPrefix)/tasks", fixture: "workspace_tasks")
        h.transport.route("GET", "\(shopPrefix)/activity", fixture: "workspace_activity")
        h.transport.route("GET", "\(shopPrefix)/skills", fixture: "workspace_skills")
        h.transport.route("GET", "\(shopPrefix)/approvals", fixture: "workspace_approvals")
        h.transport.route("GET", "\(shopPrefix)/workforce", fixture: "workspace_workforce")

        let vm = ShopAgentHomeViewModel(client: h.client, shopId: 1)
        await vm.load()
        XCTAssertEqual(vm.role, "owner")
        XCTAssertEqual(vm.agents.count, 1)
        XCTAssertEqual(vm.openTasks.count, 1)
        XCTAssertEqual(vm.activity.first?.title, "Soạn câu trả lời giá")
        XCTAssertEqual(vm.runs.first?.skillKey, "consult_close")
        XCTAssertNil(vm.errorMessage)
    }

    func testStaffHomeSkipsOwnerOnlyRoutes() async {
        let h = Harness()
        h.transport.route("GET", "\(shopPrefix)/session", json: #"{"role":"staff","email":"nv@example.com","require_post_approval":false,"permissions":{"staff":["Hộp thư"]}}"#)
        h.transport.route("GET", "\(shopPrefix)/agents", fixture: "workspace_agents")
        h.transport.route("GET", "\(shopPrefix)/tasks", fixture: "workspace_tasks")
        h.transport.route("GET", "\(shopPrefix)/activity", fixture: "workspace_activity")

        let vm = ShopAgentHomeViewModel(client: h.client, shopId: 1)
        await vm.load()
        XCTAssertTrue(vm.isStaff)
        XCTAssertFalse(vm.canManage)
        XCTAssertTrue(vm.approvals.isEmpty)
        XCTAssertTrue(h.transport.requests("GET", "\(shopPrefix)/workforce").isEmpty)
        XCTAssertTrue(h.transport.requests("GET", "\(shopPrefix)/approvals").isEmpty)
    }

    func testCreateTaskSendsDueDateAndAgent() async throws {
        let h = Harness()
        h.transport.route("GET", "\(shopPrefix)/session", fixture: "workspace_session")
        h.transport.route("GET", "\(shopPrefix)/agents", fixture: "workspace_agents")
        h.transport.route("GET", "\(shopPrefix)/tasks", fixture: "workspace_tasks")
        h.transport.route("POST", "\(shopPrefix)/tasks", fixture: "workspace_task_created")

        let vm = ShopTasksViewModel(client: h.client, shopId: 1)
        await vm.load()
        vm.title = "Soạn câu trả lời giá"
        vm.detail = "Khách hỏi giá áo"
        vm.assigneeAgentId = 1
        vm.dueAt = ShopDate.parse("2026-12-21T08:00:00Z")
        await vm.create()

        let body = h.transport.bodyJSON(h.transport.requests("POST", "\(shopPrefix)/tasks")[0])
        XCTAssertEqual(body["title"] as? String, "Soạn câu trả lời giá")
        XCTAssertEqual(body["assignee_agent_id"] as? Int, 1)
        XCTAssertEqual(body["due_at"] as? String, "2026-12-21T08:00:00Z")
        XCTAssertEqual(vm.title, "")
    }

    func testCommandAssignsTheSameMissionToEachPickedAgent() async {
        let h = Harness()
        h.transport.route("GET", "\(shopPrefix)/session", fixture: "workspace_session")
        h.transport.route("GET", "\(shopPrefix)/agents", fixture: "workspace_agents")
        h.transport.route("GET", "\(shopPrefix)/tasks", fixture: "workspace_tasks")
        h.transport.route("GET", "\(shopPrefix)/approvals", fixture: "workspace_approvals")
        h.transport.route("POST", "\(shopPrefix)/tasks", fixture: "workspace_task_created")

        let vm = ShopCommandViewModel(client: h.client, shopId: 1)
        await vm.load()
        vm.mission = "Soạn câu trả lời giá cho ca sáng"
        vm.picked = [1]
        await vm.assign()

        let posts = h.transport.requests("POST", "\(shopPrefix)/tasks")
        XCTAssertEqual(posts.count, 1)
        XCTAssertEqual(h.transport.bodyJSON(posts[0])["title"] as? String, "Soạn câu trả lời giá cho ca sáng")
        XCTAssertEqual(h.transport.bodyJSON(posts[0])["assignee_agent_id"] as? Int, 1)
        XCTAssertEqual(vm.mission, "")
        XCTAssertTrue(vm.picked.isEmpty)
    }

    func testCreateAgentPostsTheSelectedSkill() async {
        let h = Harness()
        h.transport.route("GET", "\(shopPrefix)/session", fixture: "workspace_session")
        h.transport.route("GET", "\(shopPrefix)/agents", fixture: "workspace_agents")
        h.transport.route("GET", "\(shopPrefix)/tasks", fixture: "workspace_tasks")
        h.transport.route("POST", "\(shopPrefix)/agents", fixture: "workspace_agent_created")

        let vm = ShopAgentsViewModel(client: h.client, shopId: 1)
        await vm.load()
        vm.newName = "Kịch bản sáng"
        vm.selectedSkill = "consult_close"
        await vm.createFromTemplate()

        let body = h.transport.bodyJSON(h.transport.requests("POST", "\(shopPrefix)/agents")[0])
        XCTAssertEqual(body["name"] as? String, "Kịch bản sáng")
        XCTAssertEqual(body["skill_key"] as? String, "consult_close")
        XCTAssertEqual(vm.savedName, "Kịch bản sáng")
    }
}
