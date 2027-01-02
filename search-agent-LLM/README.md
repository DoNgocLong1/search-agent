# search-agent-LLM

Backend FastAPI của chatbot tìm kiếm. Claude tự gọi tool `search` (Google/YouTube) và `summarize` (đọc và tóm tắt nội dung từ link), rồi trả lời kèm nguồn qua SSE.

## Yêu cầu

- Python 3.12
- [uv](https://docs.astral.sh/uv/)
- API key: Anthropic (bắt buộc), Serper (để tìm kiếm), YouTube Data API (không bắt buộc)

## Cài đặt

Tất cả lệnh chạy trong thư mục `search-agent-LLM`:

```bash
cd search-agent-LLM
uv sync
```

Tạo file `.env` từ mẫu rồi điền key:

```bash
cp .env.example .env        # PowerShell: Copy-Item .env.example .env
```

| Biến | Ý nghĩa |
|---|---|
| `ANTHROPIC_API_KEY` | Key gọi Claude (bắt buộc) |
| `MODEL` | Model Claude, vd. `claude-haiku-5-5` |
| `SERPER_API_KEY` | Key tìm kiếm Google qua Serper |
| `YOUTUBE_API_KEY` | Để trống thì tìm YouTube qua Serper |
| `FETCH_USER_AGENT` | User-Agent khi tải trang để tóm tắt. Nên kèm email liên hệ, vd. `ai-search-agent/0.1 (ten@congty.com)`, vì một số trang như Wikipedia chặn User-Agent không có thông tin liên hệ |

Chạy server không cần Qdrant. Qdrant chỉ dùng cho `ingest/` và `evals/`.

## Chạy server ở cổng 8001

```bash
uv run uvicorn app.main:app --host 0.0.0.0 --port 8001
```

Khi đang phát triển, thêm `--reload` để server tự khởi động lại mỗi khi sửa code:

```bash
uv run uvicorn app.main:app --host 0.0.0.0 --port 8001 --reload
```

Có thể dùng FastAPI CLI thay cho lệnh trên (`entrypoint` đã khai báo trong `pyproject.toml`):

```bash
uv run fastapi run --port 8001     # production, lắng nghe 0.0.0.0
uv run fastapi dev --port 8001     # dev, có reload, chỉ lắng nghe 127.0.0.1
```

`--host 0.0.0.0` cho phép máy khác trong mạng LAN truy cập. Chỉ dùng trên máy mình thì bỏ tham số này.

Trong VS Code có thể chạy bằng cấu hình debug trong `.vscode/launch.json` (F5). Cấu hình này cũng dùng cổng 8001.

### Kiểm tra

```bash
curl http://localhost:8001/health
# {"status":"ok"}
```

Tài liệu API: http://localhost:8001/docs

Hỏi thử. Câu trả lời trả về dạng stream SSE:

```bash
curl -N -X POST http://localhost:8001/ask \
  -H "Content-Type: application/json" \
  -d '{"question": "Tóm tắt bài này https://vnexpress.net/..."}'
```

### Lỗi thường gặp

- **Cổng 8001 đã bị chiếm:** tìm process đang dùng cổng rồi tắt nó.
  - PowerShell: `Get-NetTCPConnection -LocalPort 8001 -State Listen | Select-Object OwningProcess`
  - Git Bash: `netstat -ano | grep :8001`
- **`curl` trên PowerShell báo lỗi tham số:** dùng `curl.exe` thay cho `curl`, hoặc chạy lệnh trong Git Bash.

## HOT NEWS

Claude chạy theo lịch, tự tìm tin trên web rồi lưu bản tin qua MCP server. Phần này dùng tài khoản Claude, không dùng `ANTHROPIC_API_KEY`.

### Cài đặt

Cần PostgreSQL. Tạo user và database riêng (chạy `psql -U postgres`, đổi mật khẩu):

```sql
CREATE ROLE hotnews LOGIN PASSWORD 'mat_khau_cua_ban';
CREATE DATABASE hotnews OWNER hotnews;
```

Điền `.env`. Ký tự đặc biệt trong mật khẩu phải mã hóa kiểu URL, vd. `@` thành `%40`:

```
DATABASE_URL=postgresql://hotnews:mat_khau_cua_ban@localhost:5432/hotnews
```

Tạo bảng:

```bash
uv run alembic upgrade head
```

Claude tự bật MCP server khi cần (khai báo trong `config/mcp_hot_news.json`) và tắt khi xong. Server chạy qua stdio, không mở cổng mạng nên không cần token.

### MCP tools

| Tool | Việc làm |
|---|---|
| `get_recent_topics` | Trả giờ hiện tại, `run_date` và các tin đã đăng trong 48 giờ |
| `add_articles` | Mở từng link, lấy tiêu đề và ngày đăng từ trang báo, trả `id` hoặc lý do từ chối |
| `save_hot_topics` | Kiểm tra và lưu bản tin; có lỗi thì không lưu gì |

Server chỉ nhận link thuộc các báo trong `config/sources.yaml`, là trang bài viết và đăng trong 48 giờ.

### Tạo bản tin

Chạy một lượt trên Windows, mất khoảng 1-3 phút:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\hot_news.ps1
```

Script gửi `prompts/hot_news_agent_v1.md` cho Claude và chỉ cho phép tìm web cùng 3 tool trên. Nó bỏ qua biến môi trường `ANTHROPIC_API_KEY` để luôn dùng tài khoản Claude đang đăng nhập.

### RSS dự phòng

Khi Claude không tìm được tin, có thể nạp bài từ RSS bằng tay. Job này không được đặt lịch, và agent hiện chỉ dùng các bài do `add_articles` trả về:

```bash
uv run python -m app.jobs.collect_rss
```

## Chạy cùng Frontend

`search-agent-FE` gọi backend qua proxy `/api` → `http://localhost:8001` (xem `vite.config.ts`). Bật backend trước, sau đó chạy FE:

```bash
cd ../search-agent-FE
npm install
npm run dev        # http://localhost:5174
```

Backend chạy ở cổng khác thì đặt biến `VITE_API_TARGET`, vd. `VITE_API_TARGET=http://localhost:8000 npm run dev`.

## Test

```bash
uv run pytest
```

Test cần database bị bỏ qua nếu chưa đặt `TEST_DATABASE_URL`. Biến này phải trỏ tới một database riêng, vì các bảng HOT NEWS trong đó bị xóa và tạo lại mỗi lần chạy.
