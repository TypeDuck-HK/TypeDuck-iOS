# Keyboard Layout Constants Procedure & Reference

## Directory Contents

- `devices.csv`: Per-device registry (`model,size,scale,diagonal_in,display_zoom,more_space`; base resolution data sourced from https://www.ios-resolution.com, excluding non-iOS/iPadOS devices and unsupported `320×480` displays; `display_zoom` and `more_space` verified against iOS/iPadOS MobileGestalt `copyAvailableDisplayZoomSizes`) cross-checked against `CantoboardFramework/Keyboard/View/LayoutConstants.swift`.
- `measure_layout.py`: Automated CLI pipeline for syncing new devices from https://www.ios-resolution.com (`sync-web`), adding devices and updating `LayoutConstants.swift` comments (`add-device`, `update-comments`), verifying registry sync and looking up dimensions (`check`), sub-pixel RGB constant measurement, Swift insertion, and provenance archiving (`measure`), regression-testing `provenance/` (`verify`), and screenshot overlay verification (`overlay`). Requires Python 3 with `Pillow` and `numpy`.
- `provenance/`: Canonical built-in English (US) reference screenshots named `<W>x<H>-<model>-portrait.png` and `<W>x<H>-<model>-landscape.png` (one pair per dimension matching `LayoutConstants.swift`), auto-populated by `measure --apply` and regression-tested by `verify`.

## Procedure for Adding New Device Models

1. **Sync or add the device model (automated dimension check & comment update)**
   - **Pull newly listed devices from https://www.ios-resolution.com**:
     ```sh
     python3 docs/layout-constants/measure_layout.py sync-web --apply
     ```
     Devices whose `(width_pt, height_pt)` already exist in `LayoutConstants.swift` share identical layout constants: `sync-web --apply` automatically prepends them to `docs/layout-constants/devices.csv` and updates the compacted `// <models>` comments in `CantoboardFramework/Keyboard/View/LayoutConstants.swift`. Any device with a new unmeasured screen dimension is flagged in the output.
   - **Or register a single device manually** (`add-device` updates `devices.csv` and, if any of its dimensions already exist, updates their comments in `LayoutConstants.swift`):
     ```sh
     python3 docs/layout-constants/measure_layout.py add-device \
       --model "<Device Model>" \
       --size <width_pt>x<height_pt> \
       --diagonal "<inches>" \
       --apply
     ```
     *(Pass optional `--scale <1|2|3>`, `--display-zoom <W>x<H>`, or `--more-space <W>x<H>` when needed; omit `--apply` on `sync-web`, `add-device`, `update-comments`, or `measure` for a dry-run preview.)*
   - If the dimension already existed, stop after verifying with `python3 docs/layout-constants/measure_layout.py check`; no simulator capture is needed.

2. **Capture built-in keyboard screenshots (new unmeasured dimensions only)**
   - Launch simulators simultaneously **only in proportion to available system RAM**; shut down simulators promptly after capture.
   - Simulator prerequisites:
     - Appearance: **Light Mode** (`xcrun simctl ui <udid> appearance light`).
     - Keyboards enabled: **English (US)** plus at least one additional keyboard (e.g. **Emoji**, enabled by default) and **Dictation** enabled, so all bottom-row system keys and the iPad language-switch key (in place of `caps lock`) appear.
   - Open a standard text input field over a **light, mostly white background** (so translucent iOS/iPadOS 26+ Liquid Glass keycaps stay clearly separated from the backdrop) inside a system app or an Xcode 26+ SDK build displaying the autocomplete bar with the built-in **English (US)** alphabetic keyboard. **Do not** use URL / web-search address bars (e.g. Safari's address bar), which hide the autocomplete bar and add a `.` key next to `space`.
   - Capture native-resolution PNG screenshots in **Portrait** and **Landscape** (`xcrun simctl io <udid> screenshot <path>.png` or `Cmd+S` in Simulator).

3. **Measure constants and update `LayoutConstants.swift`** (`measure` only reads `devices.csv` to derive the header comment; it never modifies `devices.csv`)
   - Run sub-pixel RGB measurement, insert or update `LayoutConstants.swift`, and archive the screenshots into `provenance/<W>x<H>-<model>-{portrait,landscape}.png`:
     ```sh
     python3 docs/layout-constants/measure_layout.py measure \
       --portrait <system-portrait.png> \
       --landscape <system-landscape.png> \
       --size <width_pt>x<height_pt> \
       --apply
     ```
     *(`--size` is optional for standard-mode devices already in CoreSimulator or `devices.csv`, and required for Display Zoom / More Space modes; pass `--comment "<text>"` to override the auto-derived header comment, or `--no-save-provenance` to skip copying to `provenance/`.)*
   - Verify registry synchronization and `provenance/` regression tests:
     ```sh
     python3 docs/layout-constants/measure_layout.py check
     python3 docs/layout-constants/measure_layout.py verify
     ```

4. **Verify by overlaying Cantoboard on the built-in keyboard**
   - Run Cantoboard in the same simulator and text field, capture Portrait and Landscape screenshots, and run:
     ```sh
     python3 docs/layout-constants/measure_layout.py overlay \
       --system <system-portrait.png> \
       --app <cantoboard-portrait.png> \
       --out <overlay-portrait.png> \
       --highlight-diff
     ```
   - Repeat for Landscape. Confirm reported row deltas (`dTop`, `dBot`, `dLeft`, `dRight`) are within `±0.5 pt` (`±1 px`) and inspect the output overlay PNG.

## Layout Class Selection

Select the `LayoutConstants` subclass from the built-in English (US) keyboard structure:

| Subclass | Device & Row Structure |
| :--- | :--- |
| `PhoneLayoutConstants` | iPhone (or iPad floating keyboard `320×254`); 4 key rows, 10 keys on Row 1 (`Q`–`P`). |
| `PadShortLayoutConstants` | Smaller iPads; 4 key rows, **no `tab` or `caps lock` key** (11 keys on Row 1: `Q`–`P`, `delete`; Row 2 indented on left). |
| `PadFull4RowsLayoutConstants` | Mid-size iPads (e.g. 10.9" / 11"); 4 key rows **with `tab` and `caps lock`** (12 keys on Row 1: `tab`, `Q`–`P`, `delete`). |
| `PadFull5RowsLayoutConstants` | Large iPads (e.g. 12.9" / 13"); **5 key rows** including top number row (14 keys on Row 1: `` ` ``–`=`, `delete`). |

## Global Measurement & Rounding Rules

- **Pixel-to-point conversion**: Measure pixel boundaries by RGB color transitions (never by visual estimation) and divide by `scale` (`2` or `3`; for hardware-downsampled screenshots where the PNG pixel resolution differs from `UIScreen.main.bounds * scale` — e.g. `1080×2340` on `iPhone 12/13 mini` whose UIKit logical bounds are `375×812` — divide by the effective pixel-per-point ratio `width_px / width_pt`, e.g. `1080 / 375 = 2.88`, handled automatically by `measure_layout.py`).
  - **Display Zoom & More Space**: Enabling **Display Zoom** ("Larger Text") or **More Space** (`Settings > Display & Brightness` on device, `Settings > Developer` in Simulator) keeps the screenshot's native physical pixel dimensions unchanged while changing `UIScreen.main.bounds`, so pixel dimensions alone cannot distinguish these modes from Default and horizontal/vertical ratios can differ slightly (`scale_x = width_px / width_pt`, `scale_y = height_px / height_pt`, e.g. `1170 / 320 = 3.65625` vs `2532 / 693 = 3.65368`). Pass `--size <W>x<H>` to `measure` and `overlay` (e.g. `--size 320x693` or `--size 1200x1600`). Do not rely on `ios-resolution.com` for iPad Display Zoom / More Space values; verify `UIScreen.main.bounds` from Simulator logs.
  - Horizontal key widths/gaps: measure near the vertical midpoint of the key row (outside rounded corners).
  - Vertical key heights/gaps: measure across the central flat middle of white keys (outside rounded corners and avoiding glyph/hint strokes).
- **Key shadow exclusion**: On pre-iOS 26, each key has a `1 pt` (`scale` px) bottom shadow (`RGB ≈ (135, 137, 142)`). **Exclude** this `1 pt` shadow from all key heights, and measure vertical gaps and bottom insets from the **bottom of the key body (top of the shadow)**.
- **Rounding**:
  - `PhoneLayoutConstants`: round all values to the **nearest `1`** (integer).
  - All iPad `*LayoutConstants`: round all values to the **nearest `0.5`**.
- **Coercions**:
  - `autoCompleteBarHeight`: if within `±2` of `38`, `45`, or `55`, coerce to `38`, `45`, or `55`.
  - `PhoneLayoutConstants` `keyboardAreaHeight` (`keyboardSize.height - autoCompleteBarHeight`): if `225`, coerce to `226`.

## Fixed Constants in `LayoutConstants` (Used in Formulas Below)

| Internal Constant | Value (pt) |
| :--- | :--- |
| `keyboardViewTopInsetPhonePortrait` | `8` |
| `keyboardViewTopInsetPhoneLandscape` | `6` |
| `keyboardViewTopInsetPad` | `8` |
| `keyboardViewBottomInsetPhonePortrait` | `4` |
| `keyboardViewBottomInsetPhoneLandscape` | `4` on iOS 26+ (all iPhones) and pre-iOS 26 Home-button iPhones (`screenHeight < 812`); `2` on pre-iOS 26 non-Home-button iPhones |

## Constant Definitions & Measurement Formulas

### 1. `PhoneLayoutConstants`

| Parameter | Meaning & How to Measure (in points, before integer rounding) |
| :--- | :--- |
| `isPortrait` | `true` when `screenWidth < screenHeight`; `false` in landscape. |
| `keyboardSize` | `CGSize(width: keyboardWidth, height: keyboardAreaHeight + autoCompleteBarHeight)` (keep `+` expression explicit).<br>• **Portrait `width`**: `screenWidth`.<br>• **Landscape `width`**: `(left edge of Q to right edge of P) + 2 * keyboardViewLeftRightInset`.<br>• **Portrait `keyboardAreaHeight`**: `(top of Row 1 to bottom of Row 4 excluding shadow) + 12` (`8` top + `4` bottom inset). Coerce `225` → `226`.<br>• **Landscape `keyboardAreaHeight`**: `(top of Row 1 to bottom of Row 4 excluding shadow) + 6 + keyboardViewBottomInsetPhoneLandscape` (`+ 10` on iOS 26+ or Home-button iPhones; `+ 8` on pre-iOS 26 non-Home-button iPhones). |
| `buttonGapX` | Horizontal gap from right edge of one letter key to left edge of the next letter key in the same row (e.g. `Q` to `W`). |
| `systemKeyWidth` | Width of the bottom-left `123` key (Row 4 leftmost key; equal to adjacent `🌐` / `😀` key width). **Do not** measure the `return` key (Cantoboard derives `return` as `1.5 * systemKeyWidth` to fit an extra punctuation key). *See iOS 26+ section for Portrait scaling.* |
| `shiftKeyWidth` | Width of the `Shift` (`⇧`, Row 3 leftmost) or `Delete` (`⌫`, Row 3 rightmost) key. *See iOS 26+ section for Portrait scaling.* |
| `keyHeight` | Height of a key body from top edge to bottom edge, **excluding** the `1 pt` shadow. |
| `autoCompleteBarHeight` | • **Portrait**: `(top edge of keyboard background to top edge of Row 1) - 8`.<br>• **Landscape**: `(top edge of keyboard background to top edge of Row 1) - 6` (*subtract an additional `6` if measured on iOS 26+*; see below).<br>Coerce to `38`, `45`, or `55` if within `±2`. |
| `keyboardViewLeftRightInset` | • **Portrait**: Distance from left screen edge (`x = 0`) to left edge of key `Q` (equals right edge of `P` to right screen edge). *See iOS 26+ section for `- 4.5` offset.*<br>• **Landscape**: Not directly visible against the full-width bar; reuse the device's Portrait `keyboardViewLeftRightInset`. |
| `keyboardSuperviewWidth` | Orientation screen width (`screenWidth`, matching the first element of `IntDuplet`). |

### 2. iPad Layout Constants (`PadShort`, `PadFull4Rows`, `PadFull5Rows`)

Common parameters across all three iPad classes:

| Parameter | Meaning & How to Measure (in points, before `0.5` rounding) |
| :--- | :--- |
| `isPortrait` | `true` when `screenWidth < screenHeight`; `false` in landscape. |
| `keyboardWidth` | Orientation screen width (`screenWidth`). |
| `keyboardSuperviewWidth` | Orientation screen width (`screenWidth`). |
| `keyboardViewLeftRightInset` | Distance from left screen edge (`x = 0`) to left edge of Row 1's leftmost key (equals Row 1's rightmost key to right screen edge). |
| `keyboardViewBottomInset` | • **Without Home button** (has `20 pt` bottom home-indicator bar): `(bottom of last key row excluding shadow to bottom of screen) - 20`.<br>• **With physical Home button** (no home-indicator bar): `bottom of last key row excluding shadow to bottom of screen`. |
| `buttonGapX` | Horizontal gap between adjacent letter keys in the same row. |
| `rowGapY` | Vertical gap from bottom of a key body (**top of the `1 pt` shadow**) to top of the key in the row below. |
| `autoCompleteBarHeight` | `(top edge of keyboard background to top edge of Row 1) - (rowGapY - keyShadowHeight)`, where `keyShadowHeight` is `1` on pre-iPadOS 26 and `0` on iPadOS 26+. Coerce to `55` (or `38` / `45`) if within `±2`. |
| `keyHeight` | Height of a standard key body (**excluding** `1 pt` shadow) measured on **Rows 2–4** (for 4-row iPads) or **Rows 2–5** (for 5-row iPads). **Do not** measure Row 1: native 4-row iPad Portrait makes Row 1 `2 pt` taller than Rows 2–4, and 5-row iPad uses `topRowKeyHeight` for Row 1. |

Class-specific iPad parameters:

| Parameter | Used In | Meaning & How to Measure (in points, before `0.5` rounding) |
| :--- | :--- | :--- |
| `topRowKeyHeight` | `PadFull5Rows` | Height of a key body in **Row 1** (top number row `` ` ``–`delete`), excluding `1 pt` shadow. |
| `tabDeleteKeyWidth` | `PadFull4Rows` | Width of `tab` (Row 1 leftmost) or `delete` (Row 1 rightmost); both have equal width. |
| `tabKeyWidth` | `PadFull5Rows` | Width of `tab` (Row 2 leftmost). |
| `deleteKeyWidth` | `PadFull5Rows` | Width of `delete` (Row 1 rightmost). |
| `capLockKeyWidth` | `PadFull4Rows`, `PadFull5Rows` | Width of the `caps lock` / language-switching key (leftmost key of the `A`–`L` row: Row 2 in `PadFull4Rows`, Row 3 in `PadFull5Rows`). |
| `leftShiftKeyWidth` | `PadFull4Rows`, `PadFull5Rows` | Width of the left `shift` key (leftmost key of the `Z`–`M` row: Row 3 in `PadFull4Rows`, Row 4 in `PadFull5Rows`). |
| `rightShiftKeyWidth` | `PadShort`, `PadFull4Rows`, `PadFull5Rows` | Width of the right `shift` key (rightmost key of the `Z`–`M` row: Row 3 in 4-row layouts, Row 4 in 5-row layout). |
| `returnKeyWidth` | `PadShort`, `PadFull4Rows`, `PadFull5Rows` | Width of the `return` key (rightmost key of the `A`–`L` row: Row 2 in 4-row layouts, Row 3 in 5-row layout). |
| `smallSystemKeyWidth` | `PadFull4Rows`, `PadFull5Rows` | Mean width of the **3 bottom-left grey system keys** (`🌐`/`😀`, `.?123`, `🎤` on the spacebar row): `((left edge of leftmost key to right edge of 3rd key) - 2 * buttonGapX) / 3`. |
| `largeSystemKeyWidth` | `PadFull4Rows`, `PadFull5Rows` | Mean width of the **2 bottom-right grey system keys** (`.?123` and dismiss-keyboard `⌨️▾` to the right of `space`): `((left edge of right .?123 to right edge of dismiss key) - buttonGapX) / 2`. |
| `isAir` | `PadShort`, `PadFull4Rows` | Controls `candidatePaneViewLeftRightInset` (`153` P / `179` L vs `186` P / `223` L). Measure the x-coordinates (in pt) of the two inner vertical suggestion dividers $d_1 < d_2$ in the built-in autocomplete bar and compute $\text{inset} = 2 d_1 - d_2$:<br>• If $\text{inset} \approx 151\text{–}153$ (Portrait) / $177\text{–}179$ (Landscape): `isAir = false` on `PadShort`; **`isAir = true`** on `PadFull4Rows`.<br>• If $\text{inset} \approx 184\text{–}186$ (Portrait) / $221\text{–}223$ (Landscape): **`isAir = true`** on `PadShort`; `isAir = false` on `PadFull4Rows`.<br>(Omit `isAir` when `false`.) |

## Pre-iOS 26 vs. iOS 26+ (Liquid Glass)

Pre-iOS 26 and iOS 26+ share the same `layoutConstantsList` entries. `LayoutConstants` adapts theme metrics at runtime via `Settings.cached.shouldUseLiquidGlassTheme` (`#available(iOS 26, *)`):

- **Runtime & visual differences**:
  - `keyShadowHeight`: `1 pt` on pre-iOS 26 → `0 pt` on iOS 26+ (no dark bottom key shadow).
  - Key `cornerRadius`: `5 pt` (`8 pt` iPad landscape) on pre-iOS 26 → `7.5 pt` (`12 pt` iPad landscape) on iOS 26+ (`1.5×`; measure horizontal/vertical edges strictly near key midpoints to clear larger corners).
  - System keys (`Shift`, `Delete`, `123`, `🌐`, `😀`) use a uniform light fill matching letter keys instead of dark grey, and the keyboard container is a rounded translucent glass platter with a faint outer drop shadow.
  - `keyboardViewBottomInsetPhoneLandscape`: `4 pt` on all iPhones in iOS 26+ (vs `2 pt` on pre-iOS 26 non-Home-button iPhones).
  - Native iPhone Landscape key rows are shorter on iOS 26+ than on pre-iOS 26 (e.g. `keyHeight`: `27` vs `32`, `buttonGapX`: `6` vs `5`, `keyboardAreaHeight`: `143` vs `160`), and iPadOS 26+ upgrades `834×1112` (`10.5"` iPad) from `PadShort` to `PadFull4Rows`; direct pixel measurement captures both automatically. *(Note: an app built with an older Xcode SDK `< 26` running on an iOS 26 simulator renders the legacy `1 pt`-shadow visual style in compatibility mode while still using iOS 26's native Landscape row heights.)*

- **Adjustments required when measuring from an iOS / iPadOS 26+ screenshot** (`measure_layout.py` applies these automatically when `keyShadowHeight == 0` is detected):
  1. **Key height & vertical gaps**: Do not subtract `1 pt` for shadow; the visible key bottom edge is already the key body bottom.
  2. **Top container edge**: Measure from the solid/translucent glass platter top edge itself, ignoring the ~`4–5 pt` soft outer drop shadow above it.
  3. **iPhone Portrait horizontal `hostWindow` inset (`4.5 pt` per side / `9 pt` total)**:
     - On iOS 26+ iPhone Portrait, iOS insets `UIInputViewController`'s host window by `4.5 pt` on both left and right (`hostWindow.bounds.width = screenWidth - 9`), and `KeyboardViewController` scales `systemKeyWidthRatio` and `shiftKeyWidthRatio` against `hostWindow.bounds.width` at runtime.
     - Keep `keyboardSize.width = screenWidth` (full screen width, **not** `screenWidth - 9`).
     - Subtract `4.5` from the screen-edge-to-`Q` margin: `keyboardViewLeftRightInset = round(measuredScreenEdgeToKeyQ - 4.5)`.
     - Scale Portrait `systemKeyWidth` and `shiftKeyWidth` back to full screen width:
       - `systemKeyWidth = round(measuredSystemKeyWidth * screenWidth / (screenWidth - 9))`
       - `shiftKeyWidth = round(measuredShiftKeyWidth * screenWidth / (screenWidth - 9))`
     - *(iPhone Landscape and **all iPad orientations** are unaffected horizontally: iPadOS 26+ does **not** shrink `hostWindow.bounds.width`, so no `- 4.5` offset or width scaling applies on iPad.)*
  4. **iPhone Landscape vertical constants**:
     - Use `+ 10` (`6` top + `4` bottom inset) for `keyboardAreaHeight = (top of Row 1 to bottom of Row 4) + 10`.
     - Apple's native iOS 26+ iPhone Landscape glass platter extends `6 pt` higher above Row 1 than pre-iOS 26 (`49–50 pt` vs `44 pt` above Row 1 while key row y-positions are unchanged). Subtract an extra `6 pt` when computing `autoCompleteBarHeight`: `(platter top to Row 1 top) - 6 - 6`, then coerce within `±2` to `38`.
  5. **iPadOS 26+ vertical & edge constants**:
     - Measure directly without special offsets: `(platter top to Row 1 top) - rowGapY` measures `53 pt` and coerces within `±2` to `55` (native key sizes and edge insets differ by at most `0.5–1.0 pt` from pre-iPadOS 26).
