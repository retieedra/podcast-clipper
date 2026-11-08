"use client"

import { useEffect, useRef, useState } from 'react'

// Motion source: the user-supplied 21st.dev recipe, stored locally.
// https://21st.dev/community/ascii/editor?from=b6e23c2a-9cc5-4292-8bdf-de8767a22ae7
// Render each sampled cell independently so size and palette stay consistent.
export function AsciiArt({ className, paused = false }: { className?: string; paused?: boolean }) {
 const video = useRef<HTMLVideoElement>(null), canvas = useRef<HTMLCanvasElement>(null)
 const [reduced, setReduced] = useState(() => typeof window !== 'undefined' && window.matchMedia('(prefers-reduced-motion: reduce)').matches)
 const [failed, setFailed] = useState(false)
 useEffect(() => {
  const query = matchMedia('(prefers-reduced-motion: reduce)')
  const change = () => setReduced(query.matches)
  query.addEventListener('change', change)
  return () => query.removeEventListener('change', change)
 }, [])
 useEffect(() => {
  const element = video.current!
  const sync = () => {
   if (paused || reduced || document.hidden || failed) element.pause()
   else void element.play().catch(() => { /* Poster provides the static fallback. */ })
  }
  sync(); document.addEventListener('visibilitychange', sync)
  return () => { document.removeEventListener('visibilitychange', sync); element.pause() }
 }, [paused, reduced, failed])
 useEffect(() => {
  const target = canvas.current!, ctx = target.getContext('2d')!
  const sample = document.createElement('canvas'), reader = sample.getContext('2d', { willReadFrequently: true })!
  const poster = new Image(); poster.src = '/art/pixel-wave.png'
  const cell = 8, palette = [[42,100,59],[169,140,24],[178,58,112]]
  let frame = 0, last = -1, width = 0, height = 0, cols = 0, rows = 0, dirty = true
  const resize = () => {
   width = target.clientWidth; height = target.clientHeight
   const ratio = Math.min(devicePixelRatio || 1, 3)
   target.width = Math.round(width * ratio); target.height = Math.round(height * ratio)
   ctx.setTransform(ratio, 0, 0, ratio, 0, 0);ctx.imageSmoothingEnabled = false
   cols = Math.ceil(width / cell); rows = Math.ceil(height / cell)
   sample.width = cols; sample.height = rows; dirty = true
  }
  const observer = new ResizeObserver(resize); observer.observe(target); resize()
  poster.onload = () => { dirty = true }
  const draw = () => {
   const movie = video.current!
   const moving = !reduced && !failed && movie.readyState >= 2
   const source = moving ? movie : poster
   const sw = moving ? movie.videoWidth : poster.naturalWidth, sh = moving ? movie.videoHeight : poster.naturalHeight
   if (!sw || !sh || !cols || !rows) return
   // Preserve the clip's vertical movement and crop the center, as in the supplied component.
   const cropWidth = Math.min(sw, sh * width / height)
   reader.drawImage(source, (sw-cropWidth)/2, 0, cropWidth, sh, 0, 0, cols, rows)
   const pixels = reader.getImageData(0, 0, cols, rows).data
   ctx.clearRect(0, 0, width, height)
   for (let y=0;y<rows;y++) for (let x=0;x<cols;x++) {
    const i=(y*cols+x)*4, value=Math.max(pixels[i],pixels[i+1],pixels[i+2])/255
    if (value < .095) continue
    // Interleaved patches of all three colors, rather than a single tint per edge.
    const index=((Math.floor(x/3)+Math.floor(y/4))%3+3)%3
    const c=palette[index], strength=Math.min(1, Math.pow((value-.095)/.66,.7))
    ctx.fillStyle=`rgba(${c.join(',')},${(.2+strength*.8).toFixed(3)})`
    ctx.fillRect(x*cell, y*cell, cell-2, cell-2)
   }
   dirty=false
  }
  function tick(now:number) {
   const movie=video.current!
   if (!document.hidden && now-last>50 && (dirty || (!movie.paused && !reduced && !failed))) { last=now;draw() }
   frame=requestAnimationFrame(tick)
  }
  frame=requestAnimationFrame(tick)
  return () => { cancelAnimationFrame(frame);observer.disconnect();poster.onload=null }
 }, [reduced, failed])
 return <div className={className} style={{width:'100%',height:'100%'}}>
  <video ref={video} src="/art/pixel-wave.mp4" poster="/art/pixel-wave.png" autoPlay={!paused&&!reduced} loop muted playsInline preload="auto" aria-hidden="true" onError={()=>setFailed(true)} style={{display:'none'}} />
  <canvas ref={canvas} aria-hidden="true" style={{display:'block',width:'100%',height:'100%'}} />
 </div>
}
