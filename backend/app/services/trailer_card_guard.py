"""Cached OCR preflight for trailer promo cards, including shot boundaries."""
import hashlib
import json
import re
import subprocess
import tempfile
import threading
from pathlib import Path

import numpy as np
from PIL import Image, ImageStat
from app.config import settings

VERSION = 2
FPS = 2
PROMO = re.compile(r'THISSUMMER|SUMMER|THISFALL|THISWINTER|THISSPRING|THISYEAR|COMINGSOON|COMINGTO|ONLYIN|INTHEAT[ER]+S|INCINEMAS|EXCLUSIVELY|TICKETSNOW|TICKETSONSALE|MARVELSTUDIOS|FROMDIRECTOR|FROMTHE[\w]*DIRECTOR|SAMRAIMI|DOCTORSTRANGE|MULTIVERSEOFMADNESS|OFFICIALTRAILER|RATEDPG|RATEDR|MAY6')
_engine = None
_lock = threading.RLock()

def promo_text(rows, width, height):
    """Reject promo phrases and large standalone source lettering, not small scene signs."""
    rows = [row for row in (rows or []) if float(row[2]) >= .48]
    combined = re.sub(r'[^A-Z0-9]', '', ' '.join(str(row[1]) for row in rows).upper())
    if PROMO.search(combined):
        return True
    for points, text, confidence in rows:
        xs, ys = zip(*points)
        area = (max(xs)-min(xs))*(max(ys)-min(ys))/(width*height)
        letters = re.sub(r'[^A-Za-z]', '', text)
        if len(letters) >= 4 and text.upper() == text and area >= .035 and max(ys)-min(ys) >= height*.08:
            return True
    return False

def merge_ranges(ranges):
    merged=[]
    for start,end in sorted(ranges):
        if merged and start <= merged[-1][1]:merged[-1][1]=max(end,merged[-1][1])
        else:merged.append([max(0,start),end])
    return merged

def clean_windows(blocked, duration, minimum=1):
    result=[];cursor=0
    for start,end in merge_ranges(blocked):
        if start-cursor>=minimum:result.append([cursor,min(start,duration)])
        cursor=max(cursor,end)
    if duration-cursor>=minimum:result.append([cursor,duration])
    return result

class TrailerCardGuard:
    def inspect(self,path,progress=None):
        global _engine
        path=Path(path).resolve();stat=path.stat()
        key=hashlib.sha256(f'{path}|{stat.st_size}|{stat.st_mtime_ns}|{VERSION}|{FPS}'.encode()).hexdigest()[:24]
        folder=settings.storage_path/'scene_checks/promo_cards';folder.mkdir(parents=True,exist_ok=True)
        cached=folder/f'{key}.json'
        with _lock:
            if cached.is_file():return json.loads(cached.read_text('utf-8'))
            if _engine is None:
                from rapidocr_onnxruntime import RapidOCR
                _engine=RapidOCR(intra_op_num_threads=2,inter_op_num_threads=1,
                                 det_limit_side_len=640,det_limit_type='max',use_cls=False)
            duration=float(subprocess.check_output([settings.ffprobe_binary,'-v','error','-show_entries','format=duration','-of','default=nw=1:nk=1',str(path)]))
            blocked=[];findings=[]
            with tempfile.TemporaryDirectory(prefix='trailer_cards_') as temp:
                subprocess.run([settings.ffmpeg_binary,'-y','-v','error','-i',str(path),'-vf',f'fps={FPS},scale=960:-2','-q:v','3',str(Path(temp)/'%06d.jpg')],check=True,capture_output=True,timeout=180)
                frames=sorted(Path(temp).glob('*.jpg'))
                if not frames:raise ValueError('Trailer text preflight produced no frames; render stopped.')
                for i,frame in enumerate(frames):
                    timestamp=i/FPS
                    with Image.open(frame) as im:
                        width,height=im.size;stats=ImageStat.Stat(im.convert('L'))
                        dark=stats.mean[0]<10 and stats.stddev[0]<9
                    rows=[] if dark else (_engine(str(frame))[0] or [])
                    if dark or promo_text(rows,width,height):
                        blocked.append([max(0,timestamp-.75),min(duration,timestamp+1/FPS+.75)])
                        findings.append({'at':timestamp,'kind':'black' if dark else 'promo_text','text':[row[1] for row in rows]})
                    if progress and i%30==0:progress(i+1,len(frames))
            data={'version':VERSION,'source':str(path),'duration':duration,'sampling_fps':FPS,'blocked':merge_ranges(blocked),'findings':findings}
            cached.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
            return data

    def assert_clean_clip(self,path,start,duration):
        try:
            data=self.inspect(path)
        except Exception as exc:
            raise ValueError('Trailer promo/title check is unavailable; unchecked footage cannot be rendered.') from exc
        if any(start < end and start+duration > begin for begin,end in data['blocked']):
            raise ValueError('Selected footage overlaps a trailer promo/title card or black transition. Re-select a clean scene; rendering stopped.')
        return True

    def is_clean_clip(self,path,start,duration):
        data=self.inspect(path)
        return not any(start < end and start+duration > begin for begin,end in data['blocked'])

    def nearest_clean_start(self,path,preferred,duration):
        data=self.inspect(path)
        candidates=[]
        for a,b in clean_windows(data['blocked'],data['duration'],duration+.1):
            start=max(a+.025,min(preferred,b-duration-.025))
            candidates.append((abs(start-preferred),start))
        if not candidates:raise ValueError('No verified promo-free footage window can fit this shot.')
        return min(candidates)[1]

trailer_card_guard=TrailerCardGuard()
