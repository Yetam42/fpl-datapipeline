package com.example.fpl_android_app.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.example.fpl_android_app.fpl.FplAppController

/**
 * Start-Tab: Briefing-Chat gegen run_briefing_json. Zeigt nur den sauberen
 * Report - technische Logs gehoeren ausschliesslich ins Log-Fenster.
 */
@Composable
fun BriefingTab(
    app: FplAppController,
    modifier: Modifier = Modifier,
) {
    Column(
        modifier = modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Text("Briefing", style = MaterialTheme.typography.titleLarge)
        Text(
            "Fragt den Briefing-Agenten (Genie) - Report unten, technische Details im Log-Fenster.",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )

        OutlinedTextField(
            value = app.briefingPrompt,
            onValueChange = { app.briefingPrompt = it },
            label = { Text("Prompt") },
            modifier = Modifier.fillMaxWidth(),
            minLines = 2,
        )

        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Button(
                enabled = !app.isRunning && app.briefingPrompt.isNotBlank(),
                onClick = { app.runBriefing() },
            ) { Text("Senden") }
            OutlinedButton(
                enabled = app.briefingConversationId != null || app.briefingHistory.isNotEmpty(),
                onClick = { app.resetChat() },
            ) { Text("Chat zurücksetzen") }
        }

        // Kontext-Status nur dezent - conversation_id wird nicht im Klartext gezeigt.
        Text(
            if (app.briefingConversationId != null || app.briefingHistory.isNotEmpty()) {
                "Kontext aktiv"
            } else {
                "Neuer Chat"
            },
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )

        // Live-Hinweis, waehrend ein Squad-Refresh laeuft (Briefing bleibt lesbar).
        if (app.isRunning && app.activeTaskLabel == FplAppController.TASK_SQUAD_REFRESH) {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(
                    "Squad Refresh läuft.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.primary,
                )
                TextButton(onClick = { app.showLogsWindow = true }) { Text("Live-Logs öffnen") }
            }
        }

        app.briefingError?.let { error ->
            HorizontalDivider()
            Text(
                "Fehler: $error",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.error,
            )
            TextButton(onClick = { app.showLogsWindow = true }) { Text("Logs öffnen") }
        }

        if (app.briefingDataWarnings.isNotEmpty()) {
            Text(
                "Hinweise zu den Daten (" + app.briefingDataWarnings.size + "): " +
                        app.briefingDataWarnings.take(3).joinToString(" | "),
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            TextButton(onClick = { app.showLogsWindow = true }) { Text("Logs öffnen") }
        }

        app.briefingReport?.let { report ->
            HorizontalDivider()
            Text(
                "Report" + (app.briefingIntent?.let { " (intent: $it)" } ?: ""),
                style = MaterialTheme.typography.titleSmall,
            )
            MarkdownText(
                markdown = report,
                modifier = Modifier.fillMaxWidth(),
            )
        }
    }
}
