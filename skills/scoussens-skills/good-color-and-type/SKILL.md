---
name: good-color-and-type
description: >-
  Design rules for color and typography in interfaces — one brand color plus
  neutrals, 60-30-10, a 50–900 scale, role-named tokens, states, dark mode,
  contrast, then type anatomy, spacing, a ratio type scale, weights, pairing
  and fine details, with one cheatsheet. Use when choosing or reviewing colors,
  a palette, brand or accent colors, dark mode, contrast or accessibility of
  text, design tokens, typography, fonts or font pairing, a type scale, font
  sizes, weights, line height, letter spacing, or line length, or when a UI
  looks flat, noisy, or hard to read. Not for writing the CSS itself; use
  good-css for that and modern-web-guidance for browser support.
---

# Good color and type

Design-level rules for choosing color and type in a UI. Apply them when you pick values, then check the result against the [cheatsheet](#cheatsheet). These rules decide *what* the values are. To write them as CSS, use `good-css` when it is installed: its `references/foundations.md` covers `oklch()`, `color-mix()`, one token set for light and dark, and a fluid type scale, and `references/text-and-media.md` covers tabular numbers and labels centered with `text-box`. For browser support, use `modern-web-guidance`.

- Read the project's design guidance, such as `DESIGN.md`, and its color and type tokens before choosing new values. Reuse existing color roles and text styles before adding a token. Add one only when the existing set cannot express its role.
- Keep token values in the project's existing token source, such as `design-tokens.css`. Design documentation explains roles and points to that source instead of copying values. Before finishing, check for ad hoc color and type overrides and run the project's existing token lint rules.

## Color

### Hierarchy

- Mute most colors. Keep bright, saturated color for the one thing that needs attention, such as the main button.
- Run the greyscale test. View the screen in black and white. If the hierarchy disappears, it depends on hue instead of contrast; fix it with lightness, size, or weight.

### Palette

- Use one brand color and many neutrals.
- Split the screen 60-30-10: 60% dominant neutral, 30% secondary, 10% accent.
- Build a 10-step scale (50, 100 … 900) from the brand color and pick steps from it. Never invent a one-off shade. A quick way in a design tool is to put a black frame under a frame of the main color, lower the top frame's opacity in 20% steps, and color-pick each result.
- Tint the greys toward the brand hue, warm or cool, so they belong to the palette.

### Interfaces

- Name semantic colors by their job, not their look: `text-secondary`, `surface-raised`, `error`, not `grey-500` or `red`.
- Keep raw color and type values in primitive tokens. Semantic tokens reference those primitives; component tokens reference semantic roles when a component needs its own token. For example, `button-primary-bg` references `action-primary`, which references `brand-600`. Use semantic tokens directly when no component-specific token is needed.
- Red means error and green means success. Never use them as decoration.
- Give clickable things one color, and use that color for nothing else.
- Design every interactive state: default, hover, pressed, focused, disabled. A state is usually one scale step lighter or darker than its default. Pick that step from the scale; never draw a state by changing `opacity`, such as `hover:opacity-90`, because that shows the background through and leaves the state off the palette.
- Dark mode is not an inversion. Use dark greys, not pure black. Show depth with lighter surfaces. Desaturate bright colors so they do not glow.

### Accessibility

- Never rely on color alone. Pair it with an icon, a message, or a label, and label chart data directly. Contrast for text is in [Contrast](#contrast).

### Fine details

- Hues differ in perceived lightness: yellow reads far lighter than blue at the same value. Trust your eyes over the numbers.
- Judge colors and type together on the real screen, not as lone swatches or type specimens. Check the text hierarchy against its actual backgrounds and neighboring content.
- Tint shadows with the color of the surface behind them instead of 25% black.

## Typography

### Anatomy

- A typeface is the design, such as Helvetica. A font is one style or weight of it.
- Serif reads traditional or editorial; sans reads clean and contemporary. Neither is better; pick for the product's tone.
- Align text to its baseline, not to the edge of its text box.
- A larger x-height reads better at small sizes, which suits UI text.
- Use cap height to line text up with icons.
- Keep line spacing loose enough that ascenders and descenders never collide.

### Spacing

- **Tracking (letter spacing).** Leave body text at the default. Add a little only to short ALL CAPS labels.
- **Kerning.** Check pairs such as AV, To and Ty by eye on logos and large headlines.
- **Leading (line height).** Body 1.4–1.6× the font size. Large headlines 1.1–1.2×.
- **Line length.** 45–75 characters. Give text columns a max width on wide screens.
- **Alignment.** Left-align by default, ragged right. Center only short headlines. Avoid justified text on the web.

### Size and hierarchy

- Body text is at least 16px on the web. This covers anything people read in sentences: paragraphs, descriptions, help text, and forms.
- Dense app screens, such as data tables, staff consoles, and dashboards, may set rows, cells, and labels one step below body on the scale, about 13–14px, to fit more on screen. Keep reading text at 16px there too, and never go below 12px.
- Build a type scale from one ratio and pick sizes only from it. A 1.25 ratio on 16px gives 16, 20, 25, 31, 39, 49.
- Use two or three weights: Regular for body, Medium or Semibold for labels, Bold for headlines.
- Build hierarchy from size, weight, color and space, using as few of these as you can. Size alone is usually enough.

### Choosing and pairing

- One good type family can carry a whole brand.
- When you pair two, make them clearly different, such as a serif with a sans. Two near-identical fonts look like a mistake.
- Use display fonts for large text and text fonts for reading. When a family ships optical sizes (Text and Display cuts), use each at the size it was drawn for.

### Fine details

- Fix widows and orphans, especially in headlines, by rewording or adding a manual break.
- Use tabular figures for prices, timers, tables and dashboard numbers.
- Hang punctuation for quotes and bullets so the text edge stays straight.
- Adjust round letters and quote marks by eye so they look aligned (optical alignment).
- Use sentence case by default in UI. Use Title Case for formal contexts. Use ALL CAPS only for short labels.

## Contrast

Body text needs a contrast ratio of at least 4.5:1 against its background (WCAG). Measure it with a contrast tool; never estimate it. This applies in every theme, including dark mode and disabled-looking text that must still be read.

Controls and meaningful icons need at least 3:1 against what surrounds them (WCAG non-text contrast). This covers input borders, checkbox and toggle outlines, focus rings, and an icon that is a control's only visible cue. Measure the color people see after any `opacity` or transparency is applied: a control faded with `opacity` until hover fails on touch screens, which never hover. Disabled controls are exempt.

Logos and wordmarks, including every part of a lockup, are exempt from both ratios. Do not report a logo's grey fill as low-contrast text.

## Cheatsheet

| Area | Rule |
| --- | --- |
| Palette | One brand color plus neutrals, split 60/30/10 |
| Shades | Pick from a 50–900 scale; never invent a shade |
| Tokens | Reuse color roles and text styles; semantic names reference primitives, component tokens reference semantic roles |
| Token source | Keep values in one token source, document roles without copying values, run existing token lint checks |
| Links and buttons | One color for clickable things only |
| States | Default, hover, pressed, focused, disabled, one scale step apart, never opacity |
| Dark mode | Dark greys, lighter surfaces for depth, desaturated brights |
| Contrast | Body text at least 4.5:1, measured with a tool |
| Controls | Borders, focus rings and control icons at least 3:1, after opacity |
| Meaning | Never color alone; add an icon, message or label |
| Judging | Judge colors and type together on real screens, against actual backgrounds and content |
| Family | One family, 2–3 weights |
| Size | Body 16px or more; dense tables and consoles one step lower; sizes from a ratio type scale, never guessed |
| Line height | Body 1.4–1.6, headlines 1.1–1.2 |
| Line length | 45–75 characters per line |
| Tracking | Extra tracking on short ALL CAPS labels only |
| Alignment | Left-align paragraphs |
| Numbers | Tabular figures in tables, prices and timers |

## Sources

Derived from these X articles, condensed and reworded rather than quoted:

- "Color for Designers", Isaac (@isaacdsign), https://x.com/isaacdsign/status/2130374365435060500
- "Typography for Beginners: the 25 terms every designer should know", Isaac (@isaacdsign), https://x.com/isaacdsign/status/2129490920429044005
- "The new way of design (part 3): Design systems", Hewar (@hewarsaber), https://x.com/hewarsaber/status/2130704246093832441. Token tiers, reuse, one source of values, and lint checks are scoped here to color and typography.

These rules are additions, not from the articles: the 3:1 contrast for controls and icons, from WCAG 2.2 success criterion 1.4.11 (Non-text Contrast); the logo exemption, from success criterion 1.4.3 (Contrast (Minimum)); the smaller size for dense app screens; and the ban on states drawn with opacity.
