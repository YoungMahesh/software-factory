# @software-factory/styling

The `styling` Factory Feature of Software Factory: the Warm Canvas design tokens as a Tailwind CSS v4 theme and as TypeScript. The package is prebuilt: compiled JavaScript, type declarations and one CSS file.

```css
/* app/globals.css */
@import "tailwindcss";
@import "@repo/styling/theme.css"; /* alias for @software-factory/styling */
```

```ts
import { colors, warmCanvasPreset } from "@repo/styling"; // also /colors, /typography, /spacing, /radii, /preset
```

`theme.css` is a single `@theme` block with the colors and radii. It has no `@import "tailwindcss"`, so the project imports Tailwind itself. Typography and spacing exist only as TypeScript tokens, because a `--font-sans` in the theme would change the base font of every page, and adopting styling must not change how a page looks.

The web base ships the same tokens inline in `app/globals.css`, so it builds without this package. A project that adopts `styling` replaces that `@theme` block with the import above. See [`app-template/README.md`](../../README.md) and ADR 0135.
