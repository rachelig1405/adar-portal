import { useEffect, useRef, useState } from 'react';
import { API_URL } from '../config';

const EXT = /\.(jpg|jpeg|png|webp|bmp|tif|tiff)$/i;
const BATCH_SIZE = 10;

export default function ImagesToExcel({ onClose }) {
  const [images, setImages] = useState([]);
  const [includeSubfolders, setIncludeSubfolders] = useState(false);
  const [jobId, setJobId] = useState('');
  const [phase, setPhase] = useState('idle');
  const [progress, setProgress] = useState({});
  const [uploaded, setUploaded] = useState(0);
  const [error, setError] = useState('');
  const uploadActive = useRef(false);

  async function api(path, options={}) {
    const response = await fetch(`${API_URL}/api/images-excel${path}`, {
      credentials: 'include', ...options
    });
    if (!response.ok) {
      const body = await response.json().catch(() => ({}));
      throw new Error(typeof body.detail === 'string' ? body.detail : `HTTP ${response.status}`);
    }
    return response.json();
  }

  function selectFolder(e) {
    const selected = Array.from(e.target.files || []);
    const accepted = selected.filter((f) => {
      if (!EXT.test(f.name)) return false;
      if (includeSubfolders) return true;
      const parts = (f.webkitRelativePath || f.name).split('/');
      return parts.length <= 2;
    }).sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true }));
    setImages(accepted);
    setError('');
    setJobId('');
    setPhase('idle');
    setUploaded(0);
  }

  async function start() {
    if (uploadActive.current || images.length === 0) return;
    uploadActive.current = true;
    setPhase('uploading');
    setError('');
    setUploaded(0);
    try {
      const created = await api('/jobs', { method: 'POST' });
      setJobId(created.job_id);
      for (let i = 0; i < images.length; i += BATCH_SIZE) {
        const form = new FormData();
        const batch = images.slice(i, i + BATCH_SIZE);
        batch.forEach((file) => form.append('files', file, file.name));
        // File.lastModified is milliseconds since Unix epoch from the browser.
        // Sending it explicitly preserves the source timestamp on Render.
        form.append('file_metadata', JSON.stringify(batch.map((file) => ({
          last_modified_ms: file.lastModified
        }))));
        await api(`/jobs/${created.job_id}/files`, { method: 'POST', body: form });
        setUploaded(Math.min(images.length, i + BATCH_SIZE));
      }
      await api(`/jobs/${created.job_id}/start`, { method: 'POST' });
      setPhase('queued');
    } catch (e) {
      setError(e.message || 'שגיאה בהעלאת התמונות');
      setPhase('error');
    } finally {
      uploadActive.current = false;
    }
  }

  useEffect(() => {
    if (!jobId || !['queued', 'processing', 'finalizing'].includes(phase)) return;
    let cancelled = false;
    const check = async () => {
      try {
        const state = await api(`/jobs/${jobId}/status`);
        if (!cancelled) {
          setProgress(state);
          if (state.status === 'failed') {
            setError(state.error || 'עיבוד הקובץ נכשל');
            setPhase('error');
          } else {
            setPhase(state.status);
          }
        }
      } catch (e) {
        if (!cancelled) setError(`בדיקת מצב נכשלה: ${e.message}`);
      }
    };
    check();
    const timer = setInterval(check, 2000);
    return () => { cancelled = true; clearInterval(timer); };
  }, [jobId, phase]);

  async function download() {
    try {
      const response = await fetch(`${API_URL}/api/images-excel/jobs/${jobId}/download`, { credentials: 'include' });
      if (!response.ok) throw new Error(`שגיאת הורדה ${response.status}`);
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = 'images_catalog.xlsx';
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch(e) { setError(e.message); }
  }

  return (
    <div className="modal-backdrop" dir="rtl">
      <div className="form-window picking-window" style={{width:'min(760px,96vw)',padding:0}}>
        <div className="form-header">
          <strong>📊 קטלוג תמונות באקסל</strong>
          <button type="button" onClick={onClose}>חזרה</button>
        </div>
        <div className="order-form" style={{display:'grid',gap:16}}>
          <p>בחרי תיקייה. לכל מק״ט תיווצר שורה אחת. כשיש כמה תמונות לאותו מק״ט, תיבחר התמונה עם תאריך השינוי המאוחר ביותר. התאריך יוצג בעמודה C.</p>
          <label style={{display:'flex',alignItems:'center',gap:8}}>
            <input type="checkbox" style={{width:'auto'}} checked={includeSubfolders} disabled={phase!=='idle' && phase!=='error'} onChange={e => setIncludeSubfolders(e.target.checked)}/>
            לכלול גם תמונות מתיקיות משנה
          </label>
          <input key={includeSubfolders ? 'with-sub' : 'no-sub'} type="file" webkitdirectory="" directory="" multiple onChange={selectFolder} disabled={uploadActive.current || ['uploading','queued','processing','finalizing'].includes(phase)}/>
          <div>נבחרו <strong>{images.length.toLocaleString('he-IL')}</strong> תמונות</div>
          <button className="save-button" type="button" disabled={!images.length || uploadActive.current || ['uploading','queued','processing','finalizing'].includes(phase)} onClick={start}>
            העלה תמונות והכן Excel
          </button>
          {phase === 'uploading' && <p>העלאה: {uploaded} מתוך {images.length}</p>}
          {['queued','processing','finalizing','done'].includes(phase) && (
            <div className="form-message">
              <strong>{phase==='queued'?'ממתין בתור':phase==='processing'?'מעבד תמונות':phase==='finalizing'?'סוגר את קובץ האקסל':'הקובץ מוכן'}</strong>
              <p>{progress.progress || 0} מתוך {progress.total || images.length} תמונות</p>
              <p>מק״טים ייחודיים: {progress.total || 0} | כפילויות שדולגו: {progress.duplicates_skipped || 0}</p>
              <p>הוטמעו: {progress.embedded || 0} | שגיאות תמונה: {progress.failed || 0}</p>
              {phase==='processing' && <progress max={progress.total || 1} value={progress.progress || 0} style={{width:'100%'}}/>}
            </div>
          )}
          {phase === 'done' && <button className="save-button" type="button" onClick={download}>⬇ הורד קובץ Excel</button>}
          {error && <div className="form-error">{error}</div>}
          <small>ניתן להמשיך לעבוד בפורטל בזמן העיבוד. קובצי המקור והפלט נשמרים זמנית בשרת עד לניקוי.</small>
        </div>
      </div>
    </div>
  );
}
