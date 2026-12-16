"""HTML page shown after Chapa checkout; reopens the Zemen app."""

from __future__ import annotations

from urllib.parse import quote

APP_PAYMENT_LINK = "zemenservice://payment"


def render_chapa_return_page(*, tx_ref: str, paid: bool) -> str:
    """`tx_ref` must already be validated; it is also URL-encoded here."""
    link = f"{APP_PAYMENT_LINK}?tx_ref={quote(tx_ref, safe='')}" if tx_ref else APP_PAYMENT_LINK
    title = "Payment received" if paid else "Checking your payment"
    text = (
        "Your payment is confirmed. Taking you back to Zemen."
        if paid
        else "Go back to the Zemen app to see your payment status."
    )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{title}</title>
  <style>
    body {{ font-family: -apple-system, "Segoe UI", Roboto, sans-serif; display: flex;
      align-items: center; justify-content: center; min-height: 100vh; margin: 0;
      padding: 24px; box-sizing: border-box; text-align: center; background: #f9fafb; }}
    h1 {{ font-size: 1.5rem; color: #111827; }}
    p {{ color: #4b5563; line-height: 1.5; }}
    a {{ display: inline-block; margin-top: 12px; padding: 14px 28px; border-radius: 8px;
      background: #111827; color: #fff; text-decoration: none; font-weight: 600; }}
  </style>
</head>
<body>
  <main>
    <h1>{title}</h1>
    <p>{text}</p>
    <a href="{link}">Return to Zemen</a>
  </main>
  <script>window.location.href = "{link}";</script>
</body>
</html>"""
