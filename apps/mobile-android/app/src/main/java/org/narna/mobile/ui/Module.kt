package org.narna.mobile.ui

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import org.narna.mobile.data.Catalog
import org.narna.mobile.data.ModuleRender
import org.narna.mobile.data.ModuleRow
import org.narna.mobile.data.Tab

/** Bottom space so the last row is not hidden behind the bottom bar or gesture area. */
val ListEnd = PaddingValues(bottom = 24.dp)

/** Module pages of a tab, grouped by section, each opening the generic module screen. */
fun LazyListScope.moduleSections(role: String, tab: Tab, skip: Set<String> = emptySet(), open: (String) -> Unit) {
    Catalog.sections(role, tab, skip).forEach { (section, pages) ->
        item(key = "sec-$section") {
            SectionTitle(section)
            Group {
                pages.forEachIndexed { i, p ->
                    NavRow(p.label, divider = i < pages.lastIndex) { open(p.id) }
                }
            }
        }
    }
}

@Composable
fun ModuleScreen(id: String) {
    if (id == "approvals") { ApprovalsScreen(); return }
    val session = LocalSession.current
    val page = Catalog.page(id)
    val allowed = page != null && Catalog.visible(session.role).any { it.id == id }
    val state = rememberLoad(session.shopId, id, session.role) {
        if (!allowed) emptyList() else ModuleRender.sections(id, session.api.modulePayload(session.shopId, id, session.role))
    }
    Screen(page?.label ?: "Mục", onRefresh = { state.reload() }) { pad ->
        if (!allowed) {
            Text("Bạn không có quyền xem mục này.", modifier = Modifier.padding(pad).padding(24.dp))
            return@Screen
        }
        LoadBox(state, Modifier.padding(pad)) { sections ->
            LazyColumn(Modifier.fillMaxSize(), contentPadding = ListEnd) {
                sections.forEach { s ->
                    item(key = "h-${s.id}") { SectionTitle(s.title) }
                    item(key = "g-${s.id}") {
                        Group {
                            if (s.rows.isEmpty()) {
                                Text("Chưa có gì ở đây.", color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(16.dp))
                            }
                            s.rows.forEachIndexed { i, r -> ModuleRowView(r, divider = i < s.rows.lastIndex) }
                        }
                    }
                }
            }
        }
    }
}

@Composable
fun ModuleRowView(r: ModuleRow, divider: Boolean) {
    Row(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 12.dp), verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f)) {
            Text(r.title, style = MaterialTheme.typography.bodyLarge)
            if (r.detail.isNotBlank()) {
                Spacer(Modifier.height(2.dp))
                Text(r.detail, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 3)
            }
        }
        if (r.badge.isNotBlank()) {
            Spacer(Modifier.width(8.dp))
            Chip(r.badge, toneFor(r.badge))
        }
    }
    if (divider) HorizontalDivider(Modifier.padding(start = 16.dp), color = MaterialTheme.colorScheme.surfaceVariant)
}
