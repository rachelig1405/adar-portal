"""לקוח קטן ומאובטח לשאילת נתוני האתר adar26.co.il (ללא חיבור ישיר ל-DB של האתר!).

קורא ל-POST https://adar26.co.il/api/webhooks/ai-bot עם Header `x-bot-secret`.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any

from .config import AgentSettings


class SiteApiClient:
    def __init__(self, settings: AgentSettings) -> None:
        self.s = settings

    @property
    def configured(self) -> bool:
        return self.s.site_api_configured

    def ask(
        self,
        *,
        from_phone: str,
        text: str,
        intent: str | None = None,
        message_type: str = "text",
        image_url: str | None = None,
        dry_run: bool = False,
    ) -> dict[str, Any]:
        if not self.configured:
            return {
                "ok": False,
                "reason": "site_api_unconfigured",
                "reply": "החיבור למערכת האתר טרם הוגדר בפורטל (חסר WHATSAPP_BOT_SECRET).",
                "media": [],
                "actions": [],
            }

        payload: dict[str, Any] = {
            "source": "make",
            "from": from_phone,
            "text": text,
            "type": message_type,
            "imageUrl": image_url,
            "dryRun": dry_run,
        }
        if intent:
            payload["intent"] = intent
        req = urllib.request.Request(
            self.s.site_api_url,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
                "User-Agent": "AdarPortalWhatsAppAgent/1.0",
                "x-bot-secret": self.s.site_bot_secret,
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            err_body = ""
            try:
                err_body = e.read().decode("utf-8", errors="ignore")[:300]
            except Exception:
                pass
            print(f"SITE API HTTP ERROR ({e.code}): {err_body}", flush=True)
            return {
                "ok": False,
                "reason": f"site_api_http_{e.code}",
                "reply": "לא ניתן היה לשלוף כרגע נתונים מהאתר — נא לנסות שוב בעוד רגע.",
                "media": [],
                "actions": [],
            }
        except Exception as e:
            print(f"SITE API ERROR ({type(e).__name__}): {e}", flush=True)
            return {
                "ok": False,
                "reason": f"site_api_err_{type(e).__name__}",
                "reply": "לא ניתן היה להתחבר כרגע לשרת האתר — נא לנסות שוב בעוד רגע.",
                "media": [],
                "actions": [],
            }
