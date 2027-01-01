# Replay Coach for Overwatch

A small local Windows utility that controls OBS recording and turns a match into manageable MP4 clips for ChatGPT coaching. It does not open replay codes, automate game inputs, access game memory, upload footage, or call an AI API. You still import the code and select the player in Overwatch. You can also use any existing recording.

For automatic match detection and an optional private Google Drive / ChatGPT workflow, see [Auto Coach instructions](AUTO-README.md).

## One-time setup (Windows 10/11)

1. Install Python 3.10–3.13 (with the Python launcher and Tkinter): https://www.python.org/downloads/windows/
2. Install OBS Studio: https://obsproject.com/download
3. Install FFmpeg with both ffmpeg and ffprobe on PATH. For example, in a terminal:
   `winget install --id Gyan.FFmpeg -e`
   After installation, reopen your terminal or Explorer session if needed.
4. Extract this whole ZIP. Run `setup.bat` once (creates a local Python environment and installs websocket-client). Then run `launch-manual.bat`.
5. In OBS, create a scene containing a **Game Capture** source, choose **Capture specific window**, and select Overwatch while the game is running. Verify OBS shows the correct game, not a black screen. Mute the microphone and any unrelated audio; remove any camera or display-capture sources you do not want recorded.
6. In OBS Settings → Output, set a recording folder with adequate free space. MKV is recommended for resilience. In Settings → Video, set 1920×1080 at 30 FPS (60 FPS is fine for the original if you want more detail); use your preferred hardware encoder when available.
7. In OBS Tools → WebSocket Server Settings, enable the WebSocket server, keep authentication enabled, and note the port (usually 4455) and password. Enter those in Replay Coach, not in a chat. The app connects only to 127.0.0.1 and does not persist the password. Do not expose the OBS port to the internet.

Official OBS references:
- https://obsproject.com/kb/game-capture-setup-guide
- https://github.com/obsproject/obs-websocket
- https://github.com/obsproject/obs-websocket/blob/master/docs/generated/protocol.md

## Capture a match

1. Open Overwatch → Career Profile → History → Replays. Import a replay code or open your own replay.
2. Choose your player, use first-person view, leave the HUD on, pause near the beginning. Select 1x playback for the best coaching (especially aim), or 2x for faster capture.
3. In Replay Coach, enter your player, hero, rank, replay code and optional goal. Set **Recorded at** to match your chosen in-game replay speed. This option does not change the speed in Overwatch.
4. Leave **Stop after (min)** at 0 to stop manually or estimate your recording time with a buffer. For example, a 20-minute replay at 2x might take about 10 minutes plus setup, pauses and end screens. Set 12 minutes to avoid cutting off the end. Optional: set **Skip intro** to remove a known lead-in from the output (not from the original).
5. Click **Start OBS recording**. Switch to Overwatch and play the replay. Walk away if using the timer, or click **Stop & prepare** when finished. Do not start/stop OBS in another application while the utility is controlling it.
6. The app will stop OBS, keep the original untouched, and create separate MP4 clips under Videos/ReplayCoach (or the folder you choose).
7. Click **Open output**. Check a clip to confirm the HUD is readable and that the replay was captured. Upload the clips to ChatGPT, ideally in order, along with the generated coaching prompt or paste its text. For large matches, use successive batches in the same chat.

Tip: if OBS has already recorded the replay, use **Prepare existing file** instead. This also works for files from Xbox Game Bar, NVIDIA/AMD recording tools, or other screen recorders. No OBS password is needed for this mode. If OBS is stopped manually or a connection fails, locate the recording in OBS's recording folder and use this mode.

## What is generated

- part-01.mp4, part-02.mp4, ... : H.264 video, max 1080p, 30 FPS, three minutes per clip by default. The 1080p setting uses a CRF 23 encode capped at ~3.5 Mbps video; clips are often smaller than ~80 MB, but actual sizes vary. Use 720p or one-minute clips if uploads are too large. Resolution is never increased over the source height.
- manifest.json: match metadata plus original recording offsets and measured durations.
- coaching-prompt.txt: a ready-to-paste structured prompt with metadata and coaching criteria.

Audio is omitted by default for smaller files and privacy. Enable it for footstep/ultimate audio analysis if desired; this includes the first source audio track, which may contain your microphone or voice chat depending on the OBS configuration. No automatic upload occurs. The output includes optional BattleTag/rank/code metadata; review before sharing.

## Troubleshooting

- Connection refused: open OBS and enable its WebSocket server, confirm port 4455 or enter your chosen port.
- Authentication error: copy the password from OBS WebSocket settings.
- Black game capture: confirm the selected scene and window in OBS; consult the official OBS game capture guide and try windowed/borderless mode if appropriate. This tool does not attempt to bypass game security protections.
- Already recording: stop in OBS, then start a fresh capture or prepare the existing recording.
- FFmpeg missing: install it, verify `ffmpeg -version` and `ffprobe -version` in a new terminal.
- If a timed capture ends too early, capture again while the replay code is still valid. Replays may expire after updates. A timer cannot detect the actual match end.
- If conversion fails, keep the original. The app will report an error; any completed clips in the unique output folder can be inspected, but a final manifest is only written on success.
- A 2x recording may omit fine mechanical details. Use 1x for detailed aim review. A recorded video is not structured telemetry; unseen enemy/player actions may be ambiguous. Use multiple POV captures if necessary.
- Replay Coach does not automatically submit footage to ChatGPT or return a coaching report by itself. It prepares material to send in this conversation.

## Tests

Run `python -m unittest discover -s . -p "test_*.py"` with FFmpeg installed.
The tests generate synthetic footage and verify splitting, metadata, and simulated OBS recording control. Actual Windows/Overwatch/OBS installation and live game capture need to be verified on your PC.
