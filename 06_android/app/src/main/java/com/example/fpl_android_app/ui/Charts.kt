package com.example.fpl_android_app.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.ScrollState
import androidx.compose.foundation.background
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.foundation.rememberScrollState
import androidx.compose.material3.ElevatedCard
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.TextLayoutResult
import androidx.compose.ui.text.TextMeasurer
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.drawText
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.TextUnit
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

// ===================================================================== Farben
// Semantische Farbkodierung (Verfuegbarkeit/Status/Schwierigkeit), adaptiv fuer
// Light & Dark Mode - immer in Kombination mit MaterialTheme.colorScheme nutzen.

@Composable
fun fplGoodColor(): Color = if (isSystemInDarkTheme()) Color(0xFF81C784) else Color(0xFF2E7D32)

@Composable
fun fplWarnColor(): Color = if (isSystemInDarkTheme()) Color(0xFFFFB74D) else Color(0xFFB26A00)

@Composable
fun fplBadColor(): Color = if (isSystemInDarkTheme()) Color(0xFFEF9A9A) else Color(0xFFC62828)

/** FPL-Status: a = available, d = doubtful, i/u = injured/unavailable. */
@Composable
fun fplStatusColor(status: String?): Color = when (status?.lowercase()) {
    "a" -> fplGoodColor()
    "d" -> fplWarnColor()
    else -> fplBadColor()
}

/** Fixture Difficulty: 1-2.5 gruen, bis 3.5 gelb, darueber rot. */
@Composable
fun fplFdrColor(fdr: Double?): Color = when {
    fdr == null -> MaterialTheme.colorScheme.onSurfaceVariant
    fdr <= 2.5 -> fplGoodColor()
    fdr <= 3.5 -> fplWarnColor()
    else -> fplBadColor()
}

/** Selection Probability: >= 0.75 "nailed" (Schwelle wie in app.py), sonst abgestuft. */
@Composable
fun fplProbColor(pPlay: Double?): Color = when {
    pPlay == null -> MaterialTheme.colorScheme.onSurfaceVariant
    pPlay >= 0.75 -> fplGoodColor()
    pPlay >= 0.5 -> fplWarnColor()
    else -> fplBadColor()
}

// ================================================================ Formatierung

/** Kompakte Zahlformatierung mit Punkt-Dezimaltrenner (konsistent zu app.py). */
fun formatValue(value: Double?, decimals: Int = 1): String {
    if (value == null) return "-"
    return String.format(Locale.US, "%.${decimals}f", value)
}

// ================================================================= KPI-Karten

/** KPI-Karte im Stil der st.metric-Bloecke aus app.py (mobil: 2er-Reihe). */
@Composable
fun KpiCard(
    label: String,
    value: String,
    modifier: Modifier = Modifier,
    supporting: String? = null,
) {
    ElevatedCard(modifier = modifier) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .padding(12.dp),
            verticalArrangement = Arrangement.spacedBy(2.dp),
        ) {
            Text(
                label,
                style = MaterialTheme.typography.labelSmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            Text(value, style = MaterialTheme.typography.titleLarge)
            if (supporting != null) {
                Text(
                    supporting,
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
    }
}

// ============================================================ HorizontalBarChart
// Einfacher Balken-Chart per Canvas (Ersatz fuer st.bar_chart): Labels links,
// Balken + exakter Wert rechts. Tap waehlt eine Zeile aus -> Detail-Hinweis
// unten (Label + exakter Wert), weil es am Handy keinen Hover gibt.

data class BarEntry(
    val label: String,
    val value: Double?,
)

@Composable
fun HorizontalBarChart(
    entries: List<BarEntry>,
    modifier: Modifier = Modifier,
    barColor: Color = MaterialTheme.colorScheme.primary,
    rowHeight: Dp = 32.dp,
    decimals: Int = 1,
    /** Optional: mehrzeilige Tap-Info (z. B. Spieler-/Teamname + Kennzahlen). */
    detailText: ((index: Int) -> String)? = null,
) {
    var selected by remember(entries) { mutableStateOf<Int?>(null) }
    val textMeasurer = rememberTextMeasurer()
    val labelColor = MaterialTheme.colorScheme.onSurface
    val rowHighlight = MaterialTheme.colorScheme.surfaceVariant
    val missingColor = MaterialTheme.colorScheme.outlineVariant
    val maxVal = entries.mapNotNull { it.value }.maxOrNull() ?: 0.0

    Column(modifier = modifier.fillMaxWidth()) {
        if (entries.isEmpty()) {
            Text(
                "Keine Daten.",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            return@Column
        }
        Canvas(
            modifier = Modifier
                .fillMaxWidth()
                .height(rowHeight * entries.size)
                .pointerInput(entries) {
                    detectTapGestures { offset ->
                        val row = (offset.y / rowHeight.toPx()).toInt()
                            .coerceIn(0, entries.size - 1)
                        selected = if (selected == row) null else row
                    }
                },
        ) {
            val rowH = rowHeight.toPx()
            val labelWidth = size.width * 0.40f
            val barStart = labelWidth + 4.dp.toPx()
            val barMaxWidth = size.width * 0.42f
            val valueX = barStart + barMaxWidth + 8.dp.toPx()
            entries.forEachIndexed { index, entry ->
                val top = index * rowH
                if (selected == index) {
                    drawRect(
                        color = rowHighlight,
                        topLeft = Offset(0f, top),
                        size = Size(size.width, rowH),
                    )
                }
                drawCenteredText(
                    textMeasurer = textMeasurer,
                    text = entry.label.take(18),
                    color = labelColor,
                    fontSize = 10.sp,
                    fontWeight = FontWeight.Medium,
                    centerY = top + rowH / 2f,
                    x = 0f,
                    maxWidth = labelWidth - 2.dp.toPx(),
                )
                val value = entry.value
                if (value != null && maxVal > 0.0) {
                    val width = ((value / maxVal).toFloat() * barMaxWidth).coerceAtLeast(2.dp.toPx())
                    drawRect(
                        color = barColor,
                        topLeft = Offset(barStart, top + rowH * 0.25f),
                        size = Size(width, rowH * 0.5f),
                    )
                    drawCenteredText(
                        textMeasurer = textMeasurer,
                        text = formatValue(value, decimals),
                        color = labelColor,
                        fontSize = 10.sp,
                        fontWeight = FontWeight.Normal,
                        centerY = top + rowH / 2f,
                        x = valueX,
                        maxWidth = size.width - valueX,
                    )
                } else {
                    // Fehlender Wert: dezente Platzhalterlinie statt 0-Balken.
                    drawRect(
                        color = missingColor,
                        topLeft = Offset(barStart, top + rowH * 0.45f),
                        size = Size(barMaxWidth * 0.1f, rowH * 0.1f),
                    )
                }
            }
        }
        selected?.let { index ->
            val entry = entries[index]
            val detail = detailText?.invoke(index)
                ?: "Ausgewählt: ${entry.label} — ${formatValue(entry.value, decimals)}"
            ElevatedCard(modifier = Modifier.padding(top = 4.dp)) {
                Text(
                    detail,
                    style = MaterialTheme.typography.bodySmall,
                    modifier = Modifier.padding(horizontal = 10.dp, vertical = 8.dp),
                )
            }
        }
    }
}

// ============================================================ GroupedBarChart
// Zwei-Serien-Balken-Chart per Canvas (Ersatz fuer st.bar_chart mit mehreren
// Spalten, z. B. GW-Nettopunkte vs. Globaler Durchschnitt). Tap waehlt eine
// x-Position (Gameweek) aus -> Detail-Hinweis mit exakten Werten unten.

data class GroupedBarEntry(
    val label: String,
    val values: List<Double?>,
)

@Composable
fun GroupedBarChart(
    entries: List<GroupedBarEntry>,
    seriesLabels: List<String>,
    modifier: Modifier = Modifier,
    seriesColors: List<Color> = listOf(
        MaterialTheme.colorScheme.primary,
        MaterialTheme.colorScheme.tertiary,
    ),
    chartHeight: Dp = 200.dp,
    decimals: Int = 1,
) {
    var selected by remember(entries) { mutableIntStateOf(-1) }
    val textMeasurer = rememberTextMeasurer()
    val labelColor = MaterialTheme.colorScheme.onSurfaceVariant
    val gridColor = MaterialTheme.colorScheme.outlineVariant
    val highlightColor = MaterialTheme.colorScheme.surfaceVariant

    Column(modifier = modifier.fillMaxWidth()) {
        if (entries.isEmpty()) {
            Text(
                "Keine Daten.",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            return@Column
        }
        Canvas(
            modifier = Modifier
                .fillMaxWidth()
                .height(chartHeight)
                .pointerInput(entries) {
                    detectTapGestures { offset ->
                        val groupWidth = size.width / entries.size
                        val group = (offset.x / groupWidth).toInt()
                            .coerceIn(0, entries.size - 1)
                        selected = if (selected == group) -1 else group
                    }
                },
        ) {
            val bottomMargin = 18.dp.toPx()
            val topMargin = 6.dp.toPx()
            val plotHeight = size.height - bottomMargin - topMargin
            val allValues = entries.flatMap { it.values }.filterNotNull()
            val minVal = minOf(0.0, allValues.minOrNull() ?: 0.0)
            val maxVal = maxOf(1e-9, allValues.maxOrNull() ?: 0.0)
            val zeroY = topMargin + plotHeight * ((maxVal - 0.0) / (maxVal - minVal)).toFloat()

            // Nulllinie
            drawLine(gridColor, Offset(0f, zeroY), Offset(size.width, zeroY), strokeWidth = 1.dp.toPx())

            val groupWidth = size.width / entries.size
            entries.forEachIndexed { groupIndex, entry ->
                val groupLeft = groupIndex * groupWidth
                if (selected == groupIndex) {
                    drawRect(
                        color = highlightColor,
                        topLeft = Offset(groupLeft, 0f),
                        size = Size(groupWidth, size.height),
                    )
                }
                val barCount = entry.values.size.coerceAtLeast(1)
                val barWidth = (groupWidth * 0.6f / barCount).coerceAtLeast(2.dp.toPx())
                val groupBarLeft = groupLeft + (groupWidth - barWidth * barCount) / 2f
                entry.values.forEachIndexed { seriesIndex, value ->
                    if (value == null) return@forEachIndexed
                    val color = seriesColors.getOrElse(seriesIndex) { labelColor }
                    val fraction = ((value - minVal) / (maxVal - minVal)).toFloat().coerceIn(0f, 1f)
                    val valueY = topMargin + plotHeight * (1f - fraction)
                    val barTop = minOf(zeroY, valueY)
                    val barHeight = kotlin.math.abs(zeroY - valueY).coerceAtLeast(2.dp.toPx())
                    drawRect(
                        color = color,
                        topLeft = Offset(groupBarLeft + seriesIndex * barWidth, barTop),
                        size = Size(barWidth * 0.85f, barHeight),
                    )
                }
                // x-Beschriftung (z. B. Gameweek)
                drawCenteredText(
                    textMeasurer = textMeasurer,
                    text = entry.label,
                    color = labelColor,
                    fontSize = 9.sp,
                    fontWeight = FontWeight.Normal,
                    centerY = size.height - 8.dp.toPx(),
                    x = groupLeft,
                    maxWidth = groupWidth,
                )
            }
        }

        // Legende
        Row(
            modifier = Modifier.padding(top = 4.dp),
            horizontalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            seriesLabels.forEachIndexed { index, label ->
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Canvas(modifier = Modifier.width(12.dp).height(12.dp)) {
                        drawRect(seriesColors.getOrElse(index) { labelColor })
                    }
                    Spacer(Modifier.width(4.dp))
                    Text(label, style = MaterialTheme.typography.labelSmall)
                }
            }
        }

        if (selected in entries.indices) {
            val entry = entries[selected]
            val detail = entry.values
                .mapIndexed { i, v -> "${seriesLabels.getOrElse(i) { "?" }}: ${formatValue(v, decimals)}" }
                .joinToString(", ")
            Text(
                "Ausgewählt: ${entry.label} — $detail",
                style = MaterialTheme.typography.bodySmall,
                modifier = Modifier.padding(top = 4.dp),
            )
        }
    }
}

// ================================================================== DataTable
// Horizontal scrollbare Tabelle (Ersatz fuer st.dataframe): feste Zellbreite,
// hervorgehobene Kopfzeile, optionale Farbkodierung pro Zelle.

@Composable
fun DataTable(
    headers: List<String>,
    rows: List<List<String>>,
    modifier: Modifier = Modifier,
    cellWidth: Dp = 132.dp,
    cellColor: (@Composable (rowIndex: Int, colIndex: Int) -> Color?)? = null,
) {
    if (rows.isEmpty()) {
        Text(
            "Keine Daten.",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = modifier,
        )
        return
    }
    val scrollState = rememberScrollState()
    Column(modifier = modifier.fillMaxWidth()) {
        DataTableHeaderItem(headers, scrollState, cellWidth)
        rows.forEachIndexed { rowIndex, row ->
            DataTableRowItem(row, rowIndex, scrollState, cellWidth, cellColor)
        }
    }
}

/**
 * Tabellen-Zeilen als LazyListScope-Items (Ersatz fuer st.dataframe bei langen
 * Listen wie der Scouting-Tabelle): nur sichtbare Zeilen werden komponiert,
 * horizontales Scrollen ueber einen geteilten ScrollState. Stabile Keys
 * (keys-Liste) erhalten den Scroll-/Compositing-Zustand bei Updates.
 */
fun LazyListScope.DataTableItems(
    headers: List<String>,
    rows: List<List<String>>,
    keys: List<String>,
    scrollState: ScrollState,
    cellWidth: Dp = 110.dp,
    cellColor: (@Composable (rowIndex: Int, colIndex: Int) -> Color?)? = null,
) {
    if (rows.isEmpty()) {
        item {
            Text(
                "Keine Daten.",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
        return
    }
    item {
        DataTableHeaderItem(headers, scrollState, cellWidth)
    }
    rows.forEachIndexed { rowIndex, row ->
        item(key = keys.getOrElse(rowIndex) { "row-$rowIndex" }) {
            DataTableRowItem(row, rowIndex, scrollState, cellWidth, cellColor)
        }
    }
}

@Composable
private fun DataTableHeaderItem(
    headers: List<String>,
    scrollState: ScrollState,
    cellWidth: Dp,
) {
    Row(modifier = Modifier.horizontalScroll(scrollState)) {
        headers.forEach { header ->
            DataTableCell(
                text = header,
                width = cellWidth,
                fontSize = 12.sp,
                fontWeight = FontWeight.SemiBold,
                color = MaterialTheme.colorScheme.onPrimaryContainer,
                background = MaterialTheme.colorScheme.primaryContainer,
            )
        }
    }
}

@Composable
private fun DataTableRowItem(
    row: List<String>,
    rowIndex: Int,
    scrollState: ScrollState,
    cellWidth: Dp,
    cellColor: (@Composable (rowIndex: Int, colIndex: Int) -> Color?)?,
) {
    Row(modifier = Modifier.horizontalScroll(scrollState)) {
        row.forEachIndexed { colIndex, cell ->
            DataTableCell(
                text = cell,
                width = cellWidth,
                fontSize = 12.sp,
                fontWeight = FontWeight.Normal,
                color = cellColor?.invoke(rowIndex, colIndex)
                    ?: MaterialTheme.colorScheme.onSurface,
                background = MaterialTheme.colorScheme.surface,
            )
        }
    }
}

@Composable
private fun DataTableCell(
    text: String,
    width: Dp,
    fontSize: TextUnit,
    fontWeight: FontWeight,
    color: Color,
    background: Color,
) {
    Column(
        modifier = Modifier
            .width(width)
            .background(background)
            .padding(horizontal = 8.dp, vertical = 6.dp),
    ) {
        Text(
            text = text,
            style = TextStyle(fontSize = fontSize, fontWeight = fontWeight, color = color),
            maxLines = 2,
        )
    }
}

// =================================================================== Formatierung

/** Zeitstempel fuer "Zuletzt aktualisiert" (geteilt von Kader- und Analyse-Tab). */
fun formatTimestamp(millis: Long): String =
    SimpleDateFormat("dd.MM. HH:mm", Locale.GERMANY).format(Date(millis))

// =================================================================== internals

/** Zeichnet Text vertikal zentriert, gekappt auf maxWidth (mit "…"-Suffix). */
private fun DrawScope.drawCenteredText(
    textMeasurer: TextMeasurer,
    text: String,
    color: Color,
    fontSize: TextUnit,
    fontWeight: FontWeight,
    centerY: Float,
    x: Float,
    maxWidth: Float,
) {
    if (maxWidth <= 0f) return
    val style = TextStyle(color = color, fontSize = fontSize, fontWeight = fontWeight)
    var label = text
    var measured: TextLayoutResult = textMeasurer.measure(AnnotatedString(label), style)
    while (measured.size.width > maxWidth && label.length > 1) {
        label = label.dropLast(2) + "…"
        measured = textMeasurer.measure(AnnotatedString(label), style)
    }
    drawText(
        textLayoutResult = measured,
        topLeft = Offset(x, centerY - measured.size.height / 2f),
    )
}
