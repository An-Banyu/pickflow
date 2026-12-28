package com.videodl.app

import android.content.Context
import android.os.Build
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

private const val DEFAULT_SYNC_URL = "https://pickflow-sync.tangshu333.workers.dev"

private val PAN_LABELS = mapOf(
    "baidu" to "百度网盘", "quark" to "夸克网盘", "pan123" to "123云盘", "pikpak" to "PikPak",
)

private fun fmtSyncTime(ts: Long): String {
    if (ts <= 0L) return "尚未同步"
    return runCatching {
        SimpleDateFormat("yyyy-MM-dd HH:mm", Locale.getDefault()).format(Date(ts * 1000L))
    }.getOrDefault("已同步")
}

private fun formatSyncSummary(sum: JSONObject?): String {
    if (sum == null) return "云端暂无登录态，点击「立即同步」即可上传"
    val parts = mutableListOf<String>()
    if (sum.optBoolean("bilibili")) parts.add("B站")
    val sites = sum.optJSONArray("sites")
    if (sites != null && sites.length() > 0) {
        val list = List(minOf(sites.length(), 8)) { sites.optString(it) }.filter { it.isNotEmpty() }
        if (list.isNotEmpty()) parts.add("网站：" + list.joinToString("、") + if (sites.length() > 8) " 等 ${sites.length()} 个" else "")
    }
    val pans = sum.optJSONArray("pan")
    if (pans != null && pans.length() > 0) {
        val list = List(pans.length()) { PAN_LABELS[pans.optString(it)] ?: pans.optString(it) }.filter { it.isNotEmpty() }
        if (list.isNotEmpty()) parts.add("网盘：" + list.joinToString("、"))
    }
    if (sum.optBoolean("tg_api")) parts.add("Telegram API 密钥")
    return if (parts.isEmpty()) "云端暂无登录态（可点击「立即同步」上传）" else parts.joinToString(" · ")
}

/**
 * 手机版拾光账号与端到端加密云同步状态机。
 * 加解密在 Python 共享核心（app/cloud_sync.py）+ Kotlin SecureStore.aesGcm* 完成，与电脑版 100% 互通。
 */
class SyncModel(private val vm: MainViewModel, app: Context) {
    private val prefs = app.getSharedPreferences("settings", Context.MODE_PRIVATE)

    var loggedIn by mutableStateOf(false)
        private set
    var username by mutableStateOf("")
        private set
    var serverUrl by mutableStateOf(prefs.getString("sync_url", DEFAULT_SYNC_URL)?.ifBlank { DEFAULT_SYNC_URL } ?: DEFAULT_SYNC_URL)
        private set
    var vaultVersion by mutableIntStateOf(0)
        private set
    var lastSyncAt by mutableLongStateOf(0L)
        private set
    var summaryText by mutableStateOf("")
        private set
    var busy by mutableStateOf(false)
        private set
    var error by mutableStateOf("")
        private set
    var autoSync by mutableStateOf(prefs.getBoolean("sync_auto", true))
        private set

    private fun deviceName(): String {
        val model = listOf(Build.BRAND, Build.MODEL).filter { !it.isNullOrBlank() }.joinToString(" ").trim()
        return if (model.isNotEmpty()) "拾光手机版 ($model)" else "拾光手机版 (Android)"
    }

    fun start() {
        vm.viewModelScope.launch(Dispatchers.IO) {
            val st = runCatching { PyBridge.syncStatus() }.getOrNull() ?: return@launch
            withContext(Dispatchers.Main) { applyStatus(st) }
            if (st.optBoolean("logged_in") && autoSync) {
                delay(4000)
                syncNow(mode = "merge", silent = true)
            }
        }
    }

    private fun applyStatus(st: JSONObject) {
        loggedIn = st.optBoolean("logged_in")
        username = st.optString("username")
        st.optString("server_url").takeIf { it.isNotBlank() }?.let { serverUrl = it }
        vaultVersion = st.optInt("vault_version", 0)
        lastSyncAt = st.optLong("last_sync_at", 0L)
        summaryText = formatSyncSummary(st.optJSONObject("summary"))
    }

    fun toggleAutoSync(on: Boolean) {
        autoSync = on
        prefs.edit().putBoolean("sync_auto", on).apply()
    }

    fun register(url: String, user: String, pass: String, invite: String) {
        if (busy) return
        val srv = url.trim().ifEmpty { DEFAULT_SYNC_URL }
        busy = true
        error = ""
        vm.viewModelScope.launch(Dispatchers.IO) {
            val res = runCatching { PyBridge.syncRegister(srv, user.trim(), pass, invite.trim(), deviceName()) }
                .getOrElse { JSONObject().put("ok", false).put("error", it.message ?: "注册失败") }
            withContext(Dispatchers.Main) {
                busy = false
                if (!res.optBoolean("ok")) {
                    error = res.optString("error", "注册失败")
                    vm.toast(error)
                } else {
                    prefs.edit().putString("sync_url", srv).apply()
                    res.optJSONObject("status")?.let { applyStatus(it) }
                    vm.toast("拾光账号注册成功，正在同步登录态…")
                    syncNow("merge", silent = false)
                }
            }
        }
    }

    fun login(url: String, user: String, pass: String) {
        if (busy) return
        val srv = url.trim().ifEmpty { DEFAULT_SYNC_URL }
        busy = true
        error = ""
        vm.viewModelScope.launch(Dispatchers.IO) {
            val res = runCatching { PyBridge.syncLogin(srv, user.trim(), pass, deviceName()) }
                .getOrElse { JSONObject().put("ok", false).put("error", it.message ?: "登录失败") }
            withContext(Dispatchers.Main) {
                busy = false
                if (!res.optBoolean("ok")) {
                    error = res.optString("error", "登录失败")
                    vm.toast(error)
                } else {
                    prefs.edit().putString("sync_url", srv).apply()
                    res.optJSONObject("status")?.let { applyStatus(it) }
                    vm.toast("拾光账号登录成功，正在拉取并合并登录态…")
                    syncNow("merge", silent = false)
                }
            }
        }
    }

    fun logout() {
        if (busy) return
        busy = true
        error = ""
        vm.viewModelScope.launch(Dispatchers.IO) {
            val res = runCatching { PyBridge.syncLogout() }.getOrNull()
            withContext(Dispatchers.Main) {
                busy = false
                res?.optJSONObject("status")?.let { applyStatus(it) } ?: run { loggedIn = false; username = "" }
                vm.toast("已退出拾光账号（本机已保存的网站/网盘登录不受影响）")
            }
        }
    }

    fun syncNow(mode: String = "merge", silent: Boolean = false) {
        if (busy || !loggedIn) return
        busy = true
        error = ""
        vm.viewModelScope.launch(Dispatchers.IO) {
            // 1. 从 PanEngine 安全读取网盘账号与 TG API 密钥
            val panArr = if (PanEngine.alive) {
                val (r, e) = PanEngine.callBlocking("exportAccounts", timeoutMs = 6000)
                if (e.isEmpty() && r is JSONArray) r.toString() else "[]"
            } else "[]"
            val tgObj = if (PanEngine.alive) {
                val (r, e) = PanEngine.callBlocking("tgExportApi", timeoutMs = 6000)
                if (e.isEmpty() && r is JSONObject) r.toString() else "{}"
            } else "{}"
            val localPrefs = JSONObject()
                .put("codec_preference", vm.codecPref)
                .put("show_hdr", vm.showHdr)
                .put("save_subs", vm.wantSubs)
                .put("save_danmaku", vm.wantDanmaku)
                .put("danmaku_fps", vm.danmakuFps)
                .put("danmaku_area", vm.danmakuArea)
                .put("max_collection_entries", vm.maxCollectionEntries)
                .put("theme", vm.themeMode)
                .put("dark_oled", vm.darkOled)
                .toString()

            val res = runCatching { PyBridge.syncNow(panArr, tgObj, localPrefs, mode) }
                .getOrElse { JSONObject().put("ok", false).put("error", it.message ?: "同步失败") }

            // 2. 把云端拉下来的网盘账号 / TG API 写入 PanEngine（本机 Keystore 加密落盘）
            if (res.optBoolean("ok") && PanEngine.alive) {
                val impPan = res.optJSONArray("import_pan_accounts")
                if (impPan != null && impPan.length() > 0) {
                    PanEngine.callBlocking("importAccounts",
                        JSONObject().put("accounts", impPan).put("overwrite", mode == "pull"), timeoutMs = 8000)
                }
                val impTg = res.optJSONObject("import_tg_api")
                if (impTg != null && impTg.optInt("apiId", 0) > 0 && impTg.optString("apiHash").length == 32) {
                    PanEngine.callBlocking("tgImportApi", impTg, timeoutMs = 8000)
                }
            }

            withContext(Dispatchers.Main) {
                busy = false
                if (!res.optBoolean("ok")) {
                    error = res.optString("error", "云同步失败")
                    if (!silent) vm.toast(error)
                    return@withContext
                }
                res.optJSONObject("status")?.let { applyStatus(it) }
                vm.refreshBili()
                vm.refreshCookies()
                if (PanEngine.alive) vm.pan.refreshAccounts(check = false)
                if (!silent) {
                    val imp = res.optJSONObject("imported")
                    val got = mutableListOf<String>()
                    if (imp?.optBoolean("bilibili") == true) got.add("B站")
                    imp?.optJSONArray("sites")?.let { a ->
                        if (a.length() > 0) got.add(List(a.length()) { a.optString(it) }.joinToString("、"))
                    }
                    imp?.optJSONArray("pan")?.let { a ->
                        if (a.length() > 0) got.add(List(a.length()) { PAN_LABELS[a.optString(it)] ?: a.optString(it) }.joinToString("、"))
                    }
                    if (imp?.optBoolean("tg_api") == true) got.add("Telegram API 密钥")
                    vm.toast(when {
                        got.isNotEmpty() -> "云同步完成，已拉取：${got.joinToString("、")}"
                        res.optBoolean("pushed") -> "云同步完成，已加密上传本机登录态（v${res.optInt("version", 1)}）"
                        else -> "已是最新状态，无需更新"
                    })
                }
            }
        }
    }
}

@Composable
fun SyncRows(vm: MainViewModel) {
    val s = vm.sync
    var isRegister by remember { mutableStateOf(false) }
    var server by remember(s.serverUrl) { mutableStateOf(s.serverUrl) }
    var user by remember { mutableStateOf("") }
    var pass by remember { mutableStateOf("") }
    var pass2 by remember { mutableStateOf("") }
    var invite by remember { mutableStateOf("") }
    var localErr by remember { mutableStateOf("") }

    Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        // 状态概览卡片
        Surface(shape = RoundedCornerShape(14.dp), color = P.subtle, border = BorderStroke(1.dp, P.border),
            modifier = Modifier.fillMaxWidth()) {
            Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text(if (s.loggedIn) "拾光账号 · ${s.username}" else "拾光账号 · 未登录",
                        fontSize = 16.sp, fontWeight = FontWeight.SemiBold, color = P.text)
                    Tag(if (s.busy) "同步中…" else if (s.loggedIn) "已连接 v${s.vaultVersion}" else "端到端加密",
                        P.tintAccent, P.accent)
                }
                if (s.loggedIn) {
                    Text("上次同步：${fmtSyncTime(s.lastSyncAt)}", fontSize = 12.sp, color = P.text3)
                    Text(s.summaryText, fontSize = 13.sp, color = P.text2, lineHeight = 19.sp)
                } else {
                    Text("登录同一个拾光账号，即可与电脑版共享 B站、X、YouTube、百度/夸克/123/PikPak 网盘登录态与 Telegram API 密钥。",
                        fontSize = 12.sp, color = P.text3, lineHeight = 18.sp)
                }
                val errMsg = localErr.ifEmpty { s.error }
                if (errMsg.isNotEmpty()) {
                    Text(errMsg, fontSize = 12.sp, color = P.err, lineHeight = 17.sp)
                }
            }
        }

        if (!s.loggedIn) {
            // 登录 / 注册切换胶囊
            Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(12.dp)).background(P.subtle).padding(3.dp)) {
                listOf(false to "登录已有账号", true to "注册新账号").forEach { (reg, label) ->
                    val on = isRegister == reg
                    Box(Modifier.weight(1f).clip(RoundedCornerShape(9.dp))
                        .background(if (on) P.surface else Color.Transparent)
                        .clickable { isRegister = reg; localErr = "" }
                        .padding(vertical = 8.dp), contentAlignment = Alignment.Center) {
                        Text(label, fontSize = 13.sp, fontWeight = if (on) FontWeight.SemiBold else FontWeight.Normal,
                            color = if (on) P.text else P.text3)
                    }
                }
            }

            OutlinedTextField(value = server, onValueChange = { server = it }, label = { Text("同步服务器地址") },
                singleLine = true, modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(12.dp))
            OutlinedTextField(value = user, onValueChange = { user = it }, label = { Text("拾光账号名") },
                singleLine = true, modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(12.dp))
            OutlinedTextField(value = pass, onValueChange = { pass = it }, label = { Text("同步密码（至少 6 位，本地加密）") },
                singleLine = true, visualTransformation = PasswordVisualTransformation(),
                modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(12.dp))
            if (isRegister) {
                OutlinedTextField(value = pass2, onValueChange = { pass2 = it }, label = { Text("再次输入同步密码") },
                    singleLine = true, visualTransformation = PasswordVisualTransformation(),
                    modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(12.dp))
                OutlinedTextField(value = invite, onValueChange = { invite = it }, label = { Text("私人邀请码") },
                    singleLine = true, modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(12.dp))
            }

            PrimaryButton(
                text = if (s.busy) "正在连接…" else if (isRegister) "注册并首次同步" else "登录并同步",
                color = P.accent,
                enabled = !s.busy,
                modifier = Modifier.fillMaxWidth(),
            ) {
                localErr = ""
                if (user.trim().length < 3 || pass.length < 6) {
                    localErr = "请输入至少 3 位账号名和至少 6 位同步密码"
                } else if (isRegister) {
                    if (pass != pass2) localErr = "两次输入的密码不一致"
                    else s.register(server, user, pass, invite)
                } else {
                    s.login(server, user, pass)
                }
            }
        } else {
            PrimaryButton(
                text = if (s.busy) "正在同步…" else "立即同步（智能合并）",
                color = P.accent,
                enabled = !s.busy,
                modifier = Modifier.fillMaxWidth(),
            ) { s.syncNow("merge", silent = false) }

            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlineButton("上传覆盖云端", Modifier.weight(1f)) { if (!s.busy) s.syncNow("push", silent = false) }
                OutlineButton("云端覆盖本机", Modifier.weight(1f)) { if (!s.busy) s.syncNow("pull", silent = false) }
            }

            HorizontalDivider(color = P.border)
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text("启动时自动同步", fontSize = 15.sp, color = P.text)
                    Text("打开 App 后自动与云端加密合并登录态", fontSize = 12.sp, color = P.text3)
                }
                Switch(s.autoSync, { s.toggleAutoSync(it) })
            }
            OutlineButton("退出拾光账号", color = P.err, modifier = Modifier.fillMaxWidth()) { if (!s.busy) s.logout() }
        }

        Text("安全说明：所有 Cookie 与网盘凭证均在离开手机前用同步密码执行 AES-256-GCM 加密，云端仅存密文。" +
            "Telegram 仅同步 api_id / api_hash，手机和电脑仍各自扫码作为独立设备登录，避免互相踢下线。",
            fontSize = 12.sp, color = P.text3, lineHeight = 18.sp)
    }
}
