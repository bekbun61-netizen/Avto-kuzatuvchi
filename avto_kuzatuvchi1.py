#!/usr/bin/env python3
"""Ochiq Telegram avto-kanallarni kuzatadi va mos e'lonlarni sizning botingiz orqali yuboradi."""
import html, json, os, re, sys, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone

DEFAULT_CHANNELS = ["Kobalt_kobilt_cobilt", "andijon_avto_gm", "Fayzlivodiybozor", "Andijonavtobozor1"]

def load_channels():
    """Kanallar kanallar.txt faylidan o'qiladi (har qatorda bittadan)."""
    try:
        names = []
        for line in open("kanallar.txt", encoding="utf-8"):
            line = line.split("#")[0].strip()
            line = re.sub(r"^(?:https?://)?(?:t\.me/)?(?:s/)?@?", "", line).strip("/ ")
            if line:
                names.append(line)
        return names or DEFAULT_CHANNELS
    except FileNotFoundError:
        return DEFAULT_CHANNELS
MIN_USD, MAX_USD = 5000, 10000                              # narx oralig'i, dollarda
RATE = float(os.environ.get("USD_RATE", "12000"))           # 1 dollar = necha so'm (kerak bo'lsa o'zgartiring)
INCLUDE_NO_PRICE = os.environ.get("INCLUDE_NO_PRICE", "1") == "1"   # narxi yozilmagan e'lonlar ham kelsinmi
STATE = "state.json"

MODELS = {
    "Cobalt": r"(?:cobalt|kobalt|kobilt|cobilt|cobolt|kobolt|kabalt|cabalt|кобальт|кобалт|кобилт|кобольт|кабалт)",
    "Nexia 3": r"(?:nexia|neksia|neksiya|nexiya|nexsiya|neksa|nexa|нексия|нексиа|нэксия|некся|некси)\s*-?\s*(?:3|r3|р3)(?!\d)",
    "Spark": r"(?:spark|sparc|спарк|спорк)",
}
SKIP = re.compile(r"ehtiyot\s*qism|zapchast|запчаст|\bdisk|диск|akkumulyator|аккумулятор|magnitola|magitafon|magnitafon|магнитола|bamper|bampfer|\bfara\b|фара\b|arenda|аренда|ijaraga|sotib\s*olaman|куплю", re.I)

def num(s):
    s = s.strip()
    if re.fullmatch(r"\d{1,3}(?:[ .,]\d{3})+", s):
        return float(re.sub(r"[ .,]", "", s))
    return float(s.replace(",", ".").replace(" ", ""))

def prices_usd(text):
    t = text.lower().replace("\xa0", " ")
    n = r"(?<!\d)(\d{1,3}(?:[ .,]\d{3})+|\d+(?:[.,]\d+)?)"
    out = []
    for m in re.finditer(n + r"\s*(ming|мин|тыс|k)?\s*(?:\$|usd|dollar|доллар|у\.?\s?е\b|ye\b)", t):
        out.append(num(m.group(1)) * (1000 if m.group(2) else 1))
    for m in re.finditer(r"\$\s*" + n, t):
        out.append(num(m.group(1)))
    for m in re.finditer(n + r"\s*(?:mln|млн|million|миллион)", t):
        out.append(num(m.group(1)) * 1e6 / RATE)
    for m in re.finditer(r"(?<!\d)(\d{1,3}(?:[ .,]\d{3}){2,})\s*(?:so'?m|сум|сўм|sum)", t):
        out.append(num(m.group(1)) / RATE)
    return [round(p) for p in out if p >= 1500]

def match(text):
    if SKIP.search(text):
        return None
    models = [name for name, rx in MODELS.items() if re.search(rx, text, re.I)]
    if not models:
        return None
    pr = prices_usd(text)
    if not pr:
        return (models, None) if INCLUDE_NO_PRICE else None
    ok = [p for p in pr if MIN_USD <= p <= MAX_USD]
    return (models, ok[0]) if ok else None

def fetch(ch):
    req = urllib.request.Request(f"https://t.me/s/{ch}", headers={"User-Agent": "Mozilla/5.0"})
    return urllib.request.urlopen(req, timeout=30).read().decode("utf-8", "replace")

def parse(page):
    posts = []
    for chunk in page.split('data-post="')[1:]:
        m = re.match(r"([\w]+)/(\d+)\"", chunk)
        if not m:
            continue
        tm = re.search(r'class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>', chunk, re.S)
        text = ""
        if tm:
            text = re.sub(r"<br\s*/?>", "\n", tm.group(1))
            text = html.unescape(re.sub(r"<[^>]+>", "", text)).strip()
        posts.append((int(m.group(2)), text))
    return sorted(posts)

def send(token, chat, text):
    data = urllib.parse.urlencode({"chat_id": chat, "text": text}).encode()
    urllib.request.urlopen(f"https://api.telegram.org/bot{token}/sendMessage", data, timeout=30).read()

def main():
    token, chat = os.environ.get("BOT_TOKEN"), os.environ.get("CHAT_ID")
    if not token or not chat:
        sys.exit("BOT_TOKEN va CHAT_ID sozlanmagan")
    state = json.load(open(STATE)) if os.path.exists(STATE) else {}
    first_run = not state
    daily = state.get("_kunlik", {"soni": 0, "yuborilgan": ""})
    bad = []
    for ch in load_channels():
        try:
            posts = parse(fetch(ch))
        except Exception as e:
            print(f"{ch}: o'qib bo'lmadi: {e}")
            bad.append(ch)
            continue
        if not posts:
            print(f"{ch}: postlar topilmadi (kanal ochiq emasmi?)")
            bad.append(ch)
            continue
        last = state.get(ch, posts[-1][0] if first_run or ch not in state else 0)
        sent_ok = True
        for pid, text in posts:
            if pid <= last or not text:
                continue
            r = match(text)
            if r:
                models, price = r
                head = f"{', '.join(models)} | " + (f"~{price}$" if price else "narx yozilmagan")
                try:
                    send(token, chat, f"{head}\nhttps://t.me/{ch}/{pid}\n\n{text[:700]}")
                    daily["soni"] += 1
                except Exception as e:
                    print(f"yuborib bo'lmadi: {e}")
                    sent_ok = False
                    break
            last = pid
        state[ch] = last if sent_ok else state.get(ch, last)
    now = datetime.now(timezone.utc) + timedelta(hours=5)   # Toshkent vaqti
    today = now.strftime("%Y-%m-%d")
    if now.hour >= 8 and daily.get("yuborilgan") != today:
        msg = (f"Kunlik hisobot: so'nggi 24 soatda {daily['soni']} ta mos e'lon yuborildi." if daily["soni"]
               else "Kunlik hisobot: mos e'lon chiqmadi, bot ishlayapti.")
        if bad:
            msg += "\nO'qib bo'lmagan kanallar: " + ", ".join(bad)
        try:
            send(token, chat, msg)
            daily = {"soni": 0, "yuborilgan": today}
        except Exception as e:
            print(f"hisobot yuborilmadi: {e}")
    state["_kunlik"] = daily
    if first_run:
        try:
            send(token, chat, "Avto-kuzatuvchi ishga tushdi. Endi yangi mos e'lonlar shu yerga keladi.")
        except Exception as e:
            print(f"boshlang'ich xabar yuborilmadi: {e}")
    json.dump(state, open(STATE, "w"), indent=1)

if __name__ == "__main__":
    main()
