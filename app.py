from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.responses import HTMLResponse, FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pathlib import Path
from datetime import date, datetime
import sqlite3, json, shutil, zipfile, io, os, re, tempfile
from pathlib import PurePosixPath
from contextlib import contextmanager
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter

ROOT = Path(__file__).resolve().parent

def app_config_dir():
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
    return (Path(base) / "InsurancePortfolioManager") if base else (Path.home() / ".insurance-portfolio-manager")

CONFIG_DIR = app_config_dir()
CONFIG_FILE = CONFIG_DIR / "settings.json"
CONFIG_DIR.mkdir(parents=True, exist_ok=True)

def configured_data_dir():
    configured = os.environ.get("INSURANCE_PORTFOLIO_DATA_DIR")
    if not configured and CONFIG_FILE.exists():
        try:
            configured = json.loads(CONFIG_FILE.read_text(encoding="utf-8")).get("data_directory")
        except (OSError, ValueError, AttributeError):
            configured = None
    default = (Path(os.environ["LOCALAPPDATA"]) / "InsurancePortfolioManager" / "Data"
               if os.environ.get("LOCALAPPDATA") else Path.home() / ".insurance-portfolio-manager" / "Data")
    target = Path(configured).expanduser() if configured else default
    target = target.resolve()
    legacy = (ROOT / "Data").resolve()
    # First-run migration copies the old v0.1.0 data while leaving the source untouched.
    legacy_has_data = legacy.is_dir() and any(item.is_file() for item in legacy.rglob("*"))
    if not configured and legacy_has_data and not (target / "insurance.db").exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            shutil.copytree(legacy, target)
        else:
            for item in legacy.rglob("*"):
                if item.is_file():
                    dest = target / item.relative_to(legacy)
                    if not dest.exists():
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(item, dest)
    return target

DATA = configured_data_dir()
_restore_previous = DATA.with_name(DATA.name + ".pre-restore")
if not DATA.exists() and _restore_previous.exists():
    os.replace(_restore_previous, DATA)
POLICY_DIR = DATA / "Policies"
BACKUP_DIR = DATA / "Backups"
EXPORT_DIR = DATA / "Exports"
DB = DATA / "insurance.db"

def ensure_data_dirs():
    for p in (DATA, POLICY_DIR, BACKUP_DIR, EXPORT_DIR):
        p.mkdir(parents=True, exist_ok=True)

ensure_data_dirs()

CATEGORIES = [
    "Property Insurance", "Marine Insurance", "Employee Insurance",
    "Liability Insurance", "Employee Compensation", "Motor Insurance",
    "Engineering Insurance", "Other Insurance"
]

app = FastAPI(title="Insurance Portfolio Manager", version="0.2.0")
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")

@contextmanager
def conn():
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys = ON")
    try:
        yield c
        c.commit()
    except Exception:
        c.rollback()
        raise
    finally:
        c.close()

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

def document_path(stored_path):
    # v0.1.0 stored paths include the repository-relative "Data/" prefix.
    rel = Path(stored_path)
    if rel.is_absolute() or ".." in rel.parts:
        raise HTTPException(404, "Document file not found")
    if rel.parts and rel.parts[0].lower() == "data":
        rel = Path(*rel.parts[1:])
    path = (DATA / rel).resolve()
    if DATA.resolve() not in path.parents:
        raise HTTPException(404, "Document file not found")
    return path

def row_dict(row):
    d = dict(row)
    d["archived"] = bool(d.get("archived", 0))
    return d

@app.get("/", response_class=HTMLResponse)
def home():
    return (ROOT / "static" / "index.html").read_text(encoding="utf-8")

@app.get("/api/settings/data-directory")
def get_data_directory():
    return {"path": str(DATA), "configurable": not bool(os.environ.get("INSURANCE_PORTFOLIO_DATA_DIR"))}

@app.put("/api/settings/data-directory")
def set_data_directory(payload: dict):
    global DATA, POLICY_DIR, BACKUP_DIR, EXPORT_DIR, DB
    if os.environ.get("INSURANCE_PORTFOLIO_DATA_DIR"):
        raise HTTPException(409, "The data directory is controlled by INSURANCE_PORTFOLIO_DATA_DIR.")
    raw = str(payload.get("path") or "").strip()
    if not raw:
        raise HTTPException(400, "Enter a data directory path.")
    target = Path(raw).expanduser().resolve()
    source = ROOT.resolve()
    try:
        target.relative_to(source)
        raise HTTPException(400, "Choose a data directory outside the application folder.")
    except ValueError:
        pass
    try:
        source.relative_to(target)
        raise HTTPException(400, "The data directory cannot contain the application folder.")
    except ValueError:
        pass
    if target == CONFIG_DIR.resolve() or CONFIG_DIR.resolve() in target.parents:
        raise HTTPException(400, "Choose a data directory separate from application settings.")
    if target == DATA.resolve():
        return {"ok": True, "path": str(DATA), "message": "This is already the active data directory."}
    if (target / "insurance.db").exists():
        raise HTTPException(409, "That directory already contains an insurance database. Choose an empty directory to avoid overwriting data.")
    if target.exists() and any(target.iterdir()):
        raise HTTPException(409, "Choose an empty directory. Existing files will not be overwritten.")

    target.parent.mkdir(parents=True, exist_ok=True)
    stage = target.with_name(target.name + ".ipm-migration")
    if stage.exists():
        raise HTTPException(409, "A previous data migration staging folder exists. Move it aside before retrying.")
    try:
        shutil.copytree(DATA, stage)
        if target.exists():
            target.rmdir()
        os.replace(stage, target)
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        tmp = CONFIG_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps({"data_directory": str(target)}, indent=2), encoding="utf-8")
        os.replace(tmp, CONFIG_FILE)
    except Exception as exc:
        if stage.exists():
            shutil.rmtree(stage, ignore_errors=True)
        raise HTTPException(500, f"Could not move the application data: {exc}")

    DATA = target
    POLICY_DIR = DATA / "Policies"
    BACKUP_DIR = DATA / "Backups"
    EXPORT_DIR = DATA / "Exports"
    DB = DATA / "insurance.db"
    ensure_data_dirs()
    init_db()
    return {"ok": True, "path": str(DATA), "message": "Data copied to the new location. The original files were retained."}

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

@app.delete("/api/policies/{pid}")
def permanently_delete_policy(pid: int):
    with conn() as c:
        row = c.execute("SELECT * FROM policies WHERE id=?", (pid,)).fetchone()
        if not row:
            raise HTTPException(404, "Policy not found")
        folder = POLICY_DIR / safe_name(row["category"]) / safe_name(row["internal_id"] or f"POL-{pid:05d}")
        attached_files = [document_path(r["stored_path"]) for r in
                          c.execute("SELECT stored_path FROM documents WHERE policy_id=?", (pid,)).fetchall()]
        c.execute("DELETE FROM policies WHERE id=?", (pid,))
    # The FK cascade removes the document index rows; delete only this policy's folder.
    safe_root = POLICY_DIR.resolve()
    for path in attached_files:
        if path.exists() and path.is_file():
            path.unlink()
        parent = path.parent
        while parent != safe_root and safe_root in parent.parents:
            try:
                parent.rmdir()
            except OSError:
                break
            parent = parent.parent
    resolved = folder.resolve()
    if safe_root in resolved.parents and resolved.exists():
        shutil.rmtree(resolved)
    return {"ok": True, "message": "Policy and its attached documents were permanently deleted."}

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
    while True:
        try:
            stream = target.open("xb")
            break
        except FileExistsError:
            target = folder / f"{stem}_{n}{suffix}"; n += 1
    size = 0
    try:
        with stream:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                size += len(chunk)
                if size > 50 * 1024 * 1024:
                    raise HTTPException(413, "File exceeds 50 MB limit.")
                stream.write(chunk)
        rel = target.relative_to(DATA).as_posix()
        with conn() as c:
            cur = c.execute("INSERT INTO documents(policy_id,filename,stored_path,document_type,uploaded_at) VALUES(?,?,?,?,?)",
                            (pid, target.name, rel, document_type, datetime.now().isoformat(timespec="seconds")))
            doc_id = cur.lastrowid
    except Exception:
        target.unlink(missing_ok=True)
        raise
    return {"id": doc_id, "filename": target.name, "stored_path": rel, "document_type": document_type,
            "url": f"/api/documents/{doc_id}/view"}

@app.get("/api/documents/{doc_id}/view")
def view_document(doc_id: int, download: bool = False):
    with conn() as c:
        doc = c.execute("SELECT * FROM documents WHERE id=?", (doc_id,)).fetchone()
    if not doc:
        raise HTTPException(404, "Document not found")
    path = document_path(doc["stored_path"])
    if not path.exists() or not path.is_file():
        raise HTTPException(404, "Document file not found")
    preview_types = {".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg",
                     ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp"}
    media = preview_types.get(path.suffix.lower(), "application/octet-stream")
    response = FileResponse(path, media_type=media, filename=path.name,
                            content_disposition_type="attachment" if download or media == "application/octet-stream" else "inline")
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response

@app.delete("/api/documents/{doc_id}")
def delete_document(doc_id: int):
    with conn() as c:
        doc = c.execute("SELECT * FROM documents WHERE id=?", (doc_id,)).fetchone()
        if not doc:
            raise HTTPException(404, "Document not found")
        path = document_path(doc["stored_path"])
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
    write_backup(target)
    return FileResponse(target, filename=target.name, media_type="application/zip")

def write_backup(target: Path):
    fd, snapshot_name = tempfile.mkstemp(prefix="ipm-snapshot-", suffix=".db", dir=CONFIG_DIR)
    os.close(fd)
    snapshot = Path(snapshot_name)
    try:
        with conn() as source:
            dest = sqlite3.connect(snapshot)
            try:
                source.backup(dest)
            finally:
                dest.close()
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
            z.write(snapshot, "Data/insurance.db")
            if POLICY_DIR.exists():
                for f in POLICY_DIR.rglob("*"):
                    if f.is_file():
                        z.write(f, "Data/" + f.relative_to(DATA).as_posix())
    finally:
        snapshot.unlink(missing_ok=True)

def validate_restore_archive(zf: zipfile.ZipFile):
    names = set()
    total = 0
    db_name = None
    policy_files = set()
    for info in zf.infolist():
        normalized = info.filename.replace("\\", "/")
        path = PurePosixPath(normalized)
        if ("\x00" in normalized or path.is_absolute() or re.match(r"^[A-Za-z]:", normalized)
                or ".." in path.parts or normalized.startswith("//")):
            raise HTTPException(400, "Backup contains an unsafe path.")
        if info.is_dir():
            continue
        if normalized in names:
            raise HTTPException(400, "Backup contains duplicate file paths.")
        names.add(normalized)
        total += info.file_size
        if total > 2 * 1024 * 1024 * 1024:
            raise HTTPException(413, "Backup expands beyond the 2 GB restore limit.")
        if normalized in {"Data/insurance.db", "insurance.db"}:
            if db_name is not None:
                raise HTTPException(400, "Backup contains more than one database.")
            db_name = info.filename
        elif normalized.startswith("Data/Policies/"):
            policy_files.add(normalized[len("Data/"):])
        elif normalized.startswith("Policies/"):
            policy_files.add(normalized)
        else:
            raise HTTPException(400, "Backup contains an unexpected path.")
    if not db_name:
        raise HTTPException(400, "Backup does not contain the database.")
    return db_name, policy_files

def validate_database(path: Path, policy_files: set[str]):
    try:
        c = sqlite3.connect(path)
        integrity = c.execute("PRAGMA integrity_check").fetchone()
        if not integrity or integrity[0] != "ok":
            raise HTTPException(400, "Backup database failed the integrity check.")
        tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {"policies", "documents"}.issubset(tables):
            raise HTTPException(400, "Backup database is missing required tables.")
        policy_columns = {r[1] for r in c.execute("PRAGMA table_info(policies)")}
        document_columns = {r[1] for r in c.execute("PRAGMA table_info(documents)")}
        if not {"id", "internal_id", "category", "policy_number", "archived"}.issubset(policy_columns):
            raise HTTPException(400, "Backup policies table is missing required columns.")
        if not {"id", "policy_id", "filename", "stored_path", "document_type", "uploaded_at"}.issubset(document_columns):
            raise HTTPException(400, "Backup documents table is missing required columns.")
        if c.execute("PRAGMA foreign_key_check").fetchone():
            raise HTTPException(400, "Backup database contains broken policy/document references.")
        for stored_path, in c.execute("SELECT stored_path FROM documents"):
            rel = PurePosixPath(str(stored_path).replace("\\", "/"))
            if rel.is_absolute() or ".." in rel.parts:
                raise HTTPException(400, "Backup database contains an unsafe document path.")
            parts = rel.parts[1:] if rel.parts and rel.parts[0].lower() == "data" else rel.parts
            if not parts or parts[0] != "Policies" or PurePosixPath(*parts).as_posix() not in policy_files:
                raise HTTPException(400, "Backup is missing a document referenced by its database.")
    except sqlite3.DatabaseError as exc:
        raise HTTPException(400, f"Backup database could not be read: {exc}")
    finally:
        if "c" in locals():
            c.close()

@app.post("/api/restore")
async def restore_backup(file: UploadFile = File(...)):
    fd, upload_name = tempfile.mkstemp(prefix="ipm-restore-upload-", suffix=".zip", dir=CONFIG_DIR)
    os.close(fd)
    upload = Path(upload_name)
    size = 0
    try:
        with upload.open("wb") as out:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                size += len(chunk)
                if size > 1024 * 1024 * 1024:
                    raise HTTPException(413, "Backup exceeds the 1 GB upload limit.")
                out.write(chunk)
        with zipfile.ZipFile(upload) as zf:
            db_name, policy_files = validate_restore_archive(zf)
            stage = DATA.with_name(DATA.name + ".restore-staging")
            if stage.exists():
                raise HTTPException(409, "A previous restore staging folder exists. Move it aside before retrying.")
            stage.mkdir(parents=True)
            try:
                db_target = stage / "insurance.db"
                with db_target.open("wb") as out:
                    shutil.copyfileobj(zf.open(db_name), out)
                validate_database(db_target, policy_files)
                for info in zf.infolist():
                    normalized = info.filename.replace("\\", "/")
                    if info.is_dir() or normalized in {"Data/insurance.db", "insurance.db"}:
                        continue
                    rel = normalized[len("Data/"):] if normalized.startswith("Data/") else normalized
                    dest = stage / Path(*PurePosixPath(rel).parts)
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    with zf.open(info) as src, dest.open("wb") as out:
                        shutil.copyfileobj(src, out)
                (stage / "Backups").mkdir(exist_ok=True)
                (stage / "Exports").mkdir(exist_ok=True)
                # Retain local backup history; backup ZIPs are not recursively backed up.
                if BACKUP_DIR.exists():
                    shutil.copytree(BACKUP_DIR, stage / "Backups", dirs_exist_ok=True)

                stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                safety = CONFIG_DIR / "PreRestoreBackups" / f"Pre_Restore_{stamp}.zip"
                safety.parent.mkdir(parents=True, exist_ok=True)
                write_backup(safety)
                previous = DATA.with_name(DATA.name + ".pre-restore")
                if previous.exists():
                    raise HTTPException(409, "A previous restore recovery folder exists. Move it aside before retrying.")
                os.replace(DATA, previous)
                try:
                    os.replace(stage, DATA)
                except Exception:
                    os.replace(previous, DATA)
                    raise
                shutil.rmtree(previous, ignore_errors=True)
            except Exception:
                if stage.exists():
                    shutil.rmtree(stage, ignore_errors=True)
                raise
        return {"ok": True, "message": f"Backup restored and validated. Pre-restore safety copy: {safety}"}
    except zipfile.BadZipFile:
        raise HTTPException(400, "Invalid backup ZIP file.")
    finally:
        upload.unlink(missing_ok=True)

@app.get("/api/health")
def health():
    return {"ok": True, "version": "0.2.0"}
