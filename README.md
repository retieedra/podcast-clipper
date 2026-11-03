# Moment: podcast clip selection

Run `python3 server.py` from this directory and open http://127.0.0.1:4173. Requires macOS 26, an available Apple Intelligence on-device model, and Swift command line tools. No API key, hosted endpoint, or package installation is needed on this Mac.

**Test prompt on example** runs a real model call on an invented marketing interview. To use your own material, select an SRT or JSON transcript excerpt. JSON uses an array of objects with start and end in seconds and text (see examples/editor-test.json). Use ordered non-overlapping cues. For this first integration use short excerpts: at most 7,500 formatted characters and 250 duration-valid ranges. No silent truncation.

The selector uses prompts/clip-editor-v1.txt as system instructions. It chooses structured source range IDs and the server maps them back to exact transcript timestamps and words. Invalid, overlapping, and out-of-duration ranges are discarded. Empty results are valid. No analytics, remote fonts, or external model calls.

Video selection still previews the original demo. Transcription and MP4 export are not implemented. A transcript selection is an edit decision, not a rendered clip.

## Studio interface, November 16

The local interface uses an original inline pixel cassette mascot, a two-channel tape-console layout, decorative waveform meters, and a green transcript-selection display. No remote assets or fonts are loaded. The layout stacks on phones, includes visible keyboard focus, and respects reduced-motion preferences. Waveform bars are decorative, not measurements of uploaded audio.

The prior interface is preserved in `.history/pre-studio-redesign/`. Verified the example through the actual on-device selector, opened its clip details, and reset the session. Checked the phone and desktop layouts and JavaScript syntax. Video processing remains a simulation.
