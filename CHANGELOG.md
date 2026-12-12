# Changelog

All notable project changes are documented here.

## [v0.2.1] — Policy upload and visual theme

### Added
- Upload one or more policy PDFs from the new-policy form; selected files attach after the policy record is created.
- Dark/light theme adapted from the 2909.in design system, with system preference support and a persistent theme toggle.

### Improved
- Made policy PDF upload actions prominent in the new-policy form, policy details, and Documents tab.

## [v0.2.0] — Data, documents and recovery

### Added
- Per-user application data directory, first-run copy migration from v0.1.0, and configurable external storage location.
- Streaming multi-file uploads with a 50 MB per-file limit; PDF/image preview and download for other types.
- Safeguarded permanent policy deletion that also removes linked document records and files.
- SQLite snapshot backups and staged restore with archive path, database integrity, foreign-key, and document-reference validation.
- Pre-restore safety ZIPs stored separately from the selected data directory.

### Preserved
- Policy creation/editing, categories, search, dashboard, renewal reminders, Excel export, and archive/unarchive.
- Existing v0.1.0 database and document paths are supported during migration and restore.

## [v0.1.0] — Initial prototype

### Added
- Local browser-based insurance portfolio application using FastAPI and SQLite.
- Dashboard, insurance category navigation and searchable policy register.
- Manual policy creation and editing.
- Structured policy coverage, exclusions and terms fields.
- Policy document upload, listing, PDF preview and document deletion.
- Policy archive and unarchive actions.
- Expiry tracking and configurable renewal reminders.
- Excel export and ZIP backup/restore functionality.
- Local folder-based storage for uploaded documents.

### Known limitations
- No permanent-delete action for policy records; archive/unarchive is available.
- Upload Document control is present in the source UI, but was not visible during initial user testing and requires retesting.
- Backup restore requires further end-to-end browser validation with disposable sample data.
- OCR, automated extraction, claims management, user authentication, multi-user access and automated email reminders are not included.
