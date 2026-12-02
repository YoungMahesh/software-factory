# Styling glue template — Feature Version 1.0.0

Checked against the `@software-factory/styling` package exports and README.

```css
/* app/globals.css */
@import "tailwindcss";
@import "@repo/styling/theme.css";
```

The package also exports `warmCanvasPreset` from `@repo/styling/preset` and tokens from the package root and `/colors`, `/typography`, `/spacing`, and `/radii`. Preserve existing page appearance while adopting tokens; the theme package does not set a global font.
