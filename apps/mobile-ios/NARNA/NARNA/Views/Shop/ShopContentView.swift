//
//  ShopContentView.swift
//  NARNA
//
//  Page & bài đăng: connect a Page, write drafts, publish now or schedule (10 min – 30 days ahead).
//

import SwiftUI

struct ShopContentView: View {
    @EnvironmentObject var session: ShopSession
    @StateObject private var vm: ShopContentViewModel
    @State private var newPost = ""
    @State private var showConnect = false
    @State private var pageId = ""
    @State private var token = ""
    @State private var scheduling: ShopPost?

    init(client: ShopAPIClient, shopId: Int) {
        _vm = StateObject(wrappedValue: ShopContentViewModel(client: client, shopId: shopId))
    }

    var body: some View {
        List {
            if let notice = vm.notice {
                Section { ShopBanner(text: notice, tone: .ok, systemImage: "checkmark.circle.fill") }
            }

            Section(header: Text("Page Facebook")) {
                ForEach(vm.pages) { p in
                    HStack {
                        VStack(alignment: .leading, spacing: 2) {
                            Text(p.name.isEmpty ? p.pageId : p.name)
                            Text("ID \(p.pageId)").font(.caption).foregroundColor(.secondary)
                        }
                        Spacer()
                        ShopBadge(text: p.isConnected ? "Đã kết nối" : "Chờ token", tone: p.isConnected ? .ok : .warn)
                    }
                }
                DisclosureGroup("Kết nối / cập nhật Page", isExpanded: $showConnect) {
                    TextField("Page ID", text: $pageId).keyboardType(.numberPad)
                    SecureField("Page access token (EAAB…)", text: $token)
                        .textInputAutocapitalization(.never).autocorrectionDisabled()
                    Text("Token được mã hóa khi lưu và không bao giờ hiển thị lại.").font(.caption).foregroundColor(.secondary)
                    Button("Kết nối Page") {
                        Task { if await vm.connectPage(pageId: pageId, token: token) { token = ""; showConnect = false; await session.refreshOverview() } }
                    }
                    .disabled(pageId.isEmpty || token.isEmpty)
                }
            }

            Section(header: Text("Soạn bài mới")) {
                TextEditor(text: $newPost).frame(minHeight: 110)
                Button("Lưu nháp") {
                    Task { if await vm.createDraft(newPost) { newPost = "" } }
                }
                .disabled(newPost.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                Text("Mẹo: nhờ Trợ lý NaNa «Soạn bài đăng về …» rồi quay lại đây để duyệt và đăng.").font(.caption).foregroundColor(.secondary)
            }

            Section(header: Text("Bài đăng")) {
                if vm.posts.isEmpty { Text("Chưa có bài viết.").foregroundColor(.secondary) }
                ForEach(vm.posts) { p in
                    VStack(alignment: .leading, spacing: 8) {
                        HStack {
                            ShopBadge(text: ShopFormat.postStatusLabel(p.status), tone: tone(p.status))
                            if p.status == "scheduled", let at = p.scheduledAt {
                                Text("đăng \(display(at))").font(.caption).foregroundColor(.secondary)
                            }
                        }
                        Text(p.message).font(.subheadline)
                        if !p.error.isEmpty { Text(p.error).font(.caption).foregroundColor(.red) }
                        if p.status == "draft" || p.status == "failed" {
                            HStack {
                                Button("Đăng ngay") { Task { await vm.publish(p) } }
                                    .buttonStyle(.borderedProminent).controlSize(.small)
                                Button("Lên lịch…") { scheduling = p }
                                    .buttonStyle(.bordered).controlSize(.small)
                            }
                        }
                    }
                    .padding(.vertical, 4)
                }
            }
        }
        .listStyle(.insetGrouped)
        .navigationTitle("Page & bài đăng")
        .navigationBarTitleDisplayMode(.inline)
        .refreshable { await vm.load() }
        .shopErrorAlert($vm.errorMessage)
        .sheet(item: $scheduling) { post in
            ScheduleSheet(post: post) { date in
                Task { await vm.schedule(post, at: date) }
            }
        }
        .task {
            vm.onAuthFailure = { session.handleAuthFailure() }
            await vm.load()
            if pageId.isEmpty, let awaiting = vm.pages.first(where: { !$0.isConnected }) { pageId = awaiting.pageId }
        }
    }

    private func display(_ iso: String) -> String {
        guard let d = ShopDate.parse(iso) else { return iso }
        return d.formatted(date: .abbreviated, time: .shortened)
    }

    private func tone(_ status: String) -> ShopTone {
        switch status {
        case "published": return .ok
        case "scheduled": return .info
        case "failed": return .bad
        default: return .muted
        }
    }
}

private struct ScheduleSheet: View {
    let post: ShopPost
    let onConfirm: (Date) -> Void
    @Environment(\.dismiss) private var dismiss
    @State private var date = Date().addingTimeInterval(3600)

    @ToolbarContentBuilder
    private var sheetToolbar: some ToolbarContent {
        ToolbarItem(placement: .cancellationAction) { Button("Hủy") { dismiss() } }
        ToolbarItem(placement: .confirmationAction) {
            Button("Lên lịch") { onConfirm(date); dismiss() }
        }
    }

    var body: some View {
        NavigationView {
            Form {
                Section(footer: Text("Facebook chỉ cho lên lịch từ 10 phút đến 30 ngày kể từ bây giờ.")) {
                    DatePicker("Thời gian đăng", selection: $date,
                               in: Date().addingTimeInterval(11 * 60)...Date().addingTimeInterval(30 * 86_400),
                               displayedComponents: [.date, .hourAndMinute])
                }
                Section { Text(post.message).font(.footnote) }
            }
            .navigationTitle("Lên lịch đăng")
            .navigationBarTitleDisplayMode(.inline)
            .toolbarItems { sheetToolbar }
        }
    }
}
