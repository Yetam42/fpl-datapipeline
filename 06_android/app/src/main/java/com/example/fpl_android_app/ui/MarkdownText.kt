package com.example.fpl_android_app.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.IntrinsicSize
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.dp

/**
 * Schlanker Markdown-Renderer fuer den Briefing-Report - bewusst ohne externe
 * Library (nur buildAnnotatedString + Standard-Compose-Layouts).
 *
 * Bloecke: Ueberschriften (# bis ####), Trennlinien (--- oder ***), Aufzaehlungen
 * (Bindestrich/Sternchen), nummerierte Listen (1.), Zitate, Code-Bloecke und
 * Markdown-Tabellen (mit Trennzeile, horizontal scrollbar, Kopfzeile hervorgehoben).
 *
 * Inline: **fett**, *kursiv*, `inline code` - robust bei nicht geschlossenen
 * Sternchen (bleiben literaler Text) und bei Pipes innerhalb von `inline code`
 * in Tabellenzellen (Zell-Splitting respektiert Backticks).
 *
 * Der ganze Text liegt in einem SelectionContainer und nutzt ausschliesslich
 * MaterialTheme.typography / colorScheme (Light & Dark).
 */

// Feste Spaltenbreite: garantiert saubere Ausrichtung ueber alle Zeilen und
// macht die Tabelle horizontal scrollbar.
private val TABLE_CELL_WIDTH = 132.dp
private const val MAX_HEADING_LEVEL = 4

private sealed interface MdBlock {
    data class Heading(val level: Int, val text: String) : MdBlock
    data class Paragraph(val text: String) : MdBlock
    data object Rule : MdBlock
    data class Quote(val text: String) : MdBlock
    data class CodeBlock(val code: String) : MdBlock
    data class ListItem(val marker: String, val text: String) : MdBlock
    data class Table(val header: List<String>, val rows: List<List<String>>) : MdBlock
}

@Composable
fun MarkdownText(
    markdown: String,
    modifier: Modifier = Modifier,
) {
    val blocks = remember(markdown) { parseMarkdown(markdown) }
    val codeStyle = inlineCodeStyle()
    SelectionContainer(modifier = modifier) {
        Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
            blocks.forEach { block -> RenderBlock(block, codeStyle) }
        }
    }
}

/** Hintergrund/Vordergrund fuer `inline code` - theme-abhaengig (Light & Dark). */
@Composable
private fun inlineCodeStyle(): SpanStyle = SpanStyle(
    fontFamily = FontFamily.Monospace,
    background = MaterialTheme.colorScheme.surfaceVariant,
    color = MaterialTheme.colorScheme.onSurface,
)

// --------------------------------------------------------------- Block-Parsing

private fun parseMarkdown(source: String): List<MdBlock> {
    val lines = source.replace("\r\n", "\n").replace('\r', '\n').split('\n')
    val blocks = mutableListOf<MdBlock>()
    var i = 0
    while (i < lines.size) {
        val line = lines[i]

        // Code-Block (auch ungeschlossen: der Rest wird als Code gezeichnet).
        if (line.trimStart().startsWith("```")) {
            val code = StringBuilder()
            i++
            while (i < lines.size && !lines[i].trimStart().startsWith("```")) {
                code.appendLine(lines[i])
                i++
            }
            if (i < lines.size) i++ // schliessenden Fence konsumieren
            blocks.add(MdBlock.CodeBlock(code.toString().trimEnd('\n')))
            continue
        }

        if (line.isBlank()) {
            i++
            continue
        }

        val heading = HEADING_RE.matchEntire(line)
        val ul = UL_RE.matchEntire(line)
        val ol = if (ul == null) OL_RE.matchEntire(line) else null

        when {
            HR_RE.matchEntire(line) != null -> {
                blocks.add(MdBlock.Rule)
                i++
            }

            heading != null -> {
                val level = heading.groupValues[1].length.coerceAtMost(MAX_HEADING_LEVEL)
                blocks.add(MdBlock.Heading(level, heading.groupValues[2].trim()))
                i++
            }

            // Tabelle: Zeile mit Pipes + naechste Zeile ist Trennzeile (|---|---|).
            isTableStart(lines, i) -> {
                val header = splitTableRow(line)
                i += 2 // Header + Trennzeile
                val rows = mutableListOf<List<String>>()
                while (i < lines.size && lines[i].trimStart().startsWith("|")) {
                    rows.add(splitTableRow(lines[i]))
                    i++
                }
                blocks.add(MdBlock.Table(header, rows))
            }

            ul != null || ol != null -> {
                while (i < lines.size) {
                    val ulMatch = UL_RE.matchEntire(lines[i])
                    val olMatch = if (ulMatch == null) OL_RE.matchEntire(lines[i]) else null
                    when {
                        ulMatch != null ->
                            blocks.add(MdBlock.ListItem("•", ulMatch.groupValues[1].trim()))

                        olMatch != null ->
                            blocks.add(
                                MdBlock.ListItem("${olMatch.groupValues[1]}.", olMatch.groupValues[2].trim()),
                            )

                        else -> break
                    }
                    i++
                }
            }

            line.trimStart().startsWith(">") -> {
                val quote = StringBuilder()
                while (i < lines.size && lines[i].trimStart().startsWith(">")) {
                    quote.appendLine(lines[i].trimStart().removePrefix(">").removePrefix(" ").trimEnd())
                    i++
                }
                blocks.add(MdBlock.Quote(quote.toString().trimEnd('\n')))
            }

            else -> {
                // Absatz: aufeinanderfolgende normale Zeilen zusammenfassen.
                val paragraph = StringBuilder(line.trimEnd())
                i++
                while (i < lines.size && lines[i].isNotBlank() &&
                    !isBlockStart(lines[i], if (i + 1 < lines.size) lines[i + 1] else "")
                ) {
                    paragraph.append(' ').append(lines[i].trim())
                    i++
                }
                blocks.add(MdBlock.Paragraph(paragraph.toString()))
            }
        }
    }
    return blocks
}

private fun isBlockStart(line: String, nextLine: String): Boolean =
    line.trimStart().startsWith("```") ||
            HR_RE.matchEntire(line) != null ||
            HEADING_RE.matchEntire(line) != null ||
            UL_RE.matchEntire(line) != null ||
            OL_RE.matchEntire(line) != null ||
            line.trimStart().startsWith(">") ||
            (line.trimStart().startsWith("|") && isTableSeparator(nextLine))

private fun isTableStart(lines: List<String>, index: Int): Boolean =
    lines[index].trimStart().startsWith("|") &&
            index + 1 < lines.size &&
            isTableSeparator(lines[index + 1])

/** Trennzeile wie `|---|---|`, `--- | :---:` oder `| --- |`. */
private fun isTableSeparator(line: String): Boolean {
    val compact = line.replace(" ", "").replace(":", "").replace("\t", "")
    return compact.contains('|') &&
            compact.contains('-') &&
            compact.all { it == '-' || it == '|' }
}

/** Splittet eine Tabellenzeile in Zellen; Pipes innerhalb von `code` trennen nicht. */
private fun splitTableRow(line: String): List<String> {
    var s = line.trim()
    if (s.startsWith("|")) s = s.substring(1)
    if (s.endsWith("|") && !s.endsWith("\\|")) s = s.substring(0, s.length - 1)
    val cells = mutableListOf<String>()
    val current = StringBuilder()
    var inCode = false
    for (c in s) {
        when {
            c == '`' -> {
                inCode = !inCode
                current.append(c)
            }

            c == '|' && !inCode -> {
                cells.add(current.toString().trim())
                current.clear()
            }

            else -> current.append(c)
        }
    }
    cells.add(current.toString().trim())
    return cells
}

private val HR_RE = Regex("""^\s{0,3}(?:-{3,}|\*{3,}|_{3,})\s*$""")
private val HEADING_RE = Regex("""^\s{0,3}(#{1,6})\s+(.+?)\s*#*\s*$""")
private val UL_RE = Regex("""^\s{0,3}[-*]\s+(.+)$""")
private val OL_RE = Regex("""^\s{0,3}(\d{1,3})[.)]\s+(.+)$""")

// ------------------------------------------------------------- Block-Rendering

@Composable
private fun RenderBlock(block: MdBlock, codeStyle: SpanStyle) {
    when (block) {
        is MdBlock.Heading -> Text(
            text = buildInline(block.text, codeStyle),
            style = when (block.level) {
                1 -> MaterialTheme.typography.headlineSmall
                2 -> MaterialTheme.typography.titleLarge
                3 -> MaterialTheme.typography.titleMedium
                else -> MaterialTheme.typography.titleSmall
            },
            color = MaterialTheme.colorScheme.onSurface,
        )

        is MdBlock.Paragraph -> Text(
            text = buildInline(block.text, codeStyle),
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurface,
        )

        is MdBlock.Rule -> HorizontalDivider()

        is MdBlock.Quote -> Row(
            modifier = Modifier
                .fillMaxWidth()
                .height(IntrinsicSize.Min),
        ) {
            Box(
                modifier = Modifier
                    .width(3.dp)
                    .fillMaxHeight()
                    .background(MaterialTheme.colorScheme.outlineVariant),
            )
            Text(
                text = buildInline(block.text, codeStyle),
                style = MaterialTheme.typography.bodyMedium,
                fontStyle = FontStyle.Italic,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.padding(start = 10.dp),
            )
        }

        is MdBlock.CodeBlock -> Text(
            text = block.code,
            style = MaterialTheme.typography.bodySmall.copy(fontFamily = FontFamily.Monospace),
            color = MaterialTheme.colorScheme.onSurface,
            modifier = Modifier
                .fillMaxWidth()
                .clip(RoundedCornerShape(8.dp))
                .background(MaterialTheme.colorScheme.surfaceVariant)
                .horizontalScroll(rememberScrollState())
                .padding(10.dp),
        )

        is MdBlock.ListItem -> Row {
            Text(
                text = block.marker,
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurface,
                modifier = Modifier.width(28.dp),
            )
            Text(
                text = buildInline(block.text, codeStyle),
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurface,
            )
        }

        is MdBlock.Table -> RenderTable(block, codeStyle)
    }
}

@Composable
private fun RenderTable(table: MdBlock.Table, codeStyle: SpanStyle) {
    val borderColor = MaterialTheme.colorScheme.outlineVariant
    val headerBackground = MaterialTheme.colorScheme.surfaceVariant
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(8.dp))
            .border(1.dp, borderColor, RoundedCornerShape(8.dp))
            .horizontalScroll(rememberScrollState()),
    ) {
        Row(modifier = Modifier.background(headerBackground)) {
            table.header.forEach { cell -> TableCell(cell, isHeader = true, codeStyle = codeStyle) }
        }
        HorizontalDivider(color = borderColor)
        table.rows.forEachIndexed { index, row ->
            Row {
                // Fehlende Zellen in einer Zeile leer auffuellen.
                for (col in table.header.indices) {
                    TableCell(row.getOrElse(col) { "" }, isHeader = false, codeStyle = codeStyle)
                }
            }
            if (index != table.rows.lastIndex) {
                HorizontalDivider(color = borderColor, thickness = 0.5.dp)
            }
        }
    }
}

@Composable
private fun TableCell(cell: String, isHeader: Boolean, codeStyle: SpanStyle) {
    Box(
        modifier = Modifier
            .width(TABLE_CELL_WIDTH)
            .padding(horizontal = 10.dp, vertical = 6.dp),
    ) {
        Text(
            text = buildInline(cell, codeStyle),
            style = MaterialTheme.typography.bodySmall,
            fontWeight = if (isHeader) FontWeight.SemiBold else null,
            color = if (isHeader) MaterialTheme.colorScheme.onSurface
            else MaterialTheme.colorScheme.onSurfaceVariant,
        )
    }
}

// ------------------------------------------------------------- Inline-Rendering

/**
 * Parst `**fett**`, `*kursiv*` und `` `code` `` in einen AnnotatedString.
 * Nicht geschlossene Marker bleiben als literale Zeichen erhalten; innerhalb
 * von `code` werden Sternchen nicht interpretiert.
 */
private fun buildInline(text: String, codeStyle: SpanStyle): AnnotatedString = buildAnnotatedString {
    val plain = StringBuilder()

    fun flush() {
        if (plain.isNotEmpty()) {
            append(plain.toString())
            plain.clear()
        }
    }

    var i = 0
    while (i < text.length) {
        val c = text[i]
        when {
            c == '`' -> {
                val end = text.indexOf('`', i + 1)
                if (end == -1) {
                    plain.append(c)
                    i++
                } else {
                    flush()
                    withStyle(codeStyle) { append(text.substring(i + 1, end)) }
                    i = end + 1
                }
            }

            c == '*' && text.startsWith("**", i) -> {
                val end = text.indexOf("**", i + 2)
                if (end == -1) {
                    plain.append(c)
                    i++
                } else {
                    flush()
                    withStyle(SpanStyle(fontWeight = FontWeight.Bold)) {
                        append(text.substring(i + 2, end))
                    }
                    i = end + 2
                }
            }

            c == '*' -> {
                val end = findItalicEnd(text, i)
                if (end == -1) {
                    plain.append(c)
                    i++
                } else {
                    flush()
                    withStyle(SpanStyle(fontStyle = FontStyle.Italic)) {
                        append(text.substring(i + 1, end))
                    }
                    i = end + 1
                }
            }

            else -> {
                plain.append(c)
                i++
            }
        }
    }
    flush()
}

/**
 * Sucht das schliessende '*' fuer Kursivschrift: es darf weder ein '**'-Paar
 * eroeffnen noch direkt hinter einem '*' stehen (sonst waere es fett).
 */
private fun findItalicEnd(text: String, start: Int): Int {
    var end = text.indexOf('*', start + 1)
    while (end != -1) {
        val opensBold = end + 1 < text.length && text[end + 1] == '*'
        val partOfBold = end > 0 && text[end - 1] == '*'
        if (!opensBold && !partOfBold && end > start + 1) return end
        end = text.indexOf('*', end + 1)
    }
    return -1
}
