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
  const [inbox, setInbox] = useState({
  pending: [],
  fixed: []
});
  const [mine, setMine] = useState([]);
  const [workers, setWorkers] = useState([]);
  const [selected, setSelected] = useState({});
  const [selectedWorkerId, setSelectedWorkerId] = useState("");
  const [assignedWorkerIds, setAssignedWorkerIds] = useState([]);
  const [dueAt, setDueAt] = useState("");
  const [startDueAt, setStartDueAt] = useState("");
  const [rejectTaskId, setRejectTaskId] = useState(null);
  const [finishPhotoFiles, setFinishPhotoFiles] = useState({});
  const [finishNotes, setFinishNotes] = useState({});

  
const [managingTaskId, setManagingTaskId] = useState(null);
const [inboxWorkerIds, setInboxWorkerIds] = useState([]);
const [inboxWorkerChoice, setInboxWorkerChoice] = useState("");
const [inboxDueAt, setInboxDueAt] = useState("");
const [inboxStartDueAt, setInboxStartDueAt] = useState("");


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
      if (nextTab === "inbox" && manager) {
  const data = await request("/manager/inbox");

  setInbox({
    pending: data.pending || [],
    fixed: data.fixed || []
  });
}
    } catch (e) { setError(e.message); }
  }

  useEffect(() => { if (tab !== "create") reload(tab); }, [tab, user?.id]);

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
            due_at: new Date(dueAt).toISOString(),
            start_due_at: new Date(startDueAt).toISOString(),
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
  if (busy) return;

  setBusy(true);
  setError("");

  try {
    const response = await request(
      `/assignments/${id}/${action}`,
      {
        method: "POST",
        ...(action === "finish"
          ? {
              headers: {
                "Content-Type": "application/json"
              },
              body: JSON.stringify({
                note: finishNotes[id] || ""
              })
            }
          : {})
      }
    );

    // עדכון מיידי של הכרטיס אחרי אישור מהשרת
    setMine((prev) => {
      if (action === "finish") {
        // משימה שהושלמה מוסרת מרשימת המשימות הפעילות
        return prev.filter((task) => task.id !== id);
      }

      return prev.map((task) => {
        if (task.id !== id) return task;

        return {
          ...task,
          status: response.status
        };
      });
    });

    if (action === "accept") {
      setNotice("המשימה אושרה בהצלחה");
    }

    if (action === "start") {
      setNotice("המשימה התחילה בהצלחה");
    }

    if (action === "finish") {
      setNotice("המשימה הסתיימה בהצלחה");

      setFinishNotes((prev) => {
        const updated = { ...prev };
        delete updated[id];
        return updated;
      });
    }

  } catch (err) {
    setError(err.message || "עדכון המשימה נכשל");
  } finally {
    setBusy(false);
  }
}


async function finishTaskWithPhoto(task) {
  const photo = finishPhotoFiles[task.id];

  if (!photo && !(task.finish_photos?.length > 0)) {
    setError("חובה לצלם או לבחור תמונת סיום");
    return;
  }

  setBusy(true);
  setError("");
  setNotice("");

  try {
    // מעלים תמונה אם נבחרה תמונה חדשה
    if (photo) {
      const data = new FormData();
      data.append("file", photo);

      await request(
        `/assignments/${task.id}/finish-photo`,
        {
          method: "POST",
          body: data
        }
      );
    }

    // רק לאחר שמירת התמונה מסיימים את המשימה
    await request(
      `/assignments/${task.id}/finish`,
      {
        method: "POST"
      }
    );

    setFinishPhotoFiles(prev => {
      const updated = { ...prev };
      delete updated[task.id];
      return updated;
    });

    setNotice("המשימה הסתיימה והתמונה נשמרה בהצלחה");
    await reload("mine");

  } catch (err) {
    setError(err.message || "סיום המשימה נכשל");
  } finally {
    setBusy(false);
  }
}

function isTaskOverdue(task) {
  if (!task.due_at) return false;

  if (["הושלמה", "נסגרה", "בוטלה"].includes(task.status)) {
    return false;
  }

  const dueTime = new Date(task.due_at).getTime();

  return Number.isFinite(dueTime) && dueTime < Date.now();
}
async function assignInboxTask(taskId) {
  if (!inboxWorkerIds.length) {
    setError("חובה לבחור לפחות עובד אחד");
    return;
  }

  if (!inboxDueAt) {
    setError("חובה לבחור תאריך ושעת יעד");
    return;
  }

  const dueDate = new Date(inboxDueAt);

  if (
    Number.isNaN(dueDate.getTime()) ||
    dueDate.getTime() <= Date.now()
  ) {
    setError("תאריך היעד חייב להיות בעתיד");
    return;
  }
  if (inboxStartDueAt) {
  const startDate = new Date(inboxStartDueAt);
  const endDate = new Date(inboxDueAt);

  if (
    Number.isNaN(startDate.getTime()) ||
    startDate.getTime() >= endDate.getTime()
  ) {
    setError("תאריך ההתחלה חייב להיות לפני תאריך הסיום");
    return;
  }
}

  setBusy(true);
  setError("");
  setNotice("");

  try {
    await request(`/${taskId}/assign`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json"
      },
      body: JSON.stringify({
        worker_ids: inboxWorkerIds,
        start_due_at: inboxStartDueAt
      ? new Date(inboxStartDueAt).toISOString()
      : null,
        due_at: dueDate.toISOString()
      })
    });

    setNotice("המשימה שובצה לעובדים בהצלחה");

    setManagingTaskId(null);
    setInboxWorkerIds([]);
    setInboxWorkerChoice("");
    setInboxDueAt("");
    setInboxStartDueAt("");

    await reload("inbox");

  } catch (err) {
    setError(err.message);
  } finally {
    setBusy(false);
  }
}

async function rejectInboxTask(taskId) {
  const confirmed = window.confirm(
    "האם לדחות את הבקשה הזאת?"
  );

  if (!confirmed) return;

  setBusy(true);
  setError("");
  setNotice("");

  try {
    await request(`/${taskId}/reject`, {
      method: "POST"
    });

    setNotice("הבקשה נדחתה בהצלחה");
    setRejectTaskId(null);
    setManagingTaskId(null);

    await reload("inbox");

  } catch (err) {
    setError(err.message);
  } finally {
    setBusy(false);
  }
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
                    📥 בקשות הנהל ושיבוץ משימות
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
                <label>תאריך ושעת יעד לתחילת המשימה</label>

                <input
                    type="datetime-local"
                    value={dueAt}
                    onChange={(e) => setDueAt(e.target.value)}
                    disabled={busy}
                    required
                />
                </div>
                
                <div className="picker-section">
                <label>תאריך ושעת יעד לתחילת המשימה</label>

                <input
                    type="datetime-local"
                    value={dueAt}
                    onChange={(e) => setstartDueAt(e.target.value)}
                    disabled={busy}
                    required
                />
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
      <div  className={`tasks-my-card ${
    isTaskOverdue(task) ? "tasks-overdue" : ""
  }`}
  key={task.id}>

        <div className="tasks-my-card-header">
          <h4>{task.title || "משימה ללא שם"}</h4>
          {isTaskOverdue(task) && (
        <span className="tasks-overdue-label">
          ⚠️ המשימה באיחור
        </span>
      )}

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
  <>
    
<div className="tasks-finish-notes">
  <label htmlFor={`finish-note-${task.id}`}>
    📝 הערות בסיום המשימה
  </label>

  <textarea
    id={`finish-note-${task.id}`}
    rows={3}
    maxLength={5000}
    placeholder="מה בוצע? האם היו בעיות או דברים שדורשים טיפול?"
    value={finishNotes[task.id] || ""}
    disabled={busy}
    onChange={(e) =>
      setFinishNotes((prev) => ({
        ...prev,
        [task.id]: e.target.value
      }))
    }
  />
</div>

    {task.photo_required_at_finish && (
      <div className="tasks-finish-photo-section">
        <strong>📷 צילום בסיום המשימה — חובה</strong>

        <div className="tasks-finish-photo-actions">
          <label className="tasks-photo-button">
            📷 פתח מצלמה
            <input
              type="file"
              accept="image/*"
              capture="environment"
              disabled={busy}
              onChange={(e) =>
                setFinishPhotoFiles(prev => ({
                  ...prev,
                  [task.id]: e.target.files?.[0] || null
                }))
              }
            />
          </label>

          <label className="tasks-photo-button">
            📁 בחר תמונה
            <input
              type="file"
              accept="image/jpeg,image/png,image/webp"
              disabled={busy}
              onChange={(e) =>
                setFinishPhotoFiles(prev => ({
                  ...prev,
                  [task.id]: e.target.files?.[0] || null
                }))
              }
            />
          </label>
        </div>

        {finishPhotoFiles[task.id] && (
          <div className="tasks-photo-preview">
            <span>
              נבחרה תמונה: {finishPhotoFiles[task.id].name}
            </span>
          </div>
        )}

        {!finishPhotoFiles[task.id] &&
          (task.finish_photos?.length || 0) > 0 && (
            <div className="form-message">
              ✅ כבר נשמרה תמונת סיום למשימה
            </div>
          )}
      </div>
    )}

    <button
      type="button"
      className="tasks-action-button tasks-finish-button"
      disabled={
        busy ||
        (
          task.photo_required_at_finish &&
          !finishPhotoFiles[task.id] &&
          !(task.finish_photos?.length > 0)
        )
      }
      onClick={() =>
        task.photo_required_at_finish
          ? finishTaskWithPhoto(task)
          : doAction(task.id, "finish")
      }
    >
      {busy
        ? "שומר..."
        : task.photo_required_at_finish
          ? "📷 שמור תמונה וסיים משימה"
          : "✅ סיים משימה"}
    </button>
  </>
)}


      </div>
    ))}
  </div>
)}

          
{tab === "inbox" && manager && (
  <div className="tasks-manager-inbox">
    <h3>📥 בקשות הממתינות לשיבוץ</h3>

    {inbox.pending.length === 0 && (
  <p>אין בקשות הממתינות לטיפול.</p>
)}

    {inbox.pending.map((task) => {
      const fields = task.fields || {};
      const isManaging = managingTaskId === task.id;
      const isRejecting = rejectTaskId === task.id;

      return (
        <div className="tasks-my-card" key={task.id}>

          <div className="tasks-my-card-header">
            <h4>{fields["שם משימה"] || "משימה ללא שם"}</h4>
            <span className="tasks-status">
              {fields["סטטוס"]}
            </span>
          </div>

          <p className="tasks-description">
            {fields["תיאור משימה"]}
          </p>

          <div className="tasks-meta">
            <span>עדיפות: {fields["עדיפות"] || "רגילה"}</span>
            {fields["מחסן"] && (
              <span>מחסן: {fields["מחסן"]}</span>
            )}
          </div>

          {(fields["תמונות פתיחה"] || []).length > 0 && (
            <div className="tasks-photo-gallery">
              {fields["תמונות פתיחה"].map((photo) => (
                <a
                  key={photo.id}
                  href={photo.url}
                  target="_blank"
                  rel="noopener noreferrer"
                >
                  <img
                    src={photo.thumbnails?.large?.url || photo.url}
                    alt="תמונת פתיחת המשימה"
                  />
                </a>
              ))}
            </div>
          )}

          <div className="tasks-inbox-actions">
            <button
              type="button"
              className="tasks-action-button"
              disabled={busy}
              onClick={() => {
                setManagingTaskId(isManaging ? null : task.id);
                setRejectTaskId(null);
                setInboxWorkerIds([]);
                setInboxWorkerChoice("");
                setInboxDueAt("");
              }}
            >
              👥 {isManaging ? "סגור שיבוץ" : "שבץ עובדים"}
            </button>

              
        <button
        type="button"
        className="tasks-action-button tasks-reject-button"
        disabled={busy}
        onClick={() => rejectInboxTask(task.id)}
        >
        ✕ דחה בקשה
        </button>

          </div>

          {isManaging && (
            <div className="tasks-manager-fields">
              <label>בחירת עובדים לביצוע המשימה</label>

              <div className="tasks-worker-select-row">
                <select
                  value={inboxWorkerChoice}
                  disabled={busy}
                  onChange={(e) =>
                    setInboxWorkerChoice(e.target.value)
                  }
                >
                  <option value="">בחר עובד מחסן</option>
                  {workers
                    .filter(w => !inboxWorkerIds.includes(w.id))
                    .map(w => (
                      <option key={w.id} value={w.id}>
                        {w.name}
                      </option>
                    ))}
                </select>

                <button
                  type="button"
                  className="tasks-tab"
                  disabled={!inboxWorkerChoice || busy}
                  onClick={() => {
                    setInboxWorkerIds(prev => [
                      ...prev,
                      inboxWorkerChoice
                    ]);
                    setInboxWorkerChoice("");
                  }}
                >
                  + הוסף
                </button>
              </div>

              <div className="tasks-selected-workers">
                {inboxWorkerIds.map(id => (
                  <div className="tasks-worker-chip" key={id}>
                    <span>
                      {workers.find(w => w.id === id)?.name || id}
                    </span>

                    <button
                      type="button"
                      disabled={busy}
                      onClick={() =>
                        setInboxWorkerIds(prev =>
                          prev.filter(x => x !== id)
                        )
                      }
                    >
                      ×
                    </button>
                  </div>
                ))}
              </div>

              
            <label>תאריך ושעת התחלה מתוכננת</label>
            <input
              type="datetime-local"
              value={inboxStartDueAt}
              disabled={busy}
              onChange={(e) => setInboxStartDueAt(e.target.value)}
            />

            <label>תאריך ושעת סיום מתוכננת</label>
            <input
              type="datetime-local"
              value={inboxDueAt}
              disabled={busy}
              onChange={(e) => setInboxDueAt(e.target.value)}
/>


              <button
                type="button"
                className="tasks-action-button"
                disabled={busy || !inboxWorkerIds.length || !inboxDueAt}
                onClick={() => assignInboxTask(task.id)}
              >
                ✅ אישור ושיבוץ המשימה
              </button>
            </div>
          )}


        </div>
      );
    })}

<div className="tasks-fixed-section">
  <h3>📌 משימות קבועות לשיבוץ חוזר</h3>

  {inbox.fixed.length === 0 && (
    <p>אין כרגע משימות קבועות.</p>
  )}

  {inbox.fixed.map((task) => {
    const fields = task.fields || {};
    const isManaging = managingTaskId === task.id;

    return (
      <div className="tasks-my-card" key={task.id}>
        <div className="tasks-my-card-header">
          <h4>{fields["שם משימה"] || "משימה ללא שם"}</h4>
          <span className="tasks-status">משימה קבועה</span>
        </div>

        <p className="tasks-description">
          {fields["תיאור משימה"]}
        </p>

        <div className="tasks-meta">
          <span>עדיפות: {fields["עדיפות"] || "רגילה"}</span>

          {fields["מחסן"] && (
            <span>מחסן: {fields["מחסן"]}</span>
          )}
        </div>

        {(fields["תמונת פתיחה"] || []).length > 0 && (
          <div className="tasks-photo-gallery">
            {fields["תמונת פתיחה"].map((photo) => (
              <a
                key={photo.id}
                href={photo.url}
                target="_blank"
                rel="noopener noreferrer"
              >
                <img
                  src={photo.thumbnails?.large?.url || photo.url}
                  alt="תמונת המשימה הקבועה"
                />
              </a>
            ))}
          </div>
        )}

        <button
          type="button"
          className="tasks-action-button"
          disabled={busy}
          onClick={() => {
            setManagingTaskId(isManaging ? null : task.id);
            setInboxWorkerIds([]);
            setInboxWorkerChoice("");
            setInboxDueAt("");
          }}
        >
          {isManaging ? "סגור שיבוץ" : "👥 שבץ משימה קבועה"}
        </button>

        {isManaging && (
          <div className="tasks-manager-fields">
            <label>בחר עובדי מחסן</label>

            <div className="tasks-worker-select-row">
              <select
                value={inboxWorkerChoice}
                disabled={busy}
                onChange={(e) => setInboxWorkerChoice(e.target.value)}
              >
                <option value="">בחר עובד מחסן</option>

                {workers
                  .filter((w) => !inboxWorkerIds.includes(w.id))
                  .map((w) => (
                    <option key={w.id} value={w.id}>
                      {w.name}
                    </option>
                  ))}
              </select>

              <button
                type="button"
                className="tasks-tab"
                disabled={busy || !inboxWorkerChoice}
                onClick={() => {
                  setInboxWorkerIds((prev) => [
                    ...prev,
                    inboxWorkerChoice
                  ]);
                  setInboxWorkerChoice("");
                }}
              >
                + הוסף
              </button>
            </div>

            <div className="tasks-selected-workers">
              {inboxWorkerIds.map((id) => (
                <div className="tasks-worker-chip" key={id}>
                  <span>
                    {workers.find((w) => w.id === id)?.name || id}
                  </span>

                  <button
                    type="button"
                    disabled={busy}
                    onClick={() =>
                      setInboxWorkerIds((prev) =>
                        prev.filter((x) => x !== id)
                      )
                    }
                  >
                    ×
                  </button>
                </div>
              ))}
            </div>

            <label>תאריך ושעת התחלה</label>

            <input
              type="datetime-local"
              value={inboxDueAt}
              disabled={busy}
              onChange={(e) => setInboxStartDueAt(e.target.value)}
            />
            <label>תאריך ושעת סיום</label>

            <input
              type="datetime-local"
              value={inboxDueAt}
              disabled={busy}
              onChange={(e) => setInboxDueAt(e.target.value)}
            />

            <button
              type="button"
              className="tasks-action-button"
              disabled={
                busy ||
                inboxWorkerIds.length === 0 ||
                !inboxDueAt
              }
              onClick={() => assignInboxTask(task.id)}
            >
              {busy
                ? "משבץ עובדים..."
                : "✅ אשר ושבץ משימה קבועה"}
            </button>


            <p className="form-message">
              השיבוץ החוזר יופעל לאחר התאמת השרת
              ליצירת שיבוצים חדשים למשימות קבועות.
            </p>
          </div>
        )}
      </div>
    );
  })}
</div>

  </div>
)}

        </div>
      </div>
    </div>
  );
}
