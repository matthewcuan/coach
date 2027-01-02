# Replay Coach Auto — live match capture + post-match coaching

This standalone Windows package includes the original manual replay tool and an automated live-match monitor. It reads pixels from a named OBS Game Capture source, not game files, network packets, process memory, or input hooks. It gives no advice during a match. Once armed for a session, it watches for start/end cues, records, prepares clips in the background, optionally sends those clips for a paid AI report, and keeps match reports in a local history.

## Setup once

1. Install Python 3.10+ with Windows launcher and Tkinter: https://www.python.org/downloads/windows/
2. Install OBS Studio 28+: https://obsproject.com/download
3. Install FFmpeg and FFprobe (for instance, `winget install --id Gyan.FFmpeg -e`), then reopen your terminal/Explorer session to refresh PATH.
4. Install Tesseract OCR with English data. Follow the Windows installer link at https://tesseract-ocr.github.io/tessdoc/Installation or use the UB Mannheim installer linked there. Default location is detected automatically; otherwise add Tesseract to PATH.
5. Extract this ZIP, double-click setup.bat, and wait for dependency installation. Double-click launch.bat for Auto mode. launch-manual.bat is the original replay/manual file tool.
6. In OBS, create a dedicated scene and add Game Capture using **Capture specific window**. Select the Overwatch window and name the capture source **Overwatch** (not just the scene). Check that OBS preview shows gameplay. No display capture, browser, camera, or unrelated overlay should be present in the recording scene.
7. In OBS, set video to 1080p/30 or 60 FPS, a hardware encoder if available, and a recording folder with sufficient disk space. MKV is recommended. Mute microphones and unrelated audio channels. Auto mode exports video-only clips (no audio) for privacy.
8. OBS → Tools → WebSocket Server Settings: enable the server and authentication; note the password and port (default 4455). Enter locally in Replay Coach. Never expose the WebSocket port to the internet. The tool connects to 127.0.0.1 only.

## Play a session

- Launch OBS and Overwatch. Keep OBS on the dedicated capture scene.
- Launch Auto Coach. Enter the exact game capture source name, OBS password, and optional player/hero/rank/focus.
- Leave AI unchecked on the first trial. Click **Arm auto monitor** before queueing. Minimize the tool and play normally.
- A start cue (such as **ASSEMBLE YOUR TEAM**) must appear on two consecutive OCR polls. Then OBS begins capturing. The app does not start recording simply because Overwatch is running.
- A final central **VICTORY**, **DEFEAT**, or **DRAW** cue on two consecutive polls stops the recording, provided at least 60 seconds have elapsed. Round-complete notices alone do not stop capture. A 45-minute timeout or Disarm during a match stops and preserves the recording, but does not send it for paid analysis.
- If the scoreboard hides that central cue, the result is read from the post-match bar (the screen with LEAVING GAME IN) or the competitive rank screen instead.
- If the capture source is unreadable for 10 polls in a row (for example, the game closed), the recording is stopped and kept as an uncertain match, and the monitor keeps watching. If OBS itself closes, the monitor stops.
- Status becomes Watching again while a background worker compresses the finished recording. The next match can be recorded while the previous one is processed.
- Match History shows the date and time each recording started, the detected result cue (not verified game data), duration, and whether an AI report is ready. Select a match to see its report, or click Open match folder for clips and prompt.
- Progress dashboard: double-click dashboard.bat. It opens in your browser at http://127.0.0.1:8765/ and only this computer can open it. It reads the remembered history folder; use Refresh for new matches. The app does not capture map or scoreboard statistics. They appear when the coach saves match-stats.json in the match folder; otherwise add them with Edit. Your edits and goals are stored in that browser; use Export backup to keep a copy. Close the dashboard window to stop it.

**Important:** Detection is experimental and English-focused. Text may differ between game modes, HUD layout, resolution, or game updates; OCR can miss text or falsely trigger. Configure comma-separated start and end cues in the UI. End cues should be exact standalone centered lines. The app intentionally does not use queue status, hidden telemetry, or gameplay hooks. Test several matches locally before relying on automation. Watch the log for detected cues. If it misses a start, use **Start now**; if it misses a result, use **Stop now**. Manual stops preserve local clips but do not auto-upload uncertain footage. If OBS stops externally or crashes, use launch-manual.bat → Prepare existing file and select the saved recording. You cannot recover moments before OBS started recording. If you want absolutely every moment preserved, use OBS manual recording for the full session instead.

## One-click start

`launch.bat` opens OBS if it is closed, then arms the monitor. Leave the OBS password blank to use the one in OBS's own settings on this PC; Replay Coach does not save or log it. You can launch before Overwatch is open. Paid AI reports are never switched on automatically. Run `auto_coach.py` without `--auto` to arm manually.

## ChatGPT coaching via Google Drive (no separate OpenAI API key)

This workflow uses a private Google Drive folder and your own ChatGPT account with Drive access and video analysis. It is post-match coaching, not a live gameplay assistant. The app itself does not call ChatGPT or set up a scheduled task.

1. Install Google Drive for desktop and create a private, writable folder for match history. Ensure the folder is syncing to the intended Google account; do not share it publicly.
2. In Auto Coach, disarm first if it armed automatically, then browse to that folder under **History folder (local or synced)**. Leave paid AI uploads unchecked and arm the monitor. The app remembers the selected history folder locally on this machine after arming.
3. Verify a completed match folder has reached Drive with all MP4 clips listed in manifest.json, coaching-prompt.txt and capture.json. The capture.json file is written after preparation, but sync order is not guaranteed.
4. Connect the intended Google Drive account in ChatGPT. If scheduled tasks and video analysis are available, configure a task to check the private folder periodically. Ask it to review only complete matches with every listed clip available, skip already-reviewed or uncertain matches, and save a timestamped coaching report alongside each reviewed match. Verify the first report actually uses the video evidence and not merely the metadata. Otherwise, open the synced clips in ChatGPT manually.
5. Keep the paid API option disabled for this workflow. ChatGPT account limits, connected Drive permissions, video support and task scheduling availability still apply. Drive sync and the separate ChatGPT task are responsible for transfer and review; they are not managed by this application. Local Match History does not automatically display reports saved as Google Docs.

## Optional automatic AI coach (paid API)

The local capture works without an API key. To enable automatic reports:

1. Create an OpenAI API project/key at https://platform.openai.com/api-keys and configure billing if needed. ChatGPT Plus is separate from API billing. Check model access and usage limits. You can use the optional OpenAI Developers plugin for API onboarding (see the official quickstart).
2. Enter the API key into the masked UI field, or set the OPENAI_API_KEY environment variable on your computer. Do not share your key in chat, and don't embed it in source code. The app does not write it to disk.
3. Check "Enable video uploads and paid AI analysis." Choose the maximum matches for the session (default 3, upper bound 20; disarming/rearming begins a new session). Confirm the prompt. This is a match-count cap, NOT a dollar budget; video tool reads and model tokens have variable costs. Set project-level usage controls where available. Start with 1 match and inspect api-usage.json and your API usage dashboard.
4. On a confirmed final OCR cue, the app uses the OpenAI Files API to upload the compressed, silent clips and the GPT-6.3 Astra Responses API hosted video_read tool to inspect them in a single request. It includes metadata, coaching instructions, and excerpts of up to 3 previous local coaching reports for continuity. Videos may include player names, chat or other information visible in gameplay. Only enable this if you consent to these uploads. Automatic AI reports are not generated for uncertain stop reasons.
5. The model writes a timestamped coaching report with evidence, alternatives, strengths, recurring mistakes and practice priorities. It is intended for post-match improvement, not live assistance. Video inspection may still be partial, and the model can misread the HUD or infer incorrectly. Verify important claims using the locally saved videos.
6. The tool requests deletion of uploaded files once the API request completes or fails and requests store=false for the response. Provider retention policies still apply. If deletion fails, cloud-files-to-delete.txt lists the IDs to remove in your API project. The original local recording is never deleted.

If the model/video feature is not available for your API account, billing is unavailable, or any API request fails, the original and prepared clips stay local, an error status is saved, and there are no automatic retries. Upload clips and coaching-prompt.txt to ChatGPT manually instead. No API calls are made by the tests. Model availability, actual charges, report quality, and native video API compatibility must be validated with your own account.

Official sources:
- https://developers.openai.com/api/docs/quickstart
- https://developers.openai.com/api/docs/guides/tools-video-understanding
- https://developers.openai.com/api/docs/pricing
- https://github.com/obsproject/obs-websocket/blob/master/docs/generated/protocol.md
- https://obsproject.com/kb/game-capture-setup-guide

## Storage and cleanup

Default: Videos/ReplayCoachAuto. The selected history folder is remembered locally after arming. Each finished match has a unique timestamped folder with MP4 clips, manifest.json, capture.json, coaching-prompt.txt and (if authorized and successful) coaching-report.md plus api-usage.json. It references the original in the OBS recording folder, which is untouched. Disk consumption grows over time; delete unwanted recordings/match folders manually. Do not move or delete the output folder while the worker is processing. Changing the history folder while armed does not change the current session's capture destination.

## Tests and verification

Run `.venv\Scripts\python.exe -m unittest -v` from this package directory. Includes simulated full-match detection, round/false-cue and cooldown checks, OCR on synthetic rendered screens, mocked API upload/delete/report handling, opt-in checks, and real FFmpeg splitting tests. These are not tests of a live Overwatch match, Windows OBS capture, or an actual API call.

See README.md for the included manual-mode instructions (use launch-manual.bat).
