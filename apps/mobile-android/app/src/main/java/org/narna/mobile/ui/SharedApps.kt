package org.narna.mobile.ui

import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import kotlinx.serialization.json.JsonElement
import org.narna.mobile.data.get
import org.narna.mobile.data.openSharedApps
import org.narna.mobile.data.str
import org.narna.mobile.widget.pinSharedApp

/** Apps that this account shared by link, to put on the home screen. */
@Composable
fun SharedAppsScreen() {
    val session = LocalSession.current
    val context = LocalContext.current
    var apps by remember { mutableStateOf<List<JsonElement>?>(null) }
    var error by remember { mutableStateOf<String?>(null) }

    LaunchedEffect(Unit) {
        try {
            apps = openSharedApps(session.api.sharedApps())
        } catch (e: Exception) {
            error = e.message
        }
    }

    Screen("App đã chia sẻ") { pad ->
        LazyColumn(Modifier.fillMaxSize().padding(pad), contentPadding = ListEnd) {
            error?.let { e -> item { ErrorBanner(e) } }
            item {
                Text(
                    when {
                        apps == null && error == null -> "Đang tải…"
                        apps?.isEmpty() == true -> "Chưa có app nào. Nhờ NARNA làm một app trong chat trên narna.org, rồi bấm Chia sẻ link."
                        else -> "Chạm vào một app để đưa biểu tượng ra màn hình chính. App mở bằng trình duyệt."
                    },
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.padding(20.dp),
                )
            }
            val rows = apps.orEmpty()
            if (rows.isNotEmpty()) item {
                Group {
                    rows.forEachIndexed { i, app ->
                        NavRow(app["title"].str, divider = i < rows.lastIndex) {
                            if (!pinSharedApp(context, app["id"].str, app["title"].str, app["url"].str)) {
                                error = "Màn hình chính của máy này không cho thêm biểu tượng. Hãy mở link bằng Chrome, bấm ⋮ rồi chọn Thêm vào màn hình chính."
                            }
                        }
                    }
                }
            }
        }
    }
}
