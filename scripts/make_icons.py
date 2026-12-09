"""Genera los iconos PNG de la PWA rasterizando el SVG del logo con Chromium (Playwright).

Uso: uv run --with playwright python scripts/make_icons.py
"""

import asyncio
from pathlib import Path

from playwright.async_api import async_playwright

OUT = Path(__file__).resolve().parents[1] / "web" / "public" / "icons"
J = '<path d="M19.5 8v10.5a4.5 4.5 0 0 1-9 0" fill="none" stroke="#0a0a0a" stroke-width="3" stroke-linecap="round"/>'
ROUNDED = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><rect width="32" height="32" rx="7" fill="#ededed"/>{J}</svg>'
# Maskable / Apple: fondo a sangre y glifo dentro de la zona segura (60 % central).
FULL = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><rect width="32" height="32" fill="#ededed"/><g transform="translate(16 16) scale(0.7) translate(-16 -16)">{J}</g></svg>'

ICONS = [
    ("icon-192.png", 192, ROUNDED),
    ("icon-512.png", 512, ROUNDED),
    ("maskable-512.png", 512, FULL),
    ("apple-touch-icon.png", 180, FULL),
]


async def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        for name, size, svg in ICONS:
            page = await browser.new_page(viewport={"width": size, "height": size})
            html = f"<html><body style='margin:0;background:transparent'>{svg.replace('<svg ', f'<svg width="{size}" height="{size}" ')}</body></html>"
            await page.set_content(html)
            await page.screenshot(path=str(OUT / name), omit_background=True)
            await page.close()
            print(OUT / name)
        await browser.close()


asyncio.run(main())
