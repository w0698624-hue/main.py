#!/usr/bin/env python3
# ============================================================
#  khair_test.py — Playwright test for Khair-Relief Stripe PI
#  Tests: 5331030162573089|08|2028|656
#         5104040287872188|12|2027|951
# ============================================================

import os
import re
import json
import time
import asyncio
from datetime import datetime

from playwright.async_api import async_playwright

KHAIR_URL = "https://khair-relief.org/donations/qurbans/"
SCREENSHOT_DIR = "screenshots"

TEST_CARDS = [
    "5331030162573089|08|2028|656",
    "5104040287872188|12|2027|951",
]

DONOR = {
    "first_name": "Brop",
    "last_name": "Wafa",
    "email": "wafabro6576@gmail.com",
    "amount": "5",
}


def log(msg):
    print(f"[KHAIR] {msg}", flush=True)


async def shot(page, name):
    try:
        os.makedirs(SCREENSHOT_DIR, exist_ok=True)
        path = os.path.join(SCREENSHOT_DIR, f"{name}_{int(time.time())}.png")
        await page.screenshot(path=path, full_page=True)
        log(f"screenshot → {path}")
        return path
    except Exception as e:
        log(f"screenshot fail: {e}")
        return None


async def main():
    captured = {
        "payment_intent": None,
        "client_secret": None,
        "pi_id": None,
        "pk_live": None,
        "stripe_account": None,
        "pk_live_js": None,
    }
    confirm_responses = []

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(
            headless=True,
            args=[
                "--no-sandbox",
                "--disable-setuid-sandbox",
                "--disable-dev-shm-usage",
                "--disable-gpu",
                "--disable-blink-features=AutomationControlled",
                "--window-size=430,932",
            ],
        )
        try:
            ctx = await browser.new_context(
                user_agent=(
                    "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/139.0.0.0 Mobile Safari/537.36"
                ),
                viewport={"width": 430, "height": 932},
                locale="en-US",
                timezone_id="America/New_York",
                is_mobile=True,
                has_touch=True,
                device_scale_factor=2,
            )
            await ctx.add_init_script("""
                Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
                Object.defineProperty(navigator, 'plugins', {get: () => [1,2,3,4,5]});
                Object.defineProperty(navigator, 'languages', {get: () => ['en-US','en']});
                Object.defineProperty(navigator, 'hardwareConcurrency', {get: () => 8});
            """)
            page = await ctx.new_page()

            # ==================== NETWORK HOOKS ====================
            async def on_request(req):
                url = req.url
                method = req.method

                # Stripe Payment Intent create — capture pi_xxx + client_secret
                if "api.stripe.com/v1/payment_intents" in url and method == "POST" and "/confirm" not in url:
                    try:
                        pd = req.post_data or ""
                        log(f"→ POST payment_intents (create)")
                        log(f"  body: {pd[:300]}")
                    except Exception:
                        pass

                # Stripe confirm — capture
                if "api.stripe.com/v1/payment_intents" in url and "/confirm" in url and method == "POST":
                    try:
                        pd = req.post_data or ""
                        m = re.search(r'client_secret=([^&]+)', pd)
                        if m:
                            cs = m.group(1)
                            captured["client_secret"] = cs
                            log(f"✓ captured client_secret: {cs[:60]}...")
                        m2 = re.search(r'payment_intents/(pi_[a-zA-Z0-9]+)/confirm', url)
                        if m2:
                            captured["pi_id"] = m2.group(1)
                            log(f"✓ captured pi_id: {captured['pi_id']}")
                    except Exception:
                        pass

                # pk_live capture from stripe.js URL or any URL
                for u in [url]:
                    m = re.search(r'pk_live_[A-Za-z0-9]+', u)
                    if m and not captured["pk_live"]:
                        captured["pk_live"] = m.group(0)
                        log(f"✓ captured pk_live: {captured['pk_live'][:60]}...")

            async def on_response(resp):
                url = resp.url
                try:
                    # Payment Intent create response
                    if "api.stripe.com/v1/payment_intents" in url and "/confirm" not in url:
                        txt = await resp.text()
                        log(f"← payment_intents create: {resp.status}")
                        try:
                            j = json.loads(txt)
                            if j.get("id", "").startswith("pi_"):
                                captured["pi_id"] = j["id"]
                                captured["client_secret"] = j.get("client_secret", "")
                                log(f"✓ pi_id={j['id']}")
                                log(f"✓ client_secret={j.get('client_secret','')[:60]}...")
                                log(f"  amount={j.get('amount')} currency={j.get('currency')}")
                                log(f"  description={j.get('description')}")
                        except Exception:
                            pass

                    # Confirm response
                    if "api.stripe.com/v1/payment_intents" in url and "/confirm" in url:
                        txt = await resp.text()
                        log(f"← confirm: {resp.status}")
                        try:
                            j = json.loads(txt)
                            confirm_responses.append({"status": resp.status, "body": txt[:2000]})
                            if "error" in j:
                                err = j["error"]
                                log(f"  error.code={err.get('code')} decline_code={err.get('decline_code')} msg={err.get('message')}")
                            else:
                                log(f"  pi.status={j.get('status')} last_payment_error={bool(j.get('last_payment_error'))}")
                        except Exception:
                            pass
                except Exception as e:
                    log(f"on_response err: {e}")

            page.on("request", on_request)
            page.on("response", on_response)

            # ==================== OPEN PAGE ====================
            log("opening khair-relief.org/donations/qurbans/")
            await page.goto(KHAIR_URL, wait_until="domcontentloaded", timeout=60000)
            await page.wait_for_timeout(5000)
            await shot(page, "initial_load")

            # ==================== FIND GIVEWP IFRAME ====================
            log("looking for GiveWP iframe...")
            give_frame = None
            for _ in range(30):
                for f in page.frames:
                    fu = f.url or ""
                    if "givewp-route=donation-form-view" in fu:
                        give_frame = f
                        log(f"✓ GiveWP iframe: {fu[:120]}")
                        break
                if give_frame:
                    break
                await page.wait_for_timeout(500)

            if not give_frame:
                log("❌ GiveWP iframe not found")
                await shot(page, "no_givewp_iframe")
                # dump frames
                for f in page.frames:
                    log(f"  frame: {f.url[:150]}")
                return

            # ==================== FILL AMOUNT + NAME + EMAIL ====================
            # fill amount — input#amount-custom or placeholder
            log("filling amount...")
            filled_amt = False
            for sel in ['input#amount-custom', 'input[placeholder*="amount" i]']:
                try:
                    loc = give_frame.locator(sel).first
                    if await loc.count() > 0:
                        await loc.scroll_into_view_if_needed()
                        await loc.click()
                        await give_frame.wait_for_timeout(200)
                        await loc.fill("")
                        await loc.type(DONOR["amount"], delay=50)
                        log(f"✓ amount = {DONOR['amount']}")
                        filled_amt = True
                        break
                except Exception:
                    continue
            if not filled_amt:
                log("⚠ amount not filled — continuing")

            await give_frame.wait_for_timeout(1500)

            # click Continue / Donate now
            log("clicking Continue/Donate now...")
            for sel in [
                'button[type="submit"]:has-text("Donate now")',
                'button:has-text("Donate now")',
                'button:has-text("Continue")',
                'button[type="submit"]',
            ]:
                try:
                    btn = give_frame.locator(sel).first
                    if await btn.count() > 0 and await btn.is_enabled():
                        await btn.click(timeout=10000)
                        log(f"clicked: {sel}")
                        break
                except Exception:
                    continue

            await give_frame.wait_for_timeout(2000)
            await shot(page, "after_continue_click")

            # ==================== FILL NAME + EMAIL ====================
            log("filling name + email...")
            for sel, val in [
                ('input[name="firstName"]', DONOR["first_name"]),
                ('input[name="lastName"]', DONOR["last_name"]),
                ('input[name="email"]', DONOR["email"]),
            ]:
                try:
                    loc = give_frame.locator(sel).first
                    if await loc.count() > 0:
                        await loc.click()
                        await give_frame.wait_for_timeout(100)
                        await loc.fill("")
                        await loc.type(val, delay=30)
                        log(f"✓ {sel} = {val}")
                except Exception as e:
                    log(f"fill {sel} err: {e}")

            await give_frame.wait_for_timeout(1500)
            await shot(page, "after_name_email")

            # click Continue
            log("clicking Continue after name...")
            for sel in ['button[type="submit"]:has-text("Continue")',
                        'button:has-text("Continue")', 'button[type="submit"]']:
                try:
                    btn = give_frame.locator(sel).first
                    if await btn.count() > 0 and await btn.is_enabled():
                        await btn.click(timeout=10000)
                        log(f"clicked: {sel}")
                        break
                except Exception:
                    continue

            await give_frame.wait_for_timeout(3000)
            await shot(page, "after_name_continue")

            # ==================== STRIPE PAYMENT ELEMENT ====================
            log("looking for Stripe Payment Element iframe...")
            stripe_frame = None
            for _ in range(30):
                for f in page.frames:
                    fu = f.url or ""
                    if "js.stripe.com" in fu and ("payment-element" in fu or "elements" in fu or "privateStripeFrame" in (f.name or "")):
                        stripe_frame = f
                        log(f"✓ Stripe frame: {fu[:120]}")
                        break
                if stripe_frame:
                    break
                await page.wait_for_timeout(500)

            if not stripe_frame:
                log("❌ Stripe iframe not found")
                await shot(page, "no_stripe_iframe")
                for f in page.frames:
                    log(f"  frame: {f.url[:150]}")
                return

            await page.wait_for_timeout(2000)

            # ==================== FILL CARD (FIRST CARD) ====================
            for card_idx, card_full in enumerate(TEST_CARDS):
                parts = card_full.split("|")
                cc, mm, yy, cvv = parts[0], parts[1], parts[2][-2:], parts[3]
                log(f"\n=== CARD {card_idx+1}: {cc[:6]}****{cc[-4:]} ===")

                # refresh stripe frame reference
                stripe_frame = None
                for f in page.frames:
                    fu = f.url or ""
                    if "js.stripe.com" in fu and ("payment-element" in fu or "privateStripeFrame" in (f.name or "")):
                        stripe_frame = f
                        break

                if not stripe_frame:
                    log("❌ stripe frame lost")
                    break

                # type card
                async def type_field(selectors, value):
                    for sel in selectors:
                        try:
                            loc = stripe_frame.locator(sel).first
                            if await loc.count() > 0:
                                await loc.click()
                                await page.wait_for_timeout(200)
                                await page.keyboard.press("Control+A")
                                await page.keyboard.press("Delete")
                                await page.keyboard.type(value, delay=50)
                                await page.keyboard.press("Tab")
                                await page.wait_for_timeout(300)
                                return True
                        except Exception:
                            continue
                    return False

                ok1 = await type_field(['input[name="cardNumber"]', 'input[autocomplete="cc-number"]',
                                       'input[name="cardnumber"]'], cc)
                ok2 = await type_field(['input[name="cardExpiry"]', 'input[autocomplete="cc-exp"]',
                                       'input[name="exp-date"]'], f"{mm}/{yy}")
                ok3 = await type_field(['input[name="cardCvc"]', 'input[autocomplete="cc-csc"]',
                                       'input[name="cvc"]'], cvv)
                log(f"card typed: num={ok1} exp={ok2} cvc={ok3}")
                await page.wait_for_timeout(1000)

                # click Donate Now
                log("clicking Donate Now...")
                clicked = False
                for sel in [
                    'button[type="submit"]:has-text("Donate Now")',
                    'button:has-text("Donate Now")',
                    'button[type="submit"]:has-text("Donate")',
                    'button[type="submit"]',
                ]:
                    try:
                        btn = give_frame.locator(sel).first
                        if await btn.count() > 0 and await btn.is_enabled():
                            await btn.click(timeout=10000)
                            log(f"clicked: {sel}")
                            clicked = True
                            break
                    except Exception:
                        continue

                if not clicked:
                    log("⚠ Donate button not found")
                    await shot(page, f"card_{card_idx+1}_no_button")
                    break

                # wait for confirm response
                log("waiting for confirm response (up to 60s)...")
                before = len(confirm_responses)
                for _ in range(120):
                    await page.wait_for_timeout(500)
                    if len(confirm_responses) > before:
                        break

                await shot(page, f"card_{card_idx+1}_after_confirm")

                # check if we got redirected to success
                if "givewp-receipt-id" in (page.url or ""):
                    log(f"✓ CHARGE — receipt in URL: {page.url[:200]}")
                else:
                    log(f"page url after confirm: {page.url[:150]}")

                # check if there are more confirm responses
                if len(confirm_responses) > before:
                    log(f"confirm response received: {confirm_responses[-1]['status']}")
                    log(f"  body: {confirm_responses[-1]['body'][:500]}")

                # if CHARGE — stop (page navigated to success)
                if "givewp-receipt-id" in (page.url or ""):
                    break

                await page.wait_for_timeout(3000)

            # ==================== FINAL CAPTURE ====================
            log("\n=== FINAL CAPTURED ===")
            log(json.dumps({
                "pi_id": captured["pi_id"],
                "client_secret": captured["client_secret"][:80] if captured["client_secret"] else None,
                "pk_live": captured["pk_live"][:80] if captured["pk_live"] else None,
            }, indent=2))

            log(f"\n=== CONFIRM RESPONSES: {len(confirm_responses)} ===")
            for i, r in enumerate(confirm_responses):
                log(f"\n--- response {i+1} ---")
                log(f"status: {r['status']}")
                log(f"body: {r['body'][:800]}")

        finally:
            await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
