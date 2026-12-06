# HeldToSpec identity assets

This directory contains the production HeldToSpec identity. The SVG files are
the sources of truth; PNG files are export formats for systems that cannot use
SVG. Do not redraw the mark from a PNG.

## Choose the right asset

| Asset | Intended use |
|-------|--------------|
| `heldtospec-mark.svg` | Canonical mark on light or neutral backgrounds, at 32 px and above. |
| `heldtospec-mark-light.svg` | Explicit light-background alias for templates that require a named variant. |
| `heldtospec-mark-dark.svg` | Raised tile and brighter strokes for dark backgrounds. |
| `heldtospec-mark-small.svg` | Simplified mark from 16–31 px. |
| `heldtospec-mark-mono-dark.svg` | One-color mark for light backgrounds, engraving, and restricted printing. |
| `heldtospec-mark-mono-light.svg` | One-color mark for dark backgrounds. |
| `favicon.svg` | Browser favicon source; use the PNG favicon exports where SVG is unsupported. |
| `heldtospec-lockup.svg` | Horizontal name-and-category lockup for light backgrounds. |
| `heldtospec-lockup-reversed.svg` | Horizontal name-and-category lockup for dark backgrounds. |
| `heldtospec-social-preview.svg` | Editable 1280×640 social preview source. |
| `heldtospec-social-preview.png` | Upload-ready GitHub social preview. |
| `heldtospec-asset-preview.png` | Review board for background, monochrome, grayscale, and size checks. |

Raster mark exports are supplied at 64, 128, 256, 512, and 1024 pixels.
Favicon exports are supplied at 16, 32, and 48 pixels.

## Construction and meaning

The brackets are the declared specification. Their shallow inward sockets hold
the proof check, making the relationship structural rather than decorative:
the observed result is held to the declared boundary. A narrow field-colored
gap preserves the two shapes when they overlap.

The small mark increases stroke weight, removes the tile outline, and slightly
reduces the sockets. It is an optical variant, not a different logo.

## Color

| Role | Token | Value |
|------|-------|-------|
| Foundation | Spec Ink | `#121826` |
| Raised foundation | Raised Ink | `#202A40` |
| Structure | Rule Blue | `#7180FF` |
| Dark-surface structure | Bright Rule Blue | `#8794FF` |
| Evidence | Proof Mint | `#35D0A0` |
| Dark-surface evidence | Bright Proof Mint | `#42D9AA` |
| Canvas | Paper | `#F7F9FC` |

## Usage rules

- Keep clear space equal to 16 units in the 64-unit master view box—one
  quarter of the mark's width—on every side.
- Use the canonical mark at 32 px or larger. Use the small mark or favicon from
  16–31 px. Do not render the identity below 16 px.
- Preserve the aspect ratio and supplied colors. Never stretch, rotate, add a
  shadow, recolor individual parts, or separate the check from the brackets.
- Use a monochrome asset when only one ink is available; do not convert the
  full-color mark to grayscale ad hoc.
- Use the complete lockup where the viewer may not already know the project
  name. The mark alone is appropriate for avatars, navigation, and favicons.

## Exporting PNGs

The checked-in PNGs are rendered with librsvg. From the repository root:

```bash
rsvg-convert -w 512 -h 512 \
  docs/assets/brand/heldtospec-mark.svg \
  -o docs/assets/brand/heldtospec-mark-512.png
```

Change both dimensions together for other square exports. Render social art at
exactly 1280×640. Review any regenerated set against
`heldtospec-asset-preview.png` before publishing it.

`legacy/heldtospec-mark-v1.svg` is the first version of the mark, used until the
responsive logo family replaced it. It stays for design history; do not use it
in new material.
