package org.narna.mobile.ui

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.isImeVisible
import androidx.compose.foundation.layout.padding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.Chat
import androidx.compose.material.icons.filled.Checklist
import androidx.compose.material.icons.filled.Groups
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material.icons.filled.ShoppingBag
import androidx.compose.material3.Badge
import androidx.compose.material3.BadgedBox
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalContext
import androidx.navigation.NavGraph.Companion.findStartDestination
import androidx.navigation.NavType
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.currentBackStackEntryAsState
import androidx.navigation.compose.rememberNavController
import androidx.navigation.navArgument
import kotlinx.coroutines.launch
import org.narna.mobile.data.Phase
import org.narna.mobile.data.ShopSession
import org.narna.mobile.data.Tab
import org.narna.mobile.data.Today
import org.narna.mobile.data.get
import org.narna.mobile.data.str
import org.narna.mobile.widget.TodayWidget

@Composable
fun NanaApp(session: ShopSession, asked: String? = null, opened: () -> Unit = {}) {
    val context = LocalContext.current
    LaunchedEffect(Unit) { session.bootstrap() }
    LaunchedEffect(session.phase) { if (!session.hasKey) TodayWidget.save(context, null) }
    CompositionLocalProvider(LocalSession provides session) {
        when (session.phase) {
            Phase.SIGNED_OUT -> SignInScreen(session)
            Phase.LOADING -> Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) { CircularProgressIndicator() }
            Phase.NEEDS_SHOP -> CreateShopScreen(session)
            Phase.FAILED -> RetryScreen(session)
            Phase.READY -> key(session.shopId) { MainTabs(session, asked, opened) }
        }
    }
}

@Composable
private fun key(id: Int, content: @Composable () -> Unit) = androidx.compose.runtime.key(id) { content() }

@Composable
private fun RetryScreen(session: ShopSession) {
    val scope = rememberCoroutineScope()
    Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
        androidx.compose.foundation.layout.Column(horizontalAlignment = Alignment.CenterHorizontally) {
            Text(session.error ?: "Không kết nối được máy chủ.")
            Button(onClick = { scope.launch { session.loadShops() } }) { Text("Thử lại") }
            TextButton(onClick = { session.signOut() }) { Text("Đăng xuất") }
        }
    }
}

private data class TabItem(val tab: Tab, val route: String, val icon: ImageVector)

private val tabs = listOf(
    TabItem(Tab.CHAT, "chat", Icons.AutoMirrored.Filled.Chat),
    TabItem(Tab.WORK, "work", Icons.Filled.Checklist),
    TabItem(Tab.TEAM, "team", Icons.Filled.Groups),
    TabItem(Tab.SALES, "sales", Icons.Filled.ShoppingBag),
    TabItem(Tab.SETTINGS, "settings", Icons.Filled.Settings),
)

/** Shared counter so the Việc tab badge updates after approvals are decided. */
class Counters { var pendingApprovals by androidx.compose.runtime.mutableIntStateOf(0) }
val LocalCounters = androidx.compose.runtime.compositionLocalOf { Counters() }

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun MainTabs(session: ShopSession, asked: String?, opened: () -> Unit) {
    val context = LocalContext.current
    val nav = rememberNavController()
    val counters = remember { Counters() }
    val entry by nav.currentBackStackEntryAsState()
    val route = entry?.destination?.route
    val keyboard = WindowInsets.isImeVisible
    var lastTab by androidx.compose.runtime.saveable.rememberSaveable { androidx.compose.runtime.mutableStateOf("chat") }
    val activeTab = tabOf(route) ?: lastTab

    LaunchedEffect(session.shopId, session.role) {
        if (session.canManage) {
            counters.pendingApprovals = runCatching { session.api.approvals(session.shopId).count { it["status"].str == "pending" } }.getOrDefault(0)
        }
    }

    // The widget shows what the app just loaded, without waiting for its own next update.
    LaunchedEffect(session.overview, counters.pendingApprovals) {
        session.overview?.let { TodayWidget.save(context, Today(it["shop"]["name"].str, session.newOrders, session.needsHuman, counters.pendingApprovals)) }
    }
    LaunchedEffect(asked, entry != null) {
        // The first screen has to be there before another one can open over it.
        if (asked != null && entry != null) {
            nav.navigate(asked) { launchSingleTop = true }
            opened()
        }
    }

    CompositionLocalProvider(LocalNav provides nav, LocalCounters provides counters) {
        Scaffold(
            contentWindowInsets = WindowInsets(0),
            bottomBar = {
                if (!keyboard) NavigationBar {
                    tabs.forEach { item ->
                        val selected = activeTab == item.route
                        val badge = when (item.tab) {
                            Tab.WORK -> counters.pendingApprovals
                            Tab.SALES -> session.needsHuman + session.newOrders
                            else -> 0
                        }
                        NavigationBarItem(
                            selected = selected,
                            onClick = {
                                lastTab = item.route
                                nav.navigate(item.route) {
                                    popUpTo(nav.graph.findStartDestination().id) { saveState = true }
                                    launchSingleTop = true
                                    restoreState = true
                                }
                            },
                            icon = {
                                BadgedBox(badge = { if (badge > 0) Badge { Text(if (badge > 99) "99+" else "$badge") } }) {
                                    Icon(item.icon, contentDescription = null)
                                }
                            },
                            label = { Text(item.tab.label, maxLines = 1) },
                        )
                    }
                }
            },
        ) { padding ->
            NavHost(nav, startDestination = "chat", modifier = Modifier.padding(padding)) {
                composable("chat") { ChatTab() }
                composable("work") { WorkTab() }
                composable("team") { TeamTab() }
                composable("sales") { SalesTab() }
                composable("settings") { SettingsTab() }
                composable("tasks") { TasksScreen() }
                composable("approvals") { ApprovalsScreen() }
                composable("inbox") { InboxScreen() }
                composable("orders") { OrdersScreen() }
                composable("knowledge") { KnowledgeScreen() }
                composable("plan") { PlanScreen() }
                composable("apps") { SharedAppsScreen() }
                composable("thread/{id}", listOf(navArgument("id") { type = NavType.IntType })) {
                    ThreadScreen(it.arguments?.getInt("id") ?: 0)
                }
                composable("module/{id}") { ModuleScreen(it.arguments?.getString("id").orEmpty()) }
            }
        }
    }
}

/** Which tab a pushed screen belongs to, so the bottom bar keeps the right item selected. */
private fun tabOf(route: String?): String? = when {
    route == null -> null
    route in setOf("chat", "work", "team", "sales", "settings") -> route
    route in setOf("tasks", "approvals") -> "work"
    route in setOf("inbox", "orders") || route.startsWith("thread") -> "sales"
    route in setOf("knowledge", "plan", "apps") -> "settings"
    else -> null
}
