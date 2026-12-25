package org.narna.mobile.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.RadioButton
import androidx.compose.material3.SegmentedButton
import androidx.compose.material3.SegmentedButtonDefaults
import androidx.compose.material3.SingleChoiceSegmentedButtonRow
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.launch
import org.narna.mobile.data.ShopSession
import org.narna.mobile.data.get
import org.narna.mobile.data.str

@Composable
fun SignInScreen(session: ShopSession) {
    val scope = rememberCoroutineScope()
    var mode by rememberSaveable { mutableIntStateOf(0) }
    var email by rememberSaveable { mutableStateOf("") }
    var name by rememberSaveable { mutableStateOf("") }
    var password by remember2()
    var key by remember2()
    val modes = listOf("Tạo tài khoản", "Đăng nhập", "Nhân viên", "Mã")

    Column(
        Modifier.fillMaxSize().safeDrawingPadding().imePadding().verticalScroll(rememberScrollState()).padding(20.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        Spacer(Modifier.height(12.dp))
        Text("Nana Shop", style = MaterialTheme.typography.headlineMedium, fontWeight = FontWeight.Bold)
        Text(
            "Nhân viên AI cho shop bán hàng online: trả lời khách, ghi đơn, báo bạn khi cần người thật.",
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
        SingleChoiceSegmentedButtonRow(Modifier.fillMaxWidth()) {
            modes.forEachIndexed { i, label ->
                SegmentedButton(
                    selected = mode == i,
                    onClick = { mode = i; session.error = null },
                    shape = SegmentedButtonDefaults.itemShape(i, modes.size),
                ) { Text(label, maxLines = 1, style = MaterialTheme.typography.labelMedium) }
            }
        }
        if (mode != 3) {
            OutlinedTextField(email, { email = it }, label = { Text("Email") }, singleLine = true,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Email), modifier = Modifier.fillMaxWidth())
        }
        if (mode == 0) {
            OutlinedTextField(name, { name = it }, label = { Text("Tên shop (tuỳ chọn)") }, singleLine = true, modifier = Modifier.fillMaxWidth())
        }
        if (mode in 0..2) {
            OutlinedTextField(password, { password = it }, label = { Text(if (mode == 0) "Mật khẩu (8 ký tự trở lên)" else "Mật khẩu") },
                singleLine = true, visualTransformation = PasswordVisualTransformation(),
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password), modifier = Modifier.fillMaxWidth())
        }
        if (mode == 3) {
            OutlinedTextField(key, { key = it }, label = { Text("Mã đăng nhập (uap_live_… hoặc nana_m_…)") }, singleLine = true, modifier = Modifier.fillMaxWidth())
        }
        session.error?.let { ErrorBanner(it) }
        val ready = when (mode) {
            0 -> email.contains("@") && password.length >= 8
            1, 2 -> email.contains("@") && password.isNotEmpty()
            else -> key.isNotBlank()
        }
        Button(
            onClick = {
                scope.launch {
                    when (mode) {
                        0 -> session.signUp(email, name, password)
                        1 -> session.login(email, password)
                        2 -> session.memberLogin(email, password)
                        else -> session.signInWithKey(key)
                    }
                }
            },
            enabled = ready && !session.busy,
            modifier = Modifier.fillMaxWidth().height(52.dp),
        ) {
            if (session.busy) CircularProgressIndicator(Modifier.height(22.dp), strokeWidth = 2.dp)
            else Text(if (mode == 0) "Tạo tài khoản" else "Đăng nhập")
        }
        Text(
            when (mode) {
                0 -> "Gói Free: 1 Page, 300 tin nhắn AI mỗi tháng. Mật khẩu dùng để đăng nhập lại trên máy khác."
                2 -> "Dành cho nhân viên được chủ shop mời vào."
                3 -> "Mã đăng nhập lấy ở narna.org, mục Tài khoản."
                else -> "Quên mật khẩu? Mở narna.org/account để nhận link đăng nhập qua email."
            },
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
    }
}

@Composable
private fun remember2() = rememberSaveable { mutableStateOf("") }

@Composable
fun CreateShopScreen(session: ShopSession) {
    val scope = rememberCoroutineScope()
    var selected by rememberSaveable { mutableStateOf("custom") }
    var shopName by rememberSaveable { mutableStateOf("") }
    Column(
        Modifier.fillMaxSize().safeDrawingPadding().imePadding().verticalScroll(rememberScrollState()).padding(20.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Text("Tạo shop", style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.Bold)
        Text("Bắt đầu với shop trống hoặc shop mẫu. Sửa mọi thông tin sau trong Cài đặt → Kiến thức shop.",
            style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
        Group {
            option("custom", "Shop trống", "Tự nhập thông tin từ đầu", selected) { selected = it }
            session.publicPresets.forEach { p ->
                option(p["key"].str, p["title"].str, p["subtitle"].str, selected) { selected = it }
            }
        }
        if (selected == "custom") {
            OutlinedTextField(shopName, { shopName = it }, label = { Text("Tên shop") }, singleLine = true, modifier = Modifier.fillMaxWidth())
        }
        session.error?.let { ErrorBanner(it) }
        Button(
            onClick = { scope.launch { if (selected == "custom") session.createShop(null, shopName.trim()) else session.createShop(selected, null) } },
            enabled = !session.busy && (selected != "custom" || shopName.isNotBlank()),
            modifier = Modifier.fillMaxWidth().height(52.dp),
        ) { Text("Tạo shop") }
        TextButton(onClick = { session.signOut() }, modifier = Modifier.align(Alignment.CenterHorizontally)) { Text("Đăng xuất") }
    }
}

@Composable
private fun option(key: String, title: String, subtitle: String, selected: String, onPick: (String) -> Unit) {
    Row(
        Modifier.fillMaxWidth().selectable(selected = selected == key, onClick = { onPick(key) }).padding(horizontal = 12.dp, vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        RadioButton(selected = selected == key, onClick = { onPick(key) })
        Column(Modifier.padding(start = 6.dp)) {
            Text(title, style = MaterialTheme.typography.bodyLarge)
            if (subtitle.isNotBlank()) Text(subtitle, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}
