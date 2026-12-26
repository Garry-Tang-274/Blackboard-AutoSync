# Changelog

## 1.2.0

- Keep the next scheduled check in place after a manual sync. Changing the interval still updates the Windows task.
- Combine interval and logon triggers within the same Beijing clock hour. Failures and interruptions can retry on the next trigger. Manual sync remains available at any time.
- Review an existing study queue on interval runs as well as daily catch-ups. If the queue is busy, preserve the download result and retry the scan separately.
- Wait for the new page if an SSO redirect interrupts the login check, without clicking the sign-in link twice.
- Ignore old receipts for paused, blocked or skipped batches during reconciliation.

## 1.1.0

- Add same-origin INTL SSO entry detection and an optional one-attempt session-reuse step; passwords, MFA and CAPTCHA remain manual.
- Publish the locally used study queue, timetable window and summary-routing modules with synthetic regression tests.
- Review previously downloaded material when its class enters the current three-calendar-day window, even if no new download occurs.
- Distinguish dispatch, delivery and independently verified archive completion; retain paused and skipped work.
- Add the optional 20:00/logon catch-up scheduler without changing the standard interval-sync entry point.
- Fail runs that cannot read a single selected course page. A successful check with no new files still counts as a sync.
- Match daily reports to the exact attempt, propagate sync exit codes, and keep the study queue optional.
- Scope scheduled tasks to their installation directory. Reuse older daily tasks only when their actions point to this copy.
- Retain pending items across temporary course deselection and apply theory-only routing consistently.
- Accept normalized Drive metadata and require filtered search results for missing trash flags.

## 1.0.0

- Chinese settings interface with course selection, folder picker, school URL, browser mode, request interval, retries, file size limit and page text options.
- Configurable Windows automatic synchronization interval and enable/disable switch.
- Optional verified copying of previously synchronized files when changing the storage root, retaining the old location and refusing conflicting files.
- Nested Blackboard folders, original filenames, SHA-256 verification, incremental updates and version history.
- Live progress report, interruption handling and encrypted local browser session reuse.
- Generic configuration template; personal configuration, reports, sessions and course downloads are excluded from source distributions.
