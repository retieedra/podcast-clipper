# Moment

A local app that turns a YouTube episode or uploaded video into up to five complete, 30–90 second clips. Runs at http://127.0.0.1:4176 and binds only to this computer.

## Start

Requires an Apple Silicon Mac, Python 3.12, Node.js and an OpenAI API key.

```bash
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
cd frontend
npm ci
cd ..
cp .env.example .env  # first setup only, do not overwrite an existing key
.venv/bin/python start_moment.py
```

Before starting, add your key to `.env`:

```dotenv
OPENAI_API_KEY=your_api_key_here
OPENAI_MODEL=gpt-6.2-sol
MOMENT_PORT=4176
WHISPER_MODEL=mlx-community/whisper-base-mlx
```

Double-click `Open Moment.command` for subsequent launches. The launcher builds the frontend when needed and reuses an already running Moment server. Logs are in `.data/server.log`. Key and model changes are read on each request, while a port change requires a restart. Environment variables override `.env`.

For UI development, run the Python server and `npm run dev` inside `frontend`. Vite uses loopback port 4174 and proxies to `MOMENT_PORT`.

## Pipeline

1. **Source:** yt-dlp downloads YouTube video with its original-language audio. Dubbed tracks are filtered before quality selection. Uploads use the supplied audio unchanged.
2. **Transcript:** FFmpeg extracts 16 kHz mono audio. MLX Whisper runs locally and produces word timestamps. The first run downloads model weights into `.data/models`. Only one transcription worker runs at a time to avoid competing for the Mac's memory.
3. **Progress:** Whisper reports how much audio it has decoded. The interface shows audio position, total duration and elapsed time. Loading the model and waiting for another job are separate states. Cancellation terminates the worker.
4. **Selection:** the full transcript is covered in overlapping windows. OpenAI chooses eligible sentence ranges and checks their surrounding context, then ranks accepted candidates. The active `prompts/clip-editor-v3.txt` asks for a varied set: one concise 30–45 second clip, mostly fuller 45–90 second clips, a meaningful question-and-answer exchange, and an unexpected angle when the source supports it. The original v1 prompt remains unchanged. Cold-open montages and trailers are excluded. Rejected final cuts can be replaced from the saved shortlist, with bounded retries to limit API use. A sentence-level refinement pass can extend or move a cut before a final context review, and silence-limited padding avoids hard edges without borrowing the next speaker’s words.
5. **Export:** FFmpeg renders checked selections as MP4 files at the original dimensions, with H.264 CRF 17 and AAC audio. Clips can be previewed and downloaded in the app.

A transcript without usable sentence boundaries returns an error, rather than a misleading successful empty session. A readable transcript may still yield fewer than five clips if none of the other candidates pass review. Word alignment and editorial checks reduce incomplete cuts but cannot guarantee perfect timing or judgment.

## Code map

| Path | Responsibility |
| --- | --- |
| `server.py` | Loopback HTTP API, input validation and local media delivery |
| `video_pipeline.py` | Job state, cancellation and download/transcribe/select/export orchestration |
| `media_source.py` | Original-language audio selection and Node.js discovery |
| `transcribe.py` | Separate local Whisper process and progress snapshots |
| `clip_selection.py` | Transcript validation, range selection and context review |
| `editorial_refinement.py` | Collection variety, sentence-level refinement and safe audio padding |
| `clip_boundaries.py` | Sentence guards, eligible ranges and pipeline version |
| `openai_editor.py` | Structured OpenAI requests and safe error messages |
| `local_config.py` | Server-only settings from `.env` |
| `frontend/src/` | React interface and browser-local session history |
| `legacy/` | Earlier HTML and Apple-model experiments, not served or executed |

## Local data and privacy

`.env`, `.venv`, `.data`, dependency folders and frontend builds are Git-ignored. The server serves only explicitly allowed frontend and clip paths. It does not serve `.env` or the job directory as a file listing. Do not put the key in a frontend variable.

Source audio, video, transcripts and exports stay in `.data`. Transcript excerpts, clip preferences and candidate text are sent to OpenAI for selection and review with `store: false`, and API calls can incur charges. Source media is not uploaded to OpenAI. There are no analytics or remote fonts.

Each job has a `job.json`, `transcript.json`, `transcription-progress.json` and, after selection begins, `selection-diagnostics.json`. Failed jobs retain `error.txt`. Original-audio downloads use a versioned cache so older dubbed downloads cannot be reused accidentally. Completed clips are reused only for matching URLs, preferences, pipeline versions and OpenAI models. Up to eight sessions are stored in the browser.

## Checks

```bash
.venv/bin/python -m unittest discover
cd frontend
npm test
npx tsc --noEmit
npm run build
```

Unit tests cover original versus dubbed audio, timestamp preservation, progress snapshots, subprocess cancellation, worker-lock release, unusable transcript errors, range boundaries, context review, cache reuse and redacted API failures. OpenAI transport is mocked in unit tests. A real episode run is a separate integration check.

Optional Python formatting:

```bash
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m black *.py
```

The internal `/api/select` endpoint and `examples/editor-test.json` support focused smoke tests. They are not additional input modes in the interface.
