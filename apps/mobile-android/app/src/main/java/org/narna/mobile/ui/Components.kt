package org.narna.mobile.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.automirrored.filled.KeyboardArrowRight
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.compositionLocalOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.navigation.NavController
import org.narna.mobile.data.ApiError
import org.narna.mobile.data.ShopSession

val LocalSession = compositionLocalOf<ShopSession> { error("no session") }
val LocalNav = compositionLocalOf<NavController> { error("no nav") }

/** Result of a screen load: value, error text, and a way to reload. Signs out on an expired key. */
class Loaded<T> {
    var value by mutableStateOf<T?>(null)
    var error by mutableStateOf<String?>(null)
    var loading by mutableStateOf(true)
    var version by mutableIntStateOf(0)
    fun reload() { version++ }
}

@Composable
fun <T> rememberLoad(vararg keys: Any?, load: suspend () -> T): Loaded<T> {
    val session = LocalSession.current
    val state = remember(*keys) { Loaded<T>() }
    LaunchedEffect(*keys, state.version) {
        state.loading = true
        try {
            state.value = load()
            state.error = null
        } catch (e: ApiError.Unauthorized) {
            session.signedOutBy(e)
        } catch (e: Exception) {
            state.error = e.message ?: "Có lỗi xảy ra."
        } finally {
            state.loading = false
        }
    }
    return state
}

/** A screen with a top bar. Tab roots have no back arrow; pushed screens do. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun Screen(
    title: String,
    back: Boolean = true,
    onRefresh: (() -> Unit)? = null,
    actions: @Composable () -> Unit = {},
    content: @Composable (PaddingValues) -> Unit,
) {
    val nav = LocalNav.current
    Scaffold(
        contentWindowInsets = WindowInsets(0),
        topBar = {
            TopAppBar(
                title = { Text(title, maxLines = 1, overflow = TextOverflow.Ellipsis) },
                navigationIcon = {
                    if (back) IconButton(onClick = { nav.popBackStack() }) {
                        Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "Quay lại")
                    }
                },
                actions = {
                    actions()
                    if (onRefresh != null) IconButton(onClick = onRefresh) { Icon(Icons.Filled.Refresh, contentDescription = "Tải lại") }
                },
            )
        },
        content = content,
    )
}

@Composable
fun <T> LoadBox(state: Loaded<T>, modifier: Modifier = Modifier, content: @Composable (T) -> Unit) {
    val v = state.value
    when {
        v != null -> Column(modifier) {
            state.error?.let { ErrorBanner(it) }
            content(v)
        }
        state.loading -> Box(modifier.fillMaxSize(), contentAlignment = Alignment.Center) { CircularProgressIndicator() }
        else -> Column(modifier.fillMaxSize().padding(24.dp), verticalArrangement = Arrangement.Center, horizontalAlignment = Alignment.CenterHorizontally) {
            Text(state.error ?: "Chưa có dữ liệu.", color = MaterialTheme.colorScheme.onSurfaceVariant)
            Spacer(Modifier.padding(6.dp))
            androidx.compose.material3.OutlinedButton(onClick = { state.reload() }) { Text("Thử lại") }
        }
    }
}

@Composable
fun ErrorBanner(text: String) {
    Surface(color = MaterialTheme.colorScheme.errorContainer, shape = RoundedCornerShape(12.dp), modifier = Modifier.fillMaxWidth().padding(12.dp)) {
        Text(text, color = MaterialTheme.colorScheme.onErrorContainer, modifier = Modifier.padding(12.dp), style = MaterialTheme.typography.bodySmall)
    }
}

@Composable
fun SectionTitle(text: String) {
    Text(
        text.uppercase(),
        style = MaterialTheme.typography.labelMedium,
        color = MaterialTheme.colorScheme.onSurfaceVariant,
        modifier = Modifier.padding(start = 20.dp, end = 20.dp, top = 18.dp, bottom = 6.dp),
    )
}

/** Rounded group of rows, like an inset grouped list. */
@Composable
fun Group(content: @Composable () -> Unit) {
    Surface(
        shape = RoundedCornerShape(16.dp),
        color = MaterialTheme.colorScheme.surface,
        tonalElevation = 1.dp,
        modifier = Modifier.fillMaxWidth().padding(horizontal = 12.dp),
    ) { Column { content() } }
}

@Composable
fun NavRow(
    title: String,
    icon: ImageVector? = null,
    detail: String = "",
    count: Int = 0,
    divider: Boolean = true,
    onClick: () -> Unit,
) {
    Row(
        Modifier.fillMaxWidth().clickableRow(onClick).padding(horizontal = 16.dp, vertical = 14.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        if (icon != null) {
            Icon(icon, contentDescription = null, tint = MaterialTheme.colorScheme.primary)
            Spacer(Modifier.width(14.dp))
        }
        Column(Modifier.weight(1f)) {
            Text(title, style = MaterialTheme.typography.bodyLarge)
            if (detail.isNotBlank()) Text(detail, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 2, overflow = TextOverflow.Ellipsis)
        }
        if (count > 0) CountBadge(count)
        Icon(Icons.AutoMirrored.Filled.KeyboardArrowRight, contentDescription = null, tint = MaterialTheme.colorScheme.onSurfaceVariant)
    }
    if (divider) HorizontalDivider(Modifier.padding(start = 16.dp), color = MaterialTheme.colorScheme.surfaceVariant)
}

@Composable
fun CountBadge(n: Int) {
    Text(
        "$n",
        color = Color.White,
        style = MaterialTheme.typography.labelMedium.copy(fontWeight = FontWeight.Bold),
        modifier = Modifier.padding(end = 6.dp).background(Color(0xFFD94A38), RoundedCornerShape(10.dp)).padding(horizontal = 8.dp, vertical = 2.dp),
    )
}

@Composable
fun Chip(text: String, tone: Tone = Tone.MUTED) {
    if (text.isBlank()) return
    val (bg, fg) = when (tone) {
        Tone.OK -> Color(0xFFDFF5E6) to Color(0xFF1C6B36)
        Tone.WARN -> Color(0xFFFFF0D6) to Color(0xFF8A5300)
        Tone.BAD -> Color(0xFFFDE2DE) to Color(0xFF9C2A1B)
        Tone.INFO -> Color(0xFFDDEEFF) to Color(0xFF14508A)
        Tone.MUTED -> MaterialTheme.colorScheme.surfaceVariant to MaterialTheme.colorScheme.onSurfaceVariant
    }
    Text(text, color = fg, style = MaterialTheme.typography.labelSmall, modifier = Modifier.background(bg, RoundedCornerShape(8.dp)).padding(horizontal = 8.dp, vertical = 3.dp))
}

enum class Tone { OK, WARN, BAD, INFO, MUTED }

fun toneFor(status: String): Tone = when (status) {
    "done", "completed", "approved", "Đã kết nối", "Đang bật", "Đã duyệt", "connected" -> Tone.OK
    "pending", "needs_human", "Chờ duyệt", "Cần kiểm tra", "new", "open" -> Tone.WARN
    "rejected", "canceled", "failed", "Từ chối", "Chưa kết nối" -> Tone.BAD
    "confirmed", "shipping" -> Tone.INFO
    else -> Tone.MUTED
}

fun Modifier.clickableRow(onClick: () -> Unit): Modifier = this.clickable(onClick = onClick)
