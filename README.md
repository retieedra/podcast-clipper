# Moment

Moment turns a podcast episode into up to five clips, each 30 to 90 seconds long. Paste a YouTube link or upload a video. Describe a moment you remember, or leave the topic blank and see what Moment finds.

## What you need

- A Mac with Apple silicon and a few GB of free space for the models and video files
- Python 3.12 and Node.js 22.12 or newer with npm
- An OpenAI API key with credits and access to the model in `.env.example`

The Python dependencies include MLX Whisper, yt-dlp and FFmpeg. The first transcription downloads the Whisper model.

## Run it locally

From the project folder, run these commands once.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
npm ci --prefix frontend
cp -n .env.example .env
```

Open `.env` in a text editor and paste your key after `OPENAI_API_KEY=`. If needed, set `OPENAI_MODEL` to a model you can use that supports structured outputs through the Responses API.

```sh
.venv/bin/python start_moment.py
```

Moment opens at [127.0.0.1:4176](http://127.0.0.1:4176). Next time, double-click **Open Moment.command**.

## How it works

```mermaid
flowchart LR
  A["YouTube link<br/>or video file"] --> B["Whisper<br/>transcript"]
  B --> C["Explanation"] & D["Counterargument"] & E["Surprise"] & F["Statistic"]
  C & D & E & F --> G["Rank and<br/>review cuts"]
  G --> H["FFmpeg<br/>export"]
  H --> I["Up to five<br/>MP4 clips"]
```

Whisper runs on your Mac. Moment sends transcript excerpts, timing and your preferences to OpenAI for [clip selection and review](prompts/). The audio and video stay on your computer.

Play the clips in Moment and use **Show in Finder** to locate the MP4s. **Find different clips** reuses the transcript. If YouTube blocks a download, upload the video file instead.

## Tests

```sh
.venv/bin/python -m unittest discover
npm test --prefix frontend
npm run build --prefix frontend
```

The tests mock OpenAI calls. For details on reconstructed dates in the early project history, see [commit history](docs/commit-history.md).
