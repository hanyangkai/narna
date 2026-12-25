package org.narna.mobile.data

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.doubleOrNull
import kotlinx.serialization.json.longOrNull

/** Small helpers so screens can read the shop API's JSON without a model class per endpoint. */
operator fun JsonElement?.get(key: String): JsonElement? = (this as? JsonObject)?.get(key)

val JsonElement?.obj: JsonObject? get() = this as? JsonObject
val JsonElement?.arr: List<JsonElement> get() = (this as? JsonArray)?.toList() ?: emptyList()

val JsonElement?.str: String
    get() = when (val p = this) {
        null, is JsonNull -> ""
        is JsonPrimitive -> if (p.isString) p.content else p.content
        else -> ""
    }

val JsonElement?.int: Int get() = ((this as? JsonPrimitive)?.longOrNull ?: (this as? JsonPrimitive)?.doubleOrNull?.toLong() ?: 0L).toInt()
val JsonElement?.intOrNull: Int? get() = (this as? JsonPrimitive)?.takeIf { it !is JsonNull }?.longOrNull?.toInt()
val JsonElement?.bool: Boolean? get() = (this as? JsonPrimitive)?.takeIf { it !is JsonNull }?.booleanOrNull

/** Human text for any JSON value, same rules as the iOS module renderer. */
fun JsonElement?.display(): String = when (val v = this) {
    null, is JsonNull -> ""
    is JsonPrimitive -> when {
        v.isString -> v.content
        v.booleanOrNull != null -> if (v.booleanOrNull == true) "Có" else "Không"
        else -> v.content
    }
    is JsonArray -> "${v.size} mục"
    is JsonObject -> ""
}

fun jsonOf(vararg pairs: Pair<String, Any?>): JsonObject = JsonObject(pairs.associate { (k, v) -> k to toJson(v) })

private fun toJson(v: Any?): JsonElement = when (v) {
    null -> JsonNull
    is JsonElement -> v
    is String -> JsonPrimitive(v)
    is Number -> JsonPrimitive(v)
    is Boolean -> JsonPrimitive(v)
    is Map<*, *> -> JsonObject(v.entries.associate { (k, x) -> k.toString() to toJson(x) })
    is List<*> -> JsonArray(v.map { toJson(it) })
    else -> JsonPrimitive(v.toString())
}
