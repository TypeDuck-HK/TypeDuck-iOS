#!/usr/bin/env python3
# coding=utf-8

import argparse
import csv
import glob
import html as html_mod
import os
import plistlib
import re
import shutil
import subprocess
import sys
import urllib.request

import numpy as np
from PIL import Image


SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.abspath(os.path.join(SCRIPT_DIR, "..", ".."))
DEFAULT_CSV_PATH = os.path.join(SCRIPT_DIR, "devices.csv")
DEFAULT_PROVENANCE_DIR = os.path.join(SCRIPT_DIR, "provenance")
DEFAULT_SWIFT_PATH = os.path.join(REPO_ROOT, "CantoboardFramework", "Keyboard", "View", "LayoutConstants.swift")
IOS_RESOLUTION_URL = "https://www.ios-resolution.com/"
SPECIAL_SWIFT_DUPLETS = {(320, 254)}
CSV_FIELDNAMES = ["model", "size", "scale", "diagonal_in", "display_zoom", "more_space"]
# Verified UIKit UIScreen.main.bounds sizes from iOS/iPadOS MobileGestalt (copyAvailableDisplayZoomSizes).
# ios-resolution.com lists inaccurate Display Zoom / More Space values for several iPad models.
VERIFIED_DISPLAY_MODES = {
    (375, 667): ("320x568", ""),
    (414, 736): ("375x667", ""),
    (375, 812): ("320x693", ""),
    (390, 844): ("320x693", ""),
    (393, 852): ("320x693", ""),
    (402, 874): ("320x693", ""),
    (414, 896): ("375x812", ""),
    (420, 912): ("375x812", ""),
    (428, 926): ("375x812", ""),
    (430, 932): ("375x812", ""),
    (440, 956): ("375x812", ""),
    (820, 1180): ("", "954x1373"),
    (834, 1194): ("", "970x1389"),
    (834, 1210): ("", "970x1408"),
    (1024, 1366): ("768x1024", "1192x1590"),
    (1032, 1376): ("774x1032", "1200x1600"),
}
MODEL_ALIASES = {
    "iPhone Air": "iPhone 17 Air",
    "iPhone 17 Air": "iPhone Air",
}


def find_runs(mask_1d, min_len=1):
    runs = []
    in_run = False
    start = 0
    for i, val in enumerate(mask_1d):
        if val and not in_run:
            in_run = True
            start = i
        elif not val and in_run:
            in_run = False
            if i - start >= min_len:
                runs.append((start, i))
    if in_run and len(mask_1d) - start >= min_len:
        runs.append((start, len(mask_1d)))
    return runs


def merge_close_runs(runs, max_gap):
    if not runs:
        return []
    merged = [runs[0]]
    for r in runs[1:]:
        if r[0] - merged[-1][1] <= max_gap:
            merged[-1] = (merged[-1][0], r[1])
        else:
            merged.append(r)
    return merged


def round_step(val, step):
    return round(val / step) * step


def fmt_num(val):
    if abs(val - round(val)) < 1e-6:
        return str(int(round(val)))
    return f"{val:.1f}"


def coerce_autocomplete_height(raw_val):
    for target in (38, 45, 55):
        if abs(raw_val - target) <= 2.2:
            return target
    return raw_val


PHYSICAL_DOWNSAMPLED_SCALES = {
    (1080, 2340): 1080.0 / 375.0,
    (1080, 1920): 1080.0 / 414.0,
}
SIM_PROFILE_GLOBS = (
    "/Library/Developer/CoreSimulator/Profiles/DeviceTypes/*.simdevicetype/Contents/Resources/profile.plist",
    "/Library/Developer/CoreSimulator/Volumes/*/Library/Developer/CoreSimulator/Profiles/DeviceTypes/*.simdevicetype/Contents/Resources/profile.plist",
    "/Applications/Xcode*.app/Contents/Developer/Platforms/*.platform/Library/Developer/CoreSimulator/Profiles/DeviceTypes/*.simdevicetype/Contents/Resources/profile.plist",
)
_SIM_SCALE_CACHE = None


def _load_sim_profile_scales():
    global _SIM_SCALE_CACHE
    if _SIM_SCALE_CACHE is not None:
        return _SIM_SCALE_CACHE
    
    by_px = {}
    for pat in SIM_PROFILE_GLOBS:
        for p in sorted(glob.glob(pat)):
            try:
                with open(p, "rb") as f:
                    pl = plistlib.load(f)
            except Exception:
                continue
            fams = pl.get("supportedProductFamilyIDs", [])
            if 1 not in fams and 2 not in fams:
                continue
            mw, mh = pl.get("mainScreenWidth"), pl.get("mainScreenHeight")
            sc = pl.get("mainScreenScale")
            if not mw or not mh or not sc:
                continue
            cw = pl.get("defaultCanvasWidth", mw)
            ch = pl.get("defaultCanvasHeight", mh)
            lw = round(cw / float(sc))
            lh = round(ch / float(sc))
            eff_scale = min(mw, mh) / float(min(lw, lh))
            pair = (min(int(mw), int(mh)), max(int(mw), int(mh)))
            by_px.setdefault(pair, {})[round(eff_scale, 6)] = eff_scale
    
    _SIM_SCALE_CACHE = by_px
    return by_px


def infer_scale(w_px, h_px, csv_path=DEFAULT_CSV_PATH):
    pair = (min(int(w_px), int(h_px)), max(int(w_px), int(h_px)))
    
    sim_by_px = _load_sim_profile_scales()
    if pair in sim_by_px and len(sim_by_px[pair]) == 1:
        return next(iter(sim_by_px[pair].values()))
    
    csv_scales = {}
    if pair in PHYSICAL_DOWNSAMPLED_SCALES:
        sc = PHYSICAL_DOWNSAMPLED_SCALES[pair]
        csv_scales[round(sc, 6)] = sc
    if csv_path and os.path.exists(csv_path):
        for row in load_csv_registry(csv_path):
            if not row.get("scale"):
                continue
            size_pair = parse_dim_str(row.get("size", ""))
            if not size_pair:
                continue
            pw, ph = size_pair
            sc = int(row["scale"])
            if (pw * sc, ph * sc) == pair:
                csv_scales[round(float(sc), 6)] = float(sc)
    for (sw, sh) in SPECIAL_SWIFT_DUPLETS:
        pw, ph = min(sw, sh), max(sw, sh)
        for sc in (2, 3):
            if (pw * sc, ph * sc) == pair:
                csv_scales[round(float(sc), 6)] = float(sc)
    
    if len(csv_scales) == 1:
        return next(iter(csv_scales.values()))
    
    raise RuntimeError(
        f"Cannot uniquely infer display scale for {w_px}x{h_px} px; pass --scale <px_per_pt> explicitly."
    )


def parse_dim_str(dim_str):
    if not dim_str:
        return None
    m = re.match(r"^\s*(\d+)\s*[x×]\s*(\d+)\s*$", str(dim_str))
    if not m:
        return None
    a, b = int(m.group(1)), int(m.group(2))
    return (min(a, b), max(a, b))


def resolve_scales(w_px, h_px, scale_override=None, size_str=None, csv_path=DEFAULT_CSV_PATH):
    if size_str is not None:
        lw, lh = parse_dim_str(size_str) or (None, None)
        if lw is None:
            raise RuntimeError(f"Invalid --size '{size_str}'; expected format WxH (e.g. 320x693).")
        if (h_px > w_px) != (lh > lw):
            lw, lh = lh, lw
        return w_px / float(lw), h_px / float(lh)
    scale = scale_override if scale_override is not None else infer_scale(w_px, h_px, csv_path=csv_path)
    return float(scale), float(scale)


def subpixel_edge_1d(profile_rgb, idx_bg, idx_fg):
    c_bg = profile_rgb[idx_bg].astype(float)
    c_fg = profile_rgb[idx_fg].astype(float)
    vec = c_fg - c_bg
    denom = float(np.dot(vec, vec))
    if denom < 1e-6:
        return float((idx_bg + idx_fg) / 2.0)
    
    lo = min(idx_bg, idx_fg)
    hi = max(idx_bg, idx_fg)
    alphas = []
    for i in range(lo, hi + 1):
        a = float(np.dot(profile_rgb[i].astype(float) - c_bg, vec)) / denom
        alphas.append(max(0.0, min(1.0, a)))
    
    fg_coverage = sum(alphas)
    if idx_bg < idx_fg:
        return float(hi + 1) - fg_coverage
    else:
        return float(lo) + fg_coverage


def detect_key_rows(arr, scale):
    h, w, _ = arr.shape
    white = (arr[:, :, 0] >= 247) & (arr[:, :, 1] >= 247) & (arr[:, :, 2] >= 247)
    key_y = np.zeros(h, dtype=bool)
    for y in range(int(h * 0.42), h - int(2 * scale)):
        runs = find_runs(white[y], min_len=int(2 * scale))
        if not runs:
            continue
        max_run = max(r[1] - r[0] for r in runs)
        tot_white = sum(r[1] - r[0] for r in runs)
        if max_run < int(w * 0.58) and tot_white > int(w * 0.18):
            non_white = arr[y, ~white[y], :]
            if len(non_white) > 0 and np.median(non_white[:, 0]) < 241:
                key_y[y] = True
    
    y_rows = merge_close_runs(find_runs(key_y, min_len=int(3 * scale)), max_gap=int(4 * scale))
    y_rows = [r for r in y_rows if (r[1] - r[0]) >= int(18 * scale)]
    if len(y_rows) >= 5 and (y_rows[-4][0] - y_rows[-5][1]) < int(20 * scale):
        return y_rows[-5:]
    return y_rows[-4:]


def refine_row_vertical(arr, y0, y1, scale):
    h, w, _ = arr.shape
    white = (arr[:, :, 0] >= 247) & (arr[:, :, 1] >= 247) & (arr[:, :, 2] >= 247)
    y_probe = y0 + int(5 * scale)
    wruns = [r for r in find_runs(white[y_probe], min_len=int(12 * scale)) if (r[1] - r[0]) < int(w * 0.70)]
    if not wruns:
        return float(y0), float(y1), False
    
    tops = []
    bots = []
    has_shadow_votes = []
    for r in wruns[:8]:
        kw = r[1] - r[0]
        cx_start = r[0] + int(kw * 0.32)
        cx_end = max(cx_start + 1, r[1] - int(kw * 0.32))
        key_tops = []
        key_bots = []
        for x in range(cx_start, cx_end, max(1, int(round(scale)))):
            if not (white[y0 + int(2 * scale), x] and white[max(0, y1 - int(2 * scale)), x]):
                continue
            idx_bg_top = max(0, y0 - 3)
            idx_fg_top = min(h - 1, y0 + int(2 * scale))
            key_tops.append(subpixel_edge_1d(arr[:, x, :], idx_bg_top, idx_fg_top))
            
            win_start = max(0, y1 - 1)
            win_bot = arr[win_start : min(h, y1 + int(2 * scale) + 2), x, :]
            min_r_idx = int(np.argmin(win_bot[:, 0])) + win_start
            bg_ref_r = float(arr[idx_bg_top, x, 0])
            min_r = float(arr[min_r_idx, x, 0])
            has_shadow = (bg_ref_r - min_r) > 35.0
            has_shadow_votes.append(has_shadow)
            
            idx_fg_bot = max(0, y1 - int(2 * scale))
            if has_shadow:
                key_bots.append(subpixel_edge_1d(arr[:, x, :], min_r_idx, idx_fg_bot))
            else:
                idx_bg_bot = min(h - 1, y1 + 3)
                key_bots.append(subpixel_edge_1d(arr[:, x, :], idx_bg_bot, idx_fg_bot))
        if key_tops and key_bots:
            tops.append(min(key_tops))
            bots.append(max(key_bots))
    
    if not tops or not bots:
        return float(y0), float(y1), False
    return float(np.median(tops)), float(np.median(bots)), (sum(has_shadow_votes) > len(has_shadow_votes) / 2)


def measure_row_keys_horizontal(arr, yt, yb, scale, is_ios26=False, x_bounds=None):
    h, w, _ = arr.shape
    row_h = yb - yt
    y_lo = max(0, int(round(yt + 0.12 * row_h)))
    y_hi = min(h, int(round(yb - 0.12 * row_h)))
    if y_hi <= y_lo + 2:
        yc = int(round((yt + yb) / 2.0))
        y_lo, y_hi = max(0, yc - 2), min(h, yc + 3)
    body = arr[y_lo:y_hi, :, :].astype(float)
    
    # Per-column local platter backdrop directly above the row (cancels out translucent backdrop tinting)
    y_above = max(0, int(round(yt)) - 3)
    gap_rgb = np.median(arr[max(0, y_above - 1) : min(h, y_above + 2), :, :].astype(float), axis=0)
    # Smooth gap_rgb horizontally over a small window to suppress thin vertical separator lines in autocomplete bar
    sm_hw = max(2, int(round(2.5 * scale)))
    gap_smooth = np.empty_like(gap_rgb)
    for x in range(w):
        gap_smooth[x] = np.median(gap_rgb[max(0, x - sm_hw) : min(w, x + sm_hw + 1)], axis=0)
    
    # Vertical percentiles across the flat key body ignore interior glyphs without needing gap-bridging heuristics
    p95 = np.percentile(body, 95, axis=0)
    p85 = np.percentile(body, 85, axis=0)
    p50 = np.percentile(body, 50, axis=0)
    
    # 1. White / Liquid Glass light keys: brighter than the local platter gap directly above the same x
    is_pure_white = (p95[:, 0] >= 248.0) & (p95[:, 1] >= 248.0) & (p95[:, 2] >= 248.0)
    diff_g = p95[:, 1] - gap_smooth[:, 1]
    diff_mean = np.mean(p95 - gap_smooth, axis=1)
    is_local_light = (p95[:, 1] >= 235.0) & (diff_g >= 7.5) & (diff_mean >= 6.0)
    
    # 2. Blue return key
    is_blue = (p50[:, 2] - p50[:, 0]) > 110.0
    
    # 3. Darker grey system / disabled-search keys: all 3 RGB channels drop relative to local platter gap
    drop_rgb = gap_smooth - p85
    dark_drop = np.mean(drop_rgb, axis=1)
    min_drop = np.min(drop_rgb, axis=1)
    p85_mean = np.mean(p85, axis=1)
    if is_ios26:
        is_grey = (p85_mean >= 170.0) & (p85_mean <= 210.0) & (min_drop >= 14.0) & (dark_drop >= 18.0)
    else:
        is_grey = (p85_mean >= 135.0) & (p85_mean <= 205.0) & (min_drop >= 10.0) & (dark_drop >= 14.0)
    
    key_mask = is_pure_white | is_local_light | is_blue | is_grey
    
    if x_bounds is not None:
        x_min_bound = max(0, int(round(x_bounds[0])) - int(3 * scale))
        x_max_bound = min(w, int(round(x_bounds[1])) + int(3 * scale))
        key_mask[:x_min_bound] = False
        key_mask[x_max_bound:] = False
    
    runs = [r for r in find_runs(key_mask, min_len=2) if (r[1] - r[0]) >= int(16 * scale)]
    
    keys = []
    for (x0, x1) in runs:
        # Use p95 profile for light keys and p50 profile for dark/blue keys so glyphs never distort edges
        mid_l = x0 + int((x1 - x0) * 0.25)
        mid_r = max(mid_l + 1, x1 - int((x1 - x0) * 0.25))
        is_light_key = np.mean(is_pure_white[mid_l:mid_r] | is_local_light[mid_l:mid_r]) >= 0.5
        edge_profile = p95 if is_light_key else p50
        
        idx_bg_l = max(0, x0 - 2)
        idx_fg_l = min(w - 1, x0 + int(2 * scale))
        idx_fg_r = max(0, x1 - 1 - int(2 * scale))
        idx_bg_r = min(w - 1, x1 + 2)
        xl_sub = subpixel_edge_1d(edge_profile, idx_bg_l, idx_fg_l)
        xr_sub = subpixel_edge_1d(edge_profile, idx_bg_r, idx_fg_r)
        keys.append((xl_sub, xr_sub))
    
    return keys


def find_keyboard_top_y(arr, first_row_yt, scale):
    h, w, _ = arr.shape
    xs = np.linspace(int(w * 0.25), int(w * 0.75), 61, dtype=int)
    y_ac_interior = max(0, int(round(first_row_yt)) - int(22 * scale))
    ac_bg = np.median(arr[y_ac_interior, xs, :].astype(float), axis=0)
    
    y = y_ac_interior
    while y > 0:
        med = np.median(arr[y - 1, xs, :].astype(float), axis=0)
        if np.max(np.abs(med - ac_bg)) > 10.0:
            break
        y -= 1
    return float(y)


def find_ipad_candidate_bar_inset(arr, kb_top, first_row_yt, scale):
    h, w, _ = arr.shape
    y_mid = int(round((kb_top + first_row_yt) / 2.0))
    band = np.mean(arr[max(0, y_mid - 4) : min(h, y_mid + 5), :, :].astype(float), axis=0)
    
    div_mask = np.zeros(w, dtype=bool)
    win = int(10 * scale)
    for x in range(int(w * 0.22), int(w * 0.78)):
        loc_bg = np.median(band[x - win : x + win + 1, 0])
        if loc_bg - band[x, 0] > 9.0:
            div_mask[x] = True
    
    runs = [r for r in find_runs(div_mask, min_len=1) if (r[1] - r[0]) <= int(3 * scale)]
    if len(runs) >= 2:
        centers = [(r[0] + r[1]) / 2.0 / scale for r in runs]
        w_pt = w / scale
        best_pair = None
        best_asym = 1e9
        for i in range(len(centers)):
            for j in range(i + 1, len(centers)):
                if (centers[j] - centers[i]) < 120.0:
                    continue
                asym = abs((centers[i] + centers[j]) - w_pt)
                if asym < best_asym:
                    best_asym = asym
                    best_pair = (centers[i], centers[j])
        if best_pair and best_asym < 15.0:
            d1, d2 = best_pair
            return 2.0 * d1 - d2, d1, d2
    return None, None, None


def analyze_single_screenshot(path, scale_override=None, ios26_override=None, home_btn_override=None, csv_path=DEFAULT_CSV_PATH, size_str=None):
    im = Image.open(path).convert("RGB")
    arr = np.array(im)
    h, w, _ = arr.shape
    scale_x, scale_y = resolve_scales(w, h, scale_override=scale_override, size_str=size_str, csv_path=csv_path)
    w_pt = w / scale_x
    h_pt = h / scale_y
    is_portrait = h > w
    
    raw_rows = detect_key_rows(arr, scale_y)
    if len(raw_rows) not in (4, 5):
        raise RuntimeError(f"Expected 4 or 5 key rows in {path}, found {len(raw_rows)}: {raw_rows}")
    
    rows_v = []
    shadow_flags = []
    for (y0, y1) in raw_rows:
        yt, yb, has_sh = refine_row_vertical(arr, y0, y1, scale_y)
        rows_v.append((yt, yb))
        shadow_flags.append(has_sh)
    
    is_ios26 = ios26_override if ios26_override is not None else (not any(shadow_flags))
    r0_keys = measure_row_keys_horizontal(arr, rows_v[0][0], rows_v[0][1], scale_x, is_ios26=is_ios26)
    x_bounds = (r0_keys[0][0], r0_keys[-1][1]) if r0_keys else None
    rows_h = [r0_keys] + [measure_row_keys_horizontal(arr, yt, yb, scale_x, is_ios26=is_ios26, x_bounds=x_bounds) for (yt, yb) in rows_v[1:]]
    kb_top_px = find_keyboard_top_y(arr, rows_v[0][0], scale_y)
    
    r1_count = len(rows_h[0])
    if len(raw_rows) == 5:
        idiom = "padFull5Rows"
    elif min(w_pt, h_pt) >= 700:
        idiom = "padFull4Rows" if r1_count >= 12 else "padShort"
    else:
        idiom = "phone"
    
    from_bot_pt = (h - rows_v[-1][1]) / scale_y
    default_home_btn = (max(w_pt, h_pt) < 812) if idiom == "phone" else (from_bot_pt < 15.0)
    has_home_button = home_btn_override if home_btn_override is not None else default_home_btn
    
    gaps_x = []
    for r_idx, klist in enumerate(rows_h):
        if len(klist) >= 9:
            start_k = 2 if (idiom in ("padFull4Rows", "padFull5Rows") or r_idx == 2) else 1
            end_k = len(klist) - 2
            for ki in range(start_k, end_k):
                gaps_x.append((klist[ki + 1][0] - klist[ki][1]) / scale_x)
    raw_gap_x = float(np.median(gaps_x))
    
    row_gaps_y = [(rows_v[i + 1][0] - rows_v[i][1]) / scale_y for i in range(len(rows_v) - 1)]
    raw_row_gap_y = float(np.median(row_gaps_y))
    
    std_key_heights = [(yb - yt) / scale_y for (yt, yb) in rows_v[1:]]
    raw_key_height = float(np.median(std_key_heights))
    raw_top_row_height = (rows_v[0][1] - rows_v[0][0]) / scale_y
    
    first_to_last_row_pt = (rows_v[-1][1] - rows_v[0][0]) / scale_y
    above_r1_pt = (rows_v[0][0] - kb_top_px) / scale_y
    
    result = {
        "path": path,
        "w_px": w,
        "h_px": h,
        "scale": scale_x,
        "scale_x": scale_x,
        "scale_y": scale_y,
        "w_pt": int(round(w_pt)),
        "h_pt": int(round(h_pt)),
        "is_portrait": is_portrait,
        "idiom": idiom,
        "is_ios26": is_ios26,
        "has_home_button": has_home_button,
        "rows_v_pt": [(yt / scale_y, yb / scale_y) for (yt, yb) in rows_v],
        "rows_h_pt": [[(xl / scale_x, xr / scale_x) for (xl, xr) in klist] for klist in rows_h],
        "kb_top_pt": kb_top_px / scale_y,
        "from_bot_pt": from_bot_pt,
    }
    
    if idiom == "phone":
        step = 1.0
        button_gap_x = round_step(raw_gap_x, step)
        key_height = round_step(raw_key_height, step)
        
        raw_left_inset = rows_h[0][0][0] / scale_x
        raw_r1_span = (rows_h[0][-1][1] - rows_h[0][0][0]) / scale_x
        raw_shift_w = ((rows_h[2][0][1] - rows_h[2][0][0]) + (rows_h[2][-1][1] - rows_h[2][-1][0])) / 2.0 / scale_x
        raw_sys_w = (rows_h[3][0][1] - rows_h[3][0][0]) / scale_x
        
        if is_portrait:
            top_inset = 8.0
            bot_inset = 4.0
            if is_ios26:
                lr_inset = round_step(raw_left_inset - 4.5, step)
                scale_back = w_pt / (w_pt - 9.0)
                sys_key_w = round_step(raw_sys_w * scale_back, step)
                shift_key_w = round_step(raw_shift_w * scale_back, step)
            else:
                lr_inset = round_step(raw_left_inset, step)
                sys_key_w = round_step(raw_sys_w, step)
                shift_key_w = round_step(raw_shift_w, step)
            kb_width = int(round(w_pt))
            raw_ac_h = above_r1_pt - top_inset
        else:
            top_inset = 6.0
            bot_inset = 4.0 if (is_ios26 or has_home_button) else 2.0
            lr_inset = 4.0 if is_ios26 else 3.0
            kb_width = round_step(raw_r1_span + 2.0 * lr_inset, step)
            sys_key_w = round_step(raw_sys_w, step)
            shift_key_w = round_step(raw_shift_w, step)
            raw_ac_h = above_r1_pt - top_inset - (6.0 if is_ios26 else 0.0)
        
        kb_area_h = round_step(first_to_last_row_pt + top_inset + bot_inset, step)
        if int(kb_area_h) == 225:
            kb_area_h = 226.0
        ac_h = round_step(coerce_autocomplete_height(raw_ac_h), step)
        
        result["raw"] = {
            "buttonGapX": raw_gap_x,
            "keyHeight": raw_key_height,
            "firstToLastRowHeight": first_to_last_row_pt,
            "row1Span": raw_r1_span,
            "screenEdgeToKeyQ": raw_left_inset,
            "systemKeyWidth": raw_sys_w,
            "shiftKeyWidth": raw_shift_w,
            "autoCompleteBarHeight": raw_ac_h,
        }
        result["constants"] = {
            "keyboardWidth": kb_width,
            "keyboardAreaHeight": kb_area_h,
            "autoCompleteBarHeight": ac_h,
            "buttonGapX": button_gap_x,
            "systemKeyWidth": sys_key_w,
            "shiftKeyWidth": shift_key_w,
            "keyHeight": key_height,
            "keyboardViewLeftRightInset": lr_inset,
            "keyboardSuperviewWidth": int(round(w_pt)),
        }
    else:
        step = 0.5
        button_gap_x = round_step(raw_gap_x, step)
        row_gap_y = round_step(raw_row_gap_y, step)
        key_height = round_step(raw_key_height, step)
        lr_inset = round_step(rows_h[0][0][0] / scale_x, step)
        raw_bot_inset = from_bot_pt - (0.0 if has_home_button else 20.0)
        bot_inset = round_step(raw_bot_inset, step)
        shadow_offset = 0.0 if is_ios26 else 1.0
        raw_ac_h = above_r1_pt - (row_gap_y - shadow_offset)
        ac_h = round_step(coerce_autocomplete_height(raw_ac_h), step)
        cand_inset, _, _ = find_ipad_candidate_bar_inset(arr, kb_top_px, rows_v[0][0], scale_x)
        
        consts = {
            "keyboardWidth": int(round(w_pt)),
            "keyboardViewLeftRightInset": lr_inset,
            "keyboardViewBottomInset": bot_inset,
            "keyboardSuperviewWidth": int(round(w_pt)),
            "buttonGapX": button_gap_x,
            "rowGapY": row_gap_y,
            "autoCompleteBarHeight": ac_h,
            "keyHeight": key_height,
        }
        raw_dict = {
            "buttonGapX": raw_gap_x,
            "rowGapY": raw_row_gap_y,
            "keyHeight": raw_key_height,
            "keyboardViewLeftRightInset": rows_h[0][0][0] / scale_x,
            "keyboardViewBottomInset": raw_bot_inset,
            "autoCompleteBarHeight": raw_ac_h,
            "candidateBarInset_2d1_minus_d2": cand_inset,
        }
        
        if idiom == "padShort":
            raw_ret = (rows_h[1][-1][1] - rows_h[1][-1][0]) / scale_x
            raw_rshift = (rows_h[2][-1][1] - rows_h[2][-1][0]) / scale_x
            consts["returnKeyWidth"] = round_step(raw_ret, step)
            consts["rightShiftKeyWidth"] = round_step(raw_rshift, step)
            thresh = 169.5 if is_portrait else 201.0
            consts["isAir"] = (cand_inset > thresh) if cand_inset is not None else False
            raw_dict.update({"returnKeyWidth": raw_ret, "rightShiftKeyWidth": raw_rshift})
        elif idiom == "padFull4Rows":
            raw_tab_del = ((rows_h[0][0][1] - rows_h[0][0][0]) + (rows_h[0][-1][1] - rows_h[0][-1][0])) / 2.0 / scale_x
            raw_caps = (rows_h[1][0][1] - rows_h[1][0][0]) / scale_x
            raw_ret = (rows_h[1][-1][1] - rows_h[1][-1][0]) / scale_x
            raw_lshift = (rows_h[2][0][1] - rows_h[2][0][0]) / scale_x
            raw_rshift = (rows_h[2][-1][1] - rows_h[2][-1][0]) / scale_x
            left_sys_span = (rows_h[3][2][1] - rows_h[3][0][0]) / scale_x
            raw_small_sys = (left_sys_span - 2.0 * button_gap_x) / 3.0
            right_sys_span = (rows_h[3][-1][1] - rows_h[3][-2][0]) / scale_x
            raw_large_sys = (right_sys_span - button_gap_x) / 2.0
            
            consts.update({
                "tabDeleteKeyWidth": round_step(raw_tab_del, step),
                "capLockKeyWidth": round_step(raw_caps, step),
                "leftShiftKeyWidth": round_step(raw_lshift, step),
                "smallSystemKeyWidth": round_step(raw_small_sys, step),
                "returnKeyWidth": round_step(raw_ret, step),
                "rightShiftKeyWidth": round_step(raw_rshift, step),
                "largeSystemKeyWidth": round_step(raw_large_sys, step),
            })
            thresh = 169.5 if is_portrait else 201.0
            consts["isAir"] = (cand_inset < thresh) if cand_inset is not None else False
            raw_dict.update({
                "tabDeleteKeyWidth": raw_tab_del,
                "capLockKeyWidth": raw_caps,
                "leftShiftKeyWidth": raw_lshift,
                "smallSystemKeyWidth": raw_small_sys,
                "returnKeyWidth": raw_ret,
                "rightShiftKeyWidth": raw_rshift,
                "largeSystemKeyWidth": raw_large_sys,
            })
        elif idiom == "padFull5Rows":
            raw_del = (rows_h[0][-1][1] - rows_h[0][-1][0]) / scale_x
            raw_tab = (rows_h[1][0][1] - rows_h[1][0][0]) / scale_x
            raw_caps = (rows_h[2][0][1] - rows_h[2][0][0]) / scale_x
            raw_ret = (rows_h[2][-1][1] - rows_h[2][-1][0]) / scale_x
            raw_lshift = (rows_h[3][0][1] - rows_h[3][0][0]) / scale_x
            raw_rshift = (rows_h[3][-1][1] - rows_h[3][-1][0]) / scale_x
            left_sys_span = (rows_h[4][2][1] - rows_h[4][0][0]) / scale_x
            raw_small_sys = (left_sys_span - 2.0 * button_gap_x) / 3.0
            right_sys_span = (rows_h[4][-1][1] - rows_h[4][-2][0]) / scale_x
            raw_large_sys = (right_sys_span - button_gap_x) / 2.0
            
            consts.update({
                "topRowKeyHeight": round_step(raw_top_row_height, step),
                "tabKeyWidth": round_step(raw_tab, step),
                "capLockKeyWidth": round_step(raw_caps, step),
                "leftShiftKeyWidth": round_step(raw_lshift, step),
                "smallSystemKeyWidth": round_step(raw_small_sys, step),
                "deleteKeyWidth": round_step(raw_del, step),
                "returnKeyWidth": round_step(raw_ret, step),
                "rightShiftKeyWidth": round_step(raw_rshift, step),
                "largeSystemKeyWidth": round_step(raw_large_sys, step),
            })
            raw_dict.update({
                "topRowKeyHeight": raw_top_row_height,
                "tabKeyWidth": raw_tab,
                "capLockKeyWidth": raw_caps,
                "leftShiftKeyWidth": raw_lshift,
                "smallSystemKeyWidth": raw_small_sys,
                "deleteKeyWidth": raw_del,
                "returnKeyWidth": raw_ret,
                "rightShiftKeyWidth": raw_rshift,
                "largeSystemKeyWidth": raw_large_sys,
            })
        
        result["raw"] = raw_dict
        result["constants"] = consts
    
    return result


def format_swift_entry(res):
    idiom = res["idiom"]
    c = res["constants"]
    w_pt, h_pt = res["w_pt"], res["h_pt"]
    is_p = "true" if res["is_portrait"] else "false"
    orient_comment = "    // Portrait:" if res["is_portrait"] else "    // Landscape:"
    
    if idiom == "phone":
        lines = [
            orient_comment,
            f"    IntDuplet({w_pt}, {h_pt}): PhoneLayoutConstants(",
            f"        isPortrait: {is_p},",
            f"        keyboardSize: CGSize(width: {fmt_num(c['keyboardWidth'])}, height: {fmt_num(c['keyboardAreaHeight'])}+{fmt_num(c['autoCompleteBarHeight'])}),",
            f"        buttonGapX: {fmt_num(c['buttonGapX'])},",
            f"        systemKeyWidth: {fmt_num(c['systemKeyWidth'])},",
            f"        shiftKeyWidth: {fmt_num(c['shiftKeyWidth'])},",
            f"        keyHeight: {fmt_num(c['keyHeight'])},",
            f"        autoCompleteBarHeight: {fmt_num(c['autoCompleteBarHeight'])},",
            f"        keyboardViewLeftRightInset: {fmt_num(c['keyboardViewLeftRightInset'])},",
            f"        keyboardSuperviewWidth: {fmt_num(c['keyboardSuperviewWidth'])}),",
        ]
    elif idiom == "padShort":
        lines = [
            orient_comment,
            f"    IntDuplet({w_pt}, {h_pt}): PadShortLayoutConstants(",
            f"        isPortrait: {is_p},",
            f"        keyboardWidth: {fmt_num(c['keyboardWidth'])},",
            f"        buttonGapX: {fmt_num(c['buttonGapX'])},",
            f"        rowGapY: {fmt_num(c['rowGapY'])},",
            f"        returnKeyWidth: {fmt_num(c['returnKeyWidth'])},",
            f"        rightShiftKeyWidth: {fmt_num(c['rightShiftKeyWidth'])},",
            f"        keyHeight: {fmt_num(c['keyHeight'])},",
            f"        autoCompleteBarHeight: {fmt_num(c['autoCompleteBarHeight'])},",
            f"        keyboardViewLeftRightInset: {fmt_num(c['keyboardViewLeftRightInset'])},",
            f"        keyboardViewBottomInset: {fmt_num(c['keyboardViewBottomInset'])},",
        ]
        if c.get("isAir"):
            lines.append(f"        keyboardSuperviewWidth: {fmt_num(c['keyboardSuperviewWidth'])},")
            lines.append("        isAir: true),")
        else:
            lines.append(f"        keyboardSuperviewWidth: {fmt_num(c['keyboardSuperviewWidth'])}),")
    elif idiom == "padFull4Rows":
        lines = [
            orient_comment,
            f"    IntDuplet({w_pt}, {h_pt}): PadFull4RowsLayoutConstants(",
            f"        isPortrait: {is_p},",
            f"        keyboardWidth: {fmt_num(c['keyboardWidth'])},",
            f"        keyboardViewLeftRightInset: {fmt_num(c['keyboardViewLeftRightInset'])},",
            f"        keyboardViewBottomInset: {fmt_num(c['keyboardViewBottomInset'])},",
            f"        keyboardSuperviewWidth: {fmt_num(c['keyboardSuperviewWidth'])},",
            f"        buttonGapX: {fmt_num(c['buttonGapX'])},",
            f"        rowGapY: {fmt_num(c['rowGapY'])},",
            f"        autoCompleteBarHeight: {fmt_num(c['autoCompleteBarHeight'])},",
            f"        keyHeight: {fmt_num(c['keyHeight'])},",
            f"        tabDeleteKeyWidth: {fmt_num(c['tabDeleteKeyWidth'])},",
            f"        capLockKeyWidth: {fmt_num(c['capLockKeyWidth'])},",
            f"        leftShiftKeyWidth: {fmt_num(c['leftShiftKeyWidth'])},",
            f"        smallSystemKeyWidth: {fmt_num(c['smallSystemKeyWidth'])},",
            f"        returnKeyWidth: {fmt_num(c['returnKeyWidth'])},",
            f"        rightShiftKeyWidth: {fmt_num(c['rightShiftKeyWidth'])},",
        ]
        if c.get("isAir"):
            lines.append(f"        largeSystemKeyWidth: {fmt_num(c['largeSystemKeyWidth'])},")
            lines.append("        isAir: true),")
        else:
            lines.append(f"        largeSystemKeyWidth: {fmt_num(c['largeSystemKeyWidth'])}),")
    elif idiom == "padFull5Rows":
        lines = [
            orient_comment,
            f"    IntDuplet({w_pt}, {h_pt}): PadFull5RowsLayoutConstants(",
            f"        isPortrait: {is_p},",
            f"        keyboardWidth: {fmt_num(c['keyboardWidth'])},",
            f"        keyboardViewLeftRightInset: {fmt_num(c['keyboardViewLeftRightInset'])},",
            f"        keyboardViewBottomInset: {fmt_num(c['keyboardViewBottomInset'])},",
            f"        keyboardSuperviewWidth: {fmt_num(c['keyboardSuperviewWidth'])},",
            f"        buttonGapX: {fmt_num(c['buttonGapX'])},",
            f"        rowGapY: {fmt_num(c['rowGapY'])},",
            f"        autoCompleteBarHeight: {fmt_num(c['autoCompleteBarHeight'])},",
            f"        keyHeight: {fmt_num(c['keyHeight'])},",
            f"        topRowKeyHeight: {fmt_num(c['topRowKeyHeight'])},",
            f"        tabKeyWidth: {fmt_num(c['tabKeyWidth'])},",
            f"        capLockKeyWidth: {fmt_num(c['capLockKeyWidth'])},",
            f"        leftShiftKeyWidth: {fmt_num(c['leftShiftKeyWidth'])},",
            f"        smallSystemKeyWidth: {fmt_num(c['smallSystemKeyWidth'])},",
            f"        deleteKeyWidth: {fmt_num(c['deleteKeyWidth'])},",
            f"        returnKeyWidth: {fmt_num(c['returnKeyWidth'])},",
            f"        rightShiftKeyWidth: {fmt_num(c['rightShiftKeyWidth'])},",
            f"        largeSystemKeyWidth: {fmt_num(c['largeSystemKeyWidth'])}),",
        ]
    return "\n".join(lines)


def ord_str(n):
    if 10 <= (n % 100) <= 20:
        suf = "th"
    else:
        suf = {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suf}"


def fmt_gen_range(gens):
    gens = sorted(set(gens))
    runs = []
    for g in gens:
        if runs and g == runs[-1][-1] + 1:
            runs[-1].append(g)
        else:
            runs.append([g])
    parts = []
    for run in runs:
        if len(run) == 1:
            parts.append(f"{ord_str(run[0])} gen")
        else:
            a, b = run[0], run[-1]
            a_str = ord_str(a) if a <= 3 else str(a)
            parts.append(f"{a_str}-{ord_str(b)} gen")
    return ", ".join(parts)


def parse_ipad_row(row):
    s = row["model"].replace("”", '"').replace("iPad Mini", "iPad mini")
    diag_col = row.get("diagonal_in", "").rstrip('"')
    diag_fallback = f'{diag_col}"' if diag_col else ""
    if s == "iPad Air":
        return ("iPad Air", 1, diag_fallback or '9.7"')
    if s == "iPad Air 2":
        return ("iPad Air", 2, diag_fallback or '9.7"')
    if s == "iPad mini":
        return ("iPad mini", 1, diag_fallback or '7.9"')
    m = re.match(r"^iPad mini (\d+)$", s)
    if m:
        return ("iPad mini", int(m.group(1)), diag_fallback or '7.9"')
    if s == "iPad 2":
        return ("iPad", 2, diag_fallback or '9.7"')
    m = re.match(r"^(iPad(?: Air| Pro| mini)?)\s+\(?(\d+)(?:st|nd|rd|th) gen(?:\s+([\d.]+\"))?\)?$", s)
    if m:
        fam, g, diag = m.group(1), int(m.group(2)), m.group(3)
        return (fam, g, diag or diag_fallback)
    return None


def parse_numbered_iphone(short):
    m = re.match(r"^(\d+)([cs]?)\s*(.*)$", short)
    gen_num = int(m.group(1))
    sub_gen = {"c": 2, "s": 1, "": 0}[m.group(2)]
    variant = {
        "": 0,
        "mini": 1,
        "Air": 2,
        "Plus": 3,
        "Pro": 4,
        "Pro Max": 5,
    }.get(m.group(3), 6)
    return (-gen_num, -sub_gen, variant)


def format_models_comment(device_rows):
    """Compact a list of device CSV rows sharing a dimension into LayoutConstants.swift comment style."""
    if not device_rows:
        return "<Device Model>"
    
    models = [r["model"] for r in device_rows]
    if all(m.startswith("iPad") for m in models):
        parsed = [parse_ipad_row(r) for r in device_rows]
        if all(p is not None for p in parsed):
            fam_order = []
            fam_diag_gens = {}
            fam_max_diag = {}
            for fam, g, diag in parsed:
                if fam not in fam_order:
                    fam_order.append(fam)
                fam_diag_gens.setdefault(fam, {}).setdefault(diag, []).append(g)
                d_val = float(diag.rstrip('"')) if diag.rstrip('"') else 0.0
                fam_max_diag[fam] = max(fam_max_diag.get(fam, 0.0), d_val)
            
            # Order larger-diagonal iPad families before smaller ones (e.g. 9.7" iPad before 7.9" iPad mini)
            fam_order.sort(key=lambda f: -fam_max_diag[f])
            out = []
            for fam in fam_order:
                diag_items = sorted(fam_diag_gens[fam].items(), key=lambda kv: min(kv[1]))
                inner = [f"{fmt_gen_range(gens)} {diag}".strip() for diag, gens in diag_items]
                out.append(f"{fam} ({', '.join(inner)})")
            return ", ".join(out)
    
    iphones = [r["model"] for r in device_rows if r["model"].startswith("iPhone ")]
    ipods = [r["model"] for r in device_rows if r["model"].startswith("iPod touch ")]
    others = [r["model"] for r in device_rows if not r["model"].startswith("iPhone ") and not r["model"].startswith("iPod touch ")]
    parts = []
    if iphones:
        se_gens = []
        numbered = []
        unnumbered = []
        for idx, m in enumerate(iphones):
            short = m[len("iPhone "):]
            short = {"5C": "5c", "5S": "5s"}.get(short, short)
            se_m = re.match(r"^SE (\d+)(?:st|nd|rd|th) gen$", short)
            if se_m:
                se_gens.append(int(se_m.group(1)))
            elif re.match(r"^\d+[cs]?(?:$| )", short) and not short.endswith("e"):
                numbered.append((idx, short))
            else:
                unnumbered.append((idx, short))
        
        # Keep intra-generation base-before-Pro order (e.g. '17, 17 Pro', '15 Plus, 15 Pro Max') while preserving newest-first generations
        numbered_sorted = [s for _, s in sorted(numbered, key=lambda x: parse_numbered_iphone(x[1]))]
        
        e_models = [s for _, s in unnumbered if re.match(r"^\d+e$", s)]
        rest_models = [s for _, s in unnumbered if not re.match(r"^\d+e$", s)]
        
        items = []
        items.extend(e_models)
        if se_gens:
            items.append(f"SE ({fmt_gen_range(se_gens)})")
        items.extend(numbered_sorted)
        items.extend(rest_models)
        parts.append("iPhone " + ", ".join(items))
    
    if ipods:
        pt_gens = []
        pt_other = []
        for m in ipods:
            pm = re.match(r"^iPod touch (\d+)(?:st|nd|rd|th) gen$", m)
            if pm:
                pt_gens.append(int(pm.group(1)))
            else:
                pt_other.append(m)
        if pt_gens:
            parts.append(f"iPod touch ({fmt_gen_range(pt_gens)})")
        parts.extend(pt_other)
    
    parts.extend(others)
    return ", ".join(parts)


def load_csv_registry(csv_path):
    with open(csv_path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def save_csv_registry(csv_path, rows):
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_FIELDNAMES, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def group_rows_by_dim(rows):
    by_dim = {}
    for row in rows:
        pair = parse_dim_str(row.get("size", ""))
        if pair:
            by_dim.setdefault(pair, []).append(row)
    return by_dim


def load_swift_duplets(swift_path):
    with open(swift_path, encoding="utf-8") as f:
        text = f.read()
    duplets = set()
    for m in re.finditer(r"IntDuplet\(\s*(\d+)\s*,\s*(\d+)\s*\)\s*:", text):
        duplets.add((int(m.group(1)), int(m.group(2))))
    return duplets


def update_swift_comment_for_dim(swift_text, pw, ph, new_comment):
    pattern = re.compile(
        rf"(    // )([^\n]+)(\n    // Portrait:\n    IntDuplet\({pw},\s*{ph}\):)"
    )
    return pattern.sub(rf"\g<1>{new_comment}\g<3>", swift_text, count=1)


def replace_swift_entry_for_dim(swift_text, w_pt, h_pt, new_entry_str):
    pattern = re.compile(
        rf"    // (?:Portrait|Landscape):(?:\n    //[^\n]*)*\n    IntDuplet\({w_pt},\s*{h_pt}\):.*?\n        [^\n]+\),",
        re.S,
    )
    new_text, count = pattern.subn(new_entry_str, swift_text, count=1)
    if count != 1:
        raise RuntimeError(f"Could not locate existing IntDuplet({w_pt}, {h_pt}) entry to replace in LayoutConstants.swift")
    return new_text


def infer_comment_for_dim(rows, pw, ph):
    parts = []
    dim_rows = group_rows_by_dim(rows).get((pw, ph), [])
    if dim_rows:
        parts.append(format_models_comment(dim_rows))
    for col, label in (("display_zoom", "Display Zoom"), ("more_space", "More Space")):
        mode_rows = [r for r in rows if parse_dim_str(r.get(col, "")) == (pw, ph)]
        if mode_rows:
            parts.append(f"{label}: {format_models_comment(mode_rows)}")
    return "; ".join(parts) if parts else "<Device Model>"


def insert_swift_layout_block(swift_text, comment_str, p_entry_str, l_entry_str, is_pad, is_mode_only=False):
    block = f"    // {comment_str}\n{p_entry_str}\n{l_entry_str}\n    \n"
    if not is_pad:
        if is_mode_only:
            m = re.search(r"    // [^\n]+\n    // Portrait:\n    IntDuplet\(\d+,\s*\d+\): Pad", swift_text)
            if not m:
                raise RuntimeError("Could not locate iPad section in LayoutConstants.swift")
            return swift_text[:m.start()] + block + swift_text[m.start():]
        anchor = "let layoutConstantsList: [IntDuplet: LayoutConstants] = [\n"
        idx = swift_text.find(anchor)
        if idx == -1:
            raise RuntimeError("Could not locate layoutConstantsList in LayoutConstants.swift")
        insert_pos = idx + len(anchor)
        return swift_text[:insert_pos] + block + swift_text[insert_pos:]
    else:
        if is_mode_only:
            anchor = "    // iPad floating mode\n"
            idx = swift_text.find(anchor)
            if idx == -1:
                raise RuntimeError("Could not locate iPad floating mode in LayoutConstants.swift")
            return swift_text[:idx] + block + swift_text[idx:]
        m = re.search(r"    // [^\n]+\n    // Portrait:\n    IntDuplet\(\d+,\s*\d+\): Pad", swift_text)
        if not m:
            raise RuntimeError("Could not locate iPad section in LayoutConstants.swift")
        return swift_text[:m.start()] + block + swift_text[m.start():]


def upsert_device_in_csv(rows, model, pw, ph, scale="", diagonal_in="", display_zoom=None, more_space=None):
    alias = MODEL_ALIASES.get(model)
    for r in rows:
        if r["model"] == model or (alias and r["model"] == alias):
            return rows, False
    def_dz, def_ms = VERIFIED_DISPLAY_MODES.get((pw, ph), ("", ""))
    new_row = {
        "model": model,
        "size": f"{pw}x{ph}",
        "scale": "" if scale is None else str(scale),
        "diagonal_in": str(diagonal_in).rstrip('"'),
        "display_zoom": def_dz if display_zoom is None else display_zoom,
        "more_space": def_ms if more_space is None else more_space,
    }
    return [new_row] + rows, True


def fetch_ios_resolution_devices():
    try:
        req = urllib.request.Request(IOS_RESOLUTION_URL, headers={"User-Agent": "Mozilla/5.0"})
        raw_html = urllib.request.urlopen(req, timeout=15).read().decode("utf-8", errors="replace")
    except Exception:
        raw_html = subprocess.check_output(["curl", "-sL", IOS_RESOLUTION_URL], text=True)
    
    m = re.search(r'<table[^>]*class="devices[^"]*"[^>]*>.*?<tbody>(.*?)</tbody>', raw_html, re.S)
    if not m:
        raise RuntimeError("Could not parse device table from ios-resolution.com")
    
    devices = []
    for tr_m in re.finditer(r"<tr[^>]*>(.*?)</tr>", m.group(1), re.S):
        tds = re.findall(r"<td[^>]*>(.*?)</td>", tr_m.group(1), re.S)
        vals = []
        for td in tds:
            td_clean = re.sub(r'<span[^>]*class="mobile only"[^>]*>.*?</span>', "", td, flags=re.S)
            td_clean = re.sub(r"<[^>]+>", "", td_clean)
            vals.append(html_mod.unescape(td_clean).strip())
        if len(vals) < 12 or vals[0] == "Apple Watch":
            continue
        w_pt, h_pt = int(vals[3]), int(vals[4])
        if (w_pt, h_pt) == (320, 480):
            continue
        pw, ph = min(w_pt, h_pt), max(w_pt, h_pt)
        if (pw, ph) in VERIFIED_DISPLAY_MODES:
            dz, ms = VERIFIED_DISPLAY_MODES[(pw, ph)]
        else:
            dz_pair = parse_dim_str(vals[5])
            ms_pair = parse_dim_str(vals[6])
            dz = f"{dz_pair[0]}x{dz_pair[1]}" if dz_pair else ""
            ms = f"{ms_pair[0]}x{ms_pair[1]}" if ms_pair else ""
        devices.append({
            "model": vals[2],
            "size": f"{pw}x{ph}",
            "scale": vals[10],
            "diagonal_in": vals[11].rstrip('"'),
            "display_zoom": dz,
            "more_space": ms,
        })
    return devices


def slugify_model_from_path(path):
    bn = os.path.basename(path)
    m = re.match(r"^Simulator Screenshot - (.+?) - \d{4}-", bn)
    raw = m.group(1) if m else ""
    if not raw:
        return ""
    slug = raw.lower().replace("inch", "").replace("generation", "gen")
    slug = re.sub(r"[^a-z0-9]+", "-", slug).strip("-")
    return slug


def cmd_measure(args):
    ios26_override = True if args.ios26 else (False if args.pre_ios26 else None)
    home_override = True if args.has_home_button else (False if args.no_home_button else None)
    
    results = []
    p_res = None
    if args.portrait:
        p_res = analyze_single_screenshot(args.portrait, args.scale, ios26_override, home_override, csv_path=args.csv, size_str=args.size)
        results.append(p_res)
    l_res = None
    if args.landscape:
        l_res = analyze_single_screenshot(args.landscape, args.scale, ios26_override, home_override, csv_path=args.csv, size_str=args.size)
        results.append(l_res)
    
    if not results:
        print("Error: provide at least --portrait or --landscape.", file=sys.stderr)
        sys.exit(1)
    
    for r in results:
        theme_str = "iOS 26+ (Liquid Glass)" if r["is_ios26"] else "Pre-iOS 26 (Legacy 1pt shadow)"
        orient_str = "Portrait" if r["is_portrait"] else "Landscape"
        scale_str = f"{r['scale_x']:.4g}x" if abs(r["scale_x"] - r["scale_y"]) < 1e-6 else f"({r['scale_x']:.5g}x, {r['scale_y']:.5g}x)"
        print(f"=== {orient_str}: {os.path.basename(r['path'])} ===")
        print(f"  Resolution : {r['w_px']}x{r['h_px']} px @{scale_str} -> ({r['w_pt']}, {r['h_pt']}) pt")
        print(f"  Idiom      : {r['idiom']} | Theme: {theme_str} | Home button: {r['has_home_button']}")
        print("  Raw measurements (pt):")
        for k, v in r["raw"].items():
            v_str = f"{v:.2f}" if isinstance(v, float) else str(v)
            print(f"    {k}: {v_str}")
        print()
    
    pw = min(results[0]["w_pt"], results[0]["h_pt"])
    ph = max(results[0]["w_pt"], results[0]["h_pt"])
    rows = load_csv_registry(args.csv)
    comment_title = args.comment if args.comment else infer_comment_for_dim(rows, pw, ph)
    
    print("=== Generated Swift Snippet for LayoutConstants.swift ===")
    print(f"    // {comment_title}")
    for r in results:
        print(format_swift_entry(r))
    
    if args.apply:
        if not (p_res and l_res):
            print("Error: --apply requires both --portrait and --landscape.", file=sys.stderr)
            sys.exit(1)
        swift_duplets = load_swift_duplets(args.swift)
        with open(args.swift, encoding="utf-8") as f:
            swift_text = f.read()
        if (pw, ph) in swift_duplets and (ph, pw) in swift_duplets:
            new_swift = replace_swift_entry_for_dim(swift_text, pw, ph, format_swift_entry(p_res))
            new_swift = replace_swift_entry_for_dim(new_swift, ph, pw, format_swift_entry(l_res))
            if args.comment:
                new_swift = update_swift_comment_for_dim(new_swift, pw, ph, comment_title)
            with open(args.swift, "w", encoding="utf-8") as f:
                f.write(new_swift)
            print(f"\nUpdated existing IntDuplet({pw}, {ph}) / IntDuplet({ph}, {pw}) in {args.swift}.")
        else:
            is_pad = p_res["idiom"] != "phone"
            is_mode_only = (pw, ph) not in group_rows_by_dim(rows)
            new_swift = insert_swift_layout_block(
                swift_text, comment_title, format_swift_entry(p_res), format_swift_entry(l_res), is_pad, is_mode_only=is_mode_only
            )
            with open(args.swift, "w", encoding="utf-8") as f:
                f.write(new_swift)
            print(f"\nInserted IntDuplet({pw}, {ph}) / IntDuplet({ph}, {pw}) into {args.swift}.")
        
        if not args.no_save_provenance:
            os.makedirs(args.provenance_dir, exist_ok=True)
            model_slug = slugify_model_from_path(args.portrait) or slugify_model_from_path(args.landscape)
            prefix = f"{pw}x{ph}-{model_slug}" if model_slug else f"{pw}x{ph}"
            for orient, src_path in (("portrait", args.portrait), ("landscape", args.landscape)):
                dst_path = os.path.join(args.provenance_dir, f"{prefix}-{orient}.png")
                if os.path.abspath(src_path) != os.path.abspath(dst_path):
                    shutil.copy2(src_path, dst_path)
            print(f"Saved provenance screenshots to {args.provenance_dir}/{prefix}-{{portrait,landscape}}.png.")


def cmd_add_device(args):
    size_pair = parse_dim_str(args.size)
    if not size_pair:
        print(f"Error: invalid --size '{args.size}'; expected format WxH (e.g. 402x874).", file=sys.stderr)
        sys.exit(1)
    pw, ph = size_pair
    rows = load_csv_registry(args.csv)
    swift_duplets = load_swift_duplets(args.swift)
    
    dz = None
    if args.display_zoom is not None:
        dz_pair = parse_dim_str(args.display_zoom)
        dz = f"{dz_pair[0]}x{dz_pair[1]}" if dz_pair else ""
    ms = None
    if args.more_space is not None:
        ms_pair = parse_dim_str(args.more_space)
        ms = f"{ms_pair[0]}x{ms_pair[1]}" if ms_pair else ""
    
    updated_rows, added = upsert_device_in_csv(rows, args.model, pw, ph, args.scale, args.diagonal or "", display_zoom=dz, more_space=ms)
    new_row = updated_rows[0] if added else next((r for r in updated_rows if r["model"] == args.model), None)
    touched_dims = [(pw, ph)]
    if new_row:
        for col in ("display_zoom", "more_space"):
            pair = parse_dim_str(new_row.get(col, ""))
            if pair and pair not in touched_dims:
                touched_dims.append(pair)
    
    has_existing = (pw, ph) in swift_duplets and (ph, pw) in swift_duplets
    existing_touched = [(w, h) for (w, h) in touched_dims if (w, h) in swift_duplets and (h, w) in swift_duplets]
    
    if has_existing:
        print(f"SHARED DIMENSION: ({pw}, {ph}) already exists in LayoutConstants.swift.")
    else:
        print(f"NEW DIMENSION: ({pw}, {ph}) is NOT in LayoutConstants.swift yet.")
    for (tw, th) in existing_touched:
        print(f"  Updated comment ({tw}x{th}): // {infer_comment_for_dim(updated_rows, tw, th)}")
    
    if args.apply:
        if added:
            save_csv_registry(args.csv, updated_rows)
            print(f"  Wrote {args.model} to {args.csv}.")
        if existing_touched:
            with open(args.swift, encoding="utf-8") as f:
                swift_text = f.read()
            new_swift = swift_text
            for (tw, th) in existing_touched:
                new_swift = update_swift_comment_for_dim(new_swift, tw, th, infer_comment_for_dim(updated_rows, tw, th))
            if new_swift != swift_text:
                with open(args.swift, "w", encoding="utf-8") as f:
                    f.write(new_swift)
                print(f"  Updated comment(s) in {args.swift}.")
    else:
        print("  (Dry run; pass --apply to write devices.csv" + (" and LayoutConstants.swift.)" if existing_touched else ".)"))
    
    if not has_existing:
        print("  Next step: capture Portrait & Landscape built-in English (US) keyboard screenshots, then run:")
        print(f"  python3 docs/layout-constants/measure_layout.py measure --portrait <P.png> --landscape <L.png> --size {pw}x{ph} --apply")


def cmd_sync_web(args):
    web_devices = fetch_ios_resolution_devices()
    rows = load_csv_registry(args.csv)
    swift_duplets = load_swift_duplets(args.swift)
    
    known_names = set()
    for r in rows:
        known_names.add(r["model"])
        if r["model"] in MODEL_ALIASES:
            known_names.add(MODEL_ALIASES[r["model"]])
    
    new_shared = []
    new_unmeasured = []
    for wd in web_devices:
        if wd["model"] in known_names:
            continue
        pw, ph = parse_dim_str(wd["size"])
        if (pw, ph) in swift_duplets and (ph, pw) in swift_duplets:
            new_shared.append(wd)
        else:
            new_unmeasured.append(wd)
    
    if not new_shared and not new_unmeasured:
        print("Up to date with ios-resolution.com: no new iOS/iPadOS devices found.")
        return
    
    if new_shared:
        print(f"Found {len(new_shared)} new device(s) sharing existing measured dimensions:")
        # Prepend in reverse so newest ends up at top of CSV
        for wd in reversed(new_shared):
            pw, ph = parse_dim_str(wd["size"])
            rows, _ = upsert_device_in_csv(
                rows, wd["model"], pw, ph, wd["scale"], wd["diagonal_in"],
                display_zoom=wd["display_zoom"], more_space=wd["more_space"]
            )
        touched_dims = set()
        for wd in new_shared:
            pw, ph = parse_dim_str(wd["size"])
            touched_dims.add((pw, ph))
            for col in ("display_zoom", "more_space"):
                pair = parse_dim_str(wd.get(col, ""))
                if pair and pair in swift_duplets and (pair[1], pair[0]) in swift_duplets:
                    touched_dims.add(pair)
            print(f"  + {wd['model']} ({pw}x{ph} @{wd['scale']}x, {wd['diagonal_in']}\") -> // {infer_comment_for_dim(rows, pw, ph)}")
        
        if args.apply:
            save_csv_registry(args.csv, rows)
            with open(args.swift, encoding="utf-8") as f:
                swift_text = f.read()
            for (tw, th) in sorted(touched_dims):
                swift_text = update_swift_comment_for_dim(swift_text, tw, th, infer_comment_for_dim(rows, tw, th))
            with open(args.swift, "w", encoding="utf-8") as f:
                f.write(swift_text)
            print("  Applied updates to devices.csv and LayoutConstants.swift.")
        else:
            print("  (Dry run; pass --apply to update devices.csv and LayoutConstants.swift comments.)")
    
    if new_unmeasured:
        print(f"\nFound {len(new_unmeasured)} new device(s) with UNMEASURED screen dimensions (simulator measurement required):")
        for wd in new_unmeasured:
            print(f"  ! {wd['model']}: {wd['size']} pt @{wd['scale']}x ({wd['diagonal_in']}\")")


def cmd_update_comments(args):
    rows = load_csv_registry(args.csv)
    with open(args.swift, encoding="utf-8") as f:
        swift_text = f.read()
    
    new_swift = swift_text
    changes = 0
    pattern = re.compile(r"    // ([^\n]+)\n    // Portrait:\n    IntDuplet\((\d+),\s*(\d+)\):")
    for m in pattern.finditer(swift_text):
        cur_comment, pw, ph = m.group(1).strip(), int(m.group(2)), int(m.group(3))
        gen_comment = infer_comment_for_dim(rows, pw, ph)
        if gen_comment == "<Device Model>":
            continue
        if cur_comment != gen_comment:
            changes += 1
            print(f"  ({pw}x{ph}):")
            print(f"    - // {cur_comment}")
            print(f"    + // {gen_comment}")
            new_swift = update_swift_comment_for_dim(new_swift, pw, ph, gen_comment)
    
    if changes == 0:
        print("All device comments in LayoutConstants.swift match devices.csv.")
    elif args.apply:
        with open(args.swift, "w", encoding="utf-8") as f:
            f.write(new_swift)
        print(f"Applied {changes} comment update(s) to {args.swift}.")
    else:
        print(f"({changes} difference(s) found; pass --apply to write LayoutConstants.swift.)")


def cmd_overlay(args):
    sys_im = Image.open(args.system).convert("RGB")
    app_im = Image.open(args.app).convert("RGB")
    if sys_im.size != app_im.size:
        print(f"Error: dimension mismatch: system={sys_im.size} vs app={app_im.size}", file=sys.stderr)
        sys.exit(1)
    
    sys_arr = np.array(sys_im, dtype=float)
    app_arr = np.array(app_im, dtype=float)
    alpha = args.alpha
    blended = (1.0 - alpha) * sys_arr + alpha * app_arr
    
    if args.highlight_diff:
        diff = np.max(np.abs(sys_arr - app_arr), axis=2)
        mask = diff > 35.0
        blended[mask, 0] = np.clip(blended[mask, 0] * 0.6 + 255 * 0.4, 0, 255)
        blended[mask, 1] = blended[mask, 1] * 0.6
    
    out_im = Image.fromarray(np.clip(blended, 0, 255).astype(np.uint8))
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    out_im.save(args.out)
    print(f"Saved overlay image to {args.out}")
    
    sys_res = analyze_single_screenshot(args.system, args.scale, csv_path=args.csv, size_str=args.size)
    app_res = analyze_single_screenshot(args.app, args.scale, csv_path=args.csv, size_str=args.size)
    scale_str = f"{sys_res['scale_x']:.4g}x" if abs(sys_res["scale_x"] - sys_res["scale_y"]) < 1e-6 else f"({sys_res['scale_x']:.5g}x, {sys_res['scale_y']:.5g}x)"
    print(f"Row alignment deltas (Cantoboard - System, @{scale_str}, in pt):")
    for idx, ((s_yt, s_yb), (a_yt, a_yb)) in enumerate(zip(sys_res["rows_v_pt"], app_res["rows_v_pt"])):
        s_xl, s_xr = sys_res["rows_h_pt"][idx][0][0], sys_res["rows_h_pt"][idx][-1][1]
        a_xl, a_xr = app_res["rows_h_pt"][idx][0][0], app_res["rows_h_pt"][idx][-1][1]
        print(f"  Row {idx + 1}: dTop={a_yt - s_yt:+.2f}pt, dBot={a_yb - s_yb:+.2f}pt, dLeft={a_xl - s_xl:+.2f}pt, dRight={a_xr - s_xr:+.2f}pt")


def cmd_check(args):
    rows = load_csv_registry(args.csv)
    swift_duplets = load_swift_duplets(args.swift)
    by_dim = group_rows_by_dim(rows)
    
    unmeasured = []
    measured_csv_duplets = set()
    for (pw, ph), dim_rows in by_dim.items():
        measured_csv_duplets.add((pw, ph))
        measured_csv_duplets.add((ph, pw))
        has_p = (pw, ph) in swift_duplets
        has_l = (ph, pw) in swift_duplets
        if not has_p or not has_l:
            for r in dim_rows:
                unmeasured.append((r["model"], pw, ph, has_p, has_l))
    
    mode_duplets = set()
    unmeasured_modes = set()
    for r in rows:
        for col in ("display_zoom", "more_space"):
            pair = parse_dim_str(r.get(col, ""))
            if not pair:
                continue
            pw, ph = pair
            mode_duplets.add((pw, ph))
            mode_duplets.add((ph, pw))
            if (pw, ph) not in swift_duplets or (ph, pw) not in swift_duplets:
                unmeasured_modes.add((col, pw, ph))
    
    extra_in_swift = sorted(swift_duplets - measured_csv_duplets - mode_duplets - SPECIAL_SWIFT_DUPLETS)
    if unmeasured or extra_in_swift:
        for model, pw, ph, hp, hl in unmeasured:
            print(f"Unmeasured device in devices.csv: {model} ({pw}x{ph}) portrait={hp} landscape={hl}", file=sys.stderr)
        if extra_in_swift:
            print(f"In LayoutConstants.swift but no matching device in devices.csv: {extra_in_swift}", file=sys.stderr)
        sys.exit(1)
    
    print(f"Registry sync OK: {len(rows)} devices across {len(by_dim)} hardware dimensions ({len(swift_duplets)} total IntDuplets) match LayoutConstants.swift.")
    if unmeasured_modes:
        mode_list = ", ".join(f"{pw}x{ph} ({col})" for col, pw, ph in sorted(unmeasured_modes))
        print(f"Note: {len(unmeasured_modes)} Display Zoom / More Space dimension(s) not yet in LayoutConstants.swift: {mode_list}")
    
    if args.list_groups:
        all_dims = sorted({(min(a, b), max(a, b)) for (a, b) in swift_duplets - SPECIAL_SWIFT_DUPLETS})
        for (pw, ph) in all_dims:
            print(f"  ({pw}, {ph}): // {infer_comment_for_dim(rows, pw, ph)}")
    
    if args.size is not None:
        size_pair = parse_dim_str(args.size)
        if not size_pair:
            print(f"Error: invalid --size '{args.size}'; expected format WxH (e.g. 402x874).", file=sys.stderr)
            sys.exit(1)
        w_pt = size_pair[0] // args.scale if args.in_pixels else size_pair[0]
        h_pt = size_pair[1] // args.scale if args.in_pixels else size_pair[1]
        pw, ph = (min(w_pt, h_pt), max(w_pt, h_pt))
        if (pw, ph) in swift_duplets and (ph, pw) in swift_duplets:
            print(f"MATCH FOUND: IntDuplet({pw}, {ph}) / IntDuplet({ph}, {pw}) already exists in LayoutConstants.swift!")
            print(f"  Current comment: // {infer_comment_for_dim(rows, pw, ph)}")
            print(f"  Action: Run `add-device --model ... --size {pw}x{ph} --apply` (no simulator measurement needed).")
            return
        print(f"NO MATCH: ({pw}, {ph}) pt is a new screen dimension. Capture simulator screenshots and run `measure --size {pw}x{ph} --apply`.")


def cmd_verify(args):
    swift_duplets = load_swift_duplets(args.swift)
    expected_dims = sorted({(min(a, b), max(a, b)) for (a, b) in swift_duplets - SPECIAL_SWIFT_DUPLETS})
    
    if not os.path.isdir(args.provenance_dir):
        print(f"Error: provenance directory not found: {args.provenance_dir}", file=sys.stderr)
        sys.exit(1)
    
    fn_re = re.compile(r"^(\d+)x(\d+)(?:-(.+))?-(portrait|landscape)\.png$")
    pngs = sorted(glob.glob(os.path.join(args.provenance_dir, "*.png")))
    covered = {}
    failures = 0
    expected_counts = {
        "phone": (10, 9, 9),
        "padShort": (11, 10, 11, 6),
        "padFull4Rows": (12, 11, 11, 6),
        "padFull5Rows": (14, 14, 13, 12, 6),
    }
    
    for p in pngs:
        bn = os.path.basename(p)
        m = fn_re.match(bn)
        if not m:
            print(f"  [WARN] Non-canonical filename: {bn}")
            continue
        pw, ph, orient = int(m.group(1)), int(m.group(2)), m.group(4)
        dim = (min(pw, ph), max(pw, ph))
        covered.setdefault(dim, set()).add(orient)
        try:
            r = analyze_single_screenshot(p, size_str=f"{dim[0]}x{dim[1]}", csv_path=args.csv)
            counts = tuple(len(x) for x in r["rows_h_pt"])
            exp = expected_counts[r["idiom"]]
            ok_counts = (counts[:len(exp)] == exp)
            if not ok_counts:
                failures += 1
                print(f"  [FAIL] {bn:36s} {r['idiom']:12s} unexpected row counts={list(counts)} (expected {list(exp)}...)")
            elif args.verbose:
                theme = "ios26" if r["is_ios26"] else "pre26"
                print(f"  [OK  ] {bn:36s} {r['idiom']:12s} ({theme}) counts={list(counts)}")
        except Exception as e:
            failures += 1
            print(f"  [FAIL] {bn:36s} -> {e}")
    
    full_dims = [d for d in expected_dims if covered.get(d) == {"portrait", "landscape"}]
    missing_dims = [d for d in expected_dims if covered.get(d) != {"portrait", "landscape"}]
    print(f"Provenance verification: {len(pngs)} PNG(s) checked, {failures} failure(s), {len(full_dims)}/{len(expected_dims)} dimensions covered (P+L).")
    if missing_dims:
        miss_str = ", ".join(f"{w}x{h}" for w, h in missing_dims)
        print(f"Missing P+L provenance for {len(missing_dims)} dimension(s): {miss_str}")
    if failures > 0:
        sys.exit(1)


def main():
    parser = argparse.ArgumentParser(description="Automate iOS/iPadOS keyboard layout constant measurement, device registry sync, and overlay checks.")
    sub = parser.add_subparsers(dest="cmd", required=True)
    
    p_check = sub.add_parser("check", help="Verify devices.csv sync with LayoutConstants.swift and look up a screen dimension.")
    p_check.add_argument("--csv", default=DEFAULT_CSV_PATH)
    p_check.add_argument("--swift", default=DEFAULT_SWIFT_PATH)
    p_check.add_argument("--size", help="Screen size as WxH (points by default, or pixels with --in-pixels).")
    p_check.add_argument("--in-pixels", action="store_true", help="Interpret --size as pixels and divide by --scale.")
    p_check.add_argument("--scale", type=int, default=3, help="Scale factor when --in-pixels is set (default: 3).")
    p_check.add_argument("--list-groups", action="store_true", help="Print formatted LayoutConstants.swift comments for all dimensions.")
    p_check.set_defaults(func=cmd_check)
    
    p_add = sub.add_parser("add-device", help="Register a device in devices.csv and update its LayoutConstants.swift comment(s) if the dimension already exists.")
    p_add.add_argument("--csv", default=DEFAULT_CSV_PATH)
    p_add.add_argument("--swift", default=DEFAULT_SWIFT_PATH)
    p_add.add_argument("--model", required=True, help='Device model name (e.g. "iPhone 18 Pro").')
    p_add.add_argument("--size", required=True, help="Logical screen size in points as WxH (e.g. 402x874).")
    p_add.add_argument("--scale", type=int, choices=[1, 2, 3], help="Optional nominal display scale factor (used as fallback if CoreSimulator profiles are unavailable).")
    p_add.add_argument("--diagonal", default="", help='Screen diagonal in inches (e.g. "6.3" or "11").')
    p_add.add_argument("--display-zoom", help="Optional Display Zoom logical size as WxH (auto-filled for known base dimensions).")
    p_add.add_argument("--more-space", help="Optional More Space logical size as WxH (auto-filled for known base dimensions).")
    p_add.add_argument("--apply", action="store_true", help="Write changes to devices.csv (and LayoutConstants.swift comments if dimension exists).")
    p_add.set_defaults(func=cmd_add_device)
    
    p_sync = sub.add_parser("sync-web", help="Fetch ios-resolution.com, auto-add shared-dimension devices, and report new dimensions.")
    p_sync.add_argument("--csv", default=DEFAULT_CSV_PATH)
    p_sync.add_argument("--swift", default=DEFAULT_SWIFT_PATH)
    p_sync.add_argument("--apply", action="store_true", help="Write shared-dimension updates to devices.csv and LayoutConstants.swift.")
    p_sync.set_defaults(func=cmd_sync_web)
    
    p_ucomm = sub.add_parser("update-comments", help="Regenerate device comments in LayoutConstants.swift from devices.csv.")
    p_ucomm.add_argument("--csv", default=DEFAULT_CSV_PATH)
    p_ucomm.add_argument("--swift", default=DEFAULT_SWIFT_PATH)
    p_ucomm.add_argument("--apply", action="store_true", help="Write updated comments to LayoutConstants.swift.")
    p_ucomm.set_defaults(func=cmd_update_comments)
    
    p_meas = sub.add_parser("measure", help="Measure layout constants from built-in English (US) keyboard screenshots and update LayoutConstants.swift.")
    p_meas.add_argument("--csv", default=DEFAULT_CSV_PATH)
    p_meas.add_argument("--swift", default=DEFAULT_SWIFT_PATH)
    p_meas.add_argument("--portrait", help="Path to portrait built-in English (US) keyboard screenshot.")
    p_meas.add_argument("--landscape", help="Path to landscape built-in English (US) keyboard screenshot.")
    p_meas_scale = p_meas.add_mutually_exclusive_group()
    p_meas_scale.add_argument("--size", help="Target UIKit logical size in points as WxH (e.g. 320x693 or 1200x1600); computes separate scale_x and scale_y.")
    p_meas_scale.add_argument("--scale", type=float, help="Fallback uniform pixels-per-point ratio when logical size is unknown (auto-inferred if omitted).")
    p_meas.add_argument("--comment", help="Override the // header comment in LayoutConstants.swift (auto-derived from devices.csv if omitted).")
    p_meas.add_argument("--ios26", action="store_true", help="Force iOS 26+ (Liquid Glass) measurement rules.")
    p_meas.add_argument("--pre-ios26", action="store_true", help="Force pre-iOS 26 (legacy 1pt key shadow) measurement rules.")
    p_meas.add_argument("--has-home-button", action="store_true", help="Force physical Home button inset rules.")
    p_meas.add_argument("--no-home-button", action="store_true", help="Force non-Home-button (home indicator) inset rules.")
    p_meas.add_argument("--apply", action="store_true", help="Insert or update IntDuplet entries in LayoutConstants.swift (does not modify devices.csv).")
    p_meas.add_argument("--provenance-dir", default=DEFAULT_PROVENANCE_DIR, help="Directory to save canonical provenance PNGs on --apply.")
    p_meas.add_argument("--no-save-provenance", action="store_true", help="Skip copying screenshots to provenance/ on --apply.")
    p_meas.set_defaults(func=cmd_measure)
    
    p_ver = sub.add_parser("verify", help="Run the detector across all canonical provenance/ screenshots and report dimension coverage.")
    p_ver.add_argument("--csv", default=DEFAULT_CSV_PATH)
    p_ver.add_argument("--swift", default=DEFAULT_SWIFT_PATH)
    p_ver.add_argument("--provenance-dir", default=DEFAULT_PROVENANCE_DIR)
    p_ver.add_argument("--verbose", action="store_true", help="Print per-file OK lines.")
    p_ver.set_defaults(func=cmd_verify)
    
    p_ov = sub.add_parser("overlay", help="Overlay Cantoboard screenshot onto built-in keyboard screenshot and check alignment.")
    p_ov.add_argument("--csv", default=DEFAULT_CSV_PATH)
    p_ov.add_argument("--system", required=True, help="Path to built-in system keyboard screenshot.")
    p_ov.add_argument("--app", required=True, help="Path to Cantoboard screenshot.")
    p_ov.add_argument("--out", required=True, help="Output PNG path for blended overlay.")
    p_ov_scale = p_ov.add_mutually_exclusive_group()
    p_ov_scale.add_argument("--size", help="Target UIKit logical size in points as WxH (e.g. 320x693 or 1200x1600).")
    p_ov_scale.add_argument("--scale", type=float, help="Fallback uniform pixels-per-point ratio (auto-inferred if omitted).")
    p_ov.add_argument("--alpha", type=float, default=0.5, help="Blend weight for Cantoboard screenshot (default: 0.5).")
    p_ov.add_argument("--highlight-diff", action="store_true", help="Tint pixels with large color differences.")
    p_ov.set_defaults(func=cmd_overlay)
    
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
