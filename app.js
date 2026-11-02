const $ = id => document.getElementById(id);
const samples = [
  { title: 'Why more content isn’t always the answer', cover: 'A better idea beats a bigger calendar.', time: '08:14 – 09:02', duration: '48 sec', quote: 'When you already have a great conversation, the question is not always what to make next. It is what someone might have missed the first time around.', reason: 'A clear point of view that makes sense without the full episode, with a useful takeaway for a marketing audience.' },
  { title: 'The question behind the metric', cover: 'What are we actually measuring?', time: '16:32 – 17:44', duration: '72 sec', quote: 'Are we looking for people to watch, or for people to understand? Those goals can overlap, but they do not always lead you to make the same decisions.', reason: 'The question gives the answer its context, and the exchange invites viewers to think about a familiar problem differently.' },
  { title: 'Start with the conversation', cover: 'The good part is already there.', time: '28:06 – 29:02', duration: '56 sec', quote: 'Sometimes the most useful thing a guest says comes after the planned answer, when they start explaining what actually happened.', reason: 'A specific observation with a complete thought, offering a natural opening for a short clip.' }
];
let sourceUrl = null;
let timers = [];
const wave = $('wave');
for (let i = 0; i < 54; i++) { const bar = document.createElement('i'); bar.style.height = `${5 + Math.abs(Math.sin(i * 1.79) * Math.cos(i * .31)) * 23}px`; wave.append(bar); }
function show(view) {
  for (const name of ['upload', 'processing', 'results']) $(`${name}-view`).hidden = name !== view;
  ['nav1','nav2','nav3'].forEach((id, i) => $(id).classList.toggle('active', i === ['upload','processing','results'].indexOf(view)));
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
  stopTimers(); $('source-video').pause(); show('processing');
  const titles = ['Getting the conversation ready', 'Finding moments worth sharing', 'Putting the clips together'];
  $('progress-title').textContent = titles[0]; $('progress-bar').style.width = '8%';
  [...$('process-steps').children].forEach(p => p.style.color = '');
  titles.forEach((title, i) => timers.push(setTimeout(() => {
    $('progress-title').textContent = title; $('progress-bar').style.width = `${(i+1)*32}%`;
    [...$('process-steps').children].forEach((p,j) => p.style.color = j <= i ? '#294c3a' : '');
  }, i * 1100 + 100)));
  timers.push(setTimeout(() => { show('results'); $('restart').focus({preventScroll:true}); }, 3500));
}
$('generate').onclick = runDemo;
$('demo').onclick = runDemo;
$('cancel').onclick = () => { stopTimers(); show('upload'); $('demo').focus(); };
$('restart').onclick = () => { stopTimers(); clearFile(); show('upload'); $('dropzone').focus(); };
$('clips').innerHTML = samples.map((clip,i) => `<article class="clip"><div class="clip-art"><div class="eyebrow">MOMENT ${String(i+1).padStart(2,'0')} / SAMPLE EPISODE</div><h3>${clip.cover}</h3><small>CONVERSATIONS IN MARKETING · ${clip.duration}</small></div><div class="clip-body"><div class="time">${clip.time} <span> / ${clip.duration}</span></div><h3>${clip.title}</h3><p>${clip.reason}</p><button data-clip="${i}">Explore this moment <span>↗</span></button><span class="download-label">Video download available when service is connected</span></div></article>`).join('');
$('clips').addEventListener('click', e => {
  const button = e.target.closest('[data-clip]'); if (!button) return;
  const clip = samples[Number(button.dataset.clip)];
  $('detail-title').textContent = clip.title; $('detail-time').textContent = `${clip.time} · ${clip.duration}`;
  $('detail-quote').textContent = clip.quote; $('detail-reason').textContent = clip.reason; $('details').showModal();
});
$('close-dialog').onclick = () => $('details').close();
$('details').addEventListener('click', e => { if (e.target === $('details')) { const r = $('details').getBoundingClientRect(); if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) $('details').close(); } });
window.addEventListener('pagehide', () => { stopTimers(); if (sourceUrl) URL.revokeObjectURL(sourceUrl); });
