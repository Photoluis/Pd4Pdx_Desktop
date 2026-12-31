# Feedback server — setup (author only)

The program sends the feedbacks of the users to a Google Apps Script web app bound to a Google Sheet of the
author. Nothing is sent until a user registers and presses SEND.

1. Google Drive → New → Google Sheets, name it `Pd4Pdx Desktop feedback`.
2. In the sheet: Extensions → Apps Script. Delete the example code, paste `Code.gs` of this folder, save.
3. Deploy → New deployment → type **Web app**:
   - Execute as: **Me**
   - Who has access: **Anyone**
   Authorize the script when Google asks (it only reads and writes this sheet).
4. Copy the address `https://script.google.com/macros/s/…/exec`.
5. In Pd4Pdx Desktop: Tools → Feedback and ranks → REGISTRATION → Server address (or put it in
   `FEEDBACK_URL` in `host/feedback.py` before a release, so every user has it).
6. Try: send a feedback, then CLASSIFICA → Refresh. The sheets `Feedback` and `Users` appear in the file.

7. The same address opened in a browser (without `?action=`) is the **public page**: leaderboard, and for each
   callsign the scroll (PNG / PDF, A4 landscape) and the medals (PNG) drawn in the visitor's browser with the
   callsign and the date. Only public users, and only callsign, rank, points, medals and first day appear.

After a change of `Code.gs`: Deploy → Manage deployments → edit → Version: New version (the address stays).

Data: callsign, name, optional e-mail, consent, the feedback text, version and operating system. Users who
did not tick "show me in the leaderboard" never appear in the GET answer. A user can ask for deletion: delete
the rows with their token in both sheets.

## Stations (v0.67.0, private)

With the consent of the user (first start, or Settings > Station) the program sends callsign, version, system, CPU, GPU,
RAM and measured speed: one row per PC in the sheet `Stations`, deleted when the consent is removed.

1. Paste the new `Code.gs`, save.
2. Project settings (gear) > Script properties > Add: `STATIONS_KEY` = a long password of your own (16 characters or more).
3. Deploy > Manage deployments > edit > Version: New version (the address stays).
4. Private page: the usual address with `?action=stations` at the end, then the key. Without the key nothing is shown; the
   public page and the leaderboard never read this sheet. The sheet itself is private like the rest of the file.
