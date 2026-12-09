from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.responses import HTMLResponse, FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from typing import Optional
from pathlib import Path
from datetime import date, datetime
import sqlite3, json, shutil, zipfile, io, os, re
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "Data"
POLICY_DIR = DATA / "Policies"
BACKUP_DIR = DATA / "Backups"
EXPORT_DIR = ROOT / "Exports"
DB = DATA / "insurance.db"
for p in (DATA, POLICY_DIR, BACKUP_DIR, EXPORT_DIR):
    p.mkdir(parents=True, exist_ok=True)

CATEGORIES = [
    "Property Insurance", "Marine Insurance", "Employee Insurance",
    "Liability Insurance", "Employee Compensation", "Motor Insurance",
    "Engineering Insurance", "Other Insurance"
]

app = FastAPI(title="Insurance Portfolio Manager", version="0.1.0")
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")

def conn():
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys = ON")
    return c

def init_db():
    with conn() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS policies (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          internal_id TEXT UNIQUE,
          category TEXT NOT NULL,
          policy_number TEXT NOT NULL,
          policy_name TEXT,
          insurer TEXT,
          broker TEXT,
          insured_name TEXT,
          insured_entity TEXT,
          branch TEXT,
          description TEXT,
          status TEXT DEFAULT 'Active',
          sum_insured REAL DEFAULT 0,
          currency TEXT DEFAULT 'INR',
          premium REAL DEFAULT 0,
          gst REAL DEFAULT 0,
          total_premium REAL DEFAULT 0,
          payment_date TEXT,
          payment_reference TEXT,
          inception_date TEXT,
          expiry_date TEXT,
          renewal_reminder_days INTEGER DEFAULT 60,
          coverage TEXT,
          exclusions TEXT,
          deductible TEXT,
          sub_limits TEXT,
          warranties TEXT,
          special_clauses TEXT,
          claim_notification TEXT,
          other_conditions TEXT,
          archived INTEGER DEFAULT 0,
          created_at TEXT,
          updated_at TEXT
        );
        CREATE TABLE IF NOT EXISTS documents (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          policy_id INTEGER NOT NULL REFERENCES policies(id) ON DELETE CASCADE,
          filename TEXT NOT NULL,
          stored_path TEXT NOT NULL,
          document_type TEXT DEFAULT 'Supporting document',
          uploaded_at TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_policy_expiry ON policies(expiry_date);
        CREATE INDEX IF NOT EXISTS idx_policy_category ON policies(category);
        """)
        # Add future-proof columns if an earlier development database is opened.
        cols = {r["name"] for r in c.execute("PRAGMA table_info(policies)")}
        if "archived" not in cols:
            c.execute("ALTER TABLE policies ADD COLUMN archived INTEGER DEFAULT 0")

init_db()

def safe_name(s):
    s = re.sub(r"[^A-Za-z0-9._-]+", "_", s or "document").strip("._")
    return (s or "document")[:120]

def policy_folder(row):
    category = safe_name(row["category"])
    pid = safe_name(row["internal_id"] or f"POL-{row['id']:05d}")
    p = POLICY_DIR / category / pid
    p.mkdir(parents=True, exist_ok=True)
    return p

def row_dict(row):
    d = dict(row)
    d["archived"] = bool(d.get("archived", 0))
    return d

@app.get("/", response_class=HTMLResponse)
def home():
    return (ROOT / "static" / "index.html").read_text(encoding="utf-8")

@app.get("/api/categories")
def categories():
    return CATEGORIES

@app.get("/api/dashboard")
def dashboard():
    today = date.today().isoformat()
    with conn() as c:
        rows = c.execute("SELECT * FROM policies WHERE archived=0").fetchall()
    active = 0
    expired = 0
    upcoming = []
    total_premium = 0.0
    for r in rows:
        d = dict(r)
        expiry = d.get("expiry_date") or ""
        if expiry:
            try:
                days = (date.fromisoformat(expiry) - date.today()).days
                if days < 0:
                    expired += 1
                elif (d.get("status") or "Active") == "Active":
                    active += 1
                    if days <= int(d.get("renewal_reminder_days") or 60):
                        upcoming.append({**d, "days_remaining": days})
            except ValueError:
                pass
        elif (d.get("status") or "Active") == "Active":
            active += 1
        total_premium += float(d.get("total_premium") or 0)
    upcoming.sort(key=lambda x: x["days_remaining"])
    return {
        "total_policies": len(rows), "active_policies": active,
        "expired_policies": expired, "upcoming_count": len(upcoming),
        "total_premium": round(total_premium, 2), "upcoming": upcoming[:10]
    }

@app.get("/api/policies")
def list_policies(q: str = "", category: str = "", status: str = "all", include_archived: bool = False):
    sql = "SELECT * FROM policies WHERE 1=1"
    args = []
    if not include_archived:
        sql += " AND archived=0"
    if category:
        sql += " AND category=?"; args.append(category)
    if status == "active":
        sql += " AND status='Active'"
    elif status == "expired":
        sql += " AND expiry_date < ?"; args.append(date.today().isoformat())
    elif status == "archived":
        sql += " AND archived=1"
    if q:
        like = f"%{q}%"
        sql += " AND (policy_number LIKE ? OR policy_name LIKE ? OR insurer LIKE ? OR insured_name LIKE ? OR internal_id LIKE ?)"
        args.extend([like]*5)
    sql += " ORDER BY expiry_date IS NULL, expiry_date ASC, id DESC"
    with conn() as c:
        rows = c.execute(sql, args).fetchall()
    return [row_dict(r) for r in rows]

@app.post("/api/policies")
def create_policy(payload: dict):
    required = ["category", "policy_number"]
    if not payload.get("category") or not payload.get("policy_number"):
        raise HTTPException(400, "Policy category and policy number are required.")
    now = datetime.now().isoformat(timespec="seconds")
    fields = [
      "category","policy_number","policy_name","insurer","broker","insured_name","insured_entity","branch",
      "description","status","sum_insured","currency","premium","gst","total_premium","payment_date",
      "payment_reference","inception_date","expiry_date","renewal_reminder_days","coverage","exclusions",
      "deductible","sub_limits","warranties","special_clauses","claim_notification","other_conditions"
    ]
    vals = [payload.get(k) for k in fields]
    if vals[14] in (None, "", 0):
        vals[14] = (float(vals[12] or 0) + float(vals[13] or 0))
    with conn() as c:
        cur = c.execute(
          f"INSERT INTO policies ({','.join(fields)},created_at,updated_at) VALUES ({','.join(['?']*len(fields))},?,?)",
          vals + [now, now]
        )
        pid = cur.lastrowid
        internal = f"POL-{pid:05d}"
        c.execute("UPDATE policies SET internal_id=? WHERE id=?", (internal, pid))
        row = c.execute("SELECT * FROM policies WHERE id=?", (pid,)).fetchone()
    policy_folder(row)
    return row_dict(row)

@app.put("/api/policies/{pid}")
def update_policy(pid: int, payload: dict):
    fields = [
      "category","policy_number","policy_name","insurer","broker","insured_name","insured_entity","branch",
      "description","status","sum_insured","currency","premium","gst","total_premium","payment_date",
      "payment_reference","inception_date","expiry_date","renewal_reminder_days","coverage","exclusions",
      "deductible","sub_limits","warranties","special_clauses","claim_notification","other_conditions"
    ]
    with conn() as c:
        old = c.execute("SELECT * FROM policies WHERE id=?", (pid,)).fetchone()
        if not old:
            raise HTTPException(404, "Policy not found")
        vals = [payload.get(k, old[k]) for k in fields]
        if vals[14] in (None, "", 0):
            vals[14] = float(vals[12] or 0) + float(vals[13] or 0)
        vals += [datetime.now().isoformat(timespec="seconds"), pid]
        c.execute(f"UPDATE policies SET {','.join(k+'=?' for k in fields)},updated_at=? WHERE id=?", vals)
        row = c.execute("SELECT * FROM policies WHERE id=?", (pid,)).fetchone()
    policy_folder(row)
    return row_dict(row)

@app.post("/api/policies/{pid}/archive")
def archive_policy(pid: int):
    with conn() as c:
        cur = c.execute("UPDATE policies SET archived=1, updated_at=? WHERE id=?",
                        (datetime.now().isoformat(timespec="seconds"), pid))
        if cur.rowcount == 0:
            raise HTTPException(404, "Policy not found")
    return {"ok": True}

@app.post("/api/policies/{pid}/unarchive")
def unarchive_policy(pid: int):
    with conn() as c:
        cur = c.execute("UPDATE policies SET archived=0, updated_at=? WHERE id=?",
                        (datetime.now().isoformat(timespec="seconds"), pid))
        if cur.rowcount == 0:
            raise HTTPException(404, "Policy not found")
    return {"ok": True}

@app.get("/api/policies/{pid}/documents")
def documents(pid: int):
    with conn() as c:
        if not c.execute("SELECT id FROM policies WHERE id=?", (pid,)).fetchone():
            raise HTTPException(404, "Policy not found")
        rows = c.execute("SELECT * FROM documents WHERE policy_id=? ORDER BY id DESC", (pid,)).fetchall()
    return [dict(r) for r in rows]

@app.post("/api/policies/{pid}/documents")
async def upload_document(pid: int, file: UploadFile = File(...), document_type: str = Form("Supporting document")):
    with conn() as c:
        row = c.execute("SELECT * FROM policies WHERE id=?", (pid,)).fetchone()
    if not row:
        raise HTTPException(404, "Policy not found")
    filename = safe_name(file.filename)
    folder = policy_folder(row)
    # Keep files in category/policy folder. Avoid overwriting existing documents.
    target = folder / filename
    stem, suffix = target.stem, target.suffix
    n = 1
    while target.exists():
        target = folder / f"{stem}_{n}{suffix}"; n += 1
    content = await file.read()
    if len(content) > 50 * 1024 * 1024:
        raise HTTPException(413, "File exceeds 50 MB limit.")
    target.write_bytes(content)
    rel = str(target.relative_to(ROOT)).replace("\\", "/")
    with conn() as c:
        cur = c.execute("INSERT INTO documents(policy_id,filename,stored_path,document_type,uploaded_at) VALUES(?,?,?,?,?)",
                        (pid, target.name, rel, document_type, datetime.now().isoformat(timespec="seconds")))
        doc_id = cur.lastrowid
    return {"id": doc_id, "filename": target.name, "stored_path": rel, "document_type": document_type,
            "url": f"/api/documents/{doc_id}/view"}

@app.get("/api/documents/{doc_id}/view")
def view_document(doc_id: int):
    with conn() as c:
        doc = c.execute("SELECT * FROM documents WHERE id=?", (doc_id,)).fetchone()
    if not doc:
        raise HTTPException(404, "Document not found")
    path = (ROOT / doc["stored_path"]).resolve()
    if ROOT.resolve() not in path.parents or not path.exists():
        raise HTTPException(404, "Document file not found")
    media = "application/pdf" if path.suffix.lower() == ".pdf" else "application/octet-stream"
    return FileResponse(path, media_type=media, filename=path.name, content_disposition_type="inline")

@app.delete("/api/documents/{doc_id}")
def delete_document(doc_id: int):
    with conn() as c:
        doc = c.execute("SELECT * FROM documents WHERE id=?", (doc_id,)).fetchone()
        if not doc:
            raise HTTPException(404, "Document not found")
        path = ROOT / doc["stored_path"]
        c.execute("DELETE FROM documents WHERE id=?", (doc_id,))
    if path.exists():
        path.unlink()
    return {"ok": True}

@app.get("/api/export.xlsx")
def export_excel():
    with conn() as c:
        rows = c.execute("SELECT * FROM policies WHERE archived=0 ORDER BY category, policy_number").fetchall()
    wb = Workbook()
    ws = wb.active
    ws.title = "Policy Register"
    headers = list(dict(rows[0]).keys()) if rows else [
        "id","internal_id","category","policy_number","policy_name","insurer","broker","insured_name",
        "insured_entity","branch","description","status","sum_insured","currency","premium","gst","total_premium",
        "payment_date","payment_reference","inception_date","expiry_date","renewal_reminder_days","coverage",
        "exclusions","deductible","sub_limits","warranties","special_clauses","claim_notification","other_conditions",
        "archived","created_at","updated_at"
    ]
    ws.append(headers)
    for r in rows:
        ws.append([r[h] for h in headers])
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="253858")
        cell.alignment = Alignment(wrap_text=True)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    for col in ws.columns:
        letter = get_column_letter(col[0].column)
        max_len = min(max(len(str(x.value or "")) for x in col) + 2, 38)
        ws.column_dimensions[letter].width = max(13, max_len)
    bio = io.BytesIO()
    wb.save(bio); bio.seek(0)
    name = f"Insurance_Policy_Register_{date.today().isoformat()}.xlsx"
    return StreamingResponse(bio, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{name}"'})

@app.get("/api/backup")
def backup():
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    target = BACKUP_DIR / f"Insurance_Backup_{stamp}.zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        if DB.exists():
            z.write(DB, "Data/insurance.db")
        for f in POLICY_DIR.rglob("*"):
            if f.is_file():
                z.write(f, str(f.relative_to(ROOT)))
    return FileResponse(target, filename=target.name, media_type="application/zip")

@app.post("/api/restore")
async def restore_backup(file: UploadFile = File(...)):
    content = await file.read()
    if len(content) > 500 * 1024 * 1024:
        raise HTTPException(413, "Backup exceeds 500 MB.")
    try:
        zf = zipfile.ZipFile(io.BytesIO(content))
        names = zf.namelist()
        allowed = []
        for name in names:
            p = Path(name)
            if p.is_absolute() or ".." in p.parts or not (name == "Data/insurance.db" or name.startswith("Data/Policies/")):
                raise HTTPException(400, "Backup contains an unexpected path.")
            allowed.append(name)
        if "Data/insurance.db" not in allowed:
            raise HTTPException(400, "Backup does not contain the database.")
        # Keep a safety copy before replacing current data.
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        safety = BACKUP_DIR / f"Pre_Restore_{stamp}.zip"
        with zipfile.ZipFile(safety, "w", zipfile.ZIP_DEFLATED) as out:
            if DB.exists(): out.write(DB, "Data/insurance.db")
            for f in POLICY_DIR.rglob("*"):
                if f.is_file(): out.write(f, str(f.relative_to(ROOT)))
        # Validate database before applying it.
        testdb = DATA / "restore_test.db"
        testdb.write_bytes(zf.read("Data/insurance.db"))
        try:
            tc = sqlite3.connect(testdb)
            tc.execute("PRAGMA integrity_check")
            tc.close()
        finally:
            testdb.unlink(missing_ok=True)
        shutil.rmtree(POLICY_DIR, ignore_errors=True)
        POLICY_DIR.mkdir(parents=True, exist_ok=True)
        for name in allowed:
            dest = ROOT / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(zf.read(name))
        return {"ok": True, "message": "Backup restored. Restart the application if it was open during restoration."}
    except zipfile.BadZipFile:
        raise HTTPException(400, "Invalid backup ZIP file.")

@app.get("/api/health")
def health():
    return {"ok": True, "version": "0.1.0"}
