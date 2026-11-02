# Moment: podcast clipping UI prototype

Proposed interface for the CP191 Finding the Right Moment project. A standalone, responsive HTML/CSS/JavaScript prototype with no build step.

## Open

Open `index.html` in a browser, or run from this folder:

```sh
python3 -m http.server 4173
```

Then visit http://localhost:4173.

## Included

- File picker and drag-and-drop video selection, type validation, local video preview, and removal.
- Cancelable simulated processing: timestamped transcript, moment selection, automatic cutting.
- Three explicitly illustrative result cards with accessible clip-detail dialogs.
- Responsive layouts, keyboard interaction, and reduced-motion support.

Files remain local. Nothing is uploaded, transcribed, analyzed, or exported. Sample text and timings are invented for interface demonstration and do not describe an actual podcast. Downloads are intentionally not active because no clips have been generated. Fonts load from Google Fonts with local fallbacks.

## Connect the real workflow later

Replace `runDemo()` and the `samples` array in `app.js` with an API job: video upload → external timestamped transcript → LLM moment selection → automatic video export. Return clip titles, source ranges, explanations, and video/download URLs. Keep service credentials on the backend. The UI has no manual boundary-adjustment step.
