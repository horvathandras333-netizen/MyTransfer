package com.mytransfer.android

data class Share(
    val id: String,
    val token: String,
    val uri: String,
    val name: String,
    val size: Long,
    val createdAt: Long,
    val expiresAt: Long,
    val downloads: Int = 0,
) {
    fun isExpired(now: Long = System.currentTimeMillis()): Boolean = expiresAt <= now
}

object ShareRoutes {
    fun tokenFromPath(method: String, path: String): String? {
        if (method != "GET" && method != "HEAD") return null
        val prefix = "/download/"
        val token = path.substringBefore('?').takeIf { it.startsWith(prefix) }?.removePrefix(prefix)
        return token?.takeIf { it.isNotBlank() && '/' !in it }
    }
}
