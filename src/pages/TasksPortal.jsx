import { useEffect, useState } from "react";
import { API_URL } from "../config";

// Phase 1 UI. Authentication is enforced by FastAPI, not user.id from React.
// roles must come from your verified login response and match the server mapping.
export default function TasksPortal({ onClose, user }) {
  const manager = ["manager", "admin"].includes(String(user?.role || "").toLowerCase());
  const [tab, setTab] = useState("create");
  const [form, setForm] = useState({ title: "", description: "", warehouse: "", priority: "רגילה", photo_required_at_finish: false });
  const [photos, setPhotos] = useState([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [inbox, setInbox] = useState([]);
  const [mine, setMine] = useState([]);
  const [workers, setWorkers] = useState([]);
  const [selected, setSelected] = useState({});
  const [selectedWorkerId, setSelectedWorkerId] = useState("");
    const [assignedWorkerIds, setAssignedWorkerIds] = useState([]);
    const [dueAt, setDueAt] = useState("");

  async function request(path, options = {}) {
    const response = await fetch(`${API_URL}/api/tasks${path}`, { credentials: "include", ...options });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : `שגיאה ${response.status}`);
    return data;
  }
  useEffect(() => {
  if (!manager) return;

  request("/workers")
    .then(setWorkers)
    .catch((err) => setError(err.message));
}, [manager]);

  async function reload(nextTab = tab) {
    setError("");
    try {
      if (nextTab === "mine") setMine(await request("/my"));
      if (nextTab === "inbox" && manager) setInbox(await request("/manager/inbox"));
    } catch (e) { setError(e.message); }
  }

  useEffect(() => { if (tab !== "create") reload(tab); }, [tab]);

  async function submit(e) {
    e.preventDefault();
    if (!form.title.trim() || !form.description.trim()) return;
    if (manager && (!assignedWorkerIds.length || !dueAt)) {
  setError("יש לבחור לפחות עובד אחד ותאריך יעד");
  return;
}

if (manager && new Date(dueAt).getTime() <= Date.now()) {
  setError("תאריך היעד חייב להיות בעתיד");
  return;
}
    setBusy(true); setError(""); setNotice("");
    try {
      const created = await request("", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...form, title: form.title.trim(), description: form.description.trim(), warehouse: form.warehouse || null })
      });
      let uploaded = 0;
      for (const photo of photos) {
        const data = new FormData(); data.append("file", photo);
        try { await request(`/${created.id}/photo`, { method: "POST", body: data }); uploaded++; }
        catch (err) { throw new Error(`המשימה ${created.id} נוצרה, אך תמונה מספר ${uploaded + 1} לא נשמרה: ${err.message}. אל תיצור משימה כפולה.`); }
      }
      if (manager) {
        await request(`/${created.id}/assign`, {
            method: "POST",
            headers: {
            "Content-Type": "application/json"
            },
            body: JSON.stringify({
            worker_ids: assignedWorkerIds,
            due_at: new Date(dueAt).toISOString()
            })
        });
}
      setNotice(
  manager
    ? `המשימה נוצרה ושובצה ל-${assignedWorkerIds.length} עובדים.`
    : `הבקשה נשלחה למנהל. ${uploaded} תמונות נשמרו.`
);
      setPhotos([]);
      setForm({ title: "", description: "", warehouse: "", priority: "רגילה", photo_required_at_finish: false });
      setAssignedWorkerIds([]);
    setSelectedWorkerId("");
    setDueAt("");
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }

  async function doAction(id, action) {
    setBusy(true); setError("");
    try { await request(`/assignments/${id}/${action}`, { method: "POST" }); await reload("mine"); }
    catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }

  return (
    <div className="modal-backdrop" dir="rtl">
      <div className="form-window picking-window tasks-window">
        <div className="form-header"><div><div className="frame-kicker">ADAR Portal</div><strong>מנהל המשימות</strong></div><button type="button" onClick={onClose}>חזרה</button></div>
        <div className="order-form tasks-content">
          <div className="tasks-tabs">
            <button type="button" onClick={() => setTab("create")} className={`tasks-tab ${tab === "create" ? "active" : ""}`}>יצירת בקשה</button>
            
                <button
                type="button"
                className={`tasks-tab ${tab === "mine" ? "active" : ""}`}
                onClick={() => setTab("mine")}
                >
                📋 המשימות שלי
                </button>

                {manager && (
                <button
                    type="button"
                    className={`tasks-tab ${tab === "inbox" ? "active" : ""}`}
                    onClick={() => setTab("inbox")}
                >
                    📥 בקשות המנהל
                </button>
                )}

          </div>
          {error && <div className="form-error" role="alert">{error}</div>}
          {notice && <div className="form-message" role="status">{notice}</div>}
          {tab === "create" && <form className="order-form" onSubmit={submit}>
            <label>שם משימה</label><input required minLength={3} maxLength={160} value={form.title} onChange={e => setForm(f => ({ ...f, title: e.target.value }))}/>
            <label>תיאור המשימה</label><textarea required minLength={3} maxLength={5000} value={form.description} onChange={e => setForm(f => ({ ...f, description: e.target.value }))}/>
            <label>מחסן</label><select value={form.warehouse} onChange={e => setForm(f => ({ ...f, warehouse: e.target.value }))}><option value="">לא צוין</option>{["100", "200", "300", "600"].map(x => <option key={x} value={x}>{x}</option>)}</select>

            {manager && (
            <div className="tasks-manager-fields">

                <div className="picker-section">
                <label>שיבוץ עובדים לביצוע המשימה</label>

                <div style={{
                    display: "flex",
                    gap: 10,
                    alignItems: "center"
                }}>
                    <select
                    value={selectedWorkerId}
                    onChange={(e) => setSelectedWorkerId(e.target.value)}
                    disabled={busy}
                    >
                    <option value="">בחר עובד מחסן</option>

                    {workers
                        .filter(w => !assignedWorkerIds.includes(w.id))
                        .map(w => (
                        <option key={w.id} value={w.id}>
                            {w.name}
                        </option>
                        ))}
                    </select>

                    <button
                    type="button"
                    className="tasks-tab"
                    disabled={!selectedWorkerId || busy}
                    onClick={() => {
                        setAssignedWorkerIds(prev => [
                        ...prev,
                        selectedWorkerId
                        ]);
                        setSelectedWorkerId("");
                    }}
                    >
                    + הוסף
                    </button>
                </div>

                <div className="tasks-selected-workers">
                    {assignedWorkerIds.map(id => {
                    const worker = workers.find(w => w.id === id);

                    return (
                        <div className="tasks-worker-chip" key={id}>
                        <span>{worker?.name || id}</span>

                        <button
                            type="button"
                            disabled={busy}
                            onClick={() =>
                            setAssignedWorkerIds(prev =>
                                prev.filter(x => x !== id)
                            )
                            }
                        >
                            ×
                        </button>
                        </div>
                    );
                    })}
                </div>
                </div>

                <div className="picker-section">
                <label>תאריך ושעת יעד לסיום המשימה</label>

                <input
                    type="datetime-local"
                    value={dueAt}
                    onChange={(e) => setDueAt(e.target.value)}
                    disabled={busy}
                    required
                />
                </div>

            </div>
            )}

            <label>עדיפות</label><select value={form.priority} onChange={e => setForm(f => ({ ...f, priority: e.target.value }))}>{["רגילה", "גבוהה", "דחופה"].map(x => <option key={x}>{x}</option>)}</select>

            <label><input type="checkbox" checked={form.photo_required_at_finish} onChange={e => setForm(f => ({ ...f, photo_required_at_finish: e.target.checked }))}/> חובה לצרף צילום בסיום</label>
            <label>תמונות פתיחת המשימה (עד 10)</label>
            <input type="file" accept="image/jpeg,image/png,image/webp" multiple onChange={e => setPhotos(Array.from(e.target.files || []).slice(0, 10))}/>
            <div>{photos.length} תמונות נבחרו</div>
            <button className="save-button" type="submit" disabled={busy || !form.title.trim() || !form.description.trim()}>{busy
  ? "שומר..."
  : manager
    ? "צור ושבץ משימה"
    : "שלח בקשה למנהל"}</button>
          </form>}
          
{tab === "mine" && (
  <div className="tasks-my-list">
    <h3>📋 המשימות שלי</h3>

    {mine.length === 0 && (
      <p className="tasks-empty">
        אין משימות להצגה.
      </p>
    )}

    {mine.map((task) => (
      <div className="tasks-my-card" key={task.id}>

        <div className="tasks-my-card-header">
          <h4>{task.title || "משימה ללא שם"}</h4>

          <span className="tasks-status">
            {task.status}
          </span>
        </div>

        {task.description && (
          <p className="tasks-description">
            {task.description}
          </p>
        )}

        <div className="tasks-meta">
          {task.warehouse && (
            <span>🏭 מחסן: {task.warehouse}</span>
          )}

          {task.priority && (
            <span>⚑ עדיפות: {task.priority}</span>
          )}

          {task.due_at && (
            <span>
              📅 יעד:{" "}
              {new Date(task.due_at).toLocaleString("he-IL", {
                timeZone: "Asia/Jerusalem",
                dateStyle: "short",
                timeStyle: "short"
              })}
            </span>
          )}
        </div>

        {task.photos?.length > 0 && (
          <div className="tasks-photo-gallery">
            {task.photos.map((photo) => (
              <a
                key={photo.id}
                href={photo.url}
                target="_blank"
                rel="noopener noreferrer"
              >
                <img
                  src={photo.thumbnails?.large?.url || photo.url}
                  alt="תמונה שצורפה למשימה"
                />
              </a>
            ))}
          </div>
        )}

        {task.status === "ממתינה לאישור" && (
          <button
            type="button"
            className="tasks-action-button"
            disabled={busy}
            onClick={() => doAction(task.id, "accept")}
          >
            ✅ אשר קבלת משימה
          </button>
        )}

        {task.status === "אושרה" && (
          <button
            type="button"
            className="tasks-action-button"
            disabled={busy}
            onClick={() => doAction(task.id, "start")}
          >
            ▶ התחל ביצוע
          </button>
        )}

        {task.status === "בביצוע" && (
          <button
            type="button"
            className="tasks-action-button tasks-finish-button"
            disabled={busy}
            onClick={() => doAction(task.id, "finish")}
          >
            ✅ סיים משימה
          </button>
        )}

      </div>
    ))}
  </div>
)}

          {tab === "inbox" && manager && <div>
            <h3>בקשות הממתינות לשיבוץ</h3>
            <p>בשלב הבא נחבר בחירת עובדים מתוך טבלת העובדים; כאן מוצגות הבקשות והצילומים המצורפים.</p>
            {inbox.map(t => <div className="picker-section" key={t.id} style={{ borderBottom: "1px solid #ddd", padding: "10px 0" }}>
              <strong>{t.fields["שם משימה"]}</strong>
              <p>{t.fields["תיאור משימה"]}</p>
              <p>עדיפות: {t.fields["עדיפות"]} · סטטוס: {t.fields["סטטוס"]}</p>
              {(t.fields["תמונות פתיחה"] || []).map((photo) => <a key={photo.id} href={photo.url} target="_blank" rel="noreferrer"><img alt="תמונת המשימה" src={photo.thumbnails?.small?.url || photo.url} style={{ width: 90, height: 90, objectFit: "cover", margin: 4 }}/></a>)}
            </div>)}
          </div>}
        </div>
      </div>
    </div>
  );
}
