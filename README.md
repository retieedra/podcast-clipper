# Moment: podcast clip selection

Moment runs locally at http://127.0.0.1:4176. It uses React and shadcn components with light and dark themes, YouTube source entry, video/transcript input and previous sessions stored in this browser. The default interface is pure white with an open layout and small pixel waves around its edges. Every wave contains green, yellow and pink dots, with individually graded color and opacity. The wave reaches closer to the headline at the top and narrows toward the lower margins. There is no divider below the menu. The supplied 21st.dev video drives the motion, and a resolution-aware canvas redraws it as sparse 4px square dots on a 9px grid. Assets load from this computer. The dots use saturated green, yellow and pink at near-full opacity, fading only near the inner edge. Reduced-motion preferences use a static poster.

## Run

Requires an Apple Silicon Mac for local MLX Whisper, Python 3.12, Node.js, and an OpenAI API key. Apple Intelligence and Swift are no longer used in the active pipeline. The Python dependencies include yt-dlp, FFmpeg through imageio-ffmpeg, and MLX Whisper. The first transcription downloads its model into `.data/models`.

Add your key to the local, Git-ignored `.env` file:

```dotenv
OPENAI_API_KEY=your_api_key_here
OPENAI_MODEL=gpt-6.2-astra
MOMENT_PORT=4176
WHISPER_MODEL=mlx-community/whisper-base-mlx
```

The server rereads the key and model for each request, so saving the key does not require a restart. Changing the port requires restarting the server. Environment variables override `.env`. Double-click `Open Moment.command` or run `.venv/bin/python start_moment.py`. The key stays server-side and is never sent to the frontend.

For a fresh install:

```bash
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
cd frontend
npm ci
npm run build
cd ..
.venv/bin/python server.py
```

The Python server serves the production build and the selection API on loopback. Without a build it serves the retained legacy interface. For development, keep Python running and run `npm run dev` inside `frontend` for the loopback Vite server on port 4174. Selection requests proxy to the MOMENT_PORT setting (4176 by default).

## Inputs and results

- YouTube: keeps the link input and downloads the best available video with yt-dlp, then transcribes its audio locally with Whisper word timestamps. It does not scrape YouTube captions or use Apify. Restricted downloads return an error with the option to upload the file.
- Video: uploads locally, transcribes with Whisper, selects moments and exports actual MP4 files. Job progress, cancellation and reopening previous results are supported.
- Transcript: SRT or JSON excerpt with start/end seconds and text. Ordered, non-overlapping cues are required. The practice example runs a real model call on an invented marketing interview.

An optional moment preference field applies to all input types and is included in selection and ranking. Repeated YouTube URLs with the same preferences, pipeline version, and OpenAI model reuse available results or an active job, with an explicit Process again option. Session names hydrate from job metadata, and duplicate placeholders merge into their saved job. Processing artwork is unobstructed, with a separate fixed-pixel status indicator.

The selector uses `prompts/clip-editor-v1.txt` and returns structured source range IDs. The server maps these to the original timestamps and words, rejecting invalid, overlapping or out-of-duration ranges. Empty results are valid. The transcript-only endpoint accepts at most 7,500 formatted transcript characters and 250 duration-valid ranges, with no silent truncation. Video jobs cover the full transcript in overlapping windows, then rank candidates using `prompts/rank-clips.txt`. The exact v1 prompt stays unchanged.

Theme preferences and up to eight source/result sessions remain in browser-local storage. Clearing browser storage removes them. No analytics or remote fonts are used. Transcript excerpts, preferences, and candidate text are sent to OpenAI for selection, semantic boundary review, and ranking through the Responses API with `store: false`. Source video and audio remain local. Requests can incur OpenAI API charges. Videos, transcripts and exports persist in `.data`, separate from browser history. Exports preserve source dimensions and use H.264 CRF 17 with 256 kbps AAC audio. The supplied YouTube episode produced three 1080p clips, and an uploaded excerpt completed local transcription and export. New selections require sentence-ending boundaries and a separate OpenAI context review. Earlier Apple-model exports are not reused as new results. These guards reduce incomplete cuts but do not guarantee perfect ASR timing or editorial judgment. Preview clips before using them.

## Validation

Run `npm test`, `npx tsc --noEmit` and `npm run build` inside `frontend`. The source tests cover valid YouTube URLs, spoofed domains, multiline SRT cues and malformed timestamps. Desktop/mobile layouts, both themes, source persistence and a real model result dialog were also checked in the browser.

UI components were generated with shadcn using its Base UI variant. Reference: https://ui.shadcn.com/docs/installation/vite.

## OpenAI integration validation

Run `.venv/bin/python -m unittest test_pipeline test_openai_editor`. Tests mock the OpenAI HTTP transport, cover missing/changed keys, redacted errors, refusals and incomplete/invalid outputs, sentence boundaries, contextual rejection, and stale result reuse. A real OpenAI call and editorial comparison require your configured API key and are not implied by these tests.

API reference: https://developers.openai.com/api/docs/guides/structured-outputs
