import { useEffect, useRef } from 'react'

// One motif throughout: a cross made from thirteen square pixels.
export function PixelScene({ paused }: { paused: boolean }) {
 const canvas=useRef<HTMLCanvasElement>(null),phase=useRef(0)
 useEffect(()=>{
  const el=canvas.current!,ctx=el.getContext('2d')!,reduce=matchMedia('(prefers-reduced-motion: reduce)')
  let frame=0,last=0,width=0,height=0,elapsed=phase.current
  const colors=[[12,104,122],[66,48,126],[158,45,111],[131,151,48]]
  const color=(n:number)=>{const p=((n%4)+4)%4,i=Math.floor(p),f=p-i;return `rgb(${colors[i].map((v,j)=>Math.round(v*(1-f)+colors[(i+1)%4][j]*f)).join(',')})`}
  const resize=()=>{width=el.clientWidth;height=el.clientHeight;el.width=width;el.height=height}
  const observer=new ResizeObserver(resize);observer.observe(el);resize()
  function cross(x:number,y:number,size:number,hue:number,opacity:number){ctx.globalAlpha=opacity;for(let a=-2;a<=2;a++)for(let b=-2;b<=2;b++)if((Math.abs(a)<=0||Math.abs(b)<=0)||(Math.abs(a)===1&&Math.abs(b)===1)){ctx.fillStyle=color(hue+a*.09+b*.08);ctx.fillRect(Math.round(x+a*size),Math.round(y+b*size),size-1,size-1)}ctx.globalAlpha=1}
  function draw(t:number){
   ctx.clearRect(0,0,width,height);const small=width<650
   const marks:{x:number,y:number,size:number,hue:number}[]=[]
   // Two clusters, both built entirely from the same repeated cross.
   for(const [cx,cy,baseHue] of (small?[[.13,.15,.15],[.88,.81,1.7]]:[[.13,.42,.1],[.88,.46,1.4]])){
    const spacing=small?36:55
    for(let a=-1;a<=1;a++)for(let b=-1;b<=1;b++)if(a===0||b===0)marks.push({x:width*cx+a*spacing,y:height*cy+b*spacing,size:small?6:9,hue:baseHue+a*.2+b*.2})
   }
   const extras=small?[[.76,.12,3,3],[.45,.09,2,1],[.09,.85,3,0],[.58,.93,2,2]]:[[.31,.14,3,3],[.67,.13,3,1],[.03,.83,3,0],[.31,.85,2,2],[.74,.88,3,3],[.97,.17,2,1]]
   for(const [x,y,size,hue] of extras)marks.push({x:width*x,y:height*y,size,hue})
   marks.forEach((m,i)=>{const intro=reduce.matches?1:Math.max(0,Math.min(1,(t-i*.035)/1.15));const ease=1-Math.pow(1-intro,3);const spread=1-ease;const drift=reduce.matches?0:Math.sin(t*.32+i*1.7)*(small?3:5);const lift=reduce.matches?0:Math.cos(t*.28+i*.8)*(small?3:5);cross(m.x+drift+Math.sin(i*2.7)*145*spread,m.y+lift+(i%2?80:-80)*spread,m.size,m.hue+(reduce.matches?0:Math.sin(t*.15)*.23),ease*.94)})
  }
  function tick(now:number){if(!last)last=now;if(now-last>40){if(!paused&&!reduce.matches&&!document.hidden)elapsed+=Math.min(now-last,70)/1000;last=now;phase.current=elapsed;draw(elapsed)}frame=requestAnimationFrame(tick)}
  draw(elapsed);frame=requestAnimationFrame(tick)
  return()=>{cancelAnimationFrame(frame);observer.disconnect()}
 },[paused])
 return <canvas className="pixel-scene" ref={canvas} aria-hidden="true"/>
}
