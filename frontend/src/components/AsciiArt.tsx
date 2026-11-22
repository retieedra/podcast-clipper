"use client";

import { useEffect, useRef, useState } from "react";

// Motion source: the user-supplied 21st.dev recipe, stored locally.
// https://21st.dev/community/ascii/editor?from=b6e23c2a-9cc5-4292-8bdf-de8767a22ae7
// Render each sampled cell independently so size and palette stay consistent.
export function AsciiArt({
  className,
  paused = false,
}: {
  className?: string;
  paused?: boolean;
}) {
  const video = useRef<HTMLVideoElement>(null),
    canvas = useRef<HTMLCanvasElement>(null);
  const [reduced, setReduced] = useState(
    () =>
      typeof window !== "undefined" &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches,
  );
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    const query = matchMedia("(prefers-reduced-motion: reduce)");
    const change = () => setReduced(query.matches);
    query.addEventListener("change", change);
    return () => query.removeEventListener("change", change);
  }, []);
  useEffect(() => {
    const element = video.current!;
    const sync = () => {
      if (paused || reduced || document.hidden || failed) element.pause();
      else
        void element.play().catch(() => {
          /* Poster provides the static fallback. */
        });
    };
    sync();
    document.addEventListener("visibilitychange", sync);
    return () => {
      document.removeEventListener("visibilitychange", sync);
      element.pause();
    };
  }, [paused, reduced, failed]);
  useEffect(() => {
    const target = canvas.current!,
      ctx = target.getContext("2d")!;
    const sample = document.createElement("canvas"),
      reader = sample.getContext("2d", { willReadFrequently: true })!;
    const poster = new Image();
    poster.src = "/art/pixel-wave.png";
    const cell = 9,
      palette = [
        [0, 155, 55],
        [239, 184, 0],
        [235, 0, 100],
      ];
    let frame = 0,
      last = -1,
      width = 0,
      height = 0,
      cols = 0,
      rows = 0,
      dirty = true;
    const resize = () => {
      width = target.clientWidth;
      height = target.clientHeight;
      const ratio = Math.min(devicePixelRatio || 1, 3);
      target.width = Math.round(width * ratio);
      target.height = Math.round(height * ratio);
      ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
      ctx.imageSmoothingEnabled = false;
      cols = Math.ceil(width / cell);
      rows = Math.ceil(height / cell);
      sample.width = cols;
      sample.height = rows;
      dirty = true;
    };
    const observer = new ResizeObserver(resize);
    observer.observe(target);
    resize();
    const markDirty = () => {
      dirty = true;
    };
    window.addEventListener("scroll", markDirty, { passive: true });
    poster.onload = () => {
      dirty = true;
    };
    const draw = () => {
      const movie = video.current!;
      const moving = !reduced && !failed && movie.readyState >= 2;
      const source = moving ? movie : poster;
      const sw = moving ? movie.videoWidth : poster.naturalWidth,
        sh = moving ? movie.videoHeight : poster.naturalHeight;
      if (!sw || !sh || !cols || !rows) return;
      // Preserve the clip's vertical movement and crop the center, as in the supplied component.
      const cropWidth = Math.min(sw, (sh * width) / height);
      reader.drawImage(
        source,
        (sw - cropWidth) / 2,
        0,
        cropWidth,
        sh,
        0,
        0,
        cols,
        rows,
      );
      const pixels = reader.getImageData(0, 0, cols, rows).data;
      const bounds = target.getBoundingClientRect();
      const mirrored = !!target.closest(".edge-wave-right");
      const readingAreas = Array.from(
        document.querySelectorAll(
          ".workspace,.processing,.results,.recent,.intro h1",
        ),
      )
        .map((element) => element.getBoundingClientRect())
        .filter((rect) => rect.width && rect.height);
      ctx.clearRect(0, 0, width, height);
      for (let y = 0; y < rows; y++)
        for (let x = 0; x < cols; x++) {
          const i = (y * cols + x) * 4,
            value = Math.max(pixels[i], pixels[i + 1], pixels[i + 2]) / 255;
          // Stable per-dot seeds prevent flickering as the wave moves.
          const seed =
            (Math.imul(x + 19, 374761393) ^ Math.imul(y + 37, 668265263)) >>> 0;
          const noise =
            ((Math.imul(seed ^ (seed >>> 13), 1274126177) >>> 0) % 1009) / 1009;
          if (noise > 0.44 || value < 0.08) continue;
          const vertical = (y * cell) / height;
          // Reach toward the headline at the top, tapering to the margins below.
          const reach =
            0.9 + 0.1 * Math.exp(-Math.pow((vertical - 0.23) / 0.17, 2));
          const inward = (x * cell) / width / reach;
          if (inward > 1) continue;
          const edgeFade = Math.min(1, Math.max(0, 1 - inward) / 0.22);
          const screenX = mirrored
            ? bounds.right - x * cell - 2
            : bounds.left + x * cell + 2;
          const screenY = bounds.top + y * cell + 2;
          // Feather opacity per square rather than hiding the artwork behind a hard panel edge.
          // A gently varying falloff makes the transition organic without moving or blurring cells.
          let readingFade = 1;
          for (const rect of readingAreas) {
            const dx = Math.max(rect.left - screenX, 0, screenX - rect.right);
            const dy = Math.max(rect.top - screenY, 0, screenY - rect.bottom);
            const feather =
              76 + 16 * Math.sin(screenY / 89) + 9 * Math.sin(screenY / 37);
            const t = Math.min(1, Math.hypot(dx, dy) / feather);
            readingFade = Math.min(readingFade, t * t * (3 - 2 * t));
          }
          const fade = edgeFade * readingFade;
          if (fade < 0.005) continue;
          // Blend the palette independently at every dot, without rectangular patches.
          const tone = (x * 0.071 + y * 0.033 + noise * 1.7) % 3;
          const first = Math.floor(tone),
            blend = tone - first;
          const colorNoise = ((seed >>> 8) % 997) / 997;
          const c = palette[(first + (colorNoise < blend ? 1 : 0)) % 3];
          const strength = Math.min(1, Math.pow((value - 0.08) / 0.48, 0.4));
          ctx.fillStyle = `rgba(${c.join(",")},${((0.9 + strength * 0.1) * fade).toFixed(3)})`;
          ctx.fillRect(x * cell, y * cell, 4, 4);
        }
      dirty = false;
    };
    function tick(now: number) {
      const movie = video.current!;
      if (
        !document.hidden &&
        now - last > 50 &&
        (dirty || (!movie.paused && !reduced && !failed))
      ) {
        last = now;
        draw();
      }
      frame = requestAnimationFrame(tick);
    }
    frame = requestAnimationFrame(tick);
    return () => {
      cancelAnimationFrame(frame);
      observer.disconnect();
      window.removeEventListener("scroll", markDirty);
      poster.onload = null;
    };
  }, [reduced, failed]);
  return (
    <div className={className} style={{ width: "100%", height: "100%" }}>
      <video
        ref={video}
        src="/art/pixel-wave.mp4"
        poster="/art/pixel-wave.png"
        autoPlay={!paused && !reduced}
        loop
        muted
        playsInline
        preload="auto"
        aria-hidden="true"
        onError={() => setFailed(true)}
        style={{ display: "none" }}
      />
      <canvas
        ref={canvas}
        aria-hidden="true"
        style={{ display: "block", width: "100%", height: "100%" }}
      />
    </div>
  );
}
