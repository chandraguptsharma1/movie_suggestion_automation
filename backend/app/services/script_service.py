import json
import logging
import re
from typing import Any, Dict, List, Optional
from app.config import settings
from app.services.review_delivery import NATURAL_SCRIPT_GUIDANCE
from app.services.gemini_key_service import generate_content, gemini_keys, can_switch_key
from app.services.openrouter_service import openrouter_service

logger = logging.getLogger(__name__)

try:
    from google import genai
except ImportError:
    genai = None


class ScriptService:
    def __init__(self):
        self.model = settings.gemini_model
        models = [
            self.model,
            "gemini-3.5-flash-lite",
            "gemini-3.1-flash-lite",
            "gemini-3.5-flash",
            "gemini-3.1-flash-lite-preview",
            "gemini-2.5-flash",
        ]
        seen = set()
        self.candidate_models = [m for m in models if m and not (m in seen or seen.add(m))]

    def _call_gemini(self, prompt: str) -> str:
        if openrouter_service.keys.configured():
            try:
                text = openrouter_service.text(prompt, json_mode=True)
                if text:
                    return text
            except Exception as exc:
                logger.warning("OpenRouter script generation failed (%s); falling back to Gemini.", type(exc).__name__)

        if not gemini_keys.configured() or genai is None:
            raise ValueError("OPENROUTER_API_KEYS or GEMINI_API_KEY is required to generate script.")

        last_err = None
        for m in self.candidate_models:
            try:
                response = generate_content(genai,
                    model=m,
                    contents=prompt,
                )
                if response and response.text:
                    return response.text
            except Exception as e:
                if can_switch_key(e):
                    raise
                logger.warning("Gemini model %s failed (%s)", m, type(e).__name__)
                last_err = e
        raise RuntimeError('All Gemini script models failed. Check model access and backend configuration.') from last_err

    def generate_shorts_script(
        self,
        project_title: str,
        movies: List[Dict[str, Any]],
        audience_reviews: Optional[Dict[str, Any]] = None,
        creator_notes: str = "",
    ) -> Dict[str, Any]:
        if not movies:
            raise ValueError("Select at least one movie before generating a script.")
        count = len(movies)
        movie_descriptions = []
        insights = []

        for i, m in enumerate(movies, start=1):
            title = m.get("title") or f"Movie {i}"
            year = m.get("year") or ""
            overview = str(m.get("overview") or "")[:1000]
            genres = ", ".join(str(genre) for genre in (m.get("genres") or []))
            movie_descriptions.append(f"Movie #{i}: '{title}' ({year})\n   Genres: {genres}\n   Story Premise: {overview}")

            t_id = str(m.get("tmdb_id") or title)
            revs = (audience_reviews or {}).get(t_id) or []
            if revs:
                snippets = [re.sub(r"[\"']", "", r.get("snippet", ""))[:120] for r in revs[:2]]
                insights.append(f"- '{title}': Praise: {' | '.join(snippets)}")
            else:
                insights.append(f"- '{title}': Use only the supplied premise and genre. Do not invent praise, twists or suspense.")

        movie_count_str = f"the movie '{movies[0].get('title')}'" if count == 1 else f"{count} movies"
        spotlight_timing_str = (
            "- Movie Spotlight: 1 movie, a spoiler-free premise and a specific reason to watch, matching the actual genre."
            if count == 1
            else f"- Movie Spotlights: {count} movies, perfectly proportioned for total 50-60s."
        )

        prompt = f"""You are the expert viral YouTube Shorts movie reviewer and scriptwriter for Reely Bee.
Your job is to write a high-retention 50 to 60 SECOND YouTube Shorts script in Devanagari Hindi (देवनागरी हिंदी लिपि) for {movie_count_str}.

APPROVED SCRIPT AND VOICE STYLE:
{NATURAL_SCRIPT_GUIDANCE}

Target Project: "{project_title}"
Total Movies: {count}
{f"Creator Notes: {creator_notes}" if creator_notes else ""}

### Movie Lineup:
{chr(10).join(movie_descriptions)}

### Internal Insights (What is Best in Each Movie - FOR YOUR CONTEXT ONLY):
{chr(10).join(insights)}

### STRICT STYLE & CONTENT RULES:
1. LANGUAGE & SCRIPT (NATURAL HINDI WITH ENGLISH NAMES):
   - Spoken text (full_script, hook, movie spotlights, outro) MUST use conversational Devanagari Hindi, with genuine English words and names in Latin script.
   - Match the approved conversational voice-note sample above; enthusiasm comes from specific reasons to watch, not trailer narration.
   - Use natural complete sentences and transitions; no formulaic suspense phrases or forced bhai in every section.

2. STRUCTURE FOR EVERY MOVIE (STORY + DEKHNE KI WAJAH):
   Har movie ke spotlight me do cheezein clearly honi chahiye:
   a) MOVIE KI STORY: Film ka core concept, plot premise, danger ya mystery fast and gripping style me explain karein (NO spoilers).
   b) MOVIE DEKHNE KI WAJAH: Film ki do specific khaasiyatein aur unka viewer payoff batayein: unique concept, inventive action, comedy, emotional family bond, visual world, mystery, ya character journey, whichever is supported. Clearly explain who will enjoy it and why they should watch it. Film ke actual genre aur supplied premise se wajah dein. Comedy, animation aur romance ko zabardasti thriller na banayein. Facts, ratings aur plot twists invent na karein.

3. ABSOLUTELY NO OTT / PLATFORM MENTIONS:
   - Kisi bhi OTT platform (Netflix, Prime Video, Hotstar, JioCinema, OTT) ka naam BILKUL NA LEIN.

4. ABSOLUTELY NO "LOG KYA KEH RAHE HAIN" / AUDIENCE QUOTES:
   - Script me ye BILKUL NAHI BOLNA hai ki "Log keh rahe hain...", "Public reaction hai...". Script me personal confident voice me baat karein.

5. STRICT TIMING (50 to 60 SECONDS / ~110-135 HINDI WORDS TOTAL):
   - Opening Hook (3-5 seconds / 6-10 words in Hindi).
   {spotlight_timing_str}
   - Outro (3-5 seconds / 6-10 words in Hindi call to action).

6. SPEECH DELIVERY:
   - Use short complete sentences, normally 6-14 words, with natural Hindi word order.
   - Use commas for quick breath pauses, a question to spark curiosity, and an occasional exclamation for an exciting payoff. Keep momentum between sentences. Avoid drawn-out ellipses and sleepy introductions.
   - Spell numbers and years as spoken Hindi words. Keep genuine English movie names and terms in Latin script for natural Vipul pronunciation.
   - No emotion tags, stage directions, headings, bullets, timestamps, emojis or Markdown inside spoken text.
   - Never repeat the hook or recommendation. full_script must contain hook, each script_lines, and outro exactly once, in order.
   - Make the hook, film highlights and final recommendation sound excited and inviting. Match the emotion to the genre, with playful energy for comedy and animated films and rising anticipation for thrillers. Keep claims grounded in the supplied plot.

### Output JSON Format:
Respond STRICTLY with valid JSON (inside ```json ... ```):
{{
  "hook": "Opening 3-5s viral hook in Devanagari Hindi",
  "movie_spotlights": [
    {{
      "slot": 1,
      "title": "Movie Title",
      "duration_sec": 18,
      "story_premise": "Short story premise in Devanagari Hindi",
      "why_to_watch": "Reason to watch in Devanagari Hindi",
      "script_lines": "Combined spoken lines in Devanagari Hindi"
    }}
  ],
  "outro": "Closing 3-5s call to action in Devanagari Hindi",
  "full_script": "Full combined spoken script in Devanagari Hindi (Hook + Movie Spotlights + Outro) formatted for Sarvam AI voiceover",
  "hinglish_script": "Optional Romanized Hinglish script for creator reference",
  "youtube_title": "Exact searchable movie names or accurate list topic first, Hindi Review, then one truthful hook; under 70 chars; no hashtag stuffing",
  "youtube_description": "Unique natural Hindi summary opening with movie names; accurate highlights/reasons to watch from supplied facts; at most 3 relevant hashtags; no keyword lists, repetition, invented availability or placeholder links",
  "tags": [],
  "hashtags": ["#Shorts", "#MovieReview", "#BestMovies"],
  "thumbnail_text": "3-5 word bold English hook for thumbnail (STRICTLY IN ENGLISH, e.g. 'SUPER ADDICTIVE MASTERPIECES')",
  "bgm_style": "Fast Dark Synthwave / Suspense Pulse"
}}
"""
        for attempt in range(3):
            response_text = self._call_gemini(prompt).strip()
            cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", response_text, flags=re.IGNORECASE).strip()
            try:
                data = json.loads(cleaned)
                return self._validate_spoken_script(data, count)
            except (ValueError, TypeError, AttributeError) as exc:
                if attempt == 2:
                    raise ValueError(f"Script could not be prepared for narration: {exc}") from exc
                prompt += f"\nPrevious output failed validation: {exc}. Return corrected complete JSON."

    def _validate_spoken_script(self, data: Dict[str, Any], movie_count: int) -> Dict[str, Any]:
        if not isinstance(data, dict):
            raise ValueError("Expected a script JSON object.")
        spotlights = data.get("movie_spotlights")
        if not isinstance(spotlights, list) or len(spotlights) != movie_count:
            raise ValueError("Include one spoken spotlight for each selected movie.")
        sections = [data.get("hook")]
        sections.extend(spotlight.get("script_lines") for spotlight in spotlights)
        sections.append(data.get("outro"))
        for section in sections:
            if not isinstance(section, str) or not section.strip():
                raise ValueError("Hook, spotlight lines and outro must contain spoken text.")
            if re.search(r"[0-9\[\]*#`]|https?://", section):
                raise ValueError("Use spoken Devanagari words, with English names allowed, without digits or director tags.")
            if not re.search(r"[\u0900-\u097f]", section):
                raise ValueError("Narration must contain Hindi speech.")
        if len(set(section.strip() for section in sections)) != len(sections):
            raise ValueError("Do not repeat a spoken section.")
        # Build the voice track from the same sections shown in the script editor.
        data["full_script"] = "\n".join(section.strip() for section in sections)
        word_count = len(data["full_script"].split())
        if not 100 <= word_count <= 140:
            raise ValueError(f"Narration has {word_count} words. Keep it between 100 and 140 words.")
        return data


script_service = ScriptService()
