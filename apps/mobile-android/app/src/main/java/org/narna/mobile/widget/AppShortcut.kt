package org.narna.mobile.widget

import android.content.Context
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Typeface
import android.net.Uri
import androidx.core.content.pm.ShortcutInfoCompat
import androidx.core.content.pm.ShortcutManagerCompat
import androidx.core.graphics.createBitmap
import androidx.core.graphics.drawable.IconCompat

private val colours = listOf("#0e7490", "#4338ca", "#b45309", "#15803d", "#be185d", "#1d4ed8")

/**
 * Asks the launcher to put a shared app on the home screen. It opens in the browser, not inside this app:
 * a stranger's code must not run next to the shop's sign-in key.
 */
fun pinSharedApp(context: Context, id: String, title: String, url: String): Boolean {
    if (!ShortcutManagerCompat.isRequestPinShortcutSupported(context)) return false
    val name = title.ifBlank { "App" }
    val shortcut = ShortcutInfoCompat.Builder(context, "app-$id")
        .setShortLabel(name)
        .setIcon(IconCompat.createWithAdaptiveBitmap(letterIcon(id, name)))
        .setIntent(Intent(Intent.ACTION_VIEW, Uri.parse(url)))
        .build()
    return ShortcutManagerCompat.requestPinShortcut(context, shortcut, null)
}

/** The same letter and colour as the icon that narna.org draws for the app. */
private fun letterIcon(id: String, title: String): Bitmap {
    val size = 432
    val bitmap = createBitmap(size, size)
    val canvas = Canvas(bitmap)
    canvas.drawColor(Color.parseColor(colours[id.sumOf { it.code } % colours.size]))
    val paint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.WHITE
        textSize = size * 0.38f
        typeface = Typeface.DEFAULT_BOLD
        textAlign = Paint.Align.CENTER
    }
    val letter = (title.firstOrNull { it.isLetterOrDigit() } ?: 'N').uppercase()
    canvas.drawText(letter, size / 2f, size / 2f - (paint.ascent() + paint.descent()) / 2, paint)
    return bitmap
}
