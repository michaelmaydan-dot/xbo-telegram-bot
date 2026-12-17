"""
XBO.com Top 5 Tokens — Telegram Bot (GitHub Actions)
"""

import os
import json
import re
import math
import time
import requests
from datetime import datetime, timezone
from io import BytesIO
from dataclasses import dataclass, field

TELEGRAM_BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
TELEGRAM_CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]
TELEGRAM_THREAD_ID = os.environ.get("TELEGRAM_THREAD_ID")
XBO_COCKPIT_TOKEN = os.environ.get("XBO_COCKPIT_TOKEN", "")
XBO_SPOT_BASE = "https://www.xbo.com/platform/spot"
XBO_API_BASE = "https://api.xbo.com"
XBO_LOGO_CDN = "https://assets.xbo.com/token-icons/png"
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TEMPLATE_STORY = os.path.join(BASE_DIR, "template_story.jpg")
TEMPLATE_SQUARE = os.path.join(BASE_DIR, "template_square.jpg")
TEMPLATE_WIDE = os.path.join(BASE_DIR, "template_wide.jpg")
LOGOS_DIR = os.path.join(BASE_DIR, "logos")
FONT_BLACK = os.path.join(BASE_DIR, "fonts", "fonnts.com-Apertura_Black.otf")
FONT_MEDIUM = os.path.join(BASE_DIR, "fonts", "fonnts.com-Apertura_Medium.otf")
FONT_REGULAR = os.path.join(BASE_DIR, "fonts", "fonnts.com-Apertura_Regular.otf")
FONT_FALLBACK = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


@dataclass
class TokenData:
    symbol: str
    price: float
    daily_gain: float
    trading_volume: float
    market_cap: float
    logo_url: str = ""


def fetch_from_website() -> list[TokenData]:
    try:
        from selenium import webdriver
        from selenium.webdriver.chrome.options import Options
        from selenium.webdriver.common.by import By
    except ImportError:
        print("⚠️ Selenium не установлен")
        return []

    print("🌐 Открываем xbo.com/platform/home...")

    options = Options()
    options.add_argument("--headless")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--disable-gpu")
    options.add_argument("--window-size=1920,1080")
    options.add_argument(
        "user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    )

    try:
        driver = webdriver.Chrome(options=options)
    except Exception as e:
        print(f"⚠️ Chrome не запустился: {e}")
        return []

    tokens = []
    try:
        driver.get("https://www.xbo.com/platform/home")
        time.sleep(8)

        try:
            sort_buttons = driver.find_elements(By.XPATH, "//*[contains(text(), '24H changes') or contains(text(), '24H change')]")
            if sort_buttons:
                sort_buttons[0].click()
                time.sleep(2)
                print("  Кликнули на сортировку по 24H changes")
        except:
            pass

        rows_data = driver.execute_script(r"""
            const results = [];
            const rows = document.querySelectorAll('tr, [class*="row"], [class*="Row"], [class*="item"], [class*="Item"], [class*="coin"], [class*="Coin"]');
            for (const row of rows) {
                const text = row.textContent || '';
                const changeMatch = text.match(/[+-]?\d+\.?\d*%/);
                if (!changeMatch) continue;
                const change = parseFloat(changeMatch[0].replace('%', ''));
                if (isNaN(change) || change <= 0) continue;

                // Находим символ
                const symbolMatch = text.match(/^[^\d]*?\b([A-Z][A-Z0-9]{1,9})\b/);
                let symbol = symbolMatch ? symbolMatch[1] : '';
                const symbolEl = row.querySelector('[class*="symbol"], [class*="Symbol"], [class*="name"], [class*="Name"], [class*="ticker"], [class*="Ticker"]');
                if (symbolEl && !symbol) {
                    const symText = symbolEl.textContent.trim();
                    const symMatch = symText.match(/^([A-Z][A-Z0-9]{1,9})/);
                    if (symMatch) symbol = symMatch[1];
                }

                // Извлекаем числа только те, что перед $ или после $ или перед M/B/K
                // Пропускаем числа которые являются частью имени токена (SPX6900, 1INCH и т.д.)
                const allNumbers = [];
                const numRegex = /\$\s*(\d[\d,]*\.?\d*)\s*([BMK])?|(\d[\d,]*\.?\d+)\s*([BMK])|(\d[\d,]*\.\d+)/g;
                let match;
                while ((match = numRegex.exec(text)) !== null) {
                    const raw = match[1] || match[3] || match[5];
                    if (!raw) continue;
                    let num = parseFloat(raw.replace(/,/g, ''));
                    const suffix = match[2] || match[4];
                    if (suffix === 'B') num *= 1e9;
                    else if (suffix === 'M') num *= 1e6;
                    else if (suffix === 'K') num *= 1e3;
                    allNumbers.push(num);
                }

                if (symbol && allNumbers.length >= 1) {
                    results.push({symbol: symbol, change: change, numbers: allNumbers});
                }
            }
            return JSON.stringify(results);
        """)

        if rows_data:
            parsed = json.loads(rows_data)
            for row in parsed:
                sym = row.get("symbol", "")
                change = row.get("change", 0)
                nums = row.get("numbers", [])
                if not sym or change <= 0 or len(nums) < 1:
                    continue
                price = nums[0] if nums else 0
                remaining = []
                change_skipped = False
                for n in nums[1:]:
                    if not change_skipped and abs(n - change) < 0.5:
                        change_skipped = True
                        continue
                    remaining.append(n)
                volume = remaining[0] if len(remaining) > 0 else 0
                mcap = remaining[1] if len(remaining) > 1 else 0
                if price > 0:
                    tokens.append(TokenData(
                        symbol=sym, price=price, daily_gain=round(change, 2),
                        trading_volume=volume, market_cap=mcap))
    except Exception as e:
        print(f"  Ошибка Selenium: {e}")
    finally:
        driver.quit()

    if tokens:
        tokens.sort(key=lambda t: t.daily_gain, reverse=True)
        return tokens[:5]
    return []


def fetch_from_api() -> list[TokenData]:
    headers = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}
    try:
        url = f"{XBO_API_BASE}/trading-pairs/stats"
        print(f"📡 API: {url}")
        resp = requests.get(url, headers=headers, timeout=15)
        if resp.status_code != 200:
            return []
        data = resp.json()
        if not isinstance(data, list):
            return []

        tokens = []
        for item in data:
            try:
                if item.get("quoteCurrency", "").upper() != "USDT":
                    continue
                symbol = item.get("baseCurrency", "").upper()
                price = float(item.get("lastPrice", 0))
                change = float(item.get("priceChangePercent24H", 0))
                volume_usd = float(item.get("last24HTradeVolumeUsd", item.get("quoteVolume", 0)))
                if not symbol or price <= 0 or change <= 0:
                    continue
                tokens.append(TokenData(symbol=symbol, price=price, daily_gain=round(change, 2),
                                        trading_volume=volume_usd, market_cap=0))
            except (ValueError, TypeError):
                continue

        tokens = [t for t in tokens if t.trading_volume > 100]
        tokens.sort(key=lambda t: t.daily_gain, reverse=True)
        top_candidates = tokens[:20]
        if top_candidates:
            enrich_with_coingecko(top_candidates)
            liquid = [t for t in top_candidates if t.trading_volume >= 5_000_000]
            if len(liquid) >= 5:
                return liquid[:5]
            liquid = [t for t in top_candidates if t.trading_volume >= 1_000_000]
            if len(liquid) >= 5:
                return liquid[:5]
            return top_candidates[:5]
        return tokens[:5]
    except Exception as e:
        print(f"  API ошибка: {e}")
        return []


def enrich_with_coingecko(tokens: list[TokenData]):
    try:
        coins_list = requests.get("https://api.coingecko.com/api/v3/coins/list", timeout=15).json()
        sym_to_ids = {}
        for c in coins_list:
            s = c["symbol"].upper()
            sym_to_ids.setdefault(s, []).append(c["id"])

        all_ids = []
        for t in tokens:
            for cg_id in sym_to_ids.get(t.symbol, [])[:8]:
                all_ids.append(cg_id)
        if not all_ids:
            return

        resp = requests.get(
            f"https://api.coingecko.com/api/v3/coins/markets?vs_currency=usd&ids={','.join(all_ids[:250])}",
            timeout=15)
        if resp.status_code != 200:
            return

        market_data = resp.json()
        by_symbol = {}
        for coin in market_data:
            s = coin["symbol"].upper()
            by_symbol.setdefault(s, []).append(coin)

        for t in tokens:
            candidates = by_symbol.get(t.symbol, [])
            if not candidates or t.price <= 0:
                continue
            best, best_diff = None, float('inf')
            for c in candidates:
                cg_price = float(c.get("current_price") or 0)
                if cg_price <= 0:
                    continue
                diff = abs(math.log(cg_price / t.price))
                if diff < best_diff:
                    best_diff, best = diff, c
            if best and best_diff < 0.4:
                t.market_cap = float(best.get("market_cap") or 0)
                t.trading_volume = float(best.get("total_volume") or 0)
                if not t.logo_url:
                    t.logo_url = best.get("image") or ""
    except Exception as e:
        print(f"  CoinGecko ошибка: {e}")


def fetch_top5_tokens() -> list[TokenData]:
    tokens = fetch_from_website()
    if tokens and len(tokens) >= 5:
        print(f"✅ Данные со страницы ({len(tokens)} токенов)")
        enrich_with_coingecko(tokens)
        return tokens
    print("\n📡 Пробуем API...")
    tokens = fetch_from_api()
    if tokens:
        print(f"✅ Данные из API ({len(tokens)} токенов)")
        return tokens
    return []


def _load_font(path, size):
    from PIL import ImageFont
    try:
        return ImageFont.truetype(path, size)
    except OSError:
        try:
            return ImageFont.truetype(FONT_FALLBACK, size)
        except OSError:
            return ImageFont.load_default()


def _trim_transparent(img):
    if img.mode != "RGBA":
        return img
    bbox = img.getbbox()
    if bbox:
        return img.crop(bbox)
    return img


def _make_circular(logo, size):
    from PIL import Image, ImageDraw
    logo = _trim_transparent(logo)
    w, h = logo.size
    max_dim = max(w, h)
    square = Image.new("RGBA", (max_dim, max_dim), (0, 0, 0, 0))
    square.paste(logo, ((max_dim - w) // 2, (max_dim - h) // 2))
    square = square.resize((size, size), Image.LANCZOS)
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, size, size), fill=255)
    output = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    output.paste(square, (0, 0), mask)
    return output


def _create_text_logo(ticker, size):
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.ellipse((0, 0, size, size), fill=(120, 120, 130, 255))
    font = _load_font(FONT_BLACK, max(8, int(size * 0.3)))
    text = ticker if len(ticker) <= 5 else ticker[:4]
    bbox = draw.textbbox((0, 0), text, font=font)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    draw.text(((size - tw) // 2, (size - th) // 2 - bbox[1]),
              text, fill=(255, 255, 255, 255), font=font)
    return img


def _try_download_logo(url, size):
    from PIL import Image, UnidentifiedImageError
    try:
        r = requests.get(url, timeout=10, headers={"User-Agent": "Mozilla/5.0"})
        if r.status_code != 200:
            return None
        ctype = r.headers.get("content-type", "")
        if not ctype.startswith("image/"):
            return None
        logo = Image.open(BytesIO(r.content)).convert("RGBA")
        return _make_circular(logo, size)
    except (UnidentifiedImageError, OSError, requests.exceptions.RequestException):
        return None


def get_token_logo(token: TokenData, size: int):
    from PIL import Image
    local_path = os.path.join(LOGOS_DIR, f"{token.symbol}.png")
    if os.path.exists(local_path):
        try:
            logo = Image.open(local_path).convert("RGBA")
            print(f"  ✅ Лого {token.symbol}: logos/")
            return _make_circular(logo, size)
        except Exception as e:
            print(f"  ⚠️ logos/{token.symbol}.png не загрузилось: {e}")
    cdn_url = f"{XBO_LOGO_CDN}/{token.symbol}.png"
    cdn_logo = _try_download_logo(cdn_url, size)
    if cdn_logo:
        print(f"  ✅ Лого {token.symbol}: XBO CDN")
        return cdn_logo
    if token.logo_url:
        cg_logo = _try_download_logo(token.logo_url, size)
        if cg_logo:
            print(f"  ✅ Лого {token.symbol}: CoinGecko")
            return cg_logo
    print(f"  ℹ️ Лого {token.symbol} не найдено, серый круг")
    return _create_text_logo(token.symbol, size)


def _draw_centered(draw, x, y, text, font, fill):
    """Рисует текст по центру точки (x, y)."""
    bbox = draw.textbbox((0, 0), text, font=font)
    tw = bbox[2] - bbox[0]; th = bbox[3] - bbox[1]
    draw.text((x - tw // 2, y - th // 2 - bbox[1]), text, fill=fill, font=font)


def _draw_at_bottomleft(draw, x, y_bottom, text, font, fill):
    """Рисует текст так, чтобы его лево-низ совпал с (x, y_bottom)."""
    bbox = draw.textbbox((0, 0), text, font=font)
    th = bbox[3] - bbox[1]
    draw.text((x, y_bottom - th - bbox[1]), text, fill=fill, font=font)
    return bbox[2] - bbox[0]


def _draw_at_topleft(draw, x, y, text, font, fill):
    """Рисует текст так, чтобы его лево-верх совпал с (x, y)."""
    bbox = draw.textbbox((0, 0), text, font=font)
    draw.text((x - bbox[0], y - bbox[1]), text, fill=fill, font=font)
    return bbox[2] - bbox[0]


def _draw_vcenter(draw, x, cy, text, font, fill):
    """Рисует текст left-aligned по X, вертикально по центру cy."""
    bbox = draw.textbbox((0, 0), text, font=font)
    th = bbox[3] - bbox[1]
    draw.text((x - bbox[0], cy - th // 2 - bbox[1]), text, fill=fill, font=font)
    return bbox[2] - bbox[0]


def generate_image_story(tokens: list[TokenData]) -> BytesIO:
    """Story 1080x1920 для Instagram Stories."""
    from PIL import Image, ImageDraw

    img = Image.open(TEMPLATE_STORY).convert("RGBA")
    draw = ImageDraw.Draw(img)
    print(f"   📐 Story: {img.size[0]}x{img.size[1]}")

    # Figma coords (1080×1920). Designer specs: ticker 48 Bold, price 48 Regular, % 32 Bold
    f_badge = _load_font(FONT_BLACK, 32)
    f_ticker = _load_font(FONT_BLACK, 48)
    f_price = _load_font(FONT_REGULAR, 48)

    # Row card rects: X=80, W=920, H=120, Y=[598,748,898,1048,1198]
    CARD_X, CARD_W, CARD_H = 80, 920, 120
    CARD_Y = [598, 748, 898, 1048, 1198]
    # Logo 90×90 centered vertically in card, left-aligned
    LOGO_XY = [(120, 613), (120, 763), (120, 913), (120, 1063), (120, 1213)]
    LOGO_SIZE = 90
    # Text starts at X=240, vertically centered in card
    TEXT_X = 240
    # Pill 138×56, centered in pill
    PILL_CX = 891  # 822 + 138/2
    PILL_CY = [658, 808, 958, 1108, 1258]
    PRICE_GAP = 20

    for i, t in enumerate(tokens[:5]):
        lx, ly = LOGO_XY[i]
        logo = get_token_logo(t, LOGO_SIZE)
        img.paste(logo, (lx, ly), logo)
        # Center text vertically in card
        card_cy = CARD_Y[i] + CARD_H // 2
        tw = _draw_vcenter(draw, TEXT_X, card_cy, t.symbol, f_ticker, (255, 255, 255))
        _draw_vcenter(draw, TEXT_X + tw + PRICE_GAP, card_cy, f"${fmt_price(t.price)}", f_price, (180, 180, 200))
        _draw_centered(draw, PILL_CX, PILL_CY[i], f"{t.daily_gain:.2f}%", f_badge, (0, 0, 0))

    buf = BytesIO()
    img.convert("RGB").save(buf, format="JPEG", quality=92)
    buf.seek(0)
    return buf


def generate_image_square(tokens: list[TokenData]) -> BytesIO:
    """Square 1080x1080 для Instagram поста."""
    from PIL import Image, ImageDraw

    img = Image.open(TEMPLATE_SQUARE).convert("RGBA")
    draw = ImageDraw.Draw(img)
    print(f"   📐 Square: {img.size[0]}x{img.size[1]}")

    # Figma coords (1080×1080). Designer specs: ticker 48 Bold, price 48 Regular, % 32 Bold
    f_badge = _load_font(FONT_BLACK, 32)
    f_ticker = _load_font(FONT_BLACK, 48)
    f_price = _load_font(FONT_REGULAR, 48)

    # Row card rects: X=64, W=952, H=120, Y=[208,348,488,628,768]
    CARD_X, CARD_W, CARD_H = 64, 952, 120
    CARD_Y = [208, 348, 488, 628, 768]
    LOGO_XY = [(104, 223), (104, 363), (104, 503), (104, 643), (104, 783)]
    LOGO_SIZE = 90
    TEXT_X = 214
    PILL_CX = 907
    PILL_CY = [268, 408, 548, 688, 828]
    PRICE_GAP = 20

    for i, t in enumerate(tokens[:5]):
        lx, ly = LOGO_XY[i]
        logo = get_token_logo(t, LOGO_SIZE)
        img.paste(logo, (lx, ly), logo)
        card_cy = CARD_Y[i] + CARD_H // 2
        tw = _draw_vcenter(draw, TEXT_X, card_cy, t.symbol, f_ticker, (255, 255, 255))
        _draw_vcenter(draw, TEXT_X + tw + PRICE_GAP, card_cy, f"${fmt_price(t.price)}", f_price, (180, 180, 200))
        _draw_centered(draw, PILL_CX, PILL_CY[i], f"{t.daily_gain:.2f}%", f_badge, (0, 0, 0))

    buf = BytesIO()
    img.convert("RGB").save(buf, format="JPEG", quality=92)
    buf.seek(0)
    return buf


def generate_image_wide(tokens: list[TokenData]) -> BytesIO:
    """Wide 640x360 для Telegram / X."""
    from PIL import Image, ImageDraw

    img = Image.open(TEMPLATE_WIDE).convert("RGBA")
    draw = ImageDraw.Draw(img)
    print(f"   📐 Wide: {img.size[0]}x{img.size[1]}")

    # Figma coords (640×360). Designer specs: ticker 17 Bold, price 13 Regular, % 13 Bold
    f_badge = _load_font(FONT_BLACK, 13)
    f_ticker = _load_font(FONT_BLACK, 17)
    f_price = _load_font(FONT_REGULAR, 13)

    # Row card rects: X=286, W=324, H=50, Y=[30,93,156,219,282]
    CARD_X, CARD_W, CARD_H = 286, 324, 50
    CARD_Y = [30, 93, 156, 219, 282]
    LOGO_XY = [(306, 37), (306, 100), (306, 163), (306, 226), (306, 289)]
    LOGO_SIZE = 36
    TEXT_X = 352
    PILL_CX = [561, 560, 561, 562, 562]
    PILL_CY = [55, 118, 181, 244, 307]

    for i, t in enumerate(tokens[:5]):
        lx, ly = LOGO_XY[i]
        logo = get_token_logo(t, LOGO_SIZE)
        img.paste(logo, (lx, ly), logo)
        # Wide: тикер сверху, цена снизу — обе центрированы в своей половине ячейки
        card_cy = CARD_Y[i] + CARD_H // 2
        _draw_vcenter(draw, TEXT_X, card_cy - 8, t.symbol, f_ticker, (255, 255, 255))
        _draw_vcenter(draw, TEXT_X, card_cy + 10, f"${fmt_price(t.price)}", f_price, (180, 180, 200))
        _draw_centered(draw, PILL_CX[i], PILL_CY[i], f"{t.daily_gain:.2f}%", f_badge, (0, 0, 0))

    buf = BytesIO()
    img.convert("RGB").save(buf, format="JPEG", quality=92)
    buf.seek(0)
    return buf


def fmt_price(p):
    if p >= 1: return f"{p:,.2f}"
    elif p >= 0.01: return f"{p:.4f}"
    elif p >= 0.0001: return f"{p:.6f}"
    return f"{p:.8f}"


def fmt_num(n):
    if n >= 1e9: return f"{n/1e9:,.2f}B"
    elif n >= 1e6: return f"{n/1e6:,.2f}M"
    elif n >= 1e3: return f"{n:,.0f}"
    return f"{n:,.2f}"


def build_post(tokens):
    lines = ["🔝 <b>Top 5 Movers on XBO.com in 24h</b> 📊\n"]
    for t in tokens:
        url = f"{XBO_SPOT_BASE}/{t.symbol}-USDT"
        display = f"xbo.com/platform/spot/{t.symbol}-USDT"
        lines.append(
            f"🟢 <b>${t.symbol}</b> | <b>${fmt_price(t.price)}</b> (+{t.daily_gain:.2f}%)\n"
            f'🔗 Trade Now: <a href="{url}">{display}</a>\n')
    lines.append('\nHold $XBO. Pay less in fees. 💟')
    lines.append('👉 <a href="https://www.xbo.com/platform/spot/XBO-USDT">xbo.com/platform/spot/XBO-USDT</a> 🔗')
    return "\n".join(lines)


def _resolve_thread_id():
    if not TELEGRAM_THREAD_ID:
        return None
    try:
        return int(TELEGRAM_THREAD_ID)
    except ValueError:
        print(f"⚠️ TELEGRAM_THREAD_ID не число: '{TELEGRAM_THREAD_ID}', игнорируем")
        return None


def send_telegram(text, image_wide=None, image_story=None, image_square=None):
    try:
        thread_id = _resolve_thread_id()
        base_data = {"chat_id": TELEGRAM_CHAT_ID}
        if thread_id is not None:
            base_data["message_thread_id"] = thread_id

        # 1. Wide картинка + текст
        if image_wide:
            if len(text) <= 1024:
                data = {**base_data, "caption": text, "parse_mode": "HTML"}
                r = requests.post(
                    f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendPhoto",
                    data=data,
                    files={"photo": ("movers_wide.jpg", image_wide, "image/jpeg")}, timeout=30)
                if not r.json().get("ok"):
                    print(f"❌ sendPhoto wide: {r.json().get('description')}")
                    return False
            else:
                r1 = requests.post(
                    f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendPhoto",
                    data=base_data,
                    files={"photo": ("movers_wide.jpg", image_wide, "image/jpeg")}, timeout=30)
                if not r1.json().get("ok"):
                    print(f"❌ sendPhoto wide: {r1.json().get('description')}")
                    return False
                payload = {**base_data, "text": text, "parse_mode": "HTML",
                           "disable_web_page_preview": True}
                r2 = requests.post(
                    f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage",
                    json=payload, timeout=30)
                if not r2.json().get("ok"):
                    print(f"❌ sendMessage: {r2.json().get('description')}")
                    return False
        else:
            payload = {**base_data, "text": text, "parse_mode": "HTML",
                       "disable_web_page_preview": True}
            requests.post(f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage",
                          json=payload, timeout=30)

        # 2. Story и Square как доп. фото
        for name, img in [("story", image_story), ("square", image_square)]:
            if img:
                img.seek(0)
                r = requests.post(
                    f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendPhoto",
                    data=base_data,
                    files={"photo": (f"movers_{name}.jpg", img, "image/jpeg")}, timeout=30)
                if r.json().get("ok"):
                    print(f"✅ {name} отправлена")
                else:
                    print(f"⚠️ {name}: {r.json().get('description')}")

        print("✅ Отправлено в Telegram!")
        return True
    except Exception as e:
        print(f"❌ Ошибка: {e}")
        return False


def html_to_plain(html: str) -> str:
    """Конвертирует HTML-текст в чистый текст для Cockpit."""
    text = html
    # <a href="URL">label</a> → URL
    text = re.sub(r'<a\s+href="([^"]*)"[^>]*>[^<]*</a>', r'\1', text)
    # Убираем все остальные теги
    text = re.sub(r'<[^>]+>', '', text)
    return text.strip()


def send_cockpit(caption: str, image_wide=None, image_story=None, image_square=None) -> bool:
    """Отправка в XBO Marketing Cockpit."""
    if not XBO_COCKPIT_TOKEN:
        print("⚠️ XBO_COCKPIT_TOKEN не задан — пропускаем cockpit")
        return False

    try:
        url = "https://xbo-marketing.vb.space-app.io/api/social/submit/movers"
        headers = {"Authorization": f"Bearer {XBO_COCKPIT_TOKEN}"}
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")

        files = []
        for name, img in [("movers_wide.jpg", image_wide), ("movers_story.jpg", image_story), ("movers_square.jpg", image_square)]:
            if img:
                img.seek(0)
                files.append(("images", (name, img, "image/jpeg")))

        if not files:
            print("❌ Cockpit: нет картинок для отправки")
            return False

        data = {"caption": html_to_plain(caption), "date": today}

        print(f"   Cockpit URL: {url}")
        r = requests.post(url, headers=headers, files=files, data=data, timeout=60)
        print(f"   Cockpit статус: {r.status_code}")
        print(f"   Cockpit ответ: {r.text[:500]}")

        if not r.text.strip():
            print("❌ Cockpit: пустой ответ")
            return False

        result = r.json()

        if r.status_code == 200 and result.get("ok"):
            print(f"✅ Cockpit: отправлено! Дата: {result.get('date')}, картинок: {result.get('images')}")
            print(f"   Каналы: {', '.join(result.get('targets', []))}")
            return True
        else:
            print(f"❌ Cockpit: {r.status_code} — {result.get('error', result)}")
            return False

    except Exception as e:
        print(f"❌ Cockpit ошибка: {e}")
        return False


def main():
    print("🚀 XBO Top 5 Tokens Bot")
    print(f"   {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}\n")
    tokens = fetch_top5_tokens()
    if not tokens:
        print("\n❌ Данные не получены!")
        exit(1)
    print(f"\n📊 Топ-5:")
    for t in tokens:
        print(f"   {t.symbol}: ${fmt_price(t.price)} | +{t.daily_gain}%")

    # Генерация 3 картинок
    images = {}
    for name, func in [("story", generate_image_story), ("square", generate_image_square), ("wide", generate_image_wide)]:
        try:
            images[name] = func(tokens)
            print(f"🖼️ {name} готова")
        except Exception as e:
            print(f"⚠️ {name} не создана: {e}")
            images[name] = None

    caption = build_post(tokens)

    # Отправка в Telegram (wide + текст, потом story и square отдельно)
    send_telegram(caption, images.get("wide"), images.get("story"), images.get("square"))

    # Отправка в Cockpit (все 3 картинки)
    send_cockpit(caption, images.get("wide"), images.get("story"), images.get("square"))


if __name__ == "__main__":
    main()
