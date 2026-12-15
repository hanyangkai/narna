//
//  ShopMainView.swift
//  NARNA
//
//  Five bottom tabs (Trợ lý, Tổng quan, Inbox, Đơn hàng, Thêm) + a "Thêm" list for the rest, so the
//  iPhone never falls back to the system "More" overflow tab.
//

import SwiftUI

struct ShopMainView: View {
    @EnvironmentObject var session: ShopSession
    @State private var tab = 0

    var body: some View {
        if let shop = session.current {
            TabView(selection: $tab) {
                ShopAssistantView(client: session.client, shopId: shop.id)
                    .tabItem { Label("Trợ lý Nana", systemImage: "sparkles") }
                    .tag(0)

                ShopOverviewView(client: session.client, shopId: shop.id)
                    .tabItem { Label("Tổng quan", systemImage: "chart.bar.fill") }
                    .tag(1)

                ShopInboxView(client: session.client, shopId: shop.id)
                    .tabItem { Label("Inbox", systemImage: "tray.full.fill") }
                    .badge(session.overview?.needsHuman ?? 0)
                    .tag(2)

                ShopOrdersView(client: session.client, shopId: shop.id)
                    .tabItem { Label("Đơn hàng", systemImage: "shippingbox.fill") }
                    .badge(session.overview?.newOrders ?? 0)
                    .tag(3)

                ShopMoreView()
                    .tabItem { Label("Thêm", systemImage: "ellipsis.circle.fill") }
                    .tag(4)
            }
            .id(shop.id)
        }
    }
}

struct ShopMoreView: View {
    @EnvironmentObject var session: ShopSession

    /// App Store edition: a paid-plan screen is only listed when the shop's plan already includes it,
    /// so the app never points a free user at something they would have to buy elsewhere.
    private func showFeature(_ feature: KeyPath<ShopPlanFeatures, Bool>) -> Bool {
        guard AppEdition.appStoreShopOnly else { return true }
        return session.overview?.plan.features[keyPath: feature] ?? false
    }
    @State private var confirmSignOut = false
    @State private var confirmDelete = false

    var body: some View {
        NavigationView {
            if let shop = session.current {
                List {
                    Section(header: Text("Quản lý shop")) {
                        NavigationLink(destination: ShopContentView(client: session.client, shopId: shop.id)) {
                            Label("Page & bài đăng", systemImage: "megaphone.fill")
                        }
                        if showFeature(\.ads) {
                            NavigationLink(destination: ShopAdsView(client: session.client, shopId: shop.id)) {
                                Label("Quảng cáo FB", systemImage: "target")
                            }
                        }
                        NavigationLink(destination: ShopKnowledgeView(client: session.client, shopId: shop.id)) {
                            Label("Kiến thức Shop", systemImage: "books.vertical.fill")
                        }
                        if showFeature(\.addons) {
                            NavigationLink(destination: ShopAddonsView(client: session.client, shopId: shop.id)) {
                                Label("Tiện ích mở rộng", systemImage: "puzzlepiece.extension.fill")
                            }
                        }
                        NavigationLink(destination: ShopBillingView(client: session.client, shopId: shop.id)) {
                            Label(AppEdition.appStoreShopOnly ? "Gói & hạn mức" : "Gói dịch vụ", systemImage: "gauge")
                        }
                    }

                    if session.shops.count > 1 {
                        Section(header: Text("Chuyển shop")) {
                            ForEach(session.shops) { s in
                                Button {
                                    Task { await session.select(s) }
                                } label: {
                                    HStack {
                                        Text(s.name).foregroundColor(.primary)
                                        Spacer()
                                        if s.id == shop.id { Image(systemName: "checkmark").foregroundColor(.accentColor) }
                                    }
                                }
                            }
                        }
                    }

                    Section(header: Text("Tài khoản")) {
                        HStack {
                            Text("Shop hiện tại")
                            Spacer()
                            Text(shop.name).foregroundColor(.secondary)
                        }
                        HStack {
                            Text("Gói")
                            Spacer()
                            Text(shop.planName).foregroundColor(.secondary)
                        }
                        Link(destination: URL(string: "https://narna.org/data-deletion")!) {
                            Label("Xóa dữ liệu & quyền riêng tư", systemImage: "hand.raised.fill")
                        }
                        Button("Đăng xuất Nana Shop", role: .destructive) { confirmSignOut = true }
                    }

                    Section(footer: Text("Xoá vĩnh viễn tài khoản, mọi shop, hội thoại, đơn hàng và kết nối Page của bạn. Không thể hoàn tác.")) {
                        Button(role: .destructive) { confirmDelete = true } label: {
                            HStack {
                                Label("Xoá tài khoản", systemImage: "trash")
                                if session.isBusy { Spacer(); ProgressView() }
                            }
                        }
                        .disabled(session.isBusy)
                        if let error = session.errorMessage {
                            Text(error).font(.footnote).foregroundColor(.red)
                        }
                    }
                }
                .navigationTitle("Thêm")
                .shopCloseButton()
                .confirmationDialog("Đăng xuất khỏi Nana Shop?", isPresented: $confirmSignOut, titleVisibility: .visible) {
                    Button("Đăng xuất", role: .destructive) { session.signOut() }
                    Button("Hủy", role: .cancel) {}
                }
                .confirmationDialog("Xoá vĩnh viễn tài khoản?", isPresented: $confirmDelete, titleVisibility: .visible) {
                    Button("Xoá tài khoản", role: .destructive) { Task { await session.deleteAccount() } }
                    Button("Hủy", role: .cancel) {}
                } message: {
                    Text("Tài khoản, tất cả shop và dữ liệu sẽ bị xoá khỏi máy chủ Nana.")
                }
            }
        }
        .navigationViewStyle(.stack)
    }
}
