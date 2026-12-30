package org.narna.mobile.data

/** What the home screen widget shows: counts only, never a customer's name or message. */
data class Today(val shop: String, val newOrders: Int, val needsHuman: Int, val approvals: Int)

/** Null when nobody is signed in or the account has no shop yet. Throws when the server cannot be reached. */
suspend fun loadToday(api: ShopApi, store: CredentialStore): Today? {
    if (store.apiKey.isNullOrBlank()) return null
    val id = store.selectedShopId ?: return null
    val overview = api.overview(id)
    // Staff may not read approvals. The other numbers still count.
    val approvals = runCatching { api.approvals(id).count { it["status"].str == "pending" } }.getOrDefault(0)
    return Today(overview["shop"]["name"].str, overview["new_orders"].int, overview["needs_human"].int, approvals)
}

/** The screens that the widget may open. Other apps can start MainActivity too, so nothing else is accepted. */
fun widgetRoute(value: String?): String? = value?.takeIf { it in setOf("orders", "inbox", "approvals") }

private val sharedAppUrl = Regex("https://narna\\.org/a/[A-Za-z0-9_-]{8,32}")

/** The account's shared apps that are open now and have a normal NARNA link. */
fun openSharedApps(apps: List<kotlinx.serialization.json.JsonElement>) =
    apps.filter { it["status"].str == "on" && sharedAppUrl.matches(it["url"].str) }
