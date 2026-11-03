const $ = id => document.getElementById(id);
// Fixed, decorative meters: these do not claim to visualize the uploaded audio.
document.querySelectorAll('[data-wave]').forEach(meter => {
  for (let i = 0; i < Number(meter.dataset.wave); i++) {
    const bar = document.createElement('i');
    bar.style.setProperty('--h', `${5 + Math.round(Math.abs(Math.sin(i * 1.7) * Math.cos(i * .41)) * 27)}px`);
    bar.style.setProperty('--delay', `${i * -.07}s`);
    meter.append(bar);
  }
});
const samples = [
  { title: 'Why more content isn’t always the answer', cover: 'A better idea beats a bigger calendar.', time: '08:14 – 09:02', duration: '48 sec', quote: 'When you already have a great conversation, the question is not always what to make next. It is what someone might have missed the first time around.', reason: 'A clear point of view that makes sense without the full episode, with a useful takeaway for a marketing audience.' },
  { title: 'The question behind the metric', cover: 'What are we actually measuring?', time: '16:32 – 17:44', duration: '72 sec', quote: 'Are we looking for people to watch, or for people to understand? Those goals can overlap, but they do not always lead you to make the same decisions.', reason: 'The question gives the answer its context, and the exchange invites viewers to think about a familiar problem differently.' },
  { title: 'Start with the conversation', cover: 'The good part is already there.', time: '28:06 – 29:02', duration: '56 sec', quote: 'Sometimes the most useful thing a guest says comes after the planned answer, when they start explaining what actually happened.', reason: 'A specific observation with a complete thought, offering a natural opening for a short clip.' }
];
let sourceUrl = null;
let timers = [];
function show(view) {
  for (const name of ['upload', 'processing', 'results']) $(`${name}-view`).hidden = name !== view;
}
function selectFile(file) {
  if (!file) return;
  if (!(/\.(mp4|mov|webm)$/i.test(file.name)) || (file.type && !file.type.startsWith('video/'))) { $('error').textContent = 'Choose an MP4, MOV, or WebM video to preview the workflow.'; return; }
  clearFile();
  sourceUrl = URL.createObjectURL(file);
  $('source-video').src = sourceUrl;
  $('filename').textContent = file.name;
  $('filemeta').textContent = `${(file.size / 1024 / 1024).toFixed(1)} MB · Local preview`;
  $('selected').hidden = false;
  $('dropzone').hidden = true;
  $('generate').disabled = false;
}
function clearFile() {
  $('source-video').pause();
  $('source-video').removeAttribute('src');
  $('source-video').load();
  if (sourceUrl) URL.revokeObjectURL(sourceUrl);
  sourceUrl = null;
  $('file').value = '';
  $('selected').hidden = true;
  $('dropzone').hidden = false;
  $('generate').disabled = true;
  $('error').textContent = '';
}
$('file').addEventListener('change', e => selectFile(e.target.files[0]));
$('dropzone').addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); $('file').click(); } });
for (const name of ['dragenter','dragover']) $('dropzone').addEventListener(name, e => { e.preventDefault(); $('dropzone').classList.add('dragging'); });
for (const name of ['dragleave','drop']) $('dropzone').addEventListener(name, e => { e.preventDefault(); $('dropzone').classList.remove('dragging'); });
$('dropzone').addEventListener('drop', e => selectFile(e.dataTransfer.files[0]));
$('remove').onclick = clearFile;
$('source-video').addEventListener('error', () => { if (sourceUrl) $('error').textContent = 'This browser cannot preview this video format. You can still explore the example workflow.'; });
function stopTimers() { timers.forEach(clearTimeout); timers = []; }
function runDemo() {
  $('mode').textContent="Simulated processing"; render(samples, true);
  stopTimers(); $('source-video').pause(); show('processing');
  const titles = ['Getting the transcript…', 'Finding moments…', 'Creating clips…'];
  $('progress-title').textContent = titles[0]; $('progress-bar').style.width = '8%';
  titles.forEach((title, i) => timers.push(setTimeout(() => {
    $('progress-title').textContent = title; $('progress-bar').style.width = `${(i+1)*32}%`;
  }, i * 1100 + 100)));
  timers.push(setTimeout(() => { show('results'); $('restart').focus({preventScroll:true}); }, 3500));
}
$('generate').onclick = runDemo;

$('cancel').onclick = () => { request?.abort(); stopTimers(); show('upload'); $('demo').focus(); };
$('restart').onclick = () => { stopTimers(); clearFile(); show('upload'); $('dropzone').focus(); };
let current = [], request = null;
function render(items, demo) {
  current = items;
  $('quote-note').textContent = demo ? 'Example transcript' : 'Source transcript';
  $('result-note').textContent = demo ? 'Illustrative clips from the video demo. These are not extracted from your upload.' : items.length ? 'Selected from your transcript by the local model. Video export is not connected.' : 'No valid 30–90 second selection in this excerpt. Try another passage with a complete exchange.';
  $('clips').replaceChildren();
  items.forEach((item,i) => {
    const row=document.createElement('article'); row.className='clip';
    const info=document.createElement('div'), h=document.createElement('h3'), time=document.createElement('p'), button=document.createElement('button'), number=document.createElement('span');
    number.className='clip-number'; number.textContent=String(i+1).padStart(2,'0'); number.setAttribute('aria-hidden','true');
    h.textContent=item.title; time.className='time'; time.textContent=item.time+' · '+item.duration;
    button.className='text-button'; button.textContent='Liner notes ↗'; button.dataset.clip=i;
    button.setAttribute('aria-label', `View details for ${item.title}`);
    info.append(h,time); row.append(number,info,button); $('clips').append(row);
  });
}
function parseSrt(text) {
  const seconds=t=>t.split(':').reduce((n,x)=>n*60+Number(x.replace(',','.')),0);
  return text.trim().split(/\r?\n\s*\r?\n/).map(block=>{
    const lines=block.trim().split(/\r?\n/), i=lines.findIndex(x=>x.includes('-->'));
    if(i<0) throw Error('Expected timestamped SRT cues.');
    const [a,b]=lines[i].split(/\s*-->\s*/);
    return {start:seconds(a),end:seconds(b),text:lines.slice(i+1).join(' ')};
  });
}
async function testPrompt(file) {
  const controller=new AbortController(); request=controller;
  $('error').textContent=''; $('source-video').pause(); show('processing');
  $('mode').textContent='On-device language model'; $('progress-title').textContent='Reading the transcript…'; $('progress-bar').style.width='45%';
  try {
    if(file && file.size>200000) throw Error('Choose a shorter transcript excerpt.');
    const rows=file ? (/\.srt$/i.test(file.name)?parseSrt(await file.text()):JSON.parse(await file.text())) : await (await fetch('/examples/editor-test.json')).json();
    const response=await fetch('/api/select',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(rows),signal:controller.signal});
    if(!response.headers.get('Content-Type')?.includes('application/json')) throw Error('Start the local model server with python3 server.py.');
    const body=await response.json(); if(!response.ok) throw Error(body.error || 'Selection failed.');
    const clock=s=>Math.floor(s/60)+':'+String(Math.floor(s%60)).padStart(2,'0');
    render(body.clips.map(c=>({...c,time:clock(c.start)+' – '+clock(c.end),duration:Math.round(c.end-c.start)+' sec'})),false);
    show('results'); $('restart').focus();
  } catch(e) {if(!controller.signal.aborted){show('upload'); $('error').textContent=e.message;}}
  finally {if(request===controller) request=null;}
}
$('demo').onclick=()=>testPrompt();
$('transcript').onchange=e=>{const f=e.target.files[0];e.target.value='';if(f)testPrompt(f);};
$('clips').addEventListener('click', e => {
  const button = e.target.closest('[data-clip]'); if (!button) return;
  const clip = current[Number(button.dataset.clip)];
  $('detail-title').textContent = clip.title; $('detail-time').textContent = `${clip.time} · ${clip.duration}`;
  $('detail-quote').textContent = clip.quote; $('detail-reason').textContent = clip.reason; $('details').showModal();
});
$('close-dialog').onclick = () => $('details').close();
$('details').addEventListener('click', e => { if (e.target === $('details')) { const r = $('details').getBoundingClientRect(); if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) $('details').close(); } });
window.addEventListener('pagehide', () => { stopTimers(); if (sourceUrl) URL.revokeObjectURL(sourceUrl); });
