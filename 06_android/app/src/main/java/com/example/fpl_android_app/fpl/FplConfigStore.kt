package com.example.fpl_android_app.fpl

import android.content.Context
import android.content.SharedPreferences
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/**
 * Keystore-backed verschluesselte lokale Ablage fuer die Databricks-/FPL-Konfiguration.
 *
 * Bewusst ohne androidx.security:security-crypto: der AES/GCM-Schluessel liegt direkt im
 * AndroidKeyStore (nicht extrahierbar), die Ciphertexte in einer normalen SharedPreferences.
 * Es werden nur die hier gelisteten Keys gespeichert - niemals FPL-Token/Cookies (die leben
 * in der WebView-Session bzw. im CookieManager) und niemals etwas aus .env.
 */
object FplConfigStore {

    val CONFIG_KEYS = listOf(
        "DATABRICKS_HOST",
        "DATABRICKS_TOKEN",
        "DATABRICKS_WAREHOUSE_ID",
        "GENIE_SPACE_ID",
        "FPL_MANAGER_ID",
        "DATABRICKS_PIPELINE_PATH",
    )

    private const val PREFS_NAME = "fpl_secure_config"
    private const val KEYSTORE = "AndroidKeyStore"
    private const val KEY_ALIAS = "fpl_config_master"
    private const val GCM_TAG_BITS = 128
    private const val GCM_IV_BYTES = 12

    fun load(context: Context): Map<String, String> {
        val prefs = prefs(context)
        val key = getOrCreateKey()
        return buildMap {
            for (name in CONFIG_KEYS) {
                val blob = prefs.getString(name, null) ?: continue
                decrypt(key, blob)?.let { put(name, it) }
            }
        }
    }

    fun save(context: Context, values: Map<String, String>) {
        val prefs = prefs(context)
        val key = getOrCreateKey()
        prefs.edit().apply {
            for (name in CONFIG_KEYS) {
                val value = values[name]?.trim().orEmpty()
                if (value.isEmpty()) remove(name) else putString(name, encrypt(key, value))
            }
            apply()
        }
    }

    fun clear(context: Context) {
        prefs(context).edit().clear().apply()
    }

    // ------------------------------------------------------------- internals

    private fun prefs(context: Context): SharedPreferences =
        context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)

    private fun getOrCreateKey(): SecretKey {
        val ks = KeyStore.getInstance(KEYSTORE).apply { load(null) }
        (ks.getEntry(KEY_ALIAS, null) as? KeyStore.SecretKeyEntry)?.let { return it.secretKey }

        val generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, KEYSTORE)
        generator.init(
            KeyGenParameterSpec.Builder(
                KEY_ALIAS,
                KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT,
            )
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setKeySize(256)
                .build()
        )
        return generator.generateKey()
    }

    private fun encrypt(key: SecretKey, plain: String): String {
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.ENCRYPT_MODE, key)
        val iv = cipher.iv
        require(iv.size == GCM_IV_BYTES)
        val ciphertext = cipher.doFinal(plain.toByteArray(Charsets.UTF_8))
        return Base64.encodeToString(iv + ciphertext, Base64.NO_WRAP)
    }

    private fun decrypt(key: SecretKey, blob: String): String? = try {
        val data = Base64.decode(blob, Base64.NO_WRAP)
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.DECRYPT_MODE, key, GCMParameterSpec(GCM_TAG_BITS, data, 0, GCM_IV_BYTES))
        String(cipher.doFinal(data, GCM_IV_BYTES, data.size - GCM_IV_BYTES), Charsets.UTF_8)
    } catch (_: Exception) {
        null
    }
}
