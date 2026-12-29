//
//  ShopAgentViews.swift
//  NARNA
//
//  Agent-first shop screens. Labels and data match the seller web workspace.
//

import SwiftUI

struct ShopAgentHomeView: View {
    @EnvironmentObject var session: ShopSession
    @StateObject private var vm: ShopAgentHomeViewModel
    var openTab: (Int) -> Void

    init(client: ShopAPIClient, shopId: Int, openTab: @escaping (Int) -> Void) {
        _vm = StateObject(wrappedValue: ShopAgentHomeViewModel(client: client, shopId: shopId))
        self.openTab = openTab
    }

    var body: some View {
        NavigationView {
            ScrollView {
                VStack(alignment: .leading, spacing: 14) {
                    Text(session.current?.name ?? "Shop")
                        .font(.caption.weight(.semibold))
                        .foregroundColor(.secondary)
                    Text("Gặp agent, giao việc và xem lần chạy thật. Không gian kinh doanh mở khi bạn cần xử lý đơn, khách và nội dung.")
                        .font(.subheadline)
                        .foregroundColor(.secondary)

                    HStack(spacing: 10) {
                        commandCard("Agent", "\(vm.agents.filter(\.enabled).count + 2) agent", "Agent của tôi") { openTab(1) }
                        NavigationLink(destination: ShopCommandView(client: vm.client, shopId: vm.shopId)) {
                            commandLabel("Đội ngũ AI", "\(vm.openTasks.filter { $0.assigneeAgentId != nil }.count) việc", "Điều phối")
                        }
                        .buttonStyle(.plain)
                    }
                    NavigationLink(destination: ShopOverviewView(client: session.client, shopId: vm.shopId)) {
                        commandLabel("Kinh doanh", "\(session.overview?.todayOrders ?? 0) đơn hôm nay", "Không gian kinh doanh")
                    }
                    .buttonStyle(.plain)

                    HStack(spacing: 10) {
                        stat("Agent đang bật", vm.agents.filter(\.enabled).count + 2, "\(vm.agents.count) agent shop tạo")
                        stat("Việc đang mở", vm.openTasks.count, "\(vm.tasks.filter { $0.status == "done" }.count) việc đã xong")
                    }
                    HStack(spacing: 10) {
                        stat("Chờ duyệt", vm.isStaff ? nil : vm.pendingApprovals.count, vm.isStaff ? "Nhân viên không duyệt bài" : "Bài chờ người duyệt")
                        stat("Cần hỗ trợ", session.overview?.needsHuman ?? 0, "Hội thoại bot đã chuyển người")
                    }

                    ShopCard(title: "Agent") {
                        ForEach(ShopAgentCatalog.builtins, id: \.key) { agent in
                            let skillCount = vm.skills.filter { $0.agent == agent.key }.count
                            let enabled = vm.builtinEnabled(agent.key)
                            NavigationLink(destination: ShopAgentDetailView(client: vm.client, shopId: vm.shopId, builtinKey: agent.key, customId: nil)) {
                                agentRow(name: agent.name, detail: "Agent sẵn có · \(skillCount) kỹ năng", status: ShopAgentCatalog.statusLabel(enabled: enabled, openTasks: 0))
                            }
                        }
                        ForEach(vm.agents) { agent in
                            let mine = vm.openTasks(for: agent.id)
                            NavigationLink(destination: ShopAgentDetailView(client: vm.client, shopId: vm.shopId, builtinKey: nil, customId: agent.id)) {
                                agentRow(name: agent.name, detail: mine.first?.title ?? (agent.skillName.isEmpty ? agent.skillKey : agent.skillName), status: ShopAgentCatalog.statusLabel(enabled: agent.enabled, openTasks: mine.count))
                            }
                        }
                        if vm.agents.isEmpty && !vm.isLoading {
                            Text("Chưa có agent shop tạo. Mở Mẫu agent trong Thêm để tạo từ kỹ năng đang có.")
                                .font(.footnote).foregroundColor(.secondary)
                        }
                    }

                    ShopCard(title: "Việc đang mở") {
                        if vm.openTasks.isEmpty { Text("Chưa có việc đang mở.").font(.footnote).foregroundColor(.secondary) }
                        ForEach(vm.openTasks.prefix(5)) { task in
                            VStack(alignment: .leading, spacing: 2) {
                                Text(task.title).font(.subheadline.weight(.semibold))
                                Text("\(task.assigneeName.isEmpty ? "Chưa giao người" : task.assigneeName) · \(ShopTaskState.label(status: task.status, dueAt: task.dueAt))")
                                    .font(.caption).foregroundColor(.secondary)
                            }
                        }
                        Button("Công việc") { openTab(2) }.font(.footnote)
                    }

                    ShopCard(title: "Chờ người duyệt") {
                        if vm.isStaff {
                            Text("Nhân viên không xem hàng chờ duyệt bài.").font(.footnote).foregroundColor(.secondary)
                        } else if vm.pendingApprovals.isEmpty {
                            Text("Không có bài chờ duyệt.").font(.footnote).foregroundColor(.secondary)
                        } else {
                            ForEach(vm.pendingApprovals.prefix(4)) { row in
                                Text(row.title).font(.subheadline)
                            }
                        }
                    }

                    ShopCard(title: "Lần chạy gần đây") {
                        if vm.runs.isEmpty { Text("Chưa có lần chạy kỹ năng.").font(.footnote).foregroundColor(.secondary) }
                        ForEach(vm.runs.prefix(4)) { run in
                            VStack(alignment: .leading, spacing: 2) {
                                Text(run.skillKey).font(.subheadline.weight(.semibold))
                                Text(run.inputText).font(.caption).foregroundColor(.secondary)
                            }
                        }
                    }

                    ShopCard(title: "Hoạt động") {
                        if vm.activity.isEmpty { Text("Chưa có hoạt động.").font(.footnote).foregroundColor(.secondary) }
                        ForEach(vm.activity.prefix(6)) { item in
                            VStack(alignment: .leading, spacing: 2) {
                                Text(item.title).font(.subheadline)
                                Text(item.detail).font(.caption).foregroundColor(.secondary)
                            }
                        }
                    }
                }
                .padding(16)
            }
            .background(Color(.systemGroupedBackground).ignoresSafeArea())
            .navigationTitle("Trang chủ agent")
            .navigationBarTitleDisplayMode(.inline)
            .shopCloseButton()
            .refreshable {
                await session.refreshOverview()
                await vm.load()
            }
            .shopErrorAlert($vm.errorMessage)
        }
        .navigationViewStyle(.stack)
        .task {
            vm.onAuthFailure = { session.handleAuthFailure() }
            await session.refreshOverview()
            await vm.load()
        }
    }

    private func commandCard(_ kicker: String, _ value: String, _ caption: String, action: @escaping () -> Void) -> some View {
        Button(action: action) { commandLabel(kicker, value, caption) }.buttonStyle(.plain)
    }

    private func commandLabel(_ kicker: String, _ value: String, _ caption: String) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(kicker).font(.caption.weight(.semibold)).foregroundColor(.secondary)
            Text(value).font(.headline).foregroundColor(.primary)
            Text(caption).font(.caption2).foregroundColor(.secondary)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(12)
        .background(Color(.secondarySystemGroupedBackground))
        .cornerRadius(14)
    }

    private func stat(_ title: String, _ value: Int?, _ caption: String) -> some View {
        ShopCard(title: title) {
            Text(value.map(String.init) ?? "—").font(.system(size: 28, weight: .bold, design: .rounded))
            Text(caption).font(.caption).foregroundColor(.secondary)
        }
    }

    private func agentRow(name: String, detail: String, status: String) -> some View {
        HStack {
            VStack(alignment: .leading, spacing: 2) {
                Text(name).font(.subheadline.weight(.semibold)).foregroundColor(.primary)
                Text(detail).font(.caption).foregroundColor(.secondary)
            }
            Spacer()
            ShopBadge(text: status, tone: status == "Sẵn sàng" ? .ok : (status == "Tắt" ? .muted : .warn))
        }
    }
}

struct ShopAgentsView: View {
    @EnvironmentObject var session: ShopSession
    @StateObject private var vm: ShopAgentsViewModel

    init(client: ShopAPIClient, shopId: Int) {
        _vm = StateObject(wrappedValue: ShopAgentsViewModel(client: client, shopId: shopId))
    }

    var body: some View {
        NavigationView {
            List {
                Section(header: Text("Agent sẵn có")) {
                    ForEach(ShopAgentCatalog.builtins, id: \.key) { agent in
                        NavigationLink(destination: ShopAgentDetailView(client: vm.client, shopId: vm.shopId, builtinKey: agent.key, customId: nil)) {
                            VStack(alignment: .leading) {
                                Text(agent.name)
                                Text("\(vm.skills.filter { $0.agent == agent.key }.count) kỹ năng").font(.caption).foregroundColor(.secondary)
                            }
                        }
                    }
                }
                Section(header: Text("Agent shop tạo")) {
                    if vm.agents.isEmpty { Text("Chưa có agent shop tạo.").foregroundColor(.secondary) }
                    ForEach(vm.agents) { agent in
                        NavigationLink(destination: ShopAgentDetailView(client: vm.client, shopId: vm.shopId, builtinKey: nil, customId: agent.id)) {
                            HStack {
                                VStack(alignment: .leading) {
                                    Text(agent.name)
                                    Text(agent.skillName.isEmpty ? agent.skillKey : agent.skillName).font(.caption).foregroundColor(.secondary)
                                }
                                Spacer()
                                ShopBadge(text: agent.enabled ? "Bật" : "Tắt", tone: agent.enabled ? .ok : .muted)
                            }
                        }
                    }
                }
                if vm.canManage {
                    Section {
                        NavigationLink(destination: ShopTemplatesView(client: vm.client, shopId: vm.shopId)) {
                            Label("Mẫu agent", systemImage: "square.grid.2x2")
                        }
                        NavigationLink(destination: ShopCommandView(client: vm.client, shopId: vm.shopId)) {
                            Label("Điều phối", systemImage: "person.3.fill")
                        }
                    }
                }
                ShopModuleSections(shopId: vm.shopId, role: vm.role, tab: .team)
            }
            .listStyle(.insetGrouped)
            .navigationTitle("Đội AI")
            .navigationBarTitleDisplayMode(.inline)
            .shopCloseButton()
            .refreshable { await vm.load() }
            .shopErrorAlert($vm.errorMessage)
        }
        .navigationViewStyle(.stack)
        .task {
            vm.onAuthFailure = { session.handleAuthFailure() }
            await vm.load()
        }
    }
}

struct ShopTemplatesView: View {
    @EnvironmentObject var session: ShopSession
    @StateObject private var vm: ShopAgentsViewModel

    init(client: ShopAPIClient, shopId: Int) {
        _vm = StateObject(wrappedValue: ShopAgentsViewModel(client: client, shopId: shopId))
    }

    var body: some View {
        Form {
            Section(footer: Text("Đây là kỹ năng Nana đã chạy được. Tạo agent từ mẫu không thêm mô hình hay công cụ mới.")) {
                ForEach(vm.skills) { skill in
                    Button {
                        vm.selectedSkill = skill.key
                    } label: {
                        HStack {
                            VStack(alignment: .leading) {
                                Text(skill.name).foregroundColor(.primary)
                                Text(skill.agent == "care" ? "Chăm sóc khách hàng" : "Bán hàng").font(.caption).foregroundColor(.secondary)
                            }
                            Spacer()
                            if vm.selectedSkill == skill.key { Image(systemName: "checkmark").foregroundColor(.accentColor) }
                        }
                    }
                }
            }
            if vm.canManage {
                Section {
                    TextField("Tên agent", text: $vm.newName)
                    Button("Tạo agent") { Task { await vm.createFromTemplate() } }
                        .disabled(vm.newName.trimmingCharacters(in: .whitespaces).isEmpty || vm.selectedSkill.isEmpty)
                }
            } else {
                Section { Text("Nhân viên xem mẫu, không tạo agent.").foregroundColor(.secondary) }
            }
            if let saved = vm.savedName {
                Section { Text("Đã tạo agent \(saved).") }
            }
        }
        .navigationTitle("Mẫu agent")
        .navigationBarTitleDisplayMode(.inline)
        .shopErrorAlert($vm.errorMessage)
        .task {
            vm.onAuthFailure = { session.handleAuthFailure() }
            await vm.load()
        }
    }
}

struct ShopAgentDetailView: View {
    @EnvironmentObject var session: ShopSession
    @StateObject private var vm: ShopAgentDetailViewModel
    let builtinKey: String?
    let customId: Int?

    init(client: ShopAPIClient, shopId: Int, builtinKey: String?, customId: Int?) {
        _vm = StateObject(wrappedValue: ShopAgentDetailViewModel(client: client, shopId: shopId))
        self.builtinKey = builtinKey
        self.customId = customId
    }

    private var custom: ShopCustomAgent? { vm.agents.first { $0.id == customId } }
    private var builtinName: String { ShopAgentCatalog.builtins.first { $0.key == builtinKey }?.name ?? "Agent" }

    var body: some View {
        List {
            if let custom {
                Section(header: Text(custom.name)) {
                    Text(custom.purpose.isEmpty ? "Chưa có mô tả." : custom.purpose)
                    Text("Kỹ năng: \(custom.skillName.isEmpty ? custom.skillKey : custom.skillName)")
                    Text("Vai trò hiện tại: \(vm.role)")
                    Text("Không có cấu hình mô hình riêng cho từng agent.")
                        .font(.footnote).foregroundColor(.secondary)
                    if vm.canManage {
                        Toggle("Đang bật", isOn: Binding(
                            get: { custom.enabled },
                            set: { value in Task { await vm.setEnabled(custom, enabled: value) } }
                        ))
                    }
                }
                agentContextSection
                Section(header: Text("Việc được giao")) {
                    let mine = vm.tasks.filter { $0.assigneeAgentId == custom.id }
                    if mine.isEmpty { Text("Chưa có việc.").foregroundColor(.secondary) }
                    ForEach(mine) { task in
                        VStack(alignment: .leading) {
                            Text(task.title)
                            Text(ShopTaskState.label(status: task.status, dueAt: task.dueAt)).font(.caption).foregroundColor(.secondary)
                        }
                    }
                }
            } else {
                Section(header: Text(builtinName)) {
                    Text("Agent sẵn có của shop.")
                    Text("Vai trò hiện tại: \(vm.role)")
                    ForEach(vm.skills.filter { $0.agent == builtinKey }) { skill in
                        Text(skill.name)
                    }
                    Text("Không có cấu hình mô hình riêng cho từng agent.")
                        .font(.footnote).foregroundColor(.secondary)
                }
                agentContextSection
            }
            Section(header: Text("Lần chạy")) {
                let skillKeys = Set(custom.map { [$0.skillKey] } ?? vm.skills.filter { $0.agent == builtinKey }.map(\.key))
                let rows = vm.runs.filter { skillKeys.contains($0.skillKey) }
                if rows.isEmpty { Text("Chưa có lần chạy kỹ năng.").foregroundColor(.secondary) }
                ForEach(rows.prefix(8)) { run in
                    VStack(alignment: .leading) {
                        Text(run.skillKey)
                        Text(run.reply).font(.caption).foregroundColor(.secondary)
                    }
                }
            }
        }
        .navigationTitle(custom?.name ?? builtinName)
        .navigationBarTitleDisplayMode(.inline)
        .shopErrorAlert($vm.errorMessage)
        .task {
            vm.onAuthFailure = { session.handleAuthFailure() }
            await vm.load()
        }
    }

    private var agentContextSection: some View {
        Section(header: Text("Ngữ cảnh shop")) {
            Text("Quyền vai trò: \(vm.permissionLine.isEmpty ? "Đang tải" : vm.permissionLine)")
            Text(vm.requireApproval ? "Bài đăng cần duyệt trước." : "Bài đăng không bắt buộc duyệt.")
            Text("Kiến thức shop: \(vm.knowledgeLine.isEmpty ? "Đang tải" : vm.knowledgeLine)")
            if !vm.isStaff {
                Text("Bộ nhớ workspace: \(vm.memoryLine.isEmpty ? "Đang tải" : vm.memoryLine)")
                if vm.healthRows.isEmpty {
                    Text("Kết nối: đang tải").foregroundColor(.secondary)
                }
                ForEach(vm.healthRows) { row in
                    HStack {
                        Text(row.title)
                        Spacer()
                        Text(row.badge).font(.caption).foregroundColor(.secondary)
                    }
                }
            }
        }
    }
}

struct ShopTasksView: View {
    @EnvironmentObject var session: ShopSession
    @StateObject private var vm: ShopTasksViewModel

    init(client: ShopAPIClient, shopId: Int) {
        _vm = StateObject(wrappedValue: ShopTasksViewModel(client: client, shopId: shopId))
    }

    var body: some View {
        ShopNavContainer {
            List {
                if vm.canManage {
                    Section(header: Text("Giao việc")) {
                        TextField("Tiêu đề", text: $vm.title)
                        TextField("Mô tả", text: $vm.detail)
                        Toggle("Có hạn xử lý", isOn: Binding(
                            get: { vm.dueAt != nil },
                            set: { vm.dueAt = $0 ? (vm.dueAt ?? Date()) : nil }
                        ))
                        if vm.dueAt != nil {
                            DatePicker("Hạn xử lý", selection: Binding(get: { vm.dueAt ?? Date() }, set: { vm.dueAt = $0 }), displayedComponents: [.date, .hourAndMinute])
                        }
                        Picker("Agent", selection: $vm.assigneeAgentId) {
                            Text("Chưa giao agent").tag(Optional<Int>.none)
                            ForEach(vm.agents.filter(\.enabled)) { agent in
                                Text(agent.name).tag(Optional(agent.id))
                            }
                        }
                        Button("Tạo việc") { Task { await vm.create() } }
                            .disabled(vm.title.trimmingCharacters(in: .whitespaces).isEmpty)
                    }
                }
                Section {
                    Picker("Lọc", selection: $vm.filter) {
                        Text("Đang mở").tag("open")
                        Text("Quá hạn").tag("overdue")
                        Text("Đã xong").tag("done")
                        Text("Tất cả").tag("all")
                    }
                    .pickerStyle(.segmented)
                }
                Section(header: Text("Công việc")) {
                    if vm.visibleTasks.isEmpty { Text("Không có việc trong mục này.").foregroundColor(.secondary) }
                    ForEach(vm.visibleTasks) { task in
                        VStack(alignment: .leading, spacing: 6) {
                            HStack {
                                Text(task.title).font(.subheadline.weight(.semibold))
                                Spacer()
                                ShopBadge(text: ShopTaskState.label(status: task.status, dueAt: task.dueAt), tone: ShopTaskState.isOverdue(status: task.status, dueAt: task.dueAt) ? .bad : (task.status == "done" ? .ok : .warn))
                            }
                            if !task.detail.isEmpty { Text(task.detail).font(.caption).foregroundColor(.secondary) }
                            if let due = task.dueAt { Text("Hạn: \(due)").font(.caption2).foregroundColor(.secondary) }
                            HStack {
                                Button(task.status == "done" ? "Mở lại" : "Đánh dấu xong") {
                                    Task { await vm.setDone(task, done: task.status != "done") }
                                }
                                if task.assigneeAgentId != nil && task.status != "done" {
                                    Button("Chạy agent") { Task { await vm.runAgent(task) } }
                                }
                            }
                            .font(.footnote)
                        }
                        .padding(.vertical, 4)
                    }
                }
            }
            .navigationTitle("Công việc")
            .navigationBarTitleDisplayMode(.inline)
            .shopCloseButton()
            .refreshable { await vm.load() }
            .shopErrorAlert($vm.errorMessage)
        }
        .navigationViewStyle(.stack)
        .task {
            vm.onAuthFailure = { session.handleAuthFailure() }
            await vm.load()
        }
    }
}

struct ShopCommandView: View {
    @EnvironmentObject var session: ShopSession
    @StateObject private var vm: ShopCommandViewModel

    init(client: ShopAPIClient, shopId: Int) {
        _vm = StateObject(wrappedValue: ShopCommandViewModel(client: client, shopId: shopId))
    }

    var body: some View {
        List {
            Section(footer: Text("Chủ shop chọn agent và giao cùng một nhiệm vụ. Mỗi agent chạy đúng kỹ năng đang gắn. Nana không tự tách một yêu cầu thành nhiều bước và không có supervisor riêng.")) {
                if vm.canManage {
                    TextField("Việc cần đội ngũ làm", text: $vm.mission, axis: .vertical)
                    Toggle("Có hạn xử lý", isOn: Binding(
                        get: { vm.dueAt != nil },
                        set: { vm.dueAt = $0 ? (vm.dueAt ?? Date()) : nil }
                    ))
                    if vm.dueAt != nil {
                        DatePicker("Hạn xử lý", selection: Binding(get: { vm.dueAt ?? Date() }, set: { vm.dueAt = $0 }), displayedComponents: [.date, .hourAndMinute])
                    }
                    ForEach(vm.enabledAgents) { agent in
                        Button {
                            if vm.picked.contains(agent.id) { vm.picked.remove(agent.id) } else { vm.picked.insert(agent.id) }
                        } label: {
                            HStack {
                                VStack(alignment: .leading) {
                                    Text(agent.name).foregroundColor(.primary)
                                    Text(agent.skillName).font(.caption).foregroundColor(.secondary)
                                }
                                Spacer()
                                Image(systemName: vm.picked.contains(agent.id) ? "checkmark.square.fill" : "square")
                            }
                        }
                    }
                    Button("Giao cho đội ngũ") { Task { await vm.assign() } }
                        .disabled(vm.mission.trimmingCharacters(in: .whitespaces).isEmpty || vm.picked.isEmpty)
                } else {
                    Text("Nhân viên xem việc đội ngũ và chạy agent đã được giao.").foregroundColor(.secondary)
                }
                if let note = vm.note { Text(note).font(.footnote) }
            }
            Section(header: Text("Việc đội ngũ đang theo dõi")) {
                if vm.teamTasks.isEmpty { Text("Chưa có việc giao cho agent.").foregroundColor(.secondary) }
                ForEach(vm.teamTasks) { task in
                    VStack(alignment: .leading, spacing: 4) {
                        Text(task.title)
                        Text(ShopTaskState.label(status: task.status, dueAt: task.dueAt)).font(.caption).foregroundColor(.secondary)
                        if task.status != "done" {
                            Button("Chạy agent") { Task { await vm.runAgent(task) } }.font(.footnote)
                        }
                    }
                }
            }
            Section(header: Text("Chờ người duyệt")) {
                if vm.isStaff {
                    Text("Nhân viên không duyệt bài.").foregroundColor(.secondary)
                } else if vm.pendingApprovals.isEmpty {
                    Text("Không có bài chờ duyệt.").foregroundColor(.secondary)
                } else {
                    ForEach(vm.pendingApprovals) { row in Text(row.title) }
                }
            }
        }
        .navigationTitle("Điều phối")
        .navigationBarTitleDisplayMode(.inline)
        .shopErrorAlert($vm.errorMessage)
        .task {
            vm.onAuthFailure = { session.handleAuthFailure() }
            await vm.load()
        }
    }
}
