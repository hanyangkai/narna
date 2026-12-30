//
//  ShopMainView.swift
//  NARNA
//
//  Five bottom tabs, the same menu as the web workspace: Chat, Việc, Đội AI, Bán hàng, Cài đặt.
//  Every screen the app had before still has a place (see ShopModuleCatalog.tabOfPage).
//

import SwiftUI
import WidgetKit

struct ShopMainView: View {
    @EnvironmentObject var session: ShopSession
    @State private var tab = ShopModuleCatalog.Tab.chat
    @State private var role = "owner"
    @State private var pendingApprovals = 0

    var body: some View {
        if let shop = session.current {
            TabView(selection: $tab) {
                ShopAssistantView(client: session.client, shopId: shop.id)
                    .tabItem { Label("Chat", systemImage: "bubble.left.and.bubble.right.fill") }
                    .tag(ShopModuleCatalog.Tab.chat)

                ShopWorkTab(shopId: shop.id, role: role, pendingApprovals: pendingApprovals)
                    .tabItem { Label("Việc", systemImage: "checklist") }
                    .badge(pendingApprovals)
                    .tag(ShopModuleCatalog.Tab.work)

                ShopAgentsView(client: session.client, shopId: shop.id)
                    .tabItem { Label("Đội AI", systemImage: "person.2.fill") }
                    .tag(ShopModuleCatalog.Tab.team)

                ShopSalesTab(shopId: shop.id, role: role)
                    .tabItem { Label("Bán hàng", systemImage: "bag.fill") }
                    .badge((session.overview?.needsHuman ?? 0) + (session.overview?.newOrders ?? 0))
                    .tag(ShopModuleCatalog.Tab.sales)

                ShopSettingsTab(shopId: shop.id, role: role)
                    .tabItem { Label("Cài đặt", systemImage: "gearshape.fill") }
                    .tag(ShopModuleCatalog.Tab.settings)
            }
            .id(shop.id)
            .task(id: shop.id) { await loadRole(shopId: shop.id) }
            .onAppear { openAskedTab() }
            .onChange(of: session.askedTab) { _ in openAskedTab() }
        }
    }

    private func openAskedTab() {
        guard let asked = session.askedTab else { return }
        tab = asked
        session.askedTab = nil
    }

    private func loadRole(shopId: Int) async {
        if let info = try? await session.client.session(shopId: shopId) {
            role = info.role
        }
        await session.refreshOverview()
        if role != "staff", let rows = try? await session.client.approvals(shopId: shopId) {
            pendingApprovals = rows.filter { $0.status == "pending" }.count
        } else {
            pendingApprovals = 0
        }
        WidgetCenter.shared.reloadTimelines(ofKind: "today")
    }
}

/// Module pages of one tab, as list sections.
struct ShopModuleSections: View {
    @EnvironmentObject var session: ShopSession
    let shopId: Int
    let role: String
    let tab: ShopModuleCatalog.Tab
    var skip: Set<String> = []

    var body: some View {
        ForEach(ShopModuleCatalog.sections(role: role, tab: tab), id: \.0) { section, pages in
            let shown = pages.filter { !skip.contains($0.id) }
            if !shown.isEmpty {
                Section(header: Text(section)) {
                    ForEach(shown) { page in
                        NavigationLink(destination: ShopModuleView(client: session.client, shopId: shopId, page: page).shopPushed()) {
                            Text(page.label)
                        }
                    }
                }
            }
        }
    }
}

// MARK: Việc

struct ShopWorkTab: View {
    @EnvironmentObject var session: ShopSession
    let shopId: Int
    let role: String
    let pendingApprovals: Int

    var body: some View {
        NavigationView {
            List {
                Section {
                    if role != "staff", let page = ShopModuleCatalog.page("approvals", role: role) {
                        NavigationLink(destination: ShopModuleView(client: session.client, shopId: shopId, page: page).shopPushed()) {
                            row("Cần duyệt", systemImage: "checkmark.seal.fill", count: pendingApprovals)
                        }
                    }
                    NavigationLink(destination: ShopTasksView(client: session.client, shopId: shopId).shopPushed()) {
                        row("Công việc", systemImage: "checklist", count: 0)
                    }
                }
                ShopModuleSections(shopId: shopId, role: role, tab: .work, skip: ["approvals"])
            }
            .listStyle(.insetGrouped)
            .navigationTitle("Việc")
            .shopCloseButton()
            .refreshable { await session.refreshOverview() }
        }
        .navigationViewStyle(.stack)
    }

    private func row(_ title: String, systemImage: String, count: Int) -> some View {
        HStack {
            Label(title, systemImage: systemImage)
            Spacer()
            if count > 0 { ShopBadge(text: "\(count)", tone: .warn) }
        }
    }
}

// MARK: Bán hàng

struct ShopSalesTab: View {
    @EnvironmentObject var session: ShopSession
    let shopId: Int
    let role: String

    /// App Store edition: a paid-plan screen is only listed when the shop's plan already includes it,
    /// so the app never points a free user at something they would have to buy elsewhere.
    private func showFeature(_ feature: KeyPath<ShopPlanFeatures, Bool>) -> Bool {
        guard AppEdition.appStoreShopOnly else { return true }
        return session.overview?.plan.features[keyPath: feature] ?? false
    }

    var body: some View {
        NavigationView {
            List {
                if let o = session.overview {
                    Section {
                        HStack(spacing: 10) {
                            stat("Đơn hôm nay", o.todayOrders)
                            stat("Đơn mới", o.newOrders)
                            stat("Cần người", o.needsHuman)
                        }
                        .listRowInsets(EdgeInsets(top: 8, leading: 8, bottom: 8, trailing: 8))
                    }
                }
                Section(header: Text("Hằng ngày")) {
                    link("Tổng quan", "chart.bar.fill") { ShopOverviewView(client: session.client, shopId: shopId) }
                    link("Hộp thư", "tray.full.fill", count: session.overview?.needsHuman ?? 0) {
                        ShopInboxView(client: session.client, shopId: shopId)
                    }
                    link("Đơn hàng", "shippingbox.fill", count: session.overview?.newOrders ?? 0) {
                        ShopOrdersView(client: session.client, shopId: shopId)
                    }
                    if role != "staff" {
                        link("Page & bài đăng", "megaphone.fill") { ShopContentView(client: session.client, shopId: shopId) }
                    }
                    if role != "staff", showFeature(\.ads) {
                        link("Quảng cáo FB", "target") { ShopAdsView(client: session.client, shopId: shopId) }
                    }
                }
                ShopModuleSections(shopId: shopId, role: role, tab: .sales, skip: ["inbox"])
            }
            .listStyle(.insetGrouped)
            .navigationTitle(session.current?.name ?? "Bán hàng")
            .shopCloseButton()
            .refreshable { await session.refreshOverview() }
        }
        .navigationViewStyle(.stack)
    }

    private func stat(_ title: String, _ value: Int) -> some View {
        VStack(spacing: 2) {
            Text("\(value)").font(.system(size: 22, weight: .bold, design: .rounded))
            Text(title).font(.caption2).foregroundColor(.secondary).lineLimit(1).minimumScaleFactor(0.8)
        }
        .frame(maxWidth: .infinity)
        .padding(.vertical, 8)
        .background(Color(.tertiarySystemGroupedBackground))
        .cornerRadius(12)
    }

    private func link<D: View>(_ title: String, _ icon: String, count: Int = 0, @ViewBuilder destination: () -> D) -> some View {
        NavigationLink(destination: destination().shopPushed()) {
            HStack {
                Label(title, systemImage: icon)
                Spacer()
                if count > 0 { ShopBadge(text: "\(count)", tone: .warn) }
            }
        }
    }
}

// MARK: Cài đặt

struct ShopSettingsTab: View {
    @EnvironmentObject var session: ShopSession
    let shopId: Int
    let role: String
    @State private var confirmSignOut = false
    @State private var confirmDelete = false

    private func showFeature(_ feature: KeyPath<ShopPlanFeatures, Bool>) -> Bool {
        guard AppEdition.appStoreShopOnly else { return true }
        return session.overview?.plan.features[keyPath: feature] ?? false
    }

    var body: some View {
        NavigationView {
            List {
                if let shop = session.current {
                    Section(header: Text("Shop")) {
                        NavigationLink(destination: ShopKnowledgeView(client: session.client, shopId: shopId).shopPushed()) {
                            Label("Kiến thức shop", systemImage: "books.vertical.fill")
                        }
                        if role != "staff", showFeature(\.addons) {
                            NavigationLink(destination: ShopAddonsView(client: session.client, shopId: shopId).shopPushed()) {
                                Label("Tiện ích mở rộng", systemImage: "puzzlepiece.extension.fill")
                            }
                        }
                        if role == "owner" {
                            NavigationLink(destination: ShopBillingView(client: session.client, shopId: shopId).shopPushed()) {
                                Label(AppEdition.appStoreShopOnly ? "Gói & hạn mức" : "Gói dịch vụ", systemImage: "gauge")
                            }
                        }
                    }

                    ShopModuleSections(shopId: shopId, role: role, tab: .settings)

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
            }
            .listStyle(.insetGrouped)
            .navigationTitle("Cài đặt")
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
        .navigationViewStyle(.stack)
    }
}
