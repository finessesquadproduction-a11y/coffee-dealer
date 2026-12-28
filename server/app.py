"""Приём заявок с формы coffeedealer.bar. Только стандартная библиотека Python.

Каждая заявка сначала записывается в файл на сервере, потом уходит в Telegram,
поэтому при сбое Telegram она не теряется.
Настройки (переменные окружения): TG_TOKEN, TG_CHAT, REQUESTS_FILE.
"""
import json
import os
import re
import sys
import threading
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BARS = [("Кофе", 400), ("Коктейли", 700), ("Лимонады", 400), ("Zero proof", 700), ("Милкшейки", 700)]
WAYS = {"Instagram", "Telegram", "WhatsApp", "Max"}
MIN_SUM, MIN_COUNT, MAX_COUNT = 40000, 100, 1000
FILE = os.environ.get("REQUESTS_FILE", "/var/lib/coffeedealer/requests.jsonl")
LOCK = threading.Lock()


def text(data, key, limit):
    value = data.get(key)
    value = value if isinstance(value, str) else ""
    return re.sub(r"[\x00-\x1f\x7f]", " ", value)[:limit].strip()


def parse(data):
    """Текст сообщения или None, если заявка заполнена неверно."""
    name, contact = text(data, "name", 100), text(data, "contact", 100)
    way, date, comment = text(data, "way", 20), text(data, "date", 10), text(data, "comment", 200)
    counts = data.get("counts")
    if not isinstance(counts, list) or len(counts) != len(BARS) or any(type(n) is not int for n in counts):
        return None
    counts = [max(0, min(MAX_COUNT + 100, n)) for n in counts]
    if not name or not contact or way not in WAYS or sum(counts) < MIN_COUNT:
        return None
    if date:
        try:
            date = datetime.strptime(date, "%Y-%m-%d").strftime("%d.%m.%Y")
        except ValueError:
            return None
    drinks = [f"{t}: {'больше 1000' if n > MAX_COUNT else n}" for (t, _), n in zip(BARS, counts) if n]
    total = max(MIN_SUM, sum(n * price for (_, price), n in zip(BARS, counts)))
    price = "обсудить лично" if max(counts) > MAX_COUNT else f"{total:,} ₽".replace(",", " ")
    lines = ["Новая заявка с coffeedealer.bar", "", f"Имя: {name}", f"Связь: {way}, {contact}",
             f"Дата: {date or 'пока неизвестна'}", "", *drinks, f"Сумма: {price}"]
    if comment:
        lines += ["", f"Комментарий: {comment}"]
    return "\n".join(lines)


def save(message):
    row = json.dumps({"time": datetime.now(timezone.utc).isoformat(timespec="seconds"), "text": message}, ensure_ascii=False)
    with LOCK, open(FILE, "a", encoding="utf-8") as f:
        f.write(row + "\n")


def notify(message):
    token, chat = os.environ.get("TG_TOKEN"), os.environ.get("TG_CHAT")
    if not token or not chat:
        print("Telegram не настроен, заявка только в файле", file=sys.stderr)
        return
    body = urllib.parse.urlencode({"chat_id": chat, "text": message}).encode()
    try:
        urllib.request.urlopen(f"https://api.telegram.org/bot{token}/sendMessage", body, timeout=10).close()
    except Exception as e:  # адрес с токеном в журнал не пишем
        print("Telegram не принял заявку:", type(e).__name__, getattr(e, "code", ""), file=sys.stderr)


class Handler(BaseHTTPRequestHandler):
    timeout = 15

    def answer(self, code, ok):
        body = json.dumps({"ok": ok}).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        try:
            size = int(self.headers.get("Content-Length", 0))
            data = json.loads(self.rfile.read(size)) if 0 < size <= 10000 else None
        except ValueError:
            data = None
        if not isinstance(data, dict):
            return self.answer(400, False)
        if data.get("website"):  # скрытое поле заполняют только боты
            return self.answer(200, True)
        message = parse(data)
        if message is None:
            return self.answer(422, False)
        try:
            save(message)
        except OSError as e:
            print("Не записал заявку:", e, file=sys.stderr)
            return self.answer(500, False)
        threading.Thread(target=notify, args=(message,)).start()
        self.answer(200, True)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", int(os.environ.get("PORT", 9341))), Handler).serve_forever()
