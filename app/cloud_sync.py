"""拾光账号与端到端加密云同步（电脑版、安卓版共用）。

安全设计（零知识 E2EE）：
- 密码永远不发给服务器：本地使用 PBKDF2-HMAC-SHA256（200,000 次）从「密码 + 随机盐」派生主密钥，
  再通过 HMAC-SHA256 拆分成两条完全独立的密钥：
    * auth_key：发给服务器用于注册/登录认证（服务器再做二次加盐 PBKDF2 摘要入库）
    * enc_key ：只留在本地安全存储（Windows DPAPI / Android Keystore），用于 AES-256-GCM 加解密同步保险库。
- 同步内容：
    1. B站登录 Cookie 与续期令牌
    2. 全部网站登录 Cookie（X、YouTube、TikTok、Instagram、腾讯元宝、小红书等）
    3. 网盘账号（百度、夸克、123、PikPak，经 pan-engine 安全通道导入导出，不落明文）
    4. Telegram API 凭证（仅同步 api_id / api_hash；不同步 MTProto 会话密钥，避免多端互踢）
    5. 跨端通用偏好设置（编码、字幕、弹幕、合集上限、主题等；不同步本机路径与代理）
"""
import base64
import hashlib
import hmac
import json
import os
import platform
import secrets
import socket
import threading
import time
import urllib.error
import urllib.request

from . import bilibili, core, login_check, secure_store
from .config import DATA

DEFAULT_SERVER_URL = 'https://pickflow-sync.tangshu333.workers.dev'
KDF_ITERS = 200_000
SESSION_PATH = os.path.join(DATA, 'sync_session.bin')

_gcm_backend = None     # (encrypt_fn(key, iv, plain) -> ct_tag, decrypt_fn(key, iv, ct_tag) -> plain)
_sync_lock = threading.Lock()


class SyncError(Exception):
    """云同步可向用户直接展示的错误。"""

    def __init__(self, msg, status=0):
        super().__init__(msg)
        self.status = status


def set_crypto_backend(encrypt_fn, decrypt_fn):
    """安卓端注入 Kotlin javax.crypto AES/GCM/NoPadding 实现（零额外 Python 依赖）。"""
    global _gcm_backend
    _gcm_backend = (encrypt_fn, decrypt_fn)


def default_device_name(is_android=False):
    if is_android:
        return '拾光手机版 (Android)'
    host = (socket.gethostname() or platform.node() or 'Windows').strip()
    return f'拾光电脑版 ({host[:32]})'


# ---------------------------------------------------------------- 密钥派生与 AES-256-GCM
def derive_keys(password, salt_b64, iters=KDF_ITERS):
    """password + base64(salt) -> (auth_key_b64, enc_key_bytes)。"""
    if not password or len(password) < 6:
        raise SyncError('同步密码至少需要 6 位字符')
    salt = base64.b64decode(salt_b64)
    master = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt, int(iters), dklen=32)
    auth_key = hmac.new(master, b'pickflow-auth-v1', hashlib.sha256).digest()
    enc_key = hmac.new(master, b'pickflow-vault-v1', hashlib.sha256).digest()
    return base64.b64encode(auth_key).decode('ascii'), enc_key


def aes_gcm_encrypt(key, plain):
    """AES-256-GCM 加密，返回 (iv_b64, ciphertext_plus_tag_b64)。"""
    iv = secrets.token_bytes(12)
    if _gcm_backend is not None:
        ct_tag = _gcm_backend[0](key, iv, plain)
    else:
        from Cryptodome.Cipher import AES
        cipher = AES.new(key, AES.MODE_GCM, nonce=iv)
        ct, tag = cipher.encrypt_and_digest(plain)
        ct_tag = ct + tag
    return base64.b64encode(iv).decode('ascii'), base64.b64encode(ct_tag).decode('ascii')


def aes_gcm_decrypt(key, iv_b64, ct_tag_b64):
    """AES-256-GCM 解密并校验完整性标签；密码不匹配或密文被篡改时抛 SyncError。"""
    try:
        iv = base64.b64decode(iv_b64)
        ct_tag = base64.b64decode(ct_tag_b64)
        if len(iv) != 12 or len(ct_tag) < 16:
            raise ValueError('密文长度异常')
        if _gcm_backend is not None:
            return _gcm_backend[1](key, iv, ct_tag)
        from Cryptodome.Cipher import AES
        cipher = AES.new(key, AES.MODE_GCM, nonce=iv)
        return cipher.decrypt_and_verify(ct_tag[:-16], ct_tag[-16:])
    except Exception as e:
        raise SyncError('无法解密云端同步数据：请确认同步密码一致，或云端数据未被篡改') from e


# ---------------------------------------------------------------- HTTP 客户端
def _clean_url(url):
    u = (url or '').strip().rstrip('/')
    if not u:
        u = DEFAULT_SERVER_URL
    if not (u.startswith('https://') or u.startswith('http://127.0.0.1') or u.startswith('http://localhost')):
        raise SyncError('同步服务器地址必须使用 https://（仅本机调试允许 http://127.0.0.1）')
    return u


def _opener(proxy=''):
    proxy = (proxy or '').strip()
    if proxy and not proxy.lower().startswith(('http://', 'https://', 'socks')):
        proxy = 'http://' + proxy
    if proxy and proxy.lower().startswith(('http://', 'https://')):
        return urllib.request.build_opener(urllib.request.ProxyHandler({'http': proxy, 'https': proxy}))
    return urllib.request.build_opener()


def _request(method, server_url, path, body=None, token='', proxy='', timeout=25):
    url = _clean_url(server_url) + path
    headers = {'Accept': 'application/json', 'User-Agent': 'PickFlow-Sync/1.0'}
    data = None
    if token:
        headers['Authorization'] = f'Bearer {token}'
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode('utf-8')
        headers['Content-Type'] = 'application/json; charset=utf-8'
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with _opener(proxy).open(req, timeout=timeout) as resp:
            raw = resp.read().decode('utf-8', 'replace')
            return resp.status, (json.loads(raw) if raw.strip() else {})
    except urllib.error.HTTPError as e:
        raw = ''
        try:
            raw = e.read().decode('utf-8', 'replace')
            parsed = json.loads(raw) if raw.strip() else {}
        except Exception:
            parsed = {}
        msg = parsed.get('error') or f'服务器返回错误（HTTP {e.code}）'
        if e.code == 409 and 'vault' in parsed:
            return 409, parsed
        raise SyncError(msg, status=e.code) from e
    except urllib.error.URLError as e:
        raise SyncError(f'连接同步服务器失败：请检查网络或代理设置（{e.reason}）') from e
    except TimeoutError as e:
        raise SyncError('连接同步服务器超时，请检查网络或代理后重试') from e


# ---------------------------------------------------------------- 本地加密会话
def load_session():
    st = secure_store.read_json(SESSION_PATH, None)
    if not isinstance(st, dict) or not st.get('token') or not st.get('enc_key_b64'):
        return None
    return st


def _save_session(st):
    secure_store.write_json(SESSION_PATH, st)


def clear_session():
    secure_store.remove(SESSION_PATH)


def status():
    """不联网，返回当前本地同步账号状态。"""
    st = load_session()
    if not st:
        return {'logged_in': False, 'server_url': DEFAULT_SERVER_URL, 'username': '', 'device_name': '',
                'vault_version': 0, 'last_sync_at': 0, 'summary': {}}
    return {
        'logged_in': True,
        'server_url': st.get('server_url') or DEFAULT_SERVER_URL,
        'username': st.get('username') or '',
        'device_name': st.get('device_name') or '',
        'vault_version': int(st.get('vault_version') or 0),
        'last_sync_at': int(st.get('last_sync_at') or 0),
        'summary': st.get('last_summary') or {},
    }


# ---------------------------------------------------------------- 账号注册 / 登录 / 退出
def server_health(server_url='', proxy=''):
    _, data = _request('GET', server_url, '/health', proxy=proxy, timeout=12)
    return data


def register(server_url, username, password, invite_code='', device_name='', is_android=False, proxy=''):
    server = _clean_url(server_url)
    uname = (username or '').strip().lower()
    if len(uname) < 3 or len(uname) > 48:
        raise SyncError('账号名长度需在 3~48 个字符之间')
    salt_b64 = base64.b64encode(secrets.token_bytes(16)).decode('ascii')
    auth_key_b64, enc_key = derive_keys(password, salt_b64, KDF_ITERS)
    dev = (device_name or '').strip() or default_device_name(is_android)
    _, data = _request('POST', server, '/api/auth/register', body={
        'username': uname,
        'kdf_salt': salt_b64,
        'kdf_iters': KDF_ITERS,
        'auth_key': auth_key_b64,
        'invite_code': (invite_code or '').strip(),
        'device_name': dev,
    }, proxy=proxy)
    st = {
        'server_url': server,
        'username': data.get('username') or uname,
        'token': data['token'],
        'enc_key_b64': base64.b64encode(enc_key).decode('ascii'),
        'device_name': dev,
        'vault_version': int(data.get('vault_version') or 0),
        'last_sync_at': 0,
        'last_summary': {},
    }
    _save_session(st)
    return status()


def login(server_url, username, password, device_name='', is_android=False, proxy=''):
    server = _clean_url(server_url)
    uname = (username or '').strip().lower()
    if len(uname) < 3:
        raise SyncError('请输入正确的拾光账号名')
    _, salt_info = _request('POST', server, '/api/auth/salt', body={'username': uname}, proxy=proxy)
    salt_b64 = salt_info.get('kdf_salt') or ''
    iters = int(salt_info.get('kdf_iters') or KDF_ITERS)
    if not salt_b64:
        raise SyncError('同步服务器返回异常')
    auth_key_b64, enc_key = derive_keys(password, salt_b64, iters)
    dev = (device_name or '').strip() or default_device_name(is_android)
    _, data = _request('POST', server, '/api/auth/login', body={
        'username': uname,
        'auth_key': auth_key_b64,
        'device_name': dev,
    }, proxy=proxy)
    st = {
        'server_url': server,
        'username': data.get('username') or uname,
        'token': data['token'],
        'enc_key_b64': base64.b64encode(enc_key).decode('ascii'),
        'device_name': dev,
        'vault_version': int(data.get('vault_version') or 0),
        'last_sync_at': 0,
        'last_summary': {},
    }
    _save_session(st)
    return status()


def logout(proxy=''):
    st = load_session()
    if st:
        try:
            _request('POST', st['server_url'], '/api/auth/logout', token=st['token'], proxy=proxy, timeout=10)
        except Exception:
            pass
    clear_session()
    return status()


def account_info(proxy=''):
    st = load_session()
    if not st:
        raise SyncError('请先登录拾光账号')
    _, data = _request('GET', st['server_url'], '/api/auth/me', token=st['token'], proxy=proxy)
    return data


# ---------------------------------------------------------------- 凭证采集与跨端合并
def _canonical_site_key(raw_name):
    name = (raw_name or '').strip()
    if name.startswith('site_'):
        name = name[5:]
    if name == 'youtube':
        return 'youtube.com'
    return name.lower()


def _site_display(key):
    if key in login_check.SITES:
        return login_check.SITES[key][0]
    return key


def _mtime(path):
    try:
        return float(os.path.getmtime(path))
    except OSError:
        return 0.0


def collect_local_snapshot(export_pan=None, export_tg=None, export_prefs=None):
    """采集本机全部可同步凭证（仅存内存中，供立即 AES-256-GCM 加密）。"""
    snap = {
        'schema': 1,
        'updated_at': int(time.time()),
        'bilibili': None,
        'sites': {},
        'pan_accounts': {},
        'telegram': None,
        'preferences': {},
    }
    # 1. B站
    bili_cookies = bilibili.load_cookies()
    if bili_cookies:
        snap['bilibili'] = {
            'cookies_txt': secure_store.dump_cookies(bili_cookies),
            'meta': bilibili.load_meta() or {},
            'updated_at': _mtime(bilibili.COOKIE_PATH) or time.time(),
        }
    # 2. 全部网站 Cookie（兼容桌面端 site_<key>.bin 与安卓端 <key>.bin）
    for name in core.cookie_file_names():
        path = os.path.join(core.COOKIE_DIR, name + '.bin')
        jar = secure_store.load_cookies(path)
        if not jar:
            continue
        key = _canonical_site_key(name)
        mt = _mtime(path) or time.time()
        prev = snap['sites'].get(key)
        if prev and prev.get('updated_at', 0) >= mt:
            continue
        snap['sites'][key] = {
            'name': _site_display(key),
            'cookies_txt': secure_store.dump_cookies(jar),
            'count': len(jar),
            'updated_at': mt,
        }
    # 3. 网盘账号（通过 pan-engine 安全通道）
    if export_pan:
        try:
            accs = export_pan() or []
            for a in accs:
                prov = (a or {}).get('provider')
                if prov and (a.get('token') or a.get('cookies')):
                    snap['pan_accounts'][prov] = a
        except Exception:
            pass
    # 4. Telegram API 凭证（仅 api_id / api_hash，不同步 MTProto 会话密钥）
    if export_tg:
        try:
            tg = export_tg() or {}
            api_id = int(tg.get('apiId') or tg.get('api_id') or 0)
            api_hash = str(tg.get('apiHash') or tg.get('api_hash') or '').strip()
            if api_id > 0 and len(api_hash) == 32:
                snap['telegram'] = {'api_id': api_id, 'api_hash': api_hash, 'updated_at': time.time()}
        except Exception:
            pass
    # 5. 跨端偏好设置
    if export_prefs:
        try:
            prefs = export_prefs()
            if isinstance(prefs, dict):
                snap['preferences'] = prefs
        except Exception:
            pass
    return snap


def _save_site_cookies_local(key, cookies_txt, updated_at, desktop=True):
    cookies = secure_store.parse_cookies(cookies_txt or '')
    if not cookies:
        return False
    os.makedirs(core.COOKIE_DIR, exist_ok=True)
    if desktop:
        from . import site_login
        site = site_login.get(key) or site_login.custom(key)
        target = site_login.path_of(key)
        secure_store.save_cookies(target, cookies)
        if updated_at:
            try:
                os.utime(target, (updated_at, updated_at))
            except OSError:
                pass
        with site_login._lock:
            meta = site_login._load_meta()
            meta['sites'][key] = {
                'name': site.name if site else _site_display(key),
                'url': site.url if site else f'https://{key}/',
                'domains': list(site.domains) if site else [key],
                'saved': float(updated_at or time.time()),
                'count': len(cookies),
                'browser': 'cloud-sync',
            }
            site_login._save_meta()
    else:
        target = os.path.join(core.COOKIE_DIR, f'{key}.bin')
        secure_store.save_cookies(target, cookies)
        if updated_at:
            try:
                os.utime(target, (updated_at, updated_at))
            except OSError:
                pass
    return True


def apply_remote_snapshot(remote, desktop=True, import_pan=None, import_tg=None, import_prefs=None, overwrite=False):
    """将云端解密后的保险库合并写入本机安全存储。返回本次导入统计。"""
    imported = {'bilibili': False, 'sites': [], 'pan': [], 'tg_api': False, 'prefs': False}
    if not isinstance(remote, dict):
        return imported

    # 1. B站
    rb = remote.get('bilibili')
    if isinstance(rb, dict) and rb.get('cookies_txt'):
        local_mt = _mtime(bilibili.COOKIE_PATH)
        rem_mt = float(rb.get('updated_at') or 0)
        if overwrite or not bilibili.load_cookies() or rem_mt > local_mt + 1:
            cookies = secure_store.parse_cookies(rb['cookies_txt'])
            if cookies:
                bilibili.save_cookies(cookies)
                if isinstance(rb.get('meta'), dict) and rb['meta']:
                    bilibili.save_meta(rb['meta'])
                if rem_mt:
                    try:
                        os.utime(bilibili.COOKIE_PATH, (rem_mt, rem_mt))
                    except OSError:
                        pass
                imported['bilibili'] = True

    # 2. 网站 Cookie
    local_snap = collect_local_snapshot()
    local_sites = local_snap.get('sites') or {}
    for key, info in (remote.get('sites') or {}).items():
        if not isinstance(info, dict) or not info.get('cookies_txt'):
            continue
        ckey = _canonical_site_key(key)
        rem_mt = float(info.get('updated_at') or 0)
        loc_mt = float((local_sites.get(ckey) or {}).get('updated_at') or 0)
        if overwrite or ckey not in local_sites or rem_mt > loc_mt + 1:
            if _save_site_cookies_local(ckey, info['cookies_txt'], rem_mt, desktop=desktop):
                imported['sites'].append(_site_display(ckey))

    # 3. 网盘账号
    pan_map = remote.get('pan_accounts') or {}
    if import_pan and isinstance(pan_map, dict) and pan_map:
        accs = [v for v in pan_map.values() if isinstance(v, dict) and v.get('provider')]
        if accs:
            try:
                res = import_pan(accs, overwrite)
                n = int(res.get('imported', 0)) if isinstance(res, dict) else int(res or 0)
                if n > 0:
                    imported['pan'] = [a['provider'] for a in accs]
            except Exception:
                pass

    # 4. Telegram API 凭证
    tg = remote.get('telegram')
    if import_tg and isinstance(tg, dict) and int(tg.get('api_id') or 0) > 0 and len(str(tg.get('api_hash') or '')) == 32:
        try:
            res = import_tg(int(tg['api_id']), str(tg['api_hash']), overwrite)
            changed = bool(res.get('changed')) if isinstance(res, dict) else bool(res)
            imported['tg_api'] = changed
        except Exception:
            pass

    # 5. 偏好设置
    prefs = remote.get('preferences')
    if import_prefs and isinstance(prefs, dict) and prefs:
        try:
            imported['prefs'] = bool(import_prefs(prefs, overwrite))
        except Exception:
            pass

    return imported


def _summarize(snap):
    return {
        'bilibili': bool(snap.get('bilibili')),
        'sites': sorted(_site_display(k) for k in (snap.get('sites') or {}).keys()),
        'pan': sorted((snap.get('pan_accounts') or {}).keys()),
        'tg_api': bool(snap.get('telegram')),
    }


def _semantic_equal(a, b):
    """忽略 updated_at 字段比较两份快照内容是否实质相同，避免无意义上传。"""
    def norm(x):
        if not isinstance(x, dict):
            return {}
        return {
            'bilibili': (x.get('bilibili') or {}).get('cookies_txt') or '',
            'sites': {k: (v or {}).get('cookies_txt') or '' for k, v in (x.get('sites') or {}).items()},
            'pan_accounts': {k: {'uid': v.get('uid'), 'token': v.get('token'), 'cookies': v.get('cookies')}
                             for k, v in (x.get('pan_accounts') or {}).items() if isinstance(v, dict)},
            'telegram': {k: (x.get('telegram') or {}).get(k) for k in ('api_id', 'api_hash')} if x.get('telegram') else None,
            'preferences': x.get('preferences') or {},
        }
    return norm(a) == norm(b)


def sync_now(desktop=True, export_pan=None, import_pan=None, export_tg=None, import_tg=None,
             export_prefs=None, import_prefs=None, mode='merge', proxy=''):
    """执行一次端到端加密云同步。
    mode:
      - 'merge'（默认）：先拉取云端较新项合并到本机，若合并后有变化再加密上传（遇并发冲突自动重试一次）
      - 'push' ：用本机完整快照加密覆盖云端
      - 'pull' ：用云端快照强制覆盖本机
    """
    with _sync_lock:
        st = load_session()
        if not st:
            raise SyncError('还没有登录拾光账号')
        enc_key = base64.b64decode(st['enc_key_b64'])
        server, token, dev = st['server_url'], st['token'], st.get('device_name') or default_device_name(not desktop)

        for attempt in range(2):
            _, remote_wrap = _request('GET', server, '/api/vault', token=token, proxy=proxy)
            rem_ver = int(remote_wrap.get('version') or 0)
            remote_snap = None
            if rem_ver > 0 and remote_wrap.get('iv') and remote_wrap.get('ciphertext'):
                plain = aes_gcm_decrypt(enc_key, remote_wrap['iv'], remote_wrap['ciphertext'])
                remote_snap = json.loads(plain.decode('utf-8'))

            imported = {'bilibili': False, 'sites': [], 'pan': [], 'tg_api': False, 'prefs': False}
            if mode in ('merge', 'pull') and remote_snap is not None:
                imported = apply_remote_snapshot(
                    remote_snap, desktop=desktop, import_pan=import_pan,
                    import_tg=import_tg, import_prefs=import_prefs, overwrite=(mode == 'pull'))

            local_snap = collect_local_snapshot(export_pan=export_pan, export_tg=export_tg, export_prefs=export_prefs)
            need_push = (mode == 'push') or (mode == 'merge' and (remote_snap is None or not _semantic_equal(local_snap, remote_snap)))

            final_ver = rem_ver
            pushed = False
            if need_push:
                plain_bytes = json.dumps(local_snap, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
                iv_b64, ct_b64 = aes_gcm_encrypt(enc_key, plain_bytes)
                code, put_res = _request('PUT', server, '/api/vault', token=token, proxy=proxy, body={
                    'base_version': rem_ver,
                    'iv': iv_b64,
                    'ciphertext': ct_b64,
                    'device_name': dev,
                })
                if code == 409 and attempt == 0 and mode == 'merge':
                    continue
                if code == 409:
                    raise SyncError('云端同步冲突，请稍后重试')
                final_ver = int(put_res.get('version') or (rem_ver + 1))
                pushed = True

            now = int(time.time())
            summary = _summarize(local_snap)
            st['vault_version'] = final_ver
            st['last_sync_at'] = now
            st['last_summary'] = summary
            _save_session(st)
            return {
                'ok': True,
                'mode': mode,
                'pushed': pushed,
                'imported': imported,
                'version': final_ver,
                'synced_at': now,
                'summary': summary,
            }
        raise SyncError('同步失败，请重试')


def clear_cloud_vault(proxy=''):
    st = load_session()
    if not st:
        raise SyncError('还没有登录拾光账号')
    _request('DELETE', st['server_url'], '/api/vault', token=st['token'], proxy=proxy)
    st['vault_version'] = 0
    st['last_summary'] = {}
    _save_session(st)
    return status()
