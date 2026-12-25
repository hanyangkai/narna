# Hướng dẫn gắn Sign in with Google / GitHub (narna.org)

Sau bước này, trang đăng nhập hiện nút **Continue with Google** (và GitHub nếu bạn gắn).  
**Không gửi Client Secret vào chat** — chỉ dán vào file `.env` trên VPS.

Redirect URI bắt buộc (copy đúng, không thêm dấu `/` cuối):

| Provider | Authorized redirect URI |
|----------|-------------------------|
| Google | `https://api.narna.org/v1/auth/oauth/google/callback` (sign-in and Gmail, Drive, Calendar, Docs, Sheets) |
| GitHub | `https://api.narna.org/v1/auth/oauth/github/callback` |

---

## A. Google (bắt buộc nếu muốn Sign in with Google)

### 1. Mở Google Cloud Console

1. Vào https://console.cloud.google.com/  
2. Đăng nhập bằng tài khoản Google của bạn (owner NARNA).  
3. Trên thanh trên, chọn hoặc **tạo project** (ví dụ tên `narna`).

### 2. Cấu hình màn hình đồng ý (OAuth consent screen) — làm một lần

1. Menu **APIs & Services** → **OAuth consent screen**  
   (hoặc https://console.cloud.google.com/apis/credentials/consent ).  
2. User type: chọn **External** → **Create**.  
3. App name: `NARNA`  
4. User support email: email của bạn  
5. Developer contact: email của bạn  
6. **Save and Continue** qua Scopes (không cần thêm scope lạ — mặc định `email`/`profile`/`openid` là đủ cho đăng nhập).  
7. Test users (nếu app đang ở chế độ Testing): thêm email Google bạn sẽ dùng để thử đăng nhập.  
8. **Save and Continue** → **Back to Dashboard**.

### 3. Tạo OAuth Client ID

1. **APIs & Services** → **Credentials** → **+ Create credentials** → **OAuth client ID**.  
2. Application type: **Web application**.  
3. Name: `NARNA web login`.  
4. **Authorized JavaScript origins** → Add URI:
   - `https://narna.org`
   - `https://api.narna.org`  
5. **Authorized redirect URIs** → Add URI (đúng một dòng này):
   - `https://api.narna.org/v1/auth/oauth/google/callback`  
6. **Create**.  
7. Cửa sổ hiện **Client ID** và **Client secret**.  
   - Copy cả hai vào chỗ an toàn (password manager).  
   - Client secret chỉ hiện đủ một lần lúc tạo (hoặc Reset secret sau).

Nếu bạn **đã có** client Google cho Universal Connect (Gmail/Drive): mở client đó → thêm cùng redirect URI ở trên → dùng lại cặp `NARNA_GOOGLE_CLIENT_ID` / `SECRET` hiện có. Không cần tạo client thứ hai.

---

## B. GitHub (tuỳ chọn)

1. GitHub → avatar → **Settings** → **Developer settings** → **OAuth Apps**  
   → https://github.com/settings/developers  
2. **New OAuth App**.  
3. Application name: `NARNA`  
4. Homepage URL: `https://narna.org`  
5. Authorization callback URL:  
   `https://api.narna.org/v1/auth/oauth/github/callback`  
6. **Register application**.  
7. Copy **Client ID**.  
8. **Generate a new client secret** → copy secret ngay.

---

## C. Gắn secret (chọn 1 cách)

### Cách 1 — GitHub Actions secrets (khuyên dùng, agent gắn giúp sau khi bạn dán)

1. Mở https://github.com/hanyangkai/narna/settings/secrets/actions  
2. **New repository secret** — tạo đúng tên:

| Name | Value |
|------|--------|
| `NARNA_CLIENT_ID` | Client ID từ GitHub OAuth App (`Ov23…`) — **không** đặt tên `GITHUB_*` (Actions cấm) |
| `NARNA_CLIENT_SECRET` | Client secret từ GitHub OAuth App |
| `NARNA_GOOGLE_CLIENT_ID` | (nếu có) Client ID Google |
| `NARNA_GOOGLE_CLIENT_SECRET` | (nếu có) Client secret Google |

3. Báo agent hoặc push/deploy lại. Workflow `Deploy VPS` sẽ đưa secret vào container (không in ra log).

### Cách 2 — SSH vào VPS sửa `.env`

```bash
nano /opt/narna/web/deploy/selfhost/.env
```

Thêm:

```bash
NARNA_GOOGLE_CLIENT_ID=xxxxx.apps.googleusercontent.com
NARNA_GOOGLE_CLIENT_SECRET=GOCSPX-xxxxx
NARNA_CLIENT_ID=Ov23...
NARNA_CLIENT_SECRET=...
```

Rồi:

```bash
cd /opt/narna/web/deploy/selfhost
docker compose -f docker-compose.vps.yml up -d --force-recreate api
```

---

## D. Kiểm tra đã gắn đúng

Trên máy bạn (hoặc trình duyệt):

```bash
curl -sS https://api.narna.org/v1/auth/config | python3 -m json.tool
```

Trong `socialProviders`, Google (và GitHub nếu gắn) phải `"available": true`.

Rồi mở https://narna.org/account — phải thấy nút **Continue with Google**.

---

## Lỗi thường gặp

| Hiện tượng | Cách xử lý |
|------------|------------|
| Nút không hiện | `available: false` → thiếu secret trong `.env` hoặc chưa recreate `api` |
| `redirect_uri_mismatch` trên Google | Redirect URI trên Console phải **khớp từng ký tự** với bảng trên |
| Google: app chưa verified / blocked | Thêm email thử vào **Test users** trên consent screen, hoặc publish app |
| GitHub: bad verification | Callback URL trên OAuth App phải đúng URL GitHub ở trên |

---

## Liên hệ nội bộ

Deploy CI **không** ghi đè file `.env`. Chỉ người có SSH VPS mới gắn được secret.  
Sau khi gắn xong, báo agent để smoke-test đăng nhập.
