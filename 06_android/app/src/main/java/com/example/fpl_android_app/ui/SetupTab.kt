package com.example.fpl_android_app.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.unit.dp
import com.example.fpl_android_app.fpl.FplAppController

private val CONFIG_FIELDS = listOf(
    "DATABRICKS_HOST" to "Databricks Host (z. B. https://adb-xxx.azuredatabricks.net)",
    "DATABRICKS_TOKEN" to "Databricks Token (bleibt lokal verschluesselt)",
    "DATABRICKS_WAREHOUSE_ID" to "Databricks Warehouse ID",
    "GENIE_SPACE_ID" to "Genie Space ID",
    "FPL_MANAGER_ID" to "FPL Manager ID",
    "DATABRICKS_PIPELINE_PATH" to "Databricks Pipeline Pfad (Workspace-Pfad des Repos)",
)

private const val FPL_TOKEN_KEY = "DATABRICKS_TOKEN"

/**
 * Setup-Tab: Config-Eingabe (Keystore-verschluesselt via FplConfigStore),
 * FPL-Login-WebView, Squad-Refresh-Test und SQL-Diagnose (query_sql).
 */
@Composable
fun SetupTab(
    app: FplAppController,
    modifier: Modifier = Modifier,
) {
    var showFullFetchConfirm by remember { mutableStateOf(false) }

    Column(
        modifier = modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Text("Setup", style = MaterialTheme.typography.titleLarge)
        Text(
            "Konfiguration wird Keystore-verschluesselt lokal gespeichert. " +
                    ".env / .fpl_browser_profile werden nie angefasst.",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )

        for ((key, label) in CONFIG_FIELDS) {
            OutlinedTextField(
                value = app.configValues[key] ?: "",
                onValueChange = { new ->
                    app.configValues = app.configValues + (key to new)
                    app.configSaved = false
                },
                label = { Text(label) },
                modifier = Modifier.fillMaxWidth(),
                singleLine = true,
                visualTransformation = if (key == FPL_TOKEN_KEY) {
                    PasswordVisualTransformation()
                } else {
                    VisualTransformation.None
                },
            )
        }

        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Button(onClick = { app.saveConfig() }) { Text("Config speichern") }
            OutlinedButton(onClick = { app.clearConfig() }) { Text("Löschen") }
        }
        if (app.configSaved) {
            Text("Gespeichert.", style = MaterialTheme.typography.bodySmall, color = Color(0xFF2E7D32))
        }

        HorizontalDivider()

        Button(onClick = { app.showWebView = true }) {
            Text("FPL Login (WebView)")
        }
        Text(
            "Cookies: " + if (app.cookiesCaptured) "erfasst" else "nicht erfasst",
            style = MaterialTheme.typography.bodySmall,
        )
        Text(
            "Token: " + if (app.tokenCaptured) "erfasst" else "nicht erfasst",
            style = MaterialTheme.typography.bodySmall,
        )

        HorizontalDivider()

        Text("Daten laden (Bronze-Refresh)", style = MaterialTheme.typography.titleSmall)
        Text(
            "Beide Läufe teilen denselben Busy-Guard und schreiben ins Log-Fenster.",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Button(
                enabled = !app.isRunning && app.tokenCaptured && app.cookiesCaptured,
                onClick = { app.startSquadRefresh() },
            ) { Text("Fetch my squad data") }
            Button(
                enabled = !app.isRunning && app.tokenCaptured && app.cookiesCaptured,
                onClick = { showFullFetchConfirm = true },
            ) { Text("Fetch all data") }
        }
        Row(verticalAlignment = Alignment.CenterVertically) {
            TextButton(onClick = { app.showLogsWindow = true }) { Text("Logs öffnen") }
        }
        Text(
            "Fetch all data lädt die Daten aller FPL-Spieler (inkl. Historie) – " +
                    "der Lauf dauert deutlich länger als der Squad-Refresh.",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
        if (app.isRunning && (app.activeTaskLabel == FplAppController.TASK_SQUAD_REFRESH ||
                    app.activeTaskLabel == FplAppController.TASK_FULL_REFRESH)
        ) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                CircularProgressIndicator(modifier = Modifier.height(16.dp))
                Spacer(Modifier.padding(start = 8.dp))
                Text("Läuft: ${app.activeTaskLabel} ...", style = MaterialTheme.typography.bodySmall)
            }
        }
        app.squadResultText?.let { summary ->
            SelectionContainer {
                Text(
                    "squad_only: $summary",
                    style = MaterialTheme.typography.bodySmall,
                    fontFamily = FontFamily.Monospace,
                )
            }
        }
        app.fullResultText?.let { summary ->
            SelectionContainer {
                Text(
                    "full: $summary",
                    style = MaterialTheme.typography.bodySmall,
                    fontFamily = FontFamily.Monospace,
                )
            }
        }

        if (showFullFetchConfirm) {
            AlertDialog(
                onDismissRequest = { showFullFetchConfirm = false },
                title = { Text("Fetch all data starten?") },
                text = {
                    Text(
                        "Es werden die Daten aller FPL-Spieler geladen (Bootstrap, Fixtures, " +
                                "Historie pro Spieler) und die Pipeline gefahren. Der Lauf kann " +
                                "deutlich länger dauern als der Squad-Refresh."
                    )
                },
                confirmButton = {
                    TextButton(onClick = {
                        showFullFetchConfirm = false
                        app.startFullRefresh()
                    }) { Text("Starten") }
                },
                dismissButton = {
                    TextButton(onClick = { showFullFetchConfirm = false }) { Text("Abbrechen") }
                },
            )
        }

        HorizontalDivider()

        SqlDiagnoseSection(app)
    }
}

/** Aufklappbarer Bereich mit dem bisherigen query_sql-Test. */
@Composable
private fun SqlDiagnoseSection(app: FplAppController) {
    TextButton(onClick = { app.sqlExpanded = !app.sqlExpanded }) {
        Text(if (app.sqlExpanded) "▾ SQL-Diagnose" else "▸ SQL-Diagnose")
    }
    if (app.sqlExpanded) {
        OutlinedTextField(
            value = app.sqlQuery,
            onValueChange = { app.sqlQuery = it },
            label = { Text("SQL Statement") },
            modifier = Modifier.fillMaxWidth(),
            minLines = 2,
        )
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Button(
                enabled = !app.isRunning && app.sqlQuery.isNotBlank(),
                onClick = { app.runSqlQuery() },
            ) { Text("Test: SQL Query") }
            TextButton(onClick = { app.showLogsWindow = true }) { Text("Logs öffnen") }
        }
        app.sqlResultText?.let { summary ->
            SelectionContainer {
                Text(
                    summary,
                    style = MaterialTheme.typography.bodySmall,
                    fontFamily = FontFamily.Monospace,
                )
            }
        }
    }
}
