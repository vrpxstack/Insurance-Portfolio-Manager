# Insurance Portfolio Manager — v0.2.1

A locally hosted, browser-based application for maintaining an insurance policy register, recording coverage and exclusions, tracking renewals, and managing policy documents.

> **Prototype notice:** Use synthetic data until you have confirmed the backup and restore workflow on your computer. The application has no authentication and is intended only for local, single-computer use.

## Features

- Dashboard with policy counts, premium overview, expiry status and upcoming renewal reminders.
- Insurance category navigation and searchable policy register.
- Manual policy creation and editing, with structured coverage and policy terms.
- Select and attach policy PDFs directly while creating a new policy.
- Policy archive/unarchive and permanent deletion with attached document cleanup.
- Multiple document upload, file listing, PDF and image preview, and download for other formats.
- Excel export of non-archived policy records.
- ZIP backup and staged restore with integrity checks and a pre-restore safety copy.
- Per-user data storage, with an option to copy data to an external directory.
- Dark/light theme adapted from the 2909.in shared design system.

## Requirements and startup

- Windows 10 or Windows 11
- Python 3.10 or newer, available through `py -3` or `python`
- Internet access on first launch to install the Python packages

Double-click `run.bat`, then open `http://127.0.0.1:8000` if it does not open automatically. Keep the command window open while using the application. The server binds to `127.0.0.1` only.

## Data location and migration

New installs store application data under `%LOCALAPPDATA%\InsurancePortfolioManager\Data` (normally `C:\Users\<you>\AppData\Local\InsurancePortfolioManager\Data`). The data directory contains the SQLite database, policy documents, backups, and exports.

If v0.1.0 data exists in the project’s `Data` folder and no database exists at the new default location, startup copies it to the new location. The original project `Data` folder is retained as a fallback. Use **Data location** in the application to copy data to an empty folder on another local or network drive. The application refuses to overwrite a non-empty destination. You can also set `INSURANCE_PORTFOLIO_DATA_DIR` before launch; this environment setting takes precedence and disables the in-app location change.

The separate application setting is stored in `%LOCALAPPDATA%\InsurancePortfolioManager\settings.json`. Keep the selected data directory secure: it may contain confidential policy, financial, and personal information. Do not commit it or its contents to source control.

## Documents

Upload one or more files from a policy’s detail window. Each file is streamed to storage and limited to 50 MB. PDF and common raster image files (PNG, JPEG, GIF, WebP) can be previewed in the detail viewer; other formats are downloaded. Deleting a document removes its index entry and stored file. Permanently deleting a policy also removes its attached documents and folder.

## Backup and restore

Use **Backup** to download a ZIP containing a consistent SQLite snapshot and policy documents. **Restore** accepts ZIPs produced by this application, checks archive paths, verifies SQLite integrity and policy/document references, stages the replacement, and swaps it into place after validation. The existing local backup history is retained. A separate pre-restore ZIP is kept under `%LOCALAPPDATA%\InsurancePortfolioManager\PreRestoreBackups`.

Restore replaces the current policies and documents with the contents of the selected backup. Try the workflow with disposable sample data before relying on it for business records. Do not interrupt the application during restore.

## Development

```bash
py -3 -m venv .venv
.venv\\Scripts\\activate
python -m pip install -r requirements.txt
uvicorn app:app --host 127.0.0.1 --port 8000
```

## Security and scope

- There is no user authentication or role-based access control. Do not expose the server to a company network or the public internet.
- Permanent policy deletion cannot be undone; create a backup first if a record may be needed later.
- OCR, policy extraction, claims management, multi-user deployment, and automated email reminders are not included.
