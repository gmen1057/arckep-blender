# SPDX-License-Identifier: GPL-3.0-or-later
"""Pure-Python 3D generation model catalog, live API catalog sync, and payload builder (zero ``bpy`` deps)."""

from __future__ import annotations

import math
import re
import threading
from collections.abc import Mapping, Sequence
from typing import Any

from .api_validation import ArcKepValidationError, validate_generation_xor
from .process_defs import (
    HUNYUAN_TOOL_OP_IDS,
    HUNYUAN_TOOL_OP_ITEMS,
    PROCESS_ENGINE_ITEMS,
    PROCESS_ENGINES,
    PROCESS_OP_IDS,
    PROCESS_OP_ITEMS,
    build_process_payload,
    check_bare_upload_key,
    clean_upload_key_list,
    normalize_positional_tripo_urls,
    reset_live_texture_models,
    sync_live_texture_models,
)

__all__ = [
    "GENERATION_MODEL_IDS",
    "GENERATION_MODEL_ITEMS",
    "HUNYUAN_TOOL_OP_IDS",
    "HUNYUAN_TOOL_OP_ITEMS",
    "KNOWN_PROCESS_ONLY_MODELS",
    "PROCESS_ENGINES",
    "PROCESS_ENGINE_ITEMS",
    "PROCESS_OP_IDS",
    "PROCESS_OP_ITEMS",
    "RODIN_MESH_OPTION_ITEMS",
    "allowed_input_modes_for_model",
    "build_generation_payload",
    "build_process_payload",
    "get_generation_model_enum_items",
    "get_live_model_ids",
    "get_live_model_meta",
    "is_live_catalog_synced",
    "max_multi_images_for_model",
    "reset_live_catalog",
    "rodin_allowed_mesh_options",
    "sync_live_catalog",
]

_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
KNOWN_PROCESS_ONLY_MODELS = frozenset({"meshy-v7-retexture", "meshy-n1-retexture", "hunyuan-3d-tools"})
_PROCESS_ONLY_MODES = frozenset(
    {"retexture", "convert", "decimate", "segment", "smartsegment", "complete", "texture", "rig", "retarget", "rig_and_retarget", "uv"}
)

# Note: "tripo-h3.1" is placed at index 0 so Blender dynamic EnumProperty defaults to "tripo-h3.1".
GENERATION_MODEL_ITEMS: tuple[tuple[str, str, str], ...] = (
    ("tripo-h3.1", "Tripo H3.1", "Flagship detailed mesh, quad FBX & segmented parts"),
    ("hunyuan-3d-3.6", "Hunyuan 3D 3.6", "Flagship watertight mesh up to 2M faces, 8K PBR & up to 8 views"),
    ("tripo-h3.5", "Tripo H3.5 Preview", "Next-gen high-detail PBR mesh from text, photo or 4 views"),
    ("rodin-v2.5", "Rodin Gen-2.5", "Hard-surface & props (GLB, FBX, OBJ ZIP, USDZ, STL)"),
    ("meshy-v7.1", "Meshy 7.1", "Universal PBR mesh, lowpoly, smart-topology & auto-rig"),
    ("idol-max", "Idol Max", "Single photo to game-ready GLB mesh, PBR, USDZ & auto-rig clips"),
    ("hunyuan-3d-3.1", "Hunyuan 3D 3.1", "Fast text or single photo to 3D mesh"),
    ("tripo-p2", "Tripo P2", "Clean game-ready mesh (Triangle / Quad)"),
    ("tripo-p1", "Tripo P1", "Fast stylized game mesh"),
    ("tripo-multiview", "Tripo Multiview", "Generate or edit 4 orthogonal reference views"),
    ("tripo-splat", "Tripo Splat", "Single image to 3D Gaussian Splat (.splat)"),
    ("idol", "IDOL 3DGS", "Fast 3D Gaussian Splat + point cloud (.glb / .ply)"),
)
GENERATION_MODEL_IDS = frozenset(item[0] for item in GENERATION_MODEL_ITEMS)
_BUILTIN_DESC_BY_ID = {item[0]: (item[1], item[2]) for item in GENERATION_MODEL_ITEMS}

CREATE_INPUT_MODE_ITEMS: tuple[tuple[str, str, str, int], ...] = (
    ("text", "Text Prompt", "Generate 3D asset from a text description", 0),
    ("image", "Single Image", "Generate 3D asset from one local reference image", 1),
    ("multi_image", "Multi-Image", "Generate 3D asset from multiple reference views", 2),
    ("viewport", "Viewport Blockout", "Capture Blender 3D viewport/selection as reference PNG", 3),
    ("multiview_job", "Multiview Job", "Generate or edit from an existing Tripo Multiview job ID", 4),
)
_IM = {item[0]: item for item in CREATE_INPUT_MODE_ITEMS}
_MODEL_INPUT_MAP: dict[str, tuple[tuple[str, str, str, int], ...]] = {
    "tripo-h3.1": CREATE_INPUT_MODE_ITEMS,
    "tripo-p2": CREATE_INPUT_MODE_ITEMS,
    "tripo-p1": CREATE_INPUT_MODE_ITEMS,
    "tripo-splat": (_IM["image"], _IM["viewport"]),
    "idol": (_IM["image"], _IM["viewport"]),
    "idol-max": (_IM["image"], _IM["viewport"]),
    "tripo-multiview:generate": (_IM["image"], _IM["viewport"]),
    "tripo-multiview:edit": (_IM["multiview_job"],),
    "hunyuan-3d-3.1": (_IM["text"], _IM["image"], _IM["viewport"]),
    "hunyuan-3d-3.6": CREATE_INPUT_MODE_ITEMS,
    "tripo-h3.5": (_IM["text"], _IM["image"], _IM["multi_image"], _IM["viewport"]),
    "meshy-v7.1": (_IM["text"], _IM["image"], _IM["multi_image"], _IM["viewport"]),
    "rodin-v2.5": (_IM["text"], _IM["image"], _IM["multi_image"], _IM["viewport"]),
}

_CATALOG_LOCK = threading.Lock()
_MODEL_ENUM_NUMS: dict[str, int] = {item[0]: idx for idx, item in enumerate(GENERATION_MODEL_ITEMS)}
_DEFAULT_GEN_ENUM: tuple[tuple[str, str, str, int], ...] = tuple(
    (it[0], it[1], it[2], _MODEL_ENUM_NUMS[it[0]]) for it in GENERATION_MODEL_ITEMS
)
_CURRENT_GEN_ENUM: tuple[tuple[str, str, str, int], ...] = _DEFAULT_GEN_ENUM
_LIVE_MODEL_META: dict[str, dict[str, Any]] = {}
_LIVE_PROCESS_IDS: set[str] = set(KNOWN_PROCESS_ONLY_MODELS)
_LIVE_SYNCED: bool = False
# Retain every generated tuple + derived mode tuple for the lifetime of the Python session so Blender C RNA never reads freed strings.
_GC_PINNED_TUPLES: list[tuple[Any, ...]] = [_DEFAULT_GEN_ENUM]


def _is_process_only_row(row: Mapping[str, Any]) -> bool:
    mid = str(row.get("id") or "").strip()
    if mid in KNOWN_PROCESS_ONLY_MODELS:
        return True
    raw_modes = row.get("modes")
    if isinstance(raw_modes, Sequence) and not isinstance(raw_modes, (str, bytes)):
        modes = {str(m).strip() for m in raw_modes if str(m).strip()}
        if modes and modes.issubset(_PROCESS_ONLY_MODES):
            return True
    return False


def _derive_input_modes_from_meta(meta: Mapping[str, Any]) -> tuple[tuple[str, str, str, int], ...]:
    raw_modes = meta.get("modes")
    modes = {str(m).strip() for m in raw_modes if str(m).strip()} if isinstance(raw_modes, list) else set()
    req_ref = bool(meta.get("requires_reference_image", False))
    sup_img = bool(meta.get("supports_image_input", True))
    max_refs = int(meta.get("max_reference_images") or 1)
    features = {str(f).strip() for f in (meta.get("features") or ()) if str(f).strip()}
    items: list[tuple[str, str, str, int]] = []
    if not req_ref and (not modes or "text_to_3d" in modes or "text" in modes):
        items.append(_IM["text"])
    if sup_img or req_ref or any("image" in m or "splat" in m or "multiview" in m for m in modes):
        items.append(_IM["image"])
    if max_refs > 1 or any(m in modes for m in ("multiview_to_3d", "multi_image_to_3d")):
        items.append(_IM["multi_image"])
    if _IM["image"] in items:
        items.append(_IM["viewport"])
    if (
        "source_multiview_job_id" in features
        or "chain_to_3d" in features
        or "edit_multiview" in modes
        or ("multiview_job" in str(meta.get("description") or "").lower())
    ):
        items.append(_IM["multiview_job"])
    return tuple(items) if items else CREATE_INPUT_MODE_ITEMS


def sync_live_catalog(models_response: Mapping[str, Any] | None) -> dict[str, Any]:
    """Update live Blender model enums & metadata from ``GET /api/v1/models`` in a GC-safe manner."""
    global _CURRENT_GEN_ENUM, _LIVE_SYNCED
    raw_list = models_response.get("data") if isinstance(models_response, Mapping) else None
    if not isinstance(raw_list, list):
        return {"synced": False, "generation_count": len(_CURRENT_GEN_ENUM)}
    m3d_rows = [dict(r) for r in raw_list if isinstance(r, Mapping) and r.get("type") in ("model3d", "3d")]
    if not m3d_rows:
        return {"synced": False, "generation_count": len(_CURRENT_GEN_ENUM)}

    gen_rows: list[dict[str, Any]] = []
    tex_entries: list[tuple[str, str, str]] = []
    proc_ids: set[str] = set(KNOWN_PROCESS_ONLY_MODELS)
    for row in m3d_rows:
        mid = str(row.get("id") or "").strip()
        if not mid:
            continue
        if _is_process_only_row(row):
            proc_ids.add(mid)
            modes = set(row.get("modes") or ()) if isinstance(row.get("modes"), list) else set()
            if "retexture" in modes or mid.endswith("-retexture"):
                label = str(row.get("name") or mid)
                hint = str(row.get("pricing_hint") or row.get("description") or label)[:160]
                tex_entries.append((mid, label, hint))
        else:
            gen_rows.append(row)

    if not gen_rows:
        return {"synced": False, "generation_count": len(_CURRENT_GEN_ENUM)}

    # Keep tripo-h3.1 first when present so enum index 0 default stays deterministic
    gen_rows.sort(key=lambda r: (0 if r.get("id") == "tripo-h3.1" else 1))
    with _CATALOG_LOCK:
        new_meta: dict[str, dict[str, Any]] = {}
        enum_list: list[tuple[str, str, str, int]] = []
        for row in gen_rows:
            mid = str(row["id"]).strip()
            builtin_label, builtin_desc = _BUILTIN_DESC_BY_ID.get(mid, (mid, "Live ArcKep 3D model"))
            label = str(row.get("name") or builtin_label).strip() or builtin_label
            price = str(row.get("pricing_hint") or "").strip()
            raw_desc = str(row.get("description") or builtin_desc).strip() or builtin_desc
            desc = f"{price} — {raw_desc}"[:220] if (price and price not in raw_desc) else raw_desc[:220]
            num = _MODEL_ENUM_NUMS.setdefault(mid, len(_MODEL_ENUM_NUMS))
            enum_list.append((mid, label, desc, num))
            derived_modes = _derive_input_modes_from_meta(row)
            _GC_PINNED_TUPLES.append(derived_modes)
            new_meta[mid] = {**row, "_input_modes": derived_modes}
        enum_tuple = tuple(enum_list)
        _GC_PINNED_TUPLES.append(enum_tuple)
        _CURRENT_GEN_ENUM = enum_tuple
        _LIVE_MODEL_META.clear()
        _LIVE_MODEL_META.update(new_meta)
        _LIVE_PROCESS_IDS.clear()
        _LIVE_PROCESS_IDS.update(proc_ids)
        _LIVE_SYNCED = True

    if tex_entries:
        sync_live_texture_models(tex_entries)
    return {
        "synced": True,
        "generation_count": len(enum_tuple),
        "generation_model_ids": [it[0] for it in enum_tuple],
    }


def reset_live_catalog() -> None:
    """Restore built-in model enum items (used in isolated unit tests)."""
    global _CURRENT_GEN_ENUM, _LIVE_SYNCED
    with _CATALOG_LOCK:
        _CURRENT_GEN_ENUM = _DEFAULT_GEN_ENUM
        _LIVE_MODEL_META.clear()
        _LIVE_PROCESS_IDS.clear()
        _LIVE_PROCESS_IDS.update(KNOWN_PROCESS_ONLY_MODELS)
        _LIVE_SYNCED = False
    reset_live_texture_models()


def is_live_catalog_synced() -> bool:
    with _CATALOG_LOCK:
        return _LIVE_SYNCED


def get_generation_model_enum_items() -> tuple[tuple[str, str, str, int], ...]:
    """Return GC-safe EnumProperty items tuple for ``ArcKepCreateProps.model``."""
    with _CATALOG_LOCK:
        return _CURRENT_GEN_ENUM


def get_live_model_ids() -> tuple[str, ...]:
    with _CATALOG_LOCK:
        return tuple(it[0] for it in _CURRENT_GEN_ENUM)


def get_live_model_meta(model: str) -> dict[str, Any] | None:
    with _CATALOG_LOCK:
        meta = _LIVE_MODEL_META.get(model)
        return dict(meta) if meta is not None else None


def max_multi_images_for_model(model: str) -> int:
    if model == "hunyuan-3d-3.6":
        return 8
    if model == "rodin-v2.5":
        return 5
    with _CATALOG_LOCK:
        meta = _LIVE_MODEL_META.get(model)
        if meta and isinstance(meta.get("max_reference_images"), int):
            return max(1, min(8, int(meta["max_reference_images"])))
    return 4


def allowed_input_modes_for_model(
    model: str, multiview_op: str = "generate"
) -> tuple[tuple[str, str, str, int], ...]:
    """Return permanent GC-safe EnumProperty items tuple valid for ``model``."""
    key = f"tripo-multiview:{multiview_op}" if model == "tripo-multiview" else model
    if key in _MODEL_INPUT_MAP:
        return _MODEL_INPUT_MAP[key]
    with _CATALOG_LOCK:
        meta = _LIVE_MODEL_META.get(model)
        if meta and isinstance(meta.get("_input_modes"), tuple):
            return meta["_input_modes"]
    return CREATE_INPUT_MODE_ITEMS


VIEWPORT_CAPTURE_MODE_ITEMS = (
    ("selection", "Selected Mesh", "Frame selected meshes from a 3/4 angle"),
    ("camera", "Active Camera", "Render from the scene's active camera"),
    ("scene", "Whole Scene", "Frame all scene meshes from a 3/4 angle"),
)
TOPOLOGY_ITEMS = (("triangle", "Triangle", "Triangle mesh"), ("quad", "Quad", "Quad-dominant mesh"))
OUTPUT_FORMAT_ITEMS = tuple(
    (f, "OBJ (ZIP)" if f == "obj" else f.upper(), f) for f in ("glb", "fbx", "obj", "usdz", "stl")
)
MESHY_MODEL_TYPE_ITEMS = (
    ("standard", "Standard", "Full-detail mesh"),
    ("lowpoly", "Lowpoly", "Clean low-polygon stylized mesh"),
    ("smart-topology", "Smart Topology", "Adaptive topology up to 15,000 faces"),
)
TRIPO_TEX_QUALITY_ITEMS = tuple(
    (q, q.title(), f"{q.title()} texture") for q in ("fast", "standard", "detailed", "extreme")
)
TRIPO_GEO_QUALITY_ITEMS = (("standard", "Standard", "Standard"), ("detailed", "Detailed", "Detailed H3.1 / H3.5"))
RODIN_VARIANT_ITEMS = (("standard", "Standard", "Full Rodin Gen-2.5"), ("fast", "Fast", "Fast Rodin"))
RODIN_STANDARD_TIERS = (
    "Gen-2.5-Minimum",
    "Gen-2.5-Extreme-Low",
    "Gen-2.5-Low",
    "Gen-2.5-Medium",
    "Gen-2.5-High",
    "Gen-2.5-Extreme-High",
)
RODIN_FAST_TIERS = ("Gen-2.5-Minimum", "Gen-2.5-Extreme-Low", "Gen-2.5-Low")
RODIN_DEFAULT_TIER = {"standard": "Gen-2.5-High", "fast": "Gen-2.5-Extreme-Low"}
RODIN_TIER_ITEMS = tuple((t, t, t) for t in RODIN_STANDARD_TIERS)
RODIN_MESH_OPTIONS_BY_VARIANT: dict[str, tuple[str, ...]] = {
    "standard": (
        "Auto",
        "4K Quad",
        "8K Quad",
        "18K Quad",
        "50K Quad",
        "100K Quad",
        "200K Quad",
        "2K Triangle",
        "20K Triangle",
        "50K Triangle",
        "150K Triangle",
        "500K Triangle",
        "1M Triangle",
        "2M Triangle",
    ),
    "fast": (
        "Auto",
        "1K Quad",
        "4K Quad",
        "8K Quad",
        "18K Quad",
        "20K Quad",
        "2K Triangle",
        "4K Triangle",
        "8K Triangle",
        "10K Triangle",
        "20K Triangle",
    ),
}
RODIN_ALL_MESH_OPTIONS = tuple(
    dict.fromkeys(RODIN_MESH_OPTIONS_BY_VARIANT["standard"] + RODIN_MESH_OPTIONS_BY_VARIANT["fast"])
)
RODIN_MESH_OPTION_ITEMS = tuple((m, m, m) for m in RODIN_ALL_MESH_OPTIONS)


def rodin_allowed_mesh_options(variant: str, tier: str | None = None) -> list[str]:
    """Exact replica of ``backend/app/services/rodin_service.py::allowed_mesh_options``."""
    eff_tier = tier or RODIN_DEFAULT_TIER.get(variant, "Gen-2.5-High")
    if eff_tier == "Gen-2.5-Minimum":
        return ["Auto"]
    allowed = ["Auto"]
    for option in RODIN_MESH_OPTIONS_BY_VARIANT[variant][1:]:
        amount, kind = option.split(" ")
        count = int(amount[:-1]) * (1_000 if amount[-1] == "K" else 1_000_000)
        if kind == "Triangle" and variant == "standard":
            high = eff_tier in ("Gen-2.5-High", "Gen-2.5-Extreme-High")
            if count > (2_000_000 if high else 1_000_000) or (high and count < 20_000):
                continue
        allowed.append(option)
    return allowed


HUNYUAN_QUALITY_ITEMS = tuple((q, q.title(), q) for q in ("fast", "medium", "quality", "max", "ultra"))
HUNYUAN_GEN_TYPE_ITEMS = (("Normal", "Normal (Textured)", "Mesh with maps"), ("Geometry", "Geometry", "Clay mesh"))
HUNYUAN36_EXTRA_VIEWS = ("left", "back", "right", "top", "bottom", "left_front", "right_front")
HUNYUAN36_TEX_RES_ITEMS = (("4k", "4K", "4096px"), ("2k", "2K", "2048px"), ("8k", "8K", "8192px"))
HUNYUAN36_TEX_FMT_ITEMS = (("jpeg", "JPEG", "JPEG"), ("png", "PNG", "PNG"), ("webp", "WEBP", "WEBP"))
HUNYUAN36_STYLE_ITEMS = (
    ("none", "None (Default)", "No style preset"),
    ("sculpture", "Sculpture", "Sculpture style"),
    ("cartoon", "Cartoon", "Cartoon style"),
    ("cyberpunk", "Cyberpunk", "Cyberpunk style"),
    ("qinghuaci", "Porcelain (Qinghuaci)", "Blue-and-white porcelain style"),
    ("china_style", "China Style", "Traditional Chinese style"),
)
MULTIVIEW_OP_ITEMS = (
    ("generate", "Generate 4 Views", "Single image to front/left/back/right views"),
    ("edit", "Edit Views", "Edit specific views of an existing multiview job"),
)
IDOL_IMAGE_TYPE_ITEMS = (("synthetic", "Synthetic", "Rendered/clean object"), ("real", "Real Photo", "Real photo"))
IDOL_MAX_VARIANT_ITEMS = (
    ("max", "Max (Best Quality)", "Full Idol Max mesh quality"),
    ("turbo", "Turbo (Faster / Lower Cost)", "Fast Idol Max Turbo mesh"),
)
IDOL_MAX_MESH_RES_ITEMS = tuple((str(r), f"{r}", f"Mesh resolution {r}") for r in (128, 256, 512, 768, 1024, 1536))
IDOL_MAX_ANIMATIONS = ("walk", "run", "jump", "idle")


def _err(msg: str) -> ArcKepValidationError:
    return ArcKepValidationError(400, "INVALID_PARAMETER", msg)


def _normalize_hy36_view_images(raw_views: Any) -> list[dict[str, str]] | None:
    if not raw_views:
        return None
    if not isinstance(raw_views, Sequence) or isinstance(raw_views, (str, bytes)):
        raise _err("view_images must be a list of {'view': ..., 'image_url': ...} dicts.")
    if len(raw_views) > len(HUNYUAN36_EXTRA_VIEWS):
        raise _err(f"hunyuan-3d-3.6 supports at most {len(HUNYUAN36_EXTRA_VIEWS)} extra view_images.")
    seen: set[str] = set()
    out: list[dict[str, str]] = []
    for item in raw_views:
        if not isinstance(item, Mapping):
            raise _err("Each view_images item must be a dict with 'view' and 'image_url'.")
        view = str(item.get("view") or "").strip()
        if view not in HUNYUAN36_EXTRA_VIEWS or view in seen:
            raise _err(f"Invalid or duplicate hunyuan-3d-3.6 view {view!r}.")
        key = check_bare_upload_key(item.get("image_url"), f"view_images[{view}]")
        if not key:
            raise _err(f"view_images[{view}] requires a bare upload key.")
        seen.add(view)
        out.append({"view": view, "image_url": key})
    return out


def _parse_idol_anims(raw: Any) -> list[str]:
    if raw is None or raw == "" or raw == []:
        return []
    items = [p.strip() for p in raw.split(",") if p.strip()] if isinstance(raw, str) else (list(raw) if isinstance(raw, Sequence) else None)
    if items is None:
        raise _err("idol_animations must be a list or comma-separated string.")
    out: list[str] = []
    for item in items:
        name = str(item).strip()
        if name not in IDOL_MAX_ANIMATIONS:
            raise _err(f"Invalid idol_animations item {name!r}; expected one of {IDOL_MAX_ANIMATIONS}.")
        if name not in out:
            out.append(name)
    return out


def build_generation_payload(model: str, *, allow_unknown_model: bool = True, **opts: Any) -> dict[str, Any]:
    """Build a clean ``/models3d/{estimate,generations}`` payload (forward-compatible for new live models)."""
    model = (model or "").strip()
    if model in ("meshy-v7-retexture", "meshy-n1-retexture"):
        raise _err(f"Model {model!r} is only valid via /models3d/process/* with operation='texture'.")
    if model == "hunyuan-3d-tools":
        raise _err("Model 'hunyuan-3d-tools' is only valid via /models3d/process/* with engine='hunyuan'.")
    with _CATALOG_LOCK:
        is_live_proc = model in _LIVE_PROCESS_IDS
    if is_live_proc:
        raise _err(f"Model {model!r} is a mesh post-processing model; use /models3d/process/*.")
    if model not in GENERATION_MODEL_IDS:
        if not allow_unknown_model or not _SLUG_RE.fullmatch(model):
            raise _err(f"Unsupported 3D generation model {model!r}.")

    prompt = (opts.get("prompt") or "").strip() or None
    image_url = check_bare_upload_key(opts.get("image_url"), "image_url")
    raw_urls = opts.get("image_urls")
    is_tripo_mv_mesh = model in ("tripo-p1", "tripo-p2", "tripo-h3.1", "tripo-h3.5")
    image_urls = (
        normalize_positional_tripo_urls(raw_urls, require_front=True, min_filled=2)
        if is_tripo_mv_mesh
        else clean_upload_key_list(raw_urls, "image_urls")
    )
    mv_job_id = opts.get("source_multiview_job_id")
    mv_id = int(mv_job_id) if mv_job_id not in (None, 0, False, "") else None
    if prompt and len(prompt) > 1024:
        raise _err("prompt must be <= 1024 characters.")

    payload: dict[str, Any] = {"model": model}
    if model == "tripo-multiview":
        mv_op = str(opts.get("multiview_op") or "generate")
        if mv_op not in ("generate", "edit"):
            raise _err(f"Invalid multiview_op {mv_op!r}.")
        payload["multiview_op"] = mv_op
        if mv_op == "generate":
            if not image_url or prompt or image_urls or mv_id is not None:
                raise _err("tripo-multiview generate requires image_url only.")
            payload["image_url"] = image_url
        else:
            if mv_id is None or prompt or image_url or image_urls:
                raise _err("tripo-multiview edit requires source_multiview_job_id only.")
            raw_edits = opts.get("edit_view_prompts") or []
            if not isinstance(raw_edits, Sequence) or not (1 <= len(raw_edits) <= 4):
                raise _err("tripo-multiview edit requires 1..4 edit_view_prompts.")
            seen_views: set[str] = set()
            edits: list[dict[str, str]] = []
            for item in raw_edits:
                view = str(item.get("view") or "").strip()
                vp = str(item.get("prompt") or "").strip()
                if view not in ("front", "left", "back", "right") or view in seen_views:
                    raise _err(f"Invalid or duplicate multiview edit view {view!r}.")
                if not (1 <= len(vp) <= 1024):
                    raise _err("Each edit_view_prompts entry requires prompt of 1..1024 chars.")
                seen_views.add(view)
                edits.append({"view": view, "prompt": vp})
            payload["source_multiview_job_id"] = mv_id
            payload["edit_view_prompts"] = edits
    else:
        if prompt:
            payload["prompt"] = prompt
        if image_url:
            payload["image_url"] = image_url
        if image_urls:
            payload["image_urls"] = image_urls
        if mv_id is not None:
            payload["source_multiview_job_id"] = mv_id
        validate_generation_xor(payload)

    if model == "hunyuan-3d-3.1":
        if image_urls or mv_id is not None:
            raise _err("hunyuan-3d-3.1 supports only prompt or single image_url.")
        gen_type = str(opts.get("generate_type") or "Normal")
        if gen_type not in ("Normal", "Geometry"):
            raise _err(f"Invalid generate_type {gen_type!r}.")
        payload["generate_type"] = gen_type
        payload["enable_pbr"] = bool(opts.get("enable_pbr", False))
        if (fc := opts.get("face_count")) is not None:
            fc_int = int(fc)
            if not (40_000 <= fc_int <= 1_500_000):
                raise _err("hunyuan-3d-3.1 face_count must be in 40000..1500000.")
            payload["face_count"] = fc_int
        elif (qual := opts.get("quality")) is not None:
            if qual not in ("fast", "medium", "quality", "max", "ultra"):
                raise _err(f"Invalid hunyuan quality {qual!r}.")
            payload["quality"] = qual
    elif model == "hunyuan-3d-3.6":
        if image_urls and len(image_urls) > 8:
            raise _err("hunyuan-3d-3.6 supports at most 8 images in image_urls.")
        view_imgs = _normalize_hy36_view_images(opts.get("view_images"))
        if view_imgs:
            if not image_url or prompt or image_urls or mv_id is not None:
                raise _err("hunyuan-3d-3.6 view_images requires image_url as front view.")
            payload["view_images"] = view_imgs
        gen_type = str(opts.get("generate_type") or "Normal")
        if gen_type not in ("Normal", "Geometry"):
            raise _err(f"Invalid generate_type {gen_type!r}.")
        payload["generate_type"] = gen_type
        payload["enable_pbr"] = bool(opts.get("enable_pbr", False))
        if (fc := opts.get("face_count")) is not None:
            fc_int = int(fc)
            if isinstance(fc, bool) or not (1_000 <= fc_int <= 2_000_000):
                raise _err("hunyuan-3d-3.6 face_count must be in 1000..2000000.")
            payload["face_count"] = fc_int
        if opts.get("face_strict_mode") is not None:
            payload["face_strict_mode"] = bool(opts["face_strict_mode"])
        if (tres := opts.get("texture_resolution")) is not None:
            if str(tres) not in ("2k", "4k", "8k"):
                raise _err(f"Invalid texture_resolution {tres!r}.")
            payload["texture_resolution"] = str(tres)
        if (tfmt := opts.get("texture_format")) is not None:
            tfmt_s = str(tfmt)
            if tfmt_s not in ("jpeg", "jpg", "png", "webp"):
                raise _err(f"Invalid texture_format {tfmt!r}.")
            payload["texture_format"] = "jpeg" if tfmt_s == "jpg" else tfmt_s
        if opts.get("seamless_texture") is not None:
            payload["seamless_texture"] = bool(opts["seamless_texture"])
        if opts.get("bake_lighting") is not None:
            payload["bake_lighting"] = bool(opts["bake_lighting"])
        if (ao := opts.get("ao_strength")) is not None:
            ao_f = float(ao)
            if isinstance(ao, bool) or not math.isfinite(ao_f) or not (0.0 <= ao_f <= 1.0):
                raise _err("ao_strength must be in 0.0..1.0.")
            payload["ao_strength"] = ao_f
        if (style := opts.get("style")) is not None and str(style).strip() and str(style).strip() != "none":
            st = str(style).strip()
            if not prompt:
                raise _err("hunyuan-3d-3.6 style is only valid for text prompts.")
            if st not in ("sculpture", "cartoon", "cyberpunk", "qinghuaci", "china_style"):
                raise _err(f"Invalid hunyuan-3d-3.6 style {st!r}.")
            payload["style"] = st
    elif model == "meshy-v7.1":
        if mv_id is not None:
            raise _err("meshy-v7.1 does not accept source_multiview_job_id.")
        if prompt and len(prompt) > 600:
            raise _err("meshy-v7.1 prompt must be <= 600 characters.")
        if image_urls and len(image_urls) > 4:
            raise _err("meshy-v7.1 supports at most 4 reference images.")
        mtype = str(opts.get("model_type") or "standard")
        if mtype not in ("standard", "lowpoly", "smart-topology"):
            raise _err(f"Invalid meshy model_type {mtype!r}.")
        if image_urls and mtype != "standard":
            raise _err("meshy-v7.1 multi-image requires model_type='standard'.")
        topo = str(opts.get("topology") or "triangle")
        poly = opts.get("polycount")
        if mtype == "lowpoly":
            if poly is not None or topo != "triangle":
                raise _err("meshy-v7.1 lowpoly forbids polycount and quad topology.")
        else:
            if topo not in ("triangle", "quad"):
                raise _err(f"Invalid topology {topo!r}.")
            payload["topology"] = topo
            if poly is not None:
                p_int = int(poly)
                max_p = 15_000 if mtype == "smart-topology" else 300_000
                if not (100 <= p_int <= max_p):
                    raise _err(f"meshy-v7.1 ({mtype}) polycount must be in 100..{max_p}.")
                payload["polycount"] = p_int
        tex = bool(opts.get("texture", True))
        pbr = bool(opts.get("enable_pbr", False))
        if pbr and not tex:
            raise _err("meshy-v7.1 enable_pbr=True requires texture=True.")
        rig = bool(opts.get("enable_rigging", False))
        anim = bool(opts.get("enable_animation", False))
        if anim and not rig:
            raise _err("meshy-v7.1 enable_animation=True requires enable_rigging=True.")
        payload.update(
            {
                "model_type": mtype,
                "texture": tex,
                "enable_pbr": pbr,
                "enable_rigging": rig,
            }
        )
        if anim:
            act_id = int(opts.get("animation_action_id", 92))
            if not (0 <= act_id <= 696):
                raise _err("animation_action_id must be in 0..696.")
            payload["enable_animation"] = True
            payload["animation_action_id"] = act_id
    elif model == "tripo-h3.5":
        if mv_id is not None:
            raise _err("tripo-h3.5 does not support source_multiview_job_id.")
        if opts.get("topology") not in (None, "triangle") or str(opts.get("output_format") or "glb") != "glb":
            raise _err("tripo-h3.5 supports triangle topology and output_format='glb' only.")
        forbidden_h35 = [
            k
            for k in ("polycount", "smart_low_poly", "generate_parts", "auto_size", "delight", "negative_prompt", "model_seed")
            if opts.get(k) not in (None, False, "")
        ]
        if forbidden_h35:
            raise _err(f"tripo-h3.5 supports geometry_quality, texture, texture_quality, and enable_pbr only (got {forbidden_h35}).")
        tex = bool(opts.get("texture", True))
        pbr = bool(opts.get("enable_pbr", False))
        if pbr and not tex:
            raise _err("tripo-h3.5 enable_pbr=True requires texture=True.")
        geo_q = str(opts.get("geometry_quality") or "standard")
        if geo_q not in ("standard", "detailed"):
            raise _err(f"Invalid geometry_quality {geo_q!r}.")
        payload.update({"texture": tex, "enable_pbr": pbr, "geometry_quality": geo_q, "output_format": "glb"})
        if tex:
            tq = str(opts.get("texture_quality") or "standard")
            if tq not in ("fast", "standard", "detailed", "extreme"):
                raise _err(f"Invalid texture_quality {tq!r}.")
            payload["texture_quality"] = tq
    elif model in ("tripo-p1", "tripo-p2", "tripo-h3.1"):
        gen_parts = bool(opts.get("generate_parts", False))
        smart_lp = bool(opts.get("smart_low_poly", False))
        topo = str(opts.get("topology") or "triangle")
        geo_q = str(opts.get("geometry_quality") or "standard")
        out_fmt = str(opts.get("output_format") or "glb")
        tex = bool(opts.get("texture", True))
        pbr = bool(opts.get("enable_pbr", False))
        if gen_parts and model != "tripo-h3.1":
            raise _err("generate_parts is only supported on tripo-h3.1.")
        if smart_lp and model != "tripo-h3.1":
            raise _err("smart_low_poly is only supported on tripo-h3.1.")
        if geo_q not in ("standard", "detailed") or (geo_q == "detailed" and model != "tripo-h3.1"):
            raise _err(f"geometry_quality={geo_q!r} is not supported on {model}.")
        if topo not in ("triangle", "quad") or (topo == "quad" and model == "tripo-p1"):
            raise _err(f"topology={topo!r} is not supported on {model}.")
        if gen_parts:
            tex, pbr, topo, smart_lp, out_fmt = False, False, "triangle", False, "glb"
        if out_fmt not in ("glb", "fbx") or (out_fmt == "fbx" and not (model == "tripo-h3.1" and topo == "quad")):
            raise _err("output_format='fbx' is only supported on tripo-h3.1 with topology='quad'.")
        if pbr and not tex:
            raise _err("enable_pbr=True requires texture=True.")
        tq = str(opts.get("texture_quality") or "standard")
        if tq not in ("fast", "standard", "detailed", "extreme"):
            raise _err(f"Invalid texture_quality {tq!r}.")
        payload.update({"texture": tex, "enable_pbr": pbr, "output_format": out_fmt})
        if tex:
            payload["texture_quality"] = tq
        if model in ("tripo-p2", "tripo-h3.1"):
            payload["topology"] = topo
        if model == "tripo-h3.1":
            payload.update(
                {
                    "geometry_quality": geo_q,
                    "smart_low_poly": smart_lp,
                    "generate_parts": gen_parts,
                }
            )
            if opts.get("auto_size"):
                payload["auto_size"] = True
            if opts.get("delight") and tex:
                payload["delight"] = True
        neg = (opts.get("negative_prompt") or "").strip()
        if neg:
            if len(neg) > 255:
                raise _err("Tripo negative_prompt must be <= 255 characters.")
            payload["negative_prompt"] = neg
        if (orient := opts.get("orientation")) is not None:
            if orient not in ("default", "align_image"):
                raise _err(f"Invalid orientation {orient!r}.")
            payload["orientation"] = orient
        if (exp_orient := opts.get("export_orientation")) is not None:
            if exp_orient not in ("+x", "-x", "+y", "-y"):
                raise _err(f"Invalid export_orientation {exp_orient!r}.")
            payload["export_orientation"] = exp_orient
        if (mseed := opts.get("model_seed")) is not None:
            ms_int = int(mseed)
            if ms_int < 0:
                raise _err("model_seed must be >= 0.")
            payload["model_seed"] = ms_int
        if (poly := opts.get("polycount")) is not None:
            p_int = int(poly)
            if model == "tripo-h3.1":
                lo = 500 if smart_lp else 1_000
                hi = (10_000 if topo == "quad" else 20_000) if smart_lp else (150_000 if topo == "quad" else 2_000_000)
            elif model == "tripo-p2":
                lo, hi = 48, (25_000 if topo == "quad" else 50_000)
            else:
                lo, hi = 50, 20_000
            if not (lo <= p_int <= hi):
                raise _err(f"{model} polycount must be in {lo}..{hi}.")
            payload["polycount"] = p_int
    elif model == "rodin-v2.5":
        if mv_id is not None:
            raise _err("rodin-v2.5 does not accept source_multiview_job_id.")
        if image_urls and len(image_urls) > 5:
            raise _err("rodin-v2.5 supports at most 5 reference images.")
        variant = str(opts.get("variant") or "standard")
        if variant not in ("standard", "fast"):
            raise _err(f"Invalid rodin variant {variant!r}.")
        tier = opts.get("tier")
        valid_tiers = RODIN_FAST_TIERS if variant == "fast" else RODIN_STANDARD_TIERS
        if tier is not None and tier not in valid_tiers:
            raise _err(f"Invalid rodin tier {tier!r} for variant={variant!r}.")
        eff_tier = tier or RODIN_DEFAULT_TIER[variant]
        mesh_opt = str(opts.get("quality_mesh_option") or "Auto")
        allowed_meshes = rodin_allowed_mesh_options(variant, eff_tier)
        if mesh_opt not in allowed_meshes:
            raise _err(f"Invalid quality_mesh_option {mesh_opt!r} for {variant}/{eff_tier}.")
        high_pack = bool(opts.get("high_pack", False))
        if high_pack and (variant == "fast" or mesh_opt.endswith("Quad")):
            raise _err("rodin-v2.5 high_pack requires variant='standard' and non-Quad mesh option.")
        is_micro = bool(opts.get("is_micro", False))
        if is_micro and eff_tier != "Gen-2.5-Extreme-High":
            raise _err("rodin-v2.5 is_micro=True requires tier='Gen-2.5-Extreme-High'.")
        out_fmt = str(opts.get("output_format") or "glb")
        if out_fmt not in ("glb", "fbx", "obj", "usdz", "stl"):
            raise _err(f"Invalid rodin output_format {out_fmt!r}.")
        payload.update(
            {
                "variant": variant,
                "quality_mesh_option": mesh_opt,
                "high_pack": high_pack,
                "is_micro": is_micro,
                "output_format": out_fmt,
                "enable_pbr": bool(opts.get("enable_pbr", True)),
                "tpose": bool(opts.get("tpose", False)),
                "hd_texture": bool(opts.get("hd_texture", False)),
                "texture_delight": bool(opts.get("texture_delight", False)),
                "enable_creative_mode": bool(opts.get("enable_creative_mode", False)),
            }
        )
        if tier is not None:
            payload["tier"] = tier
        if (tmode := opts.get("texture_mode")) is not None:
            if tmode not in ("legacy", "extreme-low", "low", "medium", "high"):
                raise _err(f"Invalid rodin texture_mode {tmode!r}.")
            payload["texture_mode"] = tmode
        if (seed := opts.get("seed")) is not None:
            s_int = int(seed)
            if not (0 <= s_int <= 65535):
                raise _err("rodin-v2.5 seed must be in 0..65535.")
            payload["seed"] = s_int
    elif model == "tripo-splat":
        if not image_url or prompt or image_urls or mv_id is not None:
            raise _err("tripo-splat requires a single image_url only.")
        if opts.get("output_format") not in (None, "glb"):
            raise _err("tripo-splat requires output_format='glb' (never 'splat').")
        payload["output_format"] = "glb"
        if (mseed := opts.get("model_seed")) is not None:
            ms_int = int(mseed)
            if ms_int < 0:
                raise _err("model_seed must be >= 0.")
            payload["model_seed"] = ms_int
    elif model == "idol":
        if not image_url or prompt or image_urls or mv_id is not None:
            raise _err("idol requires a single image_url only.")
        if opts.get("output_format") not in (None, "glb"):
            raise _err("idol requires output_format='glb' (never 'splat').")
        itype = str(opts.get("image_type") or "synthetic")
        if itype not in ("synthetic", "real"):
            raise _err(f"Invalid idol image_type {itype!r}.")
        ngauss = int(opts.get("num_gaussians", 262_144))
        if not (32_768 <= ngauss <= 1_048_576):
            raise _err("idol num_gaussians must be in 32768..1048576.")
        steps = int(opts.get("num_inference_steps", 50))
        if not (1 <= steps <= 50):
            raise _err("idol num_inference_steps must be in 1..50.")
        cfg = float(opts.get("guidance_scale", 3.0))
        if not (0.0 <= cfg <= 10.0):
            raise _err("idol guidance_scale must be in 0.0..10.0.")
        payload.update(
            {
                "output_format": "glb",
                "image_type": itype,
                "num_gaussians": ngauss,
                "num_inference_steps": steps,
                "guidance_scale": cfg,
            }
        )
        if opts.get("enable_safety_checker") is not None:
            payload["enable_safety_checker"] = bool(opts["enable_safety_checker"])
        if (seed := opts.get("seed")) is not None:
            s_int = int(seed)
            if not (0 <= s_int <= 2_147_483_647):
                raise _err("idol seed must be in 0..2147483647.")
            payload["seed"] = s_int
    elif model == "idol-max":
        if not image_url or prompt or image_urls or mv_id is not None:
            raise _err("idol-max requires a single image_url only.")
        if opts.get("output_format") not in (None, "glb"):
            raise _err("idol-max requires output_format='glb'.")
        variant = str(opts.get("idol_variant") or "max")
        if variant not in ("max", "turbo"):
            raise _err(f"Invalid idol_variant {variant!r}; expected 'max' or 'turbo'.")
        raw_res = opts.get("mesh_resolution", 1024)
        mesh_res = int(raw_res)
        if isinstance(raw_res, bool) or mesh_res not in (128, 256, 512, 768, 1024, 1536):
            raise _err(f"Invalid idol-max mesh_resolution {raw_res!r}.")
        rig = bool(opts.get("enable_rigging", False))
        anims = _parse_idol_anims(opts.get("idol_animations"))
        if anims and not rig:
            raise _err("idol-max idol_animations require enable_rigging=True.")
        itype = str(opts.get("image_type") or "synthetic")
        if itype not in ("synthetic", "real"):
            raise _err(f"Invalid idol image_type {itype!r}.")
        ngauss = int(opts.get("num_gaussians", 262_144))
        if not (32_768 <= ngauss <= 1_048_576):
            raise _err("idol-max num_gaussians must be in 32768..1048576.")
        steps = int(opts.get("num_inference_steps", 50))
        if not (1 <= steps <= 50):
            raise _err("idol-max num_inference_steps must be in 1..50.")
        cfg = float(opts.get("guidance_scale", 3.0))
        if not (0.0 <= cfg <= 10.0):
            raise _err("idol-max guidance_scale must be in 0.0..10.0.")
        payload.update(
            {
                "output_format": "glb",
                "idol_variant": variant,
                "mesh_resolution": mesh_res,
                "enable_pbr": bool(opts.get("enable_pbr", False)),
                "enable_rigging": rig,
                "enable_usdz": bool(opts.get("enable_usdz", False)),
                "image_type": itype,
                "num_gaussians": ngauss,
                "num_inference_steps": steps,
                "guidance_scale": cfg,
            }
        )
        if anims:
            payload["idol_animations"] = anims
        if opts.get("enable_safety_checker") is not None:
            payload["enable_safety_checker"] = bool(opts["enable_safety_checker"])
        if (seed := opts.get("seed")) is not None:
            s_int = int(seed)
            if not (0 <= s_int <= 2_147_483_647):
                raise _err("idol-max seed must be in 0..2147483647.")
            payload["seed"] = s_int
    elif model not in GENERATION_MODEL_IDS:
        for k, v in opts.items():
            if k in {"model", "prompt", "image_url", "image_urls", "source_multiview_job_id", "max_cost_rub"} or v is None:
                continue
            if k.endswith("_url") and isinstance(v, str):
                checked = check_bare_upload_key(v, k)
                if checked:
                    payload[k] = checked
            elif k.endswith("_urls") and isinstance(v, Sequence) and not isinstance(v, (str, bytes)):
                checked_l = clean_upload_key_list([str(x) for x in v], k)
                if checked_l:
                    payload[k] = checked_l
            else:
                payload[k] = v

    if opts.get("max_cost_rub") is not None:
        payload["max_cost_rub"] = round(float(opts["max_cost_rub"]), 2)
    return payload
