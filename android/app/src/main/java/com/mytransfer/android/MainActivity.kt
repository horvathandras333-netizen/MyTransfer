package com.mytransfer.android

import android.Manifest
import android.content.ClipData
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.database.Cursor
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.OpenableColumns
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.ContentCopy
import androidx.compose.material.icons.outlined.DeleteOutline
import androidx.compose.material.icons.outlined.Share
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.ClipEntry
import androidx.compose.ui.platform.LocalClipboard
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.core.content.ContextCompat
import kotlinx.coroutines.launch
import java.net.Inet4Address
import java.net.NetworkInterface
import java.text.DateFormat
import java.util.Date

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        ContextCompat.startForegroundService(this, Intent(this, ShareService::class.java))
        setContent { MyTransferApp(ShareRepository.get(this)) }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun MyTransferApp(repository: ShareRepository) {
    val context = LocalContext.current
    val shares by repository.shares.collectAsState()
    val serverRunning by repository.serverRunning.collectAsState()
    val publicUrl by repository.publicUrl.collectAsState()
    val snackbar = remember { SnackbarHostState() }
    val scope = rememberCoroutineScope()
    var expiryDays by remember { mutableIntStateOf(7) }
    val host = remember { localIpv4Address() }
    val picker = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri != null) {
            runCatching {
                context.contentResolver.takePersistableUriPermission(uri, Intent.FLAG_GRANT_READ_URI_PERMISSION)
                val metadata = fileMetadata(context, uri)
                repository.create(uri, metadata.first, metadata.second, expiryDays)
            }.onFailure { scope.launch { snackbar.showSnackbar("Could not share that file: ${it.message}") } }
        }
    }
    val notifications = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { }
    LaunchedEffect(Unit) {
        if (Build.VERSION.SDK_INT >= 33 && ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
            notifications.launch(Manifest.permission.POST_NOTIFICATIONS)
        }
    }

    MaterialTheme(
        colorScheme = MaterialTheme.colorScheme.copy(
            primary = Color(0xFFE93416),
            background = Color(0xFFF8F7F5),
            surface = Color.White,
        ),
    ) {
        Scaffold(
            topBar = { TopAppBar(title = { Text("MyTransfer", fontWeight = FontWeight.Bold) }) },
            snackbarHost = { SnackbarHost(snackbar) },
        ) { padding ->
            LazyColumn(
                modifier = Modifier.fillMaxSize().padding(padding).padding(horizontal = 18.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                item {
                    Text("Share directly from this phone", style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.Bold)
                    Spacer(Modifier.height(6.dp))
                    Text(
                        if (!serverRunning) "Sharing is stopped."
                        else if (publicUrl != null) "Available publicly at $publicUrl"
                        else if (host == null) "Connect to Wi-Fi to create reachable links."
                        else "Available to devices on the same Wi-Fi network at $host.",
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                    if (!serverRunning) {
                        Spacer(Modifier.height(10.dp))
                        Button(onClick = {
                            ContextCompat.startForegroundService(context, Intent(context, ShareService::class.java))
                        }) { Text("Start sharing") }
                    }
                }
                item {
                    Row(horizontalArrangement = Arrangement.spacedBy(10.dp), verticalAlignment = Alignment.CenterVertically) {
                        Text("Expires")
                        FilterChip(selected = expiryDays == 3, onClick = { expiryDays = 3 }, label = { Text("3 days") })
                        FilterChip(selected = expiryDays == 7, onClick = { expiryDays = 7 }, label = { Text("7 days") })
                    }
                    Button(
                        onClick = { picker.launch(arrayOf("*/*")) },
                        enabled = serverRunning && host != null,
                        modifier = Modifier.fillMaxWidth(),
                    ) { Text("Choose a file") }
                }
                item { Text("Active shares", style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.Bold) }
                if (shares.isEmpty()) {
                    item {
                        Box(Modifier.fillMaxWidth().padding(vertical = 36.dp), contentAlignment = Alignment.Center) {
                            Text("No active shares", color = MaterialTheme.colorScheme.onSurfaceVariant)
                        }
                    }
                } else {
                    items(shares, key = Share::id) { share ->
                        ShareCard(
                            share = share,
                            link = if (serverRunning) {
                                publicUrl?.let { "$it/download/${share.token}" }
                                    ?: host?.let { "http://$it:${ShareHttpServer.PORT}/download/${share.token}" }
                            } else null,
                            onRevoke = { repository.revoke(share.id) },
                        )
                    }
                }
                item {
                    Text(
                        "Files are served directly from this device through a secure tunnel.",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier.padding(vertical = 16.dp),
                    )
                }
            }
        }
    }
}

@Composable
private fun ShareCard(share: Share, link: String?, onRevoke: () -> Unit) {
    val context = LocalContext.current
    val clipboard = LocalClipboard.current
    val scope = rememberCoroutineScope()
    Card(shape = RoundedCornerShape(16.dp), colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)) {
        Column(Modifier.fillMaxWidth().padding(16.dp)) {
            Text(share.name, fontWeight = FontWeight.SemiBold, maxLines = 2)
            Text(
                "${formatSize(share.size)} · expires ${DateFormat.getDateTimeInstance(DateFormat.MEDIUM, DateFormat.SHORT).format(Date(share.expiresAt))} · ${share.downloads} downloads",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            if (link != null) Text(link, style = MaterialTheme.typography.bodySmall, maxLines = 1)
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.End) {
                IconButton(onClick = {
                    if (link != null) scope.launch {
                        clipboard.setClipEntry(ClipEntry(ClipData.newPlainText("MyTransfer link", link)))
                    }
                }, enabled = link != null) {
                    Icon(Icons.Outlined.ContentCopy, contentDescription = "Copy link")
                }
                IconButton(onClick = {
                    if (link != null) context.startActivity(Intent.createChooser(Intent(Intent.ACTION_SEND).apply {
                        type = "text/plain"
                        putExtra(Intent.EXTRA_TEXT, link)
                    }, "Share link"))
                }, enabled = link != null) { Icon(Icons.Outlined.Share, contentDescription = "Share link") }
                IconButton(onClick = onRevoke) { Icon(Icons.Outlined.DeleteOutline, contentDescription = "Revoke share") }
            }
        }
    }
}

private fun fileMetadata(context: Context, uri: Uri): Pair<String, Long> {
    var name = "shared-file"
    var size = -1L
    val cursor: Cursor? = context.contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE), null, null, null)
    cursor?.use {
        if (it.moveToFirst()) {
            name = it.getString(0) ?: name
            if (!it.isNull(1)) size = it.getLong(1)
        }
    }
    return name to size
}

private fun localIpv4Address(): String? = runCatching {
    NetworkInterface.getNetworkInterfaces().toList()
        .flatMap { it.inetAddresses.toList() }
        .filterIsInstance<Inet4Address>()
        .firstOrNull { !it.isLoopbackAddress && it.isSiteLocalAddress }
        ?.hostAddress
}.getOrNull()

private fun formatSize(size: Long): String {
    if (size < 0) return "Unknown size"
    val units = arrayOf("B", "KB", "MB", "GB", "TB")
    var value = size.toDouble()
    var unit = 0
    while (value >= 1024 && unit < units.lastIndex) { value /= 1024; unit++ }
    return if (unit == 0) "$size B" else "%.1f %s".format(value, units[unit])
}
