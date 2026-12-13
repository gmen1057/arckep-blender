# SPDX-License-Identifier: MIT
"""Standalone MIT payload builders, live catalog parser, and ``/api/v1/models3d`` validators."""

from __future__ import annotations

import math
import re
from collections.abc import Mapping, Sequence
from typing import Any

MAX_MESH_UPLOAD_BYTES = 150 * 1024 * 1024  # 150 MiB
MESHY_RETEXTURE_MAX_BYTES = 30 * 1024 * 1024  # 30 MiB
HUNYUAN_TOOLS_MAX_BYTES = 200 * 1024 * 1024  # 200 MiB (rig: 60 MiB checked on server/client)
HUNYUAN_RIG_MAX_BYTES = 60 * 1024 * 1024  # 60 MiB
MAX_IMAGE_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MiB

GENERATION_MODEL_IDS = frozenset(
    {
        "hunyuan-3d-3.6",
        "tripo-h3.5",
        "rodin-v2.5",
        "meshy-v7.1",
        "tripo-h3.1",
        "idol-max",
        "hunyuan-3d-3.1",
        "tripo-p2",
        "tripo-p1",
        "tripo-multiview",
        "tripo-splat",
        "idol",
    }
)
KNOWN_PROCESS_ONLY_MODELS = frozenset({"meshy-v7-retexture", "meshy-n1-retexture", "hunyuan-3d-tools"})
PROCESS_ENGINES = ("tripo", "hunyuan")
PROCESS_OP_IDS = frozenset(
    {"texture", "decimate", "uv", "segment", "smartsegment", "complete", "rig", "retarget", "rig_and_retarget", "convert"}
)
HUNYUAN_TOOL_OP_IDS = frozenset({"convert", "decimate", "segment", "texture", "rig", "uv"})
_PROCESS_ONLY_MODES = frozenset(
    {"retexture", "convert", "decimate", "segment", "smartsegment", "complete", "texture", "rig", "retarget", "rig_and_retarget", "uv"}
)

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
RODIN_MESH_BY_VARIANT: dict[str, tuple[str, ...]] = {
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
HUNYUAN36_EXTRA_VIEWS = ("left", "back", "right", "top", "bottom", "left_front", "right_front")
HUNYUAN36_STYLES = ("sculpture", "cartoon", "cyberpunk", "qinghuaci", "china_style")
IDOL_MAX_VARIANTS = ("max", "turbo")
IDOL_MAX_MESH_RESOLUTIONS = (128, 256, 512, 768, 1024, 1536)
IDOL_MAX_ANIMATIONS = ("walk", "run", "jump", "idle")

BUILTIN_MODEL3D_CATALOG: tuple[dict[str, Any], ...] = (
    {"id": "hunyuan-3d-3.6", "type": "model3d", "name": "Hunyuan 3D 3.6", "modes": ["text_to_3d", "image_to_3d", "multiview_to_3d"], "max_reference_images": 8, "output_formats": ["glb", "obj"]},
    {"id": "tripo-h3.5", "type": "model3d", "name": "Tripo H3.5 Preview", "modes": ["text_to_3d", "image_to_3d", "multiview_to_3d"], "max_reference_images": 4, "output_formats": ["glb"]},
    {"id": "tripo-h3.1", "type": "model3d", "name": "Tripo H3.1", "modes": ["text_to_3d", "image_to_3d", "multiview_to_3d"], "max_reference_images": 4, "output_formats": ["glb", "fbx"]},
    {"id": "rodin-v2.5", "type": "model3d", "name": "Rodin 2.5", "modes": ["text_to_3d", "image_to_3d", "multi_image_to_3d"], "max_reference_images": 5, "output_formats": ["glb", "fbx", "obj", "usdz", "stl"]},
    {"id": "meshy-v7.1", "type": "model3d", "name": "Meshy 7.1", "modes": ["text_to_3d", "image_to_3d", "multi_image_to_3d"], "max_reference_images": 4, "output_formats": ["glb"]},
    {"id": "idol-max", "type": "model3d", "name": "Idol Max", "modes": ["image_to_3d"], "requires_reference_image": True, "max_reference_images": 1, "output_formats": ["glb", "usdz"]},
    {"id": "hunyuan-3d-3.1", "type": "model3d", "name": "Hunyuan 3D 3.1 Pro", "modes": ["text_to_3d", "image_to_3d"], "max_reference_images": 1, "output_formats": ["glb"]},
    {"id": "tripo-p2", "type": "model3d", "name": "Tripo P2 Game-Ready", "modes": ["text_to_3d", "image_to_3d", "multiview_to_3d"], "max_reference_images": 4, "output_formats": ["glb"]},
    {"id": "tripo-p1", "type": "model3d", "name": "Tripo P1 Low-Poly", "modes": ["text_to_3d", "image_to_3d", "multiview_to_3d"], "max_reference_images": 4, "output_formats": ["glb"]},
    {"id": "tripo-multiview", "type": "model3d", "name": "Tripo Multiview", "modes": ["image_to_multiview", "edit_multiview"], "max_reference_images": 1, "output_formats": ["multiview"]},
    {"id": "tripo-splat", "type": "model3d", "name": "Tripo Gaussian Splat", "modes": ["image_to_splat"], "requires_reference_image": True, "max_reference_images": 1, "output_formats": ["splat"]},
    {"id": "idol", "type": "model3d", "name": "Sperid Labs Idol (Splat)", "modes": ["image_to_splat", "image_to_3d"], "requires_reference_image": True, "max_reference_images": 1, "output_formats": ["splat", "ply", "glb"]},
    {"id": "meshy-v7-retexture", "type": "model3d", "name": "Meshy 7 Retexture", "modes": ["retexture"], "max_reference_images": 1, "output_formats": ["glb"]},
    {"id": "meshy-n1-retexture", "type": "model3d", "name": "Meshy N1 Retexture", "modes": ["retexture"], "requires_reference_image": True, "max_reference_images": 4, "output_formats": ["glb"]},
    {"id": "hunyuan-3d-tools", "type": "model3d", "name": "Hunyuan 3D Tools", "modes": ["convert", "decimate", "segment", "texture", "rig", "uv"], "max_reference_images": 1, "output_formats": ["glb", "fbx", "usdz", "stl", "obj", "mp4", "gif"]},
)

_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
_FORBIDDEN_PROCESS_TYPOS = {
    "target_face_count": "Use 'face_limit' instead of 'target_face_count'.",
    "prompt": "Use 'texture_prompt' instead of 'prompt' for retexturing.",
    "animation_preset": "Use 'animations' (list[str]) instead of 'animation_preset'.",
    "format": "Use 'convert_format' or 'out_format' instead of 'format'.",
}
_AXES = ("+x", "-x", "+y", "-y")
_TEX_QUAL = ("fast", "standard", "detailed", "extreme")


class ArcKepApiError(Exception):
    """Structured error raised on ``/api/v1`` HTTP, transport, or validation failures."""

    def __init__(self, status_code: int, error_code: str, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(f"[{status_code} {error_code}] {message}")
        self.status_code, self.error_code, self.message, self.details = status_code, error_code, message, details


class ArcKepValidationError(ArcKepApiError, ValueError):
    """Client-side pre-flight validation error raised before calling ``/api/v1``."""


def _invalid(message: str) -> ArcKepValidationError:
    return ArcKepValidationError(400, "INVALID_PARAMETER", message)


def _is_process_only_entry(entry: Mapping[str, Any]) -> bool:
    mid = str(entry.get("id") or "").strip()
    if mid in KNOWN_PROCESS_ONLY_MODELS:
        return True
    raw_modes = entry.get("modes")
    if isinstance(raw_modes, Sequence) and not isinstance(raw_modes, (str, bytes)):
        modes = {str(m).strip() for m in raw_modes if str(m).strip()}
        if modes and modes.issubset(_PROCESS_ONLY_MODES):
            return True
    return False


def parse_live_model3d_catalog(response: Mapping[str, Any] | None) -> dict[str, Any]:
    """Classify ``GET /api/v1/models`` entries into live generation and post-processing catalogs."""
    raw_data = response.get("data") if isinstance(response, Mapping) else None
    rows = [dict(r) for r in raw_data if isinstance(r, Mapping) and (r.get("type") in ("model3d", "3d", None))] if isinstance(raw_data, list) else []
    model3d_rows = [r for r in rows if r.get("type") in ("model3d", "3d")] or ([dict(r) for r in BUILTIN_MODEL3D_CATALOG] if not rows else [])
    gen_models: list[dict[str, Any]] = []
    proc_models: list[dict[str, Any]] = []
    for row in model3d_rows:
        mid = str(row.get("id") or "").strip()
        if not mid:
            continue
        if _is_process_only_entry(row):
            proc_models.append(row)
        else:
            gen_models.append(row)
    tex_models = ["tripo"]
    for row in proc_models:
        mid = str(row.get("id") or "")
        modes = set(row.get("modes") or ()) if isinstance(row.get("modes"), list) else set()
        if ("retexture" in modes or mid.endswith("-retexture")) and mid not in tex_models:
            tex_models.append(mid)
    for fallback_tex in ("meshy-v7-retexture", "meshy-n1-retexture"):
        if not proc_models and fallback_tex not in tex_models:
            tex_models.append(fallback_tex)
    engines = ["tripo", "hunyuan"] if (not proc_models or any(r.get("id") == "hunyuan-3d-tools" for r in proc_models)) else ["tripo"]
    return {
        "generation_models": gen_models,
        "generation_model_ids": [str(m["id"]) for m in gen_models],
        "process_models": proc_models,
        "process_model_ids": [str(m["id"]) for m in proc_models],
        "process_engines": engines,
        "texture_models": tex_models,
        "tripo_operations": sorted(PROCESS_OP_IDS),
        "hunyuan_operations": sorted(HUNYUAN_TOOL_OP_IDS),
    }


def _choice(val: Any, allowed: Sequence[str], name: str) -> str:
    if (s := str(val)) not in allowed:
        raise _invalid(f"Invalid {name} {s!r}; expected one of {tuple(allowed)}.")
    return s


def _int_choice(val: Any, allowed: Sequence[int], name: str) -> int:
    if isinstance(val, bool) or (i := int(val)) not in allowed:
        raise _invalid(f"Invalid {name} {val!r}; expected one of {tuple(allowed)}.")
    return i


def _int_range(val: Any, lo: int, hi: int, name: str) -> int:
    if isinstance(val, bool) or not (lo <= (i := int(val)) <= hi):
        raise _invalid(f"{name} must be an integer in {lo}..{hi}.")
    return i


def _float_range(val: Any, lo: float, hi: float, name: str) -> float:
    if isinstance(val, bool) or not math.isfinite(f := float(val)) or not (lo <= f <= hi):
        raise _invalid(f"{name} must be a number in {lo}..{hi}.")
    return f


def _put_choice(dst: dict[str, Any], opts: Mapping[str, Any], key: str, allowed: Sequence[str]) -> None:
    if (v := opts.get(key)) is not None:
        dst[key] = _choice(v, allowed, key)


def _put_int(dst: dict[str, Any], opts: Mapping[str, Any], key: str, lo: int, hi: int) -> None:
    if (v := opts.get(key)) is not None:
        dst[key] = _int_range(v, lo, hi, key)


def rodin_allowed_mesh_options(variant: str, tier: str | None = None) -> list[str]:
    _choice(variant, ("standard", "fast"), "variant")
    eff_tier = tier or RODIN_DEFAULT_TIER[variant]
    if eff_tier == "Gen-2.5-Minimum":
        return ["Auto"]
    allowed = ["Auto"]
    for opt in RODIN_MESH_BY_VARIANT[variant][1:]:
        amt, kind = opt.split(" ")
        cnt = int(amt[:-1]) * (1_000 if amt[-1] == "K" else 1_000_000)
        if kind == "Triangle" and variant == "standard":
            high = eff_tier in ("Gen-2.5-High", "Gen-2.5-Extreme-High")
            if cnt > (2_000_000 if high else 1_000_000) or (high and cnt < 20_000):
                continue
        allowed.append(opt)
    return allowed


def ensure_bare_upload_key(ref: str | None, field_name: str) -> str | None:
    if ref is None or not (cleaned := str(ref).strip()):
        return None
    if cleaned.startswith(("http://", "https://")):
        raise _invalid(f"{field_name} must be a bare upload 'key' from POST /uploads, never an HTTP URL.")
    return cleaned


def clean_upload_key_list(refs: Sequence[str] | None, field_name: str) -> list[str] | None:
    if not refs:
        return None
    out = [ensure_bare_upload_key(item, field_name) for item in refs]
    if any(not k for k in out):
        raise _invalid(f"{field_name} must not contain empty string slots for this model.")
    return [k for k in out if k]


def normalize_tripo_view_keys(refs: Sequence[str] | None, *, require_front: bool, min_filled: int) -> list[str] | None:
    if not refs:
        return None
    if len(refs) > 4:
        raise _invalid("Tripo image_urls supports at most 4 positional slots [front, left, back, right].")
    slots = [ensure_bare_upload_key(r, "image_urls") or "" for r in refs]
    if (filled := sum(1 for s in slots if s)) == 0:
        return None
    if filled < min_filled or (require_front and not slots[0]):
        raise _invalid(f"Tripo image_urls requires >={min_filled} view(s)" + (" and Front at slot 0." if require_front else "."))
    return slots


def _normalize_hunyuan36_view_images(raw_views: Any) -> list[dict[str, str]] | None:
    if not raw_views:
        return None
    if not isinstance(raw_views, Sequence) or isinstance(raw_views, (str, bytes)):
        raise _invalid("view_images must be a list of {'view': ..., 'image_url': ...} mappings.")
    if len(raw_views) > len(HUNYUAN36_EXTRA_VIEWS):
        raise _invalid(f"hunyuan-3d-3.6 supports at most {len(HUNYUAN36_EXTRA_VIEWS)} extra view_images.")
    seen: set[str] = set()
    cleaned: list[dict[str, str]] = []
    for item in raw_views:
        if not isinstance(item, Mapping):
            raise _invalid("Each view_images item must be a mapping with 'view' and 'image_url'.")
        view = _choice(str(item.get("view") or "").strip(), HUNYUAN36_EXTRA_VIEWS, "view")
        if view in seen:
            raise _invalid(f"Duplicate view {view!r} in view_images.")
        key = ensure_bare_upload_key(item.get("image_url"), f"view_images[{view}]")
        if not key:
            raise _invalid(f"view_images[{view}] requires a non-empty bare upload key.")
        seen.add(view)
        cleaned.append({"view": view, "image_url": key})
    return cleaned


def _parse_idol_animations(raw: Any) -> list[str]:
    if raw is None or raw == "" or raw == []:
        return []
    items = [p.strip() for p in raw.split(",") if p.strip()] if isinstance(raw, str) else (list(raw) if isinstance(raw, Sequence) else None)
    if items is None:
        raise _invalid("idol_animations must be a list or comma-separated string of animation names.")
    out: list[str] = []
    for item in items:
        name = _choice(str(item).strip(), IDOL_MAX_ANIMATIONS, "idol_animations")
        if name not in out:
            out.append(name)
    return out


def validate_generation_xor(payload: Mapping[str, Any]) -> None:
    mv_id = payload.get("source_multiview_job_id")
    count = sum(
        (
            isinstance(payload.get("prompt"), str) and bool(payload["prompt"].strip()),
            isinstance(payload.get("image_url"), str) and bool(payload["image_url"].strip()),
            isinstance(payload.get("image_urls"), (list, tuple)) and len(payload["image_urls"]) > 0,
            mv_id is not None and not isinstance(mv_id, bool),
        )
    )
    if count != 1:
        raise _invalid("Provide exactly one of: prompt, image_url, image_urls, or source_multiview_job_id.")


def validate_rig_check_xor(source_job_id: int | None, model_url: str | None) -> dict[str, Any]:
    has_job = source_job_id is not None and not isinstance(source_job_id, bool)
    key = ensure_bare_upload_key(model_url, "model_url")
    if has_job == bool(key):
        raise _invalid("Provide exactly one of source_job_id or model_url.")
    if has_job:
        return {"source_job_id": int(source_job_id)}  # type: ignore[arg-type]
    assert key is not None
    if key.lower().endswith((".gltf", ".zip")):
        raise _invalid("rig-check forbids .gltf and .zip; upload binary .glb instead.")
    return {"model_url": key}


def validate_process_source(payload: Mapping[str, Any]) -> None:
    if not (op := str(payload.get("operation") or "").strip()):
        raise _invalid("Process payload requires 'operation'.")
    engine = str(payload.get("engine") or "tripo").strip()
    raw_job = payload.get("source_job_id")
    has_job = raw_job is not None and not isinstance(raw_job, bool)
    has_model = isinstance(payload.get("model_url"), str) and bool(payload["model_url"].strip())
    if engine == "hunyuan":
        if has_job == has_model:
            raise _invalid("Hunyuan 3D tools require exactly one of source_job_id or model_url (.glb).")
        return
    if op == "smartsegment" and payload.get("seg_type") == "image":
        if not (isinstance(payload.get("image_url"), str) and payload["image_url"].strip()) or has_job or has_model:
            raise _invalid("smartsegment with seg_type='image' requires image_url and no mesh source.")
    elif op in ("retarget", "complete"):
        if not has_job or has_model:
            raise _invalid(f"Operation {op!r} requires source_job_id from an owned ArcKep generation.")
    elif has_job == has_model:
        raise _invalid("Provide exactly one of source_job_id or model_url.")


def _sanitize_passthrough_options(dst: dict[str, Any], opts: Mapping[str, Any], skip_keys: frozenset[str]) -> None:
    for key, val in opts.items():
        if key in skip_keys or val is None:
            continue
        if key.endswith("_url") and isinstance(val, str):
            checked = ensure_bare_upload_key(val, key)
            if checked:
                dst[key] = checked
        elif key.endswith("_urls") and isinstance(val, Sequence) and not isinstance(val, (str, bytes)):
            checked_list = clean_upload_key_list([str(x) for x in val], key)
            if checked_list:
                dst[key] = checked_list
        else:
            dst[key] = val


def build_generation_payload(model: str, *, allow_unknown_model: bool = True, **opts: Any) -> dict[str, Any]:
    """Build a validated ``/models3d/{estimate,generations}`` payload (forward-compatible for new live models)."""
    model = (model or "").strip()
    if model in ("meshy-v7-retexture", "meshy-n1-retexture"):
        raise _invalid(f"Model {model!r} is only valid via /models3d/process/* with operation='texture'.")
    if model == "hunyuan-3d-tools":
        raise _invalid("Model 'hunyuan-3d-tools' is only valid via /models3d/process/* with engine='hunyuan'.")
    if model not in GENERATION_MODEL_IDS:
        if not allow_unknown_model or not _SLUG_RE.fullmatch(model):
            raise _invalid(f"Unsupported 3D generation model {model!r}.")

    prompt = (opts.get("prompt") or "").strip() or None
    if prompt and len(prompt) > 1024:
        raise _invalid("prompt must be <= 1024 characters.")
    image_url = ensure_bare_upload_key(opts.get("image_url"), "image_url")
    is_tripo = model in ("tripo-p1", "tripo-p2", "tripo-h3.1", "tripo-h3.5")
    image_urls = (
        normalize_tripo_view_keys(opts.get("image_urls"), require_front=True, min_filled=2)
        if is_tripo
        else clean_upload_key_list(opts.get("image_urls"), "image_urls")
    )
    mv_id = int(raw_mv) if (raw_mv := opts.get("source_multiview_job_id")) not in (None, 0, False, "") else None
    payload: dict[str, Any] = {"model": model}

    if model == "tripo-multiview":
        mv_op = _choice(opts.get("multiview_op") or "generate", ("generate", "edit"), "multiview_op")
        payload["multiview_op"] = mv_op
        if mv_op == "generate":
            if not image_url or prompt or image_urls or mv_id is not None:
                raise _invalid("tripo-multiview generate requires image_url only.")
            payload["image_url"] = image_url
        else:
            raw_edits = opts.get("edit_view_prompts") or []
            if mv_id is None or prompt or image_url or image_urls or not isinstance(raw_edits, Sequence) or not (1 <= len(raw_edits) <= 4):
                raise _invalid("tripo-multiview edit requires source_multiview_job_id and 1..4 edit_view_prompts.")
            seen, edits = set(), []
            for entry in raw_edits:
                if not isinstance(entry, Mapping):
                    raise _invalid("edit_view_prompts items must be mappings with 'view' and 'prompt'.")
                view = _choice(str(entry.get("view") or "").strip(), ("front", "left", "back", "right"), "view")
                if view in seen or not (1 <= len(vp := str(entry.get("prompt") or "").strip()) <= 1024):
                    raise _invalid(f"Duplicate view {view!r} or invalid edit prompt length.")
                seen.add(view)
                edits.append({"view": view, "prompt": vp})
            payload.update(source_multiview_job_id=mv_id, edit_view_prompts=edits)
    else:
        payload.update(
            {
                k: v
                for k, v in (
                    ("prompt", prompt),
                    ("image_url", image_url),
                    ("image_urls", image_urls),
                    ("source_multiview_job_id", mv_id),
                )
                if v is not None
            }
        )
        validate_generation_xor(payload)

    if model == "hunyuan-3d-3.1":
        if image_urls or mv_id is not None:
            raise _invalid("hunyuan-3d-3.1 supports only prompt or single image_url.")
        payload.update(
            generate_type=_choice(opts.get("generate_type") or "Normal", ("Normal", "Geometry"), "generate_type"),
            enable_pbr=bool(opts.get("enable_pbr", False)),
        )
        if opts.get("face_count") is not None:
            _put_int(payload, opts, "face_count", 40_000, 1_500_000)
        else:
            _put_choice(payload, opts, "quality", ("fast", "medium", "quality", "max", "ultra"))
    elif model == "hunyuan-3d-3.6":
        if image_urls and len(image_urls) > 8:
            raise _invalid("hunyuan-3d-3.6 supports at most 8 images in image_urls.")
        view_imgs = _normalize_hunyuan36_view_images(opts.get("view_images"))
        if view_imgs:
            if not image_url or prompt or image_urls or mv_id is not None:
                raise _invalid("hunyuan-3d-3.6 view_images requires image_url as the front view (without prompt/image_urls).")
            payload["view_images"] = view_imgs
        gen_type = _choice(opts.get("generate_type") or "Normal", ("Normal", "Geometry"), "generate_type")
        payload.update(generate_type=gen_type, enable_pbr=bool(opts.get("enable_pbr", False)))
        _put_int(payload, opts, "face_count", 1_000, 2_000_000)
        if opts.get("face_strict_mode") is not None:
            payload["face_strict_mode"] = bool(opts["face_strict_mode"])
        _put_choice(payload, opts, "texture_resolution", ("2k", "4k", "8k"))
        if (tfmt := opts.get("texture_format")) is not None:
            chosen_fmt = _choice(tfmt, ("jpeg", "jpg", "png", "webp"), "texture_format")
            payload["texture_format"] = "jpeg" if chosen_fmt == "jpg" else chosen_fmt
        if opts.get("seamless_texture") is not None:
            payload["seamless_texture"] = bool(opts["seamless_texture"])
        if opts.get("bake_lighting") is not None:
            payload["bake_lighting"] = bool(opts["bake_lighting"])
        if opts.get("ao_strength") is not None:
            payload["ao_strength"] = _float_range(opts["ao_strength"], 0.0, 1.0, "ao_strength")
        if (style := opts.get("style")) is not None and str(style).strip():
            if not prompt:
                raise _invalid("hunyuan-3d-3.6 style is only supported for text-to-3D prompts.")
            payload["style"] = _choice(str(style).strip(), HUNYUAN36_STYLES, "style")
    elif model == "meshy-v7.1":
        mtype = _choice(opts.get("model_type") or "standard", ("standard", "lowpoly", "smart-topology"), "model_type")
        if mv_id is not None or (prompt and len(prompt) > 600) or (image_urls and (len(image_urls) > 4 or mtype != "standard")):
            raise _invalid("meshy-v7.1 requires prompt<=600 or 1..4 images with model_type='standard'.")
        topo, poly = str(opts.get("topology") or "triangle"), opts.get("polycount")
        if mtype == "lowpoly":
            if poly is not None or topo != "triangle":
                raise _invalid("meshy-v7.1 lowpoly forbids polycount and quad topology.")
        else:
            payload["topology"] = _choice(topo, ("triangle", "quad"), "topology")
            _put_int(payload, opts, "polycount", 100, 15_000 if mtype == "smart-topology" else 300_000)
        tex = bool(opts.get("texture", True))
        pbr = bool(opts.get("enable_pbr", False))
        rig = bool(opts.get("enable_rigging", False))
        anim = bool(opts.get("enable_animation", False))
        if (pbr and not tex) or (anim and not rig):
            raise _invalid("meshy-v7.1 enable_pbr requires texture=True; enable_animation requires enable_rigging=True.")
        payload.update(
            model_type=mtype,
            texture=tex,
            enable_pbr=pbr,
            enable_rigging=rig,
            **({"enable_animation": True, "animation_action_id": _int_range(opts.get("animation_action_id", 92), 0, 696, "animation_action_id")} if anim else {}),
        )
    elif model == "tripo-h3.5":
        if mv_id is not None:
            raise _invalid("tripo-h3.5 does not support source_multiview_job_id; pass prompt, image_url, or image_urls.")
        if opts.get("topology") not in (None, "triangle") or str(opts.get("output_format") or "glb") != "glb":
            raise _invalid("tripo-h3.5 supports triangle topology and output_format='glb' only.")
        forbidden_h35 = [
            k
            for k in ("polycount", "smart_low_poly", "generate_parts", "auto_size", "delight", "negative_prompt", "model_seed")
            if opts.get(k) not in (None, False, "")
        ]
        if forbidden_h35:
            raise _invalid(f"tripo-h3.5 supports geometry_quality, texture, texture_quality, and enable_pbr only (got {forbidden_h35}).")
        tex = bool(opts.get("texture", True))
        pbr = bool(opts.get("enable_pbr", False))
        if pbr and not tex:
            raise _invalid("tripo-h3.5 enable_pbr requires texture=True.")
        geo_q = _choice(opts.get("geometry_quality") or "standard", ("standard", "detailed"), "geometry_quality")
        payload.update(
            texture=tex,
            enable_pbr=pbr,
            geometry_quality=geo_q,
            output_format="glb",
            **({"texture_quality": _choice(opts.get("texture_quality") or "standard", _TEX_QUAL, "texture_quality")} if tex else {}),
        )
    elif is_tripo:
        gen_parts, smart_lp = bool(opts.get("generate_parts", False)), bool(opts.get("smart_low_poly", False))
        topo = _choice(opts.get("topology") or "triangle", ("triangle", "quad"), "topology")
        geo_q = _choice(opts.get("geometry_quality") or "standard", ("standard", "detailed"), "geometry_quality")
        out_fmt = _choice(opts.get("output_format") or "glb", ("glb", "fbx"), "output_format")
        tex, pbr = bool(opts.get("texture", True)), bool(opts.get("enable_pbr", False))
        if (model != "tripo-h3.1" and (gen_parts or smart_lp or geo_q != "standard")) or (model == "tripo-p1" and topo != "triangle"):
            raise _invalid(f"Unsupported Tripo topology/parts/geometry options for {model}.")
        if gen_parts:
            tex, pbr, topo, smart_lp, out_fmt = False, False, "triangle", False, "glb"
        if (out_fmt == "fbx" and not (model == "tripo-h3.1" and topo == "quad")) or (pbr and not tex):
            raise _invalid("Tripo fbx requires tripo-h3.1+quad, and enable_pbr requires texture=True.")
        payload.update(
            texture=tex,
            enable_pbr=pbr,
            output_format=out_fmt,
            **({"texture_quality": _choice(opts.get("texture_quality") or "standard", _TEX_QUAL, "texture_quality")} if tex else {}),
            **({"topology": topo} if model in ("tripo-p2", "tripo-h3.1") else {}),
        )
        if model == "tripo-h3.1":
            payload.update(
                geometry_quality=geo_q,
                smart_low_poly=smart_lp,
                generate_parts=gen_parts,
                **({"auto_size": True} if opts.get("auto_size") else {}),
                **({"delight": True} if (opts.get("delight") and tex) else {}),
            )
        if neg := (opts.get("negative_prompt") or "").strip():
            if len(neg) > 255:
                raise _invalid("Tripo negative_prompt must be <= 255 characters.")
            payload["negative_prompt"] = neg
        _put_choice(payload, opts, "orientation", ("default", "align_image"))
        _put_choice(payload, opts, "export_orientation", _AXES)
        _put_int(payload, opts, "model_seed", 0, 2_147_483_647)
        lo = (500 if smart_lp else 1_000) if model == "tripo-h3.1" else (48 if model == "tripo-p2" else 50)
        hi = (
            ((10_000 if topo == "quad" else 20_000) if smart_lp else (150_000 if topo == "quad" else 2_000_000))
            if model == "tripo-h3.1"
            else ((25_000 if topo == "quad" else 50_000) if model == "tripo-p2" else 20_000)
        )
        _put_int(payload, opts, "polycount", lo, hi)
    elif model == "rodin-v2.5":
        if mv_id is not None or (image_urls and len(image_urls) > 5):
            raise _invalid("rodin-v2.5 supports prompt or 1..5 images (no source_multiview_job_id).")
        variant = _choice(opts.get("variant") or "standard", ("standard", "fast"), "variant")
        if (tier := opts.get("tier")) is not None:
            _choice(tier, RODIN_FAST_TIERS if variant == "fast" else RODIN_STANDARD_TIERS, "tier")
        eff_tier = tier or RODIN_DEFAULT_TIER[variant]
        mesh_opt = _choice(opts.get("quality_mesh_option") or "Auto", rodin_allowed_mesh_options(variant, eff_tier), "quality_mesh_option")
        high_pack, is_micro = bool(opts.get("high_pack", False)), bool(opts.get("is_micro", False))
        if (high_pack and (variant == "fast" or mesh_opt.endswith("Quad"))) or (is_micro and eff_tier != "Gen-2.5-Extreme-High"):
            raise _invalid("rodin-v2.5 high_pack/is_micro constraint violated.")
        payload.update(
            variant=variant,
            quality_mesh_option=mesh_opt,
            high_pack=high_pack,
            is_micro=is_micro,
            output_format=_choice(opts.get("output_format") or "glb", ("glb", "fbx", "obj", "usdz", "stl"), "output_format"),
            enable_pbr=bool(opts.get("enable_pbr", True)),
            tpose=bool(opts.get("tpose", False)),
            hd_texture=bool(opts.get("hd_texture", False)),
            texture_delight=bool(opts.get("texture_delight", False)),
            enable_creative_mode=bool(opts.get("enable_creative_mode", False)),
            **({"tier": tier} if tier is not None else {}),
        )
        _put_choice(payload, opts, "texture_mode", ("legacy", "extreme-low", "low", "medium", "high"))
        _put_int(payload, opts, "seed", 0, 65535)
    elif model in ("tripo-splat", "idol"):
        if not image_url or str(opts.get("output_format") or "glb") != "glb":
            raise _invalid(f"{model} requires a single image_url and output_format='glb'.")
        payload["output_format"] = "glb"
        if model == "tripo-splat":
            _put_int(payload, opts, "model_seed", 0, 2_147_483_647)
        else:
            payload.update(
                image_type=_choice(opts.get("image_type") or "synthetic", ("synthetic", "real"), "image_type"),
                num_gaussians=_int_range(opts.get("num_gaussians", 262_144), 32_768, 1_048_576, "num_gaussians"),
                num_inference_steps=_int_range(opts.get("num_inference_steps", 50), 1, 50, "num_inference_steps"),
                guidance_scale=_float_range(opts.get("guidance_scale", 3.0), 0.0, 10.0, "guidance_scale"),
                **({"enable_safety_checker": bool(opts["enable_safety_checker"])} if opts.get("enable_safety_checker") is not None else {}),
            )
            _put_int(payload, opts, "seed", 0, 2_147_483_647)
    elif model == "idol-max":
        if not image_url or str(opts.get("output_format") or "glb") != "glb":
            raise _invalid("idol-max requires a single image_url and output_format='glb'.")
        variant = _choice(opts.get("idol_variant") or "max", IDOL_MAX_VARIANTS, "idol_variant")
        mesh_res = _int_choice(opts.get("mesh_resolution", 1024), IDOL_MAX_MESH_RESOLUTIONS, "mesh_resolution")
        rig = bool(opts.get("enable_rigging", False))
        anims = _parse_idol_animations(opts.get("idol_animations"))
        if anims and not rig:
            raise _invalid("idol-max idol_animations require enable_rigging=True.")
        payload.update(
            output_format="glb",
            idol_variant=variant,
            mesh_resolution=mesh_res,
            enable_pbr=bool(opts.get("enable_pbr", False)),
            enable_rigging=rig,
            enable_usdz=bool(opts.get("enable_usdz", False)),
            image_type=_choice(opts.get("image_type") or "synthetic", ("synthetic", "real"), "image_type"),
            num_gaussians=_int_range(opts.get("num_gaussians", 262_144), 32_768, 1_048_576, "num_gaussians"),
            num_inference_steps=_int_range(opts.get("num_inference_steps", 50), 1, 50, "num_inference_steps"),
            guidance_scale=_float_range(opts.get("guidance_scale", 3.0), 0.0, 10.0, "guidance_scale"),
            **({"idol_animations": anims} if anims else {}),
            **({"enable_safety_checker": bool(opts["enable_safety_checker"])} if opts.get("enable_safety_checker") is not None else {}),
        )
        _put_int(payload, opts, "seed", 0, 2_147_483_647)
    elif model not in GENERATION_MODEL_IDS:
        # Forward-compatible pass-through for newly released models discovered from GET /api/v1/models
        _sanitize_passthrough_options(
            payload,
            opts,
            frozenset({"model", "prompt", "image_url", "image_urls", "source_multiview_job_id", "max_cost_rub", "view_image_paths"}),
        )

    if opts.get("max_cost_rub") is not None:
        payload["max_cost_rub"] = round(float(opts["max_cost_rub"]), 2)
    return payload


def build_process_payload(operation: str, *, allow_unknown_operation: bool = True, **opts: Any) -> dict[str, Any]:
    """Build a validated ``/models3d/process/{estimate,generations}`` payload (supports Tripo + Hunyuan engines)."""
    for typo_key, hint in _FORBIDDEN_PROCESS_TYPOS.items():
        if typo_key in opts and opts[typo_key] is not None:
            raise _invalid(hint)
    operation = (operation or "").strip()
    engine = str(opts.get("engine") or "tripo").strip()
    if engine not in PROCESS_ENGINES and (not allow_unknown_operation or not _SLUG_RE.fullmatch(engine)):
        raise _invalid(f"Invalid engine {engine!r}; expected one of {PROCESS_ENGINES}.")

    job_id = int(raw_src) if (raw_src := opts.get("source_job_id")) not in (None, 0, False, "") else None
    model_url = ensure_bare_upload_key(opts.get("model_url"), "model_url")
    image_url = ensure_bare_upload_key(opts.get("image_url"), "image_url")
    raw_urls = opts.get("image_urls")
    if image_url and raw_urls:
        raise _invalid("Provide either image_url or image_urls, not both.")

    if engine == "hunyuan":
        if operation not in HUNYUAN_TOOL_OP_IDS:
            raise _invalid(f"Unsupported Hunyuan 3D tool operation {operation!r}; expected one of {sorted(HUNYUAN_TOOL_OP_IDS)}.")
        if raw_urls:
            raise _invalid("Hunyuan 3D tools accept at most one reference image via image_url (not image_urls).")
        if model_url and "." in model_url.rsplit("/", 1)[-1] and not model_url.lower().endswith(".glb"):
            raise _invalid("Hunyuan 3D tools accept binary .glb meshes only.")
        payload: dict[str, Any] = {
            "engine": "hunyuan",
            "operation": operation,
            **({"source_job_id": job_id} if job_id is not None else {}),
            **({"model_url": model_url} if model_url else {}),
        }
        validate_process_source(payload)
        if operation == "convert":
            cfmt = _choice(str(opts.get("convert_format") or "FBX").upper(), ("FBX", "USDZ", "STL", "MP4", "GIF"), "convert_format")
            payload["convert_format"] = cfmt
        elif operation == "decimate":
            payload["polygon_type"] = _choice(opts.get("polygon_type") or "triangle", ("triangle", "quadrilateral"), "polygon_type")
            payload["face_level"] = _choice(opts.get("face_level") or "medium", ("high", "medium", "low"), "face_level")
        elif operation == "texture":
            tprompt = (opts.get("texture_prompt") or "").strip() or None
            if bool(tprompt) == bool(image_url):
                raise _invalid("Hunyuan texture requires either texture_prompt or a single image_url, not both.")
            if tprompt:
                if len(tprompt) > 1024:
                    raise _invalid("Hunyuan texture_prompt must be <= 1024 characters.")
                payload["texture_prompt"] = tprompt
                if opts.get("enable_pbr") is not None:
                    payload["enable_pbr"] = bool(opts["enable_pbr"])
            else:
                if opts.get("enable_pbr"):
                    raise _invalid("Hunyuan image-based texture does not accept enable_pbr=True.")
                payload["image_url"] = image_url
        elif operation == "rig":
            _put_int(payload, opts, "motion_type", 0, 48)
        if opts.get("max_cost_rub") is not None:
            payload["max_cost_rub"] = round(float(opts["max_cost_rub"]), 2)
        return payload

    if operation not in PROCESS_OP_IDS:
        if not allow_unknown_operation or not _SLUG_RE.fullmatch(operation):
            raise _invalid(f"Unsupported process operation {operation!r}.")

    payload = {
        "operation": operation,
        **({"engine": engine} if engine != "tripo" else {}),
        **({"source_job_id": job_id} if job_id is not None else {}),
        **({"model_url": model_url} if model_url else {}),
    }
    if operation == "smartsegment":
        payload["seg_type"] = (seg_type := _choice(opts.get("seg_type") or "model", ("model", "image"), "seg_type"))
        if seg_type == "image" and image_url:
            payload["image_url"] = image_url
        elif seg_type == "model" and model_url and not model_url.lower().endswith(".glb"):
            raise _invalid("smartsegment with seg_type='model' requires a .glb mesh.")
    validate_process_source(payload)
    if operation in ("rig", "rig_and_retarget") and model_url and model_url.lower().endswith((".gltf", ".zip")):
        raise _invalid(f"{operation} forbids .gltf and .zip; export binary .glb instead.")

    if operation == "texture":
        raw_tmodel = str(opts.get("texture_model") or "tripo").strip()
        known_tmodels = ("tripo", "meshy-v7-retexture", "meshy-n1-retexture")
        if raw_tmodel not in known_tmodels and (not allow_unknown_operation or not _SLUG_RE.fullmatch(raw_tmodel)):
            raise _invalid(f"Invalid texture_model {raw_tmodel!r}; expected one of {known_tmodels}.")
        tmodel = raw_tmodel
        tprompt = (opts.get("texture_prompt") or "").strip() or None
        payload.update(texture_model=tmodel, enable_pbr=bool(opts.get("enable_pbr", True)))
        if tmodel == "tripo":
            pos_urls = normalize_tripo_view_keys(raw_urls, require_front=not bool(tprompt), min_filled=1)
            if not (tprompt or image_url or pos_urls):
                raise _invalid("Tripo texture requires texture_prompt, image_url, or image_urls.")
            payload.update(
                texture_quality=_choice(opts.get("texture_quality") or "standard", _TEX_QUAL, "texture_quality"),
                bake=bool(opts.get("bake", True)),
                **({"texture_prompt": tprompt} if tprompt else {}),
                **({"image_url": image_url} if image_url else ({"image_urls": pos_urls} if pos_urls else {})),
                **({"delight": bool(opts["delight"])} if opts.get("delight") is not None else {}),
                **({"texture_seed": int(opts["texture_seed"])} if opts.get("texture_seed") is not None else {}),
            )
            _put_choice(payload, opts, "texture_alignment", ("original_image", "geometry"))
        elif tmodel == "meshy-v7-retexture":
            comp_urls = clean_upload_key_list(raw_urls, "image_urls")
            single_img = image_url or (comp_urls[0] if comp_urls and len(comp_urls) == 1 else None)
            if (comp_urls and len(comp_urls) > 1) or not (tprompt or single_img) or (tprompt and len(tprompt) > 800):
                raise _invalid("meshy-v7-retexture requires prompt<=800 and/or at most 1 style image.")
            payload.update(
                texture_resolution=_choice(opts.get("texture_resolution") or "2k", ("2k", "4k", "8k"), "texture_resolution"),
                enable_original_uv=bool(opts.get("enable_original_uv", True)),
                **({"texture_prompt": tprompt} if tprompt else {}),
                **({"image_url": single_img} if single_img else {}),
            )
        elif tmodel == "meshy-n1-retexture":
            comp_urls = clean_upload_key_list(raw_urls, "image_urls")
            if not (image_url or comp_urls) or (comp_urls and len(comp_urls) > 4):
                raise _invalid("meshy-n1-retexture requires 1..4 style reference images.")
            payload.update(
                enable_original_uv=bool(opts.get("enable_original_uv", True)),
                **({"image_url": image_url} if image_url else {"image_urls": comp_urls}),
            )
        else:
            comp_urls = clean_upload_key_list(raw_urls, "image_urls")
            if tprompt:
                payload["texture_prompt"] = tprompt
            if image_url:
                payload["image_url"] = image_url
            elif comp_urls:
                payload["image_urls"] = comp_urls
            _sanitize_passthrough_options(
                payload,
                opts,
                frozenset({"operation", "engine", "source_job_id", "model_url", "image_url", "image_urls", "texture_model", "texture_prompt", "enable_pbr", "max_cost_rub"}),
            )
    elif operation == "decimate":
        dmodel = _choice(opts.get("decimate_model") or "v2.0", ("v1.0", "v2.0", "v3.0"), "decimate_model")
        quad, smart_uv = bool(opts.get("quad", False)), bool(opts.get("smart_uv", False))
        if smart_uv and dmodel != "v3.0":
            raise _invalid("decimate smart_uv=True requires decimate_model='v3.0'.")
        _put_int(payload, opts, "face_limit", 500 if dmodel == "v3.0" else 48, (10_000 if quad else 20_000) if dmodel == "v3.0" else 500_000)
        payload.update(decimate_model=dmodel, quad=quad, bake=bool(opts.get("bake", True)), **({"smart_uv": smart_uv} if dmodel == "v3.0" else {}))
    elif operation == "uv":
        payload.update(
            bake=bool(opts.get("bake", True)),
            export_orientation=_choice(opts.get("export_orientation") or "+x", _AXES, "export_orientation"),
            compress_geometry=bool(opts.get("compress_geometry", False)),
        )
    elif operation == "segment":
        payload["segment_model"] = "v2.0-20260430"
        payload.update(
            {"image_url": image_url}
            if image_url
            else {
                "segmentation_granularity": _choice(opts.get("segmentation_granularity") or "balanced", ("simple", "balanced", "detailed"), "segmentation_granularity"),
                "split_by_connectivity": bool(opts.get("split_by_connectivity", True)),
            }
        )
    elif operation == "smartsegment":
        payload["smart_granularity"] = _choice(opts.get("smart_granularity") or "medium", ("coarse", "medium", "fine"), "smart_granularity")
        if hint := (opts.get("hint") or "").strip():
            if len(hint) > 512:
                raise _invalid("smartsegment hint must be <= 512 characters.")
            payload["hint"] = hint
        if (tr := opts.get("transform")) is not None:
            if not isinstance(tr, Sequence) or len(tr) != 16:
                raise _invalid("smartsegment transform must contain 16 floats.")
            payload["transform"] = [float(x) for x in tr]
    elif operation == "complete":
        payload["completion_mode"] = _choice(opts.get("completion_mode") or "ai_completion", ("ai_completion", "quick_cap"), "completion_mode")
        if parts := [str(p).strip() for p in (opts.get("part_names") or []) if str(p).strip()]:
            payload["part_names"] = parts
    elif operation in ("rig", "rig_and_retarget"):
        rmodel = _choice(opts.get("rig_model") or "v3.0-20260909", ("v3.0-20260909", "v2.5-20260210", "v1.0-20240301"), "rig_model")
        rtype = _choice(opts.get("rig_type") or "biped", ("biped", "quadruped", "hexapod", "octopod", "avian", "serpentine", "aquatic", "others"), "rig_type")
        rspec = _choice(opts.get("rig_spec") or "tripo", ("tripo", "mixamo", "unity", "unreal", "vrm", "actorcore"), "rig_spec")
        out_fmt = _choice(opts.get("out_format") or "glb", ("glb", "fbx"), "out_format")
        if (
            (rmodel == "v1.0-20240301" and rtype != "biped")
            or (rtype == "others" and rmodel != "v3.0-20260909")
            or (rtype == "biped" and rspec in ("actorcore", "unity", "unreal", "vrm") and rmodel != "v3.0-20260909")
        ):
            raise _invalid("Incompatible rig_model / rig_type / rig_spec combination.")
        payload.update(rig_model=rmodel, rig_type=rtype, rig_spec=rspec, out_format=out_fmt)
        if operation == "rig_and_retarget":
            anims = [str(a).strip() for a in (opts.get("animations") or []) if str(a).strip()]
            if rtype in ("avian", "others") or not (1 <= len(anims) <= 5):
                raise _invalid("rig_and_retarget requires 1..5 animations on a retargetable rig_type.")
            payload.update(animations=anims, animate_in_place=bool(opts.get("animate_in_place", False)), export_with_geometry=bool(opts.get("export_with_geometry", True)))
    elif operation == "retarget":
        if not (1 <= len(anims := [str(a).strip() for a in (opts.get("animations") or []) if str(a).strip()]) <= 5):
            raise _invalid("retarget requires 1..5 animation presets in 'animations'.")
        payload.update(
            animations=anims,
            out_format=_choice(opts.get("out_format") or "glb", ("glb", "fbx"), "out_format"),
            animate_in_place=bool(opts.get("animate_in_place", False)),
            export_with_geometry=bool(opts.get("export_with_geometry", True)),
        )
    elif operation == "convert":
        cfmt = _choice(opts.get("convert_format") or "FBX", ("GLTF", "FBX", "USDZ", "OBJ", "STL", "3MF"), "convert_format")
        quad, sym, vcol = bool(opts.get("quad", False)), bool(opts.get("force_symmetry", False)), bool(opts.get("export_vertex_colors", False))
        if (sym and not quad) or (vcol and cfmt not in ("OBJ", "GLTF")):
            raise _invalid("convert force_symmetry requires quad=True, and export_vertex_colors requires OBJ/GLTF.")
        payload.update(
            convert_format=cfmt,
            fbx_preset=_choice(opts.get("fbx_preset") or "blender", ("blender", "3dsmax", "mixamo", "bake_scale"), "fbx_preset"),
            quad=quad,
            force_symmetry=sym,
            flatten_bottom=bool(opts.get("flatten_bottom", False)),
            pack_uv=bool(opts.get("pack_uv", False)),
            export_vertex_colors=vcol,
            pivot_to_center_bottom=bool(opts.get("pivot_to_center_bottom", False)),
            scale_factor=_float_range(opts.get("scale_factor", 1.0), 0.01, 1000.0, "scale_factor"),
            texture_size=_int_range(opts.get("texture_size", 4096), 128, 8192, "texture_size"),
            texture_format=_choice(opts.get("texture_format") or "JPEG", ("JPEG", "PNG", "WEBP", "BMP", "DPX", "HDR", "OPEN_EXR", "TARGA", "TIFF"), "texture_format"),
            bake=bool(opts.get("bake", True)),
            export_orientation=_choice(opts.get("export_orientation") or "+x", _AXES, "export_orientation"),
        )
        _put_int(payload, opts, "face_limit", 48, 2_000_000)
    elif operation not in PROCESS_OP_IDS:
        if image_url:
            payload["image_url"] = image_url
        elif raw_urls:
            payload["image_urls"] = clean_upload_key_list(raw_urls, "image_urls")
        _sanitize_passthrough_options(
            payload,
            opts,
            frozenset({"operation", "engine", "source_job_id", "model_url", "image_url", "image_urls", "max_cost_rub"}),
        )

    if opts.get("max_cost_rub") is not None:
        payload["max_cost_rub"] = round(float(opts["max_cost_rub"]), 2)
    return payload
