"""قراءة الصور بنموذج ذكاء اصطناعي (اختياري): Gemini (مجاني بحصة) أو Claude.

المزوّد يُختار من المفاتيح الموجودة في البيئة:
- GEMINI_API_KEY (أو GOOGLE_API_KEY): Google Gemini – له طبقة مجانية من Google AI Studio.
- ANTHROPIC_API_KEY: Claude.
إن وُجد الاثنان فالأولوية لـ Gemini (المجاني). لا مفتاح = لا قراءة ذكية، ويعمل التطبيق بالاختيار اليدوي.
"""
import base64
import json
import os
import re
import urllib.request
from typing import Optional


def provider() -> Optional[str]:
    if os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"):
        return "gemini"
    if os.environ.get("ANTHROPIC_API_KEY"):
        return "claude"
    return None


def available() -> bool:
    return provider() is not None


def provider_label() -> str:
    return {"gemini": "Gemini", "claude": "Claude"}.get(provider() or "", "")


def _gemini(img: bytes, mime: str, prompt: str) -> str:
    key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    model = os.environ.get("SAHMA_GEMINI_MODEL", "gemini-2.5-flash")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    body = json.dumps({
        "contents": [{"parts": [
            {"inline_data": {"mime_type": mime, "data": base64.b64encode(img).decode()}},
            {"text": prompt},
        ]}],
        "generationConfig": {"temperature": 0, "responseMimeType": "application/json"},
    }).encode()
    req = urllib.request.Request(url, body, {"Content-Type": "application/json", "x-goog-api-key": key})
    with urllib.request.urlopen(req, timeout=90) as r:
        data = json.loads(r.read().decode())
    return "".join(p.get("text", "") for p in data["candidates"][0]["content"]["parts"])


def _claude(img: bytes, mime: str, prompt: str) -> str:
    import anthropic

    msg = anthropic.Anthropic().messages.create(
        model=os.environ.get("SAHMA_VISION_MODEL", "claude-opus-5-5"),
        max_tokens=2000,
        messages=[{"role": "user", "content": [
            {"type": "image", "source": {"type": "base64", "media_type": mime, "data": base64.standard_b64encode(img).decode()}},
            {"type": "text", "text": prompt},
        ]}],
    )
    return "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")


def ask_json(img: bytes, prompt: str, mime: str = "image/png") -> dict:
    """يرسل صورة وسؤالًا ويرجع كائن JSON ({} عند أي فشل)."""
    p = provider()
    if not p:
        return {}
    try:
        txt = _gemini(img, mime, prompt) if p == "gemini" else _claude(img, mime, prompt)
        m = re.search(r"\{.*\}", txt, re.S)
        return json.loads(m.group(0)) if m else {}
    except Exception:  # noqa: BLE001
        return {}
