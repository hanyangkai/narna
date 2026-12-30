//
//  TodayWidget.swift
//  NanaShopWidget
//
//  "Hôm nay" on the home screen and the lock screen: new orders, customers waiting for a person,
//  steps waiting for approval. It reads the sign-in key from the keychain group shared with the app.
//

import SwiftUI
import WidgetKit

struct TodayEntry: TimelineEntry {
    enum State {
        case numbers(ShopToday)
        case signedOut
        case offline
    }

    let date: Date
    let state: State

    static let sample = TodayEntry(date: Date(), state: .numbers(ShopToday(shop: "Shop của bạn", newOrders: 3, needsHuman: 1, approvals: 2)))
}

struct TodayProvider: TimelineProvider {
    func placeholder(in context: Context) -> TodayEntry { .sample }

    func getSnapshot(in context: Context, completion: @escaping (TodayEntry) -> Void) {
        if context.isPreview { completion(.sample); return }
        Task { completion(await Self.load()) }
    }

    func getTimeline(in context: Context, completion: @escaping (Timeline<TodayEntry>) -> Void) {
        Task {
            let entry = await Self.load()
            // iOS decides the real moment. The app also asks for an update each time it loads the shop.
            completion(Timeline(entries: [entry], policy: .after(Date().addingTimeInterval(30 * 60))))
        }
    }

    private static func load() async -> TodayEntry {
        let store = KeychainShopCredentialStore()
        let client = ShopAPIClient(credentials: store)
        do {
            guard let today = try await ShopToday.load(client: client, credentials: store) else {
                return TodayEntry(date: Date(), state: .signedOut)
            }
            return TodayEntry(date: Date(), state: .numbers(today))
        } catch let error as ShopAPIError where error.isAuthFailure {
            return TodayEntry(date: Date(), state: .signedOut)
        } catch {
            return TodayEntry(date: Date(), state: .offline)
        }
    }
}

struct TodayView: View {
    @Environment(\.widgetFamily) private var family
    let entry: TodayEntry

    var body: some View {
        content
            .widgetURL(family == .systemMedium ? nil : ShopWidgetLink.orders.url)
            .widgetSurface()
    }

    @ViewBuilder private var content: some View {
        switch entry.state {
        case .numbers(let today):
            if family == .accessoryRectangular {
                VStack(alignment: .leading, spacing: 2) {
                    Text("\(today.newOrders) đơn mới").font(.headline)
                    Text("\(today.needsHuman) khách chờ")
                    Text("\(today.approvals) cần duyệt")
                }
                .frame(maxWidth: .infinity, alignment: .leading)
            } else {
                VStack(alignment: .leading, spacing: 8) {
                    HStack {
                        Text(today.shop).font(.subheadline.weight(.semibold)).lineLimit(1)
                        Spacer(minLength: 4)
                        if family == .systemMedium { updated }
                    }
                    Spacer(minLength: 0)
                    if family == .systemMedium {
                        HStack(alignment: .top) {
                            ForEach(rows(today), id: \.link) { row in
                                Link(destination: row.link.url) {
                                    VStack(alignment: .leading, spacing: 2) {
                                        Text(count(row.count)).font(.title.weight(.bold))
                                        Text(row.label).font(.caption).foregroundColor(.secondary)
                                    }
                                    .frame(maxWidth: .infinity, alignment: .leading)
                                }
                            }
                        }
                    } else {
                        ForEach(rows(today), id: \.link) { row in
                            HStack {
                                Text(row.label).font(.caption).foregroundColor(.secondary)
                                Spacer(minLength: 4)
                                Text(count(row.count)).font(.headline)
                            }
                        }
                    }
                }
                .lineLimit(1)
            }
        case .signedOut:
            note("Mở Nana Shop và đăng nhập để xem số liệu.")
        case .offline:
            note("Chưa kết nối được. Chạm để mở Nana Shop.")
        }
    }

    private var updated: some View {
        Text("Lúc \(entry.date, style: .time)").font(.caption2).foregroundColor(.secondary)
    }

    private func rows(_ today: ShopToday) -> [(link: ShopWidgetLink, label: String, count: Int)] {
        [(.orders, "Đơn mới", today.newOrders), (.inbox, "Khách chờ", today.needsHuman), (.approvals, "Cần duyệt", today.approvals)]
    }

    private func count(_ value: Int) -> String { value > 99 ? "99+" : "\(value)" }

    private func note(_ text: String) -> some View {
        Text(text).font(.caption).foregroundColor(.secondary).frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .leading)
    }
}

private extension View {
    /// iOS 17 draws the background itself and needs to be told so. iOS 16 needs the padding.
    @ViewBuilder func widgetSurface() -> some View {
        if #available(iOS 17.0, *) {
            containerBackground(.background, for: .widget)
        } else {
            padding()
        }
    }
}

@main
struct TodayWidget: Widget {
    var body: some WidgetConfiguration {
        StaticConfiguration(kind: "today", provider: TodayProvider()) { TodayView(entry: $0) }
            .configurationDisplayName("Hôm nay")
            .description("Đơn mới, khách chờ trả lời và việc cần duyệt.")
            .supportedFamilies([.systemSmall, .systemMedium, .accessoryRectangular])
    }
}
