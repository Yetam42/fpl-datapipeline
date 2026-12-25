package com.example.fpl_android_app.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.example.fpl_android_app.fpl.FplAppController
import com.example.fpl_android_app.fpl.FplQueries
import com.example.fpl_android_app.fpl.GwHistoryRow
import com.example.fpl_android_app.fpl.KaderData
import com.example.fpl_android_app.fpl.SquadPlayer

/**
 * Kader-Tab: mobile Umsetzung des "My Squad Audit"-Bereichs aus 05_agent/app.py
 * auf Basis der exakten query_sql-Abfragen (my_squad_metrics + fact_manager_gameweek).
 *
 * Zustand/Laden liegen im FplAppController (sequenziell, Busy-Guard, Cache) -
 * hier nur die Darstellung.
 */
@Composable
fun KaderScreen(
    app: FplAppController,
    modifier: Modifier = Modifier,
) {
    // Einmaliges Auto-Laden nur wenn noch keine Daten im Cache liegen.
    LaunchedEffect(Unit) { app.maybeAutoLoadKader() }

    Column(
        modifier = modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text("Kader", style = MaterialTheme.typography.titleLarge, modifier = Modifier.weight(1f))
            Button(
                enabled = !app.isRunning,
                onClick = { app.loadKader(force = true) },
            ) { Text("Aktualisieren") }
        }

        if (app.isRunning && app.activeTaskLabel == FplAppController.TASK_KADER) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                CircularProgressIndicator(modifier = Modifier.size(16.dp), strokeWidth = 2.dp)
                Spacer(Modifier.width(8.dp))
                Text(
                    "Lade Kader-Daten (my_squad_metrics, fact_manager_gameweek) ...",
                    style = MaterialTheme.typography.bodySmall,
                )
            }
        }

        app.kaderError?.let { error ->
            ErrorCard(
                message = error,
                logsEnabled = true,
                onOpenLogs = { app.showLogsWindow = true },
                onRetry = { app.loadKader(force = true) },
            )
        }

        val data = app.kaderData
        if (data == null && app.kaderError == null && !app.isRunning) {
            Text(
                "Noch keine Kader-Daten geladen. \"Aktualisieren\" führt die beiden " +
                        "query_sql-Abfragen (my_squad_metrics + fact_manager_gameweek) aus.",
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }

        data?.let { KaderContent(it) }

        app.kaderLastUpdated?.let { ts ->
            Text(
                "Zuletzt aktualisiert: ${formatTimestamp(ts)}",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
    }
}

// ================================================================== Inhalt

@Composable
private fun KaderContent(data: KaderData) {
    val players = data.squad.players
    if (players.isEmpty()) {
        // Wie app.py: leeres Resultset explizit melden statt leerer Screen.
        Card(
            colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.errorContainer),
        ) {
            Text(
                "Keine Live-Squad-Daten in my_squad_metrics gefunden. " +
                        "Bitte erst \"Fetch my squad data\" im Setup-Tab ausführen " +
                        "(Bronze → Silver → Gold).",
                modifier = Modifier.padding(12.dp),
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onErrorContainer,
            )
        }
        return
    }

    val starters = players.filter { it.isStarter }
    val bench = players.filter { !it.isStarter }

    // 1) KPI-Metriken (app.py: 4x st.metric) - mobil in 2er-Reihen.
    KpiRow {
        KpiCard(label = "Bank", value = "£${formatValue(data.squad.bankM)}m", modifier = Modifier.weight(1f))
        KpiCard(
            label = "Squad Value",
            value = "£${formatValue(data.squad.teamValueM)}m",
            modifier = Modifier.weight(1f)
        )
    }
    KpiRow {
        KpiCard(
            label = "Free Transfers",
            value = if (data.squad.freeTransfersUnlimited) {
                "Unlimited"
            } else {
                formatValue(data.squad.freeTransfers?.toDouble(), 0)
            },
            modifier = Modifier.weight(1f),
        )
        KpiCard(
            label = "Available Chips",
            value = data.squad.availableChips ?: "-",
            modifier = Modifier.weight(1f),
        )
    }

    HorizontalDivider()

    // 2) Starter-Audit-Flags (identische Regel wie app.py).
    StarterAuditSection(starters)

    HorizontalDivider()

    // 3) Starting XI nach Horizon Index 3GW (app.py: st.bar_chart).
    Text("Starting XI (Horizon Index 3GW)", style = MaterialTheme.typography.titleMedium)
    HorizontalBarChart(
        entries = starters
            .sortedByDescending { it.horizonIndex3gw ?: Double.NEGATIVE_INFINITY }
            .map { BarEntry(label = it.playerName ?: "-", value = it.horizonIndex3gw) },
        decimals = 1,
    )

    HorizontalDivider()

    // 4) Formations-/Spielfeld-Ansicht (mobilgerechte Ergänzung zur Balkenansicht).
    Text("Formations-Ansicht (Starting XI)", style = MaterialTheme.typography.titleMedium)
    FormationPitch(starters)

    HorizontalDivider()

    // 5) Optimal Bench Order (app.py: st.dataframe).
    Text("Optimal Bench Order", style = MaterialTheme.typography.titleMedium)
    DataTable(
        headers = listOf("Slot", "Player", "Pos", "Team", "Horizon 3GW", "Next 3 Opponents"),
        rows = bench
            .sortedByDescending { it.horizonIndex3gw ?: Double.NEGATIVE_INFINITY }
            .map { p ->
                listOf(
                    formatValue(p.slot?.toDouble(), 0),
                    p.playerName ?: "-",
                    p.position ?: "-",
                    p.team ?: "-",
                    formatValue(p.horizonIndex3gw),
                    p.next3Opponents ?: "-",
                )
            },
    )

    HorizontalDivider()

    // 6) Full 15-Man Squad Breakdown (app.py: st.dataframe, Spalten identisch).
    Text("Full 15-Man Squad Breakdown", style = MaterialTheme.typography.titleMedium)
    SquadBreakdownTable(players)

    HorizontalDivider()

    // 7) GW-Nettopunkte vs. globaler Durchschnitt (app.py: st.bar_chart, 2 Serien).
    Text("Gameweek Net Points vs. Global Average", style = MaterialTheme.typography.titleMedium)
    GroupedBarChart(
        entries = data.gwHistory.map { row ->
            GroupedBarEntry(
                label = row.gameweekId?.let { "GW$it" } ?: "?",
                values = listOf(row.netGwPoints, row.averageEntryScore),
            )
        },
        seriesLabels = listOf("Netto-Punkte", "Ø alle Manager"),
        decimals = 1,
    )
    GwHistorySummary(data.gwHistory)
}

@Composable
private fun KpiRow(content: @Composable androidx.compose.foundation.layout.RowScope.() -> Unit) {
    Row(
        horizontalArrangement = Arrangement.spacedBy(8.dp),
        content = content,
    )
}

// ==================================================== Starter-Audit (wie app.py)

/**
 * app.py-Logik 1:1: riskante Starter = status != 'a' ODER suspension_risk ODER
 * p_play < 0.75 ODER horizon_index_3gw < 3.0 (null-Werte werden wie NaN
 * behandelt: Vergleich schlaegt fehl -> kein Flag).
 */
private fun riskyStarters(starters: List<SquadPlayer>): List<SquadPlayer> =
    starters.filter { p ->
        p.isStarter && (
                (p.status != null && p.status != "a") ||
                        p.suspensionRisk ||
                        (p.pPlay != null && p.pPlay < 0.75) ||
                        (p.horizonIndex3gw != null && p.horizonIndex3gw < 3.0)
                )
    }

@Composable
private fun StarterAuditSection(starters: List<SquadPlayer>) {
    val risky = riskyStarters(starters)
    if (risky.isEmpty()) {
        Text(
            "✅ Alle 11 Starter sind fit (status = 'a'), nailed (p_play >= 0.75) " +
                    "und ohne Karten-Risiko.",
            style = MaterialTheme.typography.bodyMedium,
            color = fplGoodColor(),
        )
    } else {
        Card(
            colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.errorContainer),
            modifier = Modifier.fillMaxWidth(),
        ) {
            Column(
                modifier = Modifier.padding(12.dp),
                verticalArrangement = Arrangement.spacedBy(6.dp),
            ) {
                Text(
                    "⚠️ Starter Audit Flags",
                    style = MaterialTheme.typography.titleSmall,
                    color = MaterialTheme.colorScheme.onErrorContainer,
                )
                risky.forEach { p ->
                    Text(
                        buildString {
                            append("• ${p.playerName ?: "-"} (${p.team ?: "-"}) — ")
                            append("status: ${p.status ?: "-"}, ")
                            append("p_play: ${formatValue(p.pPlay, 2)}, ")
                            append("Karten-Risiko: ${if (p.suspensionRisk) "ja" else "nein"}, ")
                            append("horizon: ${formatValue(p.horizonIndex3gw, 1)}")
                        },
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onErrorContainer,
                    )
                }
            }
        }
    }
}

// ===================================================== Squad-Breakdown-Tabelle

/** Spalten exakt wie in app.py (Full 15-Man Squad Breakdown). */
@Composable
private fun SquadBreakdownTable(players: List<SquadPlayer>) {
    val headers = listOf(
        "Slot", "Starter", "C", "VC", "Player", "Pos", "Team",
        "In £m", "Sell £m", "Now £m", "Status", "Card Risk",
        "p_play", "Form", "Next 3 Opponents", "FDR 3", "Horizon 3GW",
    )
    val colStatus = headers.indexOf("Status")
    val colProb = headers.indexOf("p_play")
    val colFdr = headers.indexOf("FDR 3")
    DataTable(
        headers = headers,
        rows = players.map { p ->
            listOf(
                formatValue(p.slot?.toDouble(), 0),
                if (p.isStarter) "ja" else "nein",
                if (p.isCaptain) "C" else "",
                if (p.isViceCaptain) "VC" else "",
                p.playerName ?: "-",
                p.position ?: "-",
                p.team ?: "-",
                formatValue(p.purchasePriceM),
                formatValue(p.sellingPriceM),
                formatValue(p.currentPriceM),
                p.status ?: "-",
                if (p.suspensionRisk) "ja" else "nein",
                formatValue(p.pPlay, 2),
                formatValue(p.form, 2),
                p.next3Opponents ?: "-",
                formatValue(p.next3AvgFdr, 2),
                formatValue(p.horizonIndex3gw, 1),
            )
        },
        cellWidth = 110.dp,
        cellColor = { rowIndex, col ->
            val player = players.getOrNull(rowIndex)
            when (col) {
                colStatus -> fplStatusColor(player?.status)
                colProb -> fplProbColor(player?.pPlay)
                colFdr -> fplFdrColor(player?.next3AvgFdr)
                else -> null
            }
        },
    )
}

// ======================================================== Formations-Ansicht

/** Position-Reihenfolge von unten (Torwart) nach oben (Sturm). */
private val POSITION_ORDER = listOf("GKP", "DEF", "MID", "FWD")

/**
 * Vertikales Spielfeld: Canvas zeichnet Linien, die Starting XI werden als
 * Chips pro Positionsreihe angeordnet (innerhalb der Reihe nach Horizon Index).
 */
@Composable
private fun FormationPitch(starters: List<SquadPlayer>, modifier: Modifier = Modifier) {
    val lines = POSITION_ORDER
        .map { pos -> starters.filter { it.position == pos } }
        .filter { it.isNotEmpty() }
    val pitchBackground = MaterialTheme.colorScheme.surfaceVariant
    val lineColor = MaterialTheme.colorScheme.outline
    val chipText = MaterialTheme.colorScheme.onSurface
    val chipBackground = MaterialTheme.colorScheme.surface

    Box(
        modifier = modifier
            .fillMaxWidth()
            .height(360.dp),
    ) {
        Canvas(modifier = Modifier.fillMaxSize()) {
            drawRect(color = pitchBackground)
            val margin = 10.dp.toPx()
            drawRoundRect(
                color = lineColor,
                topLeft = Offset(margin, margin),
                size = Size(size.width - 2 * margin, size.height - 2 * margin),
                style = Stroke(width = 2.dp.toPx()),
            )
            // Mittellinie + Anstoßkreis
            val centerY = size.height / 2f
            drawLine(
                color = lineColor,
                start = Offset(margin, centerY),
                end = Offset(size.width - margin, centerY),
                strokeWidth = 1.dp.toPx(),
            )
            drawCircle(
                color = lineColor,
                radius = 36.dp.toPx(),
                center = Offset(size.width / 2f, centerY),
                style = Stroke(width = 1.dp.toPx()),
            )
            // Strafraeume
            val boxWidth = size.width * 0.5f
            val boxHeight = size.height * 0.12f
            drawRect(
                color = lineColor,
                topLeft = Offset((size.width - boxWidth) / 2f, margin),
                size = Size(boxWidth, boxHeight),
                style = Stroke(width = 1.dp.toPx()),
            )
            drawRect(
                color = lineColor,
                topLeft = Offset((size.width - boxWidth) / 2f, size.height - margin - boxHeight),
                size = Size(boxWidth, boxHeight),
                style = Stroke(width = 1.dp.toPx()),
            )
        }
        // Reihen von oben (FWD) nach unten (GKP).
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(vertical = 18.dp),
            verticalArrangement = Arrangement.SpaceEvenly,
        ) {
            lines.reversed().forEach { line ->
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceEvenly,
                ) {
                    line.forEach { player -> PlayerChip(player, chipText, chipBackground) }
                }
            }
        }
    }
}

@Composable
private fun PlayerChip(
    player: SquadPlayer,
    textColor: androidx.compose.ui.graphics.Color,
    background: androidx.compose.ui.graphics.Color,
) {
    val statusColor = fplStatusColor(player.status)
    val name = (player.playerName ?: "-").split(" ").last().take(12)
    val captainTag = when {
        player.isCaptain -> " (C)"
        player.isViceCaptain -> " (V)"
        else -> ""
    }
    Surface(
        shape = RoundedCornerShape(14.dp),
        color = background,
        border = androidx.compose.foundation.BorderStroke(2.dp, statusColor),
    ) {
        Column(
            modifier = Modifier.padding(horizontal = 8.dp, vertical = 4.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            Text(
                "$name$captainTag",
                style = MaterialTheme.typography.labelSmall,
                color = textColor,
                fontSize = 11.sp,
                fontWeight = FontWeight.SemiBold,
                textAlign = TextAlign.Center,
            )
            Text(
                "H ${formatValue(player.horizonIndex3gw, 1)}",
                style = MaterialTheme.typography.labelSmall,
                color = statusColor,
                fontSize = 10.sp,
            )
        }
    }
}

// =================================================================== Sonstiges

@Composable
private fun ErrorCard(
    message: String,
    logsEnabled: Boolean,
    onOpenLogs: () -> Unit,
    onRetry: () -> Unit,
) {
    Card(
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.errorContainer),
        modifier = Modifier.fillMaxWidth(),
    ) {
        Column(
            modifier = Modifier.padding(12.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            Text(
                "Kader-Daten konnten nicht geladen werden",
                style = MaterialTheme.typography.titleSmall,
                color = MaterialTheme.colorScheme.onErrorContainer,
            )
            Text(
                message,
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onErrorContainer,
            )
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                if (logsEnabled) {
                    TextButton(onClick = onOpenLogs) { Text("Logs öffnen") }
                }
                TextButton(onClick = onRetry) { Text("Erneut versuchen") }
            }
        }
    }
}

@Composable
private fun GwHistorySummary(history: List<GwHistoryRow>) {
    val last = history.lastOrNull() ?: return
    val vsAvg = last.pointsVsAverage
    val text = if (vsAvg != null) {
        "Letzter GW${last.gameweekId ?: "?"}: ${formatValue(last.netGwPoints)} Punkte " +
                "(${if (vsAvg >= 0) "+" else ""}${formatValue(vsAvg)} vs. Ø)."
    } else {
        "Letzter GW${last.gameweekId ?: "?"}: ${formatValue(last.netGwPoints)} Punkte."
    }
    Text(
        text,
        style = MaterialTheme.typography.bodySmall,
        color = MaterialTheme.colorScheme.onSurfaceVariant,
    )
}
