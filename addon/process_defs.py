# SPDX-License-Identifier: GPL-3.0-or-later
"""Pure-Python 3D mesh post-processing catalog specs and payload builder (zero ``bpy`` deps)."""

from __future__ import annotations

import re
import threading
from collections.abc import Mapping, Sequence
from typing import Any

from .api_validation import ArcKepValidationError, validate_process_source

_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")

PROCESS_ENGINE_ITEMS: tuple[tuple[str, str, str], ...] = (
    ("tripo", "Tripo v3 (+ Meshy)", "Direct Tripo v3 post-processing & Meshy 7/N1 retexturing"),
    ("hunyuan", "Hunyuan 3D Tools", "Tencent Hunyuan 3D tools over GLB (retopo, UV, segment, texture, rig, convert)"),
)
PROCESS_ENGINES = frozenset(item[0] for item in PROCESS_ENGINE_ITEMS)

PROCESS_OP_ITEMS: tuple[tuple[str, str, str], ...] = (
    ("texture", "AI Retexture", "PBR retexture up to 8K (Tripo v3.5, Meshy 7, Meshy N1, Hunyuan)"),
    ("decimate", "Retopology / Decimate", "Polygon reduction with Triangle or Quad topology"),
    ("uv", "Smart UV Unwrap", "Unwrap UV islands and bake textures"),
    ("segment", "Mesh Segmentation", "Split mesh into semantic parts in a collection"),
    ("smartsegment", "Smart Segment", "Granular model or image segmentation with optional hint"),
    ("complete", "Complete Parts", "Close open geometry on segmented Tripo parts"),
    ("rig", "Auto-Rig", "Build biped/quadruped/creature skeleton (GLB / FBX)"),
    ("retarget", "Retarget Animations", "Apply 1..5 animation presets to a rigged Tripo job"),
    ("rig_and_retarget", "Rig & Retarget", "One-step skeleton rigging and animation retargeting"),
    ("convert", "Convert Format", "Server-side conversion (FBX, USDZ, OBJ, STL, 3MF, MP4, GIF)"),
)
PROCESS_OP_IDS = frozenset(item[0] for item in PROCESS_OP_ITEMS)

HUNYUAN_TOOL_OP_ITEMS: tuple[tuple[str, str, str], ...] = (
    ("texture", "AI Retexture (Hunyuan)", "Prompt (+PBR) or single style photo retexture over GLB"),
    ("decimate", "Smart Retopo (Hunyuan)", "Triangle or Quadrilateral smart topology (high/medium/low)"),
    ("uv", "UV Unwrap (Hunyuan)", "UV unwrap for low-poly GLB (<30k faces)"),
    ("segment", "Part Segmentation (Hunyuan)", "Split GLB up to 1.5M faces into separate scene nodes"),
    ("rig", "Auto-Rig & Motion (Hunyuan)", "Rig skeleton with optional motion clip 0..48 (<=60 MB GLB)"),
    ("convert", "Convert / Turntable (Hunyuan)", "Convert GLB to FBX, USDZ, STL, MP4, or GIF"),
)
HUNYUAN_TOOL_OP_IDS = frozenset(item[0] for item in HUNYUAN_TOOL_OP_ITEMS)
_OP_INDEX = {it[0]: idx for idx, it in enumerate(PROCESS_OP_ITEMS)}
_PROCESS_OP_ENUM_TRI = tuple((it[0], it[1], it[2], _OP_INDEX[it[0]]) for it in PROCESS_OP_ITEMS)
_PROCESS_OP_ENUM_HY = tuple((it[0], it[1], it[2], _OP_INDEX[it[0]]) for it in HUNYUAN_TOOL_OP_ITEMS)

TEXTURE_MODEL_ITEMS: tuple[tuple[str, str, str], ...] = (
    ("tripo", "Tripo v3.5 Texture", "Text/image PBR retexture"),
    ("meshy-v7-retexture", "Meshy 7 Retexture (2K–8K)", "Text or 1 image retexture up to 8K (<=30 MiB)"),
    ("meshy-n1-retexture", "Meshy N1 Style Retexture", "1–4 style images retexture (<=30 MiB)"),
)
_TEX_LOCK = threading.Lock()
_TEX_ENUM_IDS: dict[str, int] = {it[0]: idx for idx, it in enumerate(TEXTURE_MODEL_ITEMS)}
_DEFAULT_TEX_ENUM = tuple((it[0], it[1], it[2], _TEX_ENUM_IDS[it[0]]) for it in TEXTURE_MODEL_ITEMS)
_CURRENT_TEX_ENUM: tuple[tuple[str, str, str, int], ...] = _DEFAULT_TEX_ENUM
_TEX_ENUM_HISTORY: list[tuple[tuple[str, str, str, int], ...]] = [_DEFAULT_TEX_ENUM]


def get_process_op_enum_items(engine: str = "tripo") -> tuple[tuple[str, str, str, int], ...]:
    """Return GC-safe EnumProperty items for the selected post-processing engine."""
    return _PROCESS_OP_ENUM_HY if engine == "hunyuan" else _PROCESS_OP_ENUM_TRI


def get_texture_model_enum_items() -> tuple[tuple[str, str, str, int], ...]:
    """Return GC-safe EnumProperty items for ``texture_model`` (including live retexture models)."""
    with _TEX_LOCK:
        return _CURRENT_TEX_ENUM


def sync_live_texture_models(entries: Sequence[tuple[str, str, str]]) -> None:
    """Update live ``texture_model`` EnumProperty items while retaining GC references."""
    global _CURRENT_TEX_ENUM
    seen: set[str] = set()
    merged: list[tuple[str, str, str]] = [("tripo", "Tripo v3.5 Texture", "Text/image PBR retexture")]
    seen.add("tripo")
    for mid, name, desc in entries:
        if mid and mid not in seen:
            seen.add(mid)
            merged.append((mid, name or mid, desc or name or mid))
    if len(merged) == 1:
        merged = list(TEXTURE_MODEL_ITEMS)
    with _TEX_LOCK:
        items_out: list[tuple[str, str, str, int]] = []
        for mid, label, desc in merged:
            num = _TEX_ENUM_IDS.setdefault(mid, len(_TEX_ENUM_IDS))
            items_out.append((mid, label, desc, num))
        enum_tuple = tuple(items_out)
        _TEX_ENUM_HISTORY.append(enum_tuple)
        _CURRENT_TEX_ENUM = enum_tuple


def reset_live_texture_models() -> None:
    global _CURRENT_TEX_ENUM
    with _TEX_LOCK:
        _CURRENT_TEX_ENUM = _DEFAULT_TEX_ENUM


MESHY_TEX_RES_ITEMS = (("2k", "2K", "2048px"), ("4k", "4K", "4096px"), ("8k", "8K", "8192px"))
DECIMATE_MODEL_ITEMS = (
    ("v2.0", "Tripo v2.0", "Up to 500K faces"),
    ("v3.0", "Tripo v3.0", "Up to 20K faces + Smart UV"),
    ("v1.0", "Tripo v1.0", "Legacy decimation"),
)
HUNYUAN_POLYGON_TYPE_ITEMS = (
    ("triangle", "Triangle", "Triangle topology"),
    ("quadrilateral", "Quadrilateral", "Quad topology"),
)
HUNYUAN_FACE_LEVEL_ITEMS = (
    ("high", "High", "High polygon density"),
    ("medium", "Medium", "Balanced polygon density"),
    ("low", "Low", "Low polygon density"),
)
HUNYUAN_CONVERT_FORMAT_ITEMS = tuple((f, f, f) for f in ("FBX", "USDZ", "STL", "MP4", "GIF"))
ORIENTATION_AXIS_ITEMS = (("+x", "+X", "+X"), ("-x", "-X", "-X"), ("+y", "+Y", "+Y"), ("-y", "-Y", "-Y"))
SEG_GRANULARITY_ITEMS = (
    ("simple", "Simple", "Few major parts"),
    ("balanced", "Balanced", "Balanced part count"),
    ("detailed", "Detailed", "Fine semantic parts"),
)
SMART_SEG_TYPE_ITEMS = (("model", "3D Mesh (.glb)", "Segment 3D mesh"), ("image", "2D Image", "Segment image"))
SMART_GRANULARITY_ITEMS = (("coarse", "Coarse", "Coarse"), ("medium", "Medium", "Medium"), ("fine", "Fine", "Fine"))
COMPLETION_MODE_ITEMS = (("ai_completion", "AI Completion", "AI fill"), ("quick_cap", "Quick Cap", "Fast planar cap"))
RIG_MODEL_ITEMS = (
    ("v3.0-20260909", "Rig v3.0", "Latest biped & creature rig"),
    ("v2.5-20260210", "Rig v2.5", "Stable v2.5 rig"),
    ("v1.0-20240301", "Rig v1.0", "Legacy biped rig"),
)
RIG_TYPE_ITEMS = tuple(
    (r, r.title(), r)
    for r in ("biped", "quadruped", "hexapod", "octopod", "avian", "serpentine", "aquatic", "others")
)
RIG_SPEC_ITEMS = tuple(
    (s, s.upper() if len(s) <= 3 else s.title(), s)
    for s in ("tripo", "mixamo", "unity", "unreal", "vrm", "actorcore")
)
RIG_OUT_FORMAT_ITEMS = (("glb", "GLB", "glTF Binary"), ("fbx", "FBX", "Autodesk FBX"))
CONVERT_FORMAT_ITEMS = tuple((f, f, f) for f in ("FBX", "GLTF", "USDZ", "OBJ", "STL", "3MF"))
FBX_PRESET_ITEMS = (
    ("blender", "Blender", "Blender axis & scale preset"),
    ("3dsmax", "3ds Max", "3ds Max preset"),
    ("mixamo", "Mixamo", "Mixamo preset"),
    ("bake_scale", "Bake Scale", "Bake scale"),
)
PRINT_FORMAT_ITEMS = (("stl", "Binary STL", "Standard slicer STL"), ("3mf", "3MF (mm)", "3MF archive in millimeters"))
PRINT_SCALE_AXIS_ITEMS = (
    ("max", "Longest Axis", "Scale longest dimension"),
    ("height", "Height", "Scale Z/Y height"),
    ("width", "Width", "Scale X width"),
    ("depth", "Depth", "Scale depth"),
)


def _err(msg: str) -> ArcKepValidationError:
    return ArcKepValidationError(400, "INVALID_PARAMETER", msg)


def check_bare_upload_key(ref: str | None, field: str) -> str | None:
    if ref is None:
        return None
    val = str(ref).strip()
    if not val:
        return None
    if val.startswith(("http://", "https://")):
        raise _err(f"{field} must be a bare upload 'key' from POST /uploads, never an HTTP URL.")
    return val


def clean_upload_key_list(refs: Sequence[str] | None, field: str) -> list[str] | None:
    """Validate a compacted non-empty list of bare keys (for Meshy / Rodin / Hunyuan 3.6)."""
    if refs is None or len(refs) == 0:
        return None
    cleaned: list[str] = []
    for raw in refs:
        val = check_bare_upload_key(raw, field)
        if not val:
            raise _err(f"{field} must not contain empty string slots for this model.")
        cleaned.append(val)
    return cleaned


def normalize_positional_tripo_urls(
    refs: Sequence[str] | None, *, require_front: bool, min_filled: int
) -> list[str] | None:
    """Validate positional Tripo 4-view ``[front, left, back, right]`` preserving ``""`` slots."""
    if refs is None or len(refs) == 0:
        return None
    if len(refs) > 4:
        raise _err("Tripo image_urls supports at most 4 positional view slots.")
    slots = [check_bare_upload_key(r, "image_urls") or "" for r in refs]
    filled = sum(1 for s in slots if s)
    if filled == 0:
        return None
    if filled < min_filled:
        raise _err(f"Tripo image_urls requires at least {min_filled} non-empty view(s).")
    if require_front and not slots[0]:
        raise _err("Tripo multiview image_urls requires Front view in slot 0 (image_urls[0]).")
    return slots


def _sanitize_extra_opts(dst: dict[str, Any], opts: Mapping[str, Any], skip: frozenset[str]) -> None:
    for k, v in opts.items():
        if k in skip or v is None:
            continue
        if k.endswith("_url") and isinstance(v, str):
            val = check_bare_upload_key(v, k)
            if val:
                dst[k] = val
        elif k.endswith("_urls") and isinstance(v, Sequence) and not isinstance(v, (str, bytes)):
            vals = clean_upload_key_list([str(x) for x in v], k)
            if vals:
                dst[k] = vals
        else:
            dst[k] = v


def build_process_payload(operation: str, *, allow_unknown_operation: bool = True, **opts: Any) -> dict[str, Any]:
    """Build a clean ``/models3d/process/{estimate,generations}`` payload (Tripo & Hunyuan engines)."""
    operation = (operation or "").strip()
    engine = str(opts.get("engine") or "tripo").strip()
    if engine not in PROCESS_ENGINES and (not allow_unknown_operation or not _SLUG_RE.fullmatch(engine)):
        raise _err(f"Unsupported process engine {engine!r}.")

    src_id = opts.get("source_job_id")
    job_id = int(src_id) if src_id not in (None, 0, False, "") else None
    model_url = check_bare_upload_key(opts.get("model_url"), "model_url")
    image_url = check_bare_upload_key(opts.get("image_url"), "image_url")
    raw_urls = opts.get("image_urls")
    if image_url and raw_urls:
        raise _err("Provide either image_url or image_urls, not both.")

    if engine == "hunyuan":
        if operation not in HUNYUAN_TOOL_OP_IDS:
            raise _err(f"Unsupported Hunyuan 3D tool operation {operation!r}.")
        if raw_urls:
            raise _err("Hunyuan 3D tools accept at most one reference image via image_url.")
        if model_url and "." in model_url.rsplit("/", 1)[-1] and not model_url.lower().endswith(".glb"):
            raise _err("Hunyuan 3D tools require a binary .glb mesh.")
        payload: dict[str, Any] = {"engine": "hunyuan", "operation": operation}
        if job_id is not None:
            payload["source_job_id"] = job_id
        if model_url:
            payload["model_url"] = model_url
        validate_process_source(payload)
        if operation == "convert":
            cfmt = str(opts.get("convert_format") or "FBX").upper()
            if cfmt not in ("FBX", "USDZ", "STL", "MP4", "GIF"):
                raise _err(f"Invalid Hunyuan convert_format {cfmt!r}.")
            payload["convert_format"] = cfmt
        elif operation == "decimate":
            ptype = str(opts.get("polygon_type") or "triangle")
            flevel = str(opts.get("face_level") or "medium")
            if ptype not in ("triangle", "quadrilateral"):
                raise _err(f"Invalid polygon_type {ptype!r}.")
            if flevel not in ("high", "medium", "low"):
                raise _err(f"Invalid face_level {flevel!r}.")
            payload.update({"polygon_type": ptype, "face_level": flevel})
        elif operation == "texture":
            tprompt = (opts.get("texture_prompt") or "").strip() or None
            if bool(tprompt) == bool(image_url):
                raise _err("Hunyuan texture requires either texture_prompt or image_url, not both.")
            if tprompt:
                if len(tprompt) > 1024:
                    raise _err("Hunyuan texture_prompt must be <= 1024 characters.")
                payload["texture_prompt"] = tprompt
                if opts.get("enable_pbr") is not None:
                    payload["enable_pbr"] = bool(opts["enable_pbr"])
            else:
                if opts.get("enable_pbr"):
                    raise _err("Hunyuan image-based texture does not accept enable_pbr=True.")
                payload["image_url"] = image_url
        elif operation == "rig":
            if (mt := opts.get("motion_type")) is not None:
                mt_i = int(mt)
                if isinstance(mt, bool) or not (0 <= mt_i <= 48):
                    raise _err("Hunyuan motion_type must be an integer in 0..48.")
                payload["motion_type"] = mt_i
        if opts.get("max_cost_rub") is not None:
            payload["max_cost_rub"] = round(float(opts["max_cost_rub"]), 2)
        return payload

    if operation not in PROCESS_OP_IDS:
        if not allow_unknown_operation or not _SLUG_RE.fullmatch(operation):
            raise _err(f"Unsupported process operation {operation!r}.")

    payload = {"operation": operation}
    if engine != "tripo":
        payload["engine"] = engine
    if job_id is not None:
        payload["source_job_id"] = job_id
    if model_url:
        payload["model_url"] = model_url

    if operation == "smartsegment":
        seg_type = str(opts.get("seg_type") or "model")
        if seg_type not in ("model", "image"):
            raise _err(f"Invalid seg_type {seg_type!r}.")
        payload["seg_type"] = seg_type
        if seg_type == "image" and image_url:
            payload["image_url"] = image_url
        elif seg_type == "model" and model_url and not model_url.lower().endswith(".glb"):
            raise _err("smartsegment with seg_type='model' requires a .glb mesh.")
    validate_process_source(payload)

    if operation in ("rig", "rig_and_retarget") and model_url and model_url.lower().endswith((".gltf", ".zip")):
        raise _err(f"{operation} forbids .gltf and .zip; export binary .glb instead.")

    if operation == "texture":
        tmodel = str(opts.get("texture_model") or "tripo").strip()
        known_tex = ("tripo", "meshy-v7-retexture", "meshy-n1-retexture")
        if tmodel not in known_tex and (not allow_unknown_operation or not _SLUG_RE.fullmatch(tmodel)):
            raise _err(f"Unsupported texture_model {tmodel!r}.")
        tprompt = (opts.get("texture_prompt") or "").strip() or None
        payload["texture_model"] = tmodel
        payload["enable_pbr"] = bool(opts.get("enable_pbr", True))
        if tmodel == "tripo":
            pos_urls = normalize_positional_tripo_urls(
                raw_urls, require_front=not bool(tprompt), min_filled=1
            )
            if not (tprompt or image_url or pos_urls):
                raise _err("Tripo texture requires texture_prompt, image_url, or image_urls.")
            tq = str(opts.get("texture_quality") or "standard")
            if tq not in ("fast", "standard", "detailed", "extreme"):
                raise _err(f"Invalid texture_quality {tq!r}.")
            payload["texture_quality"] = tq
            payload["bake"] = bool(opts.get("bake", True))
            if tprompt:
                payload["texture_prompt"] = tprompt
            if image_url:
                payload["image_url"] = image_url
            elif pos_urls:
                payload["image_urls"] = pos_urls
            if opts.get("delight") is not None:
                payload["delight"] = bool(opts["delight"])
            if (talign := opts.get("texture_alignment")) is not None:
                if talign not in ("original_image", "geometry"):
                    raise _err(f"Invalid texture_alignment {talign!r}.")
                payload["texture_alignment"] = talign
            if (tseed := opts.get("texture_seed")) is not None:
                payload["texture_seed"] = int(tseed)
        elif tmodel == "meshy-v7-retexture":
            comp_urls = clean_upload_key_list(raw_urls, "image_urls")
            if comp_urls and len(comp_urls) > 1:
                raise _err("meshy-v7-retexture accepts at most 1 reference style image.")
            single_img = image_url or (comp_urls[0] if comp_urls else None)
            if not (tprompt or single_img):
                raise _err("meshy-v7-retexture requires texture_prompt and/or image_url.")
            if tprompt and len(tprompt) > 800:
                raise _err("meshy-v7-retexture texture_prompt must be <= 800 characters.")
            res = str(opts.get("texture_resolution") or "2k")
            if res not in ("2k", "4k", "8k"):
                raise _err(f"Invalid texture_resolution {res!r}.")
            payload["texture_resolution"] = res
            payload["enable_original_uv"] = bool(opts.get("enable_original_uv", True))
            if tprompt:
                payload["texture_prompt"] = tprompt
            if single_img:
                payload["image_url"] = single_img
        elif tmodel == "meshy-n1-retexture":
            comp_urls = clean_upload_key_list(raw_urls, "image_urls")
            if not (image_url or comp_urls):
                raise _err("meshy-n1-retexture requires 1..4 style reference images.")
            if comp_urls and len(comp_urls) > 4:
                raise _err("meshy-n1-retexture accepts at most 4 style images.")
            payload["enable_original_uv"] = bool(opts.get("enable_original_uv", True))
            if image_url:
                payload["image_url"] = image_url
            else:
                payload["image_urls"] = comp_urls
        else:
            comp_urls = clean_upload_key_list(raw_urls, "image_urls")
            if tprompt:
                payload["texture_prompt"] = tprompt
            if image_url:
                payload["image_url"] = image_url
            elif comp_urls:
                payload["image_urls"] = comp_urls
    elif operation == "decimate":
        dmodel = str(opts.get("decimate_model") or "v2.0")
        if dmodel not in ("v1.0", "v2.0", "v3.0"):
            raise _err(f"Invalid decimate_model {dmodel!r}.")
        quad = bool(opts.get("quad", False))
        smart_uv = bool(opts.get("smart_uv", False))
        if smart_uv and dmodel != "v3.0":
            raise _err("decimate smart_uv=True is only supported on decimate_model='v3.0'.")
        if (fl := opts.get("face_limit")) is not None:
            fl_int = int(fl)
            lo = 500 if dmodel == "v3.0" else 48
            hi = (10_000 if quad else 20_000) if dmodel == "v3.0" else 500_000
            if not (lo <= fl_int <= hi):
                raise _err(f"decimate ({dmodel}) face_limit must be in {lo}..{hi}.")
            payload["face_limit"] = fl_int
        payload.update({"decimate_model": dmodel, "quad": quad, "bake": bool(opts.get("bake", True))})
        if dmodel == "v3.0":
            payload["smart_uv"] = smart_uv
    elif operation == "uv":
        orient = str(opts.get("export_orientation") or "+x")
        if orient not in ("+x", "-x", "+y", "-y"):
            raise _err(f"Invalid export_orientation {orient!r}.")
        payload.update(
            {"bake": bool(opts.get("bake", True)), "export_orientation": orient, "compress_geometry": bool(opts.get("compress_geometry", False))}
        )
    elif operation == "segment":
        payload["segment_model"] = "v2.0-20260430"
        if image_url:
            payload["image_url"] = image_url
        else:
            gran = str(opts.get("segmentation_granularity") or "balanced")
            if gran not in ("simple", "balanced", "detailed"):
                raise _err(f"Invalid segmentation_granularity {gran!r}.")
            payload["segmentation_granularity"] = gran
            payload["split_by_connectivity"] = bool(opts.get("split_by_connectivity", True))
    elif operation == "smartsegment":
        sgran = str(opts.get("smart_granularity") or "medium")
        if sgran not in ("coarse", "medium", "fine"):
            raise _err(f"Invalid smart_granularity {sgran!r}.")
        payload["smart_granularity"] = sgran
        hint = (opts.get("hint") or "").strip()
        if hint:
            if len(hint) > 512:
                raise _err("smartsegment hint must be <= 512 characters.")
            payload["hint"] = hint
        if (transform := opts.get("transform")) is not None:
            if not isinstance(transform, Sequence) or len(transform) != 16:
                raise _err("smartsegment transform must be a 16-element float array.")
            payload["transform"] = [float(v) for v in transform]
    elif operation == "complete":
        cmode = str(opts.get("completion_mode") or "ai_completion")
        if cmode not in ("ai_completion", "quick_cap"):
            raise _err(f"Invalid completion_mode {cmode!r}.")
        payload["completion_mode"] = cmode
        parts = opts.get("part_names")
        if parts:
            cleaned_parts = [str(p).strip() for p in parts if str(p).strip()]
            if cleaned_parts:
                payload["part_names"] = cleaned_parts
    elif operation in ("rig", "rig_and_retarget"):
        rmodel = str(opts.get("rig_model") or "v3.0-20260909")
        if rmodel not in ("v3.0-20260909", "v2.5-20260210", "v1.0-20240301"):
            raise _err(f"Invalid rig_model {rmodel!r}.")
        rtype = str(opts.get("rig_type") or "biped")
        valid_rtypes = ("biped", "quadruped", "hexapod", "octopod", "avian", "serpentine", "aquatic", "others")
        if rtype not in valid_rtypes:
            raise _err(f"Invalid rig_type {rtype!r}.")
        rspec = str(opts.get("rig_spec") or "tripo")
        if rspec not in ("tripo", "mixamo", "unity", "unreal", "vrm", "actorcore"):
            raise _err(f"Invalid rig_spec {rspec!r}.")
        if rmodel == "v1.0-20240301" and rtype != "biped":
            raise _err("rig_model v1.0-20240301 supports rig_type='biped' only.")
        if rtype == "others" and rmodel != "v3.0-20260909":
            raise _err("rig_type='others' requires rig_model='v3.0-20260909'.")
        if rtype == "biped" and rspec in ("actorcore", "unity", "unreal", "vrm") and rmodel != "v3.0-20260909":
            raise _err(f"rig_spec={rspec!r} requires rig_model='v3.0-20260909'.")
        out_fmt = str(opts.get("out_format") or "glb")
        if out_fmt not in ("glb", "fbx"):
            raise _err(f"Invalid out_format {out_fmt!r}.")
        payload.update({"rig_model": rmodel, "rig_type": rtype, "rig_spec": rspec, "out_format": out_fmt})
        if operation == "rig_and_retarget":
            if rtype in ("avian", "others"):
                raise _err(f"rig_and_retarget is not supported for rig_type={rtype!r}.")
            anims = [str(a).strip() for a in (opts.get("animations") or []) if str(a).strip()]
            if not (1 <= len(anims) <= 5):
                raise _err("rig_and_retarget requires 1..5 animation presets in 'animations'.")
            payload.update(
                {
                    "animations": anims,
                    "animate_in_place": bool(opts.get("animate_in_place", False)),
                    "export_with_geometry": bool(opts.get("export_with_geometry", True)),
                }
            )
    elif operation == "retarget":
        anims = [str(a).strip() for a in (opts.get("animations") or []) if str(a).strip()]
        if not (1 <= len(anims) <= 5):
            raise _err("retarget requires 1..5 animation presets in 'animations'.")
        out_fmt = str(opts.get("out_format") or "glb")
        if out_fmt not in ("glb", "fbx"):
            raise _err(f"Invalid out_format {out_fmt!r}.")
        payload.update(
            {
                "animations": anims,
                "out_format": out_fmt,
                "animate_in_place": bool(opts.get("animate_in_place", False)),
                "export_with_geometry": bool(opts.get("export_with_geometry", True)),
            }
        )
    elif operation == "convert":
        cfmt = str(opts.get("convert_format") or "FBX")
        if cfmt not in ("GLTF", "FBX", "USDZ", "OBJ", "STL", "3MF"):
            raise _err(f"Invalid convert_format {cfmt!r}.")
        fbx_p = str(opts.get("fbx_preset") or "blender")
        if fbx_p not in ("blender", "3dsmax", "mixamo", "bake_scale"):
            raise _err(f"Invalid fbx_preset {fbx_p!r}.")
        quad = bool(opts.get("quad", False))
        sym = bool(opts.get("force_symmetry", False))
        if sym and not quad:
            raise _err("convert force_symmetry=True requires quad=True.")
        vcol = bool(opts.get("export_vertex_colors", False))
        if vcol and cfmt not in ("OBJ", "GLTF"):
            raise _err("convert export_vertex_colors=True is only valid for OBJ or GLTF.")
        scale_f = float(opts.get("scale_factor", 1.0))
        if not (0.01 <= scale_f <= 1000.0):
            raise _err("convert scale_factor must be in 0.01..1000.0.")
        tsize = int(opts.get("texture_size", 4096))
        if not (128 <= tsize <= 8192):
            raise _err("convert texture_size must be in 128..8192.")
        tfmt = str(opts.get("texture_format") or "JPEG")
        if tfmt not in ("JPEG", "PNG", "WEBP", "BMP", "DPX", "HDR", "OPEN_EXR", "TARGA", "TIFF"):
            raise _err(f"Invalid texture_format {tfmt!r}.")
        orient = str(opts.get("export_orientation") or "+x")
        if orient not in ("+x", "-x", "+y", "-y"):
            raise _err(f"Invalid export_orientation {orient!r}.")
        if (fl := opts.get("face_limit")) is not None:
            fl_i = int(fl)
            if not (48 <= fl_i <= 2_000_000):
                raise _err("convert face_limit must be in 48..2000000.")
            payload["face_limit"] = fl_i
        payload.update(
            {
                "convert_format": cfmt,
                "fbx_preset": fbx_p,
                "quad": quad,
                "force_symmetry": sym,
                "flatten_bottom": bool(opts.get("flatten_bottom", False)),
                "pack_uv": bool(opts.get("pack_uv", False)),
                "export_vertex_colors": vcol,
                "pivot_to_center_bottom": bool(opts.get("pivot_to_center_bottom", False)),
                "scale_factor": scale_f,
                "texture_size": tsize,
                "texture_format": tfmt,
                "bake": bool(opts.get("bake", True)),
                "export_orientation": orient,
            }
        )
    elif operation not in PROCESS_OP_IDS:
        if image_url:
            payload["image_url"] = image_url
        elif raw_urls:
            payload["image_urls"] = clean_upload_key_list(raw_urls, "image_urls")
        _sanitize_extra_opts(
            payload,
            opts,
            frozenset({"operation", "engine", "source_job_id", "model_url", "image_url", "image_urls", "max_cost_rub"}),
        )

    if opts.get("max_cost_rub") is not None:
        payload["max_cost_rub"] = round(float(opts["max_cost_rub"]), 2)
    return payload
