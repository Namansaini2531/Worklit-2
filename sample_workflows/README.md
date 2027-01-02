# Sample `.worklet` Workflows

Every `.worklet` file in this folder is a **verified, portable zip package** (`manifest.json`, `workflow.json`, `prompts/`, `samples/`, `checksums.json`) built strictly with:

- **Logical role templates only** (`{downloads}`, `{documents}`, `{lab_folder}`, `{source_folder}`, `{output_folder}`, etc.) — zero hardcoded user paths, drive letters, or machine names.
- **No secrets, API keys, cookies, browser profiles, or executables.**
- **SHA-256 checksums** covering every file inside the archive, verified automatically before installation.
- **Synthetic sample files only** inside `samples/`.

| File | Risk | API Key Needed | External Domains | Roles Mapped on Your PC |
|---|---|---|---|---|
| `downloads_weekly_cleanup.worklet` | `medium` | No (fully offline) | None | `{downloads}`, `{output_folder}` |
| `study_folder_organizer.worklet` | `medium` | Yes (for `classify`) | None | `{source_folder}`, `{output_folder}` |
| `notes_to_flashcards.worklet` | `medium` | Yes (for `summarise`) | None | `{notes_folder}`, `{output_folder}` |
| `submission_assistant.worklet` | `high` | No | `127.0.0.1:8099` (mock portal) | `{lab_folder}`, `{staging_folder}`, `{output_folder}` |
| `organizer_to_submission.worklet` | `high` | Optional (child steps) | None directly | `{source_folder}`, `{organized_folder}`, `{staging_folder}`, `{output_folder}` |

## How to import on any Windows PC

1. Open Worklet → **Settings** and add at least one **Allowed folder** (for example your own Documents or Downloads test folder).
2. Go to **My workflows** and drag-and-drop any `.worklet` file onto the import zone (or click **Choose .worklet**).
3. Review the verified **checksums, permissions, risk badge, and allowed domains**, map each `{role}` to a folder on your PC, and click **Accept permissions and install**.
4. Open the workflow and run **Test (dry run)** first before running live.

To regenerate these packages deterministically:

```powershell
python scripts/generate_samples.py
```
