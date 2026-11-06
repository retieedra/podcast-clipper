import test from 'node:test';
import assert from 'node:assert/strict';
import {youtubeSource,parseSrt} from './source.js';
test('YouTube sources accept watch, short and shorts links and strip tracking',()=>{for(const value of ['https://www.youtube.com/watch?v=PyR2VLP3xnA&t=10','https://youtu.be/PyR2VLP3xnA?si=abc','https://youtube.com/shorts/PyR2VLP3xnA'])assert.equal(youtubeSource(value).url,'https://www.youtube.com/watch?v=PyR2VLP3xnA');});
test('YouTube sources reject lookalike domains and non-video URLs',()=>{for(const value of ['https://youtube.com.evil.test/watch?v=PyR2VLP3xnA','https://youtube.com/playlist?list=PL123','javascript:alert(1)','https://youtube.com/watch?v=short'])assert.throws(()=>youtubeSource(value));});
test('SRT preserves milliseconds and multiline speech',()=>assert.deepEqual(parseSrt('1\r\n00:00:08,250 --> 00:00:15,500\r\nWhy did it\r\nchange?'),[{start:8.25,end:15.5,text:'Why did it change?'}]));
test('Malformed timing is not silently converted',()=>assert.throws(()=>parseSrt('1\ninvalid --> invalid\ntext')));
