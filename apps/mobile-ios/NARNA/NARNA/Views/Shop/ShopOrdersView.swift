//
//  ShopOrdersView.swift
//  NARNA
//
//  Đơn hàng: list + status update (mới, đã xác nhận, đang giao, hoàn thành, đã hủy).
//

import SwiftUI

struct ShopOrdersView: View {
    @EnvironmentObject var session: ShopSession
    @StateObject private var vm: ShopOrdersViewModel

    init(client: ShopAPIClient, shopId: Int) {
        _vm = StateObject(wrappedValue: ShopOrdersViewModel(client: client, shopId: shopId))
    }

    var body: some View {
        NavigationView {
            List {
                if vm.orders.isEmpty && !vm.isLoading {
                    Text("Chưa có đơn hàng. Khi khách chốt đơn qua Messenger, đơn sẽ hiện ở đây.")
                        .font(.subheadline).foregroundColor(.secondary)
                }
                ForEach(vm.orders) { o in
                    orderRow(o)
                }
            }
            .listStyle(.insetGrouped)
            .refreshable {
                await vm.load()
                await session.refreshOverview()
            }
            .navigationTitle("Đơn hàng")
            .navigationBarTitleDisplayMode(.inline)
            .shopCloseButton()
            .toolbarItems {
                ToolbarItem(placement: .navigationBarTrailing) {
                    Menu {
                        Button("Tất cả") { vm.statusFilter = nil }
                        ForEach(ShopFormat.orderStatuses, id: \.self) { s in
                            Button(ShopFormat.orderStatusLabel(s)) { vm.statusFilter = s }
                        }
                    } label: {
                        Image(systemName: vm.statusFilter == nil ? "line.3.horizontal.decrease.circle" : "line.3.horizontal.decrease.circle.fill")
                    }
                    .accessibilityLabel("Lọc trạng thái")
                }
            }
            .shopErrorAlert($vm.errorMessage)
        }
        .navigationViewStyle(.stack)
        .task {
            vm.onAuthFailure = { session.handleAuthFailure() }
            await vm.load()
        }
        .onChange(of: vm.statusFilter) { _ in Task { await vm.load() } }
    }

    private func orderRow(_ o: ShopOrder) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                Text("#\(o.id) · \(o.customerName.isEmpty ? "(chưa có tên)" : o.customerName)").font(.headline)
                if o.isTest { ShopBadge(text: "Thử bot", tone: .muted) }
                Spacer()
                Text(ShopFormat.vnd(o.totalAmount)).font(.headline)
            }
            ForEach(Array(o.items.enumerated()), id: \.offset) { _, item in
                Text("\(item.qty) × \(item.name)").font(.subheadline)
            }
            Text(o.phone).font(.footnote).foregroundColor(.secondary)
            Text(o.address.isEmpty ? "(chưa có địa chỉ)" : o.address).font(.footnote).foregroundColor(.secondary)
            if !o.notes.isEmpty { Text(o.notes).font(.footnote).foregroundColor(.secondary) }
            HStack {
                Menu {
                    ForEach(ShopFormat.orderStatuses, id: \.self) { s in
                        Button {
                            Task { await vm.update(o, to: s) }
                        } label: {
                            if s == o.status { Label(ShopFormat.orderStatusLabel(s), systemImage: "checkmark") }
                            else { Text(ShopFormat.orderStatusLabel(s)) }
                        }
                    }
                } label: {
                    HStack(spacing: 4) {
                        ShopBadge(text: ShopFormat.orderStatusLabel(o.status), tone: tone(o.status))
                        Image(systemName: "chevron.down").font(.caption2).foregroundColor(.secondary)
                    }
                }
                Spacer()
                Text(ShopFormat.relativeTime(o.createdAt)).font(.caption2).foregroundColor(.secondary)
            }
        }
        .padding(.vertical, 4)
    }

    private func tone(_ status: String) -> ShopTone {
        switch status {
        case "new": return .info
        case "confirmed", "shipping": return .warn
        case "completed": return .ok
        case "canceled": return .bad
        default: return .muted
        }
    }
}
