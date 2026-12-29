"""שליחת הודעות ותמונות ישירות דרך Meta WhatsApp Business Cloud API (v20.0)."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any

from .config import AgentSettings


class MetaWhatsAppSender:
    def __init__(self, settings: AgentSettings) -> None:
        self.s = settings

    @property
    def configured(self) -> bool:
        return self.s.meta_send_configured

    def _post_graph(self, payload: dict[str, Any]) -> dict[str, Any]:
        url = f"https://graph.facebook.com/v20.0/{self.s.whatsapp_phone_id}/messages"
        req = urllib.request.Request(
            url,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.s.whatsapp_cloud_token}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=12) as resp:
                return {"ok": 200 <= resp.status < 300, "status": resp.status}
        except urllib.error.HTTPError as e:
            return {"ok": False, "status": e.code, "error": f"meta_http_{e.code}"}
        except Exception as e:
            return {"ok": False, "error": f"meta_err_{type(e).__name__}"}

    def send_text(self, to: str, text: str, *, dry_run: bool = False) -> dict[str, Any]:
        if dry_run or not self.configured:
            return {
                "ok": False,
                "reason": "dry_run" if dry_run else "meta_unconfigured",
                "to": to,
            }
        return self._post_graph(
            {
                "messaging_product": "whatsapp",
                "to": to,
                "type": "text",
                "text": {"body": text[:4000]},
            }
        )

    def send_image(
        self,
        to: str,
        image_url: str,
        caption: str | None = None,
        *,
        dry_run: bool = False,
    ) -> dict[str, Any]:
        if dry_run or not self.configured:
            return {
                "ok": False,
                "reason": "dry_run" if dry_run else "meta_unconfigured",
                "to": to,
            }
        image_obj: dict[str, Any] = {"link": image_url}
        if caption:
            image_obj["caption"] = caption[:1000]
        return self._post_graph(
            {
                "messaging_product": "whatsapp",
                "to": to,
                "type": "image",
                "image": image_obj,
            }
        )

    def send_document(
        self,
        to: str,
        document_url: str,
        filename: str | None = None,
        caption: str | None = None,
        *,
        dry_run: bool = False,
    ) -> dict[str, Any]:
        if dry_run or not self.configured:
            return {
                "ok": False,
                "reason": "dry_run" if dry_run else "meta_unconfigured",
                "to": to,
            }
        doc_obj: dict[str, Any] = {"link": document_url}
        if filename:
            doc_obj["filename"] = filename[:240]
        if caption:
            doc_obj["caption"] = caption[:1000]
        return self._post_graph(
            {
                "messaging_product": "whatsapp",
                "to": to,
                "type": "document",
                "document": doc_obj,
            }
        )
