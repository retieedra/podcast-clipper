import { useEffect, useRef, useState } from "react";
import {
  ArrowUpRight,
  ArrowRight,
  Upload,
  Sun,
  Moon,
  Play,
  FileText,
  X,
  Download,
  Check,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Tabs, TabsList, TabsTrigger, TabsContent } from "@/components/ui/tabs";
import {
  Dialog,
  DialogContent,
  DialogTitle,
  DialogDescription,
} from "@/components/ui/dialog";
import { AsciiArt } from "@/components/AsciiArt";
import { youtubeSource, clock } from "./lib/source.js";

type Clip = {
  title: string;
  time: string;
  duration: string;
  quote: string;
  reason: string;
  start?: number;
  end?: number;
  video?: string;
  download?: string;
};
type Job = {
  id: string;
  kind: string;
  title: string;
  url?: string;
  status: string;
  stage: string;
  message: string;
  percent: number;
  error?: string;
  thumbnail?: string;
  clips: Clip[];
  focus?: string;
  created?: number;
};
type Session = {
  id: string;
  title: string;
  kind: string;
  date: string;
  url?: string;
  clips?: Clip[];
  demo?: boolean;
  jobId?: string;
  focus?: string;
};
const key = "moment.sessions.v1";
const steps = [
  ["download", "Source"],
  ["transcript", "Transcript"],
  ["select", "Moments"],
  ["export", "Clips"],
];
function readSessions(): Session[] {
  try {
    const v = JSON.parse(localStorage.getItem(key) || "[]");
    return Array.isArray(v)
      ? v
          .filter(
            (s) => s && typeof s.id === "string" && typeof s.title === "string",
          )
          .slice(0, 8)
      : [];
  } catch {
    return [];
  }
}
function formatClips(items: Clip[]): Clip[] {
  return items.map((c) => ({
    ...c,
    time:
      c.start !== undefined ? clock(c.start) + " – " + clock(c.end!) : c.time,
    duration:
      c.start !== undefined
        ? Math.round(c.end! - c.start) + " sec"
        : c.duration,
  }));
}

function cleanSessions(items: Session[]): Session[] {
  const seen = new Set<string>();
  return items.filter((s) => {
    const id = s.jobId || s.id;
    if (seen.has(id)) return false;
    if (
      !s.jobId &&
      s.url &&
      items.some(
        (x) =>
          x.jobId && x.url === s.url && (x.focus || "") === (s.focus || ""),
      )
    )
      return false;
    seen.add(id);
    return true;
  });
}

export default function App() {
  const [theme, setTheme] = useState(() => {
    try {
      return localStorage.getItem("moment.theme.pixel") === "dark"
        ? "dark"
        : "light";
    } catch {
      return "light";
    }
  });
  const [source, setSource] = useState("youtube"),
    [view, setView] = useState("upload"),
    [url, setUrl] = useState(""),
    [error, setError] = useState("");
  const [sessions, setSessions] = useState<Session[]>(readSessions),
    [active, setActive] = useState<Session | null>(null),
    [storageError, setStorageError] = useState(false);
  const [file, setFile] = useState<File | null>(null),
    [videoUrl, setVideoUrl] = useState(""),
    [dragging, setDragging] = useState(false);
  const [clips, setClips] = useState<Clip[]>([]),
    [detail, setDetail] = useState<Clip | null>(null),
    [job, setJob] = useState<Job | null>(null);
  const [focus, setFocus] = useState(""),
    [existing, setExisting] = useState<Job | null>(null);
  const [progress, setProgress] = useState("Opening your episode…"),
    [percent, setPercent] = useState(0);
  const videoInput = useRef<HTMLInputElement>(null),
    abort = useRef<AbortController | null>(null),
    upload = useRef<XMLHttpRequest | null>(null),
    jobId = useRef<string | null>(null),
    video = useRef<HTMLVideoElement>(null);
  const runId = useRef(0),
    fileInputId = "moment-video-file";
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    document.documentElement.classList.toggle("dark", theme === "dark");
    try {
      localStorage.setItem("moment.theme.pixel", theme);
    } catch {}
  }, [theme]);
  useEffect(() => {
    if (!file) {
      setVideoUrl("");
      return;
    }
    const u = URL.createObjectURL(file);
    setVideoUrl(u);
    return () => URL.revokeObjectURL(u);
  }, [file]);
  useEffect(
    () => () => {
      runId.current++;
      abort.current?.abort();
      upload.current?.abort();
    },
    [],
  );
  useEffect(() => {
    const controller = new AbortController();
    let link: string;
    setExisting(null);
    try {
      link = youtubeSource(url).url;
    } catch {
      return;
    }
    const timer = setTimeout(() => {
      fetch(
        "/api/episodes?" +
          new URLSearchParams({ url: link, focus: focus.trim() }),
        { signal: controller.signal },
      )
        .then((r) => r.json())
        .then((d) => {
          if (!controller.signal.aborted) setExisting(d.job || null);
        })
        .catch(() => {});
    }, 250);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [url, focus, view]);
  useEffect(() => {
    let stopped = false;
    Promise.all(
      readSessions().map(async (s) => {
        try {
          const r = await fetch(
            s.jobId
              ? "/api/jobs/" + s.jobId
              : "/api/episodes?" +
                  new URLSearchParams({
                    url: s.url || "",
                    focus: s.focus || "",
                  }),
          );
          if (!r.ok) return s;
          const payload = await r.json(),
            j = s.jobId ? payload : payload.job;
          if (!j) return s;
          return {
            ...s,
            title: j.title,
            jobId: j.id,
            focus: j.focus || "",
            ...(j.status === "complete" ? { clips: formatClips(j.clips) } : {}),
          };
        } catch {
          return s;
        }
      }),
    ).then((fresh) => {
      if (!stopped)
        setSessions((old) =>
          cleanSessions(old.map((s) => fresh.find((f) => f.id === s.id) || s)),
        );
    });
    return () => {
      stopped = true;
    };
  }, []);
  useEffect(() => {
    try {
      localStorage.setItem(key, JSON.stringify(sessions));
    } catch {
      setStorageError(true);
    }
  }, [sessions]);
  function save(data: Partial<Session> & { title: string; kind: string }) {
    const s = {
      id: crypto.randomUUID(),
      date: new Date().toISOString(),
      focus: focus.trim(),
      ...data,
    } as Session;
    setSessions((old) => {
      const next = cleanSessions([
        s,
        ...old.filter((x) => x.id !== s.id),
      ]).slice(0, 8);
      try {
        localStorage.setItem(key, JSON.stringify(next));
      } catch {
        setStorageError(true);
      }
      return next;
    });
    return s;
  }
  function changeSource(next: string) {
    setSource(next);
    setError("");
    setActive(null);
  }
  function begin() {
    runId.current++;
    abort.current?.abort();
    const controller = new AbortController();
    abort.current = controller;
    setJob(null);
    jobId.current = null;
    setError("");
    setPercent(0);
    setProgress("Opening your episode…");
    setView("processing");
    video.current?.pause();
    return { token: runId.current, controller };
  }
  async function watch(
    id: string,
    session: Session,
    token: number,
    controller: AbortController,
  ) {
    jobId.current = id;
    while (token === runId.current && !controller.signal.aborted) {
      const response = await fetch("/api/jobs/" + id, {
        signal: controller.signal,
      });
      const data = (await response.json()) as Job;
      if (!response.ok)
        throw Error("This session could not be found. Please start again.");
      if (token !== runId.current) return;
      setJob(data);
      setProgress(data.message);
      setPercent(data.percent);
      if (session.title !== data.title) {
        session = { ...session, title: data.title, jobId: id };
        setActive(save(session));
      }
      if (data.status === "error")
        throw Error(data.error || "This episode could not be processed.");
      if (data.status === "cancelled") {
        setView("upload");
        return;
      }
      if (data.status === "complete") {
        const items = formatClips(data.clips);
        setClips(items);
        setView("results");
        setActive(
          save({
            ...session,
            title: data.title,
            jobId: id,
            clips: items,
            demo: false,
          }),
        );
        return;
      }
      await new Promise<void>((resolve) => {
        const done = () => {
          clearTimeout(t);
          controller.signal.removeEventListener("abort", done);
          resolve();
        };
        const t = setTimeout(done, 1000);
        controller.signal.addEventListener("abort", done, { once: true });
      });
    }
  }
  function failure(e: unknown, token: number) {
    if (token !== runId.current) return;
    setError(
      e instanceof Error
        ? e.message
        : "Something went wrong. Please try again.",
    );
    setView("upload");
  }
  async function addLink(e?: React.FormEvent, force = false) {
    e?.preventDefault();
    let link;
    try {
      link = youtubeSource(url);
    } catch (e) {
      setError((e as Error).message);
      return;
    }
    const { token, controller } = begin();
    const session = save({
      kind: "youtube",
      title: existing?.title || "Opening episode…",
      url: link.url,
    });
    setActive(session);
    try {
      const response = await fetch("/api/jobs/youtube", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url: link.url, focus: focus.trim(), force }),
        signal: controller.signal,
      });
      const data = await response.json();
      if (!response.ok) throw Error(data.error || "Could not open this video.");
      if (token !== runId.current) {
        if (!data.reused)
          void fetch("/api/jobs/" + data.id, { method: "DELETE" });
        return;
      }
      setActive(save({ ...session, title: data.title, jobId: data.id }));
      await watch(
        data.id,
        { ...session, title: data.title },
        token,
        controller,
      );
    } catch (e) {
      if (!controller.signal.aborted) failure(e, token);
    }
  }
  function selectVideo(f?: File) {
    if (!f) return;
    if (
      !/\.(mp4|mov|webm)$/i.test(f.name) ||
      (f.type && !f.type.startsWith("video/"))
    ) {
      setError("Choose an MP4, MOV or WebM video.");
      return;
    }
    if (f.size > 2 * 1024 ** 3) {
      setError("Choose a video under 2 GB.");
      return;
    }
    setError("");
    setFile(f);
    setActive(null);
  }
  async function processVideo() {
    if (!file) return;
    const { token, controller } = begin();
    setProgress("Uploading your video…");
    const session = save({ kind: "video", title: file.name });
    setActive(session);
    try {
      const data = await new Promise<Job>((resolve, reject) => {
        const xhr = new XMLHttpRequest();
        upload.current = xhr;
        xhr.open("POST", "/api/jobs/upload");
        xhr.setRequestHeader("X-Filename", encodeURIComponent(file.name));
        xhr.setRequestHeader(
          "X-Moment-Focus",
          encodeURIComponent(focus.trim()),
        );
        xhr.setRequestHeader(
          "Content-Type",
          file.type || "application/octet-stream",
        );
        xhr.upload.onprogress = (e) => {
          if (e.lengthComputable && token === runId.current) {
            setPercent(Math.round((e.loaded / e.total) * 8));
            setProgress(
              `Uploading your video: ${Math.round((e.loaded / e.total) * 100)}%`,
            );
          }
        };
        xhr.onload = () => {
          try {
            const data = JSON.parse(xhr.responseText);
            xhr.status < 300
              ? resolve(data)
              : reject(Error(data.error || "Upload failed."));
          } catch {
            reject(Error("The local processing service is unavailable."));
          }
        };
        xhr.onerror = () =>
          reject(Error("Upload interrupted. Please try again."));
        xhr.onabort = () => reject(Error("Upload cancelled."));
        xhr.send(file);
      });
      upload.current = null;
      if (token !== runId.current) {
        void fetch("/api/jobs/" + data.id, { method: "DELETE" });
        return;
      }
      setActive(save({ ...session, jobId: data.id }));
      await watch(data.id, session, token, controller);
    } catch (e) {
      if (!controller.signal.aborted) failure(e, token);
    }
  }
  function cancel() {
    runId.current++;
    abort.current?.abort();
    upload.current?.abort();
    if (jobId.current)
      void fetch("/api/jobs/" + jobId.current, { method: "DELETE" });
    jobId.current = null;
    setView("upload");
  }
  function restart() {
    cancel();
    setActive(null);
    setFile(null);
    setUrl("");
    setExisting(null);
    setFocus("");
    setError("");
    setSource("youtube");
  }
  async function openSession(s: Session) {
    if (view === "processing") cancel();
    setFocus(s.focus || "");
    setActive(s);
    setFile(null);
    setError("");
    if (Array.isArray(s.clips)) {
      setClips(s.clips);
      setView("results");
    } else if (s.jobId) {
      const { token, controller } = begin();
      setActive(s);
      try {
        await watch(s.jobId, s, token, controller);
      } catch (e) {
        if (!controller.signal.aborted) failure(e, token);
      }
    } else {
      setView("upload");
      setSource(s.kind === "video" ? "video" : "youtube");
      if (s.url) setUrl(s.url);
    }
    document
      .getElementById("workspace")
      ?.scrollIntoView({ behavior: "smooth", block: "start" });
  }
  function removeSession(id: string) {
    setSessions((old) => {
      const next = old.filter((x) => x.id !== id);
      try {
        localStorage.setItem(key, JSON.stringify(next));
      } catch {
        setStorageError(true);
      }
      return next;
    });
    if (active?.id === id) setActive(null);
  }
  const currentStep =
    job?.stage === "done"
      ? 4
      : job?.stage === "select"
        ? 2
        : job?.stage === "export"
          ? 3
          : job?.stage === "transcript" && job.percent >= 30
            ? 1
            : 0;
  return (
    <>
      <div className="edge-waves" aria-hidden="true">
        <div className="edge-wave edge-wave-left">
          <AsciiArt />
        </div>
        <div className="edge-wave edge-wave-right">
          <AsciiArt />
        </div>
      </div>
      <header>
        <a className="brand" href="/" aria-label="Moment home">
          moment<span>.</span>
        </a>
        <div className="header-actions">
          <a className="history-link" href="#recent">
            Previous sessions <ArrowUpRight size={13} />
          </a>
          <Button
            variant="ghost"
            size="icon"
            className="theme-toggle"
            aria-label={
              theme === "light"
                ? "Switch to dark theme"
                : "Switch to light theme"
            }
            onClick={() => setTheme(theme === "light" ? "dark" : "light")}
          >
            {theme === "light" ? <Moon size={17} /> : <Sun size={17} />}
          </Button>
        </div>
      </header>
      <main>
        <div className={"intro" + (view !== "upload" ? " intro-compact" : "")}>
          <div className="intro-copy">
            <h1>Find your next clip.</h1>
          </div>
        </div>
        <div id="workspace">
          {view === "upload" && (
            <section className="workspace">
              <div className="workspace-topline">
                <span>New session</span>
              </div>
              <Tabs
                value={source}
                onValueChange={(v) => changeSource(String(v))}
              >
                <TabsList className="source-tabs" aria-label="Source type">
                  <TabsTrigger value="youtube">YouTube link</TabsTrigger>
                  <TabsTrigger value="video">Upload video</TabsTrigger>
                </TabsList>
                <div className="moment-focus">
                  <label htmlFor="moment-focus">
                    What moments are you looking for? <span>Optional</span>
                  </label>
                  <Input
                    id="moment-focus"
                    value={focus}
                    onChange={(e) => setFocus(e.target.value)}
                    maxLength={500}
                    placeholder="e.g. Surprising insights, practical advice, or funny moments"
                    autoComplete="off"
                  />
                </div>
                <TabsContent value="youtube" className="source-panel">
                  <label htmlFor="youtube-url" className="field-label">
                    YouTube video
                  </label>
                  <form onSubmit={(e) => void addLink(e)}>
                    <div className="url-field">
                      <Play className="play-icon" size={20} />
                      <Input
                        id="youtube-url"
                        className="url-input"
                        type="url"
                        placeholder="Paste a YouTube link"
                        required
                        value={url}
                        onChange={(e) => setUrl(e.target.value)}
                        autoComplete="off"
                      />
                      <Button type="submit" className="primary">
                        {existing?.status === "complete"
                          ? "Open clips"
                          : existing
                            ? "View progress"
                            : "Find clips"}{" "}
                        <ArrowRight size={15} />
                      </Button>
                    </div>
                  </form>
                  {existing && (
                    <div className="existing-episode">
                      <div>
                        <strong>{existing.title}</strong>
                        <p>
                          {existing.status === "complete"
                            ? "You already have clips from this episode."
                            : "This episode is already processing."}
                        </p>
                      </div>
                      {existing.status === "complete" && (
                        <Button
                          variant="link"
                          className="text-button"
                          onClick={() => void addLink(undefined, true)}
                        >
                          Process again <ArrowRight size={13} />
                        </Button>
                      )}
                    </div>
                  )}
                </TabsContent>
                <TabsContent value="video" className="source-panel">
                  {!file ? (
                    <label
                      htmlFor={fileInputId}
                      className={"dropzone" + (dragging ? " dragging" : "")}
                      tabIndex={0}
                      role="button"
                      aria-label="Choose a podcast video"
                      onKeyDown={(e) => {
                        if (e.key === "Enter" || e.key === " ") {
                          e.preventDefault();
                          videoInput.current?.click();
                        }
                      }}
                      onDragOver={(e) => {
                        e.preventDefault();
                        setDragging(true);
                      }}
                      onDragLeave={() => setDragging(false)}
                      onDrop={(e) => {
                        e.preventDefault();
                        setDragging(false);
                        selectVideo(e.dataTransfer.files[0]);
                      }}
                    >
                      <input
                        id={fileInputId}
                        ref={videoInput}
                        type="file"
                        accept="video/mp4,video/quicktime,video/webm,.mp4,.mov,.webm"
                        hidden
                        onChange={(e) => selectVideo(e.target.files?.[0])}
                      />
                      <Upload className="upload-icon" size={28} />
                      <h2>Drop your episode here</h2>
                      <p>
                        or <span className="text-link">browse files</span>
                      </p>
                      <small>MP4 · MOV · WEBM</small>
                    </label>
                  ) : (
                    <>
                      <video
                        id="source-video"
                        ref={video}
                        src={videoUrl}
                        controls
                        playsInline
                      />
                      <div className="file-row">
                        <div>
                          <strong>{file.name}</strong>
                          <small>
                            {(file.size / 1024 / 1024).toFixed(1)} MB
                          </small>
                        </div>
                        <Button
                          variant="link"
                          className="text-button"
                          onClick={() => {
                            setFile(null);
                            setActive(null);
                            setError("");
                          }}
                        >
                          Remove
                        </Button>
                      </div>
                    </>
                  )}
                  <div className="bottom-row">
                    <span />
                    <Button
                      className="primary"
                      disabled={!file}
                      onClick={processVideo}
                    >
                      Find clips <ArrowRight size={14} />
                    </Button>
                  </div>
                </TabsContent>
              </Tabs>
              <div className="workspace-footer">
                <span>
                  30–90 seconds <span className="divider">/</span> Up to 5
                  moments
                </span>
              </div>
              {error && (
                <div role="alert" className="error">
                  <p>{error}</p>
                  <span>You can retry or choose another source.</span>
                </div>
              )}
            </section>
          )}
          {view === "processing" && (
            <section className="processing job-processing" aria-busy="true">
              {job?.thumbnail && (
                <div className="processing-visual">
                  <img src={job.thumbnail} alt="Podcast episode artwork" />
                </div>
              )}
              <h2 className="processing-source">
                {job?.title || active?.title}
              </h2>
              <div className="processing-status-row">
                <div className="signal-loader" aria-hidden="true">
                  {Array.from({ length: 9 }, (_, i) => (
                    <i key={i} style={{ "--i": i } as React.CSSProperties} />
                  ))}
                </div>
                <p className="processing-status" aria-live="polite">
                  {progress}
                </p>
              </div>
              <div className="job-progress">
                <div
                  role="progressbar"
                  aria-label="Episode processing"
                  aria-valuemin={0}
                  aria-valuemax={100}
                  aria-valuenow={percent}
                  className="progress-track"
                >
                  <div id="progress-bar" style={{ width: percent + "%" }} />
                </div>
                <span>{percent}%</span>
              </div>
              <ol className="processing-steps">
                {steps.map(([id, label], i) => (
                  <li
                    key={id}
                    className={
                      i < currentStep
                        ? "done"
                        : i === currentStep
                          ? "current"
                          : ""
                    }
                  >
                    {i < currentStep ? (
                      <Check size={12} />
                    ) : (
                      <span className="step-pixel" />
                    )}
                    {label}
                  </li>
                ))}
              </ol>
              <Button variant="link" className="text-button" onClick={cancel}>
                Cancel
              </Button>
            </section>
          )}
          {view === "results" && (
            <section className="results">
              <div className="results-heading">
                <div>
                  <h2 className="result-source">{active?.title}</h2>
                  <p className="results-label">
                    {clips.some((c) => c.video) ? "Your clips" : "Your moments"}
                  </p>
                </div>
                <Button className="secondary" onClick={restart}>
                  New session <ArrowUpRight size={14} />
                </Button>
              </div>
              {!clips.length && (
                <p className="panel-description">
                  No complete 30–90 second moments were found. Try another
                  source.
                </p>
              )}
              {clips.length > 0 && !clips.some((c) => c.video) && (
                <p className="prototype-note">
                  Transcript selections. Add the source video to create playable
                  clips.
                </p>
              )}
              <div
                className={
                  "clips" + (clips.some((c) => c.video) ? " video-clips" : "")
                }
              >
                {clips.map((c, i) => (
                  <article
                    className={"clip" + (c.video ? " video-clip" : "")}
                    key={i}
                  >
                    {c.video && (
                      <video
                        controls
                        playsInline
                        preload="metadata"
                        src={c.video}
                        aria-label={"Clip " + (i + 1) + ": " + c.title}
                      />
                    )}
                    <div className="clip-content">
                      <span className="clip-number">
                        {String(i + 1).padStart(2, "0")}
                      </span>
                      <h3>{c.title}</h3>
                      <p className="time">
                        {c.time} · {c.duration}
                      </p>
                      <p className="clip-reason">{c.reason}</p>
                      <div className="clip-actions">
                        <Button
                          variant="link"
                          className="text-button"
                          onClick={() => setDetail(c)}
                        >
                          Transcript <ArrowUpRight size={13} />
                        </Button>
                        {c.download && (
                          <a
                            className="clip-download"
                            href={c.download}
                            download
                          >
                            <Download size={14} />
                            Download MP4
                          </a>
                        )}
                      </div>
                    </div>
                  </article>
                ))}
              </div>
            </section>
          )}
        </div>
        <section id="recent" className="recent">
          <div className="section-heading">
            <h2>Previous sessions</h2>
            <span>
              {sessions.length ? String(sessions.length).padStart(2, "0") : ""}
            </span>
          </div>
          {sessions.length ? (
            sessions.map((s) => (
              <div className="session-shell" key={s.id}>
                <button
                  className="session-row"
                  disabled={view === "processing"}
                  onClick={() => openSession(s)}
                >
                  <span className="session-icon">
                    {s.kind === "youtube" || s.kind === "video" ? (
                      <Play size={17} />
                    ) : (
                      <FileText size={18} />
                    )}
                  </span>
                  <span className="session-info">
                    <strong>{s.title}</strong>
                    <small>
                      {new Date(s.date).toLocaleDateString(undefined, {
                        month: "short",
                        day: "numeric",
                      })}{" "}
                      ·{" "}
                      {Array.isArray(s.clips)
                        ? `${s.clips.length} ${s.clips.some((c) => c.video) ? (s.clips.length === 1 ? "clip" : "clips") : s.clips.length === 1 ? "moment" : "moments"}`
                        : s.jobId
                          ? "Open session"
                          : "Ready to process"}
                    </small>
                  </span>
                  <ArrowUpRight size={13} />
                </button>
                <Button
                  variant="ghost"
                  size="icon-sm"
                  className="remove-session"
                  aria-label={"Remove session " + s.title}
                  onClick={() => removeSession(s.id)}
                >
                  <X size={13} />
                </Button>
              </div>
            ))
          ) : (
            <p className="empty-history">Your sessions will appear here.</p>
          )}
          {storageError && (
            <p className="storage-note" role="status">
              Session history could not be saved in this browser.
            </p>
          )}
        </section>
      </main>
      <Dialog
        open={!!detail}
        onOpenChange={(open) => {
          if (!open) setDetail(null);
        }}
      >
        <DialogContent className="moment-dialog">
          <p className="field-label">SELECTED MOMENT</p>
          <DialogTitle>{detail?.title}</DialogTitle>
          <DialogDescription>
            {detail?.time} · {detail?.duration}
          </DialogDescription>
          <blockquote>{detail?.quote}</blockquote>
          <p>{detail?.reason}</p>
        </DialogContent>
      </Dialog>
    </>
  );
}
