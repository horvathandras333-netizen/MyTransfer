package com.mytransfer.android

import android.annotation.SuppressLint
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.util.Base64
import androidx.core.content.edit
import androidx.core.net.toUri
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import org.json.JSONArray
import org.json.JSONObject
import java.security.SecureRandom
import java.util.UUID

class ShareRepository private constructor(private val context: Context) {
    private val preferences = context.getSharedPreferences("shares", Context.MODE_PRIVATE)
    private val mutableShares = MutableStateFlow(readShares())
    private val mutableServerRunning = MutableStateFlow(false)
    private val mutablePublicUrl = MutableStateFlow<String?>(null)
    val shares: StateFlow<List<Share>> = mutableShares
    val serverRunning: StateFlow<Boolean> = mutableServerRunning
    val publicUrl: StateFlow<String?> = mutablePublicUrl

    fun setServerRunning(running: Boolean) {
        mutableServerRunning.value = running
    }

    fun setPublicUrl(url: String?) {
        mutablePublicUrl.value = url
    }

    @Synchronized
    fun create(uri: Uri, name: String, size: Long, days: Int): Share {
        require(days == 3 || days == 7)
        val tokenBytes = ByteArray(24).also(SecureRandom()::nextBytes)
        val now = System.currentTimeMillis()
        val share = Share(
            id = UUID.randomUUID().toString(),
            token = Base64.encodeToString(tokenBytes, Base64.URL_SAFE or Base64.NO_WRAP or Base64.NO_PADDING),
            uri = uri.toString(),
            name = name,
            size = size,
            createdAt = now,
            expiresAt = now + days * 24L * 60L * 60L * 1000L,
        )
        update(mutableShares.value + share)
        return share
    }

    @Synchronized
    fun findActive(token: String): Share? =
        mutableShares.value.firstOrNull { it.token == token && !it.isExpired() }

    @Synchronized
    fun recordDownload(id: String) {
        update(mutableShares.value.map { if (it.id == id) it.copy(downloads = it.downloads + 1) else it })
    }

    @Synchronized
    fun revoke(id: String) {
        val removed = mutableShares.value.firstOrNull { it.id == id }
        val remaining = mutableShares.value.filterNot { it.id == id }
        update(remaining)
        if (removed != null && remaining.none { it.uri == removed.uri }) {
            runCatching {
                context.contentResolver.releasePersistableUriPermission(
                    removed.uri.toUri(),
                    Intent.FLAG_GRANT_READ_URI_PERMISSION,
                )
            }
        }
    }

    @Synchronized
    fun removeExpired() {
        val now = System.currentTimeMillis()
        mutableShares.value.filter { it.expiresAt <= now }.forEach { revoke(it.id) }
    }

    private fun update(value: List<Share>) {
        mutableShares.value = value.sortedByDescending(Share::createdAt)
        val json = JSONArray()
        mutableShares.value.forEach { share ->
            json.put(JSONObject().apply {
                put("id", share.id)
                put("token", share.token)
                put("uri", share.uri)
                put("name", share.name)
                put("size", share.size)
                put("createdAt", share.createdAt)
                put("expiresAt", share.expiresAt)
                put("downloads", share.downloads)
            })
        }
        preferences.edit { putString("items", json.toString()) }
    }

    private fun readShares(): List<Share> = runCatching {
        val json = JSONArray(preferences.getString("items", "[]"))
        buildList {
            for (index in 0 until json.length()) {
                val item = json.getJSONObject(index)
                add(Share(
                    id = item.getString("id"),
                    token = item.getString("token"),
                    uri = item.getString("uri"),
                    name = item.getString("name"),
                    size = item.getLong("size"),
                    createdAt = item.getLong("createdAt"),
                    expiresAt = item.getLong("expiresAt"),
                    downloads = item.optInt("downloads"),
                ))
            }
        }
    }.getOrDefault(emptyList())

    companion object {
        // This singleton stores applicationContext only; it cannot retain an Activity.
        @SuppressLint("StaticFieldLeak")
        @Volatile private var instance: ShareRepository? = null

        fun get(context: Context): ShareRepository = instance ?: synchronized(this) {
            instance ?: ShareRepository(context.applicationContext).also { instance = it }
        }
    }
}
