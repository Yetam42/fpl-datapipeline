package com.example.fpl_android_app

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.unit.dp
import com.example.fpl_android_app.fpl.FplAppController
import com.example.fpl_android_app.fpl.FplLoginWebViewScreen
import com.example.fpl_android_app.ui.AnalyseScreen
import com.example.fpl_android_app.ui.AppTab
import com.example.fpl_android_app.ui.BriefingTab
import com.example.fpl_android_app.ui.FplManagerState
import com.example.fpl_android_app.ui.FplManagerTab
import com.example.fpl_android_app.ui.createFplManagerWebView
import com.example.fpl_android_app.ui.KaderScreen
import com.example.fpl_android_app.ui.LogsWindow
import com.example.fpl_android_app.ui.SetupTab
import com.example.fpl_android_app.ui.theme.Fpl_android_appTheme

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent {
            Fpl_android_appTheme {
                FplAppRoot()
            }
        }
    }
}

@Composable
fun FplAppRoot() {
    val context = LocalContext.current
    val view = LocalView.current
    val scope = rememberCoroutineScope()
    // Ein einziger Controller haelt allen App-Zustand - Tab-Wechsel verlieren nichts.
    val app = remember { FplAppController(context, scope) }

    // Waehrend eines Fetches den Bildschirm wachhalten, damit Android den
    // (ggf. minutenlangen) Lauf nicht im Standby abbricht.
    DisposableEffect(app.isRunning) {
        val previous = view.keepScreenOn
        if (app.isRunning) {
            view.keepScreenOn = true
        }
        // Bedingungslos restaurieren: beim Uebergang isRunning=true->false ist
        // der State im onDispose bereits wieder false.
        onDispose { view.keepScreenOn = previous }
    }

    // Manager-WebView: Instanz wird einmalig erzeugt und ueber Tab-Wechsel
    // hinweg am Leben gehalten (nur attach/detach), damit offene Seiten
    // (z. B. Transfers) nicht neu geladen werden.
    val managerState = remember { FplManagerState() }
    val managerWebView = remember {
        createFplManagerWebView(context, managerState, app)
    }

    Box(modifier = Modifier.fillMaxSize()) {
        Scaffold(
            topBar = { FplTopBar(app) },
            bottomBar = { FplBottomBar(app) },
        ) { innerPadding ->
            val tabModifier = Modifier
                .fillMaxSize()
                .padding(innerPadding)
            when (app.selectedTab) {
                AppTab.BRIEFING -> BriefingTab(app, tabModifier)
                AppTab.MANAGER -> FplManagerTab(app, managerWebView, managerState, tabModifier)
                AppTab.KADER -> KaderScreen(app, tabModifier)
                AppTab.ANALYSE -> AnalyseScreen(app, tabModifier)
                AppTab.SETUP -> SetupTab(app, tabModifier)
            }
        }

        // WebView weiterhin als Vollbild-Overlay ueber allem.
        if (app.showWebView) {
            FplLoginWebViewScreen(
                onTokenCaptured = { token -> app.onTokenCaptured(token) },
                onCookieStatus = { captured -> app.onCookieStatus(captured) },
                onClose = { app.showWebView = false },
            )
        }
    }

    if (app.showLogsWindow) {
        LogsWindow(app, onDismiss = { app.showLogsWindow = false })
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun FplTopBar(app: FplAppController) {
    TopAppBar(
        title = { Text("FPL Pipeline PoC") },
        actions = {
            TextButton(onClick = { app.showLogsWindow = true }) {
                if (app.isRunning) {
                    CircularProgressIndicator(
                        modifier = Modifier.size(16.dp),
                        strokeWidth = 2.dp,
                    )
                    Text(" ", modifier = Modifier.width(4.dp))
                } else if (app.lastRunOk == false) {
                    Text("⚠ ", color = MaterialTheme.colorScheme.error)
                }
                Text("Logs (${app.logs.size})")
            }
        },
    )
}

@Composable
private fun FplBottomBar(app: FplAppController) {
    NavigationBar {
        AppTab.entries.forEach { tab ->
            NavigationBarItem(
                selected = app.selectedTab == tab,
                onClick = { app.selectedTab = tab },
                icon = { Text(tab.emoji) },
                label = { Text(tab.label) },
            )
        }
    }
}
