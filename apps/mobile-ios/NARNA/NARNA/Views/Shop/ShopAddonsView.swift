//
//  ShopAddonsView.swift
//  NARNA
//
//  Tiện ích mở rộng: optional add-ons. Facebook works on its own; Telegram alerts are an add-on.
//

import SwiftUI

struct ShopAddonsView: View {
    @EnvironmentObject var session: ShopSession
    @StateObject private var vm: ShopAddonsViewModel

    init(client: ShopAPIClient, shopId: Int) {
        _vm = StateObject(wrappedValue: ShopAddonsViewModel(client: client, shopId: shopId))
    }

    var body: some View {
        ScrollView {
            VStack(spacing: 14) {
                ShopBanner(text: "Tiện ích là tùy chọn. Messenger, bình luận, bài đăng và quảng cáo hoạt động độc lập, không cần Telegram hay ứng dụng bên thứ ba.")
                if let notice = vm.notice { ShopBanner(text: notice, tone: .ok, systemImage: "checkmark.circle.fill") }
                ForEach(vm.addons) { addon in
                    AddonCard(vm: vm, addon: addon)
                        .id("\(addon.key)-\(addon.enabled)-\(addon.configured)")
                }
            }
            .padding(16)
        }
        .background(Color(.systemGroupedBackground).ignoresSafeArea())
        .navigationTitle("Tiện ích mở rộng")
        .navigationBarTitleDisplayMode(.inline)
        .refreshable { await vm.load() }
        .shopErrorAlert($vm.errorMessage)
        .task {
            vm.onAuthFailure = { session.handleAuthFailure() }
            await vm.load()
        }
    }
}

private struct AddonCard: View {
    @ObservedObject var vm: ShopAddonsViewModel
    let addon: ShopAddon
    @State private var config: [String: String]

    init(vm: ShopAddonsViewModel, addon: ShopAddon) {
        self.vm = vm
        self.addon = addon
        _config = State(initialValue: addon.config)
    }

    var body: some View {
        ShopCard(title: addon.title) {
            HStack {
                Text(addon.description).font(.footnote).foregroundColor(.secondary)
                Spacer(minLength: 8)
                if !addon.implemented { ShopBadge(text: "Sắp ra mắt", tone: .muted) }
                else { ShopBadge(text: addon.enabled ? "Đang bật" : "Đang tắt", tone: addon.enabled ? .ok : .muted) }
            }
            ForEach(addon.configFields, id: \.name) { f in
                Group {
                    if f.secret {
                        SecureField(f.label, text: binding(f.name))
                    } else {
                        TextField(f.label, text: binding(f.name))
                    }
                }
                .textInputAutocapitalization(.never)
                .autocorrectionDisabled()
                .textFieldStyle(.roundedBorder)
                .disabled(!addon.implemented)
            }
            if addon.implemented {
                HStack {
                    Button(addon.enabled ? "Lưu cấu hình" : "Lưu & bật") {
                        Task { await vm.save(addon, enabled: true, config: config) }
                    }
                    .buttonStyle(.borderedProminent).controlSize(.small)
                    if addon.enabled {
                        Button("Gửi thử") { Task { await vm.sendTest(addon) } }
                            .buttonStyle(.bordered).controlSize(.small)
                        Button("Tắt", role: .destructive) { Task { await vm.save(addon, enabled: false, config: nil) } }
                            .buttonStyle(.bordered).controlSize(.small)
                    }
                }
            } else {
                Text("Cấu hình sẽ khả dụng khi tiện ích được phát hành.").font(.caption).foregroundColor(.secondary)
            }
        }
    }

    private func binding(_ key: String) -> Binding<String> {
        Binding(get: { config[key] ?? "" }, set: { config[key] = $0 })
    }
}
