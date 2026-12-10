# OpenRouter Visual Editions

Fan Theories now has a separate **Visual Editions** process. Select a finished fan theory's source project, choose zero to two concept artworks, and create an edition. The original video stays available; the new project gets its own copied narration, trailers, thumbnail and custom music. Visual editions finish locally for review and are not automatically uploaded.

Keys: `OPENROUTER_API_KEYS=key1,key2,key3`, singular or numbered `OPENROUTER_API_KEY_2` entries. The existing `OpenRouter=key` alias is accepted. Keys reload before calls and fail over through the shared key coordinator. Default models are `nvidia/nemotron-3.5-super-vl:free` for visual planning and `recraft/recraft-v4.1-flash-v2:free` for artwork. Optional `.env` overrides: `OPENROUTER_VISION_MODEL`, `OPENROUTER_IMAGE_MODEL`. No automatic paid-model fallback is used.

The worker extracts 24 timestamped frames from each real trailer and sends a contact sheet to the vision model. It asks for observed characters/events/clues relevant to the narration, validates returned frame IDs, rejects poor frames and overlapping candidates, then plans a narration-aligned sequence using multiple trailers. This is sampled-frame analysis, not a claim that the model watched every frame or inferred exact unseen motion. Cut timestamps are computed locally from actual observed frames and bounded by the source duration.

The storyboard selects only real event IDs and the requested number of explanatory artwork beats. Art prompts illustrate speculative concepts without pretending to be film evidence. PNGs are generated through OpenRouter's Images API, validated, cached, turned into gently moving portrait clips, and labeled `AI CONCEPT / FAN THEORY` in the final video. Trailer beats are labeled illustrative footage. Hindi captions use estimated timing from the measured narration duration. Saved music and ducking carry into the new edition.

Checkpointed event catalogs, storyboards and artwork avoid repeating successful API calls on retry. Server restarts mark interrupted editions retryable. Repeated Create requests reuse the same edition for the same source/script/music/model selection; edits to those inputs create a new edition. Current limit: up to 170 seconds of narration, zero to two artwork inserts, one render worker per backend process. Free endpoints can return quota/capacity errors; these appear in activity and can be retried.

Review the local result before publishing. Generated illustrations are disclosed in the output description. Existing YouTube authentication, private upload and Studio checks still apply.

The `zoom_motion_v2` render profile enlarges trailer foregrounds with per-scene width 1600 and zoom 2.0. Artwork clips use a single image input to generate a complete sequence with an 18% progressive camera zoom and alternating diagonal pans; this is local animation of the generated artwork, not AI image-to-video synthesis. The UI action **Apply zoom + artwork motion** rerenders an existing edition using cached events, storyboard and images. Earlier exports remain available and the updated video is written to a versioned filename.

References: [OpenRouter vision/video inputs](https://openrouter.ai/docs/guides/overview/multimodal/videos), [Images API](https://openrouter.ai/docs/guides/overview/multimodal/image-generation).
