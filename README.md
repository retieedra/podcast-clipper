# Moment

A local app that turns a YouTube episode or imported video into up to five complete, 30–90 second clips. Runs at http://127.0.0.1:4176 and binds only to this computer.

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

When storage is tight, start a stopped server with `MOMENT_COMPACT=1 .venv/bin/python start_moment.py`. New YouTube downloads use at most 360p and stay in the project folder without a second cache copy. The temporary WAV is removed after successful transcription. Existing cached originals and imported videos retain their resolution. Clips from a 360p source also export at 360p. For full quality, restart normally and start a fresh project.

For UI development, run the Python server and `npm run dev` inside `frontend`. Vite uses loopback port 4174 and proxies to `MOMENT_PORT`.

## Pipeline

1. **Source:** yt-dlp downloads YouTube video with its original-language audio. Dubbed tracks are filtered before quality selection. Uploads use the supplied audio unchanged.
2. **Transcript:** FFmpeg extracts 16 kHz mono audio. MLX Whisper runs locally and produces word timestamps. The first run downloads model weights into `.data/models`. Only one transcription worker runs at a time to avoid competing for the Mac's memory.
3. **Progress:** Whisper reports how much audio it has decoded. The interface shows audio position, total duration and elapsed time. Loading the model and waiting for another job are separate states. Cancellation terminates the worker.
4. **Selection:** the full transcript is covered in overlapping windows. OpenAI chooses eligible sentence ranges and checks their surrounding context, then ranks accepted candidates. The active `prompts/clip-editor-v3.txt` asks for a varied set: one concise 30–45 second clip, mostly fuller 45–90 second clips, a meaningful question-and-answer exchange, and an unexpected angle when the source supports it. The original v1 prompt remains unchanged. Cold-open montages and trailers are excluded. Rejected final cuts can be replaced from the saved shortlist, with bounded retries to limit API use. A sentence-level refinement pass can extend or move a cut before a final context review, and silence-limited padding avoids hard edges without borrowing the next speaker’s words.
5. **Export:** FFmpeg renders checked selections as MP4 files at the original dimensions, with H.264 CRF 17 and AAC audio. Clips are already saved on this Mac. Preview them in Moment, use **Show in Finder** to locate the originals, or **Save a copy…** for an additional browser download.

### Working with saved projects

- Results recheck file availability every five seconds and when the window regains focus. Moving or deleting a clip in Finder hides its file actions and shows recovery guidance. Restoring it brings the player and file actions back. Moving or deleting an open project folder returns to the input screen with an explanation.
- Project rows show creation time and preferences so repeated runs of one episode can be distinguished. Deletion confirmation names the exact project and date, and shows the total size including nested working files.
- The project library reads every saved job from `.data/jobs`, independently of browser history. **Remove from recent** hides a project without removing its files, and **Show all projects** includes hidden projects so they can be restored.
- **Delete project files…** requires an in-app confirmation and removes only that project's directory. It keeps the user's original imported file, separately saved copies, other projects and shared YouTube downloads. Active workers must finish stopping before deletion is allowed.
- **Find different clips** lets you change preferences and creates a new project using the saved source and transcript. It skips downloading and transcription, but uses API credits for fresh selection and review. It snapshots the transcript and links or copies the source so deleting an earlier project cannot break the new one.
- Processing continues after closing the tab while Moment is running and the Mac stays awake. Keep the tab open until an import finishes. Open a running project in the library to follow it again. Temporary connection loss triggers reconnection, and leaving a project view does not cancel it. **Stop processing** is explicit.
- Progress shows processing stages. Percentages are shown only for measured file import and source-download transfers, not as an estimated overall completion percentage.

A transcript without usable sentence boundaries returns an error, rather than a misleading successful empty session. A readable transcript may still yield fewer than five clips if none of the other candidates pass review. Word alignment and editorial checks reduce incomplete cuts but cannot guarantee perfect timing or judgment.

### How Moment looks for an interesting idea

Each transcript section gets four separate discovery calls: a coherent explanation, a supported contrarian take, a surprising result, and a meaningful statistic. Each pass returns up to two candidates and may return none. Contrarian and surprising passes must identify an expectation grounded in the speech and the explanation or evidence for the contrast. A speaker's personal expectation is not treated as mainstream consensus. The statistics pass treats numerical claims as a candidate signal, then checks their meaning, comparison, units, population, timeframe and caveats. It must not reward number density, invent missing context or imply external fact-checking. A numerical-density score is only a proposed evaluation idea, not an implemented ranking metric.

Candidates with nearly identical boundaries are merged, retaining the discovery reasons from each pass. Shared ranking, sentence refinement and final review still select at most five non-overlapping clips, with no quota for each discovery category. All editorial stages receive the same context decision path: include a question when its answer needs it, retain necessary setup, explanation and qualifications, and reject a thought that cannot finish within 30–90 seconds. These are model instructions and review gates, not a guarantee of semantic correctness.

This uses four discovery calls per usable section instead of one, so it increases API cost and processing time. The section diagnostics and candidate JSON record the passes and their provenance. Old candidate caches are rediscovered under the new version while saved transcripts remain reusable. Existing prompt versions are preserved, with new lens and context instructions composed around the common rules. Mocked regression tests verify orchestration and cache behavior. Whether these prompts improve posting quality still needs a comparison on fresh episodes.

## Code map

| Path | Responsibility |
| --- | --- |
| `server.py` | Loopback HTTP API, input validation and local media delivery |
| `project_library.py` | Disk-backed project listing, Finder reveal, visibility, deletion and input reuse |
| `video_pipeline.py` | Job state, cancellation and download/transcribe/select/export orchestration |
| `media_source.py` | Original-language audio selection and Node.js discovery |
| `transcribe.py` | Separate local Whisper process and progress snapshots |
| `clip_selection.py` | Transcript validation, range selection and context review |
| `editorial_refinement.py` | Collection variety, sentence-level refinement and safe audio padding |
| `clip_boundaries.py` | Sentence guards, eligible ranges and pipeline version |
| `openai_editor.py` | Structured OpenAI requests and safe error messages |
| `local_config.py` | Server-only settings from `.env` |
| `frontend/src/` | React interface, disk-backed project library and reconnecting job views |
| `legacy/` | Earlier HTML and Apple-model experiments, not served or executed |

## Local data and privacy

`.env`, `.venv`, `.data`, dependency folders and frontend builds are Git-ignored. The server serves only explicitly allowed frontend and clip paths. It does not serve `.env` or the job directory as a file listing. Do not put the key in a frontend variable.

Source audio, video, transcripts and exports stay in `.data`. Transcript excerpts, clip preferences and candidate text are sent to OpenAI for selection and review with `store: false`, and API calls can incur charges. Source media is not uploaded to OpenAI. There are no analytics or remote fonts.

Each job has a `job.json`, `transcript.json`, `transcription-progress.json` and, after selection begins, `selection-diagnostics.json`. Failed jobs retain `error.txt`. Original-audio downloads use a versioned cache so older dubbed downloads cannot be reused accidentally. Completed clips are reused only for matching URLs, preferences, pipeline versions and OpenAI models. All projects remain discoverable on disk, including stopped jobs and jobs that need attention. Project visibility is stored in `job.json`; the browser stores only the theme preference.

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

## Commit dates

Some author dates were reconstructed to space the unpublished history more evenly. They are not verified development dates. Original timestamps and the mapping are preserved in [the commit-history record](docs/commit-history.md).
