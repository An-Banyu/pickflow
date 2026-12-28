# 拾光下载（PickFlow）端到端加密云同步后端

基于 **Cloudflare Workers + D1** 免费额度运行的私人零知识云同步服务，用于电脑版与手机版安全共享网站 Cookie、网盘登录态、Telegram API 凭证与常用设置。

## 安全机制（零知识 E2EE）
- 你的同步密码**永远不会发给服务器**。
- 客户端用 `PBKDF2-HMAC-SHA256`（20 万次迭代）从密码与随机盐派生主密钥，并拆分为两条独立密钥：
  - `auth_key`：仅用于向服务端证明身份（服务端再做二次独立加盐 PBKDF2 摘要后存储）。
  - `enc_key`：仅留在你的设备内存中，用于对同步数据包执行 `AES-256-GCM` 认证加密。
- 云端 D1 数据库仅保存密文，即便数据库泄露，也无法还原任何 Cookie、网盘凭证或密码。

## 5 分钟自建部署步骤
```bash
# 1. 创建 D1 数据库
wrangler d1 create pickflow-sync-db

# 2. 复制配置模板并填入上一步得到的 database_id
cp wrangler.toml.example wrangler.local.toml

# 3. 初始化表结构
wrangler d1 execute pickflow-sync-db --remote --file=schema.sql --config wrangler.local.toml

# 4. （强烈建议）设置私人邀请码，防止陌生人注册
wrangler secret put INVITE_CODE --config wrangler.local.toml

# 5. 发布上线
wrangler deploy --config wrangler.local.toml
```
部署成功后，在拾光下载电脑版与手机版的 **设置 → 拾光账号与云同步** 中填入你的 Worker 地址即可使用。
