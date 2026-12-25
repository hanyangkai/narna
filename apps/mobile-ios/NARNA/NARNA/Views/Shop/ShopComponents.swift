//
//  ShopComponents.swift
//  NARNA
//
//  Small shared building blocks for the Shop area.
//

import SwiftUI

enum ShopTone {
    case ok, warn, bad, info, muted

    var color: Color {
        switch self {
        case .ok: return .green
        case .warn: return .orange
        case .bad: return .red
        case .info: return .blue
        case .muted: return .gray
        }
    }
}

struct ShopBadge: View {
    let text: String
    var tone: ShopTone = .muted

    var body: some View {
        Text(text)
            .font(.caption2.weight(.semibold))
            .padding(.horizontal, 8)
            .padding(.vertical, 3)
            .background(tone.color.opacity(0.18))
            .foregroundColor(tone.color)
            .clipShape(Capsule())
    }
}

struct ShopCard<Content: View>: View {
    var title: String?
    @ViewBuilder var content: Content

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            if let title {
                Text(title).font(.headline)
            }
            content
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(16)
        .background(Color(.secondarySystemGroupedBackground))
        .cornerRadius(16)
    }
}

struct ShopBanner: View {
    let text: String
    var tone: ShopTone = .info
    var systemImage: String = "info.circle.fill"

    var body: some View {
        HStack(alignment: .top, spacing: 8) {
            Image(systemName: systemImage).foregroundColor(tone.color)
            Text(text).font(.footnote).fixedSize(horizontal: false, vertical: true)
            Spacer(minLength: 0)
        }
        .padding(12)
        .background(tone.color.opacity(0.12))
        .cornerRadius(12)
    }
}

/// Shows a view model's `errorMessage` as an alert and clears it on dismiss.
struct ShopErrorAlert: ViewModifier {
    @Binding var message: String?

    func body(content: Content) -> some View {
        content.alert("Có lỗi", isPresented: Binding(
            get: { message != nil },
            set: { if !$0 { message = nil } }
        )) {
            Button("Đóng", role: .cancel) {}
        } message: {
            Text(message ?? "")
        }
    }
}

extension View {
    func shopErrorAlert(_ message: Binding<String?>) -> some View {
        modifier(ShopErrorAlert(message: message))
    }
}

private struct ShopCloseKey: EnvironmentKey {
    static let defaultValue: () -> Void = {}
}

private struct ShopCanCloseKey: EnvironmentKey {
    static let defaultValue = true
}

extension EnvironmentValues {
    var shopClose: () -> Void {
        get { self[ShopCloseKey.self] }
        set { self[ShopCloseKey.self] = newValue }
    }

    /// False when the shop is the app's root screen (App Store edition): there is nothing to go back to.
    var shopCanClose: Bool {
        get { self[ShopCanCloseKey.self] }
        set { self[ShopCanCloseKey.self] = newValue }
    }
}

/// Leading "Thoát Shop" button so the owner can always get back to the existing Nana AI screens.
struct ShopCloseButton: ViewModifier {
    @Environment(\.shopClose) private var close
    @Environment(\.shopCanClose) private var canClose

    func body(content: Content) -> some View {
        content.toolbar {
            ToolbarItem(placement: .navigation) {
                if canClose {
                    Button {
                        close()
                    } label: {
                        Label("Thoát Shop", systemImage: "chevron.backward")
                            .labelStyle(.titleAndIcon)
                    }
                }
            }
        }
    }
}

extension View {
    func shopCloseButton() -> some View { modifier(ShopCloseButton()) }
}

/// The prominent entry point shown on the Bots home list and on the welcome screen.
struct ShopEntryCard: View {
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            HStack(spacing: 14) {
                Image(systemName: "bag.fill")
                    .font(.system(size: 28))
                    .foregroundColor(.white)
                    .frame(width: 52, height: 52)
                    .background(Color.white.opacity(0.18))
                    .clipShape(RoundedRectangle(cornerRadius: 14))

                VStack(alignment: .leading, spacing: 4) {
                    HStack(spacing: 6) {
                        Text("Nana Shop").font(.headline).foregroundColor(.white)
                        Text("MỚI")
                            .font(.caption2.weight(.heavy))
                            .padding(.horizontal, 6).padding(.vertical, 2)
                            .background(Color.white)
                            .foregroundColor(Color(red: 0.05, green: 0.29, blue: 0.36))
                            .clipShape(Capsule())
                    }
                    Text("Nana vận hành shop Facebook của bạn: trả lời inbox, chốt đơn, đăng bài, đọc quảng cáo.")
                        .font(.footnote)
                        .foregroundColor(.white.opacity(0.9))
                        .multilineTextAlignment(.leading)
                }
                Spacer(minLength: 0)
                Image(systemName: "chevron.right").foregroundColor(.white.opacity(0.8))
            }
            .padding(16)
            .background(
                LinearGradient(colors: [Color(red: 0.05, green: 0.29, blue: 0.36), Color(red: 0.0, green: 0.62, blue: 0.72)],
                               startPoint: .topLeading, endPoint: .bottomTrailing)
            )
            .cornerRadius(18)
            .shadow(color: .black.opacity(0.15), radius: 8, y: 3)
        }
        .buttonStyle(.plain)
        .accessibilityLabel("Mở Nana Shop")
        .accessibilityHint("Trợ lý bán hàng Facebook: inbox, đơn hàng, bài đăng, quảng cáo")
    }
}

private struct ShopPushedKey: EnvironmentKey {
    static let defaultValue = false
}

extension EnvironmentValues {
    /// True when a screen is pushed inside another tab's navigation stack. Screens that can also be a
    /// tab use `ShopNavContainer` so they never draw a second navigation bar when pushed.
    var shopPushed: Bool {
        get { self[ShopPushedKey.self] }
        set { self[ShopPushedKey.self] = newValue }
    }
}

/// A `NavigationView` when the screen is a tab root; just the content when it is pushed.
struct ShopNavContainer<Content: View>: View {
    @Environment(\.shopPushed) private var pushed
    private let content: () -> Content

    init(@ViewBuilder content: @escaping () -> Content) {
        self.content = content
    }

    var body: some View {
        if pushed {
            content()
        } else {
            NavigationView { content() }
                .navigationViewStyle(.stack)
        }
    }
}

extension View {
    /// Mark a pushed destination so its own `ShopNavContainer` does not nest another navigation bar.
    func shopPushed() -> some View { environment(\.shopPushed, true) }
}
