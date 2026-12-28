/**
 * PickFlow (拾光下载) 端到端加密云同步后端 (Cloudflare Workers + D1)
 *
 * 零知识架构：
 * - 客户端使用 PBKDF2-HMAC-SHA256 从「密码 + kdf_salt」派生主密钥，再分离出 auth_key 与 enc_key。
 * - enc_key 永不离开客户端设备；服务端仅接收 auth_key（再经服务端独立随机盐 PBKDF2 摘要后入库）
 *   以及客户端 AES-256-GCM 加密后的密文保险库（vault）。
 * - 即使数据库泄露，服务端或第三方也无法还原任何 Cookie、网盘令牌或同步密码。
 */

const SESSION_TTL_SEC = 90 * 24 * 3600; // 90 天会话有效期
const MAX_VAULT_BYTES = 4 * 1024 * 1024; // 4 MB 密文上限
const SERVER_KDF_ITERS = 100000;
const RATE_WINDOW_SEC = 300; // 5 分钟限流窗口
const RATE_MAX_ATTEMPTS = 15;
const USERNAME_RE = /^[a-zA-Z0-9._@-]{3,48}$/;

function json(data, status = 200, extraHeaders = {}) {
  return new Response(JSON.stringify(data), {
    status,
    headers: {
      'Content-Type': 'application/json; charset=utf-8',
      'Cache-Control': 'no-store',
      'X-Content-Type-Options': 'nosniff',
      ...extraHeaders,
    },
  });
}

function errJson(message, status = 400, extra = {}) {
  return json({ error: message, ...extra }, status);
}

function nowSec() {
  return Math.floor(Date.now() / 1000);
}

function bytesToB64(bytes) {
  let bin = '';
  const arr = bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes);
  for (let i = 0; i < arr.length; i++) bin += String.fromCharCode(arr[i]);
  return btoa(bin);
}

function b64ToBytes(b64) {
  const bin = atob(b64);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

function bytesToHex(bytes) {
  return Array.from(new Uint8Array(bytes))
    .map((b) => b.toString(16).padStart(2, '0'))
    .join('');
}

function randomBytes(n) {
  const buf = new Uint8Array(n);
  crypto.getRandomValues(buf);
  return buf;
}

async function sha256Hex(text) {
  const enc = new TextEncoder().encode(text);
  const digest = await crypto.subtle.digest('SHA-256', enc);
  return bytesToHex(digest);
}

async function pbkdf2B64(secretB64, saltB64, iterations = SERVER_KDF_ITERS) {
  const raw = b64ToBytes(secretB64);
  const salt = b64ToBytes(saltB64);
  const key = await crypto.subtle.importKey('raw', raw, 'PBKDF2', false, ['deriveBits']);
  const bits = await crypto.subtle.deriveBits(
    { name: 'PBKDF2', salt, iterations, hash: 'SHA-256' },
    key,
    256
  );
  return bytesToB64(new Uint8Array(bits));
}

async function fakeSaltFor(username, env) {
  const pepper = env.SERVER_PEPPER || 'pickflow-default-salt-pepper-v1';
  const key = await crypto.subtle.importKey(
    'raw',
    new TextEncoder().encode(pepper),
    { name: 'HMAC', hash: 'SHA-256' },
    false,
    ['sign']
  );
  const sig = await crypto.subtle.sign('HMAC', key, new TextEncoder().encode(username));
  return bytesToB64(new Uint8Array(sig).slice(0, 16));
}

function timingSafeEqualStr(a, b) {
  if (typeof a !== 'string' || typeof b !== 'string') return false;
  const ba = new TextEncoder().encode(a);
  const bb = new TextEncoder().encode(b);
  if (ba.length !== bb.length) return false;
  let diff = 0;
  for (let i = 0; i < ba.length; i++) diff |= ba[i] ^ bb[i];
  return diff === 0;
}

function normalizeUsername(raw) {
  return String(raw || '').trim().toLowerCase();
}

function sanitizeDevice(raw) {
  return String(raw || '').trim().slice(0, 80) || 'PickFlow 设备';
}

async function readJson(request, maxBytes = 64 * 1024) {
  const len = Number(request.headers.get('content-length') || 0);
  if (len > maxBytes) {
    throw Object.assign(new Error('请求体过大'), { status: 413 });
  }
  const text = await request.text();
  if (text.length > maxBytes) {
    throw Object.assign(new Error('请求体过大'), { status: 413 });
  }
  try {
    return JSON.parse(text || '{}');
  } catch {
    throw Object.assign(new Error('JSON 格式不正确'), { status: 400 });
  }
}

async function checkRateLimit(env, key) {
  const now = nowSec();
  const row = await env.DB.prepare('SELECT count, window_start FROM auth_attempts WHERE key = ?')
    .bind(key)
    .first();
  if (!row || now - row.window_start >= RATE_WINDOW_SEC) {
    await env.DB.prepare(
      'INSERT INTO auth_attempts (key, count, window_start) VALUES (?, 1, ?) ' +
        'ON CONFLICT(key) DO UPDATE SET count = 1, window_start = excluded.window_start'
    )
      .bind(key, now)
      .run();
    return true;
  }
  if (row.count >= RATE_MAX_ATTEMPTS) return false;
  await env.DB.prepare('UPDATE auth_attempts SET count = count + 1 WHERE key = ?').bind(key).run();
  return true;
}

async function clearRateLimit(env, key) {
  await env.DB.prepare('DELETE FROM auth_attempts WHERE key = ?').bind(key).run();
}

async function authenticate(request, env) {
  const auth = request.headers.get('authorization') || '';
  if (!auth.startsWith('Bearer ')) return null;
  const token = auth.slice(7).trim();
  if (token.length < 24 || token.length > 128) return null;
  const tokenHash = await sha256Hex(token);
  const now = nowSec();
  const row = await env.DB.prepare(
    `SELECT s.token_hash, s.user_id, s.device_name, s.expires_at, u.username, u.kdf_salt, u.kdf_iters
       FROM sessions s
       JOIN users u ON u.id = s.user_id
      WHERE s.token_hash = ?`
  )
    .bind(tokenHash)
    .first();
  if (!row) return null;
  if (row.expires_at <= now) {
    await env.DB.prepare('DELETE FROM sessions WHERE token_hash = ?').bind(tokenHash).run();
    return null;
  }
  await env.DB.prepare('UPDATE sessions SET last_used_at = ? WHERE token_hash = ?')
    .bind(now, tokenHash)
    .run();
  return row;
}

async function issueSession(env, userId, deviceName) {
  const token = bytesToHex(randomBytes(32));
  const tokenHash = await sha256Hex(token);
  const now = nowSec();
  await env.DB.prepare('DELETE FROM sessions WHERE expires_at <= ?').bind(now).run();
  await env.DB.prepare(
    'INSERT INTO sessions (token_hash, user_id, device_name, created_at, last_used_at, expires_at) VALUES (?, ?, ?, ?, ?, ?)'
  )
    .bind(tokenHash, userId, deviceName, now, now, now + SESSION_TTL_SEC)
    .run();
  return token;
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const path = url.pathname.replace(/\/+$/, '') || '/';
    const method = request.method.toUpperCase();
    const clientIp = request.headers.get('cf-connecting-ip') || 'unknown';

    try {
      if (method === 'GET' && (path === '/' || path === '/health')) {
        return json({
          service: 'pickflow-sync',
          status: 'ok',
          invite_required: Boolean((env.INVITE_CODE || '').trim()),
          max_vault_bytes: MAX_VAULT_BYTES,
        });
      }

      if (method === 'POST' && path === '/api/auth/salt') {
        const body = await readJson(request);
        const username = normalizeUsername(body.username);
        if (!USERNAME_RE.test(username)) {
          return errJson('账号名需为 3~48 位字母、数字或 . _ @ -', 400);
        }
        const row = await env.DB.prepare('SELECT kdf_salt, kdf_iters FROM users WHERE username = ?')
          .bind(username)
          .first();
        if (row) {
          return json({ kdf_salt: row.kdf_salt, kdf_iters: row.kdf_iters });
        }
        return json({ kdf_salt: await fakeSaltFor(username, env), kdf_iters: 200000 });
      }

      if (method === 'POST' && path === '/api/auth/register') {
        if (!(await checkRateLimit(env, `reg:${clientIp}`))) {
          return errJson('操作太频繁，请 5 分钟后再试', 429);
        }
        const body = await readJson(request);
        const requiredInvite = (env.INVITE_CODE || '').trim();
        if (requiredInvite) {
          const gotInvite = String(body.invite_code || '').trim();
          if (!timingSafeEqualStr(gotInvite, requiredInvite)) {
            return errJson('邀请码不正确（这是私人同步服务，请填写部署时设置的邀请码）', 403);
          }
        }
        const username = normalizeUsername(body.username);
        if (!USERNAME_RE.test(username)) {
          return errJson('账号名需为 3~48 位字母、数字或 . _ @ -', 400);
        }
        const kdfSalt = String(body.kdf_salt || '');
        const kdfIters = Number(body.kdf_iters || 200000);
        const authKey = String(body.auth_key || '');
        if (kdfSalt.length < 16 || kdfSalt.length > 64 || authKey.length < 32 || authKey.length > 128) {
          return errJson('认证参数不完整', 400);
        }
        if (!Number.isInteger(kdfIters) || kdfIters < 100000 || kdfIters > 1000000) {
          return errJson('密钥派生迭代次数不在安全范围内', 400);
        }
        const exists = await env.DB.prepare('SELECT id FROM users WHERE username = ?')
          .bind(username)
          .first();
        if (exists) {
          return errJson('该账号名已被注册，请直接登录或换一个名字', 409);
        }

        const userId = crypto.randomUUID();
        const serverSalt = bytesToB64(randomBytes(16));
        const verifierHash = await pbkdf2B64(authKey, serverSalt, SERVER_KDF_ITERS);
        const now = nowSec();
        await env.DB.prepare(
          'INSERT INTO users (id, username, kdf_salt, kdf_iters, server_salt, verifier_hash, created_at, updated_at) ' +
            'VALUES (?, ?, ?, ?, ?, ?, ?, ?)'
        )
          .bind(userId, username, kdfSalt, kdfIters, serverSalt, verifierHash, now, now)
          .run();

        const deviceName = sanitizeDevice(body.device_name);
        const token = await issueSession(env, userId, deviceName);
        return json({
          token,
          username,
          vault_version: 0,
          vault_updated_at: 0,
        }, 201);
      }

      if (method === 'POST' && path === '/api/auth/login') {
        const body = await readJson(request);
        const username = normalizeUsername(body.username);
        const rlKey = `login:${clientIp}:${username}`;
        if (!(await checkRateLimit(env, rlKey))) {
          return errJson('登录尝试次数过多，请 5 分钟后再试', 429);
        }
        const authKey = String(body.auth_key || '');
        if (!USERNAME_RE.test(username) || authKey.length < 32 || authKey.length > 128) {
          return errJson('账号或密码不正确', 401);
        }
        const user = await env.DB.prepare(
          'SELECT id, username, server_salt, verifier_hash FROM users WHERE username = ?'
        )
          .bind(username)
          .first();
        if (!user) {
          return errJson('账号或密码不正确', 401);
        }
        const candidate = await pbkdf2B64(authKey, user.server_salt, SERVER_KDF_ITERS);
        if (!timingSafeEqualStr(candidate, user.verifier_hash)) {
          return errJson('账号或密码不正确', 401);
        }
        await clearRateLimit(env, rlKey);
        const deviceName = sanitizeDevice(body.device_name);
        const token = await issueSession(env, user.id, deviceName);
        const vault = await env.DB.prepare('SELECT version, updated_at FROM vaults WHERE user_id = ?')
          .bind(user.id)
          .first();
        return json({
          token,
          username: user.username,
          vault_version: vault ? vault.version : 0,
          vault_updated_at: vault ? vault.updated_at : 0,
        });
      }

      // 以下接口需要登录态
      const session = await authenticate(request, env);
      if (!session) {
        return errJson('登录已失效，请重新登录拾光账号', 401);
      }

      if (method === 'POST' && path === '/api/auth/logout') {
        await env.DB.prepare('DELETE FROM sessions WHERE token_hash = ?')
          .bind(session.token_hash)
          .run();
        return json({ ok: true });
      }

      if (method === 'GET' && path === '/api/auth/me') {
        const countRow = await env.DB.prepare(
          'SELECT COUNT(*) AS cnt FROM sessions WHERE user_id = ? AND expires_at > ?'
        )
          .bind(session.user_id, nowSec())
          .first();
        const vault = await env.DB.prepare(
          'SELECT version, updated_at, device_name, LENGTH(ciphertext) AS bytes FROM vaults WHERE user_id = ?'
        )
          .bind(session.user_id)
          .first();
        return json({
          username: session.username,
          device_name: session.device_name,
          device_count: countRow ? countRow.cnt : 1,
          vault_version: vault ? vault.version : 0,
          vault_updated_at: vault ? vault.updated_at : 0,
          vault_device: vault ? vault.device_name : '',
          vault_bytes: vault ? vault.bytes : 0,
        });
      }

      if (method === 'GET' && path === '/api/vault') {
        const vault = await env.DB.prepare(
          'SELECT version, iv, ciphertext, device_name, updated_at FROM vaults WHERE user_id = ?'
        )
          .bind(session.user_id)
          .first();
        if (!vault) {
          return json({ version: 0, iv: '', ciphertext: '', device_name: '', updated_at: 0 });
        }
        return json(vault);
      }

      if (method === 'PUT' && path === '/api/vault') {
        const body = await readJson(request, MAX_VAULT_BYTES + 4096);
        const iv = String(body.iv || '');
        const ciphertext = String(body.ciphertext || '');
        const baseVersion = Number(body.base_version || 0);
        const deviceName = sanitizeDevice(body.device_name || session.device_name);
        if (iv.length < 12 || iv.length > 64 || !ciphertext || ciphertext.length > MAX_VAULT_BYTES) {
          return errJson('同步数据包格式无效或超过 4 MB 上限', 400);
        }
        const cur = await env.DB.prepare(
          'SELECT version, iv, ciphertext, device_name, updated_at FROM vaults WHERE user_id = ?'
        )
          .bind(session.user_id)
          .first();
        const curVer = cur ? cur.version : 0;
        if (baseVersion !== curVer) {
          return errJson('云端已有更新的同步版本，请先合并再上传', 409, {
            vault: cur || { version: 0, iv: '', ciphertext: '', device_name: '', updated_at: 0 },
          });
        }
        const nextVer = curVer + 1;
        const now = nowSec();
        if (!cur) {
          await env.DB.prepare(
            'INSERT INTO vaults (user_id, version, iv, ciphertext, device_name, updated_at) VALUES (?, ?, ?, ?, ?, ?)'
          )
            .bind(session.user_id, nextVer, iv, ciphertext, deviceName, now)
            .run();
        } else {
          const res = await env.DB.prepare(
            'UPDATE vaults SET version = ?, iv = ?, ciphertext = ?, device_name = ?, updated_at = ? ' +
              'WHERE user_id = ? AND version = ?'
          )
            .bind(nextVer, iv, ciphertext, deviceName, now, session.user_id, curVer)
            .run();
          if (!res.meta || res.meta.changes === 0) {
            const latest = await env.DB.prepare(
              'SELECT version, iv, ciphertext, device_name, updated_at FROM vaults WHERE user_id = ?'
            )
              .bind(session.user_id)
              .first();
            return errJson('云端同步发生并发冲突，请重试合并', 409, { vault: latest });
          }
        }
        return json({ version: nextVer, updated_at: now, device_name: deviceName });
      }

      if (method === 'DELETE' && path === '/api/vault') {
        await env.DB.prepare('DELETE FROM vaults WHERE user_id = ?').bind(session.user_id).run();
        return json({ ok: true });
      }

      return errJson('接口不存在', 404);
    } catch (e) {
      const status = e && e.status ? e.status : 500;
      const message = status >= 500 ? '云同步服务内部错误，请稍后重试' : e.message || '请求错误';
      return errJson(message, status);
    }
  },
};
