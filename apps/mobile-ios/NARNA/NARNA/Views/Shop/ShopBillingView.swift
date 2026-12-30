//
//  ShopBillingView.swift
//  NARNA
//
//  Gói & hạn mức: session/week usage bars + a VietQR subscription invoice. The invoice is polled
//  until the SePay/Casso webhook marks it paid, then the overview refreshes automatically.
//

import SwiftUI
import UIKit

struct ShopBillingView: View {
    @EnvironmentObject var session: ShopSession
    @StateObject private var vm: ShopBillingViewModel
    @State private var copied = false

    init(client: ShopAPIClient, shopId: Int) {
        _vm = StateObject(wrappedValue: ShopBillingViewModel(client: client, shopId: shopId))
    }

    private var currentPlan: String { session.overview?.shop.effectivePlan ?? session.current?.effectivePlan ?? "free" }

    var body: some View {
        ScrollView {
            VStack(spacing: 14) {
                if let q = session.overview?.quota {
                    ShopCard(title: "Hạn mức dùng AI") {
                        if let session = q.session {
                            Text("Phiên 5 giờ · \(ShopFormat.percent(session.percent))").font(.subheadline)
                            ProgressView(value: min(session.percent, 100), total: 100)
                        }
                        if let week = q.week {
                            Text("Tuần này · \(ShopFormat.percent(week.percent))").font(.subheadline)
                            ProgressView(value: min(week.percent, 100), total: 100)
                        }
                        if q.session == nil && q.week == nil {
                            ProgressView(value: min(q.percent, 100), total: 100)
                        }
                    }
                }

                if ShopFeatureFlags.vietQRUpgradeEnabled {
                    ForEach(vm.plans) { p in planCard(p) }
                } else {
                    // App Store edition: current plan only, no prices, purchase buttons or links.
                    ForEach(vm.plans.filter { $0.key == currentPlan }) { p in currentPlanCard(p) }
                }

                if let inv = vm.invoice { invoiceCard(inv) }
            }
            .padding(16)
        }
        .background(Color(.systemGroupedBackground).ignoresSafeArea())
        .navigationTitle("Gói & hạn mức")
        .navigationBarTitleDisplayMode(.inline)
        .shopErrorAlert($vm.errorMessage)
        .task {
            vm.onAuthFailure = { session.handleAuthFailure() }
            vm.onPaid = { await session.refreshOverview() }
            await vm.load()
        }
        // Polls while an unpaid invoice is on screen; SwiftUI cancels it when the view goes away.
        .task(id: vm.invoice?.refCode) {
            await vm.pollUntilPaid()
        }
    }

    private func planCard(_ p: ShopPlan) -> some View {
        ShopCard(title: p.name) {
            HStack(alignment: .firstTextBaseline, spacing: 2) {
                Text(ShopFormat.usd(p.priceUsdMonth)).font(.system(size: 28, weight: .bold, design: .rounded))
                Text("mỗi tháng").font(.footnote).foregroundColor(.secondary)
            }
            ForEach(p.perks, id: \.self) { perk in
                Label(perk, systemImage: "checkmark").font(.footnote)
            }
            if p.key == currentPlan {
                ShopBadge(text: "Đang dùng", tone: .ok)
            } else if p.priceUsdMonth > 0 {
                if ShopFeatureFlags.vietQRUpgradeEnabled {
                    Button("Nâng cấp \(ShopFormat.usd(p.priceUsdMonth))") { Task { await vm.startUpgrade(plan: p.key) } }
                        .buttonStyle(.borderedProminent)
                }
            }
        }
    }

    private func currentPlanCard(_ p: ShopPlan) -> some View {
        ShopCard(title: p.name) {
            ForEach(p.perks, id: \.self) { perk in
                Label(perk, systemImage: "checkmark").font(.footnote)
            }
            ShopBadge(text: "Đang dùng", tone: .ok)
        }
    }

    @ViewBuilder
    private func invoiceCard(_ inv: ShopInvoice) -> some View {
        ShopCard(title: "Thanh toán gói") {
            if inv.isPaid {
                ShopBanner(text: "Đã nhận thanh toán \(ShopFormat.vnd(inv.amount)). Gói đã được kích hoạt.",
                           tone: .ok, systemImage: "checkmark.seal.fill")
            } else {
                if let url = URL(string: inv.qrUrl), !inv.qrUrl.isEmpty {
                    AsyncImage(url: url) { phase in
                        switch phase {
                        case .success(let image): image.resizable().scaledToFit()
                        case .failure: Label("Không tải được mã QR", systemImage: "exclamationmark.triangle")
                        default: ProgressView()
                        }
                    }
                    .frame(maxWidth: .infinity)
                    .frame(height: 260)
                    .background(Color.white)
                    .cornerRadius(12)
                    .accessibilityLabel("Mã VietQR thanh toán \(ShopFormat.vnd(inv.amount))")
                } else {
                    Text("Chưa cấu hình tài khoản nhận tiền.").font(.footnote).foregroundColor(.secondary)
                }
                infoRow("Số tiền", ShopFormat.vnd(inv.amount))
                HStack {
                    infoRow("Nội dung chuyển khoản (bắt buộc)", inv.transferContent)
                    Button(copied ? "Đã chép" : "Chép") {
                        UIPasteboard.general.string = inv.transferContent
                        copied = true
                    }
                    .buttonStyle(.bordered).controlSize(.small)
                }
                infoRow("Ngân hàng · Số tài khoản", "\(inv.bankId) · \(inv.accountNo)")
                infoRow("Chủ tài khoản", inv.accountName)
                HStack(spacing: 8) {
                    ProgressView()
                    Text("Đang chờ thanh toán — tự cập nhật khi nhận được tiền (thường dưới 1 phút).")
                        .font(.footnote).foregroundColor(.secondary)
                }
            }
        }
    }

    private func infoRow(_ title: String, _ value: String) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(title).font(.caption).foregroundColor(.secondary)
            Text(value).font(.subheadline.weight(.semibold)).textSelection(.enabled)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}
