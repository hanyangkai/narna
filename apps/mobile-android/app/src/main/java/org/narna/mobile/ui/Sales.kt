package org.narna.mobile.ui

import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Inbox
import androidx.compose.material.icons.filled.Insights
import androidx.compose.material.icons.filled.Receipt
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.launch
import org.narna.mobile.data.ApiError
import org.narna.mobile.data.Catalog
import org.narna.mobile.data.Format
import org.narna.mobile.data.Tab
import org.narna.mobile.data.arr
import org.narna.mobile.data.bool
import org.narna.mobile.data.get
import org.narna.mobile.data.int
import org.narna.mobile.data.str

@Composable
fun SalesTab() {
    val session = LocalSession.current
    val nav = LocalNav.current
    val scope = rememberCoroutineScope()
    LaunchedEffect(session.shopId) { session.refresh() }
    val visible = Catalog.visible(session.role).map { it.id }.toSet()

    Screen("Bán hàng", back = false, onRefresh = { scope.launch { session.refresh() } }) { pad ->
        LazyColumn(Modifier.fillMaxSize().padding(pad), contentPadding = ListEnd) {
            item(key = "stats") {
                Row(Modifier.fillMaxWidth().padding(12.dp), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    Stat("Đơn hôm nay", session.todayOrders, Modifier.weight(1f))
                    Stat("Đơn mới", session.newOrders, Modifier.weight(1f))
                    Stat("Khách chờ", session.needsHuman, Modifier.weight(1f), alert = session.needsHuman > 0)
                }
            }
            item(key = "main") {
                Group {
                    if ("inbox" in visible) {
                        NavRow("Hộp thư", Icons.Filled.Inbox, detail = "Tin nhắn khách trên các kênh", count = session.needsHuman, divider = session.canManage) {
                            nav.navigate("inbox")
                        }
                    }
                    if (session.canManage) {
                        NavRow("Đơn hàng", Icons.Filled.Receipt, detail = "Xác nhận, giao, hoàn tất đơn", count = session.newOrders) { nav.navigate("orders") }
                        NavRow("Tổng quan", Icons.Filled.Insights, detail = "Doanh thu, chuyển đổi, khách mới", divider = false) { nav.navigate("module/business") }
                    }
                }
            }
            moduleSections(session.role, Tab.SALES, skip = setOf("inbox", "business")) { nav.navigate("module/$it") }
        }
    }
}

@Composable
private fun Stat(label: String, value: Int, modifier: Modifier, alert: Boolean = false) {
    Surface(shape = RoundedCornerShape(16.dp), tonalElevation = 1.dp, modifier = modifier) {
        Column(Modifier.padding(12.dp)) {
            Text(
                "$value",
                style = MaterialTheme.typography.headlineSmall.copy(fontWeight = FontWeight.Bold),
                color = if (alert) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurface,
            )
            Text(label, style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 1, overflow = TextOverflow.Ellipsis)
        }
    }
}

private fun channelLabel(c: String) = when (c) {
    "facebook", "messenger", "" -> "Messenger"
    "instagram" -> "Instagram"
    "zalo" -> "Zalo"
    "telegram" -> "Telegram"
    "tiktok" -> "TikTok"
    "playground" -> "Thử bot"
    else -> c
}

private fun conversationStatus(s: String) = when (s) {
    "needs_human" -> "Cần người"
    "open" -> "Đang mở"
    "closed" -> "Đã xong"
    else -> s
}

@Composable
fun InboxScreen() {
    val session = LocalSession.current
    val nav = LocalNav.current
    var onlyWaiting by rememberSaveable { mutableStateOf(session.needsHuman > 0) }
    val state = rememberLoad(session.shopId, onlyWaiting) {
        session.api.conversations(session.shopId, if (onlyWaiting) "needs_human" else null)
    }
    Screen("Hộp thư", onRefresh = { state.reload() }) { pad ->
        Column(Modifier.fillMaxSize().padding(pad)) {
            Row(Modifier.padding(horizontal = 12.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                FilterChip(selected = onlyWaiting, onClick = { onlyWaiting = true }, label = { Text("Cần người") })
                FilterChip(selected = !onlyWaiting, onClick = { onlyWaiting = false }, label = { Text("Tất cả") })
            }
            LoadBox(state) { list ->
                if (list.isEmpty()) Text(if (onlyWaiting) "Không có khách nào đang chờ." else "Chưa có hội thoại.", color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(24.dp))
                LazyColumn(Modifier.fillMaxSize(), contentPadding = ListEnd) {
                    items(list, key = { it["id"].int }) { c ->
                        val status = c["status"].str
                        Column(Modifier.fillMaxWidth().clickableRow { nav.navigate("thread/${c["id"].int}") }.padding(horizontal = 16.dp, vertical = 12.dp)) {
                            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                                Text(
                                    c["customer_name"].str.ifBlank { "Khách ${c["psid"].str.takeLast(4)}" },
                                    style = MaterialTheme.typography.bodyLarge, modifier = Modifier.weight(1f), maxLines = 1, overflow = TextOverflow.Ellipsis,
                                )
                                Chip(channelLabel(c["channel"].str))
                                Chip(conversationStatus(status), toneFor(status))
                            }
                            val last = c["last_text"].str.ifBlank { c["handoff_reason"].str }
                            if (last.isNotBlank()) Text(last, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 2, overflow = TextOverflow.Ellipsis)
                        }
                        HorizontalDivider(color = MaterialTheme.colorScheme.surfaceVariant)
                    }
                }
            }
        }
    }
}

private fun speaker(role: String) = when (role) {
    "customer", "user" -> "Khách"
    "bot", "assistant" -> "Nana"
    else -> "Shop"
}

@Composable
fun ThreadScreen(id: Int) {
    val session = LocalSession.current
    val scope = rememberCoroutineScope()
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    val state = rememberLoad(session.shopId, id) { session.api.thread(session.shopId, id) }
    val conv = state.value?.get("conversation")
    val title = conv["customer_name"].str.ifBlank { "Hội thoại" }

    fun run(block: suspend () -> Unit) {
        busy = true
        error = null
        scope.launch {
            try {
                block()
                state.reload()
                session.refresh()
            } catch (e: ApiError.Unauthorized) {
                session.signedOutBy(e)
            } catch (e: Exception) {
                error = e.message
            } finally {
                busy = false
            }
        }
    }

    Screen(title, onRefresh = { state.reload() }) { pad ->
        Column(Modifier.fillMaxSize().padding(pad).imePadding()) {
            if (conv != null) {
                val paused = conv["bot_paused"].bool == true
                Surface(tonalElevation = 1.dp) {
                    Row(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                        Column(Modifier.weight(1f)) {
                            Text(if (paused) "Bạn đang trả lời" else "Nana đang tự trả lời", style = MaterialTheme.typography.bodyMedium)
                            Text(
                                if (paused) "Bật lại để Nana trả lời tiếp" else "Tắt để tự nhắn với khách",
                                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }
                        Switch(checked = !paused, enabled = !busy, onCheckedChange = { botOn -> run { session.api.takeover(session.shopId, id, !botOn) } })
                    }
                }
            }
            error?.let { ErrorBanner(it) }
            Box(Modifier.weight(1f)) {
                LoadBox(state) { t ->
                    BubbleList(t["messages"].arr.map { m ->
                        val role = m["role"].str
                        Bubble(mine = role != "customer" && role != "user", text = m["text"].str, who = speaker(role))
                    })
                }
            }
            Composer(placeholder = "Trả lời khách…", busy = busy, enabled = conv != null) { text ->
                if (text.isNotBlank()) run { session.api.reply(session.shopId, id, text.trim()) }
            }
        }
    }
}

@Composable
fun OrdersScreen() {
    val session = LocalSession.current
    val scope = rememberCoroutineScope()
    var status by rememberSaveable { mutableStateOf<String?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    val state = rememberLoad(session.shopId, status) { session.api.orders(session.shopId, status) }

    Screen("Đơn hàng", onRefresh = { state.reload() }) { pad ->
        Column(Modifier.fillMaxSize().padding(pad)) {
            Row(Modifier.horizontalScroll(rememberScrollState()).padding(horizontal = 12.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                FilterChip(selected = status == null, onClick = { status = null }, label = { Text("Tất cả") })
                Format.orderStatuses.forEach { s -> FilterChip(selected = status == s, onClick = { status = s }, label = { Text(Format.orderStatus(s)) }) }
            }
            error?.let { ErrorBanner(it) }
            LoadBox(state) { list ->
                if (list.isEmpty()) Text("Chưa có đơn nào.", color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(24.dp))
                LazyColumn(Modifier.fillMaxSize(), contentPadding = ListEnd) {
                    items(list, key = { it["id"].int }) { o ->
                        val id = o["id"].int
                        val st = o["status"].str
                        var menu by remember { mutableStateOf(false) }
                        Column(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 12.dp)) {
                            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                                Text("#$id ${o["customer_name"].str}", style = MaterialTheme.typography.bodyLarge, modifier = Modifier.weight(1f), maxLines = 1, overflow = TextOverflow.Ellipsis)
                                if (o["source"].str == "playground") Chip("Thử")
                                Chip(Format.orderStatus(st), toneFor(st))
                            }
                            val items = o["items"].arr.joinToString(", ") { "${it["name"].str} × ${it["qty"].int}" }
                            if (items.isNotBlank()) Text(items, style = MaterialTheme.typography.bodySmall)
                            Text(
                                listOf(o["phone"].str, o["address"].str).filter { it.isNotBlank() }.joinToString(" · "),
                                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                            Row(verticalAlignment = Alignment.CenterVertically) {
                                Text(Format.vnd(o["total_amount"].int), style = MaterialTheme.typography.titleSmall, modifier = Modifier.weight(1f))
                                Box {
                                    TextButton(onClick = { menu = true }) { Text("Đổi trạng thái") }
                                    DropdownMenu(expanded = menu, onDismissRequest = { menu = false }) {
                                        Format.orderStatuses.filter { it != st }.forEach { s ->
                                            DropdownMenuItem(text = { Text(Format.orderStatus(s)) }, onClick = {
                                                menu = false
                                                scope.launch {
                                                    try {
                                                        session.api.setOrderStatus(session.shopId, id, s)
                                                        state.reload()
                                                        session.refresh()
                                                    } catch (e: ApiError.Unauthorized) {
                                                        session.signedOutBy(e)
                                                    } catch (e: Exception) {
                                                        error = e.message
                                                    }
                                                }
                                            })
                                        }
                                    }
                                }
                            }
                        }
                        HorizontalDivider(color = MaterialTheme.colorScheme.surfaceVariant)
                        Spacer(Modifier.height(0.dp))
                    }
                }
            }
        }
    }
}
