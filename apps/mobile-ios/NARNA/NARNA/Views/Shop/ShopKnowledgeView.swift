//
//  ShopKnowledgeView.swift
//  NARNA
//
//  Kiến thức Shop: shop info, policies (empty => bot hands the question to a human), products & prices,
//  promos, FAQ. Saves the whole knowledge document; fields the app does not show are preserved.
//

import SwiftUI

struct ShopKnowledgeView: View {
    @EnvironmentObject var session: ShopSession
    @StateObject private var vm: ShopKnowledgeViewModel

    init(client: ShopAPIClient, shopId: Int) {
        _vm = StateObject(wrappedValue: ShopKnowledgeViewModel(client: client, shopId: shopId))
    }

    private func field(_ key: String) -> Binding<String> {
        Binding(get: { vm.knowledge.string(key) }, set: { vm.knowledge.setString(key, $0) })
    }

    var body: some View {
        Form {
            if let notice = vm.notice {
                Section { ShopBanner(text: notice, tone: .ok, systemImage: "checkmark.circle.fill") }
            }

            Section(header: Text("Thông tin shop")) {
                TextField("Tên shop", text: field("shop_name"))
                Picker("Loại hình", selection: field("business_type")) {
                    Text("Bán lẻ (sản phẩm & giá)").tag("retail")
                    Text("Dịch vụ / nội dung (dẫn về website)").tag("service")
                }
                TextField("Website", text: field("website")).textInputAutocapitalization(.never).keyboardType(.URL).autocorrectionDisabled()
                TextField("Hotline", text: field("hotline")).keyboardType(.phonePad)
                TextField("Địa chỉ", text: field("address"))
                TextField("Giọng điệu (vd: gọi khách là «mẹ»)", text: field("tone"))
            }

            Section(header: Text("Giới thiệu & lời chào")) {
                TextEditor(text: field("description")).frame(minHeight: 70)
                TextEditor(text: field("greeting")).frame(minHeight: 70)
            }

            Section(header: Text("Chính sách"),
                    footer: Text("Mục nào để trống, bot sẽ KHÔNG tự trả lời mà chuyển cho nhân viên.")) {
                ForEach(ShopKnowledge.policyFields, id: \.key) { f in
                    VStack(alignment: .leading, spacing: 4) {
                        HStack {
                            Text(f.label).font(.subheadline.weight(.medium))
                            if vm.knowledge.missingPolicyKeys.contains(f.key) {
                                ShopBadge(text: "Chưa có → chuyển nhân viên", tone: .warn)
                            }
                        }
                        TextEditor(text: field(f.key)).frame(minHeight: 56)
                    }
                }
            }

            Section(header: Text("Sản phẩm & giá")) {
                ForEach(vm.knowledge.products.indices, id: \.self) { i in
                    ProductRow(vm: vm, index: i)
                }
                .onDelete { vm.removeProducts(at: $0) }
                Button { vm.addProduct() } label: { Label("Thêm sản phẩm", systemImage: "plus.circle.fill") }
            }

            Section(header: Text("Khuyến mãi (mỗi dòng một chương trình)")) {
                TextEditor(text: Binding(
                    get: { vm.knowledge.promos.joined(separator: "\n") },
                    set: { vm.knowledge.promos = $0.split(separator: "\n", omittingEmptySubsequences: true).map(String.init) }
                ))
                .frame(minHeight: 70)
            }

            Section(header: Text("FAQ")) {
                ForEach(vm.knowledge.faq.indices, id: \.self) { i in
                    VStack(alignment: .leading, spacing: 6) {
                        TextField("Câu hỏi", text: Binding(
                            get: { vm.knowledge.faq.indices.contains(i) ? vm.knowledge.faq[i].question : "" },
                            set: { v in vm.updateFAQ(at: i) { $0.question = v } }))
                        TextField("Trả lời", text: Binding(
                            get: { vm.knowledge.faq.indices.contains(i) ? vm.knowledge.faq[i].answer : "" },
                            set: { v in vm.updateFAQ(at: i) { $0.answer = v } }), axis: .vertical)
                            .lineLimit(1...5)
                    }
                }
                .onDelete { vm.removeFAQ(at: $0) }
                Button { vm.addFAQ() } label: { Label("Thêm câu hỏi", systemImage: "plus.circle.fill") }
            }
        }
        .navigationTitle("Kiến thức Shop")
        .navigationBarTitleDisplayMode(.inline)
        .toolbarItems {
            ToolbarItem(placement: .navigationBarTrailing) {
                Button(vm.isSaving ? "Đang lưu…" : "Lưu") { Task { await vm.save() } }
                    .disabled(!vm.isDirty || vm.isSaving)
            }
        }
        .shopErrorAlert($vm.errorMessage)
        .task {
            vm.onAuthFailure = { session.handleAuthFailure() }
            await vm.load()
        }
    }
}

private struct ProductRow: View {
    @ObservedObject var vm: ShopKnowledgeViewModel
    let index: Int
    @State private var priceText = ""
    @State private var oldPriceText = ""
    @State private var seeded = false

    private var product: ShopProductEntry? {
        vm.knowledge.products.indices.contains(index) ? vm.knowledge.products[index] : nil
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            TextField("Tên sản phẩm", text: Binding(
                get: { product?.name ?? "" },
                set: { v in vm.updateProduct(at: index) { $0.name = v } }))
                .font(.subheadline.weight(.medium))
            HStack {
                TextField("Giá (vd 149k)", text: $priceText)
                    .keyboardType(.numbersAndPunctuation)
                    .onChange(of: priceText) { vm.setPrice($0, forProductAt: index) }
                TextField("Giá cũ", text: $oldPriceText)
                    .keyboardType(.numbersAndPunctuation)
                    .onChange(of: oldPriceText) { vm.setPrice($0, forProductAt: index, old: true) }
            }
            if let p = product?.price {
                Text("Bot sẽ báo: \(ShopFormat.vnd(p))").font(.caption).foregroundColor(.secondary)
            }
            TextField("Ghi chú", text: Binding(
                get: { product?.note ?? "" },
                set: { v in vm.updateProduct(at: index) { $0.note = v } }))
                .font(.footnote)
        }
        .onAppear {
            guard !seeded, let p = product else { return }
            seeded = true
            priceText = p.price.map { String($0) } ?? ""
            oldPriceText = p.oldPrice.map { String($0) } ?? ""
        }
    }
}
