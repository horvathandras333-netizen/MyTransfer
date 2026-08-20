package com.mytransfer.android

import android.content.ContentResolver
import android.os.PowerManager
import androidx.core.net.toUri
import java.io.OutputStream
import java.net.ServerSocket
import java.net.Socket
import java.net.URLEncoder
import java.nio.charset.StandardCharsets
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicBoolean

class ShareHttpServer(
    private val resolver: ContentResolver,
    private val repository: ShareRepository,
    private val wakeLock: PowerManager.WakeLock? = null,
    private val port: Int = PORT,
) {
    private val running = AtomicBoolean(false)
    private val clients = Executors.newCachedThreadPool()
    private var socket: ServerSocket? = null

    fun start() {
        if (!running.compareAndSet(false, true)) return
        socket = ServerSocket(port).apply { reuseAddress = true }
        clients.execute {
            while (running.get()) {
                try {
                    val client = socket?.accept() ?: break
                    clients.execute { client.use(::handle) }
                } catch (_: Exception) {
                    if (running.get()) stop()
                }
            }
        }
    }

    fun stop() {
        running.set(false)
        runCatching { socket?.close() }
        socket = null
        clients.shutdownNow()
    }

    private fun handle(client: Socket) {
        wakeLock?.acquire(MAX_TRANSFER_TIME_MS)
        client.soTimeout = 15_000
        try {
            val reader = client.getInputStream().bufferedReader(StandardCharsets.US_ASCII)
            val request = reader.readLine()?.split(' ') ?: return
            if (request.size < 2) return respond(client.getOutputStream(), 400, "Bad Request")
            val method = request[0]
            val token = ShareRoutes.tokenFromPath(method, request[1])
                ?: return respond(client.getOutputStream(), 404, "Not Found")

            while (true) {
                val header = reader.readLine() ?: break
                if (header.isEmpty()) break
            }

            val share = repository.findActive(token)
                ?: return respond(client.getOutputStream(), 404, "Not Found")
            val output = client.getOutputStream()
            try {
                val input = resolver.openInputStream(share.uri.toUri())
                    ?: return respond(output, 404, "File unavailable")
                input.use {
                    val encodedName = URLEncoder.encode(share.name, "UTF-8").replace("+", "%20")
                    output.write("HTTP/1.1 200 OK\r\n".toByteArray())
                    output.write("Content-Type: application/octet-stream\r\n".toByteArray())
                    if (share.size >= 0) output.write("Content-Length: ${share.size}\r\n".toByteArray())
                    output.write("Content-Disposition: attachment; filename*=UTF-8''$encodedName\r\n".toByteArray())
                    output.write("Cache-Control: no-store\r\nConnection: close\r\n\r\n".toByteArray())
                    if (method == "GET") it.copyTo(output, 64 * 1024)
                    output.flush()
                    if (method == "GET") repository.recordDownload(share.id)
                }
            } catch (_: Exception) {
                // Mobile connections can disappear mid-download; clients may retry.
            }
        } finally {
            if (wakeLock?.isHeld == true) wakeLock.release()
        }
    }

    private fun respond(output: OutputStream, status: Int, reason: String) {
        val body = "$status $reason\n".toByteArray()
        output.write("HTTP/1.1 $status $reason\r\nContent-Type: text/plain; charset=utf-8\r\nContent-Length: ${body.size}\r\nConnection: close\r\n\r\n".toByteArray())
        output.write(body)
        output.flush()
    }

    companion object {
        const val PORT = 8080
        private const val MAX_TRANSFER_TIME_MS = 30L * 60L * 1000L
    }
}
