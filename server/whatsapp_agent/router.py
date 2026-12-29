"""FastAPI APIRouter מוכן להטמעה בפורטל העובדים ב-Render (Python / FastAPI)."""

from __future__ import annotations

import hmac
import json
from typing import Any

from fastapi import APIRouter, Header, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from .config import DEFAULT_IGNORED_PHONES, AgentSettings, load_settings_from_env
from .orchestrator import WhatsAppAgentService
from .phone_utils import (
    normalize_israeli_phone,
    sanitize_outbound_reply,
    verify_meta_signature,
)


class MakeIncomingPayload(BaseModel):
    from_phone: str = Field(alias="from", min_length=5)
    text: str = ""
    type: str = "text"
    imageUrl: str | None = None
    isDeliveryNoteTemplateReply: bool = False
    contextOrderRecordId: str | None = None
    dryRun: bool = False

    model_config = {"populate_by_name": True}


class HumanReplyPayload(BaseModel):
    phone: str = Field(min_length=5)
    text: str = Field(min_length=1, max_length=3500)
    dryRun: bool = False


class ConversationModePayload(BaseModel):
    mode: str = Field(pattern="^(auto|human|idle)$")
    airtableOrderRecordId: str | None = None
    customerRecordId: str | None = None
    customerNumber: str | None = None
    dryRun: bool = False


class ConversationClosePayload(BaseModel):
    customerRecordId: str | None = None
    dryRun: bool = False


class ExpireInactivePayload(BaseModel):
    dryRun: bool = False


def _verify_secret(provided: str | None, expected: str) -> bool:
    if not expected:
        return False
    if not provided:
        return False
    return hmac.compare_digest(provided, expected)


def create_whatsapp_agent_router(
    settings: AgentSettings | None = None,
    service: WhatsAppAgentService | None = None,
) -> APIRouter:
    cfg = settings or load_settings_from_env()
    svc = service or WhatsAppAgentService(cfg)
    if cfg.enable_inactivity_sweeper:
        svc.start_inactivity_sweeper()
    router = APIRouter(prefix="/api/whatsapp-agent", tags=["whatsapp-agent"])

    @router.get("/health")
    def health() -> dict[str, Any]:
        return {
            "ok": True,
            "airtableConfigured": cfg.airtable_configured,
            "noteWriteEnabled": cfg.enable_airtable_note_write,
            "statusWriteEnabled": cfg.enable_airtable_status_write,
            "inactivityTimeoutMinutes": cfg.conversation_inactivity_timeout_minutes,
            "inactivitySweeperEnabled": cfg.enable_inactivity_sweeper,
            "siteApiConfigured": cfg.site_api_configured,
            "aiClassifierConfigured": cfg.ai_classifier_configured,
            "aiProvider": cfg.active_ai_provider,
            "aiModel": cfg.active_ai_model,
            "metaSendConfigured": cfg.meta_send_configured,
            "smtpConfigured": cfg.smtp_configured,
            "mssRepConfigured": bool(cfg.whatsapp_mss_rep_phone),
            "ignoredPhones": list(DEFAULT_IGNORED_PHONES) + list(cfg.extra_ignored_phones),
        }

    @router.post("/webhook/make")
    def webhook_make(
        payload: MakeIncomingPayload,
        x_bot_secret: str | None = Header(default=None),
    ) -> dict[str, Any]:
        if not _verify_secret(x_bot_secret, cfg.portal_make_secret):
            raise HTTPException(status_code=403, detail="Invalid x-bot-secret")
        return svc.handle_incoming(
            from_phone=payload.from_phone,
            text=payload.text,
            message_type=payload.type,
            image_url=payload.imageUrl,
            is_delivery_note_template_reply=payload.isDeliveryNoteTemplateReply,
            context_order_record_id=payload.contextOrderRecordId,
            dry_run=payload.dryRun,
        )

    @router.get("/webhook/meta")
    def meta_verify(
        hub_mode: str | None = Query(default=None, alias="hub.mode"),
        hub_challenge: str | None = Query(default=None, alias="hub.challenge"),
        hub_verify_token: str | None = Query(default=None, alias="hub.verify_token"),
    ) -> PlainTextResponse:
        if hub_mode == "subscribe" and cfg.whatsapp_verify_token:
            if hub_challenge and _verify_secret(hub_verify_token, cfg.whatsapp_verify_token):
                return PlainTextResponse(hub_challenge)
        raise HTTPException(status_code=403, detail="Verification failed")

    @router.post("/webhook/meta")
    async def meta_incoming(
        request: Request,
        x_hub_signature_256: str | None = Header(default=None),
    ) -> dict[str, Any]:
        raw = await request.body()
        if not verify_meta_signature(raw, x_hub_signature_256, cfg.whatsapp_app_secret):
            raise HTTPException(status_code=403, detail="Invalid Meta signature")

        data = json.loads(raw.decode("utf-8") or "{}")
        entries = data.get("entry") or []
        if not entries:
            return {"ok": True, "ignored": True}
        changes = (entries[0].get("changes") or [{}])[0]
        val = changes.get("value") or {}
        messages = val.get("messages") or []
        if not messages:
            return {"ok": True, "ignored": True}
        msg = messages[0]
        from_phone = str(msg.get("from") or "")
        msg_type = str(msg.get("type") or "text")
        text = (msg.get("text") or {}).get("body") or (msg.get("button") or {}).get("text") or ""

        res = svc.handle_incoming(
            from_phone=from_phone, text=text, message_type=msg_type
        )
        if not res.get("ignored") and res.get("sendReply") and cfg.meta_send_configured:
            for item in res.get("media") or []:
                if not isinstance(item, dict) or not item.get("url"):
                    continue
                if item.get("type") == "document":
                    svc.sender.send_document(
                        from_phone,
                        item["url"],
                        filename=item.get("filename"),
                        caption=item.get("caption"),
                    )
                else:
                    svc.sender.send_image(from_phone, item["url"], item.get("caption"))
            if res.get("reply"):
                svc.sender.send_text(from_phone, res["reply"])
        return res

    @router.get("/conversations")
    def list_conversations(
        x_api_key: str | None = Header(default=None),
    ) -> dict[str, Any]:
        if not _verify_secret(x_api_key, cfg.portal_admin_api_key):
            raise HTTPException(status_code=403, detail="Invalid x-api-key")
        return {
            "ok": True,
            "conversations": svc.store.list_conversations(50),
            "openMssTickets": svc.store.list_open_mss_tickets(),
        }

    @router.post("/conversations/expire-inactive")
    def expire_inactive(
        payload: ExpireInactivePayload | None = None,
        x_api_key: str | None = Header(default=None),
    ) -> dict[str, Any]:
        if not _verify_secret(x_api_key, cfg.portal_admin_api_key):
            raise HTTPException(status_code=403, detail="Invalid x-api-key")
        dry = bool(payload.dryRun) if payload else False
        return svc.expire_inactive_conversations(dry_run=dry)

    @router.get("/conversations/{phone}/messages")
    def get_messages(
        phone: str,
        x_api_key: str | None = Header(default=None),
    ) -> dict[str, Any]:
        if not _verify_secret(x_api_key, cfg.portal_admin_api_key):
            raise HTTPException(status_code=403, detail="Invalid x-api-key")
        norm = normalize_israeli_phone(phone).local or phone
        return {"ok": True, "phone": norm, "messages": svc.store.get_messages(norm, 100)}

    @router.post("/conversations/{phone}/close")
    def close_conversation(
        phone: str,
        payload: ConversationClosePayload | None = None,
        x_api_key: str | None = Header(default=None),
    ) -> dict[str, Any]:
        if not _verify_secret(x_api_key, cfg.portal_admin_api_key):
            raise HTTPException(status_code=403, detail="Invalid x-api-key")
        return svc.close_conversation(
            phone,
            customer_record_id=payload.customerRecordId if payload else None,
            dry_run=bool(payload.dryRun) if payload else False,
        )

    @router.post("/conversations/{phone}/mode")
    def set_mode(
        phone: str,
        payload: ConversationModePayload,
        x_api_key: str | None = Header(default=None),
    ) -> dict[str, Any]:
        if not _verify_secret(x_api_key, cfg.portal_admin_api_key):
            raise HTTPException(status_code=403, detail="Invalid x-api-key")
        if payload.mode == "idle":
            return svc.close_conversation(
                phone,
                customer_record_id=payload.customerRecordId,
                dry_run=payload.dryRun,
            )
        norm = normalize_israeli_phone(phone).local or phone
        convo = svc.store.upsert_conversation(
            norm,
            customer_record_id=payload.customerRecordId,
            mode=payload.mode,
            session_status=payload.mode,
        )
        airtable_sync = None
        at_status = "נציג" if payload.mode == "human" else "אוטומטי"
        rec_id = payload.customerRecordId or (convo or {}).get("customer_record_id")
        if rec_id:
            airtable_sync = svc.airtable.set_customer_conversation_status(
                customer_record_id=rec_id,
                status=at_status,
                dry_run=payload.dryRun,
            )
        elif payload.airtableOrderRecordId and payload.customerNumber:
            airtable_sync = svc.airtable.set_conversation_status(
                record_id=payload.airtableOrderRecordId,
                customer_number=payload.customerNumber,
                status=at_status,
                dry_run=payload.dryRun,
            )
        return {"ok": True, "conversation": convo, "airtableSync": airtable_sync}

    @router.post("/human-reply")
    def human_reply(
        payload: HumanReplyPayload,
        x_api_key: str | None = Header(default=None),
    ) -> dict[str, Any]:
        if not _verify_secret(x_api_key, cfg.portal_admin_api_key):
            raise HTTPException(status_code=403, detail="Invalid x-api-key")
        norm = normalize_israeli_phone(payload.phone)
        if not norm.valid:
            raise HTTPException(status_code=400, detail="Invalid phone")
        clean_text = sanitize_outbound_reply(payload.text)
        convo = svc.store.upsert_conversation(norm.local, mode="human", session_status="human")
        rec_id = (convo or {}).get("customer_record_id")
        if rec_id:
            svc.airtable.set_customer_conversation_status(
                customer_record_id=rec_id, status="נציג", dry_run=payload.dryRun
            )
        svc.store.log_message(
            phone=norm.local, direction="out", sender="agent", text=clean_text, intent="human_reply"
        )
        send_res = svc.sender.send_text(norm.canonical, clean_text, dry_run=payload.dryRun)
        return {"ok": True, "phone": norm.local, "sendResult": send_res}

    return router
