# catt-qt

![Screenshot](img/demo.png)

A KDE/Kirigami Chromecast controller with Webpage, Media URL, Local A/V, and Pipewire screen capture support. Seekable progressive playback, audio/subtitle track selection for multi-track MKV files, and an integrated H.264/AAC HLS relay for older Chromecasts that cannot decode HEVC. Stream your Definitely Legally Acquired anime videos to your dumpy workshop tv across the house.

[dec05eba](https://git.dec05eba.com/gpu-screen-recorder)'s inimitable `gpu-screen-recorder` required for pipewire capture.

Transcoding is done on the fly to make usability as seamless and true-to-original as possible.

# Why it exists

All good tinkerers stretch hardware far beyond the sell-by date. I rejected the thought of letting my Gen 1 chromecast remains useless. I refused to let it rot in a drawer; I'm not soulless, plus, have you seen the price of RAM lately?

Based on [Scott Moreau’s catt-qt](https://github.com/soreau/catt-qt) and [Stavros Korokithakis's catt](https://github.com/skorokithakis/catt). 

## Build and install on Arch Linux

```sh
git clone https://github.com/elmagnola/catt-qt.git
cd catt-qt
makepkg -f
sudo pacman -U catt-qt-6.2-1-any.pkg.tar.zst
catt-qt
```

The package and source tree include the relay; no separate relay project is required. FFmpeg is a package dependency. Install `gpu-screen-recorder` for the PipeWire route (an optional package dependency on Arch).

To add a device without mDNS discovery:

```sh
catt-qt --device CHROMECAST_IP
```

## Input routes

Choose a route in the selector below the transport controls:

| Route | Action |
| --- | --- |
| **Media file** | Choose **Browse** or enter an absolute path. Single-track H.264 and other supported media keep using `catt`. HEVC and files needing audio/subtitle track control use the integrated relay. |
| **Media URL** | Cast a direct audio/video URL through `catt`. |
| **Web page** | Cast a web page through `catt`’s site receiver. |
| **PipeWire screen / window** | Choose **Select & cast**, then pick a monitor, window, screen, or virtual desktop in KDE’s portal dialog. GPU Screen Recorder encodes H.264/AAC directly; the relay does not re-encode it. |

HEVC detection and conversion are silent during ordinary casting. The status text only says **Casting…**. If probing fails, catt-qt quietly falls back to the normal direct-cast path. When switching from a direct cast (such as a YouTube URL) to a new source, the Chromecast receiver app is stopped and quit first so it doesn't hang on its idle screen.

## Audio and subtitle tracks

The **Audio** and **Subtitles** buttons are top-level toolbar actions between **Device** and the hamburger overflow menu. They are gray when track selection is not applicable. Audio requires multiple streams; Subtitles is available when the file has any embedded subtitle tracks. Secondary commands sit directly in that single hamburger menu, with no nested **More** submenu.

Multi-track local files (multiple audio streams or any embedded subtitle tracks) use the relay from the start. The default audio stream (or the first stream) is selected initially, and embedded subtitles start off. Changing a track briefly restarts playback at the current position with the new selection. Seeking preserves the selected tracks.

Audio is mapped directly from the selected MKV stream and copied when it is AAC, otherwise converted to AAC. Multi-channel (5.1+) AAC is always downmixed to stereo — the Chromecast cannot decode surround AAC in HLS. ASS, SSA, SubRip, MOV_TEXT, and WebVTT subtitles are extracted as selectable WebVTT. Bitmap subtitles such as PGS and DVD are burned into the video frames during transcoding (labeled "burn-in" in the track list) — this requires software re-encoding even for H.264 sources. Receiver-provided subtitles on direct casts can still be toggled without a relay restart.

## Options and relay log

Open **Options** beside the route selector:

- **Transcode HEVC files automatically (silent)** is enabled by default and persisted.
- **Capture verbose relay output** enables diagnostic logging and is also persisted.
- **View relay output** opens the log viewer. It is additionally available under **hamburger menu → Relay output**.
- PipeWire options include capture FPS, PulseAudio/PipeWire audio source, and whether to remember the portal selection. Leave **Remember the portal selection** off to be asked for a source each time.

List audio sources with:

```sh
gpu-screen-recorder --list-audio-devices
```

The log is batched and capped at 500 lines by default. Use **Clear** to reset it. Normal casting does not show relay commands or HTTP requests.

Press the transport **Stop** button to stop both Chromecast playback and the relay/recorder. Temporary HLS segments are removed on natural completion, errors, Ctrl-C, and SIGTERM.

## File playback modes

The default `progressive` mode starts after the first segment and paces playback from segment zero, even when hardware transcoding is faster than real time. Once the Chromecast reports playback, the relay keeps up to four completed segments ahead of the receiver's requests by default, giving short transcode or Wi‑Fi hiccups a small cushion without exposing the live edge during startup. FFmpeg publishes complete segments and playlists atomically, and the relay reuses HTTP/1.1 connections to reduce connection setup overhead.

The GUI probes and displays the local file's full duration. Dragging the seek bar briefly restarts the relay at the requested timestamp with FFmpeg input seeking; forward and backward seeks both work, and the displayed position remains on the original file's timeline.

For normal Chromecast seeking without a relay restart, select `vod` in `~/.config/catt-qt/settings.json`:

```json
{
  "transcode_enabled": true,
  "transcode_mode": "vod",
  "transcode_encoder": "auto",
  "transcode_segment_duration": 1.0,
  "transcode_buffer_segments": 4,
  "relay_verbose": false,
  "live_fps": 30,
  "live_audio_source": "default_output",
  "live_restore_portal": false,
  "live_segment_duration": 1.0,
  "live_window_size": 4,
  "relay_connect_timeout": 3.0
}
```

`vod` waits for the complete transcode before playback. A restored or explicitly requested start position automatically selects VOD for that HEVC cast and shows **Preparing seekable transcode…** while it waits.

To tune progressive buffering, edit `~/.config/catt-qt/settings.json` and change `transcode_buffer_segments` (minimum 1). The value is a count of segments, so its time cushion is approximately `transcode_buffer_segments × transcode_segment_duration` seconds. Increase it modestly if short loading spinners persist; larger values use more receiver buffer and can increase burst network traffic. This cannot compensate for an encoder or Wi‑Fi connection that is consistently slower than playback. Standalone relay users can pass `--buffer-segments N` to `catt-qt-relay file`.

PipeWire capture is a true live stream: its duration label shows **LIVE**, and its seek control is disabled because there is no fixed total duration.

## Compatibility notes

- First/second-generation Chromecasts support H.264 High up to level 4.1, typically 1080p30. The relay does not automatically downscale or cap frame rate.
- HLS live capture has several seconds of latency; it is not WebRTC-low-latency streaming.
- Relay file casts use the first video stream and the selected audio stream. HDR tone mapping is not preserved. Bitmap subtitle burn-in uses software libx264 encoding (VAAPI overlay is not used for subtitle compositing).
- The temporary HTTP server is intended for a trusted LAN. Router client isolation or firewall rules can prevent the Chromecast from reaching the PC.

For advanced standalone use, the same integrated engine is available as `catt-qt-relay --help`.

## Build and test

Run these commands from the repository root:

```sh
python3 -m unittest discover -s tests -t . -v
makepkg -f
```

The suite covers route selection, silent argument construction, playlist pacing, codec/duration/track probing, audio mapping, WebVTT extraction, seek offsets and stale-status handling, bounded logging, rescan behavior, and process-tree cleanup. Physical-device tests should additionally verify `PLAYING`, ordered segment requests, forward/backward seeking, audio/subtitle changes, `FINISHED`, live capture, and absence of orphan processes after Stop.

![Screenshot](img/mistral.png)
