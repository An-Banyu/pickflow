"""安全加固与独立改造的单元测试。

运行：.venv\\Scripts\\python.exe tools\\test_security_hardening.py
"""
import atexit
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
import xml.etree.ElementTree as ET
from unittest import mock

_TMP = tempfile.mkdtemp(prefix='pf-sec-')
atexit.register(shutil.rmtree, _TMP, True)
os.environ['APPDATA'] = _TMP
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import app_update, config, extractors, gdrive, secure_store, single_instance  # noqa: E402


class SecureStoreFailClosedTest(unittest.TestCase):
    """(1) secure_store 在无加密后端时必须 Fail-Closed，禁止明文 VDS0 降级写入，默认拒绝读取 VDS0。"""

    def setUp(self):
        self._saved_backend = secure_store._backend

    def tearDown(self):
        secure_store._backend = self._saved_backend

    def test_protect_refuses_without_backend_on_non_windows(self):
        secure_store._backend = None
        with mock.patch.object(secure_store.os, 'name', 'posix'):
            self.assertFalse(secure_store.available())
            with self.assertRaises(OSError):
                secure_store.protect(b'secret-cookie')
            with self.assertRaises(OSError):
                secure_store.dpapi(b'secret-token', True)
            path = os.path.join(_TMP, 'should_not_exist.bin')
            with self.assertRaises(OSError):
                secure_store.write(path, b'secret-cookie')
            self.assertFalse(os.path.exists(path))
            self.assertFalse(os.path.exists(path + '.tmp'))

    def test_unprotect_rejects_magic_plain_by_default(self):
        plain_blob = secure_store.MAGIC_PLAIN + b'SESSDATA=leak'
        with self.assertRaises(ValueError):
            secure_store.unprotect(plain_blob)
        path = os.path.join(_TMP, 'legacy_plain.bin')
        with open(path, 'wb') as f:
            f.write(plain_blob)
        self.assertIsNone(secure_store.read(path))
        self.assertEqual(secure_store.unprotect(plain_blob, allow_plain=True), b'SESSDATA=leak')

    def test_backend_roundtrip_and_no_plaintext(self):
        secure_store.set_backend(
            lambda b: bytes(x ^ 0x5A for x in b),
            lambda b: bytes(x ^ 0x5A for x in b),
        )
        with mock.patch.object(secure_store.os, 'name', 'posix'):
            self.assertTrue(secure_store.available())
            blob = secure_store.protect(b'top-secret')
            self.assertTrue(blob.startswith(secure_store.MAGIC))
            self.assertNotIn(b'top-secret', blob)
            self.assertEqual(secure_store.unprotect(blob), b'top-secret')
            with self.assertRaises(ValueError):
                secure_store.unprotect(secure_store.MAGIC_PLAIN + b'top-secret')

    def test_gdrive_rejects_vds0_token_file(self):
        saved = (gdrive.TOKEN_PATH, gdrive.DIR, secure_store._backend)
        try:
            d = tempfile.mkdtemp(dir=_TMP)
            gdrive.DIR, gdrive.TOKEN_PATH = d, os.path.join(d, 'token.bin')
            secure_store.set_backend(lambda b: bytes(x ^ 0x5A for x in b), lambda b: bytes(x ^ 0x5A for x in b))
            with open(gdrive.TOKEN_PATH, 'wb') as f:
                f.write(secure_store.MAGIC_PLAIN + b'{"refresh_token":"leak","email":"a@b.c"}')
            self.assertEqual(gdrive.Auth._load_token(), (None, ''))
        finally:
            gdrive.TOKEN_PATH, gdrive.DIR, secure_store._backend = saved


class DouyinConcurrencyTest(unittest.TestCase):
    """(4) _douyin_items 与 _douyin_visitor 在高并发读写/清理下无竞态异常。"""

    def test_douyin_items_concurrent_read_write_evict(self):
        errors = []
        with mock.patch.dict(extractors._douyin_items, {}, clear=True):
            def writer(tid):
                try:
                    for i in range(600):
                        aid = f'{tid}_{i}'
                        extractors._keep_douyin_item({
                            'aweme_id': aid,
                            'desc': f'desc {aid}',
                            'video': {'play_addr': {'uri': f'v_{aid}', 'url_list': [f'https://example.invalid/{aid}.mp4']}},
                        })
                        if i % 5 == 0:
                            got = extractors._known_douyin_item(aid)
                            if got is not None:
                                self.assertEqual(got['aweme_id'], aid)
                except BaseException as e:  # noqa: BLE001
                    errors.append(e)

            def reader():
                try:
                    for i in range(1200):
                        extractors._known_douyin_item(f'0_{i % 600}')
                except BaseException as e:  # noqa: BLE001
                    errors.append(e)

            threads = [threading.Thread(target=writer, args=(t,)) for t in range(8)]
            threads += [threading.Thread(target=reader) for _ in range(4)]
            for th in threads:
                th.start()
            for th in threads:
                th.join(30)
            self.assertEqual(errors, [])
            self.assertLessEqual(len(extractors._douyin_items), 3000)

    def test_douyin_visitor_concurrent_read_and_clear(self):
        errors = []

        class DummyIE:
            _SHARE = 'https://www.iesdouyin.com/'

            def _set_cookie(self, domain, name, val):
                pass

            def _get_cookies(self, url):
                return {}

            _be_visitor = extractors.DouyinShareIE._be_visitor

        ie = DummyIE()
        with mock.patch.dict(extractors._douyin_visitor, {'ttwid': 'init'}, clear=True):
            def mutator():
                try:
                    for i in range(1000):
                        with extractors._douyin_visitor_lock:
                            if i % 3 == 0:
                                extractors._douyin_visitor.clear()
                            else:
                                extractors._douyin_visitor['ttwid'] = f'v{i}'
                except BaseException as e:  # noqa: BLE001
                    errors.append(e)

            def caller():
                try:
                    for _ in range(1000):
                        ie._be_visitor()
                except BaseException as e:  # noqa: BLE001
                    errors.append(e)

            threads = [threading.Thread(target=mutator) for _ in range(4)]
            threads += [threading.Thread(target=caller) for _ in range(4)]
            for th in threads:
                th.start()
            for th in threads:
                th.join(30)
            self.assertEqual(errors, [])


class BrandingAndUpdateHardeningTest(unittest.TestCase):
    """品牌隔离、更新源改向 An-Banyu/pickflow 及 Android 明文禁止校验。"""

    def test_update_points_to_pickflow_and_no_hardcoded_mirror(self):
        self.assertEqual(app_update.REPO, 'An-Banyu/pickflow')
        self.assertEqual(app_update.RELEASES_PAGE, 'https://github.com/An-Banyu/pickflow/releases/latest')
        self.assertEqual(app_update.MIRROR, '')

        data = {
            'html_url': 'https://github.com/An-Banyu/pickflow/releases/tag/v3.0.0',
            'published_at': '2026-12-15T08:00:00Z',
            'body': '## 更新内容\n- 正常更新',
            'assets': [
                {'name': 'LinkDownloader-9.9.9-windows-setup.exe', 'size': 100,
                 'browser_download_url': 'https://example.invalid/old.exe', 'digest': 'sha256:' + '11' * 32},
                {'name': 'PickFlow-3.0.0-windows-setup.exe', 'size': 200,
                 'browser_download_url': 'https://example.invalid/PickFlow-3.0.0-windows-setup.exe',
                 'digest': 'sha256:' + '22' * 32},
                {'name': 'PickFlow-3.0.0-windows.zip', 'size': 220,
                 'browser_download_url': 'https://example.invalid/PickFlow-3.0.0-windows.zip',
                 'digest': 'sha256:' + '33' * 32},
                {'name': 'PickFlow-3.0.0-android.apk', 'size': 150,
                 'browser_download_url': 'https://example.invalid/PickFlow-3.0.0-android.apk',
                 'digest': 'sha256:' + '44' * 32},
            ],
        }
        win = app_update.parse_release(data, 'windows', '2.8.1')
        self.assertIsNotNone(win)
        self.assertEqual(win['version'], '3.0.0')
        self.assertEqual(win['name'], 'PickFlow-3.0.0-windows-setup.exe')
        self.assertEqual((win['mirror'], win['mirror_zip']), ('', ''))

        apk = app_update.parse_release(data, 'android', '2.8.1')
        self.assertIsNotNone(apk)
        self.assertEqual(apk['version'], '3.0.0')
        self.assertEqual(apk['name'], 'PickFlow-3.0.0-android.apk')
        self.assertEqual(apk['mirror'], '')

    def test_independent_paths_and_single_instance(self):
        self.assertEqual(os.path.basename(config.data_root()), 'PickFlow')
        self.assertEqual(os.path.basename(config.DEFAULT_DOWNLOAD_DIR), '拾光下载')
        self.assertTrue(single_instance.default_name().startswith('PickFlow.App'))

    def test_android_network_security_config_blocks_cleartext(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        xml_path = os.path.join(root, 'android', 'app', 'src', 'main', 'res', 'xml', 'network_security_config.xml')
        tree = ET.parse(xml_path)
        base_cfg = tree.getroot().find('base-config')
        self.assertIsNotNone(base_cfg)
        self.assertEqual(base_cfg.attrib.get('cleartextTrafficPermitted'), 'false')


if __name__ == '__main__':
    unittest.main(verbosity=1)
