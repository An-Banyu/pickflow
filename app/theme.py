"""界面主题：向 Claude 应用看齐的暖色调浅色 / 深色主题。

- 颜色全部是「令牌」（P['text']、P['surface'] …），样式表和自绘控件都从这里取色，切换深浅色只要重新 apply()。
- 中文用微软雅黑；英文正文 VDSans、标题 VDSerif（程序自带的开源字体，最接近 Claude 的字体）。
- 带透明度的颜色写成 Qt 的 #AARRGGBB，样式表和 QColor 都认。
"""
import os
import re
import sys
import tempfile

from PySide6.QtCore import QObject, QPointF, Qt, Signal
from PySide6.QtGui import QColor, QFontDatabase, QGuiApplication, QImage, QPainter, QPainterPath, QPalette, QPen


def _a(hex_rgb, alpha):
    """'#rrggbb' + 不透明度(0~1) → Qt 的 '#AARRGGBB'"""
    return f'#{round(alpha * 255):02x}{hex_rgb[1:]}'


# 拾光下载（PickFlow）专属「拾光曜蓝 / Luminous Sapphire」配色体系（浅色 / 深色 / 纯黑 OLED）。
LIGHT = {
    'bg': '#f6f8fc', 'sidebar': '#eef2f9', 'surface': '#ffffff', 'field': '#ffffff', 'menu': '#ffffff', 'panel': '#f9fbff',
    'subtle': '#eef2f8', 'chip': '#f2f5fb',
    'hover': _a('#0f172a', 0.05), 'press': _a('#0f172a', 0.09), 'selected': '#e2ebfa', 'menu_hover': '#edf2fa',
    'border': _a('#0f1c38', 0.09), 'border_strong': _a('#0f1c38', 0.17), 'border_focus': _a('#1d6ff2', 0.52),
    'text': '#0f172a', 'text2': '#334155', 'text3': '#64748b', 'text4': '#94a3b8',
    'brand': '#1d6ff2', 'brand2': '#0ea5e9', 'accent': '#145ee0', 'accent_hover': '#0f4fc4', 'accent_press': '#0b41a6',
    'accent_off': '#a9cbfb', 'on_accent': '#ffffff', 'tint_accent': _a('#1d6ff2', 0.12),
    'primary': '#0f172a', 'primary_hover': '#1e293b', 'on_primary': '#f8fafc', 'primary_off': '#cbd5e1',
    'ok': '#16803c', 'tint_ok': _a('#16a34a', 0.13), 'err': '#dc2626', 'tint_err': _a('#dc2626', 0.11),
    'warn': '#b45309', 'info': '#0284c7', 'tint_info': _a('#0284c7', 0.12),
    'track': '#e2e8f0', 'scroll': _a('#0f172a', 0.18), 'scroll_hover': _a('#0f172a', 0.34),
    'side_scroll': _a('#0f172a', 0.28), 'side_scroll_hover': _a('#0f172a', 0.42), 'side_scroll_press': _a('#0f172a', 0.54),
    'scrim': _a('#0f172a', 0.36), 'shadow': _a('#0f295c', 0.12), 'selection': _a('#1d6ff2', 0.22),
    'tooltip': '#0f172a', 'on_tooltip': '#f8fafc', 'avatar': '#1d6ff2',
}

# 深色（曜石深海蓝黑，比平淡纯灰更有景深和通透感，衬托封面与极光蓝强调色）
DARK = {
    'bg': '#0d1118', 'sidebar': '#121822', 'surface': '#161d29', 'field': '#1a2230', 'menu': '#1e2736', 'panel': '#141b26',
    'subtle': '#1a2230', 'chip': '#18202e',
    'hover': _a('#e2efff', 0.06), 'press': _a('#e2efff', 0.10), 'selected': '#203048', 'menu_hover': '#243248',
    'border': _a('#cbdcf7', 0.10), 'border_strong': _a('#cbdcf7', 0.18), 'border_focus': _a('#38bdf8', 0.55),
    'text': '#f1f5f9', 'text2': '#cbd5e1', 'text3': '#8ea0b8', 'text4': '#5d6e85',
    'brand': '#38bdf8', 'brand2': '#2563eb', 'accent': '#2563eb', 'accent_hover': '#3b82f6', 'accent_press': '#1d4ed8',
    'accent_off': '#1e3554', 'on_accent': '#ffffff', 'tint_accent': _a('#38bdf8', 0.16),
    'primary': '#f1f5f9', 'primary_hover': '#e2e8f0', 'on_primary': '#0f172a', 'primary_off': '#334155',
    'ok': '#4ade80', 'tint_ok': _a('#22c55e', 0.20), 'err': '#f87171', 'tint_err': _a('#ef4444', 0.20),
    'warn': '#fbbf24', 'info': '#38bdf8', 'tint_info': _a('#38bdf8', 0.18),
    'track': '#222d3f', 'scroll': _a('#cbdcf7', 0.18), 'scroll_hover': _a('#cbdcf7', 0.34),
    'side_scroll': _a('#cbdcf7', 0.28), 'side_scroll_hover': _a('#cbdcf7', 0.42), 'side_scroll_press': _a('#cbdcf7', 0.54),
    'scrim': _a('#000000', 0.62), 'shadow': _a('#000000', 0.52), 'selection': _a('#38bdf8', 0.30),
    'tooltip': '#f1f5f9', 'on_tooltip': '#0f172a', 'avatar': '#2563eb',
}

# 纯黑（OLED）：背景纯黑，卡片带微冷深海灰层次，防晕光、防拖影
OLED = {
    'bg': '#000000', 'sidebar': '#000000', 'surface': '#0f141e', 'field': '#131a26', 'menu': '#17202e', 'panel': '#0e131c',
    'subtle': '#121824', 'chip': '#101622',
    'hover': _a('#e2efff', 0.06), 'press': _a('#e2efff', 0.10), 'selected': '#1a273b', 'menu_hover': '#1f2d42',
    'border': _a('#cbdcf7', 0.12), 'border_strong': _a('#cbdcf7', 0.20), 'border_focus': _a('#38bdf8', 0.55),
    'text': '#e2e8f0', 'text2': '#b6c2d2', 'text3': '#8393a8', 'text4': '#58667a',
    'brand': '#38bdf8', 'brand2': '#3b82f6', 'accent': '#2563eb', 'accent_hover': '#3b82f6', 'accent_press': '#1d4ed8',
    'accent_off': '#1b2f4d', 'on_accent': '#f8fafc', 'tint_accent': _a('#38bdf8', 0.15),
    'primary': '#dbe4f0', 'primary_hover': '#edf2f7', 'on_primary': '#0b1018', 'primary_off': '#2a3545',
    'ok': '#6ee7b7', 'tint_ok': _a('#10b981', 0.18), 'err': '#f87171', 'tint_err': _a('#ef4444', 0.18),
    'warn': '#fcd34d', 'info': '#7dd3fc', 'tint_info': _a('#38bdf8', 0.16),
    'track': '#1c2536', 'scroll': _a('#cbdcf7', 0.16), 'scroll_hover': _a('#cbdcf7', 0.28),
    'side_scroll': _a('#cbdcf7', 0.28), 'side_scroll_hover': _a('#cbdcf7', 0.42), 'side_scroll_press': _a('#cbdcf7', 0.54),
    'scrim': _a('#000000', 0.74), 'shadow': _a('#000000', 0.65), 'selection': _a('#38bdf8', 0.28),
    'tooltip': '#e2e8f0', 'on_tooltip': '#0b1018', 'avatar': '#2563eb',
}

P = dict(LIGHT)          # 当前主题的颜色
MODES = {'system': '跟随系统', 'light': '浅色', 'dark': '深色'}

PLATFORM_COLORS = {
    'B站': '#fb7299', 'B站番剧': '#fb7299', '抖音': '#4b4b52', '快手': '#ff5000', 'YouTube': '#ff0033',
    'X': '#6b7280', 'TikTok': '#fe2c55', '微博': '#e6162d', '小红书': '#ff2442', 'Instagram': '#c13584',
    'Vimeo': '#1ab7ea', 'Facebook': '#1877f2', 'Twitch': '#9146ff', '西瓜视频': '#ff3b30',
    '百度网盘': '#06a7ff', '夸克网盘': '#4f6bf6', '123云盘': '#5a7cfa', 'Mega': '#d9272e', 'Telegram': '#2aabee',
    'BT 种子': '#3fa34d', 'PikPak': '#478dff', '视频号': '#fa9d3b',
}

# 任务状态 → 颜色令牌
STATUS_ROLE = {'running': 'brand', 'merging': 'info', 'done': 'ok', 'exists': 'ok', 'failed': 'err',
               'paused': 'text3', 'canceled': 'text4', 'queued': 'text3'}

# 字体和 Claude 应用一样：中文一律用系统黑体（微软雅黑），英文正文用 VDSans、标题用 VDSerif（最接近 Claude 的开源字体）。
# Claude 的「周一快乐，Moyer」就是中文黑体 + 英文衬线。
SERIF = 'VDSerif'
LATIN = 'VDSans'
SANS = 'Microsoft YaHei UI'

# 字体设置（设置 → 字体）：整体字号、侧边栏字号（在整体的基础上再调）、自选字体。启动时由 set_font_prefs 设好，改了要重启。
FONT = {'scale': 1.0, 'side': 1.0, 'latin': '', 'cjk': '', 'serif': ''}
# 这些样式规则属于侧边栏，字号用侧边栏的比例
_SIDE_SELECTORS = ('brandName', '#sidebar', 'sideHint', 'accountName', 'accountSub')


def set_font_prefs(scale=100, side=100, latin='', cjk='', serif=''):
    """scale / side 是百分比（80～160）；latin / cjk / serif 是字体名，空 = 用默认（VDSans / 微软雅黑 / VDSerif）。"""
    FONT['scale'] = min(1.6, max(0.8, (scale or 100) / 100))
    FONT['side'] = min(1.6, max(0.8, (side or 100) / 100))
    FONT.update(latin=latin or '', cjk=cjk or '', serif=serif or '')


def font_factor(area='main'):
    return FONT['scale'] * (FONT['side'] if area == 'side' else 1.0)


def fs(px, area='main'):
    """按字体设置缩放后的像素字号"""
    return max(8, round(px * font_factor(area)))


def _scale_qss(qss):
    """样式表里的 font-size: Npx 按字号设置缩放；侧边栏的规则用侧边栏的比例"""
    if FONT['scale'] == 1.0 and FONT['side'] == 1.0:
        return qss

    def rule(m):
        area = 'side' if any(k in m.group(1) for k in _SIDE_SELECTORS) else 'main'
        body = re.sub(r'font-size:\s*(\d+)px', lambda f: f'font-size: {fs(int(f.group(1)), area)}px', m.group(2))
        return m.group(1) + '{' + body + '}'
    return re.sub(r'([^{}]+)\{([^{}]*)\}', rule, qss)


class _Signals(QObject):
    changed = Signal()


signals = _Signals()
_state = {'mode': 'system', 'dark': False, 'oled': False, 'fonts': False}


def c(role, alpha=None):
    """取当前主题颜色（QColor）。alpha 可覆盖不透明度（0~1）。"""
    col = QColor(P.get(role, role))
    if alpha is not None:
        col.setAlphaF(alpha)
    return col


def status_color(status):
    return c(STATUS_ROLE.get(status, 'text3'))


def is_dark():
    return _state['dark']


def mode():
    return _state['mode']


def _system_dark():
    try:
        return QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark
    except Exception:  # noqa: BLE001 - 旧版 Qt 没有这个接口
        return False


def font_dirs():
    base = os.path.dirname(os.path.abspath(__file__))
    return [os.path.join(base, 'fonts'), os.path.join(getattr(sys, '_MEIPASS', base), 'app', 'fonts')]


def load_fonts():
    """注册自带的英文字体（VDSans / VDSerif）；万一没找到，英文退回 Segoe UI / Georgia。"""
    global SERIF, LATIN
    if _state['fonts']:
        return
    _state['fonts'] = True
    fams = set()
    for d in font_dirs():
        if os.path.isdir(d):
            for name in sorted(os.listdir(d)):
                if name.lower().endswith(('.ttf', '.otf')):
                    fid = QFontDatabase.addApplicationFont(os.path.join(d, name))
                    fams.update(QFontDatabase.applicationFontFamilies(fid) if fid >= 0 else [])
            if fams:
                break
    if 'VDSerif' not in fams:
        SERIF = 'Georgia'
    if 'VDSans' not in fams:
        LATIN = 'Segoe UI'
    # 设置里选了电脑上装的字体（比如自己装的 Anthropic Sans）：装了才用，卸掉了就退回默认
    global SANS
    installed = set(QFontDatabase.families())
    if FONT['latin'] in installed:
        LATIN = FONT['latin']
    if FONT['serif'] in installed:
        SERIF = FONT['serif']
    if FONT['cjk'] in installed:
        SANS = FONT['cjk']


def ui_families():
    return [LATIN, SANS]


def is_oled():
    """现在是不是纯黑（OLED）配色"""
    return _state['dark'] and _state['oled']


def apply(app, new_mode=None, oled=None):
    """应用主题（new_mode: system / light / dark；oled：深色时用纯黑）。系统深浅色变化时再调用一次即可。"""
    if new_mode:
        _state['mode'] = new_mode if new_mode in MODES else 'system'
    if oled is not None:
        _state['oled'] = bool(oled)
    m = _state['mode']
    dark = _system_dark() if m == 'system' else m == 'dark'
    _state['dark'] = dark
    colors = (OLED if _state['oled'] else DARK) if dark else LIGHT
    if P == colors and app.styleSheet():
        return      # 颜色没变（浅色时开关「纯黑」、系统是浅色时从「跟随系统」换成「浅色」）：不用把整个界面重画一遍
    P.clear()
    P.update(colors)
    load_fonts()
    app.setPalette(_palette())
    qss = stylesheet()
    if app.styleSheet():
        # 已经有样式表时直接换新的，Qt 会把每个控件按它嵌套的层数重复套好几遍样式（界面上卡片多时切换要 1～2 秒）；
        # 先清空再设置走的是「换整个样式」的路子，每个控件只套一遍（和程序启动时第一次设样式表一样），快 6～7 倍：
        # 12-11 实测 40 张解析卡片 + 打开设置面板，2.1 秒 → 0.35 秒，画出来逐像素一样。两步之间不处理事件，不会闪
        app.setStyleSheet('')
    app.setStyleSheet(qss)
    signals.changed.emit()


def _palette():
    pal = QPalette()
    for group in (QPalette.Active, QPalette.Inactive, QPalette.Disabled):
        pal.setColor(group, QPalette.Window, c('bg'))
        pal.setColor(group, QPalette.Base, c('field'))
        pal.setColor(group, QPalette.AlternateBase, c('subtle'))
        pal.setColor(group, QPalette.Button, c('surface'))
        pal.setColor(group, QPalette.ToolTipBase, c('tooltip'))
        pal.setColor(group, QPalette.ToolTipText, c('on_tooltip'))
        pal.setColor(group, QPalette.Highlight, c('selection'))
        pal.setColor(group, QPalette.HighlightedText, c('text'))
        pal.setColor(group, QPalette.PlaceholderText, c('text4'))
        pal.setColor(group, QPalette.Link, c('accent'))
        dim = group == QPalette.Disabled
        for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
            pal.setColor(group, role, c('text4' if dim else 'text'))
    return pal


# ---------------------------------------------------------------- 样式表用的小图标

def _make_icons():
    d = os.path.join(tempfile.gettempdir(), 'pickflow_theme')
    os.makedirs(d, exist_ok=True)
    tag = 'd' if _state['dark'] else 'l'
    paths = {}

    def save(name, draw, size=14):
        path = os.path.join(d, f'{name}_{tag}.png')
        img = QImage(size * 3, size * 3, QImage.Format_ARGB32)
        img.fill(Qt.transparent)
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing)
        p.scale(3, 3)
        draw(p)
        p.end()
        img.save(path)
        paths[name] = path.replace('\\', '/')

    def stroke(color, pts, width=1.6):
        def draw(p):
            p.setPen(QPen(QColor(color), width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            path = QPainterPath(QPointF(*pts[0]))
            for pt in pts[1:]:
                path.lineTo(*pt)
            p.drawPath(path)
        return draw

    save('chevron', stroke(P['text3'], [(3.5, 5.5), (7, 9), (10.5, 5.5)]))
    save('chevron_off', stroke(P['text4'], [(3.5, 5.5), (7, 9), (10.5, 5.5)]))
    save('chevron_right', stroke(P['text3'], [(5.5, 3.5), (9, 7), (5.5, 10.5)]))
    save('check', stroke(P['on_primary'], [(3.5, 7.2), (6, 9.8), (10.8, 4.4)], 1.8))
    save('check_menu', stroke(P['text'], [(3.5, 7.2), (6, 9.8), (10.8, 4.4)], 1.6))
    save('dash', stroke(P['on_primary'], [(4, 7), (10, 7)], 1.8))
    return paths


def stylesheet():
    return _scale_qss(_stylesheet())


def _stylesheet():
    p = P
    ic = _make_icons()
    # 任务状态文字的颜色：换状态时只改控件的名字（st_ok、st_err…），不用每次刷新进度都重设样式表
    status_rules = ''.join(f'QLabel#st_{r} {{ font-size: 12px; color: {p[r]}; }}\n'
                           for r in ('brand', 'info', 'ok', 'err', 'warn', 'text2', 'text3', 'text4'))
    return f"""
QWidget {{ font-size: 13px; color: {p['text']}; }}
QMainWindow, QDialog {{ background: {p['bg']}; }}
QWidget#central, QWidget#page {{ background: {p['bg']}; }}
QWidget#clear {{ background: transparent; }}
QFrame#sidebar {{ background: {p['sidebar']}; border: none; border-right: 1px solid {p['border']}; }}
QLabel {{ background: transparent; }}

QLabel#greeting {{ font-family: "{SERIF}", "{SANS}"; font-size: 34px; color: {p['text']}; }}
QLabel#pageTitle {{ font-family: "{SERIF}", "{SANS}"; font-size: 26px; color: {p['text']}; }}
QLabel#brandName {{ font-family: "{SERIF}", "{SANS}"; font-size: 17px; color: {p['text']}; }}
QLabel#serifSmall {{ font-family: "{SERIF}", "{SANS}"; font-size: 15px; color: {p['text2']}; }}
QLabel#panelTitle {{ font-size: 18px; font-weight: 600; color: {p['text']}; }}
QLabel#dialogTitle {{ font-size: 17px; font-weight: 600; color: {p['text']}; }}
QLabel#dialogText {{ font-size: 13px; color: {p['text2']}; }}
QLabel#dialogSub {{ font-size: 12px; color: {p['text3']}; }}
QLabel#updGroup {{ font-size: 13px; font-weight: 600; color: {p['text']}; padding: 6px 0 2px 0; }}
QLabel#updItem {{ font-size: 13px; color: {p['text2']}; padding: 3px 0; }}
QPushButton#link {{ background: transparent; border: none; color: {p['text3']}; padding: 6px 4px; }}
QPushButton#link:hover {{ color: {p['text']}; text-decoration: underline; }}
QLabel#sectionTitle {{ font-size: 15px; font-weight: 600; color: {p['text']}; }}
QLabel#headTitle {{ font-size: 14px; font-weight: 600; color: {p['text']}; }}
QLabel#cardTitle {{ font-size: 14px; font-weight: 600; color: {p['text']}; }}
QLabel#cardTitleDim {{ font-size: 13px; color: {p['text3']}; }}
QLabel#rowLabel {{ font-size: 14px; color: {p['text']}; }}
QLabel#rowDesc, QLabel#meta, QLabel#hint {{ font-size: 12px; color: {p['text3']}; }}
QLabel#metaStrong {{ font-size: 12px; color: {p['text2']}; }}
QLabel#metaError {{ font-size: 12px; color: {p['err']}; }}
QLabel#whyHead {{ font-size: 14px; font-weight: 600; color: {p['err']}; }}
QLabel#whyBody {{ font-size: 13px; color: {p['text2']}; }}
QLabel#metaOk {{ font-size: 12px; color: {p['ok']}; }}
QLabel#metaBusy {{ font-size: 12px; color: {p['brand']}; }}
{status_rules}QLabel#sideSection {{ font-size: 12px; color: {p['text3']}; padding-left: 10px; }}
QLabel#tagOk {{ background: {p['tint_ok']}; color: {p['ok']}; border-radius: 6px; padding: 1px 7px; font-size: 12px; }}
QLabel#tagInfo {{ background: {p['tint_info']}; color: {p['info']}; border-radius: 6px; padding: 1px 7px; font-size: 12px; }}
QLabel#tagAccent {{ background: {p['tint_accent']}; color: {p['accent']}; border-radius: 6px; padding: 1px 7px; font-size: 12px; }}
QLabel#kbd {{ background: {p['subtle']}; color: {p['text3']}; border: 1px solid {p['border']}; border-radius: 4px; padding: 0 5px; font-size: 11px; }}
QLabel#link {{ color: {p['accent']}; }}

/* ---------- 按钮 ---------- */
QPushButton {{
    background: {p['surface']}; color: {p['text']}; border: 1px solid {p['border_strong']};
    border-radius: 10px; padding: 6px 14px;
}}
QPushButton:hover {{ background: {p['chip']}; border-color: {p['border_focus']}; }}
QPushButton:pressed {{ background: {p['subtle']}; }}
QPushButton:disabled {{ color: {p['text4']}; border-color: {p['border']}; background: transparent; }}
QPushButton#primary {{ background: {p['primary']}; color: {p['on_primary']}; border: none; font-weight: 600; padding: 7px 16px; }}
QPushButton#primary:hover {{ background: {p['primary_hover']}; }}
QPushButton#primary:disabled {{ background: {p['primary_off']}; color: {p['on_primary']}; }}
QPushButton#primary[compact="true"] {{ padding: 4px 13px; }}
QPushButton#accent {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {p['accent']}, stop:1 {p['brand2']});
    color: {p['on_accent']}; border: none; font-weight: 600; padding: 7px 16px;
}}
QPushButton#accent:hover {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {p['accent_hover']}, stop:1 {p['brand']});
}}
QPushButton#accent:pressed {{ background: {p['accent_press']}; }}
QPushButton#accent:disabled {{ background: {p['accent_off']}; }}
QPushButton#done {{ background: {p['ok']}; color: {p['on_primary'] if is_dark() else '#ffffff'}; border: none; font-weight: 600; padding: 7px 15px; }}
QPushButton#ghost {{ background: transparent; border: none; color: {p['text2']}; padding: 6px 10px; }}
QPushButton#ghost:hover {{ background: {p['hover']}; color: {p['text']}; }}
QPushButton#ghost:pressed {{ background: {p['press']}; }}
QPushButton#ghost:disabled {{ color: {p['text4']}; }}
QPushButton#danger {{ color: {p['err']}; }}
QPushButton#danger:hover {{ background: {p['tint_err']}; border-color: {p['err']}; }}
QPushButton#small {{ padding: 4px 10px; font-size: 12px; }}

/* ---------- 输入 ---------- */
QLineEdit, QSpinBox, QPlainTextEdit#field {{
    background: {p['field']}; color: {p['text']}; border: 1px solid {p['border_strong']}; border-radius: 8px;
    padding: 6px 10px; selection-background-color: {p['selection']}; selection-color: {p['text']};
}}
QLineEdit:hover, QSpinBox:hover {{ border-color: {p['border_focus']}; }}
QLineEdit:focus, QSpinBox:focus, QPlainTextEdit#field:focus {{ border-color: {p['border_focus']}; }}
QLineEdit:disabled, QSpinBox:disabled {{ color: {p['text4']}; border-color: {p['border']}; }}
QLineEdit#search {{ background: {p['field']}; border-radius: 10px; padding: 7px 10px; font-size: 14px; }}
QLineEdit#searchBig {{ background: transparent; border: none; padding: 8px 2px; font-size: 16px; }}
QPlainTextEdit#composer {{
    background: transparent; border: none; padding: 0; font-size: 15px; color: {p['text']};
    selection-background-color: {p['selection']}; selection-color: {p['text']};
}}
QPlainTextEdit#log {{
    background: transparent; border: none; padding: 4px; color: {p['text2']};
    font-family: Consolas, "{SANS}"; font-size: 12px; selection-background-color: {p['selection']};
}}
QSpinBox::up-button, QSpinBox::down-button {{ width: 0; border: none; }}

QComboBox {{
    background: {p['field']}; color: {p['text']}; border: 1px solid {p['border_strong']}; border-radius: 8px;
    padding: 5px 4px 5px 10px; min-height: 20px;
}}
QComboBox:hover {{ border-color: {p['border_focus']}; }}
QComboBox:on {{ border-color: {p['border_focus']}; }}
QComboBox:disabled {{ color: {p['text4']}; border-color: {p['border']}; }}
QComboBox::drop-down {{ border: none; width: 28px; subcontrol-origin: padding; subcontrol-position: center right; }}
QComboBox::down-arrow {{ image: url({ic['chevron']}); width: 14px; height: 14px; }}
QComboBox::down-arrow:disabled {{ image: url({ic['chevron_off']}); }}
QComboBox QAbstractItemView {{
    background: {p['menu']}; color: {p['text']}; border: none; padding: 5px; outline: 0;
    selection-background-color: {p['menu_hover']}; selection-color: {p['text']};
}}
QComboBox QAbstractItemView::item {{ min-height: 30px; padding: 0 10px; border-radius: 6px; color: {p['text']}; }}
QComboBox QAbstractItemView::item:selected, QComboBox QAbstractItemView::item:hover {{ background: {p['menu_hover']}; }}
QComboBox QAbstractItemView::item:disabled {{ color: {p['text4']}; }}

QCheckBox, QRadioButton {{ spacing: 8px; color: {p['text']}; background: transparent; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border-radius: 4px; border: 1px solid {p['border_focus']};
    background: {p['field']}; }}
QCheckBox::indicator:hover {{ border-color: {p['text3']}; }}
QCheckBox::indicator:checked {{ border: none; background: {p['primary']}; image: url({ic['check']}); }}
QCheckBox::indicator:disabled {{ border-color: {p['border']}; }}

/* ---------- 列表（选集） ---------- */
QListWidget {{ background: {p['surface']}; border: 1px solid {p['border']}; border-radius: 10px; padding: 4px;
    outline: 0; }}
QListWidget::item {{ padding: 6px 8px; border-radius: 6px; color: {p['text']}; }}
QListWidget::item:hover {{ background: {p['hover']}; }}
QListWidget::item:selected {{ background: {p['selected']}; color: {p['text']}; }}
QListWidget::item:disabled {{ color: {p['text4']}; }}
QListView::indicator {{ width: 16px; height: 16px; border-radius: 4px; border: 1px solid {p['border_focus']};
    background: {p['field']}; }}
QListView::indicator:checked {{ border: none; background: {p['primary']}; image: url({ic['check']}); }}

/* ---------- 网盘分享的文件树 ---------- */
QTreeWidget#panTree {{ background: {p['surface']}; border: 1px solid {p['border']}; border-radius: 10px; padding: 4px;
    outline: 0; }}
QTreeWidget#panTree::item {{ height: 30px; color: {p['text']}; border: none; }}
QTreeWidget#panTree::item:hover {{ background: {p['hover']}; }}
/* Telegram 频道里的文件列表（带缩略图，行高一些） */
QTreeWidget#tgList {{ background: {p['surface']}; border: 1px solid {p['border']}; border-radius: 10px; padding: 4px;
    outline: 0; }}
QTreeWidget#tgList::item {{ height: 46px; color: {p['text']}; border: none; }}
QTreeWidget#tgList::item:hover {{ background: {p['hover']}; }}
QTreeWidget#tgList::item:selected {{ background: {p['selected']}; color: {p['text']}; }}
QTreeView::indicator {{ width: 16px; height: 16px; border-radius: 4px; border: 1px solid {p['border_focus']};
    background: {p['field']}; }}
QTreeView::indicator:checked {{ border: none; background: {p['primary']}; image: url({ic['check']}); }}
QTreeView::indicator:indeterminate {{ border: none; background: {p['primary']}; image: url({ic['dash']}); }}
QTreeView::branch {{ background: transparent; }}
QTreeView::branch:has-children:closed {{ image: url({ic['chevron_right']}); }}
QTreeView::branch:has-children:open {{ image: url({ic['chevron']}); }}

QScrollArea {{ background: transparent; border: none; }}
/* 滚动条不在这里写：日志、列表、下拉框的原生滚动条由 ui.FluentStyle 画成 Claude 款（写了 QScrollBar 规则就会被样式表接管） */

QProgressBar {{ background: {p['track']}; border: none; border-radius: 3px; max-height: 6px; min-height: 6px;
    text-align: center; color: transparent; }}
QProgressBar::chunk {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {p['brand']}, stop:1 {p['brand2']}); border-radius: 3px; }}

QTabWidget::pane {{ border: none; background: transparent; }}
QTabBar::tab {{ background: transparent; color: {p['text3']}; padding: 7px 14px; border: none;
    border-bottom: 2px solid transparent; }}
QTabBar::tab:selected {{ color: {p['text']}; border-bottom: 2px solid {p['brand']}; }}
QGroupBox {{ background: {p['surface']}; border: 1px solid {p['border']}; border-radius: 12px;
    margin-top: 16px; padding: 14px 10px 10px 10px; font-weight: 600; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 12px; top: 2px; padding: 0 4px; }}

/* ---------- 弹出层 ---------- */
QMenu {{ background: {p['menu']}; border: 1px solid {p['border']}; padding: 6px; }}
QMenu::item {{ padding: 7px 30px 7px 12px; border-radius: 6px; color: {p['text']}; background: transparent; }}
QMenu::item:selected {{ background: {p['menu_hover']}; }}
QMenu::item:disabled {{ color: {p['text3']}; }}
QMenu::separator {{ height: 1px; background: {p['border']}; margin: 5px 8px; }}
QMenu::icon {{ padding-left: 10px; }}
QMenu::indicator {{ width: 14px; height: 14px; padding-left: 8px; }}
QMenu::indicator:checked {{ image: url({ic['check_menu']}); }}
QMenu::right-arrow {{ image: url({ic['chevron_right']}); width: 12px; height: 12px; padding-right: 8px; }}
QToolTip {{ background: {p['tooltip']}; color: {p['on_tooltip']}; border: none; padding: 5px 9px; font-size: 12px; }}
"""
