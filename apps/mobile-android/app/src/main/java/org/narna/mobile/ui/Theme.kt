package org.narna.mobile.ui

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color

val Navy = Color(0xFF01344F)
val Cyan = Color(0xFF06D9F0)

private val Light = lightColorScheme(
    primary = Navy,
    onPrimary = Color.White,
    secondary = Color(0xFF0B7A8C),
    tertiary = Cyan,
    background = Color(0xFFF6F7F9),
    surface = Color.White,
    surfaceVariant = Color(0xFFEDF0F3),
    primaryContainer = Color(0xFFD6EEF5),
    onPrimaryContainer = Navy,
)

private val Dark = darkColorScheme(
    primary = Color(0xFF7FD9EA),
    onPrimary = Color(0xFF00222F),
    secondary = Color(0xFF69CDDB),
    tertiary = Cyan,
    primaryContainer = Color(0xFF0F4A63),
    onPrimaryContainer = Color(0xFFD6EEF5),
)

@Composable
fun NanaTheme(content: @Composable () -> Unit) {
    MaterialTheme(colorScheme = if (isSystemInDarkTheme()) Dark else Light, content = content)
}
