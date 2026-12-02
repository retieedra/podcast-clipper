import { useEffect, useRef, useState } from "react";
import {
  ArrowUpRight,
  ArrowRight,
  Upload,
  Sun,
  Moon,
  Play,
  FolderOpen,
  MoreHorizontal,
  Trash2,
  Check,
  X,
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
import { requestJson, connectionMessage } from "./lib/api.js";
import { jobUpdates } from "./lib/jobs.js";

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
  available?: boolean;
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
  hidden?: boolean;
  can_retry?: boolean;
  busy?: boolean;
  storage_bytes?: number;
  download_percent?: number;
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
  status?: string;
  hidden?: boolean;
  can_retry?: boolean;
  busy?: boolean;
  storage_bytes?: number;
};
const steps = [
  ["download", "Source"],
  ["transcript", "Transcript"],
  ["select", "Moments"],
  ["export", "Clips"],
];
function sessionFromJob(j: Job): Session {
  return {
    id: j.id, jobId: j.id, title: j.title, kind: j.kind,
    date: new Date((j.created || 0) * 1000).toISOString(),
    url: j.url, focus: j.focus || "", status: j.status,
    hidden: j.hidden, can_retry: j.can_retry, busy: j.busy,
    storage_bytes: j.storage_bytes,
    ...(j.status === "complete" ? { clips: formatClips(j.clips) } : {}),
  };
}
function projectStatus(s: Session) {
  if (s.status === "complete") {
    const missing = s.clips?.filter(c => c.available === false).length || 0;
    return `${s.clips?.length || 0} ${(s.clips?.length || 0) === 1 ? "clip" : "clips"}${missing ? ` · ${missing} missing` : ""}`;
  }
  if (s.status === "error") return "Needs attention";
  if (s.status === "cancelled") return s.busy ? "Stopping…" : "Stopped";
  return s.status === "uploading" ? "Importing video" : "Processing";
}
function projectDate(date: string) {
  return new Date(date).toLocaleString(undefined, {
    month: "short", day: "numeric", hour: "numeric", minute: "2-digit",
  });
}
function storageSize(bytes = 0) {
  return bytes >= 1024 ** 3 ? `${(bytes / 1024 ** 3).toFixed(1)} GB` : `${(bytes / 1024 ** 2).toFixed(1)} MB`;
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
  const [sessions, setSessions] = useState<Session[]>([]),
    [active, setActive] = useState<Session | null>(null),
    [libraryError, setLibraryError] = useState("");
  const [showHidden, setShowHidden] = useState(false),
    [manage, setManage] = useState<Session | null>(null),
    [deleteConfirm, setDeleteConfirm] = useState(false),
    [actionError, setActionError] = useState(""),
    [actionBusy, setActionBusy] = useState(false),
    [retryProject, setRetryProject] = useState<Session | null>(null),
    [retryFocus, setRetryFocus] = useState(""),
    [reconnecting, setReconnecting] = useState(false);
  const [notice, setNotice] = useState(""),
    [fileStatusError, setFileStatusError] = useState("");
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
  async function refreshLibrary() {
    const data = await requestJson("/api/projects");
    setSessions(data.projects.map(sessionFromJob));
    setLibraryError("");
  }
  useEffect(() => {
    let stopped = false;
    let timer: ReturnType<typeof setTimeout>;
    async function refresh() {
      try {
        const data = await requestJson("/api/projects");
        if (!stopped) {
          setSessions(data.projects.map(sessionFromJob));
          setLibraryError("");
        }
      } catch {
        if (!stopped) setLibraryError("Cannot reach your project library. It will appear when Moment reconnects automatically.");
      }
      if (!stopped) timer = setTimeout(refresh, 5000);
    }
    void refresh();
    return () => { stopped = true; clearTimeout(timer); };
  }, []);
  // Finder and other tabs can change saved files while this result stays open.
  useEffect(() => {
    const id = active?.jobId;
    if (!id || view !== "results") return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    let checking = false;
    async function checkFiles() {
      if (checking || controller.signal.aborted) return;
      checking = true;
      clearTimeout(timer);
      try {
        const data = await requestJson(`/api/jobs/${id}`, { signal: controller.signal }) as Job;
        if (controller.signal.aborted) return;
        setFileStatusError("");
        setActive(sessionFromJob(data));
        setClips(formatClips(data.clips));
      } catch (e) {
        if (controller.signal.aborted) return;
        if ((e as { status?: number }).status === 404) {
          setActive(null); setClips([]); setDetail(null); setView("upload");
          setFile(null); setFocus(""); setUrl(""); setExisting(null); setError("");
          setNotice("This project's folder was moved or deleted. Choose another project or add a source.");
        } else {
          setFileStatusError("Cannot check saved files while Moment is disconnected. Reconnecting automatically…");
        }
      } finally {
        checking = false;
        if (!controller.signal.aborted) timer = setTimeout(checkFiles, 5000);
      }
    }
    setFileStatusError("");
    void checkFiles();
    window.addEventListener("focus", checkFiles);
    return () => {
      controller.abort(); clearTimeout(timer);
      window.removeEventListener("focus", checkFiles);
    };
  }, [active?.jobId, view]);
  function save(data: Partial<Session> & { title: string; kind: string }) {
    const s = { id: data.jobId || data.id || crypto.randomUUID(), date: new Date().toISOString(), focus: focus.trim(), ...data } as Session;
    if (s.jobId) {
      s.id = s.jobId;
      setSessions(old => [s, ...old.filter(x => x.id !== s.id)]);
    }
    return s;
  }
  async function projectAction(id: string, action: string, body = {}) {
    return requestJson(`/api/projects/${id}/${action}`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
  }
  async function revealClip(c: Clip) {
    if (!active?.jobId || !c.video) return;
    try {
      await projectAction(active.jobId, "reveal", { clip: c.video.split("?")[0].split("/").pop() });
      setError("");
    } catch (e) { setError((e as Error).message); }
  }
  function showRetry(s: Session) {
    setRetryProject(s); setRetryFocus(s.focus || ""); setActionError("");
  }
  async function findDifferentClips() {
    if (!retryProject?.jobId) return;
    setActionBusy(true); setActionError("");
    try {
      const data = await projectAction(retryProject.jobId, "retry", { focus: retryFocus.trim() }) as Job;
      setRetryProject(null);
      const { token, controller } = begin();
      const session = save(sessionFromJob(data));
      setActive(session);
      void watch(data.id, session, token, controller).catch(e => {
        if (!controller.signal.aborted) failure(e, token);
      });
    } catch (e) { setActionError((e as Error).message); }
    finally { setActionBusy(false); }
  }
  async function manageProject(action: "reveal" | "visibility" | "delete") {
    if (!manage?.jobId) return;
    const target = manage;
    setActionBusy(true); setActionError("");
    try {
      if (action === "delete") {
        await requestJson(`/api/projects/${manage.jobId}`, { method: "DELETE" });
        if (active?.jobId === manage.jobId) {
          setActive(null); setClips([]); setDetail(null); setView("upload");
          setFile(null); setFocus(""); setUrl(""); setExisting(null); setError("");
        }
      } else {
        await projectAction(manage.jobId, action, action === "visibility" ? { hidden: !manage.hidden } : {});
      }
      setManage(null); setDeleteConfirm(false);
      if (action === "delete") {
        setSessions(old => old.filter(s => s.id !== target.id));
        setNotice(`Deleted project files for “${target.title}” (${projectDate(target.date)}).`);
      } else if (action === "visibility") {
        setSessions(old => old.map(s => s.id === target.id ? { ...s, hidden: !target.hidden } : s));
        setNotice(target.hidden ? "Project restored to recent." : "Removed from recent. Find it under Show all projects. Its files are still saved.");
      }
      try { await refreshLibrary(); }
      catch { setLibraryError("Your change was saved. Reconnecting to refresh the project library…"); }
    } catch (e) { setActionError((e as Error).message); }
    finally { setActionBusy(false); }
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
    setNotice("");
    setPercent(0);
    setReconnecting(false);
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
    for await (const data of jobUpdates(id, {
      signal: controller.signal,
      onConnectionChange: (disconnected: boolean) => {
        if (token === runId.current) setReconnecting(disconnected);
      },
    })) {
      if (token !== runId.current) return;
      setJob(data);
      setProgress(data.message);

      if (session.title !== data.title) {
        session = { ...session, title: data.title, jobId: id };
        setActive(save(session));
      }
      if (data.status === "error") {
        setActive(save(sessionFromJob(data)));
        setError(data.error || "This episode could not be processed.");
        setView("job-error");
        return;
      }
      if (data.status === "cancelled") {
        setActive(save(sessionFromJob(data)));
        setView("job-error");
        setError("Processing was stopped. Saved source files are still available.");
        return;
      }
      if (data.status === "complete") {
        const items = formatClips(data.clips);
        setClips(items);
        setView("results");
        setActive(save(sessionFromJob(data)));
        return;
      }
    }
  }
  function failure(e: unknown, token: number) {
    if (token !== runId.current) return;
    setError(
      e instanceof Error
        ? e.message
        : "Something went wrong. Please try again.",
    );
    setView(jobId.current ? "job-error" : "upload");
  }
  async function addLink(e?: React.FormEvent) {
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
      const data = await requestJson("/api/jobs/youtube", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url: link.url, focus: focus.trim() }),
        signal: controller.signal,
      });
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
    setProgress("Importing your video…");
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
            setPercent(Math.round((e.loaded / e.total) * 100));
            setProgress(
              `Importing your video: ${Math.round((e.loaded / e.total) * 100)}%`,
            );
          }
        };
        xhr.onload = () => {
          try {
            const data = JSON.parse(xhr.responseText);
            xhr.status < 300
              ? resolve(data)
              : reject(Error(data.error || "Import failed."));
          } catch {
            reject(Error("The local processing service is unavailable."));
          }
        };
        xhr.onerror = () => reject(Error(connectionMessage));
        xhr.onabort = () => reject(Error("Import cancelled."));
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
  async function cancel() {
    const token = runId.current;
    const id = jobId.current;
    if (id) {
      try {
        await requestJson("/api/jobs/" + id, { method: "DELETE" });
        if (token !== runId.current) return;
        setError("");
      } catch (e) { if (token === runId.current) setError(`Could not confirm that processing stopped. ${(e as Error).message}`); return; }
    }
    runId.current++;
    abort.current?.abort(); upload.current?.abort();
    jobId.current = null;
    setReconnecting(false); setView("upload");
  }
  function leaveProcessing() {
    runId.current++; abort.current?.abort(); jobId.current = null;
    setReconnecting(false); setView("upload"); setActive(null); setError("");
  }
  function restart() {
    leaveProcessing();
    setFile(null); setUrl(""); setExisting(null); setFocus(""); setSource("youtube");
  }
  async function openSession(s: Session) {
    setFocus(s.focus || ""); setActive(s); setFile(null); setError("");
    setSource(s.kind === "video" ? "video" : "youtube"); setUrl(s.url || "");
    if (s.jobId) {
      const { token, controller } = begin();
      setActive(s);
      try { await watch(s.jobId, s, token, controller); }
      catch (e) { if (!controller.signal.aborted) failure(e, token); }
    }
    document.getElementById("workspace")?.scrollIntoView({ behavior: "smooth", block: "start" });
  }
  const currentStep =
    job?.stage === "done"
      ? 4
      : job?.stage === "select"
        ? 2
        : job?.stage === "export"
          ? 3
          : job?.stage === "transcript"
            ? 1
            : 0;
  const managed = sessions.find(s => s.id === manage?.id) || manage;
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
            Project library <ArrowUpRight size={13} />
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
        {notice && <div className="action-notice" role="status"><span>{notice}</span><Button variant="ghost" size="icon" aria-label="Dismiss message" onClick={() => setNotice("")}><X size={16} /></Button></div>}
        <div className={"intro" + (view !== "upload" ? " intro-compact" : "")}>
          <div className="intro-copy">
            <h1>Find your next clip.</h1>
          </div>
        </div>
        <div id="workspace">
          {view === "upload" && (
            <section className="workspace">
              <div className="workspace-topline">
                <span>New project</span>
              </div>
              <Tabs
                value={source}
                onValueChange={(v) => changeSource(String(v))}
              >
                <TabsList className="source-tabs" aria-label="Source type">
                  <TabsTrigger value="youtube">YouTube link</TabsTrigger>
                  <TabsTrigger value="video">Choose video</TabsTrigger>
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
                  <form onSubmit={(e) => {
                    e.preventDefault();
                    if (existing) void openSession(sessionFromJob(existing));
                    else void addLink();
                  }}>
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
                      {existing.status === "complete" && existing.can_retry && !existing.busy && (
                        <Button
                          variant="link"
                          className="text-button"
                          onClick={() => showRetry(sessionFromJob(existing))}
                        >
                          Find different clips <ArrowRight size={13} />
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
                      <small>MP4 · MOV · WEBM · Up to 2 GB</small>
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
              <p className="local-note">Video stays on this Mac, and transcription runs here. Transcript excerpts and your preferences go to OpenAI to find and review clips, which uses your API credits.</p>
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
              {reconnecting && <p className="connection-note" role="status">Connection interrupted. Processing may still be running. Reconnecting automatically…</p>}
              {!reconnecting && ((!job && source === "video") || (job?.stage === "download" && job.download_percent != null)) && (
                <div className="job-progress">
                  <progress max={100} value={!job ? percent : job.download_percent} aria-label={!job ? "Video import" : "Source download"} />
                  <span>{!job ? percent : job.download_percent}%</span>
                </div>
              )}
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
              <p className="local-note">{job ? "You can close this tab. Processing continues while Moment is running and your Mac is awake. Return to the project library to check progress." : "Keep this tab open until your source has been added."}</p>
              {error && <p role="alert" className="error">{error}</p>}
              <div className="project-actions">
                {job && <Button variant="link" className="text-button" onClick={leaveProcessing}>Back to library</Button>}
                <Button variant="link" className="text-button" onClick={() => void cancel()}>Stop processing</Button>
              </div>
            </section>
          )}
          {view === "job-error" && (
            <section className="workspace job-error">
              <h2>{active?.title || "Project unavailable"}</h2>
              <p role="alert">{error}</p>
              <div className="project-actions">
                {active?.can_retry && !active.busy && <Button className="primary" onClick={() => showRetry(active)}>Find different clips</Button>}
                <Button className="secondary" onClick={restart}>Choose a source</Button>
              </div>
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
                  New project <ArrowUpRight size={14} />
                </Button>
              </div>
              <div className="saved-project-row">
                <p>{clips.some(c => c.available === false) ? "Some clip files are missing" : "Saved on this Mac"} · Original video format</p>
                {active?.can_retry && <Button variant="link" className="text-button" onClick={() => showRetry(active)}>Find different clips <ArrowRight size={13} /></Button>}
              </div>
              {fileStatusError && <p className="connection-note" role="status">{fileStatusError}</p>}
              {error && <p role="alert" className="error">{error}</p>}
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
                    {c.video && c.available === false && <p className="missing-file">This clip was moved or deleted from its project folder. {active?.can_retry ? "Put it back in that folder, or use Find different clips to create a new set." : "Put it back in that folder, or add the source again."}</p>}
                    {c.video && c.available !== false && (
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
                        {c.video && c.available !== false && (
                          <Button className="clip-download" variant="outline" onClick={() => void revealClip(c)}><FolderOpen size={14} />Show in Finder</Button>
                        )}
                        {c.download && c.available !== false && (
                          <a
                            className="clip-download"
                            href={c.download}
                            download
                          >
                            Save a copy…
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
            <h2>Project library</h2>
            <Button variant="link" className="text-button" onClick={() => setShowHidden(v => !v)}>{showHidden ? "Show recent" : "Show all projects"}</Button>
          </div>
          <p className="library-note">Saved on this Mac{showHidden ? " · Including projects removed from recent" : ""}</p>
          {libraryError && <p className="storage-note" role="status">{libraryError}</p>}
          {sessions.filter(s => showHidden || !s.hidden).map(s => (
            <div className="session-shell" key={s.id}>
              <button className="session-row" disabled={view === "processing" && !job} onClick={() => void openSession(s)}>
                <span className="session-icon"><Play size={17} /></span>
                <span className="session-info">
                  <strong>{s.title}</strong>
                  <small>{projectDate(s.date)} · {projectStatus(s)}{s.hidden ? " · Hidden from recent" : ""}</small>
                  {s.focus && <span className="session-focus">{s.focus}</span>}
                </span>
                <ArrowUpRight size={13} />
              </button>
              <Button variant="ghost" size="icon" className="remove-session" aria-label={"Manage project " + s.title + ", " + projectDate(s.date)} onClick={() => { setManage(s); setDeleteConfirm(false); setActionError(""); }}><MoreHorizontal size={18} /></Button>
            </div>
          ))}
          {!libraryError && !sessions.some(s => showHidden || !s.hidden) && <p className="empty-history">{sessions.length ? "No recent projects. Choose Show all projects to find saved work." : "Your saved projects will appear here."}</p>}
        </section>
      </main>
      <Dialog open={!!manage} onOpenChange={open => { if (!open && !actionBusy) { setManage(null); setDeleteConfirm(false); } }}>
        <DialogContent className="moment-dialog project-dialog" showCloseButton={!actionBusy}>
          <DialogTitle>{deleteConfirm ? "Delete project files?" : manage?.title}</DialogTitle>
          {deleteConfirm && <p className="delete-project-name">{manage?.title}</p>}
          <p className="project-identity">{manage && projectDate(manage.date)} · {storageSize(managed?.storage_bytes)}</p>
          <DialogDescription>{deleteConfirm ? "Permanently delete all files in this project folder, including clips, transcript and working source. This cannot be undone in Moment. Your original imported file, separately saved copies, other projects and shared YouTube downloads are kept." : "Removing this project from recent keeps all its files. Deleting project files removes the working files from this Mac."}</DialogDescription>
          {actionError && <p role="alert" className="error">{actionError}</p>}
          <div className="project-menu">
            {deleteConfirm ? <>
              <Button variant="outline" autoFocus disabled={actionBusy} onClick={() => setDeleteConfirm(false)}>Keep project</Button>
              <Button variant="destructive" className="delete-files" disabled={actionBusy} onClick={() => void manageProject("delete")}>{actionBusy ? "Deleting…" : "Delete project files"}</Button>
            </> : <>
              <Button variant="outline" disabled={actionBusy} onClick={() => void manageProject("reveal")}><FolderOpen size={15} />Show in Finder</Button>
              <Button variant="outline" disabled={actionBusy} onClick={() => void manageProject("visibility")}>{manage?.hidden ? "Restore to recent" : "Remove from recent"}</Button>
              <Button variant="outline" disabled={actionBusy || managed?.busy || ["queued", "processing", "uploading"].includes(managed?.status || "")} onClick={() => setDeleteConfirm(true)}><Trash2 size={15} />Delete project files…</Button>
              {(managed?.busy || ["queued", "processing", "uploading"].includes(managed?.status || "")) && <p className="local-note">Stop processing before deleting this project.</p>}
            </>}
          </div>
        </DialogContent>
      </Dialog>
      <Dialog open={!!retryProject} onOpenChange={open => { if (!open && !actionBusy) setRetryProject(null); }}>
        <DialogContent className="moment-dialog project-dialog" showCloseButton={!actionBusy}>
          <DialogTitle>Find different clips</DialogTitle>
          <DialogDescription>Reuse the saved video and transcript from {retryProject?.title}. This creates a new project and uses API credits for a new selection.</DialogDescription>
          <label htmlFor="retry-focus">What moments are you looking for?</label>
          <Input id="retry-focus" value={retryFocus} onChange={e => setRetryFocus(e.target.value)} maxLength={500} placeholder="e.g. More practical advice, fewer personal stories" />
          {actionError && <p role="alert" className="error">{actionError}</p>}
          <Button className="primary" disabled={actionBusy} onClick={() => void findDifferentClips()}>{actionBusy ? "Starting…" : "Find clips"}<ArrowRight size={14} /></Button>
        </DialogContent>
      </Dialog>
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
