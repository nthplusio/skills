# Amp decisions document

Use the `artifact-document` destination from discovery. Run `publication --document` and check `document` before publishing. For a new page, list this thread's artifacts first to avoid duplicates, then publish a document titled “Decisions” with `content_path` set to the returned `path`. For an existing page, read its canonical URL and update it with the returned artifact ID and `base_revision`. Preserve comments and reconcile any edits before replacing content. Never overwrite a project overview or review report.

Record the canonical URL with `publish URL --revision HASH`. Use the file revision from `publication` before upload, not the artifact revision. If the file changed, update the same artifact again with the latest file. Link it in the reply. A failed upload or unavailable tool leaves publication outstanding.
