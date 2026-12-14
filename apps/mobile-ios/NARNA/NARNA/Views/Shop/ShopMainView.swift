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
    @State private var confirmSignOut = false

    var body: some View {
        NavigationView {
            if let shop = session.current {
                List {
                    Section(header: Text("Quản lý shop")) {
                        NavigationLink(destination: ShopContentView(client: session.client, shopId: shop.id)) {
                            Label("Page & bài đăng", systemImage: "megaphone.fill")
                        }
                        NavigationLink(destination: ShopAdsView(client: session.client, shopId: shop.id)) {
                            Label("Quảng cáo FB", systemImage: "target")
                        }
                        NavigationLink(destination: ShopKnowledgeView(client: session.client, shopId: shop.id)) {
                            Label("Kiến thức Shop", systemImage: "books.vertical.fill")
                        }
                        NavigationLink(destination: ShopAddonsView(client: session.client, shopId: shop.id)) {
                            Label("Tiện ích mở rộng", systemImage: "puzzlepiece.extension.fill")
                        }
                        NavigationLink(destination: ShopBillingView(client: session.client, shopId: shop.id)) {
                            Label("Gói dịch vụ", systemImage: "creditcard.fill")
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
                }
                .navigationTitle("Thêm")
                .shopCloseButton()
                .confirmationDialog("Đăng xuất khỏi Nana Shop?", isPresented: $confirmSignOut, titleVisibility: .visible) {
                    Button("Đăng xuất", role: .destructive) { session.signOut() }
                    Button("Hủy", role: .cancel) {}
                }
            }
        }
        .navigationViewStyle(.stack)
    }
}
