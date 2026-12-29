package org.narna.mobile.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.Send
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.FilledIconButton
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.launch
import org.narna.mobile.data.ApiError
import org.narna.mobile.data.get
import org.narna.mobile.data.str

/** One chat line. [mine] = written by the shop side. */
data class Bubble(val mine: Boolean, val text: String, val who: String = "")

val chatSuggestions = listOf(
    "Tóm tắt đơn hôm nay",
    "Hội thoại nào cần người xử lý?",
    "Soạn bài đăng giới thiệu shop",
    "Còn bao nhiêu tin nhắn AI tháng này?",
)

@Composable
fun ChatTab() {
    val session = LocalSession.current
    val scope = rememberCoroutineScope()
    val messages = remember(session.shopId) { mutableStateListOf<Bubble>() }
    var loaded by remember(session.shopId) { mutableStateOf(false) }
    var sending by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }

    LaunchedEffect(session.shopId) {
        try {
            val history = session.api.chatHistory(session.shopId)
            messages.clear()
            messages.addAll(history.map { Bubble(it["role"].str == "owner", it["text"].str) })
        } catch (e: ApiError.Unauthorized) {
            session.signedOutBy(e)
        } catch (e: Exception) {
            error = e.message
        }
        loaded = true
    }

    fun send(text: String) {
        val t = text.trim()
        if (t.isEmpty() || sending) return
        messages.add(Bubble(true, t))
        sending = true
        error = null
        scope.launch {
            try {
                val reply = session.api.chat(session.shopId, t)["reply"].str
                messages.add(Bubble(false, reply.ifBlank { "(Nana chưa có câu trả lời.)" }))
            } catch (e: ApiError.Unauthorized) {
                session.signedOutBy(e)
            } catch (e: Exception) {
                error = e.message
            } finally {
                sending = false
            }
        }
    }

    Screen("Nana", back = false) { pad ->
        Column(Modifier.fillMaxSize().padding(pad).imePadding()) {
            error?.let { ErrorBanner(it) }
            Box(Modifier.weight(1f).fillMaxWidth()) {
                when {
                    !loaded -> CircularProgressIndicator(Modifier.align(Alignment.Center))
                    messages.isEmpty() -> ChatWelcome(onPick = ::send)
                    else -> BubbleList(messages, typing = sending)
                }
            }
            Composer(placeholder = "Nhắn cho Nana…", busy = sending, onSend = ::send)
        }
    }
}

@Composable
private fun ChatWelcome(onPick: (String) -> Unit) {
    Column(Modifier.fillMaxSize().padding(20.dp), verticalArrangement = Arrangement.Center) {
        Text("Chào bạn, mình là Nana", style = MaterialTheme.typography.titleLarge)
        Spacer(Modifier.height(6.dp))
        Text(
            "Hỏi về đơn hàng, khách đang chờ, hoặc nhờ soạn bài đăng. Việc quan trọng sẽ chờ bạn duyệt trước khi làm.",
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
        Spacer(Modifier.height(16.dp))
        chatSuggestions.forEach { s ->
            Surface(
                shape = RoundedCornerShape(14.dp),
                tonalElevation = 2.dp,
                modifier = Modifier.fillMaxWidth().padding(vertical = 4.dp).clickableRow { onPick(s) },
            ) { Text(s, modifier = Modifier.padding(14.dp)) }
        }
    }
}

@Composable
fun BubbleList(messages: List<Bubble>, typing: Boolean = false, modifier: Modifier = Modifier) {
    val state = rememberLazyListState()
    LaunchedEffect(messages.size, typing) {
        val last = messages.size + (if (typing) 1 else 0) - 1
        if (last >= 0) state.animateScrollToItem(last)
    }
    LazyColumn(modifier.fillMaxSize(), state = state, contentPadding = PaddingValues(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        items(messages) { m -> BubbleRow(m) }
        if (typing) item { BubbleRow(Bubble(false, "Nana đang trả lời…")) }
    }
}

@Composable
fun BubbleRow(m: Bubble) {
    Row(Modifier.fillMaxWidth(), horizontalArrangement = if (m.mine) Arrangement.End else Arrangement.Start) {
        Surface(
            shape = RoundedCornerShape(18.dp),
            color = if (m.mine) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.surfaceVariant,
            contentColor = if (m.mine) MaterialTheme.colorScheme.onPrimary else MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.widthIn(max = 320.dp),
        ) {
            Column(Modifier.padding(horizontal = 14.dp, vertical = 10.dp)) {
                if (m.who.isNotBlank()) Text(m.who, style = MaterialTheme.typography.labelSmall)
                Text(m.text, style = MaterialTheme.typography.bodyLarge)
            }
        }
    }
}

/** Text box + send button. Sits above the keyboard (the caller adds imePadding). */
@Composable
fun Composer(placeholder: String, busy: Boolean, enabled: Boolean = true, onSend: (String) -> Unit) {
    var text by rememberSaveable { mutableStateOf("") }
    Surface(tonalElevation = 3.dp) {
        Row(Modifier.fillMaxWidth().padding(horizontal = 10.dp, vertical = 8.dp), verticalAlignment = Alignment.Bottom) {
            OutlinedTextField(
                value = text,
                onValueChange = { text = it },
                placeholder = { Text(placeholder) },
                enabled = enabled,
                maxLines = 5,
                shape = RoundedCornerShape(22.dp),
                keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.Sentences, imeAction = ImeAction.Default),
                modifier = Modifier.weight(1f),
            )
            Spacer(Modifier.size(8.dp))
            FilledIconButton(
                onClick = { onSend(text); text = "" },
                enabled = enabled && !busy && text.isNotBlank(),
                modifier = Modifier.padding(bottom = 4.dp),
            ) {
                if (busy) CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp)
                else Icon(Icons.AutoMirrored.Filled.Send, contentDescription = "Gửi")
            }
        }
    }
}
