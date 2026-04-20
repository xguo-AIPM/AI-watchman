# Sample Frame Assets

This directory keeps the expected folder structure for AI Watchman demo frames.

Real restaurant, store, or workplace monitoring images may contain people,
faces, uniforms, locations, timestamps, or operational details. For open-source
use, do not commit private monitoring frames. Put only public, synthetic, or
properly authorized images here.

Expected paths referenced by `data/mvp_scenes.json`:

- `assets/samples/kitchen_entrance/entrance.jpg`
- `assets/samples/kitchen_entrance/figure_entrance1.jpeg`
- `assets/samples/kitchen_entrance/figure_entrance2.jpeg`
- `assets/samples/prep_counter/counter1.jpg`
- `assets/samples/stove_fire/fire1.jpg`
- `assets/samples/stove_fire/fire2.jpeg`

The default `mock` annotator does not read image pixels, so the main product
loop can run without these files. The optional `qwen` annotator and the Feishu
evidence-image button require real files at the configured paths.
