//
//  ShopInboxView.swift
//  NARNA
//
//  Inbox & bình luận: threads, human takeover toggle, manual reply, comment-to-DM log.
//

import SwiftUI

struct ShopInboxView: View {
    @EnvironmentObject var session: ShopSession
    @StateObject private var vm: ShopInboxViewModel
    @State private var segment = 0

    init(client: ShopAPIClient, shopId: Int) {
        _vm = StateObject(wrappedValue: ShopInboxViewModel(client: client, shopId: shopId))
    }

    var body: some View {
        NavigationView {
            VStack(spacing: 0) {
                Picker("", selection: $segment) {
                    Text("Tin nhắn").tag(0)
                    Text("Bình luận").tag(1)
                }
                .pickerStyle(.segmented)
                .padding(12)

                if segment == 0 {
                    conversationList
                } else {
                    commentList
                }
            }
            .background(Color(.systemGroupedBackground).ignoresSafeArea())
            .navigationTitle("Inbox")
            .navigationBarTitleDisplayMode(.inline)
            .shopCloseButton()
            .toolbarItems {
                ToolbarItem(placement: .navigationBarTrailing) {
                    if segment == 0 {
                        Menu {
                            Picker("Lọc", selection: $vm.filter) {
                                Text("Tất cả").tag(ShopInboxViewModel.Filter.all)
                                Text("Cần người xử lý").tag(ShopInboxViewModel.Filter.needsHuman)
                            }
                        } label: {
                            Image(systemName: vm.filter == .all ? "line.3.horizontal.decrease.circle" : "line.3.horizontal.decrease.circle.fill")
                        }
                    }
                }
            }
            .shopErrorAlert($vm.errorMessage)
        }
        .navigationViewStyle(.stack)
        .task {
            vm.onAuthFailure = { session.handleAuthFailure() }
            await vm.loadConversations()
            await vm.loadComments()
        }
        .onChange(of: vm.filter) { _ in Task { await vm.loadConversations() } }
    }

    private var conversationList: some View {
        List {
            if vm.conversations.isEmpty && !vm.isLoading {
                Text(vm.filter == .needsHuman ? "Không có hội thoại nào cần người xử lý." : "Chưa có hội thoại. Khi khách nhắn Page, hội thoại sẽ hiện ở đây.")
                    .font(.subheadline).foregroundColor(.secondary)
            }
            ForEach(vm.conversations) { c in
                NavigationLink(destination: ShopThreadView(vm: vm, conversation: c)) {
                    VStack(alignment: .leading, spacing: 4) {
                        HStack {
                            Text(c.displayName).font(.headline)
                            if c.needsHuman { ShopBadge(text: "Cần người", tone: .warn) }
                            else if c.botPaused { ShopBadge(text: "Bạn đang chat", tone: .info) }
                            Spacer()
                            Text(ShopFormat.relativeTime(c.lastMessageAt)).font(.caption2).foregroundColor(.secondary)
                        }
                        Text(c.lastText ?? "").font(.subheadline).foregroundColor(.secondary).lineLimit(2)
                    }
                    .padding(.vertical, 2)
                }
            }
        }
        .listStyle(.insetGrouped)
        .refreshable { await vm.loadConversations() }
    }

    private var commentList: some View {
        List {
            Section(footer: Text("Khi khách bình luận hỏi giá, NaNa trả lời công khai và gửi tin nhắn riêng kèm thông tin. Spam bị lọc và tuân thủ hạn mức.")) {
                if vm.comments.isEmpty { Text("Chưa có bình luận nào.").foregroundColor(.secondary) }
                ForEach(vm.comments) { c in
                    VStack(alignment: .leading, spacing: 6) {
                        HStack {
                            Text(c.fromName.isEmpty ? "Khách" : c.fromName).font(.headline)
                            Spacer()
                            ShopBadge(text: ShopFormat.commentStatusLabel(c.status), tone: tone(c.status))
                        }
                        Text(c.message).font(.subheadline)
                        if c.dmSent {
                            Text("Tin nhắn riêng: \(c.dmText)").font(.caption).foregroundColor(.secondary).lineLimit(4)
                        }
                        if !c.note.isEmpty { Text(c.note).font(.caption2).foregroundColor(.secondary) }
                    }
                    .padding(.vertical, 2)
                }
            }
        }
        .listStyle(.insetGrouped)
        .refreshable { await vm.loadComments() }
    }

    private func tone(_ status: String) -> ShopTone {
        switch status {
        case "replied": return .ok
        case "needs_human", "skipped_spam": return .warn
        case "skipped_quota", "error": return .bad
        default: return .muted
        }
    }
}

struct ShopThreadView: View {
    @ObservedObject var vm: ShopInboxViewModel
    let conversation: ShopConversation
    @State private var reply = ""

    private var loaded: ShopThread? {
        vm.thread?.conversation.id == conversation.id ? vm.thread : nil
    }

    var body: some View {
        VStack(spacing: 0) {
            if let thread = loaded {
                if let reason = thread.conversation.needsHuman ? thread.conversation.handoffReason : nil, !reason.isEmpty {
                    ShopBanner(text: "Bot đã dừng: \(reason)", tone: .warn, systemImage: "hand.raised.fill").padding(12)
                }
                ScrollViewReader { proxy in
                    ScrollView {
                        LazyVStack(spacing: 8) {
                            ForEach(thread.messages) { m in
                                bubble(m).id(m.id)
                            }
                        }
                        .padding(12)
                    }
                    .onChange(of: thread.messages.count) { _ in
                        if let last = thread.messages.last { proxy.scrollTo(last.id, anchor: .bottom) }
                    }
                }
                HStack(spacing: 8) {
                    TextField("Trả lời khách (bot sẽ tạm dừng)…", text: $reply, axis: .vertical)
                        .lineLimit(1...4)
                        .padding(10)
                        .background(Color(.secondarySystemGroupedBackground))
                        .cornerRadius(18)
                    Button {
                        let text = reply
                        Task { if await vm.sendReply(text) { reply = "" } }
                    } label: {
                        Image(systemName: "paperplane.circle.fill").font(.system(size: 32))
                    }
                    .disabled(reply.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty || vm.isSending)
                    .accessibilityLabel("Gửi trả lời")
                }
                .padding(.horizontal, 12).padding(.vertical, 8)
            } else {
                Spacer()
                ProgressView()
                Spacer()
            }
        }
        .background(Color(.systemGroupedBackground).ignoresSafeArea())
        .navigationTitle(conversation.displayName)
        .navigationBarTitleDisplayMode(.inline)
        .toolbarItems {
            ToolbarItem(placement: .navigationBarTrailing) {
                Toggle("Tự trả lời", isOn: Binding(
                    get: { loaded?.conversation.botPaused ?? conversation.botPaused },
                    set: { v in Task { await vm.setTakeover(v) } }
                ))
                .toggleStyle(.switch)
                .labelsHidden()
                .accessibilityLabel("Tự trả lời, tắt bot")
            }
        }
        .task { await vm.open(conversation) }
    }

    private func bubble(_ m: ShopThreadMessage) -> some View {
        let isCustomer = m.role == "customer"
        return VStack(alignment: isCustomer ? .leading : .trailing, spacing: 2) {
            Text(m.role == "customer" ? "Khách" : (m.role == "bot" ? "NaNa bot" : "Bạn"))
                .font(.caption2).foregroundColor(.secondary)
            Text(m.text)
                .padding(.horizontal, 12).padding(.vertical, 8)
                .background(isCustomer ? Color(.secondarySystemGroupedBackground) : (m.role == "owner" ? Color.accentColor : Color.teal.opacity(0.35)))
                .foregroundColor(m.role == "owner" ? .white : .primary)
                .cornerRadius(16)
                .textSelection(.enabled)
        }
        .frame(maxWidth: .infinity, alignment: isCustomer ? .leading : .trailing)
    }
}
