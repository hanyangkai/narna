//
//  ShopAssistantView.swift
//  NARNA
//
//  Trợ lý Nana: the owner's chat with the shop assistant.
//

import SwiftUI

struct ShopAssistantView: View {
    @EnvironmentObject var session: ShopSession
    @StateObject private var vm: ShopAssistantViewModel
    @FocusState private var focused: Bool

    init(client: ShopAPIClient, shopId: Int) {
        _vm = StateObject(wrappedValue: ShopAssistantViewModel(client: client, shopId: shopId))
    }

    var body: some View {
        ShopNavContainer {
            VStack(spacing: 0) {
                ScrollViewReader { proxy in
                    ScrollView {
                        LazyVStack(spacing: 10) {
                            if vm.messages.isEmpty && !vm.isSending {
                                VStack(spacing: 8) {
                                    Text("Xin chào! Mình là Nana 👋").font(.title3.weight(.semibold))
                                    Text("Mình giúp bạn chạy shop: xem đơn, soạn bài đăng, đọc số liệu quảng cáo, cập nhật giá và FAQ.")
                                        .font(.subheadline).foregroundColor(.secondary).multilineTextAlignment(.center)
                                }
                                .padding(.top, 40).padding(.horizontal, 24)
                            }
                            ForEach(vm.messages) { m in
                                bubble(m).id(m.id)
                            }
                            if vm.isSending {
                                HStack { ProgressView(); Text("Nana đang trả lời…").font(.footnote).foregroundColor(.secondary); Spacer() }
                                    .padding(.horizontal, 16)
                                    .id("typing")
                            }
                        }
                        .padding(.vertical, 12)
                    }
                    .onChange(of: vm.messages.count) { _ in
                        if let last = vm.messages.last { withAnimation { proxy.scrollTo(last.id, anchor: .bottom) } }
                    }
                }

                ScrollView(.horizontal, showsIndicators: false) {
                    HStack(spacing: 8) {
                        ForEach(ShopAssistantViewModel.suggestions, id: \.self) { s in
                            Button(s) { Task { await vm.send(s) } }
                                .font(.footnote)
                                .padding(.horizontal, 12).padding(.vertical, 7)
                                .background(Color(.secondarySystemGroupedBackground))
                                .clipShape(Capsule())
                                .disabled(vm.isSending)
                        }
                    }
                    .padding(.horizontal, 12).padding(.vertical, 6)
                }

                HStack(spacing: 8) {
                    TextField("Hỏi Nana về shop của bạn…", text: $vm.draft, axis: .vertical)
                        .lineLimit(1...4)
                        .focused($focused)
                        .padding(10)
                        .background(Color(.secondarySystemGroupedBackground))
                        .cornerRadius(18)
                        .submitLabel(.send)
                        .onSubmit { Task { await vm.send() } }
                    Button {
                        Task { await vm.send() }
                    } label: {
                        Image(systemName: "arrow.up.circle.fill").font(.system(size: 32))
                    }
                    .disabled(vm.draft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty || vm.isSending)
                    .accessibilityLabel("Gửi")
                }
                .padding(.horizontal, 12).padding(.vertical, 8)
            }
            .background(Color(.systemGroupedBackground).ignoresSafeArea())
            .navigationTitle("Trợ lý Nana")
            .navigationBarTitleDisplayMode(.inline)
            .shopCloseButton()
            .shopErrorAlert($vm.errorMessage)
        }
        .navigationViewStyle(.stack)
        .task {
            vm.onAuthFailure = { session.handleAuthFailure() }
            await vm.load()
        }
    }

    private func bubble(_ m: ShopChatMessage) -> some View {
        HStack {
            if m.isOwner { Spacer(minLength: 48) }
            Text(m.text)
                .padding(.horizontal, 14).padding(.vertical, 10)
                .background(m.isOwner ? Color.accentColor : Color(.secondarySystemGroupedBackground))
                .foregroundColor(m.isOwner ? .white : .primary)
                .cornerRadius(18)
                .textSelection(.enabled)
            if !m.isOwner { Spacer(minLength: 48) }
        }
        .padding(.horizontal, 12)
    }
}
