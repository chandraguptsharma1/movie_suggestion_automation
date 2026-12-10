"""Reject repeated image assets and reused footage intervals before rendering."""
import hashlib
from pathlib import Path

def validate_unique_visuals(shots):
    images=set(); intervals={}
    for shot in shots:
        if shot['kind']!='video':
            digest=hashlib.sha256(Path(shot['asset']).read_bytes()).hexdigest()
            if digest in images:raise ValueError('Repeated image asset in visual timeline; supply a different illustration/panel.')
            images.add(digest)
        else:
            source=str(Path(shot['source_path']).resolve()).casefold()
            start=shot['source_start'];end=start+shot['source_duration']
            if any(start < b-.001 and end > a+.001 for a,b in intervals.get(source,[])):
                raise ValueError('Repeated/overlapping source footage in visual timeline.')
            intervals.setdefault(source,[]).append((start,end))
    return True
