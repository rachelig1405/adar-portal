"""דוגמה מינימלית לחיבור חבילת סוכן הוואטסאפ לאפליקציית FastAPI קיימת ב-Render."""

from fastapi import FastAPI
from whatsapp_agent import create_whatsapp_agent_router

app = FastAPI(title="Adar Employee Portal")

# שורה אחת בלבד כדי להוסיף את כל ה-endpoints תחת /api/whatsapp-agent/*
app.include_router(create_whatsapp_agent_router())
