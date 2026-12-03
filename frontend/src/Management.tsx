import { FormEvent, ReactNode, useEffect, useId, useState } from "react";

type Value = string | number | boolean | null;
type Row = Record<string, Value> & { id: number };
type Fields = Record<string, string | string[]>;
type Catalog = Record<string, Row[]>;

const api = import.meta.env.VITE_API_BASE_URL || "/api";

async function request<T>(path: string, method = "GET", body?: object): Promise<T> {
  const result = await fetch(api + path, {
    method,
    headers: {
      Authorization: "Bearer " + localStorage.getItem("smartcampus_token"),
      "Content-Type": "application/json",
    },
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await result.json();
  if (!result.ok) {
    throw new Error(Array.isArray(data.detail)
      ? data.detail.map((issue: { loc: string[]; msg: string }) =>
        issue.loc.slice(1).join(".") + " — " + issue.msg).join("; ")
      : typeof data.detail === "object" && data.detail
        ? [data.detail.message, ...(data.detail.conflicts ?? [])].filter(Boolean).join(" ")
        : data.detail || "Request failed.");
  }
  return data;
}

function label(key: string) {
  const text = key.replace(/_id$/, "").replaceAll("_", " ");
  return text[0].toUpperCase() + text.slice(1);
}

function rowName(row: Row) {
  return String(row.name || row.full_name || row.room_number || row.employee_id ||
    row.enrollment_number || row.id);
}

function Editor({ fields, catalog = {}, row, save }: {
  fields: Fields;
  catalog?: Catalog;
  row?: Row;
  save: (values: Record<string, Value>) => Promise<void>;
}) {
  const [busy, setBusy] = useState(false);
  const formId = useId();

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const values: Record<string, Value> = {};
    for (const [key, kind] of Object.entries(fields)) {
      const raw = String(data.get(key) ?? "");
      if (kind === "checkbox") values[key] = data.has(key);
      else if (raw && (kind === "number" || kind === "number?" || String(kind).startsWith("@"))) values[key] = Number(raw);
      else if (raw) values[key] = raw;
      else if (row && typeof kind === "string" && kind.endsWith("?")) values[key] = null;
    }
    setBusy(true);
    try { await save(values); } finally { setBusy(false); }
  }

  return <form className="management-form" onSubmit={submit}>
    <fieldset disabled={busy}>
      {Object.entries(fields).map(([key, kind]) => {
        const value = String(row?.[key] ?? "");
        const inputId = formId + "-" + key;
        return <div className="management-field" key={key}>
          <label htmlFor={inputId}>{label(key)}</label>
          {Array.isArray(kind) ? <select id={inputId} name={key} defaultValue={value || kind[0]}>
            {kind.map(option => <option key={option}>{option}</option>)}
          </select> : kind.startsWith("@") ? <select id={inputId} name={key} required defaultValue={value}>
            <option value="">Choose {label(key).toLowerCase()}</option>
            {(catalog[kind.slice(1)] ?? []).map(item =>
              <option value={item.id} key={item.id}>{rowName(item)}</option>)}
          </select> : kind === "checkbox" ? <input id={inputId} name={key} type="checkbox" defaultChecked={row?.[key] === true} />
            : <input id={inputId} name={key} required={!kind.endsWith("?")} type={kind.replace("?", "")}
                defaultValue={value} autoComplete={kind === "password" ? "new-password" : undefined} />}
        </div>;
      })}
      <button className="primary-button" type="submit">{busy ? "Saving…" : "Save"}</button>
    </fieldset>
  </form>;
}

const records: Record<string, Fields> = {
  departments: { name: "text", code: "text" },
  courses: { name: "text", code: "text", department_id: "@departments", duration_years: "number" },
  sections: { name: "text", course_id: "@courses", semester: "number", academic_year: "text", capacity: "number" },
  subjects: { name: "text", code: "text", department_id: "@departments", course_id: "@courses", semester: "number", credits: "number", subject_type: ["theory", "lab"] },
  rooms: { room_number: "text", name: "text?", room_type: "text", capacity: "number", building: "text?", floor: "number?", is_lab: "checkbox" },
  timetable: { section_id: "@sections", subject_id: "@subjects", teacher_id: "@teachers", room_id: "@rooms", day_of_week: "number", start_time: "time", end_time: "time", period_number: "number" },
};

const account = { full_name: "text", email: "email", password: "password" };
const collegeFields = { name: "text", college_code: "text", email: "email?", phone: "tel?", address: "text?", timezone: "text" };

export function ManagementDashboard({ platform, logout }: { platform: boolean; logout: () => void }) {
  const tabs = platform ? ["colleges", "college admins"] : [...Object.keys(records), "users", "assignments", "announcements", "audit"];
  const [tab, setTab] = useState(tabs[0]);
  const [catalog, setCatalog] = useState<Catalog>({});
  const [editing, setEditing] = useState<Row>();
  const [role, setRole] = useState("teacher");
  const [assignment, setAssignment] = useState("subjects");
  const [revision, setRevision] = useState(0);
  const [ready, setReady] = useState(false);
  const [status, setStatus] = useState("");
  const [error, setError] = useState("");

  async function refresh() {
    if (platform) {
      setCatalog({ colleges: await request<Row[]>("/platform/colleges") });
    } else {
      const [academic, timetable, users, audit] = await Promise.all([
        request<Catalog>("/admin/catalog"),
        request<Row[]>("/timetables"),
        request<Row[]>("/admin/users/list"),
        request<Row[]>("/admin/audit"),
      ]);
      setCatalog({ ...academic, timetable, users, audit });
    }
  }

  useEffect(() => {
    refresh().then(() => setReady(true)).catch(err => setError(err.message));
  }, [platform]);

  async function change(action: () => Promise<unknown>) {
    setStatus("");
    setError("");
    try {
      const result = await action();
      setEditing(undefined);
      setRevision(current => current + 1);
      setStatus(typeof result === "object" && result !== null && "created" in result
        ? "Periods added: " + result.created : "Saved.");
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to save.");
    }
  }

  const path = platform ? "/platform/colleges" : tab === "timetable" ? "/timetables" : "/admin/" + tab;
  const fields = tab === "colleges" ? collegeFields : records[tab];
  const userFields: Fields = role === "teacher"
    ? { department_id: "@departments", employee_id: "text", designation: "text?" }
    : role === "student"
      ? { course_id: "@courses", section_id: "@sections", enrollment_number: "text", admission_year: "number", current_semester: "number" }
      : {};

  return <main className="app-shell"><section className="dashboard-card management">
    <header className="dashboard-header">
      <h1>{platform ? "Platform Administration" : "Campus Setup"}</h1>
      <button className="logout-button" onClick={logout}>Sign out</button>
    </header>
    <nav aria-label="Management sections">
      {tabs.map(item => <button key={item} type="button" aria-pressed={tab === item} onClick={() => {
        setTab(item); setEditing(undefined); setStatus(""); setError("");
      }}>{label(item)}</button>)}
    </nav>
    {error && <p className="error-box" role="alert">{error}</p>}
    {status && <p role="status">{status}</p>}
    {!ready && <button onClick={() => refresh().then(() => { setReady(true); setError(""); })
      .catch(err => setError(err.message))}>Reload data</button>}
    {ready && <section className="catalog-panel" key={tab + revision}>
      <h2>{label(tab)}</h2>
      {fields && <>
        <h3>{editing ? "Edit " + rowName(editing) : "Add record"}</h3>
        <Editor key={editing?.id ?? "new"} fields={fields} catalog={catalog}
          row={editing ?? (platform ? { id: 0, timezone: "Asia/Kolkata" } : undefined)}
          save={values => change(() => request(editing ? path + "/" + editing.id : path,
            editing ? "PUT" : "POST", values))} />
        {editing && <button onClick={() => setEditing(undefined)}>Cancel edit</button>}
      </>}
      {tab === "timetable" && <details>
        <summary>Generate weekly timetable</summary>
        <p>Existing periods count toward each subject's weekly target. The schedule starts on Monday.</p>
        <Editor fields={{ section_id: "@sections", lessons_per_subject: "number", start_time: "time",
          end_time: "time", lesson_minutes: "number", last_weekday: "number" }} catalog={catalog}
          row={{ id: 0, lessons_per_subject: 2, start_time: "09:00", end_time: "15:00",
            lesson_minutes: 60, last_weekday: 5 }}
          save={values => change(() => request("/timetables/generate", "POST", values))} />
      </details>}
      {tab === "college admins" && <Editor fields={{ college_id: "@colleges", ...account }} catalog={catalog}
        save={({ college_id, ...values }) => change(() => request("/platform/colleges/" + college_id + "/admins", "POST", values))} />}
      {tab === "users" && <>
        <label>Role <select value={role} onChange={event => setRole(event.target.value)}>
          <option>teacher</option><option>student</option><option>college_admin</option>
        </select></label>
        <Editor key={role} fields={{ ...account, ...userFields }} catalog={catalog}
          save={values => change(() => request("/admin/users", "POST", { ...values, role }))} />
      </>}
      {tab === "assignments" && <>
        <label>Assign to <select value={assignment} onChange={event => setAssignment(event.target.value)}>
          <option value="subjects">Subject</option><option value="sections">Section</option>
        </select></label>
        <Editor key={assignment} fields={{ teacher_id: "@teachers", target_id: "@" + assignment }} catalog={catalog}
          save={values => change(() => request("/admin/teacher-" + assignment, "POST", values))} />
      </>}
      {tab === "announcements" && <Editor fields={{ title: "text", message: "text" }}
        save={values => change(() => request("/notifications/broadcast?" +
          new URLSearchParams({ title: String(values.title), message: String(values.message) }), "POST"))} />}
      {tab === "audit" && <ul className="management-list">
        {(catalog.audit ?? []).map(event => <li key={event.id}>
          {event.action} · Record {event.entity_id} · {event.created_at}
        </li>)}
      </ul>}
      {(fields || tab === "users") && <ul className="management-list">
        {(catalog[tab] ?? []).map(row => <li key={row.id}>
          <span>{tab === "timetable"
            ? [catalog.sections?.find(item => item.id === row.section_id)?.name,
              catalog.subjects?.find(item => item.id === row.subject_id)?.name,
              "Day " + row.day_of_week, row.start_time + "–" + row.end_time].filter(Boolean).join(" · ")
            : rowName(row)}{row.is_active === false ? " · Inactive" : ""}</span>
          {tab === "users" && <button onClick={() => {
            if (!row.is_active || window.confirm("Deactivate " + rowName(row) + "?")) {
              void change(() => request("/admin/users/" + row.id + "/status?is_active=" + !row.is_active, "POST"));
            }
          }}>{row.is_active ? "Deactivate" : "Activate"}</button>}
          {fields && <div>
            <button onClick={() => setEditing(row)}>Edit</button>
            <button onClick={() => {
              if (platform) void change(() => request(path + "/" + row.id + "/status?is_active=" + !row.is_active, "POST"));
              else if (window.confirm("Deactivate " + rowName(row) + "?")) {
                void change(() => request(path + "/" + row.id, "DELETE"));
              }
            }}>{platform && !row.is_active ? "Activate" : "Deactivate"}</button>
          </div>}
        </li>)}
      </ul>}
    </section>}
    {!platform && <CampusTools role="college_admin" />}
  </section></main>;
}

type Notice = { id: number; title: string; message: string; is_read: boolean };
type SubjectReport = { code: string; name: string; total_classes: number; present: number; percentage: number };
type Report = { percentage: number; subjects: SubjectReport[] };

export function CampusTools({ role, sessionId }: { role: string; sessionId?: number }) {
  const [manualStatus, setManualStatus] = useState("");
  const [schedule, setSchedule] = useState<Row[]>();
  const [notices, setNotices] = useState<Notice[]>([]);
  const [report, setReport] = useState<Report>();
  const [error, setError] = useState("");
  const [opened, setOpened] = useState(false);

  function loadNotices() {
    setError("");
    void request<Notice[]>("/notifications").then(items => {
      setNotices(items);
      setOpened(true);
    }).catch(err => setError(err.message));
  }

  function loadReport(path: string) {
    setError("");
    setReport(undefined);
    void request<Report>(path).then(setReport).catch(err => setError(err.message));
  }

  let reportControl: ReactNode;
  if (role === "student") {
    reportControl = <button onClick={() => loadReport("/reports/me/attendance")}>My attendance report</button>;
  } else {
    reportControl = <form onSubmit={event => {
      event.preventDefault();
      loadReport("/reports/students/" + new FormData(event.currentTarget).get("student") + "/attendance");
    }}><label>Student ID <input name="student" type="number" min="1" required /></label>
      <button type="submit">Attendance report</button></form>;
  }

  return <section className="catalog-panel campus-tools">
    <h2>Campus services</h2>
    {role !== "college_admin" && <button onClick={() => {
      setError("");
      void request<Row[]>("/timetables").then(setSchedule).catch(err => setError(err.message));
    }}>My timetable</button>}
    {schedule && (schedule.length ? <ul>{schedule.map(item =>
      <li key={item.id}>{["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"][Number(item.day_of_week) - 1]}
        {" · " + String(item.start_time).slice(0, 5) + "–" + String(item.end_time).slice(0, 5)}
        {" · " + (item.subject_name || "Subject " + item.subject_id)}
        {item.room_number && " · Room " + item.room_number}</li>)}</ul>
      : <p>No classes scheduled.</p>)}
    <button onClick={loadNotices}>Load notifications</button>
    {opened && (!notices.length ? <p>No notifications.</p> : <ul>{notices.map(notice =>
      <li key={notice.id}><strong>{notice.title}</strong><p>{notice.message}</p>
        {!notice.is_read && <button onClick={() => {
          void request("/notifications/" + notice.id + "/read", "POST")
            .then(loadNotices).catch(err => setError(err.message));
        }}>Mark as read</button>}</li>)}</ul>)}
    {reportControl}
    {role === "teacher" && sessionId && <details>
      <summary>Manual attendance for session {sessionId}</summary>
      <Editor fields={{ student_id: "number", status: ["present", "late", "absent"], notes: "text?" }}
        save={async values => {
          setError("");
          setManualStatus("");
          try {
            await request("/attendance/sessions/" + sessionId + "/manual", "POST", { entries: [values] });
            setManualStatus("Manual attendance saved.");
          } catch (err) {
            setError(err instanceof Error ? err.message : "Unable to save attendance.");
          }
        }} />
      {manualStatus && <p role="status">{manualStatus}</p>}
    </details>}
    {error && <p className="error-box" role="alert">{error}</p>}
    {report && <>
      <p>Overall attendance {report.percentage}%</p>
      {report.subjects.length ? <ul>{report.subjects.map(subject =>
        <li key={subject.code}>{subject.name} · {subject.present}/{subject.total_classes} · {subject.percentage}%</li>
      )}</ul> : <p>No classes recorded.</p>}
    </>}
  </section>;
}
