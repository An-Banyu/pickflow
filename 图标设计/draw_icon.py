"""「拾光折纸」图标（PickFlow / 拾光下载）：清爽现代风 · 深海蓝渐变 + 极简折纸下载标。

运行（项目根目录）：.venv\\Scripts\\python.exe 图标设计\\draw_icon.py
输出：
- app/icon.ico（16, 20, 24, 32, 40, 48, 64, 96, 128, 256）
- android/app/src/main/res/mipmap-{mdpi,hdpi,xhdpi,xxhdpi,xxxhdpi}/ic_launcher*.png
- android/app/src/main/res/drawable/ic_stat_download.xml（24dp 通知栏剪影）
- 图标设计/图标_1024.png、图标设计/图标预览.png
"""
import math
import os
import struct
import sys

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QPointF, QRectF, Qt
from PySide6.QtGui import (QColor, QFont, QFontDatabase, QGuiApplication, QImage, QLinearGradient, QPainter,
                           QPainterPath, QPen, QRadialGradient)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HERE = os.path.dirname(os.path.abspath(__file__))
RES = os.path.join(ROOT, 'android', 'app', 'src', 'main', 'res')

# 深海蓝渐变主色调（清爽现代风）
OCEAN_TOP = QColor('#1D7AFC')
OCEAN_MID = QColor('#0D4EC2')
OCEAN_BOT = QColor('#072863')
OCEAN_GLOW = QColor('#4CC9F0')

# 极简折纸受光面 / 折影面
PAPER_LIGHT = QColor('#FFFFFF')
PAPER_MID = QColor('#E0F2FE')
PAPER_SHADE = QColor('#B4E0FF')
TRAY_LIGHT = QColor('#FFFFFF')
TRAY_SHADE = QColor('#C7E8FF')

app = QGuiApplication([])


# ---------------------------------------------------------------- 几何

def squircle(rect, n=5.2, steps=900):
    cx, cy, a, b = rect.center().x(), rect.center().y(), rect.width() / 2, rect.height() / 2
    p = QPainterPath()
    for i in range(steps):
        t = 2 * math.pi * i / steps
        c, s = math.cos(t), math.sin(t)
        pt = QPointF(cx + a * math.copysign(abs(c) ** (2 / n), c), cy + b * math.copysign(abs(s) ** (2 / n), s))
        p.moveTo(pt) if i == 0 else p.lineTo(pt)
    p.closeSubpath()
    return p


def rounded_poly(pts, radii):
    """圆角多边形（圆角用三次贝塞尔逼近圆弧）。"""
    p = QPainterPath()
    n = len(pts)
    for i in range(n):
        prev, cur, nxt, r = pts[i - 1], pts[i], pts[(i + 1) % n], radii[i]
        v1 = (prev[0] - cur[0], prev[1] - cur[1])
        l1 = math.hypot(*v1)
        v1 = (v1[0] / l1, v1[1] / l1)
        v2 = (nxt[0] - cur[0], nxt[1] - cur[1])
        l2 = math.hypot(*v2)
        v2 = (v2[0] / l2, v2[1] / l2)
        ang = math.acos(max(-1.0, min(1.0, v1[0] * v2[0] + v1[1] * v2[1])))
        if r <= 0 or ang >= math.pi - 1e-4:
            p.moveTo(*cur) if i == 0 else p.lineTo(*cur)
            continue
        d = min(r / math.tan(ang / 2), l1 * 0.45, l2 * 0.45)
        r_eff = d * math.tan(ang / 2)
        a = (cur[0] + v1[0] * d, cur[1] + v1[1] * d)
        b = (cur[0] + v2[0] * d, cur[1] + v2[1] * d)
        k = 4 / 3 * math.tan((math.pi - ang) / 4) * r_eff
        p.moveTo(*a) if i == 0 else p.lineTo(*a)
        p.cubicTo(a[0] - v1[0] * k, a[1] - v1[1] * k, b[0] - v2[0] * k, b[1] - v2[1] * k, *b)
    p.closeSubpath()
    return p


class OrigamiGlyph:
    """极简折纸下载标：中央折纸竖羽 + 下向折纸 V 翼 + 底部停靠托条。"""

    def __init__(self, small=False):
        self.small = small
        self.scale = 1.12 if small else 1.0

    def _xform(self, T, ox, oy):
        if self.scale != 1.0:
            ox = ox - (self.scale - 1.0) * T / 2
            oy = oy - (self.scale - 1.0) * T / 2
            T = T * self.scale
        return T, ox, oy

    def facets(self, T, ox=0.0, oy=0.0):
        """返回分面路径列表（用于彩色图标的明暗折纸质感）：[(QPainterPath, QColor), ...]"""
        T, ox, oy = self._xform(T, ox, oy)
        cx = ox + 0.50 * T

        def pt(dx, y):
            return (cx + dx * T, oy + y * T)

        r_big = 0.016 * T
        r_mid = 0.012 * T
        r_cr = 0.004 * T

        # 1) 顶部折纸箭杆（V 型折口 + 向下收尖）
        stem_w_top = 0.082 if self.small else 0.088
        stem_w_bot = 0.066 if self.small else 0.070
        stem_top_y = 0.172 if self.small else 0.182
        stem_mid_y = 0.242 if self.small else 0.226
        stem_bot_y = 0.376 if self.small else 0.396
        stem_tip_y = 0.470 if self.small else 0.494

        stem_l = rounded_poly(
            [pt(-stem_w_top, stem_top_y), pt(0.0, stem_mid_y), pt(0.0, stem_tip_y), pt(-stem_w_bot, stem_bot_y)],
            [r_mid, r_cr, r_cr, r_mid],
        )
        stem_r = rounded_poly(
            [pt(0.0, stem_mid_y), pt(stem_w_top, stem_top_y), pt(stem_w_bot, stem_bot_y), pt(0.0, stem_tip_y)],
            [r_cr, r_mid, r_mid, r_cr],
        )

        # 2) 下方折纸 V 翼（左受光纯白、右背光冰蓝）
        wing_out_x = 0.285 if self.small else 0.276
        wing_in_x = 0.205 if self.small else 0.202
        wing_out_y, wing_in_y = 0.368, 0.312
        wing_cradle_y = 0.556 if self.small else 0.548
        wing_tip_y = 0.692 if self.small else 0.688

        wing_l = rounded_poly(
            [pt(-wing_out_x, wing_out_y), pt(-wing_in_x, wing_in_y), pt(0.0, wing_cradle_y), pt(0.0, wing_tip_y)],
            [r_big, r_mid, r_cr, r_cr],
        )
        wing_r = rounded_poly(
            [pt(0.0, wing_cradle_y), pt(wing_in_x, wing_in_y), pt(wing_out_x, wing_out_y), pt(0.0, wing_tip_y)],
            [r_cr, r_mid, r_big, r_cr],
        )

        # 3) 底部停靠托条（折纸对称双面）
        tray_w = 0.275 if self.small else 0.264
        tray_y0 = 0.748 if self.small else 0.752
        tray_h = 0.078 if self.small else 0.066
        tray_y1 = tray_y0 + tray_h
        tr = tray_h * 0.48 * T

        tray_l = rounded_poly(
            [pt(-tray_w, tray_y0), pt(0.0, tray_y0), pt(0.0, tray_y1), pt(-tray_w, tray_y1)],
            [tr, 0.0, 0.0, tr],
        )
        tray_r = rounded_poly(
            [pt(0.0, tray_y0), pt(tray_w, tray_y0), pt(tray_w, tray_y1), pt(0.0, tray_y1)],
            [0.0, tr, tr, 0.0],
        )

        return [
            (stem_l, PAPER_LIGHT),
            (stem_r, PAPER_MID),
            (wing_l, PAPER_LIGHT),
            (wing_r, PAPER_SHADE),
            (tray_l, TRAY_LIGHT),
            (tray_r, TRAY_SHADE),
        ]

    def silhouette(self, T, ox=0.0, oy=0.0):
        """单色整体剪影（安卓通知栏 / 单色主题图标 / 评论存档页）：保持清晰折纸镂空层次。"""
        T, ox, oy = self._xform(T, ox, oy)
        cx = ox + 0.50 * T

        def pt(dx, y):
            return (cx + dx * T, oy + y * T)

        r_big = 0.018 * T
        r_mid = 0.014 * T

        stem_w_top = 0.098 if self.small else 0.088
        stem_w_bot = 0.080 if self.small else 0.070
        stem = rounded_poly(
            [pt(-stem_w_top, 0.182), pt(0.0, 0.226), pt(stem_w_top, 0.182),
             pt(stem_w_bot, 0.396), pt(0.0, 0.494), pt(-stem_w_bot, 0.396)],
            [r_mid, 0.008 * T, r_mid, r_mid, 0.010 * T, r_mid],
        )

        wing_out_x = 0.285 if self.small else 0.276
        wing_in_x = 0.205 if self.small else 0.202
        wing_cradle_y = 0.556 if self.small else 0.548
        wing_tip_y = 0.692 if self.small else 0.688
        wings = rounded_poly(
            [pt(-wing_out_x, 0.368), pt(-wing_in_x, 0.312), pt(0.0, wing_cradle_y),
             pt(wing_in_x, 0.312), pt(wing_out_x, 0.368), pt(0.0, wing_tip_y)],
            [r_big, r_mid, 0.010 * T, r_mid, r_big, r_big],
        )

        tray_w = 0.275 if self.small else 0.264
        tray_y0 = 0.748 if self.small else 0.752
        tray_h = 0.078 if self.small else 0.066
        tray = QPainterPath()
        tray.addRoundedRect(
            QRectF(cx - tray_w * T, oy + tray_y0 * T, 2 * tray_w * T, tray_h * T),
            tray_h * T / 2,
            tray_h * T / 2,
        )
        return [stem, wings, tray]


# ---------------------------------------------------------------- 绘制

def new_image(w, h=None):
    img = QImage(w, h or w, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    return img


def painter(img):
    p = QPainter(img)
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
    return p


def paint_background(p, tile, area):
    T = tile.width()
    p.save()
    p.setClipPath(area)
    g = QLinearGradient(
        QPointF(tile.left() + 0.08 * T, tile.top() + 0.06 * T),
        QPointF(tile.left() + 0.92 * T, tile.top() + 0.94 * T),
    )
    g.setColorAt(0.0, OCEAN_TOP)
    g.setColorAt(0.48, OCEAN_MID)
    g.setColorAt(1.0, OCEAN_BOT)
    p.fillPath(area, g)

    glow = QRadialGradient(QPointF(tile.left() + 0.24 * T, tile.top() + 0.16 * T), 0.78 * T)
    glow.setColorAt(0.0, QColor(OCEAN_GLOW.red(), OCEAN_GLOW.green(), OCEAN_GLOW.blue(), 86))
    glow.setColorAt(0.6, QColor(OCEAN_GLOW.red(), OCEAN_GLOW.green(), OCEAN_GLOW.blue(), 22))
    glow.setColorAt(1.0, QColor(OCEAN_GLOW.red(), OCEAN_GLOW.green(), OCEAN_GLOW.blue(), 0))
    p.fillPath(area, glow)
    p.restore()


def paint_shadow(p, paths, T):
    S = p.device().width()
    k = 6
    small = new_image(max(1, S // k))
    q = painter(small)
    q.scale(1 / k, 1 / k)
    q.translate(0, 0.018 * T)
    q.setPen(Qt.NoPen)
    q.setBrush(QColor(3, 18, 52, 85))
    for path in paths:
        q.drawPath(path)
    q.end()
    blur = small.scaled(S, S, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    blur = blur.scaled(max(1, S // 2), max(1, S // 2), Qt.IgnoreAspectRatio, Qt.SmoothTransformation) \
               .scaled(S, S, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    p.drawImage(0, 0, blur)


def paint_glyph(p, tile, small, flat_color=None):
    T = tile.width()
    g = OrigamiGlyph(small)
    p.setPen(Qt.NoPen)
    if flat_color is not None:
        p.setBrush(flat_color)
        for path in g.silhouette(T, tile.left(), tile.top()):
            p.drawPath(path)
        return
    for path, col in g.facets(T, tile.left(), tile.top()):
        p.setBrush(col)
        p.drawPath(path)


def render_tile(size, inset_ratio=0.035):
    img = new_image(size)
    p = painter(img)
    small = size <= 32
    inset = 0 if size <= 24 else round(size * inset_ratio)
    tile = QRectF(inset, inset, size - 2 * inset, size - 2 * inset)
    shape = squircle(tile)
    paint_background(p, tile, shape)
    T = tile.width()
    if not small:
        p.save()
        p.setClipPath(shape)
        paint_shadow(p, OrigamiGlyph(False).silhouette(T, tile.left(), tile.top()), T)
        p.restore()
        # 细微玻璃边缘反光，提升浅色/深色桌面辨识度
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(255, 255, 255, 42), max(1.0, 0.008 * T)))
        p.drawPath(shape)
    paint_glyph(p, tile, small, flat_color=QColor('white') if size <= 16 else None)
    p.end()
    return img


ADAPT_VISIBLE = 72 / 108


def render_adaptive(size, layer):
    img = new_image(size)
    p = painter(img)
    T = size * ADAPT_VISIBLE
    o = (size - T) / 2
    tile = QRectF(o, o, T, T)
    if layer == 'background':
        full = QPainterPath()
        full.addRect(QRectF(0, 0, size, size))
        paint_background(p, tile, full)
    elif layer == 'foreground':
        paint_shadow(p, OrigamiGlyph(False).silhouette(T, o, o), T)
        paint_glyph(p, tile, False)
    else:
        # 单色自适应图标：左右折面用透明度区分（100% vs 70%），Android 13+ 主题着色后仍保留折纸立体折痕
        p.setPen(Qt.NoPen)
        for idx, (path, _) in enumerate(OrigamiGlyph(False).facets(T, o, o)):
            p.setBrush(QColor(255, 255, 255, 255 if idx % 2 == 0 else 178))
            p.drawPath(path)
    p.end()
    return img


# ---------------------------------------------------------------- 输出

def png_bytes(img):
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.WriteOnly)
    img.save(buf, 'PNG')
    return bytes(ba)


def write_ico(path, sizes):
    blobs = [(s, png_bytes(render_tile(s))) for s in sizes]
    head = struct.pack('<HHH', 0, 1, len(blobs))
    offset = 6 + 16 * len(blobs)
    entries, data = b'', b''
    for s, b in blobs:
        entries += struct.pack('<BBBBHHII', s % 256, s % 256, 0, 0, 1, 32, len(b), offset + len(data))
        data += b
    with open(path, 'wb') as f:
        f.write(head + entries + data)


def vector_drawable(path):
    """通知栏小图标：24dp 白色极简折纸下载剪影。"""
    paths = OrigamiGlyph(True).silhouette(24.0)
    data_list = []
    for shape in paths:
        for poly in shape.toSubpathPolygons():
            pts = [poly.at(i) for i in range(poly.size())]
            if len(pts) >= 3:
                data_list.append('M' + 'L'.join(f'{q.x():.2f},{q.y():.2f}' for q in pts) + 'Z')
    xml = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<!-- 由 图标设计/draw_icon.py 生成：拾光下载极简折纸下载剪影 -->\n'
        '<vector xmlns:android="http://schemas.android.com/apk/res/android"\n'
        '    android:width="24dp" android:height="24dp"\n'
        '    android:viewportWidth="24" android:viewportHeight="24">\n'
        f'    <path android:fillColor="#FFFFFFFF" android:pathData="{"".join(data_list)}" />\n'
        '</vector>\n'
    )
    with open(path, 'w', encoding='utf-8') as f:
        f.write(xml)


_fonts = {}


def font(px, cjk=False):
    if 'cjk' not in _fonts:
        ids = QFontDatabase.addApplicationFont(r'C:\Windows\Fonts\msyh.ttc')
        _fonts['cjk'] = (QFontDatabase.applicationFontFamilies(ids) or ['Microsoft YaHei'])[0]
    f = QFont()
    f.setFamilies(['Segoe UI', _fonts['cjk']] if not cjk else [_fonts['cjk']])
    f.setPixelSize(px)
    return f


def preview(path):
    W, H = 1800, 1100
    img = new_image(W, H)
    p = painter(img)
    p.fillRect(0, 0, W, H, QColor('#F4F8FD'))
    p.fillRect(0, 760, W, 340, QColor('#0B1628'))
    ink, soft = QColor('#0D2342'), QColor('#5B708F')
    p.drawImage(110, 120, render_tile(512))
    p.setFont(font(30))
    p.setPen(ink)
    p.drawText(QPointF(110, 82), 'PICKFLOW · 拾光下载')
    p.setFont(font(15, True))
    p.setPen(soft)
    p.drawText(QPointF(470, 82), '— 清爽现代风 · 深海蓝渐变 + 极简折纸下载标')
    x = 760
    for s in (256, 128, 64, 48, 32, 24, 16):
        p.drawImage(x, 120 + (256 - s), render_tile(s))
        p.setFont(font(14))
        p.setPen(soft)
        p.drawText(QRectF(x - 20, 392, s + 40, 24), Qt.AlignHCenter, f'{s}')
        x += s + (44 if s > 32 else 30)
    p.setPen(QPen(QColor('#D6E4F5'), 1))
    p.drawLine(760, 430, 1700, 430)
    p.setFont(font(13, True))
    p.setPen(soft)
    p.drawText(QPointF(760, 462), 'WINDOWS · ICO 16–256 PX · 每个尺寸独立矢量渲染，≤32 PX 自动加粗留白')

    x = 110
    bg, fg = render_adaptive(432, 'background'), render_adaptive(432, 'foreground')
    vis = QRectF(432 * (1 - ADAPT_VISIBLE) / 2, 432 * (1 - ADAPT_VISIBLE) / 2, 432 * ADAPT_VISIBLE, 432 * ADAPT_VISIBLE)
    for name, mask in (('圆形', 'circle'), ('圆角方', 'squircle'), ('水滴', 'tear'), ('方形', 'square')):
        layer = new_image(432)
        q = painter(layer)
        clip = QPainterPath()
        if mask == 'circle':
            clip.addEllipse(vis)
        elif mask == 'squircle':
            clip = squircle(vis)
        elif mask == 'tear':
            r = vis.width() / 2
            clip.addRoundedRect(vis, r, r)
            corner = QPainterPath()
            corner.addRect(QRectF(vis.center().x(), vis.center().y(), r, r))
            clip = clip.united(corner)
        else:
            clip.addRoundedRect(vis, vis.width() * 0.14, vis.width() * 0.14)
        q.setClipPath(clip)
        q.drawImage(0, 0, bg)
        q.drawImage(0, 0, fg)
        q.end()
        p.drawImage(x, 820, layer.copy(vis.toRect()).scaled(192, 192, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        p.setFont(font(13, True))
        p.setPen(QColor('#9AB6DB'))
        p.drawText(QRectF(x, 1030, 192, 24), Qt.AlignHCenter, name)
        x += 250

    mono = render_adaptive(432, 'monochrome')
    tint = new_image(432)
    q = painter(tint)
    q.setBrush(QColor('#DCEBFF'))
    q.setPen(Qt.NoPen)
    q.drawEllipse(vis)
    colored = new_image(432)
    cq = painter(colored)
    cq.drawImage(0, 0, mono)
    cq.setCompositionMode(QPainter.CompositionMode_SourceIn)
    cq.fillRect(0, 0, 432, 432, QColor('#0D4EC2'))
    cq.end()
    q.drawImage(0, 0, colored)
    q.end()
    p.drawImage(x, 820, tint.copy(vis.toRect()).scaled(192, 192, Qt.KeepAspectRatio, Qt.SmoothTransformation))
    p.drawText(QRectF(x, 1030, 192, 24), Qt.AlignHCenter, '主题色')

    note = new_image(72)
    nq = painter(note)
    nq.setPen(Qt.NoPen)
    nq.setBrush(QColor('white'))
    for sp in OrigamiGlyph(True).silhouette(72.0):
        nq.drawPath(sp)
    nq.end()
    p.drawImage(x + 260, 880, note)
    p.drawText(QRectF(x + 230, 1030, 132, 24), Qt.AlignHCenter, '通知栏')
    p.end()
    img.save(path)


def main():
    only_preview = '--preview' in sys.argv
    render_tile(1024).save(os.path.join(HERE, '图标_1024.png'))
    preview(os.path.join(HERE, '图标预览.png'))
    if only_preview:
        print('preview only')
        return
    write_ico(os.path.join(ROOT, 'app', 'icon.ico'), [16, 20, 24, 32, 40, 48, 64, 96, 128, 256])
    for d, k in {'mdpi': 1, 'hdpi': 1.5, 'xhdpi': 2, 'xxhdpi': 3, 'xxxhdpi': 4}.items():
        folder = os.path.join(RES, f'mipmap-{d}')
        os.makedirs(folder, exist_ok=True)
        render_tile(round(48 * k), 0.04).save(os.path.join(folder, 'ic_launcher.png'))
        for layer in ('background', 'foreground', 'monochrome'):
            render_adaptive(round(108 * k), layer).save(os.path.join(folder, f'ic_launcher_{layer}.png'))
    vector_drawable(os.path.join(RES, 'drawable', 'ic_stat_download.xml'))
    print('ok')


if __name__ == '__main__':
    main()
