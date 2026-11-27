# TODO / future backlog

## Next (needs the owner's live account)
- [ ] Connect the real @Akhuzai account. Confirm the comment-like endpoint shape and the metric names. Record the results in API_CAPABILITIES.md and TEST_RESULTS.md (as live tests).
- [ ] Confirm the paid-partnership label parameter and wire it to `PublishItem.partnership_sponsor_ids`.
- [ ] Confirm the Trial Reel indicator field on IG Media and map it to `Media.is_trial`.
- [ ] Run the Release workflow on GitHub (needs a remote repository). Optionally add signing secrets.

## Improvements
- [ ] Optional local Whisper (faster-whisper) for speech transcription in BTS clips.
- [ ] Local image embeddings (CLIP/ONNX) for semantic visual search and better published↔local matching.
- [ ] Hashtag-search-based competitor *discovery* (requires the Instagram Public Content Access feature).
- [ ] Bundled LGPL FFmpeg in the installers.
- [ ] Per-device read-only role (for an assistant or editor).
- [ ] UI to edit pricing overrides for non-Anthropic models.
- [ ] Code-signing step for Windows in release.yml.
- [ ] More languages for the UI copy (the Arabic dictionary currently covers navigation and key labels).
