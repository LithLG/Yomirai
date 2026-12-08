from __future__ import annotations

import json
import math
import os
import shutil
from dataclasses import asdict, dataclass, field
from pathlib import Path
from uuid import uuid4


APP_DIR = Path.home() / ".yomirai"
LEGACY_APP_DIR = Path.home() / ".visual_novel_translator"
DEFAULT_CAPTION_FONT_FAMILY = "Segoe UI"
DEFAULT_CAPTION_FONT_SIZE = 14
DEFAULT_CAPTION_BACKGROUND_OPACITY = 88
MAX_RECT_COORDINATE = 65_536
MAX_RECT_DIMENSION = 32_768
MAX_RECT_AREA = 64_000_000
MAX_GAME_PROFILES = 50
MAX_GLOSSARY_ENTRIES = 500
DEFAULT_SHORTCUTS = {
    "region_selection_shortcut": "Ctrl+Shift+R",
    "capture_toggle_shortcut": "Ctrl+Shift+C",
    "overlay_toggle_shortcut": "Ctrl+Shift+H",
    "reprocess_dialogue_shortcut": "Ctrl+Shift+D",
    "overlay_mode_toggle_shortcut": "Ctrl+Shift+M",
    "popup_toggle_shortcut": "Ctrl+Shift+P",
}


def ensure_app_dir() -> Path:
    """Create Yomirai's data directory and copy legacy data without deleting it."""
    APP_DIR.mkdir(parents=True, exist_ok=True)
    for filename in ("config.json", "history.db"):
        source = LEGACY_APP_DIR / filename
        destination = APP_DIR / filename
        if source.is_file() and not destination.exists():
            shutil.copy2(source, destination)
    return APP_DIR


@dataclass
class CaptionBoxConfig:
    """Persisted capture and presentation settings for one caption window."""

    box_id: str = field(default_factory=lambda: uuid4().hex)
    capture_region: dict[str, int] | None = None
    geometry: dict[str, int] | None = None
    font_family: str = DEFAULT_CAPTION_FONT_FAMILY
    font_size: int = DEFAULT_CAPTION_FONT_SIZE
    background_opacity: int = DEFAULT_CAPTION_BACKGROUND_OPACITY
    background_color: str = ""
    font_color: str = ""
    locked: bool = False

    @classmethod
    def from_dict(cls, value: object) -> "CaptionBoxConfig | None":
        if not isinstance(value, dict):
            return None
        region = cls._valid_rect(value.get("capture_region", value.get("region")))
        if region is None:
            return None
        geometry = cls._valid_rect(value.get("geometry")) or region.copy()
        try:
            font_size = min(48, max(8, int(value.get("font_size", DEFAULT_CAPTION_FONT_SIZE))))
        except (TypeError, ValueError, OverflowError):
            font_size = DEFAULT_CAPTION_FONT_SIZE
        box_id = value.get("box_id")
        if not isinstance(box_id, str) or not box_id.strip():
            box_id = uuid4().hex
        font_family = value.get("font_family")
        if not isinstance(font_family, str) or not font_family.strip():
            font_family = DEFAULT_CAPTION_FONT_FAMILY
        try:
            background_opacity = min(
                100,
                max(0, int(value.get("background_opacity", DEFAULT_CAPTION_BACKGROUND_OPACITY))),
            )
        except (TypeError, ValueError, OverflowError):
            background_opacity = DEFAULT_CAPTION_BACKGROUND_OPACITY
        background_color = cls._valid_color(value.get("background_color"))
        font_color = cls._valid_color(value.get("font_color"))
        return cls(
            box_id=box_id,
            capture_region=region,
            geometry=geometry,
            font_family=font_family[:128],
            font_size=font_size,
            background_opacity=background_opacity,
            background_color=background_color,
            font_color=font_color,
            locked=value.get("locked", False) is True,
        )

    @staticmethod
    def _valid_color(value: object) -> str:
        if not isinstance(value, str) or len(value) != 7 or not value.startswith("#"):
            return ""
        if any(character not in "0123456789abcdefABCDEF" for character in value[1:]):
            return ""
        return value.upper()

    @staticmethod
    def _valid_rect(value: object) -> dict[str, int] | None:
        if not isinstance(value, dict):
            return None
        try:
            rect = {key: int(value[key]) for key in ("left", "top", "width", "height")}
        except (KeyError, TypeError, ValueError, OverflowError):
            return None
        if (
            abs(rect["left"]) > MAX_RECT_COORDINATE
            or abs(rect["top"]) > MAX_RECT_COORDINATE
            or rect["width"] <= 0
            or rect["height"] <= 0
            or rect["width"] > MAX_RECT_DIMENSION
            or rect["height"] > MAX_RECT_DIMENSION
            or rect["width"] * rect["height"] > MAX_RECT_AREA
        ):
            return None
        return rect


@dataclass
class GameProfileConfig:
    """A named set of per-game capture and translation preferences."""

    profile_id: str = field(default_factory=lambda: uuid4().hex)
    name: str = ""
    source_language: str = "JA"
    translation_provider: str = "argos"
    overlay_mode: str = "both"
    azure_translator_region: str = ""
    overlays: list[CaptionBoxConfig] = field(default_factory=list)

    @classmethod
    def from_dict(cls, value: object) -> "GameProfileConfig | None":
        if not isinstance(value, dict):
            return None
        name = value.get("name")
        if not isinstance(name, str):
            return None
        name = " ".join(name.split())[:80]
        if not name:
            return None
        profile_id = value.get("profile_id")
        if (
            not isinstance(profile_id, str)
            or not profile_id.strip()
            or len(profile_id) > 64
        ):
            profile_id = uuid4().hex
        else:
            profile_id = profile_id.strip()
        source_language = value.get("source_language")
        if source_language not in ("JA", "EN"):
            source_language = "JA"
        provider = value.get("translation_provider")
        if provider not in ("argos", "deepl", "azure"):
            provider = "argos"
        mode = value.get("overlay_mode")
        if mode not in ("both", "replace"):
            mode = "both"
        region = value.get("azure_translator_region")
        region = region.strip()[:128] if isinstance(region, str) else ""
        overlays: list[CaptionBoxConfig] = []
        seen_ids: set[str] = set()
        raw_overlays = value.get("overlays", [])
        if isinstance(raw_overlays, list):
            for item in raw_overlays[:100]:
                box = CaptionBoxConfig.from_dict(item)
                if box is None:
                    continue
                if box.box_id in seen_ids:
                    box.box_id = uuid4().hex
                seen_ids.add(box.box_id)
                overlays.append(box)
        return cls(
            profile_id=profile_id,
            name=name,
            source_language=source_language,
            translation_provider=provider,
            overlay_mode=mode,
            azure_translator_region=region,
            overlays=overlays,
        )


@dataclass
class GlossaryEntry:
    """A deterministic replacement applied to provider output."""

    match_text: str = ""
    preferred_text: str = ""

    @classmethod
    def from_dict(cls, value: object) -> "GlossaryEntry | None":
        if not isinstance(value, dict):
            return None
        match_text = value.get("match_text")
        preferred_text = value.get("preferred_text")
        if not isinstance(match_text, str) or not isinstance(preferred_text, str):
            return None
        match_text = match_text.strip()[:200]
        preferred_text = preferred_text.strip()[:200]
        if (
            not match_text
            or not preferred_text
            or match_text.casefold() == preferred_text.casefold()
        ):
            return None
        return cls(match_text=match_text, preferred_text=preferred_text)


@dataclass
class AppConfig:
    region: dict[str, int] | None = None
    overlays: list[CaptionBoxConfig] = field(default_factory=list)
    overlay_mode: str = "both"
    source_language: str = "JA"
    translation_provider: str = "argos"
    azure_translator_region: str = ""
    theme: str = "dark"
    popup_enabled: bool = False
    include_captions_in_external_capture: bool = False
    poll_interval_ms: int = 250
    stable_time_ms: int = 400
    change_threshold: float = 0.75
    region_selection_shortcut: str = DEFAULT_SHORTCUTS["region_selection_shortcut"]
    capture_toggle_shortcut: str = DEFAULT_SHORTCUTS["capture_toggle_shortcut"]
    overlay_toggle_shortcut: str = DEFAULT_SHORTCUTS["overlay_toggle_shortcut"]
    reprocess_dialogue_shortcut: str = DEFAULT_SHORTCUTS["reprocess_dialogue_shortcut"]
    overlay_mode_toggle_shortcut: str = DEFAULT_SHORTCUTS["overlay_mode_toggle_shortcut"]
    popup_toggle_shortcut: str = DEFAULT_SHORTCUTS["popup_toggle_shortcut"]
    game_profiles: list[GameProfileConfig] = field(default_factory=list)
    active_game_profile_id: str = ""
    glossary_entries: list[GlossaryEntry] = field(default_factory=list)

    @classmethod
    def load(cls) -> "AppConfig":
        config_path = ensure_app_dir() / "config.json"
        if not config_path.exists():
            return cls()
        try:
            raw = json.loads(config_path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                return cls()
            allowed = {
                key: raw[key]
                for key in asdict(cls()).keys()
                if key in raw and key not in (
                    "overlays", "popup_enabled", "theme",
                    "include_captions_in_external_capture",
                    "game_profiles", "glossary_entries",
                )
            }
            overlays: list[CaptionBoxConfig] = []
            seen_box_ids: set[str] = set()
            raw_overlays = raw.get("overlays", [])
            if isinstance(raw_overlays, list):
                for item in raw_overlays:
                    box = CaptionBoxConfig.from_dict(item)
                    if box is None:
                        continue
                    if box.box_id in seen_box_ids:
                        box.box_id = uuid4().hex
                    seen_box_ids.add(box.box_id)
                    overlays.append(box)
            # Migrate the old region setting into the new overlay list.
            if "overlays" not in raw and (region := CaptionBoxConfig._valid_rect(raw.get("region"))):
                overlays = [
                    CaptionBoxConfig(
                        capture_region=region,
                        geometry=region.copy(),
                        font_size=DEFAULT_CAPTION_FONT_SIZE,
                    )
                ]
            allowed["overlays"] = overlays
            profiles: list[GameProfileConfig] = []
            seen_profile_ids: set[str] = set()
            seen_profile_names: set[str] = set()
            raw_profiles = raw.get("game_profiles", [])
            if isinstance(raw_profiles, list):
                for item in raw_profiles[:MAX_GAME_PROFILES]:
                    profile = GameProfileConfig.from_dict(item)
                    if profile is None:
                        continue
                    if profile.profile_id in seen_profile_ids:
                        profile.profile_id = uuid4().hex
                    if profile.name.casefold() in seen_profile_names:
                        continue
                    seen_profile_ids.add(profile.profile_id)
                    seen_profile_names.add(profile.name.casefold())
                    profiles.append(profile)
            allowed["game_profiles"] = profiles
            active_profile_id = raw.get("active_game_profile_id", "")
            allowed["active_game_profile_id"] = (
                active_profile_id
                if isinstance(active_profile_id, str)
                and any(profile.profile_id == active_profile_id for profile in profiles)
                else ""
            )
            glossary_entries: list[GlossaryEntry] = []
            seen_glossary_terms: set[str] = set()
            raw_glossary = raw.get("glossary_entries", [])
            if isinstance(raw_glossary, list):
                for item in raw_glossary[:MAX_GLOSSARY_ENTRIES]:
                    entry = GlossaryEntry.from_dict(item)
                    if (
                        entry is not None
                        and entry.match_text.casefold() not in seen_glossary_terms
                    ):
                        seen_glossary_terms.add(entry.match_text.casefold())
                        glossary_entries.append(entry)
            allowed["glossary_entries"] = glossary_entries
            allowed["popup_enabled"] = raw.get("popup_enabled", False) is True
            allowed["include_captions_in_external_capture"] = (
                raw.get("include_captions_in_external_capture", False) is True
            )
            allowed["theme"] = raw.get("theme") if raw.get("theme") in ("dark", "light") else "dark"
            if allowed.get("overlay_mode") not in ("both", "replace"):
                allowed["overlay_mode"] = "both"
            if allowed.get("source_language") not in ("JA", "EN"):
                allowed["source_language"] = "JA"
            if allowed.get("translation_provider") not in ("argos", "deepl", "azure"):
                allowed["translation_provider"] = "argos"
            allowed["region"] = CaptionBoxConfig._valid_rect(raw.get("region"))
            region = allowed.get("azure_translator_region", "")
            allowed["azure_translator_region"] = region.strip() if isinstance(region, str) else ""
            for field_name, default in DEFAULT_SHORTCUTS.items():
                shortcut = allowed.get(field_name, default)
                if not isinstance(shortcut, str) or len(shortcut) > 64:
                    shortcut = default
                allowed[field_name] = shortcut.strip() or default
            if overlays and allowed.get("region") is None:
                allowed["region"] = overlays[0].capture_region
            # Clamp the saved OCR interval to the supported range.
            try:
                poll_interval_ms = allowed.get("poll_interval_ms", cls.poll_interval_ms)
                if isinstance(poll_interval_ms, bool):
                    raise ValueError("poll_interval_ms must be numeric")
                allowed["poll_interval_ms"] = min(2000, max(50, int(poll_interval_ms)))
            except (TypeError, ValueError, OverflowError):
                allowed["poll_interval_ms"] = cls.poll_interval_ms
            stable_time_ms = allowed.get("stable_time_ms", cls.stable_time_ms)
            try:
                stable_time_number = (
                    float(stable_time_ms)
                    if isinstance(stable_time_ms, (int, float))
                    and not isinstance(stable_time_ms, bool)
                    else None
                )
            except (TypeError, ValueError, OverflowError):
                stable_time_number = None
            if (
                stable_time_number is not None
                and math.isfinite(stable_time_number)
            ):
                # Migrate old defaults to the fastest supported interval.
                if stable_time_number in (500, 1000):
                    stable_time_number = 400
                allowed["stable_time_ms"] = min(3000, max(400, round(stable_time_number)))
            else:
                allowed["stable_time_ms"] = cls.stable_time_ms
            # Replace the old default but keep user-tuned thresholds.
            threshold = allowed.get("change_threshold", cls.change_threshold)
            try:
                threshold_number = (
                    float(threshold)
                    if isinstance(threshold, (int, float)) and not isinstance(threshold, bool)
                    else None
                )
            except (TypeError, ValueError, OverflowError):
                threshold_number = None
            if threshold_number == 2.0:
                threshold_number = cls.change_threshold
            if (
                threshold_number is None or not math.isfinite(threshold_number)
            ):
                allowed["change_threshold"] = cls.change_threshold
            else:
                allowed["change_threshold"] = min(2.0, max(0.0, threshold_number))
            return cls(**allowed)
        except (OSError, ValueError, TypeError, OverflowError):
            return cls()

    def save(self) -> None:
        config_path = ensure_app_dir() / "config.json"
        self.region = self.overlays[0].capture_region if self.overlays else None
        temporary_path = config_path.with_name(config_path.name + ".tmp")
        try:
            with temporary_path.open("w", encoding="utf-8", newline="\n") as output:
                output.write(json.dumps(asdict(self), ensure_ascii=False, indent=2))
                output.flush()
                os.fsync(output.fileno())
            os.replace(temporary_path, config_path)
        finally:
            try:
                temporary_path.unlink(missing_ok=True)
            except OSError:
                pass
