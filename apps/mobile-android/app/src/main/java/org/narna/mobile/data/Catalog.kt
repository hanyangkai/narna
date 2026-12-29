package org.narna.mobile.data

import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject

/** The five app tabs, the same as the web workspace menu and the iOS app. */
enum class Tab(val label: String) {
    CHAT("Chat"), WORK("Việc"), TEAM("Đội AI"), SALES("Bán hàng"), SETTINGS("Cài đặt")
}

data class ModulePage(val id: String, val label: String, val section: String, val tab: Tab)

/** Port of iOS ShopModuleCatalog: every module page and the tab it lives in. */
object Catalog {
    val pages: List<ModulePage> = listOf(
        ModulePage("company", "Thuê công ty", "Công ty AI", Tab.TEAM),
        ModulePage("company_mine", "Công ty của tôi", "Công ty AI", Tab.TEAM),
        ModulePage("company_command", "Trung tâm điều hành", "Công ty AI", Tab.TEAM),
        ModulePage("company_ceo", "AI CEO", "Công ty AI", Tab.TEAM),
        ModulePage("helpers", "Agent chuyên môn", "Agent phụ", Tab.TEAM),
        ModulePage("skills", "Kỹ năng", "Không gian AI", Tab.TEAM),
        ModulePage("automations", "Luồng việc", "Không gian AI", Tab.WORK),
        ModulePage("runs", "Nhật ký", "Không gian AI", Tab.WORK),
        ModulePage("approvals", "Duyệt", "Không gian AI", Tab.WORK),
        ModulePage("notifications", "Thông báo", "Không gian AI", Tab.SETTINGS),
        ModulePage("ops", "Việc cần làm", "Vận hành", Tab.WORK),
        ModulePage("projects", "Dự án", "Vận hành", Tab.WORK),
        ModulePage("documents", "Tài liệu", "Vận hành", Tab.SETTINGS),
        ModulePage("team", "Đội ngũ", "Vận hành", Tab.SETTINGS),
        ModulePage("accounts", "Tài khoản", "Mạng xã hội", Tab.SALES),
        ModulePage("social", "Nội dung", "Mạng xã hội", Tab.SALES),
        ModulePage("calendar", "Lịch đăng", "Mạng xã hội", Tab.SALES),
        ModulePage("inbox", "Hộp thư", "Mạng xã hội", Tab.SALES),
        ModulePage("comments", "Bình luận", "Mạng xã hội", Tab.SALES),
        ModulePage("social_stats", "Hiệu quả", "Mạng xã hội", Tab.SALES),
        ModulePage("stores", "Cửa hàng", "Thương mại", Tab.SALES),
        ModulePage("products", "Sản phẩm", "Thương mại", Tab.SALES),
        ModulePage("inventory", "Tồn kho", "Thương mại", Tab.SALES),
        ModulePage("customers", "Khách hàng", "Thương mại", Tab.SALES),
        ModulePage("shipping", "Vận chuyển", "Thương mại", Tab.SALES),
        ModulePage("fulfillment", "Giao hàng", "Thương mại", Tab.SALES),
        ModulePage("business", "Hiệu suất", "Phân tích", Tab.SALES),
        ModulePage("sales", "Bán hàng", "Phân tích", Tab.SALES),
        ModulePage("marketing", "Marketing", "Phân tích", Tab.SALES),
        ModulePage("finance", "Tài chính", "Phân tích", Tab.SALES),
        ModulePage("memory", "Quyết định", "Phân tích", Tab.SETTINGS),
        ModulePage("faq", "FAQ", "Kiến thức", Tab.SETTINGS),
        ModulePage("policies", "Chính sách", "Kiến thức", Tab.SETTINGS),
        ModulePage("health", "Sức khỏe kết nối", "Tích hợp", Tab.SETTINGS),
        ModulePage("channels", "Kênh", "Tích hợp", Tab.SETTINGS),
        ModulePage("workspace", "Workspace", "Cài đặt", Tab.SETTINGS),
        ModulePage("members", "Thành viên", "Cài đặt", Tab.SETTINGS),
        ModulePage("security", "Bảo mật", "Cài đặt", Tab.SETTINGS),
    )

    private val staffAllowed = setOf("inbox", "comments", "inventory", "customers", "fulfillment")

    fun visible(role: String): List<ModulePage> = when (role) {
        "staff" -> pages.filter { it.id in staffAllowed }
        "manager" -> pages.filter { it.id != "security" }
        else -> pages
    }

    fun page(id: String): ModulePage? = pages.firstOrNull { it.id == id }

    /** Module pages of one tab grouped by section, keeping catalog order. */
    fun sections(role: String, tab: Tab, skip: Set<String> = emptySet()): List<Pair<String, List<ModulePage>>> =
        visible(role).filter { it.tab == tab && it.id !in skip }
            .groupBy { it.section }
            .toList()
}

data class ModuleRow(val id: String, val title: String, val detail: String, val badge: String)
data class ModuleSection(val id: String, val title: String, val rows: List<ModuleRow>)

/** Port of iOS ShopModuleRender: turns any module payload into titled rows. */
object ModuleRender {
    private val titleKeys = listOf("title", "name", "display_name", "from_name", "customer_name", "product_name", "label", "key", "skill_key", "page_name", "provider", "templateId")
    private val detailKeys = listOf("detail", "summary", "body", "message", "note", "trigger", "reply", "input_text", "phone", "address", "reason", "kind", "email", "tracking_code")
    private val listKeys = listOf("templates", "companies", "departments", "skills", "automations", "runs", "approvals", "notifications", "reminders", "tasks", "projects", "documents", "members", "pages", "posts", "conversations", "comments", "customers", "products", "moves", "connections", "shipments", "items", "decisions")
    private val listTitles = mapOf(
        "templates" to "Mẫu", "companies" to "Công ty", "departments" to "Phòng ban", "skills" to "Kỹ năng",
        "automations" to "Luồng việc", "runs" to "Lần chạy", "approvals" to "Chờ duyệt", "notifications" to "Thông báo",
        "reminders" to "Nhắc việc", "tasks" to "Việc", "projects" to "Dự án", "documents" to "Tài liệu",
        "members" to "Thành viên", "pages" to "Page", "posts" to "Bài đăng", "conversations" to "Hội thoại",
        "comments" to "Bình luận", "customers" to "Khách hàng", "products" to "Sản phẩm", "moves" to "Xuất nhập",
        "connections" to "Kết nối", "shipments" to "Vận đơn", "items" to "Mục", "decisions" to "Quyết định",
    )

    fun healthLabel(status: String) = when (status) {
        "connected", "enabled" -> "Đã kết nối"
        "attention" -> "Cần kiểm tra"
        "not_connected", "disabled" -> "Chưa kết nối"
        "pending" -> "Chờ duyệt"
        "approved" -> "Đã duyệt"
        "rejected" -> "Từ chối"
        else -> status
    }

    private fun first(o: JsonObject, keys: List<String>) = keys.firstNotNullOfOrNull { k -> o[k].display().ifBlank { null } } ?: ""

    fun row(value: JsonElement, fallback: String): ModuleRow {
        val o = value.obj ?: JsonObject(emptyMap())
        var badge = first(o, listOf("status", "role", "shipment_status", "category"))
        if (badge.isBlank()) o["deployable"].bool?.let { badge = if (it) "deployable" else "preview" }
        if (badge.isBlank()) o["enabled"].bool?.let { badge = if (it) "Đang bật" else "Tắt" }
        val id = first(o, listOf("id", "companyId", "templateId", "skillId", "order_id", "key", "customer_id"))
        val title = first(o, titleKeys)
        return ModuleRow(id.ifBlank { fallback }, title.ifBlank { fallback }, first(o, detailKeys), healthLabel(badge))
    }

    private fun list(items: List<JsonElement>, title: String, id: String) =
        ModuleSection(id, title, items.mapIndexed { i, it -> row(it, "$title ${i + 1}") })

    private fun kpis(v: JsonElement?, title: String): ModuleSection {
        val labels = listOf("revenue" to "Doanh thu", "orders" to "Đơn", "avg_order_value" to "Giá trị đơn trung bình",
            "conversations" to "Hội thoại", "converted" to "Đã chuyển đổi", "conversion_rate" to "Tỷ lệ chuyển đổi", "new_customers" to "Khách mới")
        return ModuleSection("kpis", title, labels.map { (k, l) -> ModuleRow(k, l, v[k].display(), "") })
    }

    private fun counts(v: JsonElement?, title: String, id: String): ModuleSection {
        val o = v.obj ?: JsonObject(emptyMap())
        return ModuleSection(id, title, o.keys.sorted().map { ModuleRow("$id-$it", it, o[it].display(), "") })
    }

    fun sections(page: String, payload: JsonElement): List<ModuleSection> {
        val o = payload.obj ?: JsonObject(emptyMap())
        return when (page) {
            "business", "sales" -> listOf(kpis(o["kpis"], if (page == "sales") "Bán hàng" else "Hiệu suất"))
            "finance" -> listOf(ModuleSection("money", "Tài chính", listOf(
                ModuleRow("revenue", "Doanh thu", o["revenue"].display(), ""),
                ModuleRow("orders", "Đơn", o["orders"].display(), ""),
                ModuleRow("outstanding", "Còn phải thu", o["receivables"]["total_outstanding"].display(), ""),
                ModuleRow("received", "Đã thu", o["payments"]["total_received_amount"].display(), ""),
            )))
            "marketing", "social_stats" -> listOf(counts(o["posts"], "Bài đăng", "posts"), counts(o["comments"], "Bình luận", "comments"), counts(o["inbox"], "Hộp thư", "inbox"))
            "faq" -> listOf(ModuleSection("faq", "FAQ", o["knowledge"]["faq"].arr.mapIndexed { i, it ->
                ModuleRow("faq-$i", it["q"].str.ifBlank { it["question"].str.ifBlank { "Câu hỏi" } }, it["a"].str.ifBlank { it["answer"].str }, "")
            }))
            "policies" -> {
                val k = o["knowledge"]
                val keys = listOf("opening_hours" to "Giờ mở cửa", "shipping_policy" to "Giao hàng", "payment_policy" to "Thanh toán",
                    "return_policy" to "Đổi trả", "buyback_policy" to "Thu mua lại", "consignment_policy" to "Ký gửi")
                listOf(ModuleSection("policies", "Chính sách", keys.map { (key, label) -> ModuleRow(key, label, k[key].display().ifBlank { "Chưa điền" }, "") }))
            }
            "products" -> buildList {
                add(list(o["knowledge"]["products"].arr, "Sản phẩm", "products"))
                o["skus"].obj?.let { skus -> add(ModuleSection("skus", "SKU", skus.keys.sorted().map { ModuleRow("sku-$it", it, skus[it].display(), "SKU") })) }
            }
            "stores" -> listOf(list(o["shops"].arr, "Cửa hàng", "shops"))
            "health", "channels" -> listOf(
                list(o["channels"].arr, "Kênh", "channels"), list(o["marketplaces"].arr, "Sàn", "markets"),
                list(o["tiktok"].arr, "TikTok", "tiktok"), list(o["shipping"].arr, "Vận chuyển", "shipping"), list(o["addons"].arr, "Tiện ích", "addons"),
            )
            "memory" -> listOf(list(o["documents"].arr, "Tài liệu", "documents"), list(o["decisions"].arr, "Quyết định", "decisions"))
            "runs" -> listOf(list(o["runs"].arr, "Lần chạy", "runs"), list(o["items"].arr, "Hoạt động", "activity"))
            "shipping" -> listOf(list(o["connections"].arr, "Kết nối", "connections"), list(o["shipments"].arr, "Vận đơn", "shipments"))
            "security" -> listOf(ModuleSection("security", "Bảo mật", listOf(
                ModuleRow("role", "Vai trò", o["role"].display(), ""),
                ModuleRow("email", "Email", o["email"].display(), ""),
                ModuleRow("approval", "Duyệt bài trước khi đăng", o["require_post_approval"].display(), ""),
            )))
            "workspace" -> {
                val shop = o["shop"] ?: payload
                listOf(ModuleSection("workspace", "Workspace", listOf(
                    ModuleRow("name", "Tên shop", shop["name"].display(), ""),
                    ModuleRow("plan", "Gói", shop["plan_name"].display(), ""),
                    ModuleRow("orders", "Đơn hôm nay", o["today_orders"].display(), ""),
                )))
            }
            else -> listKeys.mapNotNull { k -> (o[k] as? kotlinx.serialization.json.JsonArray)?.let { list(it.toList(), listTitles[k] ?: k, k) } }
                .ifEmpty { listOf(ModuleSection("empty", "Dữ liệu", emptyList())) }
        }
    }
}

object Format {
    private val orderLabels = mapOf("new" to "Mới", "confirmed" to "Đã xác nhận", "shipping" to "Đang giao", "completed" to "Hoàn tất", "canceled" to "Đã hủy")
    val orderStatuses = listOf("new", "confirmed", "shipping", "completed", "canceled")
    fun orderStatus(s: String) = orderLabels[s] ?: s

    fun vnd(amount: Int): String {
        val digits = amount.toString().reversed().chunked(3).joinToString(".").reversed()
        return "$digits ₫"
    }
}
