package org.narna.mobile

import android.app.Application
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.viewModels
import androidx.lifecycle.AndroidViewModel
import org.narna.mobile.data.SecureStore
import org.narna.mobile.data.ShopApi
import org.narna.mobile.data.ShopSession
import org.narna.mobile.ui.NanaApp
import org.narna.mobile.ui.NanaTheme

/** Keeps the session across rotation. */
class SessionHolder(app: Application) : AndroidViewModel(app) {
    private val store = SecureStore(app)
    val session = ShopSession(ShopApi(BuildConfig.API_BASE, { store.apiKey }), store)
}

class MainActivity : ComponentActivity() {
    private val holder: SessionHolder by viewModels()

    override fun onCreate(savedInstanceState: Bundle?) {
        enableEdgeToEdge()
        super.onCreate(savedInstanceState)
        setContent {
            NanaTheme {
                NanaApp(holder.session)
            }
        }
    }
}
