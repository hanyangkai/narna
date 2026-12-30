package org.narna.mobile.ui

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Check
import androidx.compose.material.icons.filled.MenuBook
import androidx.compose.material.icons.filled.WorkspacePremium
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.launch
import kotlin.math.roundToInt
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import org.narna.mobile.BuildConfig
import org.narna.mobile.data.ApiError
import org.narna.mobile.data.Tab
import org.narna.mobile.data.arr
import org.narna.mobile.data.display
import org.narna.mobile.data.get
import org.narna.mobile.data.int
import org.narna.mobile.data.str
import org.narna.mobile.widget.TodayWidget

private fun roleLabel(r: String) = when (r) {
    "owner" -> "Chủ shop"
    "manager" -> "Quản lý"
    "staff" -> "Nhân viên"
    else -> r
}

@Composable
fun SettingsTab() {
    val session = LocalSession.current
    val nav = LocalNav.current
    val scope = rememberCoroutineScope()
    val uri = LocalUriHandler.current
    val context = LocalContext.current
    var confirmSignOut by remember { mutableStateOf(false) }
    var confirmDelete by remember { mutableStateOf(false) }

    Screen("Cài đặt", back = false) { pad ->
        LazyColumn(Modifier.fillMaxSize().padding(pad), contentPadding = ListEnd) {
            session.error?.let { e -> item { ErrorBanner(e) } }
            item(key = "shop") {
                Column(Modifier.padding(horizontal = 20.dp, vertical = 12.dp)) {
                    Text(session.current["name"].str.ifBlank { "Shop" }, style = MaterialTheme.typography.titleLarge)
                    Text(
                        "${roleLabel(session.role)} · Gói ${session.current["plan_name"].str.ifBlank { "Dùng thử" }}",
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
                if (session.canManage) Group {
                    NavRow("Kiến thức shop", Icons.Filled.MenuBook, detail = "Giờ mở cửa, giao hàng, đổi trả để Nana trả lời đúng") { nav.navigate("knowledge") }
                    NavRow("Gói & hạn mức", Icons.Filled.WorkspacePremium, detail = "Hạn mức AI của phiên và của tuần", divider = false) { nav.navigate("plan") }
                }
            }
            moduleSections(session.role, Tab.SETTINGS) { nav.navigate("module/$it") }
            if (session.shops.size > 1) item(key = "shops") {
                SectionTitle("Đổi shop")
                Group {
                    session.shops.forEachIndexed { i, s ->
                        val id = s["id"].int
                        Row(
                            Modifier.fillMaxWidth().clickableRow { if (id != session.shopId) scope.launch { session.select(id) } }.padding(16.dp),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Text(s["name"].str, modifier = Modifier.weight(1f))
                            if (id == session.shopId) Icon(Icons.Filled.Check, contentDescription = "Đang chọn", tint = MaterialTheme.colorScheme.primary)
                        }
                        if (i < session.shops.lastIndex) HorizontalDivider(Modifier.padding(start = 16.dp), color = MaterialTheme.colorScheme.surfaceVariant)
                    }
                }
            }
            item(key = "home") {
                SectionTitle("Màn hình chính")
                Group {
                    NavRow("Thêm widget Hôm nay", detail = "Đơn mới, khách chờ trả lời, việc cần duyệt", divider = session.role == "owner") {
                        if (!TodayWidget.askToAdd(context)) session.error = "Giữ ngón tay trên màn hình chính, chọn Widget rồi tìm Nana Shop."
                    }
                    if (session.role == "owner") NavRow("App đã chia sẻ", detail = "Đưa app của bạn ra màn hình chính", divider = false) { nav.navigate("apps") }
                }
            }
            item(key = "account") {
                SectionTitle("Tài khoản")
                Group {
                    NavRow("Chính sách quyền riêng tư") { uri.openUri("https://narna.org/privacy") }
                    NavRow("Điều khoản sử dụng") { uri.openUri("https://narna.org/terms") }
                    NavRow("Đăng xuất", divider = true) { confirmSignOut = true }
                    Row(Modifier.fillMaxWidth().clickableRow { confirmDelete = true }.padding(16.dp)) {
                        Text("Xóa tài khoản", color = Color(0xFFD94A38))
                    }
                }
                Text(
                    "Nana Shop ${BuildConfig.VERSION_NAME}",
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.padding(20.dp),
                )
            }
        }
    }

    if (confirmSignOut) AlertDialog(
        onDismissRequest = { confirmSignOut = false },
        title = { Text("Đăng xuất?") },
        text = { Text("Bạn sẽ cần đăng nhập lại để xem shop trên máy này.") },
        confirmButton = { TextButton(onClick = { confirmSignOut = false; session.signOut() }) { Text("Đăng xuất") } },
        dismissButton = { TextButton(onClick = { confirmSignOut = false }) { Text("Hủy") } },
    )

    if (confirmDelete) AlertDialog(
        onDismissRequest = { if (!session.busy) confirmDelete = false },
        title = { Text("Xóa tài khoản vĩnh viễn?") },
        text = {
            Text(
                "Tài khoản, các shop, hội thoại, đơn hàng và kiến thức shop của bạn sẽ bị xóa khỏi máy chủ NARNA. " +
                    "Không thể khôi phục. Nhân viên dùng mã của shop cũng sẽ mất quyền truy cập.",
            )
        },
        confirmButton = {
            TextButton(enabled = !session.busy, onClick = {
                scope.launch { if (session.deleteAccount()) confirmDelete = false }
            }) { Text(if (session.busy) "Đang xóa…" else "Xóa vĩnh viễn", color = Color(0xFFD94A38)) }
        },
        dismissButton = { TextButton(enabled = !session.busy, onClick = { confirmDelete = false }) { Text("Hủy") } },
    )
}

/** Policy fields the bot needs; empty ones make Nana hand the question to a person. Same list as iOS. */
val policyFields = listOf(
    Triple("shop_name", "Tên shop", ""),
    Triple("opening_hours", "Giờ mở cửa", "Ví dụ: 8h–21h hằng ngày"),
    Triple("shipping_policy", "Vận chuyển / COD", "Phí ship, thời gian giao, có COD không"),
    Triple("payment_policy", "Thanh toán", "Chuyển khoản, COD, số tài khoản…"),
    Triple("return_policy", "Đổi trả / bảo hành", ""),
    Triple("buyback_policy", "Thu mua lại", ""),
    Triple("consignment_policy", "Ký gửi", ""),
)

/** Puts edited text fields back into the knowledge document, keeping every other key. */
fun mergeKnowledge(raw: JsonObject, edits: Map<String, String>): JsonObject =
    JsonObject(raw + edits.mapValues { JsonPrimitive(it.value.trim()) })

@Composable
fun KnowledgeScreen() {
    val session = LocalSession.current
    val scope = rememberCoroutineScope()
    val state = rememberLoad(session.shopId) { session.api.knowledge(session.shopId) }
    val edits = remember { mutableStateMapOf<String, String>() }
    var saving by remember { mutableStateOf(false) }
    var note by remember { mutableStateOf<String?>(null) }

    LaunchedEffect(state.value) {
        state.value?.let { k -> policyFields.forEach { (key, _, _) -> edits[key] = k[key].display() } }
    }

    Screen("Kiến thức shop") { pad ->
        LoadBox(state, Modifier.padding(pad).imePadding()) { k ->
            Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp)) {
                note?.let { Text(it, color = MaterialTheme.colorScheme.primary); Spacer(Modifier.height(8.dp)) }
                Text(
                    "Ô nào để trống, Nana sẽ không tự trả lời câu hỏi đó mà chuyển cho bạn.",
                    style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                policyFields.forEach { (key, label, hint) ->
                    Spacer(Modifier.height(10.dp))
                    OutlinedTextField(
                        value = edits[key].orEmpty(),
                        onValueChange = { edits[key] = it },
                        label = { Text(label) },
                        placeholder = { if (hint.isNotBlank()) Text(hint) },
                        minLines = if (key == "shop_name") 1 else 2,
                        maxLines = 6,
                        modifier = Modifier.fillMaxWidth(),
                    )
                }
                Spacer(Modifier.height(12.dp))
                Text(
                    "${k["products"].arr.size} sản phẩm · ${k["faq"].arr.size} câu hỏi thường gặp. Sửa danh sách sản phẩm và FAQ trên bản web.",
                    style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                Spacer(Modifier.height(16.dp))
                Button(
                    enabled = !saving,
                    modifier = Modifier.fillMaxWidth(),
                    onClick = {
                        saving = true
                        note = null
                        scope.launch {
                            try {
                                session.api.saveKnowledge(session.shopId, mergeKnowledge(k, edits.toMap()))
                                note = "Đã lưu."
                                state.reload()
                            } catch (e: ApiError.Unauthorized) {
                                session.signedOutBy(e)
                            } catch (e: Exception) {
                                note = e.message
                            } finally {
                                saving = false
                            }
                        }
                    },
                ) { Text(if (saving) "Đang lưu…" else "Lưu") }
            }
        }
    }
}

@Composable
fun PlanScreen() {
    val session = LocalSession.current
    val state = rememberLoad(session.shopId) { session.api.overview(session.shopId) }
    Screen("Gói & hạn mức", onRefresh = { state.reload() }) { pad ->
        LoadBox(state, Modifier.padding(pad)) { o ->
            val quota = o["quota"]
            Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(vertical = 8.dp)) {
                SectionTitle("Gói hiện tại")
                Group {
                    Column(Modifier.padding(16.dp)) {
                        Text(o["plan"]["name"].str.ifBlank { o["shop"]["plan_name"].str }, style = MaterialTheme.typography.titleMedium)
                        val expires = o["shop"]["plan_expires_at"].str
                        if (expires.isNotBlank()) Text("Hết hạn: ${expires.take(10)}", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        Spacer(Modifier.height(4.dp))
                        Text("Tối đa ${o["plan"]["max_pages"].int} trang kết nối", style = MaterialTheme.typography.bodySmall)
                    }
                }
                SectionTitle("Hạn mức AI")
                Group {
                    Column(Modifier.padding(16.dp)) {
                        listOf("Phiên 5 giờ" to quota["session"], "Tuần này" to quota["week"]).forEach { (label, window) ->
                            val percent = window["percent"].str.toFloatOrNull() ?: 0f
                            Text("$label: đã dùng ${percent.roundToInt()}%", style = MaterialTheme.typography.titleMedium)
                            Spacer(Modifier.height(8.dp))
                            LinearProgressIndicator(
                                progress = { (percent / 100f).coerceIn(0f, 1f) },
                                modifier = Modifier.fillMaxWidth(),
                            )
                            Spacer(Modifier.height(12.dp))
                        }
                        Text(
                            if (quota["exhausted"].str == "true") "Đã hết hạn mức. Khách nhắn mới sẽ được chuyển cho bạn trả lời."
                            else "Hạn mức dùng chung cho mọi shop trong tài khoản.",
                            style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                }
                SectionTitle("Kênh đã kết nối")
                Group {
                    val pages = o["pages"].arr
                    if (pages.isEmpty()) Text("Chưa kết nối kênh nào.", modifier = Modifier.padding(16.dp), color = MaterialTheme.colorScheme.onSurfaceVariant)
                    pages.forEachIndexed { i, p ->
                        Row(Modifier.fillMaxWidth().padding(16.dp), verticalAlignment = Alignment.CenterVertically) {
                            Text(p["name"].str.ifBlank { p["page_id"].str }, modifier = Modifier.weight(1f))
                            Chip(if (p["status"].str == "connected") "Đã kết nối" else "Chưa kết nối", toneFor(if (p["status"].str == "connected") "connected" else "Chưa kết nối"))
                        }
                        if (i < pages.lastIndex) HorizontalDivider(Modifier.padding(start = 16.dp), color = MaterialTheme.colorScheme.surfaceVariant)
                    }
                }
            }
        }
    }
}
