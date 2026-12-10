"""User-approved Vipul voice-note style, shared by script and voice generation."""
import json
from pathlib import Path

PROFILE = json.loads((Path(__file__).resolve().parents[2] / 'assets' / 'review_voice' / 'vipul_natural_v2.json').read_text(encoding='utf-8'))
REVIEW_PROFILE = PROFILE['profile']
REVIEW_PACE = PROFILE['pace']
NATURAL_SCRIPT_GUIDANCE = '''
APPROVED DELIVERY: a natural, enthusiastic friend recommending a movie in a voice note.
Use ordinary spoken Hindi, short and flowing sentences, natural comma pauses, and at most
one occasional exclamation. Convey excitement through specific movie highlights and why
the viewer would enjoy them. Address one viewer; use bhai at most once if natural.
Keep Hindi words in Devanagari, but genuine English words and film names in Latin script.
Do not use Romanized Hindi, literary wording, shouting, forced hyperbole, fake reactions,
trailer warnings (bhago / maut ki kroor sena / khooni jung), or claims of personal viewing.
Start with a relevant viewer preference or movie experience; mention the film early.
Finish with a friendly recommendation for the appropriate audience. Ground every fact
in the supplied movie data. The following approved sample demonstrates TONE ONLY;
never reuse its plot details for another movie:
''' + PROFILE['approved_script']
