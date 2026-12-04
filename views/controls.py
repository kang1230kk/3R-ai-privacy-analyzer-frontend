"""Dynamic Streamlit widget renderers for composable pipeline steps."""

from __future__ import annotations

from typing import Any

import streamlit as st


def render_pipeline_editors(
    pipeline: list[dict[str, Any]],
    step_catalog: list[dict[str, Any]],
    numeric_cols: list[str],
) -> tuple[bool, list[dict[str, Any]], int | None]:
    """Render live sliders/inputs for each active pipeline step.

    Returns (valid, updated_pipeline, index_to_remove).
    """
    catalog_by_op = {item["op"]: item for item in step_catalog}
    updated: list[dict[str, Any]] = []
    valid = True
    remove_idx: int | None = None

    for idx, step in enumerate(pipeline):
        op = step.get("op", "")
        spec = catalog_by_op.get(op, {})
        label = spec.get("label", op)
        step_copy = dict(step)

        with st.container(border=True):
            header_col, btn_col = st.columns([5, 1])
            header_col.markdown(f"**Step {idx + 1}: {label}** (`{op}`)")
            if btn_col.button("Remove", key=f"rm_{idx}_{op}"):
                remove_idx = idx

            param_specs = spec.get("params") or []
            if not param_specs:
                st.caption(spec.get("description", "No tunable numeric parameters."))
            else:
                cols = st.columns(len(param_specs))
                for col_ui, pspec in zip(cols, param_specs):
                    pname = pspec["name"]
                    plabel = pspec.get("label", pname)
                    ptype = pspec.get("type", "text")
                    wkey = f"pipe_{idx}_{op}_{pname}"
                    cur = step_copy.get(pname, pspec.get("default"))

                    if ptype == "slider":
                        min_v = float(pspec.get("min", 0.0))
                        max_v = float(pspec.get("max", 1.0))
                        step_v = float(pspec.get("step", 0.1))
                        val = float(cur if cur is not None else min_v)
                        step_copy[pname] = col_ui.slider(
                            plabel,
                            min_value=min_v,
                            max_value=max_v,
                            value=min(max(val, min_v), max_v),
                            step=step_v,
                            key=wkey,
                        )
                    elif ptype == "number":
                        raw = col_ui.text_input(
                            plabel,
                            value="" if cur is None else str(cur),
                            placeholder="Blank = unused",
                            key=wkey,
                        ).strip()
                        if not raw:
                            step_copy.pop(pname, None)
                        else:
                            try:
                                step_copy[pname] = float(raw)
                            except ValueError:
                                col_ui.error(f"{plabel} must be numeric.")
                                valid = False
                    elif pname == "target" and numeric_cols:
                        options = ["(default: last numeric)"] + numeric_cols
                        default_idx = (
                            options.index(cur) if cur in numeric_cols else 0
                        )
                        chosen = col_ui.selectbox(
                            plabel, options, index=default_idx, key=wkey
                        )
                        if chosen == "(default: last numeric)":
                            step_copy.pop("target", None)
                        else:
                            step_copy["target"] = chosen
                    else:
                        raw = col_ui.text_input(
                            plabel,
                            value="" if cur is None else str(cur),
                            key=wkey,
                        ).strip()
                        if raw:
                            step_copy[pname] = raw
                        else:
                            step_copy.pop(pname, None)

        updated.append(step_copy)

    return valid, updated, remove_idx
