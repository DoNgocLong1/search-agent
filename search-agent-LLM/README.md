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
