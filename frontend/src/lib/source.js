export function youtubeSource(value) {
  let u; try { u = new URL(value.trim()); } catch { throw Error('Paste a valid YouTube video link.'); }
  const host = u.hostname.replace(/^www\./, '');
  if (!['https:', 'http:'].includes(u.protocol) || u.username || u.password) throw Error('Paste a valid YouTube video link.');
  let id;
  if (host === 'youtu.be') id = u.pathname.split('/')[1];
  else if (['youtube.com', 'm.youtube.com'].includes(host)) id = u.pathname === '/watch' ? u.searchParams.get('v') : ['shorts', 'live', 'embed'].includes(u.pathname.split('/')[1]) ? u.pathname.split('/')[2] : null;
  if (!/^[A-Za-z0-9_-]{11}$/.test(id || '')) throw Error('Use a YouTube video link, rather than a channel or playlist.');
  return { id, url: 'https://www.youtube.com/watch?v=' + id };
}
export function parseSrt(text) {
  const seconds = t => {if(!/^\d{2,}:\d{2}:\d{2}[,.]\d{3}$/.test(t.trim())) throw Error('Expected SRT timestamps in hours:minutes:seconds,milliseconds.'); return t.trim().split(':').reduce((n,x)=>n*60+Number(x.replace(',','.')),0);};
  return text.replace(/^\uFEFF/, '').trim().split(/\r?\n\s*\r?\n/).map(block => {
    const lines=block.trim().split(/\r?\n/), i=lines.findIndex(x=>x.includes('-->'));
    if(i<0) throw Error('Expected timestamped SRT cues.');
    const [a,b]=lines[i].split(/\s*-->\s*/);
    return {start:seconds(a),end:seconds(b),text:lines.slice(i+1).join(' ')};
  });
}
export const clock = s => Math.floor(s/60)+':'+String(Math.floor(s%60)).padStart(2,'0');
