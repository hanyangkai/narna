package org.narna.mobile.data

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import kotlinx.serialization.json.JsonElement

enum class Phase { SIGNED_OUT, LOADING, NEEDS_SHOP, READY, FAILED }

/**
 * Sign-in state, the shop list and the current shop's overview. Same flow as iOS ShopSession:
 * key -> shops -> pick saved shop (or the first) -> overview. A rejected key is never kept.
 */
class ShopSession(val api: ShopApi, private val store: CredentialStore) {
    var phase by mutableStateOf(Phase.SIGNED_OUT); private set
    var shops by mutableStateOf<List<JsonElement>>(emptyList()); private set
    var currentId by mutableStateOf<Int?>(null); private set
    var overview by mutableStateOf<JsonElement?>(null); private set
    var role by mutableStateOf("owner"); private set
    var presets by mutableStateOf<List<JsonElement>>(emptyList()); private set
    var busy by mutableStateOf(false); private set
    var error by mutableStateOf<String?>(null)

    val current: JsonElement? get() = shops.firstOrNull { it["id"].int == currentId }
    val shopId: Int get() = currentId ?: 0
    val needsHuman: Int get() = overview["needs_human"].int
    val newOrders: Int get() = overview["new_orders"].int
    val todayOrders: Int get() = overview["today_orders"].int
    val hasKey: Boolean get() = !store.apiKey.isNullOrBlank()
    val canManage: Boolean get() = role != "staff"

    /** Sample presets only; a real pilot business profile is never offered to the public. */
    val publicPresets: List<JsonElement> get() = presets.filter { it["key"].str !in PRIVATE_PRESETS }

    suspend fun bootstrap() {
        if (store.apiKey.isNullOrBlank()) { phase = Phase.SIGNED_OUT; return }
        loadShops()
    }

    suspend fun signInWithKey(raw: String) {
        val key = raw.trim()
        if (!key.startsWith("uap_live_") && !key.startsWith("nana_m_")) {
            error = "Mã phải bắt đầu bằng uap_live_ hoặc nana_m_"
            return
        }
        signInUsing { key }
    }

    suspend fun signUp(email: String, name: String, password: String) =
        signInUsing { api.signUp(email.trim(), name.trim(), password) }

    suspend fun login(email: String, password: String) = signInUsing { api.login(email.trim(), password) }
    suspend fun memberLogin(email: String, password: String) = signInUsing { api.memberLogin(email.trim(), password) }

    private suspend fun signInUsing(obtain: suspend () -> String) {
        busy = true
        error = null
        try {
            val key = obtain()
            if (key.isBlank()) throw ApiError.Server(500, "Máy chủ không trả về khóa đăng nhập.", null)
            store.apiKey = key
            loadShops()
            if (phase == Phase.SIGNED_OUT || phase == Phase.FAILED) {
                store.apiKey = null
                phase = Phase.SIGNED_OUT
            }
        } catch (e: ApiError.Server) {
            error = if (e.status == 409) "Email này đã có tài khoản. Chọn Đăng nhập." else e.message
        } catch (e: Exception) {
            error = e.message
        } finally {
            busy = false
        }
    }

    suspend fun loadShops() {
        phase = Phase.LOADING
        try {
            shops = api.shops()
            if (shops.isEmpty()) {
                presets = runCatching { api.presets() }.getOrDefault(emptyList())
                phase = Phase.NEEDS_SHOP
                return
            }
            val saved = store.selectedShopId
            val pick = shops.firstOrNull { it["id"].int == saved } ?: shops.first()
            select(pick["id"].int)
        } catch (e: ApiError.Unauthorized) {
            store.apiKey = null
            error = e.message
            phase = Phase.SIGNED_OUT
        } catch (e: Exception) {
            error = e.message
            phase = Phase.FAILED
        }
    }

    suspend fun select(id: Int) {
        currentId = id
        store.selectedShopId = id
        refresh()
        phase = Phase.READY
    }

    suspend fun refresh() {
        val id = currentId ?: return
        try {
            overview = api.overview(id)
            role = runCatching { api.session(id)["role"].str }.getOrDefault("owner").ifBlank { "owner" }
        } catch (e: ApiError.Unauthorized) {
            signedOutBy(e)
        } catch (e: Exception) {
            error = e.message
        }
    }

    suspend fun createShop(preset: String?, name: String?) {
        busy = true
        error = null
        try {
            val shop = api.createShop(preset = preset, name = name)
            shops = api.shops()
            select(shop["id"].int.takeIf { it > 0 } ?: shops.first()["id"].int)
        } catch (e: Exception) {
            error = e.message
        } finally {
            busy = false
        }
    }

    /** Deletes the account on the server, then forgets everything on this phone. */
    suspend fun deleteAccount(): Boolean {
        busy = true
        error = null
        return try {
            api.deleteAccount()
            signOut()
            true
        } catch (e: Exception) {
            error = e.message
            false
        } finally {
            busy = false
        }
    }

    fun signedOutBy(e: ApiError) {
        signOut()
        error = e.message
    }

    fun signOut() {
        store.apiKey = null
        store.selectedShopId = null
        shops = emptyList()
        currentId = null
        overview = null
        role = "owner"
        phase = Phase.SIGNED_OUT
        error = null
    }

    companion object {
        val PRIVATE_PRESETS = setOf("huyenco")
    }
}
