//
//  ShopOverviewView.swift
//  NARNA
//
//  Tổng quan: quota bar, today's orders, conversations needing a human, Page / Ad account status.
//

import SwiftUI

struct ShopOverviewView: View {
    @EnvironmentObject var session: ShopSession
    @StateObject private var vm: ShopOverviewViewModel

    init(client: ShopAPIClient, shopId: Int) {
        _vm = StateObject(wrappedValue: ShopOverviewViewModel(client: client, shopId: shopId))
    }

    var body: some View {
        NavigationView {
            ScrollView {
                VStack(spacing: 14) {
                    if let ov = session.overview {
                        quotaCard(ov)
                        HStack(spacing: 14) {
                            statCard(title: "Đơn hôm nay", value: ov.todayOrders, caption: "\(ov.newOrders) đơn mới chờ xác nhận", alert: false)
                            statCard(title: "Cần người xử lý", value: ov.needsHuman, caption: "Bot đã tạm dừng & chuyển cho bạn", alert: ov.needsHuman > 0)
                        }
                        connectionCard(ov)
                        servicesCard
                    } else {
                        ProgressView().padding(.top, 60)
                    }
                }
                .padding(16)
            }
            .background(Color(.systemGroupedBackground).ignoresSafeArea())
            .navigationTitle(session.current?.name ?? "Tổng quan")
            .navigationBarTitleDisplayMode(.inline)
            .shopCloseButton()
            .refreshable {
                await session.refreshOverview()
                await vm.loadCapabilities()
            }
            .shopErrorAlert($vm.errorMessage)
        }
        .navigationViewStyle(.stack)
        .task {
            vm.onAuthFailure = { session.handleAuthFailure() }
            await session.refreshOverview()
            await vm.loadCapabilities()
        }
    }

    private func quotaCard(_ ov: ShopOverview) -> some View {
        let q = ov.quota
        let tone: ShopTone = q.percent >= 100 ? .bad : (q.percent >= 80 ? .warn : .ok)
        return ShopCard(title: "Tin nhắn AI tháng này") {
            HStack(alignment: .firstTextBaseline) {
                Text("\(q.used)").font(.system(size: 34, weight: .bold, design: .rounded))
                Text("/ \(q.limit) tin").foregroundColor(.secondary)
                Spacer()
                ShopBadge(text: ShopFormat.percent(q.percent), tone: tone)
            }
            ProgressView(value: min(q.percent, 100), total: 100)
                .tint(tone.color)
                .accessibilityLabel("Đã dùng \(ShopFormat.percent(q.percent)) hạn mức")
            Text("Còn \(q.remaining) tin · Gói \(ov.plan.name)" + (q.exhausted ? " · Bot đã dừng trả lời tự động" : ""))
                .font(.footnote).foregroundColor(.secondary)
        }
    }

    private func statCard(title: String, value: Int, caption: String, alert: Bool) -> some View {
        ShopCard(title: title) {
            Text("\(value)")
                .font(.system(size: 38, weight: .bold, design: .rounded))
                .foregroundColor(alert ? .red : .primary)
            Text(caption).font(.caption).foregroundColor(.secondary)
        }
    }

    private func connectionCard(_ ov: ShopOverview) -> some View {
        ShopCard(title: "Kết nối Facebook") {
            row("Page", ov.connectedPage.map { "\($0.name.isEmpty ? $0.pageId : $0.name)" } ?? "Chưa kết nối",
                badge: ov.connectedPage != nil ? ShopBadge(text: "Đã kết nối", tone: .ok) : ShopBadge(text: "Chưa kết nối", tone: .warn))
            Divider()
            row("Tài khoản quảng cáo", ov.adAccount.map { $0.name.isEmpty ? $0.adAccountId : $0.name } ?? "—",
                badge: ov.adAccount != nil ? ShopBadge(text: "Đã kết nối", tone: .ok) : ShopBadge(text: "Chưa kết nối", tone: .muted))
            Divider()
            row("Chế độ hệ thống", ov.mode == "live" ? "Hoạt động thật" : "Thử nghiệm (mock)",
                badge: ShopBadge(text: ov.mode == "live" ? "LIVE" : "MOCK", tone: ov.mode == "live" ? .ok : .info))
        }
    }

    private func row(_ title: String, _ value: String, badge: ShopBadge) -> some View {
        HStack {
            VStack(alignment: .leading, spacing: 2) {
                Text(title).font(.subheadline)
                Text(value).font(.caption).foregroundColor(.secondary)
            }
            Spacer()
            badge
        }
    }

    private var servicesCard: some View {
        ShopCard(title: "Dịch vụ Facebook") {
            ForEach(vm.capabilities) { c in
                HStack(alignment: .top) {
                    VStack(alignment: .leading, spacing: 2) {
                        Text(c.title).font(.subheadline.weight(.medium))
                        Text(c.description).font(.caption).foregroundColor(.secondary)
                    }
                    Spacer(minLength: 8)
                    if c.isPlanned { ShopBadge(text: "Sắp ra mắt", tone: .muted) }
                    else if c.enabled { ShopBadge(text: "Đang bật", tone: .ok) }
                    else if !c.planAllowed { ShopBadge(text: "Cần gói Pro", tone: .warn) }
                    else { ShopBadge(text: "Chưa kết nối", tone: .info) }
                }
                .opacity(c.isPlanned ? 0.6 : 1)
            }
        }
    }
}
