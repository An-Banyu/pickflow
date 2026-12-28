package com.videodl.app

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.ui.unit.Density
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.text.font.FontVariation
import androidx.compose.ui.text.ExperimentalTextApi
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.runtime.getValue
import java.io.File
import android.content.Context
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily

/**
 * 向 Claude 应用看齐的暖色调主题，颜色令牌和电脑版 app/theme.py 一致（见 界面设计/设计说明.md）。
 */
data class Palette(
    val dark: Boolean,
    val bg: Color, val sidebar: Color, val surface: Color, val subtle: Color, val chip: Color,
    val hover: Color, val selected: Color, val border: Color, val borderStrong: Color,
    val text: Color, val text2: Color, val text3: Color, val text4: Color,
    val brand: Color, val brand2: Color, val accent: Color, val accentOff: Color, val onAccent: Color, val tintAccent: Color,
    val primary: Color, val onPrimary: Color, val primaryOff: Color,
    val ok: Color, val tintOk: Color, val err: Color, val tintErr: Color, val warn: Color, val info: Color, val tintInfo: Color,
    val track: Color, val tooltip: Color, val onTooltip: Color, val scrim: Color,
)

// 拾光下载（PickFlow）专属「拾光曜蓝 / Luminous Sapphire」配色体系，与电脑版 app/theme.py 完全同步。
val LightPalette = Palette(
    dark = false,
    bg = Color(0xFFF6F8FC), sidebar = Color(0xFFEEF2F9), surface = Color.White, subtle = Color(0xFFEEF2F8),
    chip = Color(0xFFF2F5FB), hover = Color(0x0D0F172A), selected = Color(0xFFE2EBFA),
    border = Color(0x170F1C38), borderStrong = Color(0x2B0F1C38),
    text = Color(0xFF0F172A), text2 = Color(0xFF334155), text3 = Color(0xFF64748B), text4 = Color(0xFF94A3B8),
    brand = Color(0xFF1D6FF2), brand2 = Color(0xFF0EA5E9), accent = Color(0xFF145EE0), accentOff = Color(0xFFA9CBFB), onAccent = Color.White,
    tintAccent = Color(0x1F1D6FF2),
    primary = Color(0xFF0F172A), onPrimary = Color(0xFFF8FAFC), primaryOff = Color(0xFFCBD5E1),
    ok = Color(0xFF16803C), tintOk = Color(0x2116A34A), err = Color(0xFFDC2626), tintErr = Color(0x1CDC2626),
    warn = Color(0xFFB45309), info = Color(0xFF0284C7), tintInfo = Color(0x1F0284C7),
    track = Color(0xFFE2E8F0), tooltip = Color(0xFF0F172A), onTooltip = Color(0xFFF8FAFC), scrim = Color(0x5C0F172A),
)

// 深色（曜石深海蓝黑）
val DarkPalette = Palette(
    dark = true,
    bg = Color(0xFF0D1118), sidebar = Color(0xFF121822), surface = Color(0xFF161D29), subtle = Color(0xFF1A2230),
    chip = Color(0xFF18202E), hover = Color(0x0FE2EFFF), selected = Color(0xFF203048),
    border = Color(0x1ACBDCF7), borderStrong = Color(0x2ECBDCF7),
    text = Color(0xFFF1F5F9), text2 = Color(0xFFCBD5E1), text3 = Color(0xFF8EA0B8), text4 = Color(0xFF5D6E85),
    brand = Color(0xFF38BDF8), brand2 = Color(0xFF2563EB), accent = Color(0xFF2563EB), accentOff = Color(0xFF1E3554), onAccent = Color.White,
    tintAccent = Color(0x2938BDF8),
    primary = Color(0xFFF1F5F9), onPrimary = Color(0xFF0F172A), primaryOff = Color(0xFF334155),
    ok = Color(0xFF4ADE80), tintOk = Color(0x3322C55E), err = Color(0xFFF87171), tintErr = Color(0x33EF4444),
    warn = Color(0xFFFBBF24), info = Color(0xFF38BDF8), tintInfo = Color(0x2E38BDF8),
    track = Color(0xFF222D3F), tooltip = Color(0xFFF1F5F9), onTooltip = Color(0xFF0F172A), scrim = Color(0x9E000000),
)

// 纯黑（OLED）
val OledPalette = Palette(
    dark = true,
    bg = Color(0xFF000000), sidebar = Color(0xFF000000), surface = Color(0xFF0F141E), subtle = Color(0xFF121824),
    chip = Color(0xFF101622), hover = Color(0x0FE2EFFF), selected = Color(0xFF1A273B),
    border = Color(0x1FCBDCF7), borderStrong = Color(0x33CBDCF7),
    text = Color(0xFFE2E8F0), text2 = Color(0xFFB6C2D2), text3 = Color(0xFF8393A8), text4 = Color(0xFF58667A),
    brand = Color(0xFF38BDF8), brand2 = Color(0xFF3B82F6), accent = Color(0xFF2563EB), accentOff = Color(0xFF1B2F4D), onAccent = Color(0xFFF8FAFC),
    tintAccent = Color(0x2638BDF8),
    primary = Color(0xFFDBE4F0), onPrimary = Color(0xFF0B1018), primaryOff = Color(0xFF2A3545),
    ok = Color(0xFF6EE7B7), tintOk = Color(0x2E10B981), err = Color(0xFFF87171), tintErr = Color(0x2EEF4444),
    warn = Color(0xFFFCD34D), info = Color(0xFF7DD3FC), tintInfo = Color(0x2938BDF8),
    track = Color(0xFF1C2536), tooltip = Color(0xFFE2E8F0), onTooltip = Color(0xFF0B1018), scrim = Color(0xBD000000),
)

val LocalPalette = staticCompositionLocalOf { LightPalette }

/**
 * 字体和 Claude 应用一样：中文用手机系统字体；英文正文 VDSans（Hanken Grotesk）、标题 VDSerif（Source Serif 4），
 * 都是最接近 Claude 字体的开源字体（SIL OFL 1.1，见 assets/licenses/fonts-OFL.txt）。字体里没有中文，中文自动用系统字体。
 */
private val DefaultSerif = FontFamily(Font(R.font.vdserif_regular, FontWeight.Normal), Font(R.font.vdserif_semibold, FontWeight.SemiBold))
private val DefaultSans = FontFamily(Font(R.font.vdsans_regular, FontWeight.Normal), Font(R.font.vdsans_medium, FontWeight.Medium),
    Font(R.font.vdsans_semibold, FontWeight.SemiBold), Font(R.font.vdsans_semibold, FontWeight.Bold))

/** 界面英文字体 / 标题字体：默认是自带的开源字体；设置 → 个人与外观 里可以导入自己的字体文件（只存在 App 目录里，换了立即生效） */
var Serif: FontFamily by mutableStateOf(DefaultSerif)
var Sans: FontFamily by mutableStateOf(DefaultSans)

/** 自选字体（设置 → 个人与外观 → 英文字体 / 标题字体）。文件放在 App 私有目录 files/fonts/，不随 App 分发。
 *  导入的字体里没有中文时，中文自动用手机系统字体。 */
object AppFonts {
    private fun dir(ctx: Context) = File(ctx.filesDir, "fonts").apply { mkdirs() }
    fun file(ctx: Context, kind: String) = File(dir(ctx), kind)          // kind：latin / serif

    /** 启动时、导入 / 恢复默认后调用 */
    fun apply(ctx: Context) {
        Sans = fromFile(file(ctx, "latin")) ?: DefaultSans
        Serif = fromFile(file(ctx, "serif")) ?: DefaultSerif
    }

    /** 字体文件 → FontFamily；可变字体（如 300–800 可调粗细）按常规 / 中等 / 半粗 / 粗四档取；不是有效字体返回 null */
    @OptIn(ExperimentalTextApi::class)
    fun fromFile(f: File): FontFamily? {
        if (!f.isFile || f.length() == 0L) return null
        if (runCatching { android.graphics.Typeface.Builder(f).build() }.getOrNull() == null) return null
        return runCatching {
            FontFamily(listOf(FontWeight.Normal, FontWeight.Medium, FontWeight.SemiBold, FontWeight.Bold).map { w ->
                Font(f, w, variationSettings = FontVariation.Settings(FontVariation.weight(w.weight)))
            })
        }.getOrNull()
    }
}

private fun typography(): Typography {
    val t = Typography()
    fun TextStyle.sans() = copy(fontFamily = Sans)
    return Typography(
        displayLarge = t.displayLarge.sans(), displayMedium = t.displayMedium.sans(), displaySmall = t.displaySmall.sans(),
        headlineLarge = t.headlineLarge.sans(), headlineMedium = t.headlineMedium.sans(), headlineSmall = t.headlineSmall.sans(),
        titleLarge = t.titleLarge.sans(), titleMedium = t.titleMedium.sans(), titleSmall = t.titleSmall.sans(),
        bodyLarge = t.bodyLarge.sans(), bodyMedium = t.bodyMedium.sans(), bodySmall = t.bodySmall.sans(),
        labelLarge = t.labelLarge.sans(), labelMedium = t.labelMedium.sans(), labelSmall = t.labelSmall.sans(),
    )
}

val PlatformColors = mapOf(
    "B站" to Color(0xFFFB7299), "B站番剧" to Color(0xFFFB7299), "抖音" to Color(0xFF4B4B52), "快手" to Color(0xFFFF5000),
    "YouTube" to Color(0xFFFF0033), "X" to Color(0xFF6B7280), "TikTok" to Color(0xFFFE2C55), "微博" to Color(0xFFE6162D),
    "小红书" to Color(0xFFFF2442), "Instagram" to Color(0xFFC13584), "Vimeo" to Color(0xFF1AB7EA),
    "百度网盘" to Color(0xFF06A7FF), "夸克网盘" to Color(0xFF4F6BF6), "123云盘" to Color(0xFF5A7CFA), "Mega" to Color(0xFFD9272E),
    "Telegram" to Color(0xFF2AABEE), "BT 种子" to Color(0xFF3FA34D), "PikPak" to Color(0xFF478DFF),
    "视频号" to Color(0xFFFA9D3B),
)

@Composable
fun isDarkMode(mode: String) = when (mode) {
    "dark" -> true
    "light" -> false
    else -> isSystemInDarkTheme()
}

@Composable
fun VdTheme(mode: String, oled: Boolean = false, fontScale: Float = 1f, content: @Composable () -> Unit) {
    val p = if (isDarkMode(mode)) (if (oled) OledPalette else DarkPalette) else LightPalette
    val base = if (p.dark) darkColorScheme() else lightColorScheme()
    val scheme = base.copy(
        primary = p.accent, onPrimary = p.onAccent, primaryContainer = p.tintAccent, onPrimaryContainer = p.accent,
        secondary = p.text2, onSecondary = p.bg, secondaryContainer = p.selected, onSecondaryContainer = p.text,
        tertiary = p.info,
        background = p.bg, onBackground = p.text, surface = p.bg, onSurface = p.text, surfaceVariant = p.subtle,
        onSurfaceVariant = p.text3, surfaceTint = Color.Transparent, inverseSurface = p.tooltip, inverseOnSurface = p.onTooltip,
        surfaceContainerLowest = p.surface, surfaceContainerLow = p.surface, surfaceContainer = p.surface,
        surfaceContainerHigh = p.surface, surfaceContainerHighest = p.selected,
        outline = p.borderStrong, outlineVariant = p.border, error = p.err, scrim = p.scrim,
    )
    MaterialTheme(colorScheme = scheme, typography = typography()) {
        ScaledText(fontScale) { CompositionLocalProvider(LocalPalette provides p, content = content) }
    }
}

/** 在系统字号的基础上再放大 / 缩小一点（设置 → 个人与外观 → 整体字号、侧边栏字号）。只影响文字，不影响图标、间距 */
@Composable
fun ScaledText(scale: Float, content: @Composable () -> Unit) {
    // 不论比例是多少都走同一条路：不然 100% ↔ 其他比例时整棵界面重建，正在看的页面会丢
    val d = LocalDensity.current
    CompositionLocalProvider(LocalDensity provides Density(d.density, d.fontScale * scale), content = content)
}
