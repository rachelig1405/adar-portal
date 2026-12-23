import { useEffect, useId, useRef, useState } from "react";

const API_URL = import.meta.env.VITE_API_URL || "https://adar-portal.onrender.com";
const ENDPOINT = `${API_URL.replace(/\/$/, "")}/api/products/create-pdfs-new`;
const POLL_INTERVAL_MS = 2500;

function discardUpload(token) {
  if (!token) return;
  // The server also expires abandoned uploads if the tab has already closed.
  fetch(`${ENDPOINT}/pending/${encodeURIComponent(token)}`, {
    method: "DELETE",
    keepalive: true,
  }).catch(() => {});
}

function errorText(data, fallback) {
  const detail = data?.detail;
  if (typeof detail === "string" && detail) return detail;
  return detail?.message || fallback;
}

function waitForNextPoll(signal) {
  return new Promise((resolve) => {
    const timer = setTimeout(finish, POLL_INTERVAL_MS);
    function finish() {
      clearTimeout(timer);
      signal.removeEventListener("abort", finish);
      resolve();
    }
    signal.addEventListener("abort", finish, { once: true });
  });
}

async function downloadZip(jobId, signal) {
  const response = await fetch(`${ENDPOINT}/download/${jobId}`, { signal });
  if (!response.ok) {
    const data = await response.json().catch(() => null);
    throw new Error(errorText(data, "הורדת הקובץ נכשלה."));
  }

  const blob = await response.blob();
  if (signal.aborted) return;

  const disposition = response.headers.get("Content-Disposition");
  const match = disposition?.match(/filename="?([^";]+)"?/i);
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = match?.[1] || "product_pdfs_new.zip";
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 30000);
}

const buttonStyle = {
  padding: "13px 18px",
  border: "none",
  borderRadius: "8px",
  background: "#6f35d2",
  color: "#ffffff",
  fontSize: "17px",
  cursor: "pointer",
};

const noticeStyle = {
  marginTop: "18px",
  padding: "12px",
  borderRadius: "8px",
  whiteSpace: "pre-line",
  overflowWrap: "anywhere",
};

export default function CreateOZProductPdfs() {
  const [excelFile, setExcelFile] = useState(null);
  const [loading, setLoading] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [warning, setWarning] = useState("");
  const [progress, setProgress] = useState({ current: 0, total: 0 });

  const requestRef = useRef(null);
  const pendingToken = useRef(null);
  const dialogRef = useRef(null);
  const dialogId = useId();
  const busy = loading || Boolean(warning);

  useEffect(() => {
    return () => {
      requestRef.current?.abort();
      discardUpload(pendingToken.current);
      pendingToken.current = null;
    };
  }, []);

  useEffect(() => {
    if (!warning) return;
    const dialog = dialogRef.current;
    dialog.showModal();
    return () => dialog.close();
  }, [warning]);

  function cancelConfirmation() {
    const token = pendingToken.current;
    if (!token) return;
    pendingToken.current = null;
    setWarning("");
    setMessage("יצירת המדבקות בוטלה. אפשר לבחור קובץ מתוקן ולנסות שוב.");
    discardUpload(token);
  }

  async function pollJobStatus(jobId, signal) {
    while (!signal.aborted) {
      const response = await fetch(`${ENDPOINT}/status/${jobId}`, {
        signal,
        cache: "no-store",
      });
      const data = await response.json().catch(() => null);
      if (signal.aborted) return;
      if (!response.ok || !data?.status) {
        throw new Error(errorText(data, "שגיאה בבדיקת מצב יצירת המדבקות."));
      }
      if (data.status === "failed") {
        throw new Error(data.error || "אירעה שגיאה ביצירת הקבצים.");
      }
      if (data.status === "done") {
        setMessage("הקבצים מוכנים, מוריד את קובץ ה־ZIP...");
        await downloadZip(jobId, signal);
        if (!signal.aborted) setMessage("יצירת המדבקות הסתיימה וההורדה התחילה.");
        return;
      }
      if (data.total > 0) {
        const current = data.progress ?? 0;
        setProgress({ current, total: data.total });
        setMessage(`יוצר מדבקות... ${current} מתוך ${data.total} מוצרים`);
      }
      await waitForNextPoll(signal);
    }
  }

  async function startRequest(form, initialMessage) {
    if (requestRef.current) return;
    const controller = new AbortController();
    requestRef.current = controller;
    const { signal } = controller;
    setLoading(true);
    setMessage(initialMessage);
    setError("");
    setProgress({ current: 0, total: 0 });

    try {
      const response = await fetch(ENDPOINT, {
        method: "POST",
        body: form,
        signal,
      });
      const data = await response.json().catch(() => null);
      if (signal.aborted) return;

      const detail = data?.detail;
      if (
        response.status === 409 &&
        detail?.code === "confirmation_required" &&
        detail.token &&
        detail.message
      ) {
        pendingToken.current = detail.token;
        setWarning(detail.message);
        setMessage("");
        return;
      }
      if (!response.ok || !data?.job_id) {
        throw new Error(errorText(data, "לא ניתן להתחיל ביצירת המדבקות."));
      }

      setMessage("מתחיל ביצירת קובצי ה־PDF...");
      await pollJobStatus(encodeURIComponent(data.job_id), signal);
    } catch (err) {
      if (!signal.aborted) {
        setMessage("");
        setError(
          err instanceof TypeError
            ? "לא ניתן להתחבר לשרת. יש לבדוק את החיבור ולנסות שוב."
            : err.message || "אירעה שגיאה ביצירת הקבצים."
        );
      }
    } finally {
      if (requestRef.current === controller) {
        requestRef.current = null;
        if (!signal.aborted) setLoading(false);
      }
    }
  }

  function handleSubmit(event) {
    event.preventDefault();
    if (requestRef.current || pendingToken.current) return;
    if (!excelFile) {
      setError("צריך לבחור קובץ Excel.");
      return;
    }
    const form = new FormData();
    form.append("excel_file", excelFile);
    startRequest(form, "מעלה ובודק את קובץ ה־Excel...");
  }

  function approveConfirmation() {
    const token = pendingToken.current;
    if (!token || requestRef.current) return;
    pendingToken.current = null;
    setWarning("");
    const form = new FormData();
    form.append("confirmation_token", token);
    startRequest(form, "מאשר יצירת מדבקות מותאמות...");
  }

  const progressPercent = progress.total > 0
    ? Math.min(100, Math.round((progress.current / progress.total) * 100))
    : 5;

  return (
    <div
      dir="rtl"
      lang="he"
      style={{
        maxWidth: "750px",
        margin: "30px auto",
        padding: "25px",
        background: "#fff",
        borderRadius: "14px",
        boxShadow: "0 4px 18px rgba(0,0,0,0.08)",
      }}
    >
      <h2 style={{ marginTop: 0 }}>יצירת תיקי מוצר וקובצי PDF</h2>
      <form onSubmit={handleSubmit}>
        <label style={{ display: "block", marginBottom: "22px" }}>
          <span style={{ display: "block", fontWeight: "bold", marginBottom: "8px" }}>
            קובץ Excel
          </span>
          <input
            type="file"
            accept=".xlsx,.xls"
            disabled={busy}
            style={{ maxWidth: "100%" }}
            onChange={(event) => {
              cancelConfirmation();
              setExcelFile(event.target.files?.[0] || null);
              setError("");
              setMessage("");
            }}
          />
          {excelFile && (
            <span style={{ display: "block", marginTop: "8px", overflowWrap: "anywhere" }}>
              נבחר קובץ <bdi>{excelFile.name}</bdi>
            </span>
          )}
        </label>
        <button
          type="submit"
          disabled={busy}
          style={{
            ...buttonStyle,
            width: "100%",
            ...(busy ? { background: "#777", cursor: "not-allowed" } : {}),
          }}
        >
          {warning ? "ממתין לאישור" : loading ? "מעבד את הקובץ..." : "התחל יצירת קבצים"}
        </button>
      </form>

      {loading && (
        <div
          aria-hidden="true"
          style={{ marginTop: "18px", height: "9px", background: "#eee", borderRadius: "20px", overflow: "hidden" }}
        >
          <div style={{ width: `${progressPercent}%`, height: "100%", background: "#6f35d2", transition: "width .4s ease" }} />
        </div>
      )}
      {message && (
        <div role="status" style={{ ...noticeStyle, background: "#eaf8ed", color: "#176b2c" }}>
          {message}
        </div>
      )}
      {error && (
        <div role="alert" style={{ ...noticeStyle, background: "#fff0f0", color: "#b00020" }}>
          {error}
        </div>
      )}

      <dialog
        ref={dialogRef}
        aria-labelledby={`${dialogId}-title`}
        aria-describedby={`${dialogId}-warning`}
        onCancel={(event) => {
          event.preventDefault();
          cancelConfirmation();
        }}
        style={{
          width: "min(480px, 92vw)",
          maxHeight: "90vh",
          boxSizing: "border-box",
          border: "none",
          borderRadius: "14px",
          padding: "24px",
          background: "#fff",
          color: "#231d32",
          boxShadow: "0 12px 64px rgba(0,0,0,0.25)",
          textAlign: "right",
          overflowWrap: "anywhere",
        }}
      >
        <h3 id={`${dialogId}-title`} style={{ margin: "0 0 8px", fontSize: "21px" }}>
          חסרים נתונים בקובץ
        </h3>
        <bdi>{excelFile?.name}</bdi>
        <p id={`${dialogId}-warning`} style={{ whiteSpace: "pre-line", lineHeight: 1.6 }}>
          {warning}
        </p>
        <div style={{ display: "flex", flexWrap: "wrap", gap: "10px" }}>
          <button
            type="button"
            onClick={cancelConfirmation}
            style={{ ...buttonStyle, background: "#f0edf6", color: "#342452", flex: "1 0 auto" }}
          >
            ביטול
          </button>
          <button type="button" onClick={approveConfirmation} style={{ ...buttonStyle, flex: "2 0 auto" }}>
            המשך ביצירת המדבקות
          </button>
        </div>
      </dialog>
    </div>
  );
}
