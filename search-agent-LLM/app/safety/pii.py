"""Che thông tin cá nhân trước khi gửi cho LLM hoặc ghi log."""
import re

PATTERNS = {
    "EMAIL": re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"),
    "CCCD": re.compile(r"\b\d{12}\b"),
    "PHONE": re.compile(r"(?<!\d)(?:\+84|0)\d{9}(?!\d)"),
}


URL = re.compile(r"https?://\S+")


def _mask(text: str) -> str:
    for label, pattern in PATTERNS.items():
        text = pattern.sub(f"[{label}]", text)
    return text


def mask_pii(text: str) -> str:
    """Giữ nguyên URL (số trong link dễ bị nhận nhầm là SĐT/CCCD làm hỏng link)."""
    out, last = [], 0
    for m in URL.finditer(text):
        out += [_mask(text[last : m.start()]), m.group()]
        last = m.end()
    return "".join(out) + _mask(text[last:])
