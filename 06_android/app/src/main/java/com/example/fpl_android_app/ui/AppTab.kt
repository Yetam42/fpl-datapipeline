package com.example.fpl_android_app.ui

/**
 * Bottom-Navigation-Tabs. Bewusst ein einfaches Enum ohne Icons-Dependency -
 * die Icons sind reine Text/Emoji-Platzhalter.
 */
enum class AppTab(val label: String, val emoji: String) {
    BRIEFING("Briefing", "📰"),
    MANAGER("Manager", "🌐"),
    KADER("Kader", "👥"),
    ANALYSE("Analyse", "📊"),
    SETUP("Setup", "⚙"),
}
