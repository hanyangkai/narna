//
//  ShopModuleViews.swift
//  NARNA
//
//  Seller-web pages opened from Thêm. Each screen reads the same /v1/shop route as the web app.
//

import SwiftUI

struct ShopModuleView: View {
    @EnvironmentObject var session: ShopSession
    @StateObject private var vm: ShopModuleViewModel

    init(client: ShopAPIClient, shopId: Int, page: ShopModulePage) {
        _vm = StateObject(wrappedValue: ShopModuleViewModel(client: client, shopId: shopId, page: page))
    }

    var body: some View {
        List {
            if vm.canCreate {
                Section(header: Text("Thêm")) {
                    TextField(createPlaceholder, text: $vm.draft)
                    if vm.page.id == "members" {
                        TextField("Email", text: $vm.emailDraft)
                            .keyboardType(.emailAddress)
                            .textInputAutocapitalization(.never)
                    }
                    Button("Lưu") { Task { await vm.createFromDraft() } }
                        .disabled(vm.draft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                }
            }
            if vm.page.id == "workspace", vm.role == "owner" {
                Section(header: Text("Đổi tên shop")) {
                    TextField("Tên shop", text: $vm.draft)
                    Button("Lưu tên") { Task { await vm.renameShop() } }
                }
            }
            if vm.page.id == "security", vm.role == "owner" {
                Section {
                    Toggle("Duyệt bài trước khi đăng", isOn: Binding(
                        get: { vm.requireApproval },
                        set: { value in Task { await vm.setApprovalRequired(value) } }
                    ))
                }
            }
            if vm.page.id == "approvals", vm.canManage {
                Section(header: Text("Ghi chú duyệt")) {
                    TextField("Ghi chú, nếu có", text: $vm.draft)
                }
            }
            if let note = vm.note {
                Section { Text(note).foregroundColor(.secondary) }
            }
            ForEach(vm.sections) { section in
                Section(header: Text(section.title)) {
                    if section.rows.isEmpty {
                        Text("Chưa có dữ liệu.").foregroundColor(.secondary)
                    }
                    ForEach(section.rows) { row in
                        moduleRow(row, section: section)
                    }
                }
            }
        }
        .navigationTitle(vm.page.label)
        .navigationBarTitleDisplayMode(.inline)
        .overlay { if vm.isLoading && vm.sections.isEmpty { ProgressView() } }
        .shopErrorAlert($vm.errorMessage)
        .task {
            vm.onAuthFailure = { session.handleAuthFailure() }
            await vm.load()
        }
        .refreshable { await vm.load() }
    }

    private var createPlaceholder: String {
        switch vm.page.id {
        case "members": return "Tên thành viên"
        case "automations": return "Tên luồng việc"
        case "documents": return "Tiêu đề tài liệu"
        case "social": return "Nội dung bài đăng"
        case "company_ceo": return "Mục tiêu cho AI CEO"
        case "helpers": return "Việc giao cho agent phụ"
        default: return "Tên"
        }
    }

    @ViewBuilder
    private func moduleRow(_ row: ShopModuleRow, section: ShopModuleSection) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack {
                Text(row.title)
                Spacer()
                if !row.badge.isEmpty {
                    Text(row.badge).font(.caption).foregroundColor(.secondary)
                }
            }
            if !row.detail.isEmpty {
                Text(row.detail).font(.caption).foregroundColor(.secondary)
            }
            if vm.page.id == "approvals", row.badge == "pending", vm.canManage {
                HStack {
                    Button("Duyệt") { Task { await vm.decide(approvalId: row.id, approved: true) } }
                    Button("Từ chối", role: .destructive) { Task { await vm.decide(approvalId: row.id, approved: false) } }
                }
                .buttonStyle(.borderless)
            }
            if vm.page.id == "skills", vm.canManage, section.id == "skills" {
                Toggle("Đang bật", isOn: Binding(
                    get: { vm.skillEnabled[row.id] ?? true },
                    set: { value in Task { await vm.toggleSkill(key: row.id, enabled: value) } }
                ))
            }
            if vm.page.id == "automations", vm.canManage, section.id == "automations" {
                Toggle("Đang bật", isOn: Binding(
                    get: { row.badge != "Tắt" },
                    set: { value in Task { await vm.toggleAutomation(id: row.id, enabled: value) } }
                ))
            }
            if vm.page.id == "notifications" {
                Button("Đánh dấu đã đọc") { Task { await vm.markRead(notificationId: row.id) } }
                    .buttonStyle(.borderless)
            }
            if vm.page.id == "inventory", vm.canManage, section.id == "products" {
                HStack {
                    Button("Nhập 1") { Task { await vm.adjustStock(product: row.title, delta: 1) } }
                    Button("Xuất 1") { Task { await vm.adjustStock(product: row.title, delta: -1) } }
                }
                .buttonStyle(.borderless)
            }
            if vm.page.id == "company", vm.canManage, row.badge == "deployable" {
                Button("Triển khai") { Task { await vm.deployCompany(templateId: row.id) } }
                    .buttonStyle(.borderless)
            }
            if vm.page.id == "helpers", vm.canManage, section.id == "templates" {
                Button("Thuê") { Task { await vm.hireHelper(templateId: row.id) } }
                    .buttonStyle(.borderless)
            }
        }
        .padding(.vertical, 2)
    }
}
