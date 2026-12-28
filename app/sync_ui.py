"""拾光账号与端到端加密云同步界面（电脑版）。"""
import datetime
import logging
import threading

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import QApplication, QButtonGroup, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget

from . import bilibili, cloud_sync, collection, pan, theme, ui
from .ui import Card, Chip, HLine

log = logging.getLogger(__name__)

_SYNC_PREF_KEYS = (
    'codec_preference', 'show_hdr', 'save_subs', 'sub_langs', 'save_danmaku',
    'danmaku_fps', 'danmaku_area', 'max_collection_entries', 'theme', 'dark_oled',
)


def _fmt_ts(ts):
    if not ts:
        return '尚未同步'
    try:
        return datetime.datetime.fromtimestamp(int(ts)).strftime('%Y-%m-%d %H:%M:%S')
    except Exception:
        return '已同步'


def _summary_text(summary):
    if not isinstance(summary, dict):
        return '暂无已同步项目'
    parts = []
    if summary.get('bilibili'):
        parts.append('B站')
    sites = summary.get('sites') or []
    if sites:
        parts.append('网站：' + '、'.join(sites[:8]) + (f' 等 {len(sites)} 个' if len(sites) > 8 else ''))
    pans = [pan.PROVIDERS.get(p, p) for p in (summary.get('pan') or [])]
    if pans:
        parts.append('网盘：' + '、'.join(pans))
    if summary.get('tg_api'):
        parts.append('Telegram API 密钥')
    return ' · '.join(parts) if parts else '云端暂无登录态（可点「立即同步」上传本机登录）'


class _SyncSignals(QObject):
    done = Signal(dict, str, bool)      # (result_or_empty, error_msg, silent)
    auth_done = Signal(dict, str, str)  # (status, error_msg, action)


class SyncMixin:
    def _sync_init(self):
        self._sync_busy = False
        self._sync_sig = _SyncSignals()
        self._sync_sig.done.connect(self._sync_on_done)
        self._sync_sig.auth_done.connect(self._sync_on_auth_done)
        # 启动 6 秒后如已登录拾光账号且开启自动同步，后台静默合并一次
        QTimer.singleShot(6000, self._sync_startup)

    def _sync_startup(self):
        if not self.settings.sync_auto:
            return
        st = cloud_sync.status()
        if st.get('logged_in'):
            self.sync_run(mode='merge', silent=True)

    def _sync_export_pan(self):
        if not self.pan.alive:
            return []
        try:
            res = self.pan.call_sync('exportAccounts', timeout=8)
            return res if isinstance(res, list) else []
        except Exception as e:
            log.warning('导出网盘账号失败: %s', e)
            return []

    def _sync_import_pan(self, accs, overwrite=False):
        if not self.pan.alive or not accs:
            return {'imported': 0}
        try:
            res = self.pan.call_sync('importAccounts', {'accounts': accs, 'overwrite': bool(overwrite)}, timeout=10)
            return res if isinstance(res, dict) else {'imported': 0}
        except Exception as e:
            log.warning('导入网盘账号失败: %s', e)
            return {'imported': 0}

    def _sync_export_tg(self):
        if not self.pan.alive:
            return {}
        try:
            res = self.pan.call_sync('tgExportApi', timeout=8)
            return res if isinstance(res, dict) else {}
        except Exception as e:
            log.warning('导出 Telegram API 配置失败: %s', e)
            return {}

    def _sync_import_tg(self, api_id, api_hash, overwrite=False):
        if not self.pan.alive:
            return {'changed': False}
        try:
            res = self.pan.call_sync('tgImportApi', {'apiId': int(api_id), 'apiHash': str(api_hash),
                                                     'overwrite': bool(overwrite)}, timeout=10)
            return res if isinstance(res, dict) else {'changed': False}
        except Exception as e:
            log.warning('导入 Telegram API 配置失败: %s', e)
            return {'changed': False}

    def _sync_export_prefs(self):
        return {k: getattr(self.settings, k) for k in _SYNC_PREF_KEYS if hasattr(self.settings, k)}

    def _sync_import_prefs(self, prefs, overwrite=False):
        changed = False
        for k in _SYNC_PREF_KEYS:
            if k in prefs and hasattr(self.settings, k):
                if overwrite or getattr(self.settings, k) != prefs[k]:
                    setattr(self.settings, k, prefs[k])
                    changed = True
        if changed:
            collection.set_limits(self.settings.max_collection_entries, self.settings.max_collection_pages)
            self._save_settings()
        return changed

    def sync_register(self, server_url, username, password, invite_code=''):
        if self._sync_busy:
            return
        self._sync_busy = True
        self._refresh_sync_ui()
        proxy = self.settings.proxy

        def work():
            try:
                st = cloud_sync.register(server_url, username, password, invite_code=invite_code, proxy=proxy)
                self._sync_sig.auth_done.emit(st, '', 'register')
            except Exception as e:
                self._sync_sig.auth_done.emit({}, str(e), 'register')

        threading.Thread(target=work, daemon=True, name='sync-register').start()

    def sync_login(self, server_url, username, password):
        if self._sync_busy:
            return
        self._sync_busy = True
        self._refresh_sync_ui()
        proxy = self.settings.proxy

        def work():
            try:
                st = cloud_sync.login(server_url, username, password, proxy=proxy)
                self._sync_sig.auth_done.emit(st, '', 'login')
            except Exception as e:
                self._sync_sig.auth_done.emit({}, str(e), 'login')

        threading.Thread(target=work, daemon=True, name='sync-login').start()

    def sync_logout(self):
        if self._sync_busy:
            return
        self._sync_busy = True
        self._refresh_sync_ui()
        proxy = self.settings.proxy

        def work():
            try:
                st = cloud_sync.logout(proxy=proxy)
                self._sync_sig.auth_done.emit(st, '', 'logout')
            except Exception as e:
                self._sync_sig.auth_done.emit({}, str(e), 'logout')

        threading.Thread(target=work, daemon=True, name='sync-logout').start()

    def sync_run(self, mode='merge', silent=False):
        if self._sync_busy:
            return
        if not cloud_sync.status().get('logged_in'):
            if not silent:
                self.notify('请先在「设置 → 账号与同步」登录拾光账号', 'error')
            return
        self._sync_busy = True
        self._refresh_sync_ui()
        proxy = self.settings.proxy

        def work():
            try:
                res = cloud_sync.sync_now(
                    desktop=True,
                    export_pan=self._sync_export_pan,
                    import_pan=self._sync_import_pan,
                    export_tg=self._sync_export_tg,
                    import_tg=self._sync_import_tg,
                    export_prefs=self._sync_export_prefs,
                    import_prefs=self._sync_import_prefs,
                    mode=mode,
                    proxy=proxy,
                )
                self._sync_sig.done.emit(res, '', silent)
            except Exception as e:
                self._sync_sig.done.emit({}, str(e), silent)

        threading.Thread(target=work, daemon=True, name='sync-run').start()

    def _sync_on_auth_done(self, st, err, action):
        self._sync_busy = False
        if err:
            self._refresh_sync_ui(err)
            self.notify(err, 'error')
            return
        if action in ('register', 'login'):
            self.settings.sync_url = st.get('server_url') or self.settings.sync_url
            self._save_settings()
            self._update_account()
            self._refresh_sync_ui()
            self.notify('拾光账号登录成功，正在同步登录态…', 'ok')
            self.sync_run(mode='merge', silent=False)
        else:
            self._update_account()
            self._refresh_sync_ui()
            self.notify('已退出拾光账号（本机已保存的网站/网盘登录不受影响）')

    def _sync_on_done(self, res, err, silent):
        self._sync_busy = False
        if err:
            self._refresh_sync_ui(err)
            if not silent:
                self.notify(f'云同步失败：{err}', 'error')
            return
        imp = res.get('imported') or {}
        if imp.get('bilibili'):
            self._check_bili()
        if imp.get('prefs'):
            app = QApplication.instance()
            if app is not None:
                theme.apply(app, self.settings.theme, self.settings.dark_oled)
        if self.settings_panel is not None:
            self.settings_panel.refresh_sites()
            self.settings_panel.refresh_pan_accounts()
            self.settings_panel.refresh_account()
        self._update_account()
        self._refresh_sync_ui()
        if not silent:
            got = []
            if imp.get('bilibili'):
                got.append('B站')
            if imp.get('sites'):
                got.append('、'.join(imp['sites']))
            if imp.get('pan'):
                got.append('、'.join(pan.PROVIDERS.get(p, p) for p in imp['pan']))
            if imp.get('tg_api'):
                got.append('Telegram API 密钥')
            if got:
                self.notify(f'云同步完成，已拉取：{"、".join(got)}', 'ok')
            elif res.get('pushed'):
                self.notify(f'云同步完成，已加密上传本机登录态（版本 v{res.get("version", 1)}）', 'ok')
            else:
                self.notify('已是最新状态，无需更新', 'ok')

    def _refresh_sync_ui(self, err=''):
        if self.settings_panel is not None and hasattr(self.settings_panel, 'refresh_sync'):
            self.settings_panel.refresh_sync(err)


# ---------------------------------------------------------------- 设置页 UI 构建
class SyncPageWidget(QWidget):
    """设置面板里的「账号与同步」页面内容。"""

    def __init__(self, panel, win):
        super().__init__()
        self.setObjectName('clear')
        self.panel = panel
        self.win = win
        self._mode = 'login'
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(14)

        # 顶部状态卡片
        self.status_card = Card(radius=14, fill='surface', border='border')
        sc = QVBoxLayout(self.status_card)
        sc.setContentsMargins(18, 16, 18, 16)
        sc.setSpacing(6)
        top = QHBoxLayout()
        top.setSpacing(10)
        self.st_title = QLabel('拾光账号 · 未登录')
        self.st_title.setObjectName('cardTitle')
        top.addWidget(self.st_title)
        self.st_badge = QLabel('端到端加密')
        self.st_badge.setObjectName('tagAccent')
        top.addWidget(self.st_badge)
        top.addStretch(1)
        sc.addLayout(top)
        self.st_desc = QLabel('登录后可在电脑版与手机版之间安全共享 B站、X、YouTube、TikTok、百度/夸克/123/PikPak 网盘登录态及 Telegram API 密钥。')
        self.st_desc.setObjectName('rowDesc')
        self.st_desc.setWordWrap(True)
        sc.addWidget(self.st_desc)
        self.st_items = QLabel('')
        self.st_items.setObjectName('metaStrong')
        self.st_items.setWordWrap(True)
        sc.addWidget(self.st_items)
        self.st_err = QLabel('')
        self.st_err.setObjectName('metaError')
        self.st_err.setWordWrap(True)
        self.st_err.hide()
        sc.addWidget(self.st_err)
        root.addWidget(self.status_card)

        # 未登录表单区
        self.auth_box = Card(radius=14, fill='surface', border='border')
        al = QVBoxLayout(self.auth_box)
        al.setContentsMargins(18, 16, 18, 18)
        al.setSpacing(10)
        seg_row = QHBoxLayout()
        seg_row.setSpacing(8)
        self._mode_group = QButtonGroup(self)
        self._mode_group.setExclusive(True)
        self.tab_login = Chip('登录已有账号', checkable=True, height=34)
        self.tab_register = Chip('注册新账号', checkable=True, height=34)
        self.tab_login.setChecked(True)
        self._mode_group.addButton(self.tab_login)
        self._mode_group.addButton(self.tab_register)
        self.tab_login.clicked.connect(lambda _=False: self._set_mode('login'))
        self.tab_register.clicked.connect(lambda _=False: self._set_mode('register'))
        seg_row.addWidget(self.tab_login)
        seg_row.addWidget(self.tab_register)
        seg_row.addStretch(1)
        al.addLayout(seg_row)

        self.ed_server = QLineEdit(win.settings.sync_url or cloud_sync.DEFAULT_SERVER_URL)
        self.ed_server.setPlaceholderText('https://pickflow-sync.tangshu333.workers.dev')
        self.ed_user = QLineEdit()
        self.ed_user.setPlaceholderText('账号名（3~48 位字母、数字或邮箱）')
        self.ed_pass = QLineEdit()
        self.ed_pass.setEchoMode(QLineEdit.Password)
        self.ed_pass.setPlaceholderText('同步密码（至少 6 位，用于本地加密，永不发给服务器）')
        self.ed_pass2 = QLineEdit()
        self.ed_pass2.setEchoMode(QLineEdit.Password)
        self.ed_pass2.setPlaceholderText('再次输入同步密码')
        self.ed_invite = QLineEdit()
        self.ed_invite.setPlaceholderText('私人邀请码（注册必填，防止陌生人占用云端额度）')

        self._add_field(al, '同步服务器地址', self.ed_server)
        self._add_field(al, '拾光账号', self.ed_user)
        self._add_field(al, '同步密码', self.ed_pass)
        self.w_pass2 = self._add_field(al, '确认密码', self.ed_pass2)
        self.w_invite = self._add_field(al, '邀请码', self.ed_invite)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        self.auth_btn = QPushButton('登录并同步')
        self.auth_btn.setObjectName('accent')
        self.auth_btn.setCursor(Qt.PointingHandCursor)
        self.auth_btn.clicked.connect(lambda _=False: self._submit_auth())
        btn_row.addWidget(self.auth_btn)
        btn_row.addStretch(1)
        al.addLayout(btn_row)
        root.addWidget(self.auth_box)

        # 已登录操作区
        self.actions_box = Card(radius=14, fill='surface', border='border')
        ac = QVBoxLayout(self.actions_box)
        ac.setContentsMargins(18, 16, 18, 16)
        ac.setSpacing(12)
        arow = QHBoxLayout()
        arow.setSpacing(8)
        self.btn_merge = QPushButton('立即同步（智能合并）')
        self.btn_merge.setObjectName('accent')
        self.btn_merge.setCursor(Qt.PointingHandCursor)
        self.btn_merge.clicked.connect(lambda _=False: win.sync_run('merge', False))
        self.btn_push = QPushButton('上传覆盖云端')
        self.btn_push.setCursor(Qt.PointingHandCursor)
        self.btn_push.clicked.connect(lambda _=False: win.sync_run('push', False))
        self.btn_pull = QPushButton('从云端拉取覆盖')
        self.btn_pull.setCursor(Qt.PointingHandCursor)
        self.btn_pull.clicked.connect(lambda _=False: win.sync_run('pull', False))
        self.btn_logout = QPushButton('退出账号')
        self.btn_logout.setObjectName('danger')
        self.btn_logout.setCursor(Qt.PointingHandCursor)
        self.btn_logout.clicked.connect(lambda _=False: win.sync_logout())
        for b in (self.btn_merge, self.btn_push, self.btn_pull):
            arow.addWidget(b)
        arow.addStretch(1)
        arow.addWidget(self.btn_logout)
        ac.addLayout(arow)

        ac.addWidget(HLine())
        trow = QHBoxLayout()
        tcol = QVBoxLayout()
        tcol.setSpacing(2)
        t1 = QLabel('启动时自动同步登录态')
        t1.setObjectName('rowLabel')
        t2 = QLabel('打开拾光下载后自动与云端加密合并，电脑登过的网站手机直接可用')
        t2.setObjectName('rowDesc')
        t2.setWordWrap(True)
        tcol.addWidget(t1)
        tcol.addWidget(t2)
        trow.addLayout(tcol, 1)
        self.auto_toggle = panel._toggle('sync_auto')
        trow.addWidget(self.auto_toggle)
        ac.addLayout(trow)
        root.addWidget(self.actions_box)

        note = QLabel('安全提示：所有 Cookie 与网盘令牌均在离开本机前用你的同步密码执行 AES-256-GCM 加密，云端只存密文。'
                      'Telegram 仅同步 api_id / api_hash，手机和电脑仍各自扫码作为独立设备在线，避免互相踢下线。')
        note.setObjectName('rowDesc')
        note.setWordWrap(True)
        root.addWidget(note)

        self._set_mode('login')
        self.refresh()

    @staticmethod
    def _add_field(lay, title, edit):
        w = QWidget()
        w.setObjectName('clear')
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(4)
        lb = QLabel(title)
        lb.setObjectName('metaStrong')
        v.addWidget(lb)
        v.addWidget(edit)
        lay.addWidget(w)
        return w

    def _set_mode(self, mode):
        self._mode = mode
        reg = mode == 'register'
        self.tab_login.setChecked(not reg)
        self.tab_register.setChecked(reg)
        self.w_pass2.setVisible(reg)
        self.w_invite.setVisible(reg)
        self.auth_btn.setText('注册并首次同步' if reg else '登录并同步')

    def _submit_auth(self):
        srv = self.ed_server.text().strip() or cloud_sync.DEFAULT_SERVER_URL
        user = self.ed_user.text().strip()
        pwd = self.ed_pass.text()
        if not user or len(pwd) < 6:
            self.refresh('请输入账号名与至少 6 位同步密码')
            return
        if self._mode == 'register':
            if pwd != self.ed_pass2.text():
                self.refresh('两次输入的同步密码不一致')
                return
            self.win.sync_register(srv, user, pwd, self.ed_invite.text().strip())
        else:
            self.win.sync_login(srv, user, pwd)

    def refresh(self, err=''):
        st = cloud_sync.status()
        busy = bool(getattr(self.win, '_sync_busy', False))
        logged = bool(st.get('logged_in'))
        self.auth_box.setVisible(not logged)
        self.actions_box.setVisible(logged)
        if logged:
            self.st_title.setText(f'拾光账号 · {st["username"]}')
            self.st_badge.setText('同步中…' if busy else f'已连接 · v{st["vault_version"]}')
            self.st_desc.setText(f'服务器：{st["server_url"]}  ·  上次同步：{_fmt_ts(st["last_sync_at"])}')
            self.st_items.setText(_summary_text(st.get('summary')))
            self.st_items.show()
        else:
            self.st_title.setText('拾光账号 · 未登录')
            self.st_badge.setText('处理中…' if busy else '零知识 E2EE')
            self.st_desc.setText('登录同一个拾光账号，即可在电脑版与手机版之间自动加密共享 B站、X、YouTube、网盘登录态与 Telegram API 密钥。')
            self.st_items.hide()
        if err:
            self.st_err.setText(err)
            self.st_err.show()
        else:
            self.st_err.hide()
        for b in (self.auth_btn, self.btn_merge, self.btn_push, self.btn_pull, self.btn_logout):
            b.setEnabled(not busy)
