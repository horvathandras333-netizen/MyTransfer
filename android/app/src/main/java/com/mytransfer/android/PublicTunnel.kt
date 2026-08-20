package com.mytransfer.android

import android.util.Log
import com.jcraft.jsch.JSch
import com.jcraft.jsch.Session
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.withContext
import java.io.BufferedReader
import java.io.InputStreamReader
import java.util.regex.Pattern

class PublicTunnel(private val localPort: Int) {
    private val _publicUrl = MutableStateFlow<String?>(null)
    val publicUrl: StateFlow<String?> = _publicUrl

    private var session: Session? = null
    private var isRunning = false

    private val urlPattern = Pattern.compile("https://[a-zA-Z0-9.-]+\\.lhr\\.life")

    suspend fun start() {
        if (isRunning) return
        isRunning = true

        withContext(Dispatchers.IO) {
            try {
                val jsch = JSch()
                session = jsch.getSession("nokey", "localhost.run", 22)
                session?.setConfig("StrictHostKeyChecking", "no")
                
                // Set keep-alive to maintain connection
                session?.serverAliveInterval = 15000
                session?.connect(30000)

                // Setup reverse port forwarding
                // This asks localhost.run to allocate a remote port (usually 80) and forward to our localPort
                session?.setPortForwardingR(80, "127.0.0.1", localPort)

                // Open a shell channel to read the banner/greeting which contains our URL
                val channel = session?.openChannel("shell")
                val input = channel?.inputStream
                channel?.connect()

                if (input != null) {
                    val reader = BufferedReader(InputStreamReader(input))
                    var line: String? = null
                    while (isRunning && reader.readLine().also { line = it } != null) {
                        line?.let {
                            Log.d("PublicTunnel", "Tunnel output: $it")
                            val matcher = urlPattern.matcher(it)
                            if (matcher.find()) {
                                val url = matcher.group(0)
                                _publicUrl.value = url
                                Log.i("PublicTunnel", "Extracted public URL: $url")
                            }
                        }
                    }
                }
            } catch (e: Exception) {
                Log.e("PublicTunnel", "SSH tunnel failed", e)
            } finally {
                stop()
            }
        }
    }

    fun stop() {
        isRunning = false
        _publicUrl.value = null
        try {
            session?.disconnect()
            session = null
        } catch (e: Exception) {
            Log.e("PublicTunnel", "Error stopping SSH session", e)
        }
    }
}
