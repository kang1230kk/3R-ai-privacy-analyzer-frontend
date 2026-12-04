"""Dynamic Streamlit widget renderer driven by backend /schema descriptors."""

from __future__ import annotations

from typing import Any

import streamlit as st


def render_dynamic_controls(
    schema: list[dict[str, Any]],
    current_values: dict[str, Any],
    *,
    container: Any = st,
    key_prefix: str = "ctrl",
) -> tuple[bool, dict[str, Any]]:
    """Render controls from backend schema and return (valid, parsed_params)."""
    parsed: dict[str, Any] = {}
    valid = True

    for item in schema:
        name = item["name"]
        label = item.get("label", name)
        kind = item.get("type", "text")
        help_text = item.get("help")
        default = current_values.get(name, item.get("default"))
        widget_key = f"{key_prefix}_{name}"

        if kind == "bool":
            parsed[name] = container.checkbox(
                label,
                value=bool(default if default is not None else False),
                help=help_text,
                key=widget_key,
            )
        elif kind == "slider":
            min_v = float(item.get("min", 0.0))
            max_v = float(item.get("max", 1.0))
            step_v = float(item.get("step", 0.1))
            val = float(default if default is not None else min_v)
            parsed[name] = container.slider(
                label,
                min_value=min_v,
                max_value=max_v,
                value=min(max(val, min_v), max_v),
                step=step_v,
                help=help_text,
                key=widget_key,
            )
        elif kind == "number":
            raw_default = "" if default is None else str(default)
            raw = container.text_input(
                label,
                value=raw_default,
                placeholder="Leave blank if unused",
                help=help_text,
                key=widget_key,
            ).strip()
            if not raw:
                parsed[name] = None
            else:
                try:
                    parsed[name] = float(raw)
                except ValueError:
                    container.error(f"{label} must be a valid number (got '{raw}').")
                    valid = False
        else:
            raw_default = "" if default is None else str(default)
            raw = container.text_input(
                label,
                value=raw_default,
                placeholder="Leave blank for default",
                help=help_text,
                key=widget_key,
            ).strip()
            parsed[name] = raw if raw else None

    return valid, parsed
