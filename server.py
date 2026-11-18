"""Loopback-only Moment API, background video jobs and local media delivery."""
import json, math, mimetypes, re, subprocess, threading
from urllib.parse import unquote, parse_qs
import video_pipeline as pipeline
import local_config
from openai_editor import generate
from clip_boundaries import mark_boundaries, eligible_ranges
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
ROOT = Path(__file__).resolve().parent
LOCK = threading.Lock()
FILES = {'/':'index.html', '/index.html':'index.html', '/styles.css':'styles.css', '/app.js':'app.js', '/examples/editor-test.json':'examples/editor-test.json'}
def select(rows, focus=''):
    local_config.api_key()
    focus=pipeline.validate_focus(focus)
    if not isinstance(rows, list) or not rows or len(rows)>500:
        raise ValueError("Use a timestamped transcript excerpt with 1–500 segments.")
    lines = []
    prev = 0
    for i,r in enumerate(rows):
        if not isinstance(r,dict): raise ValueError("Each segment needs start, end and text.")
        a,b,t = (r.get(k) for k in ('start','end','text'))
        if not all(type(v) in (int,float) and math.isfinite(v) for v in (a,b)) or not (prev<=a<b) or not isinstance(t,str) or not t.strip():
            raise ValueError("Segments need ordered, non-overlapping times in seconds and nonempty text.")
        prev=b
        lines.append(f'S{i} [{a:g} to {b:g} sec]: {t}')
    transcript='Select complete exchanges. S1-S4, for example, includes every segment from S1 through S4.\n'+'\n'.join(lines)
    if len(transcript)>7500: raise ValueError("Use a shorter excerpt for this first prompt test (about 5 minutes).")
    rows=mark_boundaries(rows)
    ranges=eligible_ranges(rows)
    if not ranges: return {'clips':[]}
    if len(ranges)>250: raise ValueError("Choose a shorter excerpt with fewer possible cuts.")
    transcript=pipeline.focus_context(focus)+transcript
    cuts=generate((ROOT/'prompts/clip-editor-v1.txt').read_text(),transcript,ranges)
    used=set(); valid=[]
    for c in cuts[:3]:
        if c['range'] not in ranges: continue
        a,b=map(int,re.findall(r'\d+',c['range']))
        if type(a)!=int or type(b)!=int or not 0<=a<=b<len(rows): continue
        ids=set(range(a,b+1)); start,end=rows[a]['start'],rows[b]['end']
        if ids & used or not 30<=end-start<=90: continue
        used.update(ids)
        valid.append(dict(title=c['title'],reason=c['payoff'],start=start,end=end,quote=' '.join(r['text'] for r in rows[a:b+1]),boundary_checked=True,context_before=rows[a].get('context_before',' '.join(r['text'] for r in rows[max(0,a-2):a])),context_after=rows[b].get('context_after',' '.join(r['text'] for r in rows[b+1:b+3]))))
    if valid:
        review=generate((ROOT/'prompts/clip-boundary-review-v2.txt').read_text(),json.dumps({f'C{i}':c for i,c in enumerate(valid)}),[f'C{i}' for i in range(len(valid))])
        accepted={c['range'] for c in review}
        valid=[c for i,c in enumerate(valid) if f'C{i}' in accepted]
    return {'clips':valid}
class Handler(BaseHTTPRequestHandler):
    def send(self,code,data,kind='application/json'):
        if not isinstance(data,bytes): data=json.dumps(data).encode()
        self.send_response(code);self.send_header('Content-Type',kind);self.send_header('Content-Length',str(len(data)));self.send_header('Cache-Control','no-store');self.end_headers();self.wfile.write(data)
    def allowed(self):
        port=self.server.server_port
        hosts={f'127.0.0.1:{port}',f'localhost:{port}'}
        return self.headers.get('Host') in hosts and self.headers.get('Origin') in {None,*('http://'+h for h in hosts)}
    def do_GET(self):
        if not self.allowed(): return self.send(403,{})
        request_path=self.path.split('?')[0]
        if request_path=='/api/health':
            try: local_config.api_key(); configured=True
            except RuntimeError: configured=False
            return self.send(200,{'service':'moment','ready':configured,'provider':'openai','model':local_config.model()})
        if request_path=='/api/episodes':
            try:
                query=parse_qs(self.path.partition('?')[2]);job=pipeline.find_existing(query.get('url',[''])[0],query.get('focus',[''])[0])
                return self.send(200,{'job':job})
            except ValueError as e:return self.send(400,{'error':str(e)})
        match=re.fullmatch(r'/api/jobs/([a-f0-9]{32})',request_path)
        if match:
            job=pipeline.get(match[1]);return self.send(200 if job else 404,job or {})
        media=re.fullmatch(r'/media/([a-f0-9]{32})/(clip-[1-3]\.mp4|poster\.jpg)',request_path)
        if media:
            path=pipeline.DATA/media[1]/media[2]
            if not path.is_file():return self.send(404,{})
            if path.suffix=='.jpg':return self.send(200,path.read_bytes(),'image/jpeg')
            return self.media(path)
        build=ROOT/'frontend'/'dist'
        if request_path in ('/','/index.html') and (build/'index.html').is_file():
            path=build/'index.html'
        elif request_path in ('/art/pixel-wave.mp4','/art/pixel-wave.png') or re.fullmatch(r'/assets/[A-Za-z0-9_.-]+',request_path):
            path=build/request_path.lstrip('/')
        else:
            relative=FILES.get(request_path)
            if not relative: return self.send(404,{})
            path=ROOT/relative
        if not path.is_file(): return self.send(404,{})
        self.send(200,path.read_bytes(),mimetypes.guess_type(str(path))[0] or 'application/octet-stream')
    def media(self,path):
        size=path.stat().st_size;start=0;end=size-1;status=200
        value=self.headers.get('Range')
        if value:
            match=re.fullmatch(r'bytes=(\d*)-(\d*)',value)
            if not match or not any(match.groups()):return self.send(416,{'error':'Invalid byte range.'})
            if not match[1]:start=max(0,size-int(match[2]))
            else:start=int(match[1]);end=min(end,int(match[2])) if match[2] else end
            if start>=size or end<start:
                self.send_response(416);self.send_header('Content-Range',f'bytes */{size}');self.end_headers();return
            status=206
        self.send_response(status);self.send_header('Content-Type','video/mp4');self.send_header('Accept-Ranges','bytes');self.send_header('Content-Length',str(end-start+1))
        if status==206:self.send_header('Content-Range',f'bytes {start}-{end}/{size}')
        if 'download=1' in self.path:self.send_header('Content-Disposition',f'attachment; filename="moment-{path.name}"')
        self.end_headers()
        try:
            with path.open('rb') as f:
                f.seek(start);remaining=end-start+1
                while remaining:
                    chunk=f.read(min(1024*1024,remaining))
                    if not chunk:break
                    self.wfile.write(chunk);remaining-=len(chunk)
        except (BrokenPipeError,ConnectionResetError):pass
    def do_DELETE(self):
        if not self.allowed():return self.send(403,{})
        match=re.fullmatch(r'/api/jobs/([a-f0-9]{32})',self.path)
        if not match:return self.send(404,{})
        job=pipeline.cancel(match[1]);self.send(200 if job else 404,job or {})
    def do_POST(self):
        if not self.allowed(): return self.send(403,{})
        try:
            local_config.api_key()
            size=int(self.headers.get('Content-Length',0))
            if self.path=='/api/jobs/upload':
                name=Path(unquote(self.headers.get('X-Filename','video.mp4'))).name
                ext=Path(name).suffix.lower()
                if ext not in ('.mp4','.mov','.webm'):return self.send(400,{'error':'Choose an MP4, MOV or WebM video.'})
                if not 0<size<=pipeline.MAX_UPLOAD:return self.send(413,{'error':'Choose a video under 2 GB.'})
                job=pipeline.create('video',name,focus=pipeline.validate_focus(unquote(self.headers.get('X-Moment-Focus',''))));path=pipeline.DATA/job['id']/('source'+ext)
                self.connection.settimeout(180)
                pipeline.update(job,status='uploading',stage='upload',message='Receiving your video…')
                try:
                    with path.open('wb') as f:
                        remaining=size
                        while remaining:
                            chunk=self.rfile.read(min(1024*1024,remaining))
                            if not chunk:raise ValueError('The video upload was interrupted.')
                            f.write(chunk);remaining-=len(chunk)
                    pipeline.start(job,select,path);return self.send(202,dict(job))
                except Exception:
                    path.unlink(missing_ok=True);pipeline.update(job,status='error',error='The upload was interrupted. Please try again.');raise
            if self.headers.get_content_type()!='application/json': return self.send(415,{})
            if not 0<size<=200000:return self.send(413,{'error':'The request is too large.'})
            data=json.loads(self.rfile.read(size))
            if self.path=='/api/jobs/youtube':
                if not isinstance(data,dict) or not isinstance(data.get('url'),str):raise ValueError('Paste a YouTube link.')
                vid,url=pipeline.youtube_url(data['url'])
                focus=pipeline.validate_focus(data.get('focus',''))
                with pipeline.STATE_LOCK:
                    existing=pipeline.find_existing(url,focus)
                    if existing and not data.get('force'):return self.send(200,dict(existing,reused=True))
                    title=existing['title'] if existing else 'Opening episode…'
                    for metadata in (ROOT/'.data/youtube-cache'/f'{vid}-hq.json',ROOT/'.data/youtube-cache'/f'{vid}.json'):
                        if metadata.is_file():
                            try:title=json.loads(metadata.read_text()).get('title') or title;break
                            except (ValueError,OSError):pass
                    job=pipeline.create('youtube',title,url,focus=focus)
                    pipeline.start(job,select)
                return self.send(202,dict(job))
            if self.path!='/api/select':return self.send(404,{})
            if not pipeline.MODEL_LOCK.acquire(False):return self.send(429,{'error':'The model is processing another episode. Try again shortly.'})
            try:self.send(200,select(data.get('rows'),data.get('focus','')) if isinstance(data,dict) else select(data))
            finally:pipeline.MODEL_LOCK.release()
        except ValueError as e:self.send(400,{'error':str(e)})
        except (OSError,RuntimeError,subprocess.TimeoutExpired,KeyError) as e:self.send(503,{'error':str(e)[:500]})
if __name__=='__main__':
    port=local_config.port()
    print(f'Moment is ready at http://127.0.0.1:{port}',flush=True)
    ThreadingHTTPServer(('127.0.0.1',port),Handler).serve_forever()
