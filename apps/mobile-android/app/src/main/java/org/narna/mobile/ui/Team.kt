package org.narna.mobile.ui

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.AccountTree
import androidx.compose.material.icons.filled.SmartToy
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.launch
import org.narna.mobile.data.ApiError
import org.narna.mobile.data.Tab
import org.narna.mobile.data.arr
import org.narna.mobile.data.bool
import org.narna.mobile.data.get
import org.narna.mobile.data.int
import org.narna.mobile.data.str

private val builtinAgents = listOf(
    "Bán hàng" to "Trả lời khách, chốt đơn trên các kênh đã kết nối",
    "Chăm sóc khách hàng" to "Hỏi thăm sau mua, nhắc khách cũ, xử lý đổi trả",
)

@Composable
fun TeamTab() {
    val session = LocalSession.current
    val nav = LocalNav.current
    val scope = rememberCoroutineScope()
    var error by remember { mutableStateOf<String?>(null) }
    val agents = rememberLoad(session.shopId, session.role) {
        if (session.canManage) session.api.agents(session.shopId)["agents"].arr else emptyList()
    }

    Screen("Đội AI", back = false, onRefresh = { agents.reload() }) { pad ->
        LazyColumn(Modifier.fillMaxSize().padding(pad), contentPadding = ListEnd) {
            error?.let { e -> item { ErrorBanner(e) } }
            item(key = "builtin") {
                SectionTitle("Nhân viên AI có sẵn")
                Group {
                    builtinAgents.forEachIndexed { i, (name, job) ->
                        AgentRow(name, job, status = "Sẵn sàng", divider = i < builtinAgents.lastIndex)
                    }
                }
            }
            if (session.canManage) {
                item(key = "custom") {
                    SectionTitle("Nhân viên AI của shop")
                    Group {
                        val list = agents.value.orEmpty()
                        if (list.isEmpty()) {
                            Text(
                                if (agents.loading) "Đang tải…" else "Chưa có. Bạn có thể tạo thêm nhân viên AI trên bản web.",
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                                modifier = Modifier.padding(16.dp),
                            )
                        }
                        list.forEachIndexed { i, a ->
                            val id = a["id"].int
                            val enabled = a["enabled"].bool != false
                            AgentRow(
                                a["name"].str, a["purpose"].str.ifBlank { a["skill_name"].str },
                                status = null, divider = i < list.lastIndex,
                                switch = enabled,
                                onSwitch = { on ->
                                    scope.launch {
                                        try {
                                            session.api.setAgentEnabled(session.shopId, id, on)
                                            agents.reload()
                                        } catch (e: ApiError.Unauthorized) {
                                            session.signedOutBy(e)
                                        } catch (e: Exception) {
                                            error = e.message
                                        }
                                    }
                                },
                            )
                        }
                    }
                    SectionTitle("Điều phối")
                    Group {
                        NavRow("Trung tâm điều hành", Icons.Filled.AccountTree, detail = "Xem các phòng ban AI đang làm gì", divider = false) {
                            nav.navigate("module/company_command")
                        }
                    }
                }
            }
            moduleSections(session.role, Tab.TEAM, skip = setOf("company_command")) { nav.navigate("module/$it") }
        }
    }
}

@Composable
private fun AgentRow(
    name: String,
    detail: String,
    status: String?,
    divider: Boolean,
    switch: Boolean? = null,
    onSwitch: (Boolean) -> Unit = {},
) {
    Row(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 12.dp), verticalAlignment = Alignment.CenterVertically) {
        Icon(Icons.Filled.SmartToy, contentDescription = null, tint = MaterialTheme.colorScheme.primary)
        Spacer(Modifier.width(14.dp))
        Column(Modifier.weight(1f)) {
            Text(name, style = MaterialTheme.typography.bodyLarge)
            if (detail.isNotBlank()) Text(detail, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 2)
        }
        if (status != null) Chip(status, Tone.OK)
        if (switch != null) Switch(checked = switch, onCheckedChange = onSwitch)
    }
    if (divider) HorizontalDivider(Modifier.padding(start = 54.dp), color = MaterialTheme.colorScheme.surfaceVariant)
}
