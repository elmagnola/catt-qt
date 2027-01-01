# catt-qt agent notes

## Architecture

- `cattqt/castmanager.py` owns discovery, the four input routes, persisted form options, and the bounded/batched relay log.
- `cattqt/castdevice.py` owns per-device state, asynchronous codec/duration/track probes, direct `catt` subprocesses, integrated relay subprocesses, seek offsets, track selection, and stop/cleanup behavior.
- `cattqt/transcode.py` builds internal `sys.executable -m cattqt.relay` file and PipeWire commands, including progressive `--start-at` seek restarts and audio/subtitle track selection. There is no external relay-command setting.
- `cattqt/relay/` contains the HLS server, media probing/FFmpeg construction, and Cast session lifecycle. `catt-qt-relay` exposes the same engine as a CLI. Progressive file playback uses a bounded, configurable request-paced lookahead (`transcode_buffer_seconds`, default 30, or legacy `transcode_buffer_segments`, base 4), activated only after the receiver reports playback. `transcode_buffer_seconds` allows 0 (the four-segment compatibility default) or 30–60 seconds, converted to a bounded count at the current segment duration. FFmpeg publishes segments and playlists atomically and the HTTP server uses bounded-idle HTTP/1.1 keep-alive connections.
- `cattqt/qml/CastBar.qml` selects routes 0=file, 1=direct media URL, 2=web page, 3=PipeWire portal. `TrackSheet.qml` is shared by the top-level Audio and Subtitles actions; `OptionsSheet.qml` and `LogSheet.qml` expose relay/capture settings and diagnostics. Secondary page actions use `DisplayHint.AlwaysHide` in Kirigami's single overflow menu.

## Invariants

- Automatic HEVC handling is silent in ordinary casts. Probe work is asynchronous and guarded by `_cast_request_serial`; stale completions must not start a cast. Probe failure falls back to direct `catt` and only logs when verbose capture is enabled.
- Direct media URLs and web pages are distinct routes. Do not collapse them while simplifying the selector.
- Keep secondary commands at one submenu depth: do not nest an explicit `More` action inside Kirigami's automatic overflow menu. Audio and Subtitles remain top-level actions with text labels and disabled states when inapplicable.
- Single-track H.264/direct-supported inputs without subtitles retain the existing `catt` path. Files with multiple audio streams or any embedded subtitle tracks use the relay so audio mapping and embedded subtitle selection are real. Live PipeWire capture is encoded once by GPU Screen Recorder, never re-encoded by the relay.
- Progressive file playlists are retained, zero-based EVENT playlists exposed through request pacing. Never combine pacing with deleted/sliding live segments. The initial playlist and pre-playback lookahead remain minimal so a reload cannot join at a later live edge; after `PLAYING`/`PAUSED`, expose at most `transcode_buffer_segments` completed segments beyond the highest request. Cast HLS requires CORS, `application/vnd.apple.mpegurl`, and no-cache playlist responses.
- A requested initial seek automatically uses VOD. Ordinary progressive HEVC detection must not gain a transcoding status message.
- Local probe duration is authoritative for finite files, even when progressive HLS reports `LIVE`/zero duration. Post-start progressive seeks terminate the old relay and restart with FFmpeg input seeking at `--start-at`; the GUI adds that offset to receiver-relative positions. Unique relay content IDs and a short seek grace period prevent stale status from snapping the slider back.
- PipeWire and other true live streams remain non-seekable and show `LIVE` instead of a zero duration. VOD relay seeks use the normal Chromecast seek command.
- Track changes restart at the current position and preserve seek/track state. Selected audio is mapped by relative stream index. Any embedded subtitle track (text or bitmap) triggers the relay so probed tracks are never wiped by empty Chromecast status reports. Text subtitles are extracted to CORS-enabled WebVTT; bitmap subtitles (PGS/DVD) are burned into video frames via FFmpeg overlay filter, forcing libx264 software re-encoding. Progressive offset restarts use output-side subtitle seeking so cues shift onto the new zero-based timeline.
- Relay logs are verbose-only, capped, line-length-limited, and timer-batched. Reader threads emit Qt signals but never touch QML directly.
- Natural completion must not send a late `stop()` into an auto-advanced cast. Replacement casts terminate the old process before starting the new one. When replacing a direct `catt` cast, the Chromecast is also sent `media_controller.stop()` + `quit_app()` so receiver apps like YouTube don't hang on their idle screen and block the next cast. Relay casts self-clean via `CastSession.close()` and skip this explicit reset.
- Only `FINISHED` idle reason auto-advances the local file playlist. `ERROR` surfaces a message to the user instead of silently skipping through unplayable files. `CANCELLED`/`INTERRUPTED` never auto-advance.
- Multi-channel (5.1+) AAC is always re-encoded to stereo for HLS — the Chromecast's MPEG-TS player cannot decode surround AAC. Only confirmed stereo/mono AAC (1-2 channels) is stream-copied; unknown channel counts default to re-encoding.
- Never mix stream copy and transcode under `-ss` input seeking: FFmpeg resets timestamps inconsistently between a copied stream and a transcoded one, desyncing A/V by the seek offset. When `start_at > 0` and the video/audio treatments would differ, both are transcoded. Matched copy/copy and transcode/transcode are unaffected, and initial playback (no seek) is unchanged.
- SIGTERM terminates the producer immediately, even during a slow Cast connection. GUI cleanup also has a Linux producer-process-group fallback. Temporary segments and all timers are cleaned on every exit path.
- Rescans retain devices with running cast processes instead of stopping playback.

## Verification

Run:

```sh
python3 -m unittest discover -s tests -t . -v
python3 -m py_compile cattqt/*.py cattqt/relay/*.py
makepkg -f
```

Keep unit tests targeted at routes, argument construction, playlist pacing and lookahead activation, playback timing, track probing/mapping, log bounds, and cleanup. For UI work, render the actual QML and inspect screenshots at the default 460×780 size; offscreen Kirigami can emit pre-existing `implicitHeight` binding warnings and may omit themed icons, so critical new controls should have text labels. Exercise an actual slider drag and verify that its committed value does not snap back.

Physical acceptance tests use both H.264 and HEVC samples and a real Chromecast. Verify silent HEVC status, internal module launch, ordered segments, `PLAYING`/`FINISHED`, nonzero file duration, progressive seek restart at forward/backward offsets, normal VOD/direct seeks, multiple audio choices, text subtitle selection/Off, disabled bitmap subtitles, track preservation across seeks, PipeWire portal capture with `LIVE` and no seek, GUI Stop, no duplicate stop timeout, no orphan FFmpeg/GPU Screen Recorder process, and no leftover temporary segment directory. Also test SIGTERM while the device connection is slow or unreachable.
