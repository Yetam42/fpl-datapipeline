package com.example.fpl_android_app.ui

import androidx.compose.animation.animateContentSize
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ElevatedCard
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Slider
import androidx.compose.material3.SecondaryScrollableTabRow
import androidx.compose.material3.Slider
import androidx.compose.material3.Tab
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.example.fpl_android_app.fpl.FplAppController
import com.example.fpl_android_app.fpl.ScoutPlayer
import com.example.fpl_android_app.fpl.TransferRecommendation

/**
 * Analyse-Tab: mobile Umsetzung der noch nicht im Kader-Tab abgedeckten
 * Bereiche aus 05_agent/app.py - "Transfer Planner" (gold_transfer_recommendations)
 * und "Global Player Scouting" (fpl_metrics-Aggregat), 1:1 auf Basis der
 * exakten query_sql-Abfragen.
 *
 * Der AI-Briefing-Tab (app.py Tab 4) ist bereits ueber den Briefing-Tab
 * abgedeckt, "My Squad Audit" (Tab 1) ueber den Kader-Tab.
 *
 * Zustand/Laden liegen im FplAppController (sequenziell, Busy-Guard, eigener
 * Cache je Unteransicht + "Zuletzt aktualisiert") - hier nur die Darstellung.
 */
private val ANALYSE_POSITIONS = listOf("GKP", "DEF", "MID", "FWD")

@Composable
fun AnalyseScreen(
    app: FplAppController,
    modifier: Modifier = Modifier,
) {
    // Einmaliges Auto-Laden nur wenn noch keine Daten im Cache liegen.
    LaunchedEffect(Unit) { app.maybeAutoLoadAnalyse() }

    var section by rememberSaveable { mutableIntStateOf(0) }

    Column(
        modifier = modifier
            .fillMaxSize()
            .padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text("Analyse", style = MaterialTheme.typography.titleLarge, modifier = Modifier.weight(1f))
            Button(
                enabled = !app.isRunning,
                onClick = { app.loadAnalyse(force = true) },
            ) { Text("Aktualisieren") }
        }

        // Unteransichten wie die Streamlit-Tabs 2+3, mobil als kompakte Tab-Leiste.
        SecondaryScrollableTabRow(selectedTabIndex = section, edgePadding = 0.dp) {
            Tab(
                selected = section == 0,
                onClick = { section = 0 },
                text = { Text("🔁 Transfers") },
            )
            Tab(
                selected = section == 1,
                onClick = { section = 1 },
                text = { Text("🔭 Scouting") },
            )
        }

        if (app.isRunning && app.activeTaskLabel == FplAppController.TASK_ANALYSE) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                CircularProgressIndicator(modifier = Modifier.size(16.dp), strokeWidth = 2.dp)
                Spacer(Modifier.width(8.dp))
                Text(
                    "Lade Analyse-Daten (gold_transfer_recommendations, fpl_metrics) ...",
                    style = MaterialTheme.typography.bodySmall,
                )
            }
        }

        app.analyseLoadError?.let { error ->
            AnalyseErrorCard(
                message = error,
                onOpenLogs = { app.showLogsWindow = true },
                onRetry = { app.loadAnalyse(force = true) },
            )
        }

        when (section) {
            0 -> TransferSection(app, Modifier.weight(1f))
            else -> ScoutSection(app, Modifier.weight(1f))
        }

        app.analyseLastUpdated?.let { ts ->
            Text(
                "Zuletzt aktualisiert: ${formatTimestamp(ts)}",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
    }
}

// ================================================== Unteransicht: Transfer Planner

@Composable
private fun TransferSection(app: FplAppController, modifier: Modifier = Modifier) {
    val recs = app.transferData
    val tableScroll = rememberScrollState()

    // app.py-Filter: multiselect Position + selectbox Outgoing Squad Player.
    var selectedPositions by remember { mutableStateOf(ANALYSE_POSITIONS.toSet()) }
    var outFilter by remember { mutableStateOf<String?>(null) } // null = "All"

    LazyColumn(
        modifier = modifier.fillMaxWidth(),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        if (recs == null) {
            item {
                if (app.transferError == null && !app.isRunning) {
                    Text(
                        "Noch keine Transfer-Daten geladen. \"Aktualisieren\" führt die " +
                                "query_sql-Abfrage auf gold_transfer_recommendations aus.",
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }
            return@LazyColumn
        }

        item {
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .horizontalScroll(rememberScrollState()),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                ANALYSE_POSITIONS.forEach { position ->
                    FilterChip(
                        selected = position in selectedPositions,
                        onClick = {
                            selectedPositions = if (position in selectedPositions) {
                                selectedPositions - position
                            } else {
                                selectedPositions + position
                            }
                        },
                        label = { Text(position) },
                    )
                }
                val outNames = recs.mapNotNull { it.outName }.distinct().sorted()
                DropdownFilterChip(
                    label = "Out",
                    options = listOf("All") + outNames,
                    selected = outFilter ?: "All",
                    onSelect = { outFilter = it.takeIf { o -> o != "All" } },
                )
            }
        }

        // app.py: recs_df.filter(position in rec_pos, out_name == rec_out)
        val filtered = recs.filter { rec ->
            rec.position in selectedPositions &&
                    (outFilter == null || rec.outName == outFilter)
        }

        if (recs.isEmpty()) {
            item {
                // Text wie app.py st.info bei leerem Resultset.
                InfoCard(
                    "No legal 1-for-1 upgrades with > 0.50 Horizon Index 3GW gain found " +
                            "for your current squad and budget."
                )
            }
        } else if (filtered.isEmpty()) {
            item {
                Text(
                    "Keine Treffer für die gewählten Filter.",
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        } else {
            item {
                Text(
                    "Top Legal 1-for-1 Upgrades by 3-GW Horizon Gain",
                    style = MaterialTheme.typography.titleMedium,
                )
            }
            item {
                // app.py: st.bar_chart der Top 12 nach horizon_index_gain.
                val top12 = filtered.take(12)
                HorizontalBarChart(
                    entries = top12.map { rec ->
                        BarEntry(
                            label = "${rec.outName ?: "-"} → ${rec.inName ?: "-"}",
                            value = rec.horizonIndexGain,
                        )
                    },
                    decimals = 2,
                    detailText = { index ->
                        val rec = top12[index]
                        "Out: ${rec.outName ?: "-"} (${rec.outTeam ?: "-"}, " +
                                "£${formatValue(rec.outSellingPriceM)}m) → " +
                                "In: ${rec.inName ?: "-"} (${rec.inTeam ?: "-"}, " +
                                "£${formatValue(rec.inPriceM)}m) — " +
                                "Gain 3GW: ${formatValue(rec.horizonIndexGain, 2)}, " +
                                "xPts-Gain: ${formatValue(rec.xptsGain3gw, 2)}, " +
                                "Bank übrig: £${formatValue(rec.remainingBankM)}m"
                    },
                )
            }
            item {
                Text(
                    "Transfer-Empfehlungen (${filtered.size})",
                    style = MaterialTheme.typography.titleMedium,
                )
            }
            transferTableItems(filtered, tableScroll)
        }
    }
}

/** Alle 27 Spalten aus app.py st.dataframe, inkl. Status-/FDR-Farbcodierung. */
private fun androidx.compose.foundation.lazy.LazyListScope.transferTableItems(
    recs: List<TransferRecommendation>,
    scrollState: androidx.compose.foundation.ScrollState,
) {
    val headers = listOf(
        "Out", "Out Team", "Pos", "Sell £m", "Status", "Card Risk", "H 3GW",
        "xPts 1", "xPts 3", "Next 3", "In", "In Team", "£m", "Form",
        "Card Risk In", "YC", "Next 1", "Next 3 In", "FDR 3", "H 3GW In",
        "Trf Idx", "Gain 3GW", "xPts 1 In", "xPts 3 In", "xPts 3 adj",
        "xPts Gain", "Bank £m",
    )
    val colOutStatus = headers.indexOf("Status")
    val colInFdr = headers.indexOf("FDR 3")
    DataTableItems(
        headers = headers,
        rows = recs.map { r ->
            listOf(
                r.outName ?: "-",
                r.outTeam ?: "-",
                r.position ?: "-",
                formatValue(r.outSellingPriceM),
                r.outStatus ?: "-",
                boolText(r.outSuspensionRisk),
                formatValue(r.outHorizonIndex3gw, 1),
                formatValue(r.outXptsNextMatch, 2),
                formatValue(r.outXptsNext3gw, 2),
                r.outNext3 ?: "-",
                r.inName ?: "-",
                r.inTeam ?: "-",
                formatValue(r.inPriceM),
                formatValue(r.inForm, 2),
                boolText(r.inSuspensionRisk),
                formatValue(r.inYellowCards, 0),
                r.inNext1 ?: "-",
                r.inNext3 ?: "-",
                formatValue(r.inNext3Fdr, 2),
                formatValue(r.inHorizonIndex3gw, 2),
                formatValue(r.inTransferIndex, 2),
                formatValue(r.horizonIndexGain, 2),
                formatValue(r.inXptsNextMatch, 2),
                formatValue(r.inXptsNext3gw, 2),
                formatValue(r.inXptsNext3gwAdj, 2),
                formatValue(r.xptsGain3gw, 2),
                formatValue(r.remainingBankM, 1),
            )
        },
        keys = recs.mapIndexed { index, _ -> "transfer-$index" },
        scrollState = scrollState,
        cellWidth = 100.dp,
        cellColor = { rowIndex, col ->
            val rec = recs.getOrNull(rowIndex)
            when (col) {
                colOutStatus -> fplStatusColor(rec?.outStatus)
                colInFdr -> fplFdrColor(rec?.inNext3Fdr)
                else -> null
            }
        },
    )
}

// ================================================= Unteransicht: Player Scouting

@Composable
private fun ScoutSection(app: FplAppController, modifier: Modifier = Modifier) {
    val players = app.scoutData
    val tableScroll = rememberScrollState()

    // app.py-Sidebar-Filter. GW-Range entfaellt (siehe Kommentar unten);
    // min_minutes/min_p_play wendet app.py ebenfalls clientseitig an.
    var filtersOpen by remember { mutableStateOf(false) }
    var selectedPositions by remember { mutableStateOf(ANALYSE_POSITIONS.toSet()) }
    var maxPrice by remember { mutableStateOf(20.0f) }
    var minMinutes by remember { mutableStateOf(180f) }
    var minPPlay by remember { mutableStateOf(0.75f) }

    LazyColumn(
        modifier = modifier.fillMaxWidth(),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        if (players == null) {
            item {
                if (app.scoutError == null && !app.isRunning) {
                    Text(
                        "Noch keine Scouting-Daten geladen. \"Aktualisieren\" führt die " +
                                "query_sql-Abfrage auf fpl_metrics aus.",
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }
            return@LazyColumn
        }

        // Aufklappbarer Filterbereich (app.py: Sidebar-Slider/-Multiselect).
        item {
            Column(modifier = Modifier.animateContentSize()) {
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .horizontalScroll(rememberScrollState()),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    FilterChip(
                        selected = filtersOpen,
                        onClick = { filtersOpen = !filtersOpen },
                        label = { Text(if (filtersOpen) "Filter ▲" else "Filter ▼") },
                    )
                    if (filtersOpen) {
                        ANALYSE_POSITIONS.forEach { position ->
                            FilterChip(
                                selected = position in selectedPositions,
                                onClick = {
                                    selectedPositions = if (position in selectedPositions) {
                                        selectedPositions - position
                                    } else {
                                        selectedPositions + position
                                    }
                                },
                                label = { Text(position) },
                            )
                        }
                    }
                }
                if (filtersOpen) {
                    Column(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(top = 8.dp),
                        verticalArrangement = Arrangement.spacedBy(4.dp),
                    ) {
                        Text(
                            "Max Price: £${String.format(java.util.Locale.US, "%.1f", maxPrice)}m",
                            style = MaterialTheme.typography.labelMedium,
                        )
                        Slider(
                            value = maxPrice,
                            onValueChange = { maxPrice = it },
                            valueRange = 4f..20f,
                            steps = 31, // 0.5er-Schritte wie app.py
                        )
                        Row(
                            horizontalArrangement = Arrangement.spacedBy(8.dp),
                            modifier = Modifier.horizontalScroll(rememberScrollState()),
                        ) {
                            DropdownFilterChip(
                                label = "Min. Minutes",
                                options = (0..1500 step 90).map { it.toString() },
                                selected = minMinutes.toInt().toString(),
                                onSelect = { minMinutes = it.toFloat() },
                            )
                            DropdownFilterChip(
                                label = "Min. p_play",
                                options = (0..20).map { String.format(java.util.Locale.US, "%.2f", it * 0.05) },
                                selected = String.format(java.util.Locale.US, "%.2f", minPPlay),
                                onSelect = { minPPlay = it.toFloat() },
                            )
                        }
                    }
                }
            }
        }

        // Identische Filtersemantik wie app.py: Preis/Position (in der Query
        // auf die Defaults gefiltert, hier clientseitig verfeinert) und
        // total_minutes/p_play (in app.py ebenfalls clientseitig; NaN faellt raus).
        val filtered = players.filter { p ->
            p.position in selectedPositions &&
                    (p.priceM != null && p.priceM <= maxPrice) &&
                    (p.totalMinutes != null && p.totalMinutes >= minMinutes) &&
                    (p.pPlay != null && p.pPlay >= minPPlay)
        }

        when {
            players.isEmpty() -> item {
                InfoCard("No data returned for the selected filters.")
            }

            filtered.isEmpty() -> item {
                Text(
                    "No players match the minimum minutes / selection probability thresholds. " +
                            "Bitte Filter (Min. Minutes / p_play / Preis) lockern.",
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }

            else -> {
                scoutKpiItems(filtered)
                scoutChartItems(filtered)
                scoutTableItems(filtered, tableScroll)
            }
        }
    }
}

/** 4 st.metric-Blöcke aus app.py (mobil: 2x2 KPI-Karten). */
private fun androidx.compose.foundation.lazy.LazyListScope.scoutKpiItems(
    filtered: List<ScoutPlayer>,
) {
    val topHorizon = filtered.maxByOrNull { it.horizonIndex3gw ?: Double.NEGATIVE_INFINITY }
    val bestValue = filtered.maxByOrNull { it.horizonValueIndex ?: Double.NEGATIVE_INFINITY }
    val topScorer = filtered.maxByOrNull { it.totalPoints ?: Double.NEGATIVE_INFINITY }
    val topR4Xgi = filtered.maxByOrNull { it.r4XgiPer90 ?: Double.NEGATIVE_INFINITY }

    item {
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            KpiCard(
                label = "Top 3-GW Horizon",
                value = "${topHorizon?.playerName ?: "-"} (${topHorizon?.team ?: "-"})",
                supporting = "${formatValue(topHorizon?.horizonIndex3gw, 1)} " +
                        "(${topHorizon?.next3Opponents ?: "-"})",
                modifier = Modifier.weight(1f),
            )
            KpiCard(
                label = "Best Horizon Value",
                value = "${bestValue?.playerName ?: "-"} (£${formatValue(bestValue?.priceM)}m)",
                supporting = "${formatValue(bestValue?.horizonValueIndex, 3)} / £m",
                modifier = Modifier.weight(1f),
            )
        }
    }
    item {
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            KpiCard(
                label = "Season Top Scorer",
                value = "${topScorer?.playerName ?: "-"} (${topScorer?.team ?: "-"})",
                supporting = "${formatValue(topScorer?.totalPoints, 0)} pts",
                modifier = Modifier.weight(1f),
            )
            KpiCard(
                label = "Highest 4-GW xGI/90",
                value = "${topR4Xgi?.playerName ?: "-"} (${topR4Xgi?.position ?: "-"})",
                supporting = "${formatValue(topR4Xgi?.r4XgiPer90, 2)} xGI/90",
                modifier = Modifier.weight(1f),
            )
        }
    }
}

/** Zwei st.bar_charts aus app.py: Top 15 Horizon Index und Top 15 Horizon Value. */
private fun androidx.compose.foundation.lazy.LazyListScope.scoutChartItems(
    filtered: List<ScoutPlayer>,
) {
    val top15Horizon = filtered
        .sortedByDescending { it.horizonIndex3gw ?: Double.NEGATIVE_INFINITY }
        .take(15)
    val top15Value = filtered
        .sortedByDescending { it.horizonValueIndex ?: Double.NEGATIVE_INFINITY }
        .take(15)

    item {
        Text(
            "Top 15 Players by 3-GW Horizon Index 3GW",
            style = MaterialTheme.typography.titleMedium,
        )
    }
    item {
        HorizontalBarChart(
            entries = top15Horizon.map { p ->
                BarEntry(label = p.playerName ?: "-", value = p.horizonIndex3gw)
            },
            decimals = 2,
            detailText = { index ->
                val p = top15Horizon[index]
                scoutDetail(p, "Horizon Index 3GW: ${formatValue(p.horizonIndex3gw, 2)}")
            },
        )
    }
    item {
        Text(
            "Top 15 Budget Value Picks (Horizon Index 3GW / £m)",
            style = MaterialTheme.typography.titleMedium,
        )
    }
    item {
        HorizontalBarChart(
            entries = top15Value.map { p ->
                BarEntry(label = p.playerName ?: "-", value = p.horizonValueIndex)
            },
            decimals = 3,
            detailText = { index ->
                val p = top15Value[index]
                scoutDetail(p, "Horizon Value Index: ${formatValue(p.horizonValueIndex, 3)}")
            },
        )
    }
}

private fun scoutDetail(p: ScoutPlayer, metricLine: String): String =
    "${p.playerName ?: "-"} (${p.team ?: "-"}, ${p.position ?: "-"}) — " +
            "$metricLine, Preis: £${formatValue(p.priceM)}m, " +
            "Next 3: ${p.next3Opponents ?: "-"}"

/** Player Scouting Table - Spalten exakt wie app.py st.dataframe. */
private fun androidx.compose.foundation.lazy.LazyListScope.scoutTableItems(
    players: List<ScoutPlayer>,
    scrollState: androidx.compose.foundation.ScrollState,
) {
    item {
        Text("Player Scouting Table (${players.size})", style = MaterialTheme.typography.titleMedium)
    }
    val headers = listOf(
        "Player", "Pos", "Team", "£m", "Status", "Card Risk", "p_play", "Form",
        "Next 3 Opponents", "FDR 3", "Horizon 3GW", "Value Idx", "xGI/90 4GW",
        "Def Contr/90", "Goals Prev", "Pts", "Minutes", "Pts/90", "xGI",
    )
    val colStatus = headers.indexOf("Status")
    val colProb = headers.indexOf("p_play")
    val colFdr = headers.indexOf("FDR 3")
    DataTableItems(
        headers = headers,
        rows = players.map { p ->
            listOf(
                p.playerName ?: "-",
                p.position ?: "-",
                p.team ?: "-",
                formatValue(p.priceM),
                p.status ?: "-",
                if (p.suspensionRisk) "ja" else "nein",
                formatValue(p.pPlay, 2),
                formatValue(p.form, 2),
                p.next3Opponents ?: "-",
                formatValue(p.next3AvgFdr, 2),
                formatValue(p.horizonIndex3gw, 2),
                formatValue(p.horizonValueIndex, 3),
                formatValue(p.r4XgiPer90, 2),
                formatValue(p.defContribPer90, 2),
                formatValue(p.goalsPrevented, 2),
                formatValue(p.totalPoints, 0),
                formatValue(p.totalMinutes, 0),
                formatValue(p.ptsPer90, 2),
                formatValue(p.totalXgi, 2),
            )
        },
        keys = players.mapIndexed { index, p -> "scout-$index-${p.playerName ?: "-"}" },
        scrollState = scrollState,
        cellWidth = 100.dp,
        cellColor = { rowIndex, col ->
            val p = players.getOrNull(rowIndex)
            when (col) {
                colStatus -> fplStatusColor(p?.status)
                colProb -> fplProbColor(p?.pPlay)
                colFdr -> fplFdrColor(p?.next3AvgFdr)
                else -> null
            }
        },
    )
}

// ==================================================================== Bausteine

/** FilterChip mit angehaengtem DropdownMenu (Ersatz fuer selectbox). */
@Composable
private fun DropdownFilterChip(
    label: String,
    options: List<String>,
    selected: String,
    onSelect: (String) -> Unit,
) {
    var open by remember { mutableStateOf(false) }
    Box {
        FilterChip(
            selected = open,
            onClick = { open = true },
            label = { Text("$label: $selected") },
        )
        DropdownMenu(expanded = open, onDismissRequest = { open = false }) {
            options.forEach { option ->
                DropdownMenuItem(
                    text = { Text(option) },
                    onClick = {
                        onSelect(option)
                        open = false
                    },
                )
            }
        }
    }
}

@Composable
private fun InfoCard(text: String) {
    ElevatedCard(modifier = Modifier.fillMaxWidth()) {
        Text(
            text,
            style = MaterialTheme.typography.bodyMedium,
            modifier = Modifier.padding(12.dp),
        )
    }
}

@Composable
private fun AnalyseErrorCard(
    message: String,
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
                "Analyse-Daten konnten nicht (vollständig) geladen werden",
                style = MaterialTheme.typography.titleSmall,
                color = MaterialTheme.colorScheme.onErrorContainer,
            )
            Text(
                message,
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onErrorContainer,
            )
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                TextButton(onClick = onOpenLogs) { Text("Logs öffnen") }
                TextButton(onClick = onRetry) { Text("Erneut versuchen") }
            }
        }
    }
}

private fun boolText(value: Boolean?): String = when (value) {
    true -> "ja"
    false -> "nein"
    null -> "-"
}
