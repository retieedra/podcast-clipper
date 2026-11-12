# Moment: podcast clip selection

Moment runs locally at http://127.0.0.1:4173. It uses React and shadcn components with light and dark themes, YouTube source entry, video/transcript input and previous sessions stored in this browser. The default interface is pure white with an open layout and small pixel waves around its edges. Every wave contains green, yellow and pink dots, with individually graded color and opacity. The wave reaches closer to the headline at the top and narrows toward the lower margins. There is no divider below the menu. The supplied 21st.dev video drives the motion, and a resolution-aware canvas redraws it as sparse 4px square dots on a 9px grid. Assets load from this computer. The dots use saturated green, yellow and pink at near-full opacity, fading only near the inner edge. Reduced-motion preferences use a static poster.

## Run

Requires macOS 26, an available Apple Intelligence on-device model, Swift command-line tools, Python 3 and Node.js.

```bash
cd frontend
npm ci
npm run build
cd ..
python3 server.py
```

The Python server serves the production build and the selection API on loopback. Without a build it serves the retained legacy interface. For development, keep Python running and run `npm run dev` inside `frontend` for the loopback Vite server on port 4174. Selection requests proxy to port 4173.

## Inputs and results

- YouTube: validates and saves a video URL. Add a transcript to run selection. Automatic YouTube download and transcription are not connected.
- Video: local preview with illustrative workflow results. The actual file is not persisted when reopening a session.
- Transcript: SRT or JSON excerpt with start/end seconds and text. Ordered, non-overlapping cues are required. The practice example runs a real model call on an invented marketing interview.

The selector uses `prompts/clip-editor-v1.txt` and returns structured source range IDs. The server maps these to the original timestamps and words, rejecting invalid, overlapping or out-of-duration ranges. Empty results are valid. The first integration accepts at most 7,500 formatted characters and 250 duration-valid ranges, with no silent truncation.

Theme preferences and up to eight source/result sessions remain in browser-local storage. Clearing browser storage removes them. No analytics, remote fonts or external model calls are used. Transcription and MP4 export are not implemented, so a transcript selection is an edit decision rather than a rendered clip.

## Validation

Run `npm test`, `npx tsc --noEmit` and `npm run build` inside `frontend`. The source tests cover valid YouTube URLs, spoofed domains, multiline SRT cues and malformed timestamps. Desktop/mobile layouts, both themes, source persistence and a real model result dialog were also checked in the browser.

UI components were generated with shadcn using its Base UI variant. Reference: https://ui.shadcn.com/docs/installation/vite.
