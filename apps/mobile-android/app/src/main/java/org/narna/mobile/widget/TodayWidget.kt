package org.narna.mobile.widget

import android.app.PendingIntent
import android.appwidget.AppWidgetManager
import android.appwidget.AppWidgetProvider
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.view.View
import android.widget.RemoteViews
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withTimeout
import org.narna.mobile.BuildConfig
import org.narna.mobile.MainActivity
import org.narna.mobile.R
import org.narna.mobile.data.ApiError
import org.narna.mobile.data.SecureStore
import org.narna.mobile.data.ShopApi
import org.narna.mobile.data.Today
import org.narna.mobile.data.loadToday
import java.text.DateFormat
import java.util.Date

/** "Hôm nay" on the home screen: new orders, customers waiting for a person, steps waiting for approval. */
class TodayWidget : AppWidgetProvider() {
    override fun onUpdate(context: Context, manager: AppWidgetManager, ids: IntArray) {
        draw(context)
        val pending = goAsync()
        CoroutineScope(Dispatchers.IO).launch {
            try {
                val store = SecureStore(context)
                // Android gives a receiver about ten seconds.
                save(context, withTimeout(8_000) { loadToday(ShopApi(BuildConfig.API_BASE, { store.apiKey }), store) })
            } catch (e: ApiError.Unauthorized) {
                save(context, null)
            } catch (e: Exception) {
                // No connection: the last numbers stay, with the time they are from.
            } finally {
                pending.finish()
            }
        }
    }

    companion object {
        const val OPEN = "open"
        private const val PREFS = "today_widget"

        /** The app calls this with what it just loaded, and with null after signing out. */
        fun save(context: Context, today: Today?) {
            context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().apply {
                clear()
                if (today != null) {
                    putString("shop", today.shop)
                    putInt("orders", today.newOrders)
                    putInt("inbox", today.needsHuman)
                    putInt("approvals", today.approvals)
                    putLong("at", System.currentTimeMillis())
                }
            }.apply()
            draw(context)
        }

        private fun draw(context: Context) {
            val manager = AppWidgetManager.getInstance(context) ?: return
            val name = ComponentName(context, TodayWidget::class.java)
            if (manager.getAppWidgetIds(name).isEmpty()) return
            val saved = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
            val at = saved.getLong("at", 0)
            val views = RemoteViews(context.packageName, R.layout.widget_today)
            views.setTextViewText(R.id.widget_shop, saved.getString("shop", null)?.ifBlank { null } ?: context.getString(R.string.app_name))
            views.setTextViewText(
                R.id.widget_time,
                if (at > 0) context.getString(R.string.widget_updated, DateFormat.getTimeInstance(DateFormat.SHORT).format(Date(at))) else "",
            )
            views.setViewVisibility(R.id.widget_numbers, if (at > 0) View.VISIBLE else View.GONE)
            views.setViewVisibility(R.id.widget_empty, if (at > 0) View.GONE else View.VISIBLE)
            views.setOnClickPendingIntent(R.id.widget_root, open(context, null, 0))
            listOf(
                Triple("orders", R.id.widget_orders, R.id.widget_orders_box),
                Triple("inbox", R.id.widget_inbox, R.id.widget_inbox_box),
                Triple("approvals", R.id.widget_approvals, R.id.widget_approvals_box),
            ).forEachIndexed { i, (route, number, box) ->
                val count = saved.getInt(route, 0)
                views.setTextViewText(number, if (count > 99) "99+" else "$count")
                views.setOnClickPendingIntent(box, open(context, route, i + 1))
            }
            manager.updateAppWidget(name, views)
        }

        private fun open(context: Context, route: String?, code: Int): PendingIntent = PendingIntent.getActivity(
            context,
            code,
            Intent(context, MainActivity::class.java).putExtra(OPEN, route).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )

        /** Opens the launcher's own "add widget" sheet. False when the launcher has none. */
        fun askToAdd(context: Context): Boolean {
            val manager = AppWidgetManager.getInstance(context) ?: return false
            return manager.isRequestPinAppWidgetSupported && manager.requestPinAppWidget(ComponentName(context, TodayWidget::class.java), null, null)
        }
    }
}
