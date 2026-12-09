# Changelog

All notable project changes are documented here.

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
