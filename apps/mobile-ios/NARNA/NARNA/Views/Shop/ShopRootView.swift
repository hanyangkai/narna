//
//  ShopRootView.swift
//  NARNA
//
//  Entry to the Shop area: sign-in -> shop onboarding -> workspace. Presented full screen from
//  the Bots home list (and the welcome screen) without touching the existing Nana AI navigation.
//

import SwiftUI
import WidgetKit

struct ShopRootView: View {
    /// True when the shop is the whole app (App Store edition) rather than a sheet over Nana AI.
    let asRoot: Bool
    @StateObject private var session = ShopSession.live()
    @Environment(\.dismiss) private var dismiss

    init(asRoot: Bool = false) {
        self.asRoot = asRoot
    }

    var body: some View {
        Group {
            switch session.phase {
            case .signedOut:
                ShopSignInView()
            case .loading:
                ProgressView("Đang tải Nana Shop…")
            case .needsShop:
                ShopOnboardingView()
            case .failed:
                ShopRetryView()
            case .ready:
                ShopMainView()
            }
        }
        .environmentObject(session)
        .environment(\.shopClose, { dismiss() })
        .environment(\.shopCanClose, !asRoot)
        .onOpenURL { url in
            if let link = ShopWidgetLink(url: url) { session.askedTab = link.tab }
        }
        .onChange(of: session.hasKey) { _ in WidgetCenter.shared.reloadTimelines(ofKind: "today") }
        .task { await session.bootstrap() }
    }
}

struct ShopRetryView: View {
    @EnvironmentObject var session: ShopSession

    var body: some View {
        NavigationView {
            VStack(spacing: 16) {
                Image(systemName: "wifi.exclamationmark").font(.system(size: 48)).foregroundColor(.secondary)
                Text(session.errorMessage ?? "Không kết nối được máy chủ.")
                    .multilineTextAlignment(.center)
                Button("Thử lại") { Task { await session.bootstrap() } }
                    .buttonStyle(.borderedProminent)
                Button("Đăng xuất", role: .destructive) { session.signOut() }
            }
            .padding(24)
            .navigationTitle("Nana Shop")
            .navigationBarTitleDisplayMode(.inline)
            .shopCloseButton()
        }
        .navigationViewStyle(.stack)
    }
}

struct ShopSignInView: View {
    @EnvironmentObject var session: ShopSession
    @State private var mode = 0
    @State private var email = ""
    @State private var name = ""
    @State private var password = ""
    @State private var apiKey = ""

    var body: some View {
        NavigationView {
            Form {
                Section {
                    VStack(alignment: .leading, spacing: 6) {
                        Text("Nana Shop").font(.title2.weight(.bold))
                        Text("Không gian agent của shop. Gặp agent, giao việc, rồi mở hộp thư, đơn hàng và vận hành khi cần.")
                            .font(.subheadline).foregroundColor(.secondary)
                    }
                    .padding(.vertical, 4)
                }

                Section {
                    Picker("Cách đăng nhập", selection: $mode) {
                        Text("Tạo tài khoản").tag(0)
                        Text("Mật khẩu").tag(1)
                        Text("Thành viên").tag(2)
                        Text("API key").tag(3)
                    }
                }

                if mode == 0 {
                    Section(footer: Text("API key được lưu an toàn trong Keychain của iPhone.")) {
                        TextField("Email", text: $email)
                            .keyboardType(.emailAddress)
                            .textContentType(.emailAddress)
                            .textInputAutocapitalization(.never)
                            .autocorrectionDisabled()
                        TextField("Tên shop / tên bạn (tuỳ chọn)", text: $name)
                        Button {
                            Task { await session.signUp(email: email, name: name) }
                        } label: {
                            HStack { Text("Tạo tài khoản & vào Shop"); if session.isBusy { Spacer(); ProgressView() } }
                        }
                        .disabled(!email.contains("@") || session.isBusy)
                    }
                } else if mode == 1 || mode == 2 {
                    Section(footer: Text(mode == 2
                        ? "Thành viên đăng nhập bằng email và mật khẩu do chủ shop cấp."
                        : "Chủ shop đăng nhập bằng email và mật khẩu tài khoản Nana.")) {
                        TextField("Email", text: $email)
                            .keyboardType(.emailAddress)
                            .textContentType(.emailAddress)
                            .textInputAutocapitalization(.never)
                            .autocorrectionDisabled()
                        SecureField("Mật khẩu", text: $password)
                            .textContentType(.password)
                        Button("Đăng nhập") {
                            Task {
                                if mode == 2 {
                                    await session.signInMember(email: email, password: password)
                                } else {
                                    await session.signInWithPassword(email: email, password: password)
                                }
                            }
                        }
                        .disabled(!email.contains("@") || password.isEmpty || session.isBusy)
                    }
                } else {
                    Section(footer: Text("Dán API key chủ shop (uap_live_…) hoặc mã thành viên (nana_m_…).")) {
                        SecureField("uap_live_… hoặc nana_m_…", text: $apiKey)
                            .textInputAutocapitalization(.never)
                            .autocorrectionDisabled()
                        Button("Đăng nhập") {
                            Task { await session.signIn(apiKey: apiKey) }
                        }
                        .disabled(apiKey.trimmingCharacters(in: .whitespaces).isEmpty)
                    }
                }

                if let error = session.errorMessage {
                    Section { ShopBanner(text: error, tone: .bad, systemImage: "exclamationmark.triangle.fill") }
                }
            }
            .navigationTitle("Đăng nhập")
            .navigationBarTitleDisplayMode(.inline)
            .shopCloseButton()
        }
        .navigationViewStyle(.stack)
    }
}

struct ShopOnboardingView: View {
    @EnvironmentObject var session: ShopSession
    @State private var selected = "custom"
    @State private var blankName = ""

    var body: some View {
        NavigationView {
            ScrollView {
                VStack(alignment: .leading, spacing: 14) {
                    Text("Chọn mẫu để bắt đầu nhanh. Bạn có thể sửa mọi thông tin trong «Kiến thức Shop».")
                        .font(.subheadline).foregroundColor(.secondary)

                    ForEach(session.publicPresets) { p in
                        presetRow(key: p.key, title: p.title, subtitle: p.subtitle, detail: "Page ID \(p.pageId)", primary: p.primary)
                    }
                    presetRow(key: "custom", title: "Shop trống", subtitle: "Tự nhập thông tin từ đầu", detail: nil, primary: false)

                    if selected == "custom" {
                        TextField("Tên shop", text: $blankName)
                            .textFieldStyle(.roundedBorder)
                    }

                    if let error = session.errorMessage {
                        ShopBanner(text: error, tone: .bad, systemImage: "exclamationmark.triangle.fill")
                    }

                    Button {
                        Task {
                            if selected == "custom" { await session.createBlankShop(name: blankName) }
                            else { await session.createShop(preset: selected) }
                        }
                    } label: {
                        HStack { Spacer(); if session.isBusy { ProgressView() } else { Text("Tạo shop").bold() }; Spacer() }
                            .padding(.vertical, 6)
                    }
                    .buttonStyle(.borderedProminent)
                    .disabled(session.isBusy || (selected == "custom" && blankName.trimmingCharacters(in: .whitespaces).isEmpty))

                    Button("Đăng xuất", role: .destructive) { session.signOut() }
                        .font(.footnote)
                        .frame(maxWidth: .infinity)
                }
                .padding(16)
            }
            .background(Color(.systemGroupedBackground).ignoresSafeArea())
            .navigationTitle("Thiết lập shop")
            .navigationBarTitleDisplayMode(.inline)
            .shopCloseButton()
        }
        .navigationViewStyle(.stack)
    }

    private func presetRow(key: String, title: String, subtitle: String, detail: String?, primary: Bool) -> some View {
        Button {
            selected = key
        } label: {
            HStack(alignment: .top, spacing: 12) {
                Image(systemName: selected == key ? "largecircle.fill.circle" : "circle")
                    .foregroundColor(selected == key ? .accentColor : .secondary)
                VStack(alignment: .leading, spacing: 4) {
                    HStack(spacing: 6) {
                        Text(title).font(.headline).foregroundColor(.primary)
                        if primary && !AppEdition.appStoreShopOnly { ShopBadge(text: "Pilot chính", tone: .ok) }
                    }
                    Text(subtitle).font(.footnote).foregroundColor(.secondary)
                    if let detail { Text(detail).font(.caption).foregroundColor(.secondary) }
                }
                Spacer(minLength: 0)
            }
            .padding(14)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(Color(.secondarySystemGroupedBackground))
            .overlay(RoundedRectangle(cornerRadius: 14).stroke(selected == key ? Color.accentColor : Color.clear, lineWidth: 2))
            .cornerRadius(14)
        }
        .buttonStyle(.plain)
        .accessibilityAddTraits(selected == key ? .isSelected : [])
    }
}
