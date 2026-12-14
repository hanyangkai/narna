//
//  ShopAdsView.swift
//  NARNA
//
//  Quảng cáo FB: read-only performance summary + AI proposals + PAUSED drafts. There is intentionally
//  no way to activate or increase spend from the app; going live happens in Meta Ads Manager.
//

import SwiftUI

struct ShopAdsView: View {
    @EnvironmentObject var session: ShopSession
    @StateObject private var vm: ShopAdsViewModel
    @State private var adAccountId = ""
    @State private var adToken = ""

    init(client: ShopAPIClient, shopId: Int) {
        _vm = StateObject(wrappedValue: ShopAdsViewModel(client: client, shopId: shopId))
    }

    private var allowed: Bool { session.overview?.plan.features.ads ?? false }
    private var connected: Bool { session.overview?.adAccount != nil }

    var body: some View {
        ScrollView {
            VStack(spacing: 14) {
                ShopBanner(
                    text: "Nana không bao giờ tự bật quảng cáo hay tiêu ngân sách. Mọi chiến dịch tạo ở đây đều ở trạng thái TẠM DỪNG; bạn tự xem lại và bật trong Meta Ads Manager.",
                    tone: .info, systemImage: "shield.lefthalf.filled")

                if let notice = vm.notice { ShopBanner(text: notice, tone: .ok, systemImage: "checkmark.circle.fill") }

                if !allowed {
                    ShopCard(title: "Cần gói Pro") {
                        Text("Tóm tắt hiệu quả quảng cáo bằng tiếng Việt, gợi ý nội dung và tạo bản nháp chiến dịch có trong gói Pro trở lên. Xem tab Thêm › Gói dịch vụ.")
                            .font(.subheadline).foregroundColor(.secondary)
                    }
                } else {
                    accountCard
                    if connected { summaryCard }
                    proposalsCard
                    draftsCard
                }
            }
            .padding(16)
        }
        .background(Color(.systemGroupedBackground).ignoresSafeArea())
        .navigationTitle("Quảng cáo FB")
        .navigationBarTitleDisplayMode(.inline)
        .shopErrorAlert($vm.errorMessage)
        .task {
            vm.onAuthFailure = { session.handleAuthFailure() }
            guard allowed else { return }
            if connected { await vm.loadSummary() }
            await vm.loadDrafts()
        }
        .onChange(of: vm.datePreset) { _ in Task { await vm.loadSummary() } }
    }

    private var accountCard: some View {
        ShopCard(title: "Tài khoản quảng cáo") {
            if let a = session.overview?.adAccount {
                HStack {
                    VStack(alignment: .leading) {
                        Text(a.name.isEmpty ? a.adAccountId : a.name)
                        Text("\(a.adAccountId) · \(a.currency)").font(.caption).foregroundColor(.secondary)
                    }
                    Spacer()
                    ShopBadge(text: "Đã kết nối", tone: .ok)
                }
            }
            DisclosureGroup(connected ? "Cập nhật kết nối" : "Kết nối tài khoản quảng cáo") {
                TextField("Ad Account ID (chỉ số)", text: $adAccountId).keyboardType(.numberPad)
                SecureField("Marketing API token", text: $adToken).textInputAutocapitalization(.never).autocorrectionDisabled()
                Text("Cần quyền ads_read + ads_management. Token được mã hóa khi lưu.").font(.caption).foregroundColor(.secondary)
                Button("Kết nối") {
                    Task {
                        if await vm.connect(adAccountId: adAccountId, token: adToken) {
                            adToken = ""
                            await session.refreshOverview()
                            await vm.loadSummary()
                        }
                    }
                }
                .disabled(adAccountId.isEmpty || adToken.isEmpty)
            }
        }
    }

    private var summaryCard: some View {
        ShopCard(title: "Hiệu quả quảng cáo") {
            Picker("Khoảng thời gian", selection: $vm.datePreset) {
                ForEach(ShopAdsViewModel.presets, id: \.key) { Text($0.label).tag($0.key) }
            }
            .pickerStyle(.segmented)

            if let s = vm.summary {
                Text(s.summaryVi).font(.subheadline)
                LazyVGrid(columns: [GridItem(.flexible()), GridItem(.flexible()), GridItem(.flexible())], spacing: 10) {
                    kpi("Chi tiêu", ShopFormat.vnd(s.totals.spend))
                    kpi("Tin nhắn", "\(s.totals.messages)")
                    kpi("Chi phí/tin", ShopFormat.vnd(s.totals.costPerMessage))
                    kpi("Hiển thị", "\(s.totals.impressions)")
                    kpi("Lượt nhấp", "\(s.totals.clicks)")
                    kpi("Chi phí/đơn", ShopFormat.vnd(s.totals.costPerOrder))
                }
                ForEach(Array(s.rows.enumerated()), id: \.offset) { _, r in
                    HStack {
                        Text(r.name).font(.footnote)
                        Spacer()
                        Text("\(ShopFormat.vnd(r.spend)) · \(r.messages) tin").font(.footnote).foregroundColor(.secondary)
                    }
                }
            } else if vm.isLoading {
                ProgressView()
            }
        }
    }

    private func kpi(_ title: String, _ value: String) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(title).font(.caption2).foregroundColor(.secondary)
            Text(value).font(.subheadline.weight(.semibold)).minimumScaleFactor(0.7).lineLimit(1)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(8)
        .background(Color(.tertiarySystemGroupedBackground))
        .cornerRadius(10)
    }

    private var proposalsCard: some View {
        ShopCard(title: "Gợi ý quảng cáo bằng AI") {
            Button("Tạo gợi ý từ danh mục sản phẩm") { Task { await vm.generateProposals() } }
                .buttonStyle(.borderedProminent)
                .disabled(vm.isLoading)
            if vm.proposals.isEmpty {
                Text("Nana viết nội dung và đề xuất đối tượng từ sản phẩm/giá trong «Kiến thức Shop». Chưa gửi gì lên Facebook.")
                    .font(.caption).foregroundColor(.secondary)
            }
            ForEach(vm.proposals) { p in
                VStack(alignment: .leading, spacing: 6) {
                    Text(p.copy.headline.isEmpty ? p.name : p.copy.headline).font(.subheadline.weight(.semibold))
                    Text(p.copy.primaryText).font(.footnote)
                    Text("Ngân sách/ngày \(ShopFormat.vnd(p.dailyBudget)) · VN · 18–55 tuổi").font(.caption).foregroundColor(.secondary)
                    Button("Tạo bản nháp (TẠM DỪNG)") { Task { await vm.createPausedDraft(p) } }
                        .buttonStyle(.bordered).controlSize(.small)
                        .disabled(!connected)
                }
                .padding(10)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(Color(.tertiarySystemGroupedBackground))
                .cornerRadius(12)
            }
        }
    }

    private var draftsCard: some View {
        ShopCard(title: "Bản nháp chiến dịch") {
            if vm.drafts.isEmpty { Text("Chưa có bản nháp.").font(.footnote).foregroundColor(.secondary) }
            ForEach(vm.drafts) { d in
                HStack {
                    VStack(alignment: .leading, spacing: 2) {
                        Text(d.name).font(.subheadline)
                        Text("\(ShopFormat.vnd(d.dailyBudget))/ngày · ID \(d.fbCampaignId)").font(.caption).foregroundColor(.secondary)
                    }
                    Spacer()
                    ShopBadge(text: d.status == "PAUSED" ? "TẠM DỪNG" : d.status, tone: .warn)
                }
            }
        }
    }
}
