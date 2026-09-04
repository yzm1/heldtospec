# HeldToSpec brand guide

This guide is the source of truth for HeldToSpec's public identity. It keeps
the project recognizable and prevents a feature list from replacing the
product position as documentation evolves.

## Brand idea

**A rule is useful when people can review it, pipelines can enforce it, and a
failure can prove what broke.**

HeldToSpec makes data expectations concrete. The brand should feel precise,
calm, and operational: less like a monitoring dashboard and more like a
well-defined contract at the point where a pipeline makes a decision.

## Message hierarchy

Use these layers in order. Do not make a reader infer the category from the
name or tagline alone.

### Tagline

> **Define what good data looks like. Hold every run to it.**

The tagline is the memorable promise. Use it on the repository, documentation
homepage, social preview, and launch material.

### Category

> **Open-source data quality gates for batch pipelines.**

The category line explains what the project is. Use it in package metadata,
search descriptions, and the sentence immediately following the tagline.

### One-sentence description

> HeldToSpec turns version-controlled YAML into explainable pass/fail decisions
> wherever batch pipelines run. Launch it as a command-line process from any
> job runner or embed it through the Python API.

### Positioning statement

For data engineers who own reliable batch pipelines, HeldToSpec is the
local-first validation engine that turns reviewable YAML into explainable
quality gates. Unlike isolated dataframe assertions or hosted data platforms,
it applies the same validation definition through a language-independent
command boundary or Python API and returns a structured decision that
automation can consume.

## The gap HeldToSpec fills

HeldToSpec sits between two useful but different approaches:

- **Scattered checks** are quick to write but leave each team owning
  configuration, execution, reporting, history, and CI behavior.
- **Hosted data platforms** add shared operational infrastructure, but may be
  more service, cost, and data-plane commitment than a local batch gate needs.

HeldToSpec provides the missing enforcement layer: more operational structure
than a collection of assertions, without requiring a hosted control plane.

## Message pillars

1. **Review the rule.** Sources, checks, thresholds, and outputs live in
   version-controlled YAML.
2. **Run one definition.** The command-line executable and Python library share
   a planner, evaluator, result model, and exit semantics.
3. **Understand the decision.** Results identify measurements and violations
   rather than returning a bare boolean.
4. **Keep control.** Execution is local-first and no hosted HeldToSpec service
   is required.

Polars performance and Python extension points support these pillars. They are
proof and capability, not the primary promise.

## Audience

Write first for data engineers who own the reliability of batch pipelines.
Secondary audiences are analytics engineers, ML/data platform engineers, and
Python developers embedding validation into an application.

Assume the reader understands dataframes, YAML, CI, and orchestration. Explain
HeldToSpec-specific terms such as scope, validation configuration, and result
envelope.

## Voice

- **Precise:** qualify lazy, streaming, performance, and contract claims.
- **Direct:** lead with the decision or user outcome, then the mechanism.
- **Evidence-first:** link claims to executable examples, tests, benchmarks, or
  documented behavior.
- **Calm:** prefer confidence through specificity over superlatives or urgency.
- **Honest about boundaries:** say what HeldToSpec does not operate.

Prefer “reviewable,” “enforce,” “violation,” “structured result,” and “quality
gate.” Avoid “effortless,” “blazing fast,” “enterprise-grade,” “AI-powered,” or
“single pane of glass.” Do not call every configuration a data contract; the
validation configuration and contract formats are distinct.

## Naming

- Product and project: **HeldToSpec**
- Repository and Python distribution: `heldtospec`
- Python import and CLI: `heldtospec`
- Extensions: `heldtospec-stats`, `heldtospec-ml`, and `heldtospec-llm`

Do not write `Held to Spec` or `Heldtospec`, or abbreviate the project as HTS in
public copy. The full name is short enough to use.

## Visual identity

The mark is a proof check seated into two specification brackets. The brackets
represent a declared boundary; their inward sockets make the check feel held,
not merely placed in front. The check represents evidence that a run met that
boundary. A narrow field-colored gap keeps both ideas legible where the forms
meet.

This construction expresses the product sequence: declare the specification,
enforce the gate, and return a verified result. Always use the complete mark;
neither a bracket nor a standalone check is distinctive enough on its own.

| Asset | Use |
|-------|-----|
| [`heldtospec-mark.svg`](assets/brand/heldtospec-mark.svg) | Canonical mark on light or neutral fields at 32 px and above. |
| [`heldtospec-mark-dark.svg`](assets/brand/heldtospec-mark-dark.svg) | Raised, brighter mark for dark fields. |
| [`heldtospec-mark-small.svg`](assets/brand/heldtospec-mark-small.svg) | Optical master for 16–31 px placements. |
| [`heldtospec-mark-mono-dark.svg`](assets/brand/heldtospec-mark-mono-dark.svg) | One-color mark on light fields. |
| [`heldtospec-mark-mono-light.svg`](assets/brand/heldtospec-mark-mono-light.svg) | One-color mark on dark fields. |
| [`favicon.svg`](assets/brand/favicon.svg) | Browser favicon source. |
| [`heldtospec-lockup.svg`](assets/brand/heldtospec-lockup.svg) | Horizontal placement on light backgrounds. |
| [`heldtospec-lockup-reversed.svg`](assets/brand/heldtospec-lockup-reversed.svg) | Horizontal placement on dark backgrounds. |
| [`heldtospec-social-preview.png`](assets/brand/heldtospec-social-preview.png) | Upload-ready 1280×640 GitHub social preview. |
| [`heldtospec-social-preview.svg`](assets/brand/heldtospec-social-preview.svg) | Editable source artwork for social and launch cards. |
| [`heldtospec-asset-preview.png`](assets/brand/heldtospec-asset-preview.png) | Production review board across contexts and sizes. |

Raster fallbacks are supplied at 64, 128, 256, 512, and 1024 pixels. PNG
favicons are supplied at 16, 32, and 48 pixels. See the
[asset README](assets/brand/README.md) for the complete inventory and export
instructions.

Keep clear space around the mark equal to one quarter of its width. Use the
small master below 32 pixels and never render the identity below 16 pixels. Do
not recolor individual elements, stretch it, add a drop shadow, separate its
parts, or place it on a background that obscures the tile. Use a supplied
one-color master rather than converting the full-color mark ad hoc.

## Color

| Role | Name | Hex | Use |
|------|------|-----|-----|
| Foundation | Spec Ink | `#121826` | Primary dark surface, headings, and mark tile. |
| Raised foundation | Raised Ink | `#202A40` | Mark tile and panels on dark surfaces. |
| Structure | Rule Blue | `#7180FF` | Brackets, links, focus, and structural accents. |
| Dark structure | Bright Rule Blue | `#8794FF` | Brackets on dark surfaces. |
| Evidence | Proof Mint | `#35D0A0` | Verified states and the check inside the mark. |
| Dark evidence | Bright Proof Mint | `#42D9AA` | Verified states on dark surfaces. |
| Canvas | Paper | `#F7F9FC` | Light backgrounds. |
| Supporting text | Slate | `#526078` | Secondary text on Paper. |
| Caution | Signal Amber | `#E5A329` | Warnings and pre-release status only. |

Proof Mint is not body-text green on a light background. Pair it with Spec Ink
or use it as a non-text accent. Rule Blue should be darkened for small text on
white when the interface cannot provide sufficient contrast.

## Typography

Use the system sans-serif stack for prose and UI, and the system monospace stack
for code. The documentation deliberately makes no remote font request. Use
weight and spacing—not a proprietary typeface—to create hierarchy.

## Product boundaries in brand copy

- Local-first does not mean network-free; remote inputs and configured outputs
  make explicit network calls.
- Polars-powered does not mean every source, metric, or output stays lazy.
- Automation-ready does not mean HeldToSpec schedules jobs or runs incident
  response.
- Spec-driven does not mean every contract metadata field is executable.

These are part of the position, not fine print.
