package com.example.fpl_android_app.ui

import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import com.example.fpl_android_app.fpl.FplAppController

/**
 * Separates Log-Fenster: fast vollflaechiges Dialog-Fenster, von jedem Tab aus
 * ueber den "Logs"-Button in der TopAppBar erreichbar. Enthaelt ausschliesslich
 * technische Python-/Bridge-Logs (keine Briefing-Reports, keine Tokens/Cookies).
 */
@Composable
fun LogsWindow(
    app: FplAppController,
    onDismiss: () -> Unit,
) {
    Dialog(
        onDismissRequest = onDismiss,
        properties = DialogProperties(usePlatformDefaultWidth = false),
    ) {
        Surface(
            modifier = Modifier
                .fillMaxWidth()
                .fillMaxHeight(0.92f)
                .padding(12.dp),
            shape = MaterialTheme.shapes.large,
            tonalElevation = 6.dp,
        ) {
            Column(
                modifier = Modifier
                    .fillMaxSize()
                    .padding(16.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                Text("Logs", style = MaterialTheme.typography.headlineSmall)

                val status = when {
                    app.isRunning -> "Läuft: ${app.activeTaskLabel ?: "..."}"
                    app.lastRunOk == false -> "Fehler beim letzten Lauf"
                    app.lastRunOk == true -> "OK"
                    else -> "Bereit"
                }
                val statusColor = when {
                    app.isRunning -> MaterialTheme.colorScheme.primary
                    app.lastRunOk == false -> MaterialTheme.colorScheme.error
                    else -> MaterialTheme.colorScheme.onSurfaceVariant
                }
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    if (app.isRunning) {
                        CircularProgressIndicator(modifier = Modifier.width(16.dp))
                    }
                    Text(status, style = MaterialTheme.typography.bodyMedium, color = statusColor)
                    Text(
                        "${app.logs.size} Zeile(n)",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }

                HorizontalDivider()

                val scrollState = rememberScrollState()
                Box(
                    modifier = Modifier
                        .weight(1f)
                        .fillMaxWidth(),
                ) {
                    SelectionContainer {
                        Text(
                            text = app.logs.joinToString(separator = "\n"),
                            style = MaterialTheme.typography.bodySmall,
                            fontFamily = FontFamily.Monospace,
                            modifier = Modifier
                                .fillMaxSize()
                                .verticalScroll(scrollState),
                        )
                    }
                }
                // Auto-Scroll ans Ende bei neuen Zeilen.
                LaunchedEffect(app.logs.size) {
                    scrollState.animateScrollTo(scrollState.maxValue)
                }

                HorizontalDivider()

                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    val context = LocalContext.current
                    OutlinedButton(onClick = {
                        val clipboard =
                            context.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
                        clipboard.setPrimaryClip(
                            ClipData.newPlainText("FPL Logs", app.logsAsText()),
                        )
                    }) { Text("Kopieren") }
                    OutlinedButton(onClick = { app.clearLogs() }) { Text("Leeren") }
                    Spacer(Modifier.weight(1f))
                    Button(onClick = onDismiss) { Text("Schließen") }
                }
            }
        }
    }
}
