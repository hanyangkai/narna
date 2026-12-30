package org.narna.mobile.data

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import okhttp3.HttpUrl.Companion.toHttpUrl
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.io.IOException
import java.util.concurrent.TimeUnit

sealed class ApiError(message: String) : Exception(message) {
    object Unauthorized : ApiError("Phiên đăng nhập đã hết hạn. Hãy đăng nhập lại.")
    object NotSignedIn : ApiError("Bạn chưa đăng nhập.")
    class Server(val status: Int, val detail: String, val code: String?) :
        ApiError(if (detail.isNotBlank()) detail else "Máy chủ báo lỗi ($status).")
    class Network(detail: String) : ApiError("Không kết nối được máy chủ. Kiểm tra mạng rồi thử lại. ($detail)")

    val isPlanLimit: Boolean get() = this is Server && (status == 402 || code == "plan_required" || code == "plan_limit")
}

/** The same `/v1/shop` and `/v1/auth` routes the iOS app and the seller web use. Bearer = account API key. */
class ShopApi(
    baseUrl: String,
    private val keyProvider: () -> String?,
    private val http: OkHttpClient = OkHttpClient.Builder()
        .connectTimeout(15, TimeUnit.SECONDS)
        .readTimeout(60, TimeUnit.SECONDS)
        .build(),
) {
    private val base = baseUrl.trimEnd('/')
    private val json = Json { ignoreUnknownKeys = true }
    private val jsonType = "application/json".toMediaType()

    suspend fun request(
        method: String,
        path: String,
        body: JsonElement? = null,
        query: Map<String, String> = emptyMap(),
        auth: Boolean = true,
    ): JsonElement = withContext(Dispatchers.IO) {
        val url = (base + path).toHttpUrl().newBuilder().apply {
            query.forEach { (k, v) -> addQueryParameter(k, v) }
        }.build()
        val builder = Request.Builder().url(url).header("Accept", "application/json")
        if (auth) {
            val key = keyProvider()?.takeIf { it.isNotBlank() } ?: throw ApiError.NotSignedIn
            builder.header("Authorization", "Bearer $key")
        }
        val payload = when {
            body != null -> json.encodeToString(JsonElement.serializer(), body).toRequestBody(jsonType)
            method == "GET" || method == "DELETE" -> null
            else -> "{}".toRequestBody(jsonType)
        }
        builder.method(method, payload)
        val response = try {
            http.newCall(builder.build()).execute()
        } catch (e: IOException) {
            throw ApiError.Network(e.message ?: e.javaClass.simpleName)
        }
        response.use { r ->
            val text = r.body?.string().orEmpty()
            val parsed = runCatching { json.parseToJsonElement(text) }.getOrNull()
            if (r.code == 401) throw ApiError.Unauthorized
            if (!r.isSuccessful) {
                val detail = parsed["detail"].let { d -> if (d is JsonObject || d.arr.isNotEmpty()) "Dữ liệu gửi lên không hợp lệ." else d.str }
                throw ApiError.Server(r.code, detail, parsed["code"].str.ifBlank { null })
            }
            parsed ?: JsonObject(emptyMap())
        }
    }

    suspend fun get(path: String, query: Map<String, String> = emptyMap(), auth: Boolean = true) =
        request("GET", path, null, query, auth)

    fun shop(shopId: Int, suffix: String = "") = "/v1/shop/shops/$shopId$suffix"

    // Account
    suspend fun signUp(email: String, name: String, password: String?): String {
        val body = jsonOf("email" to email, "name" to name, "password" to password?.ifBlank { null }, "product" to "shop")
        return request("POST", "/v1/auth/signup", body, auth = false)["apiKey"].str
    }
    suspend fun login(email: String, password: String): String =
        request("POST", "/v1/auth/login", jsonOf("email" to email, "password" to password), auth = false)["apiKey"].str
    suspend fun memberLogin(email: String, password: String): String =
        request("POST", "/v1/shop/member-login", jsonOf("email" to email, "password" to password), auth = false)["apiKey"].str
    suspend fun deleteAccount() { request("DELETE", "/v1/auth/account") }

    // Shops
    suspend fun shops(): List<JsonElement> = get("/v1/shop/shops")["shops"].arr
    suspend fun presets(): List<JsonElement> = get("/v1/shop/presets", auth = false)["presets"].arr
    suspend fun createShop(preset: String? = null, name: String? = null): JsonElement =
        request("POST", "/v1/shop/shops", if (preset != null) jsonOf("preset" to preset) else jsonOf("name" to name))["shop"] ?: JsonObject(emptyMap())
    suspend fun overview(shopId: Int) = get(shop(shopId))
    suspend fun session(shopId: Int) = get(shop(shopId, "/session"))

    // Chat with Nana
    suspend fun chat(shopId: Int, message: String) = request("POST", shop(shopId, "/assistant/chat"), jsonOf("message" to message))
    suspend fun chatHistory(shopId: Int) = get(shop(shopId, "/assistant/history"))["messages"].arr

    // Inbox & orders
    suspend fun conversations(shopId: Int, status: String?) =
        get(shop(shopId, "/conversations"), status?.let { mapOf("status" to it) } ?: emptyMap())["conversations"].arr
    suspend fun thread(shopId: Int, id: Int) = get(shop(shopId, "/conversations/$id"))
    suspend fun reply(shopId: Int, id: Int, text: String) = request("POST", shop(shopId, "/conversations/$id/reply"), jsonOf("text" to text))
    suspend fun takeover(shopId: Int, id: Int, on: Boolean) = request("PATCH", shop(shopId, "/conversations/$id"), jsonOf("human_takeover" to on))
    suspend fun orders(shopId: Int, status: String?) =
        get(shop(shopId, "/orders"), status?.let { mapOf("status" to it) } ?: emptyMap())["orders"].arr
    suspend fun setOrderStatus(shopId: Int, id: Int, status: String) = request("PATCH", shop(shopId, "/orders/$id"), jsonOf("status" to status))

    // Work & team
    suspend fun tasks(shopId: Int) = get(shop(shopId, "/tasks"))["tasks"].arr
    suspend fun createTask(shopId: Int, title: String, detail: String, agentId: Int?) =
        request("POST", shop(shopId, "/tasks"), jsonOf("title" to title, "detail" to detail, "assignee_agent_id" to agentId))
    suspend fun setTaskStatus(shopId: Int, id: Int, status: String) = request("PATCH", shop(shopId, "/tasks/$id"), jsonOf("status" to status))
    suspend fun runTaskAgent(shopId: Int, id: Int) = request("POST", shop(shopId, "/tasks/$id/run-agent"))
    suspend fun approvals(shopId: Int) = get(shop(shopId, "/approvals"))["approvals"].arr
    suspend fun decide(shopId: Int, id: String, approved: Boolean, note: String = "") =
        request("POST", shop(shopId, "/approvals/$id/decide"), jsonOf("status" to if (approved) "approved" else "rejected", "note" to note))
    suspend fun agents(shopId: Int) = get(shop(shopId, "/agents"))
    suspend fun setAgentEnabled(shopId: Int, id: Int, enabled: Boolean) = request("PATCH", shop(shopId, "/agents/$id"), jsonOf("enabled" to enabled))

    // Apps shared by link (the account's own key only, not a member's)
    suspend fun sharedApps() = get("/v1/apps")["apps"].arr

    // Knowledge
    suspend fun knowledge(shopId: Int) = get(shop(shopId, "/knowledge"))["knowledge"].obj ?: JsonObject(emptyMap())
    suspend fun saveKnowledge(shopId: Int, knowledge: JsonObject) = request("PUT", shop(shopId, "/knowledge"), jsonOf("knowledge" to knowledge))

    /** Loads the data behind one module page, same sources as the iOS app (ShopModuleViewModel). */
    suspend fun modulePayload(shopId: Int, pageId: String, role: String): JsonElement {
        fun merged(vararg pairs: Pair<String, JsonElement?>) = JsonObject(pairs.associate { (k, v) -> k to (v ?: kotlinx.serialization.json.JsonArray(emptyList())) })
        return when (pageId) {
            "company" -> get("/v1/company-templates")
            "company_mine" -> get("/v1/companies")
            "company_command", "company_ceo" -> {
                val listed = get("/v1/companies")
                val id = listed["companies"].arr.firstOrNull()["companyId"].str
                if (id.isBlank()) listed else get("/v1/companies/$id").let { it["company"] ?: it }
            }
            "helpers" -> merged("templates" to get("/v1/agent/templates")["templates"], "skills" to get("/v1/agent/skills")["skills"])
            "skills" -> get(shop(shopId, "/skills"))
            "automations" -> get(shop(shopId, "/automations"))
            "runs" -> merged("runs" to get(shop(shopId, "/workforce"))["runs"], "items" to get(shop(shopId, "/activity"))["items"])
            "approvals" -> get(shop(shopId, "/approvals"))
            "notifications" -> get(shop(shopId, "/notifications"))
            "ops" -> merged("reminders" to get(shop(shopId, "/crm/reminders"))["reminders"], "tasks" to get(shop(shopId, "/tasks"))["tasks"])
            "projects" -> get(shop(shopId, "/projects"))
            "documents" -> get(shop(shopId, "/documents"))
            "team", "members" -> get(shop(shopId, "/members"))
            "accounts" -> get(shop(shopId, "/pages"))
            "social" -> get(shop(shopId, "/posts"))
            "calendar" -> merged("items" to kotlinx.serialization.json.JsonArray(get(shop(shopId, "/posts"))["posts"].arr.filter { it["status"].str == "scheduled" }))
            "inbox" -> get(shop(shopId, "/conversations"))
            "comments" -> get(shop(shopId, "/comments"))
            "social_stats", "marketing" -> get(shop(shopId, "/analytics/social"))
            "stores" -> merged("shops" to kotlinx.serialization.json.JsonArray(shops().map { jsonOf("id" to it["id"].int, "name" to it["name"].str, "status" to it["plan_name"].str) }))
            "products" -> {
                val k = get(shop(shopId, "/knowledge"))
                if (role == "staff") k else {
                    val skus = runCatching { get(shop(shopId, "/product-skus"))["skus"] }.getOrNull()
                    JsonObject((k.obj ?: emptyMap()) + ("skus" to (skus ?: JsonObject(emptyMap()))))
                }
            }
            "faq", "policies" -> get(shop(shopId, "/knowledge"))
            "inventory" -> get(shop(shopId, "/inventory"))
            "customers" -> get(shop(shopId, "/crm/customers"))
            "shipping" -> merged("connections" to get(shop(shopId, "/shipping/connections"))["connections"], "shipments" to get(shop(shopId, "/shipments"))["shipments"])
            "fulfillment" -> get(shop(shopId, "/fulfillment"))
            "business", "sales" -> get(shop(shopId, "/dashboard"))
            "finance" -> get(shop(shopId, "/analytics/finance"))
            "memory" -> get(shop(shopId, "/memory"))
            "health", "channels" -> get(shop(shopId, "/integrations/health"))
            "workspace" -> get(shop(shopId))
            "security" -> get(shop(shopId, "/session"))
            else -> JsonObject(emptyMap())
        }
    }
}
