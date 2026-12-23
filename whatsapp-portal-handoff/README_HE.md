# חבילת סוכן וואטסאפ לפורטל העובדים (Python / FastAPI — Render)

חבילה מלאה ומוכנה להטמעה בתוך **פורטל העובדים ב־Render** (`Python / FastAPI`), ללא סודות בקוד ועם בדיקות יחידה עוברות (`tests/test_agent_kit.py`).

## איך זה עובד
1. לקוח כותב בוואטסאפ אל **`050-7356590`** (`Meta WhatsApp Cloud API`).
2. **`Make` (כבר קיים היום):**
   - **לחיצה על כפתור תבנית הערות אספקה** → ממשיכה לעבוד **בדיוק כמו היום** (אסור לגעת!).
   - **כל הודעה אחרת** → נשלחת ל־`POST /api/whatsapp-agent/webhook/make` בפורטל ב־Render עם כותרת `x-bot-secret`.
3. **הפורטל (`whatsapp_agent/`):**
   - מתעלם בשקט מוחלט מ־3 המספרים: `0502960511`, `0532720500`, `0533387337`.
   - בודק אם השיחה במצב **`נציג`** (גם ב־SQLite המקומי וגם בשדה `סטטוס שיחה` בטבלת `הזמנות` ב־Airtable) — אם כן, הבוט **שותק**.
   - **שאלות פורטל** (`תאריך אספקה`, `כמה משטחים`, `לאיזה כתובת`, `מתי הנהג מגיע`, ותגובה חופשית לתבנית `הערות אספקה`) → קורא מ־Airtable **רק מהשדות המותרים** (בלי זמני ליקוט, בלי עובדים, בלי עלויות, ובלי לקוחות אחרים!).
   - **מתי הנהג מגיע?** → אם יש הזמנה להיום (שעון ישראל), פותח כרטיס פנייה (`M0001`...) ושולח בירור 1-על-1 לנציג מ.ס.ש (`WHATSAPP_MSS_REP_PHONE`), וכשעונה מחזיר אוטומטית את העדכון ללקוח! *(Meta הרשמי אינו שולח לקבוצת וואטסאפ רגילה; אם אין מספר נציג מוגדר — נשלחת התראה למשרד במייל.)* אם אין הזמנה להיום → התראה למשרד.
   - **חוסרים / עודפים / זיכויים / הנחות / מספר הקצאה** → מאמת לקוח ושולח מייל RTL למשרד (`office@adar26.co.il`), ללא שינוי ב־DB.
   - **שאלות אתר** (מלאי, צפי הגעה, תמונת מוצר לאימות, מחירים, הזמנות PDF/אקסל, חשבוניות/כרטסת) → מעביר דרך API מאובטח אל **`https://adar26.co.il/api/webhooks/ai-bot`** (בלי חיבור ישיר ל־DB של האתר!).

---

## מבנה החבילה
| קובץ | תפקיד |
|---|---|
| `whatsapp_agent/config.py` | הגדרות, רשימת התעלמות, ורשימות שדות מותרים ב־Airtable (`allowlist`) |
| `whatsapp_agent/phone_utils.py` | נורמליזציית טלפון ישראלי, חסימת מספרים, תאריכים (ישראל), סיווג כוונות וסינון פלט |
| `whatsapp_agent/airtable_client.py` | קריאת לקוחות והזמנות מ־Airtable (מאומת שמות עמודות!) + כתיבה מוגנת ל־`הערות אספקה` בלבד |
| `whatsapp_agent/site_api_client.py` | קריאה מאובטחת למנוע `adar26.co.il` (`x-bot-secret`) |
| `whatsapp_agent/email_alerts.py` | שליחת התראות מייל RTL למשרד עם `html.escape` מלא |
| `whatsapp_agent/whatsapp_sender.py` | שליחת טקסט ותמונה דרך Meta Cloud API `v20.0` |
| `whatsapp_agent/store.py` | אחסון SQLite לשיחות, הודעות וכרטיסי מ.ס.ש פתוחים |
| `whatsapp_agent/orchestrator.py` | ליבת ההחלטות והאימות |
| `whatsapp_agent/router.py` | `APIRouter` מוכן ל־FastAPI (`/api/whatsapp-agent/*`) |
| `main_example.py` | דוגמת חיבור ב־3 שורות |
| `.env.example` | כל משתני הסביבה הנדרשים (ללא סיסמאות!) |
| `tests/test_agent_kit.py` | בדיקות אוטומטיות (הרצה: `python -m unittest discover -s tests`) |

---

## ✅ מה נשאר לך לעשות (צ׳קליסט מסודר להטמעה בפורטל)

### שלב 1 — אבטחה ומפתחות (חובה לפני הפעלה!)
- [ ] **להחליף את `AIRTABLE_TOKEN` הישן** (כי נשלח בצ׳אט) ולייצר טוקן חדש בהרשאות מצומצמות בלבד:
  - `data.records:read` על `tblCdKc1hY4K4hko7` (`לקוחות`) ו־`tblMA8bZIRPSTy5QG` (`הזמנות`).
  - `data.records:write` **רק** על `tblMA8bZIRPSTy5QG` (`הזמנות`) — ואם לא מפעילים עדיין כתיבת הערות אספקה, אפילו `read` בלבד!
- [ ] להגדיר ב־**Render → Environment** את כל המשתנים מתוך `.env.example` (במיוחד `WHATSAPP_BOT_SECRET`, `PORTAL_MAKE_SECRET`, `PORTAL_AGENT_API_KEY`, `WHATSAPP_MSS_REP_PHONE`, `SMTP_*`).
- [ ] **לא** להדביק סיסמאות או טוקנים בתוך הקוד או ב־Git.

### שלב 2 — חיבור הקוד לפורטל (5 דקות)
- [ ] להעתיק את התיקייה `whatsapp_agent/` לתוך הפרויקט של פורטל העובדים ב־Render.
- [ ] להוסיף 2 שורות ב־`main.py` של FastAPI (ראו `main_example.py`):
  ```python
  from whatsapp_agent import create_whatsapp_agent_router
  app.include_router(create_whatsapp_agent_router())
  ```
- [ ] לוודא שב־`requirements.txt` קיימים `fastapi`, `pydantic`, `uvicorn` (ראה `requirements_whatsapp.txt`).
- [ ] *(מומלץ לפרודקשן ב־Render)* להפנות את `WHATSAPP_AGENT_DB_PATH` ל־Mounted Persistent Disk או להמיר את `store.py` לטבלאות ב־Postgres של הפורטל כדי שההיסטוריה לא תימחק ב־deploy מחדש.
- [ ] לבצע בדיקה קצרה אחרי Deploy: `GET /api/whatsapp-agent/health` (מוודא שכל דגלי ה־`configured` ירוקים — ללא חשיפת סודות).

### שלב 3 — בניית מסך שיחות קטן לנציגה בפורטל
ה־API כבר מוכן ב־`router.py` (מאובטח עם כותרת `x-api-key: <PORTAL_AGENT_API_KEY>`):
- [ ] `GET /api/whatsapp-agent/conversations` — מציג רשימת שיחות + כרטיסי מ.ס.ש פתוחים.
- [ ] `GET /api/whatsapp-agent/conversations/{phone}/messages` — היסטוריית שיחה.
- [ ] `POST /api/whatsapp-agent/conversations/{phone}/mode` — מתג **`אוטומטי` (`auto`) ↔ `נציג` (`human`)** (+ סנכרון אופציונלי ל־`סטטוס שיחה` ב־Airtable).
- [ ] `POST /api/whatsapp-agent/human-reply` — שליחת תגובה ידנית ללקוח בוואטסאפ (`dryRun: false` בחי).

### שלב 4 — חיבור Router אחד ב־Make (בלי לשבור כפתורי תבנית!)
- [ ] בתרחיש הקיים ב־Make שמקבל הודעות מ־Meta:
  - נתיב 1 (**ללא שינוי**): `type == "button"` או `type == "interactive"` → ממשיך לטפל בכפתורי תבנית הערות אספקה כמו היום.
  - נתיב 2 (**חדש**): כל שאר ההודעות → מודול `HTTP - Make a request`:
    - **URL:** `https://adar-portal-85ch.onrender.com/api/whatsapp-agent/webhook/make`
    - **Method:** `POST`
    - **Header:** `x-bot-secret: <PORTAL_MAKE_SECRET>`
    - **Body (JSON):**
      ```json
      {
        "from": "{{wa_from}}",
        "text": "{{wa_text}}",
        "type": "{{wa_type}}",
        "imageUrl": "{{wa_image_url}}",
        "isDeliveryNoteTemplateReply": false,
        "dryRun": true
      }
      ```
  - אחרי בדיקות מוצלחות עם `dryRun: true`: להחליף ל־`dryRun: false`, ואם `sendReply == true` לשלוח את `reply` (ואת `media[0]` אם קיים) חזרה ללקוח דרך מודול Meta WhatsApp.
  - אם מופיע בתשובה `actions` מסוג `send_mss_inquiry` או `relay_mss_reply_to_customer` (ו־`executed == false`) → לשלוח את `text` ל־`target` דרך Meta.

### שלב 5 — הפעלה הדרגתית (לא בבת אחת!)
- [ ] להריץ `python -m unittest discover -s tests` ולוודא `PASS`.
- [ ] להריץ סימולציה על כל התרחישים עם `dryRun: true` (במיוחד 3 מספרי ההתעלמות, כפתורי תבנית, ולקוח לא מזוהה).
- [ ] **כתיבה ל־Airtable (`ENABLE_AIRTABLE_NOTE_WRITE=true`) ומתג `ENABLE_AIRTABLE_STATUS_WRITE=true`:** להשאיר כבוי (`false`) עד שבדיקות הקריאה יעברו ב־`100%` ויתקבל אישור מאלעד/אביחי.

### שלב 6 — תיאום מול אתר `adar26.co.il` וקומקס (לא חוסם התחלה!)
- [ ] לוודא מול אלעד שמנהל את `adar26.co.il` שהצד של האתר (`/api/webhooks/ai-bot`, שנבנה כבר במקומי) נפרס לאוויר עם אותו `WHATSAPP_BOT_SECRET`.
- [ ] **מה עדיין ממתין להמשך (לא חלק מחסימת הפתיחה):**
  - הקמת **הזמנה חדשה מוואטסאפ** עם קישור אישור/חתימה דיגיטלית ותאריך אספקה (שלב ב׳ באתר).
  - **זיהוי תמונה** שלקוח מצלם (כיום הבוט מחזיר תמונת מוצר מהאתר לאימות; זיהוי מתמונה נכנסת דורש `OPENAI_API_KEY` וניתוח Vision).
  - **חשבוניות PDF, כרטסת, קבלות ומספר הקצאה** → ממתינים לפתיחת הרשאות נוספות מקומקס *(נכון ל־22.12.2026: `TaxInvoiceSales.asmx` כבר פתוח לנתונים בלבד, אך `PDF`/כרטסת/`Receipts_Service` עדיין ממתינים).*
  - **חלון 24 שעות של Meta:** תשובה בטקסט חופשי ללקוח אפשרית רק בתוך 24 שעות מההודעה האחרונה שלו.
