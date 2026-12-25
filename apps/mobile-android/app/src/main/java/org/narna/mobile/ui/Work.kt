package org.narna.mobile.ui

import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.Checklist
import androidx.compose.material.icons.filled.TaskAlt
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Checkbox
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonElement
import org.narna.mobile.data.ApiError
import org.narna.mobile.data.Tab
import org.narna.mobile.data.arr
import org.narna.mobile.data.bool
import org.narna.mobile.data.get
import org.narna.mobile.data.int
import org.narna.mobile.data.intOrNull
import org.narna.mobile.data.str

@Composable
fun WorkTab() {
    val session = LocalSession.current
    val nav = LocalNav.current
    val counters = LocalCounters.current
    val tasks = rememberLoad(session.shopId, session.role) {
        if (session.canManage) session.api.tasks(session.shopId) else emptyList()
    }
    val open = tasks.value?.count { it["status"].str != "done" } ?: 0
    Screen("Việc", back = false, onRefresh = { tasks.reload() }) { pad ->
        LazyColumn(Modifier.fillMaxSize().padding(pad), contentPadding = ListEnd) {
            if (session.canManage) {
                item(key = "now") {
                    SectionTitle("Cần làm ngay")
                    Group {
                        NavRow(
                            "Cần duyệt", Icons.Filled.TaskAlt,
                            detail = if (counters.pendingApprovals > 0) "${counters.pendingApprovals} việc AI đang chờ bạn đồng ý" else "Không có gì đang chờ",
                            count = counters.pendingApprovals,
                        ) { nav.navigate("approvals") }
                        NavRow("Công việc", Icons.Filled.Checklist, detail = "$open việc đang mở", divider = false) { nav.navigate("tasks") }
                    }
                }
            } else {
                item { Text("Mục này dành cho chủ shop và quản lý.", color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(24.dp)) }
            }
            moduleSections(session.role, Tab.WORK, skip = setOf("approvals")) { nav.navigate("module/$it") }
        }
    }
}

private fun approvalSubject(type: String) = when (type) {
    "post" -> "Bài đăng"
    "comment" -> "Bình luận"
    "order" -> "Đơn hàng"
    "task" -> "Công việc"
    "schedule" -> "Lịch"
    "" -> ""
    else -> type
}

private fun approvalStatus(s: String) = when (s) {
    "pending" -> "Chờ duyệt"
    "approved" -> "Đã duyệt"
    "rejected" -> "Từ chối"
    else -> s
}

@Composable
fun ApprovalsScreen() {
    val session = LocalSession.current
    val counters = LocalCounters.current
    val scope = rememberCoroutineScope()
    var busyId by remember { mutableStateOf<Int?>(null) }
    var actionError by remember { mutableStateOf<String?>(null) }
    val state = rememberLoad(session.shopId) {
        session.api.approvals(session.shopId).sortedBy { if (it["status"].str == "pending") 0 else 1 }
            .also { list -> counters.pendingApprovals = list.count { it["status"].str == "pending" } }
    }

    fun decide(item: JsonElement, approved: Boolean) {
        val id = item["id"].int
        busyId = id
        actionError = null
        scope.launch {
            try {
                session.api.decide(session.shopId, id.toString(), approved)
                state.reload()
            } catch (e: ApiError.Unauthorized) {
                session.signedOutBy(e)
            } catch (e: Exception) {
                actionError = e.message
            } finally {
                busyId = null
            }
        }
    }

    Screen("Cần duyệt", onRefresh = { state.reload() }) { pad ->
        LoadBox(state, Modifier.padding(pad)) { list ->
            actionError?.let { ErrorBanner(it) }
            if (list.isEmpty()) {
                Text("Không có việc nào chờ duyệt.", color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(24.dp))
            }
            LazyColumn(Modifier.fillMaxSize(), contentPadding = ListEnd) {
                items(list, key = { it["id"].int }) { a ->
                    val status = a["status"].str
                    Group {
                        Column(Modifier.padding(16.dp)) {
                            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                                Chip(approvalSubject(a["subject_type"].str), Tone.INFO)
                                Chip(approvalStatus(status), toneFor(status))
                            }
                            Spacer(Modifier.height(8.dp))
                            Text(a["title"].str.ifBlank { "Việc cần duyệt" }, style = MaterialTheme.typography.bodyLarge)
                            if (a["note"].str.isNotBlank()) Text(a["note"].str, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                            if (status == "pending" && session.canManage) {
                                Spacer(Modifier.height(12.dp))
                                Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                                    Button(onClick = { decide(a, true) }, enabled = busyId == null, modifier = Modifier.weight(1f)) { Text("Duyệt") }
                                    OutlinedButton(onClick = { decide(a, false) }, enabled = busyId == null, modifier = Modifier.weight(1f)) { Text("Từ chối") }
                                }
                            }
                        }
                    }
                    Spacer(Modifier.height(10.dp))
                }
            }
        }
    }
}

private enum class TaskFilter(val label: String) { OPEN("Đang mở"), DONE("Xong"), ALL("Tất cả") }

@Composable
fun TasksScreen() {
    val session = LocalSession.current
    val scope = rememberCoroutineScope()
    var filter by rememberSaveable { mutableStateOf(TaskFilter.OPEN) }
    var adding by remember { mutableStateOf(false) }
    var message by remember { mutableStateOf<String?>(null) }
    var busy by remember { mutableStateOf(false) }
    val tasks = rememberLoad(session.shopId) { session.api.tasks(session.shopId) }
    val agents = rememberLoad(session.shopId, "agents") {
        runCatching { session.api.agents(session.shopId)["agents"].arr }.getOrDefault(emptyList())
    }

    fun act(block: suspend () -> String?) {
        busy = true
        message = null
        scope.launch {
            try {
                message = block()
                tasks.reload()
            } catch (e: ApiError.Unauthorized) {
                session.signedOutBy(e)
            } catch (e: Exception) {
                message = e.message
            } finally {
                busy = false
            }
        }
    }

    Screen("Công việc", onRefresh = { tasks.reload() }, actions = {
        IconButton(onClick = { adding = true }) { Icon(Icons.Filled.Add, contentDescription = "Thêm việc") }
    }) { pad ->
        Column(Modifier.fillMaxSize().padding(pad)) {
            Row(Modifier.horizontalScroll(rememberScrollState()).padding(horizontal = 12.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                TaskFilter.entries.forEach { f -> FilterChip(selected = filter == f, onClick = { filter = f }, label = { Text(f.label) }) }
            }
            message?.let { ErrorBanner(it) }
            LoadBox(tasks) { all ->
                val shown = all.filter {
                    when (filter) {
                        TaskFilter.OPEN -> it["status"].str != "done"
                        TaskFilter.DONE -> it["status"].str == "done"
                        TaskFilter.ALL -> true
                    }
                }
                if (shown.isEmpty()) Text("Chưa có việc nào.", color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(24.dp))
                LazyColumn(Modifier.fillMaxSize(), contentPadding = ListEnd) {
                    items(shown, key = { it["id"].int }) { t ->
                        val id = t["id"].int
                        val done = t["status"].str == "done"
                        val agentId = t["assignee_agent_id"].intOrNull
                        Row(Modifier.fillMaxWidth().padding(horizontal = 8.dp, vertical = 6.dp), verticalAlignment = Alignment.Top) {
                            Checkbox(checked = done, enabled = !busy, onCheckedChange = { checked ->
                                act { session.api.setTaskStatus(session.shopId, id, if (checked) "done" else "open"); null }
                            })
                            Column(Modifier.weight(1f).padding(top = 10.dp)) {
                                Text(t["title"].str, style = MaterialTheme.typography.bodyLarge)
                                if (t["detail"].str.isNotBlank()) Text(t["detail"].str, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 3)
                                val who = t["assignee_name"].str.ifBlank {
                                    agents.value?.firstOrNull { it["id"].int == agentId }?.get("name").str
                                }
                                if (who.isNotBlank()) Text("Giao cho: $who", style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.primary)
                                if (agentId != null && !done) {
                                    TextButton(enabled = !busy, onClick = {
                                        act {
                                            val r = session.api.runTaskAgent(session.shopId, id)["result"]
                                            r["replies"].arr.joinToString("\n") { it.str }.ifBlank { r["reason"].str.ifBlank { "AI đã nhận việc." } }
                                        }
                                    }) { Text("Giao AI làm ngay") }
                                }
                            }
                        }
                        HorizontalDivider(Modifier.padding(start = 56.dp), color = MaterialTheme.colorScheme.surfaceVariant)
                    }
                }
            }
        }
    }

    if (adding) {
        NewTaskDialog(
            agents = agents.value.orEmpty().filter { it["enabled"].bool != false },
            onDismiss = { adding = false },
            onCreate = { title, detail, agentId ->
                adding = false
                act { session.api.createTask(session.shopId, title, detail, agentId); null }
            },
        )
    }
}

@Composable
private fun NewTaskDialog(agents: List<JsonElement>, onDismiss: () -> Unit, onCreate: (String, String, Int?) -> Unit) {
    var title by rememberSaveable { mutableStateOf("") }
    var detail by rememberSaveable { mutableStateOf("") }
    var agentId by rememberSaveable { mutableStateOf<Int?>(null) }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Việc mới") },
        text = {
            Column {
                OutlinedTextField(title, { title = it }, label = { Text("Tên việc") }, singleLine = true, modifier = Modifier.fillMaxWidth())
                Spacer(Modifier.height(8.dp))
                OutlinedTextField(detail, { detail = it }, label = { Text("Chi tiết (không bắt buộc)") }, maxLines = 4, modifier = Modifier.fillMaxWidth())
                if (agents.isNotEmpty()) {
                    Spacer(Modifier.height(10.dp))
                    Text("Giao cho AI", style = MaterialTheme.typography.labelMedium)
                    Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        FilterChip(selected = agentId == null, onClick = { agentId = null }, label = { Text("Tự làm") })
                        agents.forEach { a ->
                            val id = a["id"].int
                            FilterChip(selected = agentId == id, onClick = { agentId = id }, label = { Text(a["name"].str) })
                        }
                    }
                }
            }
        },
        confirmButton = { TextButton(enabled = title.isNotBlank(), onClick = { onCreate(title.trim(), detail.trim(), agentId) }) { Text("Thêm") } },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Hủy") } },
    )
}

