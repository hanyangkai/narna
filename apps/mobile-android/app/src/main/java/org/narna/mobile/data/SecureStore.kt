package org.narna.mobile.data

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

interface CredentialStore {
    var apiKey: String?
    var selectedShopId: Int?
}

/** API key encrypted with an Android Keystore AES key; the selected shop id in plain prefs. */
class SecureStore(context: Context) : CredentialStore {
    private val prefs = context.getSharedPreferences("nana_shop", Context.MODE_PRIVATE)
    private val alias = "nana_shop_api_key"

    private fun key(): SecretKey {
        val ks = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (ks.getKey(alias, null) as? SecretKey)?.let { return it }
        val gen = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore")
        gen.init(
            KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .build()
        )
        return gen.generateKey()
    }

    override var apiKey: String?
        get() {
            val stored = prefs.getString("k", null) ?: return null
            return runCatching {
                val (iv, data) = stored.split(":").map { Base64.decode(it, Base64.NO_WRAP) }
                val c = Cipher.getInstance("AES/GCM/NoPadding")
                c.init(Cipher.DECRYPT_MODE, key(), GCMParameterSpec(128, iv))
                String(c.doFinal(data), Charsets.UTF_8)
            }.getOrNull()
        }
        set(value) {
            if (value.isNullOrBlank()) { prefs.edit().remove("k").apply(); return }
            val c = Cipher.getInstance("AES/GCM/NoPadding")
            c.init(Cipher.ENCRYPT_MODE, key())
            val enc = Base64.encodeToString(c.iv, Base64.NO_WRAP) + ":" +
                Base64.encodeToString(c.doFinal(value.toByteArray(Charsets.UTF_8)), Base64.NO_WRAP)
            prefs.edit().putString("k", enc).apply()
        }

    override var selectedShopId: Int?
        get() = prefs.getInt("shop", 0).takeIf { it > 0 }
        set(value) { prefs.edit().putInt("shop", value ?: 0).apply() }
}

class MemoryStore(override var apiKey: String? = null, override var selectedShopId: Int? = null) : CredentialStore
