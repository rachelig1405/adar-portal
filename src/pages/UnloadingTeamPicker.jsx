import { useState } from "react";

/**
 * value: { internal: [Airtable worker record IDs], external: [{name, company_id}] }
 * workers: [{id,label}], companies: [{id,label}]
 */
export default function UnloadingTeamPicker({ title, value, onChange, workers = [], companies = [], disabled = false }) {
  const [employeeChoice, setEmployeeChoice] = useState("");
  const [companyChoice, setCompanyChoice] = useState("");
  const [externalName, setExternalName] = useState("");
  const [showExternal, setShowExternal] = useState(false);

  const internal = value?.internal || [];
  const external = value?.external || [];
  const workerName = (id) => workers.find((w) => w.id === id)?.label || id;
  const companyName = (id) => companies.find((c) => c.id === id)?.label || id;

  
function addInternal(workerId) {
  if (!workerId || internal.includes(workerId)) return;

  onChange({
    internal: [...internal, workerId],
    external
  });

  setEmployeeChoice("");
}


  function addExternal() {
    const name = externalName.trim();
    if (!name || !companyChoice) return;
    const exists = external.some((w) => w.company_id === companyChoice && w.name.trim().toLocaleLowerCase() === name.toLocaleLowerCase());
    if (exists) return;
    onChange({ internal, external: [...external, { name, company_id: companyChoice }] });
    setExternalName("");
    setCompanyChoice("");
    setShowExternal(false);
  }

  return (
    <section className="unloading-team-role">
      <h4>{title}</h4>
        
        
        <div className="unloading-team-add">
        <select
            value=""
            disabled={disabled}
            onChange={(e) => {
            const workerId = e.target.value;

            if (!workerId || internal.includes(workerId)) return;

            onChange({
                internal: [...internal, workerId],
                external: [...external]
            });
            }}
        >
            <option value="">בחר עובד מתוך עובדי החברה</option>

            {workers
            .filter((w) => !internal.includes(w.id))
            .map((w) => (
                <option key={w.id} value={w.id}>
                {w.label}
                </option>
            ))}
        </select>
        </div>


      <div className="unloading-team-chips">
        {internal.map((id) => (
          <span key={id} className="unloading-team-chip">
            {workerName(id)}
            <button type="button" disabled={disabled} aria-label={`הסר ${workerName(id)}`} onClick={() => onChange({ internal: internal.filter((x) => x !== id), external })}>×</button>
          </span>
        ))}
        {external.map((person, i) => (
          <span key={`${person.company_id}:${person.name}:${i}`} className="unloading-team-chip external">
            {person.name} ({companyName(person.company_id)})
            <button type="button" disabled={disabled} aria-label={`הסר ${person.name}`} onClick={() => onChange({ internal, external: external.filter((_, j) => j !== i) })}>×</button>
          </span>
        ))}
      </div>
      <button type="button" disabled={disabled} className="unloading-external-toggle" onClick={() => setShowExternal((v) => !v)}>
        {showExternal ? "סגור עובד חיצוני" : "+ הוסף עובד חיצוני"}
      </button>
      {showExternal && (
        <div className="unloading-external-fields">
          <select value={companyChoice} disabled={disabled} onChange={(e) => setCompanyChoice(e.target.value)} aria-label="חברת העובד החיצוני">
            <option value="">בחר חברה מטבלת ספקים</option>
            {companies.map((c) => <option key={c.id} value={c.id}>{c.label}</option>)}
          </select>
          <input value={externalName} disabled={disabled} maxLength={150} onChange={(e) => setExternalName(e.target.value)} placeholder="שם העובד החיצוני" />
          <button type="button" disabled={disabled || !companyChoice || !externalName.trim()} onClick={addExternal}>הוסף לרשימת {title}</button>
        </div>
      )}
    </section>
  );
}