import unittest
import json
import tempfile
from pathlib import Path
import video_pipeline as pipeline
from unittest.mock import patch
from types import SimpleNamespace
import server
from video_pipeline import youtube_url, normalize, group_cues, windows

class PipelineTests(unittest.TestCase):
 def test_dev_origin_is_allowed_without_trusting_external_hosts(self):
  handler=object.__new__(server.Handler)
  handler.server=SimpleNamespace(server_port=4173)
  for origin in ['http://127.0.0.1:4173','http://localhost:4173','http://127.0.0.1:4174','http://localhost:4174',None]:
   handler.headers={'Host':'127.0.0.1:4173','Origin':origin}
   self.assertTrue(handler.allowed())
  for host,origin in [('evil.test:4173',None),('127.0.0.1:4173','https://evil.test'),('192.168.1.20:4173',None)]:
   handler.headers={'Host':host,'Origin':origin}
   self.assertFalse(handler.allowed())
 def test_url_validation(self):
  self.assertEqual(youtube_url('https://youtu.be/T8o96yHj0WU?t=12')[0],'T8o96yHj0WU')
  for url in ['https://youtube.com.evil.test/watch?v=T8o96yHj0WU','file:///etc/passwd','https://user:pass@youtube.com/watch?v=T8o96yHj0WU','https://www.youtube.com/playlist?list=x']:
   with self.assertRaises(ValueError):youtube_url(url)
 def test_overlapping_captions_preserve_words(self):
  rows=normalize([{'start':0,'end':5,'text':'First &amp; second'},{'start':3,'end':8,'text':'Next line'}])
  self.assertEqual(rows[0]['end'],3)
  self.assertEqual(rows[0]['text'],'First & second')
  self.assertEqual(rows[-1]['end'],8)
 def test_long_transcript_fully_covered(self):
  rows=[{'start':i*3,'end':i*3+3,'text':f'word{i}.'}for i in range(1255)]
  grouped=group_cues(rows)
  self.assertEqual(' '.join(r['text']for r in grouped),' '.join(r['text']for r in rows))
  batches=windows(grouped)
  covered={r['start']for b in batches for r in b}
  self.assertEqual(covered,{r['start']for r in grouped})
  self.assertTrue(all(len(b)<=24 for b in batches))
 def test_preferences_reach_model_without_changing_ranges(self):
  rows=[{'start':0,'end':40,'text':'A complete conversation about practical advice.'}]
  answer=[{'range':'S0-S0','title':'Advice','payoff':'Practical'}]
  review=[{'range':'C0','title':'Advice','payoff':'Practical'}]
  with patch('server.local_config.api_key',return_value='test'),patch('clip_selection.generate',side_effect=[answer,review]) as run:
   result=server.select(rows,focus='Practical advice about marketing')
   model_input=run.call_args_list[0].args
   self.assertIn('Practical advice about marketing',model_input[1])
   self.assertEqual(model_input[2],['S0-S0'])
   self.assertEqual(result['clips'][0]['quote'],rows[0]['text'])
  with patch('server.local_config.api_key',return_value='test'),self.assertRaises(ValueError):server.select(rows,focus='x'*501)
 def test_reuse_requires_matching_preferences_and_available_media(self):
  with tempfile.TemporaryDirectory() as root,patch.object(pipeline,'DATA',Path(root)),patch.object(pipeline,'JOBS',{}):
   job=pipeline.create('youtube','Episode','https://www.youtube.com/watch?v=T8o96yHj0WU',focus='Advice')
   clip=Path(root)/job['id']/'clip-1.mp4';clip.write_bytes(b'video')
   pipeline.update(job,status='complete',clips=[{'video':f"/media/{job['id']}/clip-1.mp4"}])
   self.assertEqual(pipeline.find_existing('https://youtu.be/T8o96yHj0WU','Advice')['id'],job['id'])
   self.assertIsNone(pipeline.find_existing(job['url'],'Funny moments'))
   clip.unlink();self.assertIsNone(pipeline.find_existing(job['url'],'Advice'))
 def test_empty_transcript_rejected(self):
  with self.assertRaises(RuntimeError):normalize([])

if __name__=='__main__':unittest.main()
