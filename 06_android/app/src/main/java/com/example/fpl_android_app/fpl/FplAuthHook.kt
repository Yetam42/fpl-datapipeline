package com.example.fpl_android_app.fpl

import android.webkit.JavascriptInterface

/**
 * Gemeinsamer Token-Capture-Hook fuer die FPL-WebViews (Login-Overlay und
 * Manager-Tab): injiziertes JS fängt den X-API-Authorization-Header aus
 * fetch/XMLHttpRequest ab, shouldInterceptRequest ergänzt die Request-Header.
 *
 * Wichtig: Es werden nur Schluesselnamen diagnostiziert - Token-Werte gehen
 * ausschliesslich an onApiAuth und werden nie geloggt oder angezeigt.
 */

internal val FPL_AUTH_HOOK_JS = """
(function() {
    if (window.__fplAuthHooked) { return; }
    window.__fplAuthHooked = true;

    function report(value) {
        try { if (value) { window.FplAuthBridge.onApiAuth(String(value)); } } catch (e) {}
    }
    function diag(msg) {
        try { window.FplAuthBridge.onDiagnostic(String(msg)); } catch (e) {}
    }
    function checkPair(name, value) {
        var lower = String(name).toLowerCase();
        if (lower === 'x-api-authorization' && value) {
            diag('capture: x-api-authorization');
            report(value);
        } else if (lower === 'authorization' || lower.indexOf('auth') !== -1) {
            diag('seen-header: ' + lower);
        }
    }
    function inspectHeaders(headers) {
        // Nur echte Objekte (Headers/plain object/Array) pruefen - alles andere
        // (z. B. String, null, undefined) unangetastet lassen, damit der Hook den
        // Request nie beeinflusst.
        if (!headers || typeof headers !== 'object') { return; }
        if (typeof headers.forEach === 'function') {
            headers.forEach(function(value, name) { checkPair(name, value); });
            return;
        }
        if (Array.isArray(headers)) {
            for (var i = 0; i < headers.length; i++) {
                var pair = headers[i];
                if (pair && pair.length >= 2) { checkPair(pair[0], pair[1]); }
            }
            return;
        }
        if (typeof headers.get === 'function') {
            var v = headers.get('X-API-Authorization') || headers.get('x-api-authorization');
            if (v) { checkPair('x-api-authorization', v); }
            var a = headers.get('Authorization') || headers.get('authorization');
            if (a) { diag('seen-header: authorization'); }
            return;
        }
        for (var key in headers) {
            if (Object.prototype.hasOwnProperty.call(headers, key)) {
                checkPair(key, headers[key]);
            }
        }
    }

    var originalFetch = window.fetch;
    if (typeof originalFetch === 'function') {
        window.fetch = function(input, init) {
            try {
                if (input && input.headers) { inspectHeaders(input.headers); }
                if (init && init.headers) { inspectHeaders(init.headers); }
            } catch (e) {}
            return originalFetch.apply(this, arguments);
        };
    }

    var originalSetHeader = XMLHttpRequest.prototype.setRequestHeader;
    XMLHttpRequest.prototype.setRequestHeader = function(name, value) {
        try { checkPair(name, value); } catch (e) {}
        return originalSetHeader.apply(this, arguments);
    };

    diag('hook-installed');
})();
""".trimIndent()

// Nur Schluesselnamen loggen (niemals Werte!)
internal val FPL_AUTH_STORAGE_DIAG_JS = """
(function() {
    try {
        var lsKeys = [];
        for (var i = 0; i < localStorage.length; i++) { lsKeys.push(localStorage.key(i)); }
        var ssKeys = [];
        for (var j = 0; j < sessionStorage.length; j++) { ssKeys.push(sessionStorage.key(j)); }
        window.FplAuthBridge.onDiagnostic('localStorage keys: ' + lsKeys.join(', '));
        window.FplAuthBridge.onDiagnostic('sessionStorage keys: ' + ssKeys.join(', '));
    } catch (e) {}
})();
""".trimIndent()

internal class FplAuthJsBridge(
    private val onApiAuth: (String) -> Unit,
    private val onDiagnostic: (String) -> Unit,
) {
    @JavascriptInterface
    fun onApiAuth(headerValue: String?) {
        val value = headerValue?.trim().orEmpty()
        if (value.isNotEmpty()) onApiAuth(value)
    }

    @JavascriptInterface
    fun onDiagnostic(message: String?) {
        if (!message.isNullOrEmpty()) onDiagnostic(message)
    }
}

/** Liefert den X-API-Authorization-Wert aus Request-Headern (case-insensitive). */
internal fun extractApiAuthHeader(headers: Map<String, String>): String? =
    headers.entries.firstOrNull {
        it.key.equals("x-api-authorization", ignoreCase = true)
    }?.value?.takeIf { it.isNotBlank() }
