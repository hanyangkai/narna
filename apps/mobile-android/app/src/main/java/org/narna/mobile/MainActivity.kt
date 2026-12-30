package org.narna.mobile

import android.app.Application
import android.content.Intent
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.viewModels
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.AndroidViewModel
import org.narna.mobile.data.SecureStore
import org.narna.mobile.data.ShopApi
import org.narna.mobile.data.ShopSession
import org.narna.mobile.data.widgetRoute
import org.narna.mobile.ui.NanaApp
import org.narna.mobile.ui.NanaTheme
import org.narna.mobile.widget.TodayWidget

/** Keeps the session across rotation. */
class SessionHolder(app: Application) : AndroidViewModel(app) {
    private val store = SecureStore(app)
    val session = ShopSession(ShopApi(BuildConfig.API_BASE, { store.apiKey }), store)
}

class MainActivity : ComponentActivity() {
    private val holder: SessionHolder by viewModels()

    /** The screen that a tap on the widget asked for, until the app has opened it. */
    private var asked by mutableStateOf<String?>(null)

    override fun onCreate(savedInstanceState: Bundle?) {
        enableEdgeToEdge()
        super.onCreate(savedInstanceState)
        if (savedInstanceState == null) asked = widgetRoute(intent?.getStringExtra(TodayWidget.OPEN))
        setContent {
            NanaTheme {
                NanaApp(holder.session, asked) { asked = null }
            }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        asked = widgetRoute(intent.getStringExtra(TodayWidget.OPEN))
    }
}
