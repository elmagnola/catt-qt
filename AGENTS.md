# catt-qt agent notes

## Architecture

- `cattqt/castmanager.py` owns discovery, the four input routes, persisted form options, and the bounded/batched relay log.
- `cattqt/castdevice.py` owns per-device state, asynchronous codec/duration probes, direct `catt` subprocesses, integrated relay subprocesses, seek offsets, and stop/cleanup behavior.
- `cattqt/transcode.py` builds internal `sys.executable -m cattqt.relay` file and PipeWire commands, including progressive `--start-at` seek restarts. There is no external relay-command setting.
- `cattqt/relay/` contains the HLS server, media probing/FFmpeg construction, and Cast session lifecycle. `catt-qt-relay` exposes the same engine as a CLI.
- `cattqt/qml/CastBar.qml` selects routes 0=file, 1=direct media URL, 2=web page, 3=PipeWire portal. `OptionsSheet.qml` and `LogSheet.qml` expose relay/capture settings and diagnostics.

## Invariants

- Automatic HEVC handling is silent in ordinary casts. Probe work is asynchronous and guarded by `_cast_request_serial`; stale completions must not start a cast. Probe failure falls back to direct `catt` and only logs when verbose capture is enabled.
- Direct media URLs and web pages are distinct routes. Do not collapse them while simplifying the selector.
- H.264/direct-supported inputs retain the existing `catt` path. Live PipeWire capture is encoded once by GPU Screen Recorder, never re-encoded by the relay.
- Progressive file playlists are retained, zero-based EVENT playlists exposed through request pacing. Never combine pacing with deleted/sliding live segments. Cast HLS requires CORS, `application/vnd.apple.mpegurl`, and no-cache playlist responses.
- A requested initial seek automatically uses VOD. Ordinary progressive HEVC detection must not gain a transcoding status message.
- Local probe duration is authoritative for finite files, even when progressive HLS reports `LIVE`/zero duration. Post-start progressive seeks terminate the old relay and restart with FFmpeg input seeking at `--start-at`; the GUI adds that offset to receiver-relative positions. Unique relay content IDs and a short seek grace period prevent stale status from snapping the slider back.
- PipeWire and other true live streams remain non-seekable and show `LIVE` instead of a zero duration. VOD relay seeks use the normal Chromecast seek command.
- Relay logs are verbose-only, capped, line-length-limited, and timer-batched. Reader threads emit Qt signals but never touch QML directly.
- Natural completion must not send a late `stop()` into an auto-advanced cast. Replacement casts terminate the old process before starting the new one.
- SIGTERM terminates the producer immediately, even during a slow Cast connection. GUI cleanup also has a Linux producer-process-group fallback. Temporary segments and all timers are cleaned on every exit path.
- Rescans retain devices with running cast processes instead of stopping playback.

## Verification

Run:

```sh
python3 -m unittest discover -s tests -t . -v
python3 -m py_compile cattqt/*.py cattqt/relay/*.py
makepkg -f
```

Keep unit tests targeted at routes, argument construction, playlist pacing, playback timing, log bounds, and cleanup. For UI work, render the actual QML and inspect screenshots at the default 460×780 size; offscreen Kirigami can emit pre-existing `implicitHeight` binding warnings and may omit themed icons, so critical new controls should have text labels. Exercise an actual slider drag and verify that its committed value does not snap back.

Physical acceptance tests use both H.264 and HEVC samples and a real Chromecast. Verify silent HEVC status, internal module launch, ordered segments, `PLAYING`/`FINISHED`, nonzero file duration, progressive seek restart at forward/backward offsets, normal VOD/direct seeks, PipeWire portal capture with `LIVE` and no seek, GUI Stop, no duplicate stop timeout, no orphan FFmpeg/GPU Screen Recorder process, and no leftover temporary segment directory. Also test SIGTERM while the device connection is slow or unreachable.
