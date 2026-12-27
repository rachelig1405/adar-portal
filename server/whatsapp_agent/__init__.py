"""סוכן הוואטסאפ של פורטל העובדים — אדר שמואל 26 בע\"מ."""

from .config import AgentSettings, load_settings_from_env
from .intent_classifier import (
    DeliveryFlowContext,
    HybridIntentClassifier,
    IntentClassification,
    OpenAIIntentClassifier,
)
from .orchestrator import WhatsAppAgentService

__all__ = [
    "AgentSettings",
    "DeliveryFlowContext",
    "HybridIntentClassifier",
    "IntentClassification",
    "OpenAIIntentClassifier",
    "WhatsAppAgentService",
    "create_whatsapp_agent_router",
    "load_settings_from_env",
]


def __getattr__(name: str):
    if name == "create_whatsapp_agent_router":
        from .router import create_whatsapp_agent_router

        return create_whatsapp_agent_router
    raise AttributeError(name)
