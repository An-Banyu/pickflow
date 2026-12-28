"""拾光下载（PickFlow）端到端加密云同步与解除限制专项单测。"""
import base64
import hashlib
import http.server
import json
import os
import sys
import tempfile
import threading
import unittest

os.environ['NO_PROXY'] = '127.0.0.1,localhost'
os.environ['no_proxy'] = '127.0.0.1,localhost'

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app import bilibili, cloud_sync, collection, core, secure_store
from app.config import Settings


class _MockSyncState:
    def __init__(self, invite='PF-TEST'):
        self.invite = invite
        self.users = {}
        self.sessions = {}
        self.vaults = {}
        self.force_conflict_once = False


def _start_mock_server(state):
    class Handler(http.server.BaseHTTPRequestHandler):
        def _send(self, code, obj):
            raw = json.dumps(obj, ensure_ascii=False).encode('utf-8')
            self.send_response(code)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _body(self):
            n = int(self.headers.get('Content-Length') or 0)
            return json.loads(self.rfile.read(n).decode('utf-8')) if n else {}

        def _authed(self):
            auth = self.headers.get('Authorization') or ''
            if not auth.startswith('Bearer '):
                return None
            return state.sessions.get(auth[7:])

        def do_GET(self):
            if self.path == '/health':
                return self._send(200, {'service': 'pickflow-sync', 'status': 'ok', 'invite_required': bool(state.invite)})
            user = self._authed()
            if not user:
                return self._send(401, {'error': '未登录'})
            if self.path == '/api/vault':
                v = state.vaults.get(user) or {'version': 0, 'iv': '', 'ciphertext': '', 'device_name': '', 'updated_at': 0}
                return self._send(200, v)
            if self.path == '/api/auth/me':
                v = state.vaults.get(user)
                return self._send(200, {'username': user, 'device_count': 1, 'vault_version': v['version'] if v else 0})
            self._send(404, {'error': 'not found'})

        def do_POST(self):
            body = self._body()
            if self.path == '/api/auth/salt':
                u = state.users.get(body.get('username'))
                if u:
                    return self._send(200, {'kdf_salt': u['kdf_salt'], 'kdf_iters': u['kdf_iters']})
                return self._send(200, {'kdf_salt': base64.b64encode(b'fake_salt_16byte').decode(), 'kdf_iters': 200000})
            if self.path == '/api/auth/register':
                if state.invite and body.get('invite_code') != state.invite:
                    return self._send(403, {'error': '邀请码不正确'})
                u = body['username']
                if u in state.users:
                    return self._send(409, {'error': '已存在'})
                state.users[u] = {
                    'kdf_salt': body['kdf_salt'],
                    'kdf_iters': body['kdf_iters'],
                    'auth_hash': hashlib.sha256(body['auth_key'].encode()).hexdigest(),
                }
                tok = 'tok_' + u + '_' + str(len(state.sessions) + 1)
                state.sessions[tok] = u
                return self._send(201, {'token': tok, 'username': u, 'vault_version': 0, 'vault_updated_at': 0})
            if self.path == '/api/auth/login':
                u = body['username']
                rec = state.users.get(u)
                if not rec or rec['auth_hash'] != hashlib.sha256(body['auth_key'].encode()).hexdigest():
                    return self._send(401, {'error': '账号或密码不正确'})
                tok = 'tok_' + u + '_' + str(len(state.sessions) + 1)
                state.sessions[tok] = u
                v = state.vaults.get(u)
                return self._send(200, {'token': tok, 'username': u, 'vault_version': v['version'] if v else 0})
            if self.path == '/api/auth/logout':
                auth = self.headers.get('Authorization') or ''
                state.sessions.pop(auth[7:], None)
                return self._send(200, {'ok': True})
            self._send(404, {'error': 'not found'})

        def do_PUT(self):
            user = self._authed()
            if not user:
                return self._send(401, {'error': '未登录'})
            if self.path == '/api/vault':
                body = self._body()
                cur = state.vaults.get(user)
                cur_ver = cur['version'] if cur else 0
                if state.force_conflict_once:
                    state.force_conflict_once = False
                    return self._send(409, {'error': '冲突', 'vault': cur or {'version': 0, 'iv': '', 'ciphertext': ''}})
                if body.get('base_version', 0) != cur_ver:
                    return self._send(409, {'error': '版本冲突', 'vault': cur})
                nv = cur_ver + 1
                state.vaults[user] = {
                    'version': nv,
                    'iv': body['iv'],
                    'ciphertext': body['ciphertext'],
                    'device_name': body.get('device_name', ''),
                    'updated_at': 1234567890,
                }
                return self._send(200, {'version': nv, 'updated_at': 1234567890})
            self._send(404, {'error': 'not found'})

        def log_message(self, *a):
            pass

    srv = http.server.HTTPServer(('127.0.0.1', 0), Handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, f'http://127.0.0.1:{srv.server_port}'


class CloudSyncCryptoTest(unittest.TestCase):
    def test_key_derivation_separation_and_gcm_roundtrip(self):
        salt = base64.b64encode(b'0123456789abcdef').decode('ascii')
        auth_b64, enc_key = cloud_sync.derive_keys('MyStrongPass123!', salt, iters=10000)
        self.assertEqual(len(enc_key), 32)
        self.assertNotEqual(base64.b64decode(auth_b64), enc_key)

        plain = b'{"sites":{"x.com":{"cookies_txt":"auth_token=secret"}}}'
        iv_b64, ct_b64 = cloud_sync.aes_gcm_encrypt(enc_key, plain)
        self.assertNotIn(b'auth_token', base64.b64decode(ct_b64))
        self.assertEqual(cloud_sync.aes_gcm_decrypt(enc_key, iv_b64, ct_b64), plain)

        # Wrong key must fail
        _, wrong_key = cloud_sync.derive_keys('WrongPass123!', salt, iters=10000)
        with self.assertRaises(cloud_sync.SyncError):
            cloud_sync.aes_gcm_decrypt(wrong_key, iv_b64, ct_b64)

        # Tampered ciphertext must fail
        tampered = bytearray(base64.b64decode(ct_b64))
        tampered[0] ^= 0xFF
        with self.assertRaises(cloud_sync.SyncError):
            cloud_sync.aes_gcm_decrypt(enc_key, iv_b64, base64.b64encode(bytes(tampered)).decode('ascii'))


class CloudSyncEndToEndTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='pf_sync_test_')
        self.orig_session = cloud_sync.SESSION_PATH
        self.orig_cookie_dir = core.COOKIE_DIR
        self.orig_bili_cookie = bilibili.COOKIE_PATH
        self.orig_bili_meta = bilibili.META_PATH
        self.orig_backend = secure_store._backend
        if not secure_store.available():
            secure_store.set_backend(lambda d: d, lambda d: d)
        self.state = _MockSyncState(invite='PF-SECRET')
        self.srv, self.url = _start_mock_server(self.state)

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        cloud_sync.SESSION_PATH = self.orig_session
        core.COOKIE_DIR = self.orig_cookie_dir
        bilibili.COOKIE_PATH = self.orig_bili_cookie
        bilibili.META_PATH = self.orig_bili_meta
        secure_store._backend = self.orig_backend

    def _switch_device(self, name):
        d = os.path.join(self.tmp, name)
        os.makedirs(os.path.join(d, 'cookies'), exist_ok=True)
        cloud_sync.SESSION_PATH = os.path.join(d, 'sync_session.bin')
        core.COOKIE_DIR = os.path.join(d, 'cookies')
        bilibili.COOKIE_PATH = os.path.join(d, 'bilibili.bin')
        bilibili.META_PATH = os.path.join(d, 'bilibili_meta.bin')
        return d

    def test_cross_device_sync_e2ee_roundtrip(self):
        # Device A (Desktop): register with invite code, save X cookie + pan + TG API, push
        self._switch_device('dev_a')
        with self.assertRaises(cloud_sync.SyncError):
            cloud_sync.register(self.url, 'alice', 'PassWord123!', invite_code='WRONG')

        st = cloud_sync.register(self.url, 'alice', 'PassWord123!', invite_code='PF-SECRET')
        self.assertTrue(st['logged_in'])
        self.assertEqual(st['username'], 'alice')

        # Write X cookie on Device A (using site_ prefix like desktop)
        x_txt = '.x.com\tTRUE\t/\tTRUE\t1999999999\tauth_token\tx_super_secret_token\n'
        secure_store.save_cookies(os.path.join(core.COOKIE_DIR, 'site_x.com.bin'), secure_store.parse_cookies(x_txt))
        pan_a = [{'provider': 'baidu', 'uid': '100', 'cookies': {'BDUSS': 'bd_secret'}, 'updatedAt': 1700000000}]
        tg_a = {'apiId': 123456, 'apiHash': '0123456789abcdef0123456789abcdef'}

        res_a = cloud_sync.sync_now(desktop=False, export_pan=lambda: pan_a, export_tg=lambda: tg_a)
        self.assertTrue(res_a['ok'])
        self.assertTrue(res_a['pushed'])
        self.assertEqual(res_a['version'], 1)
        # Verify server NEVER saw plaintext secrets
        raw_vault_ct = self.state.vaults['alice']['ciphertext']
        self.assertNotIn('x_super_secret_token', raw_vault_ct)
        self.assertNotIn('bd_secret', raw_vault_ct)

        # Device B (Android): login and pull-merge
        self._switch_device('dev_b')
        cloud_sync.login(self.url, 'alice', 'PassWord123!')
        imported_pan = []
        imported_tg = {}

        def imp_pan(accs, ov):
            imported_pan.extend(accs)
            return {'imported': len(accs)}

        def imp_tg(aid, ahash, ov):
            imported_tg.update(apiId=aid, apiHash=ahash)
            return {'changed': True}

        res_b = cloud_sync.sync_now(desktop=False, import_pan=imp_pan, import_tg=imp_tg)
        self.assertTrue(res_b['ok'])
        self.assertIn('X', res_b['imported']['sites'])
        self.assertEqual(len(imported_pan), 1)
        self.assertEqual(imported_pan[0]['cookies']['BDUSS'], 'bd_secret')
        self.assertEqual(imported_tg['apiId'], 123456)
        # Verify cookie actually saved into Device B's Android-style cookie path
        b_cookies = secure_store.load_cookies(os.path.join(core.COOKIE_DIR, 'x.com.bin'))
        self.assertEqual(b_cookies[0].value, 'x_super_secret_token')


class LiftedLimitsAndThemeTest(unittest.TestCase):
    def test_collection_unlimited_mode(self):
        orig_e, orig_p = collection.MAX_ENTRIES, collection.MAX_PAGES
        try:
            collection.set_limits(0, 0)
            self.assertEqual(collection.MAX_ENTRIES, 0)
            self.assertEqual(collection.MAX_PAGES, 0)
            pl = {'title': 'Big', 'entries': [{'url': f'https://example.com/{i}', 'id': str(i), 'title': f'V{i}'} for i in range(1500)]}
            col = collection.from_playlist(pl)
            self.assertEqual(len(col['entries']), 1500)
        finally:
            collection.set_limits(orig_e, orig_p)

    def test_settings_lifted_bounds(self):
        s = Settings(max_concurrent=20, fragment_threads=32, connections=64, max_collection_entries=0, cloud_workers=8)
        self.assertEqual(s.max_concurrent, 20)
        self.assertEqual(s.fragment_threads, 32)
        self.assertEqual(s.connections, 64)
        self.assertEqual(s.max_collection_entries, 0)
        self.assertEqual(s.cloud_workers, 8)

    def test_luminous_sapphire_palettes(self):
        try:
            from app import theme
        except ImportError:
            self.skipTest('PySide6 not installed in headless CI')
        for pal in (theme.LIGHT, theme.DARK, theme.OLED):
            self.assertIn('brand', pal)
            self.assertIn('brand2', pal)
            self.assertTrue(pal['brand'].startswith('#'))
            self.assertTrue(pal['brand2'].startswith('#'))

    def test_settings_panel_and_sync_page_open(self):
        try:
            os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
            from PySide6.QtWidgets import QApplication
            from app import gui, theme
        except ImportError:
            self.skipTest('PySide6 not installed in headless CI')
        app = QApplication.instance() or QApplication([])
        theme.apply(app, 'light', False)
        w = gui.MainWindow()
        try:
            w.show()
            app.processEvents()
            for page in ('general', 'download', 'sync'):
                w._open_settings(page)
                app.processEvents()
                self.assertTrue(w.settings_panel.isVisible())
                self.assertIs(w.settings_panel.stack.currentWidget(), w.settings_panel.pages[page])
            sp = w.settings_panel.sync_page
            sp._set_mode('register')
            app.processEvents()
            self.assertTrue(sp.w_pass2.isVisible())
            self.assertTrue(sp.w_invite.isVisible())
            sp._set_mode('login')
            app.processEvents()
            self.assertFalse(sp.w_pass2.isVisible())
        finally:
            if w.settings_panel is not None:
                w.settings_panel.close_panel()
            w.pan.stop()
            w.close()


if __name__ == '__main__':
    unittest.main()
