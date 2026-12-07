"""Blind AI planner helpers: strictly isolates raw data and outputs from AI."""

from __future__ import annotations

import re
from typing import Any

import requests

from client import bridge_headers

MODEL_OPTIONS: list[dict[str, str]] = [
    {"label": "內建盲測引擎（離線）", "provider": "builtin", "model": "builtin"},
    {"label": "Claude Fable 5.2", "provider": "claude", "model": "fable"},
    {"label": "Claude Opus 5.5", "provider": "claude", "model": "claude-opus-5-5"},
    {"label": "Claude Sonnet 5.5", "provider": "claude", "model": "sonnet"},
    {"label": "Claude Haiku 5.5", "provider": "claude", "model": "haiku"},
]

DEFAULT_STEP_CATALOG: list[dict[str, Any]] = [
    {
        "op": "trim_whitespace",
        "label": "清除前後空白",
        "description": "移除文字欄位開頭與結尾的空白字元。",
        "params": [],
    },
    {
        "op": "drop_duplicates",
        "label": "去除重複列",
        "description": "移除完全重複的資料列。",
        "params": [],
    },
    {
        "op": "drop_missing_rows",
        "label": "缺失比例過濾",
        "description": "移除欄位缺失比例超過上限的資料列。",
        "params": [
            {
                "name": "max_missing_ratio",
                "label": "最大允許缺失比例",
                "type": "slider",
                "min": 0.0,
                "max": 1.0,
                "step": 0.05,
                "default": 0.5,
            }
        ],
    },
    {
        "op": "drop_negative",
        "label": "移除負數",
        "description": "移除指定數值欄位小於 0 的資料列（保留空值）。",
        "params": [
            {
                "name": "target",
                "label": "目標欄位",
                "type": "text",
                "default": None,
            }
        ],
    },
    {
        "op": "filter_outliers_iqr",
        "label": "IQR 離群值過濾",
        "description": "保留非空目標欄位數值位於 [Q1 - k*IQR, Q3 + k*IQR] 區間內的資料列。",
        "params": [
            {
                "name": "iqr_multiplier",
                "label": "IQR 倍數 (k)",
                "type": "slider",
                "min": 0.5,
                "max": 5.0,
                "step": 0.1,
                "default": 1.5,
            },
            {
                "name": "target",
                "label": "目標欄位",
                "type": "text",
                "default": None,
            },
        ],
    },
    {
        "op": "filter_range",
        "label": "數值範圍過濾",
        "description": "保留非空目標欄位數值位於 [min_value, max_value] 區間內的資料列。",
        "params": [
            {
                "name": "min_value",
                "label": "最小值",
                "type": "number",
                "default": None,
            },
            {
                "name": "max_value",
                "label": "最大值",
                "type": "number",
                "default": None,
            },
            {
                "name": "target",
                "label": "目標欄位",
                "type": "text",
                "default": None,
            },
        ],
    },
]


# 把所有清理步驟組成一個完整的 Python 清理函式（給人看和給 AI 參考）。
def build_end_to_end_script(
    flowchart_steps: list[dict[str, Any]] | None,
    pipeline: list[dict[str, Any]] | None,
) -> str:
    """Assemble the complete end-to-end cleaning Python function from pipeline steps."""
    steps = [s for s in (flowchart_steps or [])[1:] if isinstance(s, dict)]
    if not steps and pipeline:
        steps = [dict(s) for s in pipeline]

    all_code = "\n".join(str(s.get("code") or "") for s in steps)
    lines: list[str] = []
    if re.search(r"\bnp\.", all_code):
        lines.append("import numpy as np")
    lines.extend(
        [
            "import pandas as pd",
            "",
            "",
            "def clean_data(df: pd.DataFrame) -> pd.DataFrame:",
            '    """End-to-end data cleaning pipeline (input: raw df -> output: cleaned df)."""',
            "    df = df.copy()",
        ]
    )
    if not steps:
        lines.append("    # 尚未新增清理步驟")
        lines.append("    return df")
        return "\n".join(lines)

    for idx, step in enumerate(steps, start=1):
        title = str(step.get("title") or step.get("step") or step.get("op") or f"步驟 {idx}")
        desc = str(step.get("description") or "").strip()
        code = str(step.get("code") or "").strip() or f"# op: {step.get('op', '')}"
        lines.append("")
        lines.append(f"    # Step {idx}: {title}")
        if desc:
            lines.append(f"    # {desc}")
        for code_line in code.splitlines():
            lines.append(f"    {code_line}" if code_line.strip() else "")

    lines.append("")
    lines.append("    return df")
    return "\n".join(lines)


# 隱私關鍵：只挑出欄位名稱、流程、程式碼、對話和錯誤給 AI，不含任何資料和輸出。
def build_blind_ai_context(
    metadata: dict[str, Any],
    current_pipeline: list[dict[str, Any]],
    step_catalog: list[dict[str, Any]],
    user_message: str,
    *,
    conversation_history: list[dict[str, Any]] | None = None,
    last_execution: dict[str, Any] | None = None,
    current_script: str | None = None,
) -> dict[str, Any]:
    """Construct an AI-safe context: ONLY schema, code/pipeline, chat history, and errors.

    Raw CSV rows, missing counts, unique counts, and execution output values are strictly omitted.
    """
    safe_columns = [
        {"name": str(col.get("name")), "role": str(col.get("role"))}
        for col in (metadata.get("columns") or [])
    ]
    allowed_steps = [
        {
            "op": item["op"],
            "description": item.get("description", ""),
            "params": item.get("params", []),
        }
        for item in step_catalog
    ]
    if not any(item.get("op") == "custom_code" for item in allowed_steps):
        allowed_steps.append(
            {
                "op": "custom_code",
                "description": "自由撰寫任意安全 pandas 清理程式碼轉換 df（需附 title、description、code）。",
                "params": [
                    {"name": "title", "type": "text"},
                    {"name": "description", "type": "text"},
                    {"name": "code", "type": "text"},
                ],
            }
        )

    ctx: dict[str, Any] = {
        "schema": {
            "n_rows": int(metadata.get("n_rows_before", 0)),
            "n_cols": int(metadata.get("n_cols", len(safe_columns))),
            "columns": safe_columns,
        },
        "current_pipeline": [dict(step) for step in current_pipeline],
        "allowed_steps": allowed_steps,
        "user_message": user_message.strip(),
    }
    if current_script:
        ctx["current_script"] = current_script
    if conversation_history:
        ctx["conversation_history"] = [
            {
                "role": str(msg.get("role", "user")),
                "content": str(msg.get("content", "")),
            }
            for msg in conversation_history[-10:]
            if msg.get("content")
        ]
    if last_execution:
        safe_exec: dict[str, Any] = {}
        if last_execution.get("kind"):
            safe_exec["kind"] = str(last_execution["kind"])
        if last_execution.get("step_title"):
            safe_exec["step_title"] = str(last_execution["step_title"])
        if last_execution.get("code"):
            safe_exec["code"] = str(last_execution["code"])
        if last_execution.get("error"):
            safe_exec["error"] = str(last_execution["error"])
        if safe_exec:
            ctx["last_execution"] = safe_exec
    return ctx


# 檢查 AI 回傳的每個步驟都是允許的操作，或附有程式碼的 custom_code。
def validate_planned_pipeline(
    pipeline: list[dict[str, Any]], allowed_ops: set[str]
) -> list[dict[str, Any]]:
    """Verify every planned step uses an allowlisted operation or valid custom_code."""
    permitted = set(allowed_ops) | {"custom_code"}
    sanitized: list[dict[str, Any]] = []
    for step in pipeline:
        if not isinstance(step, dict) or step.get("op") not in permitted:
            raise ValueError(
                f"Disallowed or invalid AI pipeline step（不允許或無效的 AI 步驟）：{step!r}"
            )
        cleaned = dict(step)
        if cleaned.get("op") == "custom_code":
            code_text = str(cleaned.get("code") or "").strip()
            if not code_text:
                raise ValueError(
                    "Disallowed or invalid AI pipeline step（custom_code 缺少程式碼）："
                    f"{step!r}"
                )
            cleaned["code"] = code_text
            cleaned["title"] = str(cleaned.get("title") or "自訂清理步驟")
            cleaned["description"] = str(
                cleaned.get("description") or "執行自訂 pandas 資料清理轉換。"
            )
        sanitized.append(cleaned)
    return sanitized


# 把去識別的 context 送到 bridge 讓 AI 規劃，並檢查 AI 回傳的步驟和指令。
def plan_with_bridge_full(
    bridge_url: str,
    blind_context: dict[str, Any],
    model: str = "sonnet",
) -> tuple[bool, str, list[dict[str, Any]] | None, dict[str, str] | None, str]:
    """Send blind context + model to host AI CLI bridge and return thinking + plan."""
    address = f"{bridge_url.rstrip('/')}/plan"
    payload = {**blind_context, "model": model}
    try:
        response = requests.post(
            address, json=payload, headers=bridge_headers(), timeout=60
        )
    except requests.ConnectionError:
        return (
            False,
            f"無法連線至本機 AI Bridge（{address}）。"
            "請在本機執行 `python ai_bridge.py`，或切換回「內建盲測引擎（離線）」。",
            None,
            None,
            "",
        )
    except requests.Timeout:
        return False, f"連線至本機 AI Bridge（{address}）逾時。", None, None, ""

    try:
        body = response.json()
    except requests.exceptions.JSONDecodeError:
        return (
            False,
            f"本機 AI Bridge 回傳非 JSON 格式（HTTP {response.status_code}）。",
            None,
            None,
            "",
        )

    if not response.ok:
        detail = body.get("detail", body) if isinstance(body, dict) else body
        return (
            False,
            f"本機 AI Bridge 發生錯誤（HTTP {response.status_code}）：{detail}",
            None,
            None,
            "",
        )

    allowed_ops = {item["op"] for item in blind_context.get("allowed_steps", [])}
    try:
        pipeline = validate_planned_pipeline(body.get("pipeline", []), allowed_ops)
    except ValueError as error:
        return False, str(error), None, None, ""

    raw_cmd = body.get("command")
    command: dict[str, str] | None = None
    if raw_cmd is not None:
        if not isinstance(raw_cmd, dict) or not isinstance(raw_cmd.get("code"), str):
            return False, "AI 回傳的資料指令格式無效。", None, None, ""
        code_text = raw_cmd["code"].strip()
        if code_text:
            command = {
                "label": str(raw_cmd.get("label") or "資料指令"),
                "code": code_text,
            }

    thinking = str(body.get("thinking") or "").strip()
    return True, str(body.get("reply", "已更新流程或資料指令。")), pipeline, command, thinking


# 舊版相容用：同上，但不回傳 AI 的思考過程。
def plan_with_bridge(
    bridge_url: str,
    blind_context: dict[str, Any],
    model: str = "sonnet",
) -> tuple[bool, str, list[dict[str, Any]] | None, dict[str, str] | None]:
    """Backwards-compatible wrapper returning (ok, reply, pipeline, command)."""
    ok, reply, pipeline, command, _ = plan_with_bridge_full(
        bridge_url, blind_context, model=model
    )
    return ok, reply, pipeline, command


# 離線模式：產生規劃過程的說明文字。
def build_offline_thinking(
    blind_context: dict[str, Any],
    prev_pipeline: list[dict[str, Any]],
    new_pipeline: list[dict[str, Any]],
    command: dict[str, str] | None,
) -> str:
    """Build a transparent, privacy-safe reasoning trace for offline planning."""
    schema = blind_context.get("schema") or {}
    cols = schema.get("columns") or []
    message = str(blind_context.get("user_message", "")).strip()
    mentions = _extract_mentioned_columns(message, schema)

    lines = [f"1. 讀取欄位結構（共 {len(cols)} 欄，0 筆原始資料暴露）。"]
    if mentions:
        tags = "、".join(
            f"@{m['name']}（{'數值' if m['role'] == 'numeric' else '文字'}）"
            for m in mentions
        )
        lines.append(f"2. 辨識標記欄位：{tags}。")
    else:
        any_col = _find_any_column(message, schema)
        if any_col:
            lines.append(f"2. 偵測目標欄位：`{any_col}`。")
        else:
            lines.append("2. 未指定單一欄位，將針對適用欄位規劃動作。")

    if new_pipeline != prev_pipeline:
        ops = " → ".join(s.get("op", "") for s in new_pipeline) or "（空白）"
        lines.append(f"3. 更新清理流程步驟：{ops}。")
    else:
        lines.append(f"3. 保留既有清理流程（目前 {len(new_pipeline)} 個步驟）。")

    if command is not None:
        lines.append(f"4. 產生隔離容器資料指令「{command['label']}」，交由後端安全執行並回傳至 Output 視窗。")
    elif new_pipeline != prev_pipeline:
        lines.append("4. 送交後端隔離容器重新執行清理流程並更新流程圖。")
    else:
        lines.append("4. 未偵測到可執行的步驟或資料指令。")
    return "\n".join(lines)


# 找出使用者訊息中用 @欄位名 指定的欄位。
def _extract_mentioned_columns(
    text: str, schema: dict[str, Any]
) -> list[dict[str, str]]:
    """Extract schema columns explicitly tagged with @column_name."""
    by_lower = {
        str(col.get("name", "")).lower(): {
            "name": str(col.get("name", "")),
            "role": str(col.get("role", "categorical")),
        }
        for col in (schema.get("columns") or [])
        if col.get("name")
    }
    found: list[dict[str, str]] = []
    seen: set[str] = set()
    for token in re.findall(r"@([a-zA-Z0-9_\u4e00-\u9fff-]+)", text):
        spec = by_lower.get(token.lower())
        if spec and spec["name"] not in seen:
            seen.add(spec["name"])
            found.append(spec)
    return found


# 從使用者訊息中找出提到的數值欄位。
def _find_target_column(text: str, schema: dict[str, Any]) -> str | None:
    """Detect a numeric column name explicitly mentioned (prioritizing @mentions)."""
    for col in _extract_mentioned_columns(text, schema):
        if col["role"] == "numeric":
            return col["name"]
    lowered = text.lower()
    for col in schema.get("columns") or []:
        if col.get("role") == "numeric":
            name = str(col.get("name", ""))
            if name and name.lower() in lowered:
                return name
    return None


# 從使用者訊息中找出提到的任何欄位。
def _find_any_column(text: str, schema: dict[str, Any]) -> str | None:
    """Detect any column name mentioned in the user message (prioritizing @mentions)."""
    mentions = _extract_mentioned_columns(text, schema)
    if mentions:
        return mentions[0]["name"]
    lowered = text.lower()
    for col in schema.get("columns") or []:
        name = str(col.get("name", ""))
        if name and name.lower() in lowered:
            return name
    return None


# 從使用者訊息中找出提到的類別欄位。
def _find_categorical_column(text: str, schema: dict[str, Any]) -> str | None:
    """Detect a categorical column name mentioned in the user message."""
    for col in _extract_mentioned_columns(text, schema):
        if col["role"] != "numeric":
            return col["name"]
    lowered = text.lower()
    for col in schema.get("columns") or []:
        if col.get("role") != "numeric":
            name = str(col.get("name", ""))
            if name and name.lower() in lowered:
                return name
    return None


# 回傳第一個欄位名稱。
def _first_column(schema: dict[str, Any]) -> str | None:
    cols = schema.get("columns") or []
    return str(cols[0].get("name")) if cols else None


# 回傳第一個數值欄位名稱。
def _first_numeric_column(schema: dict[str, Any]) -> str | None:
    for col in schema.get("columns") or []:
        if col.get("role") == "numeric":
            return str(col.get("name"))
    return None


# 回傳第一個類別欄位名稱。
def _first_categorical_column(schema: dict[str, Any]) -> str | None:
    for col in schema.get("columns") or []:
        if col.get("role") != "numeric":
            return str(col.get("name"))
    return None


# 流程中已有同類步驟就更新它，沒有就加到最後。
def _upsert_step(
    pipeline: list[dict[str, Any]], new_step: dict[str, Any]
) -> list[dict[str, Any]]:
    """Update existing step with same op (and target if applicable), or append it."""
    updated = [dict(step) for step in pipeline]
    for idx, existing in enumerate(updated):
        if existing.get("op") == new_step.get("op") and existing.get("target") == new_step.get("target"):
            updated[idx] = dict(new_step)
            return updated
    updated.append(dict(new_step))
    return updated


# 離線模式：依關鍵字產生查詢或畫圖的資料指令。
def _plan_data_command(
    message: str,
    lower: str,
    schema: dict[str, Any],
    target_col: str | None,
) -> tuple[str, dict[str, str]] | None:
    """Generate an isolated pandas data-execution command when requested."""
    code_match = re.search(r"```(?:python)?\s*(.*?)```", message, flags=re.DOTALL)
    if code_match:
        snippet = code_match.group(1).strip()
        if snippet:
            return "已在隔離容器執行指定資料指令。", {"label": "自訂資料指令", "code": snippet}

    if lower.startswith(("df.", "df[", "result =", "result=", "plt.", "sns.")):
        return "已在隔離容器執行指定資料指令。", {"label": "自訂資料指令", "code": message}

    if any(k in lower for k in ["pair plot", "pairplot", "散佈圖矩陣", "散點圖矩陣", "scatter_matrix"]):
        code = (
            "num_df = df.select_dtypes(include='number').dropna()\n"
            "g = sns.pairplot(num_df, diag_kind='hist', plot_kws={'alpha': 0.65, 's': 24})\n"
            "g.fig.suptitle('Numeric Columns Pair Plot', y=1.02)"
        )
        return (
            "已於隔離容器繪製數值欄位 Pair Plot（圖片顯示於左側 Output 視窗）。",
            {"label": "數值欄位 Pair Plot", "code": code},
        )

    if any(k in lower for k in ["熱力圖", "熱圖", "heatmap"]) or (
        any(k in lower for k in ["相關", "corr"]) and any(k in lower for k in ["圖", "畫", "plot", "chart"])
    ):
        code = (
            "corr = df.select_dtypes(include='number').corr()\n"
            "fig, ax = plt.subplots(figsize=(6.5, 5))\n"
            "sns.heatmap(corr, annot=True, fmt='.2f', cmap='coolwarm', center=0, ax=ax)\n"
            "ax.set_title('Correlation Heatmap')\n"
            "plt.tight_layout()"
        )
        return (
            "已於隔離容器繪製數值欄位相關係數熱力圖（圖片顯示於左側 Output 視窗）。",
            {"label": "相關係數熱力圖", "code": code},
        )

    if any(k in lower for k in ["箱型圖", "盒鬚圖", "boxplot", "box plot"]):
        col = target_col or _first_numeric_column(schema)
        if col:
            code = (
                "fig, ax = plt.subplots(figsize=(6.5, 4))\n"
                f"sns.boxplot(x=df[{col!r}].dropna(), ax=ax)\n"
                f"ax.set_title('Boxplot of {col}')\n"
                "plt.tight_layout()"
            )
            return (
                f"已於隔離容器繪製 `{col}` 箱型圖（圖片顯示於左側 Output 視窗）。",
                {"label": f"{col} 箱型圖", "code": code},
            )

    if any(k in lower for k in ["直方圖", "hist", "histogram", "分布圖", "分佈圖"]):
        col = target_col or _first_numeric_column(schema)
        if col:
            code = (
                "fig, ax = plt.subplots(figsize=(6.5, 4))\n"
                f"sns.histplot(df[{col!r}].dropna(), kde=True, ax=ax)\n"
                f"ax.set_title('Distribution of {col}')\n"
                "plt.tight_layout()"
            )
            return (
                f"已於隔離容器繪製 `{col}` 分布直方圖（圖片顯示於左側 Output 視窗）。",
                {"label": f"{col} 分布直方圖", "code": code},
            )

    if any(k in lower for k in ["長條圖", "條狀圖", "bar plot", "barplot", "barchart", "畫", "繪圖", "plot", "chart"]):
        any_col = _find_any_column(message, schema)
        if any_col:
            col_role = next(
                (
                    str(c.get("role", "categorical"))
                    for c in (schema.get("columns") or [])
                    if str(c.get("name")) == any_col
                ),
                "categorical",
            )
            if col_role == "numeric":
                code = (
                    "fig, ax = plt.subplots(figsize=(6.5, 4))\n"
                    f"sns.histplot(df[{any_col!r}].dropna(), kde=True, ax=ax)\n"
                    f"ax.set_title('Distribution of {any_col}')\n"
                    "plt.tight_layout()"
                )
            else:
                code = (
                    "fig, ax = plt.subplots(figsize=(6.5, 4))\n"
                    f"vc = df[{any_col!r}].fillna('(NA)').value_counts().head(15)\n"
                    "sns.barplot(x=vc.values, y=vc.index.astype(str), ax=ax)\n"
                    f"ax.set_title('Counts of {any_col}')\n"
                    "ax.set_xlabel('count')\n"
                    "plt.tight_layout()"
                )
            return (
                f"已於隔離容器繪製 `{any_col}` 圖表（圖片顯示於左側 Output 視窗）。",
                {"label": f"{any_col} 圖表", "code": code},
            )

    is_inspect = any(
        k in lower
        for k in [
            "查",
            "看",
            "檢",
            "列",
            "顯示",
            "哪",
            "多少",
            "幾筆",
            "count",
            "check",
            "show",
            "inspect",
            "list",
            "preview",
        ]
    )
    is_modify = any(
        k in lower
        for k in [
            "去",
            "刪",
            "移",
            "濾",
            "清",
            "加",
            "建",
            "重",
            "drop",
            "remove",
            "filter",
            "trim",
            "dedup",
            "clear",
            "reset",
            "add",
            "standard",
        ]
    )

    head_match = re.search(r"前\s*(\d+)\s*[筆列]", message)
    if head_match or any(
        k in lower for k in ["前幾筆", "看前", "head", "預覽", "看資料", "顯示資料"]
    ):
        n = int(head_match.group(1)) if head_match else 10
        n = max(1, min(n, 200))
        return (
            f"已於隔離容器執行指令：顯示目前資料前 {n} 筆。",
            {"label": f"查看前 {n} 筆資料", "code": f"df.head({n})"},
        )

    tail_match = re.search(r"後\s*(\d+)\s*[筆列]", message)
    if tail_match or any(k in lower for k in ["後幾筆", "最後幾筆", "tail"]):
        n = int(tail_match.group(1)) if tail_match else 10
        n = max(1, min(n, 200))
        return (
            f"已於隔離容器執行指令：顯示目前資料後 {n} 筆。",
            {"label": f"查看後 {n} 筆資料", "code": f"df.tail({n})"},
        )

    has_na_kw = (
        any(k in lower for k in ["缺失", "缺值", "空值", "遺漏", "漏值", "missing", "n/a"])
        or bool(re.search(r"(?<![a-z0-9_])(?:na|nan|null|isna|none)(?![a-z0-9_])", lower))
    )
    if has_na_kw and not is_modify:
        any_col = _find_any_column(message, schema)
        if any_col:
            code = (
                f"na_cnt = int(df[{any_col!r}].isna().sum())\n"
                "total = int(len(df))\n"
                "ratio = round(na_cnt / total * 100, 2) if total else 0.0\n"
                f"result = f'{any_col} NA = {{na_cnt}} / {{total}} ({{ratio}}%)'"
            )
            return (
                f"已於隔離容器統計 `{any_col}` 的 NA／缺失筆數（結果顯示於左側 Output 視窗）。",
                {"label": f"{any_col} NA 數量", "code": code},
            )
        return (
            "已於隔離容器執行缺失值檢查（結果僅呈現於左側 Output 視窗）。",
            {
                "label": "檢查各欄位缺失值",
                "code": (
                    "result = pd.DataFrame({\n"
                    "    'column': df.columns,\n"
                    "    'missing_count': [int(df[c].isna().sum()) for c in df.columns],\n"
                    "    'missing_ratio': [round(float(df[c].isna().mean()), 4) for c in df.columns],\n"
                    "})"
                ),
            },
        )

    cat_col = _find_categorical_column(message, schema) or _first_categorical_column(schema)
    num_col = target_col or _first_numeric_column(schema)
    if cat_col and num_col and (
        any(k in lower for k in ["分組", "依各", "各個", "各部門", "groupby"])
        or ("各" in message and any(k in lower for k in ["計算", "加總", "平均", "統計", "看", "sum", "mean", "avg", "median"]))
    ):
        return (
            f"已依 `{cat_col}` 分組計算 `{num_col}` 統計量（結果顯示於左側 Output 視窗）。",
            {
                "label": f"依 {cat_col} 分組統計 {num_col}",
                "code": (
                    f"result = df.groupby({cat_col!r}, dropna=False)[{num_col!r}]"
                    ".agg(['count', 'mean', 'median', 'min', 'max']).reset_index()"
                ),
            },
        )

    is_range_filter = any(
        k in lower for k in ["範圍", "區間", "上下界", "介於", "range", "bound", "過濾", "篩選", "保留", "限制"]
    )
    stat_defs: list[tuple[str, list[str]]] = [
        ("mean", ["mean", "平均", "平均值", "avg", "average"]),
        ("median", ["median", "中位數"]),
        ("std", ["std", "標準差"]),
        ("sum", ["sum", "總和", "加總"]),
        ("var", ["var", "變異數"]),
    ]
    if not is_range_filter:
        stat_defs.extend(
            [
                ("min", ["min", "最小值", "最小"]),
                ("max", ["max", "最大值", "最大"]),
            ]
        )

    matched_stats = [
        stat_name
        for stat_name, kws in stat_defs
        if any(
            (
                re.search(rf"(?<![a-z0-9_]){re.escape(kw)}(?![a-z0-9_])", lower)
                if kw.isascii()
                else kw in lower
            )
            for kw in kws
        )
    ]
    if matched_stats:
        if target_col:
            if len(matched_stats) == 1:
                st_name = matched_stats[0]
                code = (
                    f"val = df[{target_col!r}].{st_name}()\n"
                    f"result = 'NaN (無有效數值)' if pd.isna(val) else f'{target_col} {st_name} = {{float(val):.4f}}'"
                )
                return (
                    f"已於隔離容器計算 `{target_col}` 的 `{st_name}`（結果顯示於左側 Output 視窗）。",
                    {"label": f"{target_col} 的 {st_name}", "code": code},
                )
            entries = ", ".join(
                f"{st_name!r}: (None if pd.isna(df[{target_col!r}].{st_name}()) else round(float(df[{target_col!r}].{st_name}()), 4))"
                for st_name in matched_stats
            )
            code = f"result = pd.DataFrame([{{'column': {target_col!r}, {entries}}}])"
            return (
                f"已於隔離容器計算 `{target_col}` 的 {', '.join(matched_stats)}（結果顯示於左側 Output 視窗）。",
                {"label": f"{target_col} 統計 ({', '.join(matched_stats)})", "code": code},
            )
        agg_list = ", ".join(repr(s) for s in matched_stats)
        code = (
            f"result = df.select_dtypes(include='number').agg([{agg_list}]).T.round(4)"
            ".reset_index().rename(columns={'index': 'column'})"
        )
        return (
            f"已於隔離容器計算所有數值欄位的 {', '.join(matched_stats)}（結果顯示於左側 Output 視窗）。",
            {"label": f"數值欄位 {', '.join(matched_stats)}", "code": code},
        )

    if any(k in lower for k in ["統計", "摘要", "describe", "summary"]):
        any_col = _find_any_column(message, schema)
        if any_col:
            col_role = next(
                (
                    str(c.get("role", "categorical"))
                    for c in (schema.get("columns") or [])
                    if str(c.get("name")) == any_col
                ),
                "categorical",
            )
            if col_role == "numeric":
                code = (
                    f"s = df[{any_col!r}]\n"
                    "desc = s.describe()\n"
                    f"na_cnt = int(s.isna().sum())\n"
                    "rows = [{'metric': 'count', 'value': int(s.count())}, {'metric': 'NA', 'value': na_cnt}]\n"
                    "for k in ['mean', 'std', 'min', '25%', '50%', '75%', 'max']:\n"
                    "    v = desc.get(k)\n"
                    "    rows.append({'metric': k, 'value': None if pd.isna(v) else round(float(v), 4)})\n"
                    "result = pd.DataFrame(rows)"
                )
            else:
                code = (
                    f"s = df[{any_col!r}]\n"
                    "total = int(len(s))\n"
                    "non_null = int(s.notna().sum())\n"
                    "na_cnt = int(s.isna().sum())\n"
                    "n_unique = int(s.nunique(dropna=True))\n"
                    "vc = s.value_counts(dropna=False)\n"
                    "top_val = vc.index[0] if len(vc) else None\n"
                    "top_cnt = int(vc.iloc[0]) if len(vc) else 0\n"
                    f"print(f'{any_col}｜總筆數: {{total}}｜非空: {{non_null}}｜NA: {{na_cnt}}｜不重複: {{n_unique}}｜最常見: {{top_val}} ({{top_cnt}})')\n"
                    "vc_df = vc.reset_index()\n"
                    f"vc_df.columns = [{any_col!r}, 'count']\n"
                    "vc_df['ratio(%)'] = (vc_df['count'] / max(total, 1) * 100).round(2)\n"
                    "result = vc_df"
                )
            return (
                f"已於隔離容器產生 `{any_col}` 的欄位摘要（結果顯示於左側 Output 視窗）。",
                {"label": f"{any_col} 摘要統計", "code": code},
            )
        return (
            "已於隔離容器執行資料摘要統計（結果僅呈現於左側 Output 視窗）。",
            {
                "label": "數值與欄位摘要統計",
                "code": "result = df.describe(include='all').T.reset_index().rename(columns={'index': 'column'})",
            },
        )

    if (
        any(k in lower for k in ["負數", "負值", "小於0", "小於 0", "negative"])
        and is_inspect
        and not is_modify
    ):
        col = target_col or _first_numeric_column(schema)
        if col:
            return (
                f"已於隔離容器篩選 `{col}` 小於 0 的資料列。",
                {"label": f"檢查 {col} 負數列", "code": f"df[df[{col!r}] < 0]"},
            )

    if any(k in lower for k in ["重複", "dup"]) and is_inspect and not is_modify:
        return (
            "已於隔離容器檢查重複資料列。",
            {"label": "檢查重複資料列", "code": "df[df.duplicated(keep=False)]"},
        )

    if any(k in lower for k in ["分佈", "分布", "唯一", "類別", "計數", "value_counts", "distinct", "unique"]):
        col = _find_any_column(message, schema) or _first_categorical_column(schema) or _first_column(schema)
        if col:
            return (
                f"已計算 `{col}` 欄位分佈計數。",
                {
                    "label": f"查看 {col} 分佈計數",
                    "code": f"result = df[{col!r}].value_counts(dropna=False).reset_index()",
                },
            )

    if any(k in lower for k in ["排序", "最高", "最低", "前幾大", "sort", "top"]):
        col = target_col or _first_numeric_column(schema)
        if col:
            asc = any(k in lower for k in ["由小到大", "升冪", "最低", "最小", "asc"])
            return (
                f"已依 `{col}` 排序並輸出前 20 筆。",
                {"label": f"依 {col} 排序", "code": f"df.sort_values(by={col!r}, ascending={asc}).head(20)"},
            )

    if any(k in lower for k in ["欄位", "型別", "幾筆", "幾欄", "shape", "dtype", "info"]) and not is_modify:
        return (
            "已於隔離容器檢視欄位型別與非空筆數。",
            {
                "label": "檢視欄位型別與非空筆數",
                "code": (
                    "result = pd.DataFrame({\n"
                    "    'column': df.columns,\n"
                    "    'dtype': [str(df[c].dtype) for c in df.columns],\n"
                    "    'non_null': [int(df[c].notna().sum()) for c in df.columns],\n"
                    "})"
                ),
            },
        )

    return None


# 離線模式（不呼叫 AI）：依關鍵字規則產生清理步驟和資料指令。
def plan_offline(
    blind_context: dict[str, Any],
) -> tuple[str, list[dict[str, Any]], dict[str, str] | None]:
    """Deterministically plan/update cleaning pipeline and/or data command (blind)."""
    message = str(blind_context.get("user_message", "")).strip()
    lower = message.lower()
    pipeline = [dict(step) for step in (blind_context.get("current_pipeline") or [])]
    schema = blind_context.get("schema") or {}
    target_col = _find_target_column(message, schema)
    numbers = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", message)]

    if any(k in lower for k in ["清空", "重置", "歸零", "空白流程", "clear", "reset"]):
        return "已清空所有清理步驟，流程圖恢復為空白狀態。", [], None

    if any(k in lower for k in ["標準", "一鍵", "full", "standard"]):
        full_steps: list[dict[str, Any]] = [
            {"op": "trim_whitespace"},
            {"op": "drop_duplicates"},
            {"op": "drop_missing_rows", "max_missing_ratio": 0.5},
            {"op": "drop_negative", **({"target": target_col} if target_col else {})},
            {
                "op": "filter_outliers_iqr",
                "iqr_multiplier": 1.5,
                **({"target": target_col} if target_col else {}),
            },
        ]
        return (
            "已建立標準 5 步驟盲測清理流程"
            "（清除前後空白 → 去除重複列 → 缺失比例過濾 → 移除負數 → IQR 離群值過濾）。",
            full_steps,
            None,
        )

    cmd_pair = _plan_data_command(message, lower, schema, target_col)
    if lower.startswith(("df.", "df[", "result =", "result=", "plt.", "sns.")) or "```" in message:
        assert cmd_pair is not None
        return cmd_pair[0], pipeline, cmd_pair[1]

    is_add_intent = any(
        k in lower for k in ["加入", "新增", "加上", "添加", "插入", "add ", "insert"]
    )
    is_remove = (
        any(k in lower for k in ["取消", "拿掉", "撤銷", "delete step", "remove step"])
        or (
            not is_add_intent
            and any(k in lower for k in ["刪除", "移除", "remove", "delete"])
            and any(k in lower for k in ["步驟", "step", "#"])
        )
    )
    if is_remove:
        remove_map = {
            "trim_whitespace": ["空白", "trim", "whitespace"],
            "drop_duplicates": ["重複", "dup"],
            "drop_missing_rows": ["缺失", "缺值", "missing"],
            "drop_negative": ["負", "negative"],
            "filter_outliers_iqr": ["異常", "離群", "極端", "iqr", "outlier"],
            "filter_range": ["範圍", "區間", "上下界", "range"],
        }
        for op, kws in remove_map.items():
            if any(kw in lower for kw in kws):
                new_pipe = [s for s in pipeline if s.get("op") != op]
                return f"已從流程中移除步驟 `{op}`。", new_pipe, None
        if numbers and 1 <= int(numbers[0]) <= len(pipeline):
            idx = int(numbers[0]) - 1
            removed = pipeline.pop(idx)
            return f"已移除第 {idx + 1} 步驟（`{removed.get('op')}`）。", pipeline, None
        if pipeline:
            removed = pipeline.pop()
            return f"已移除最後一個步驟（`{removed.get('op')}`）。", pipeline, None

    is_inspect_only = cmd_pair is not None and not any(
        k in lower
        for k in ["去", "刪", "移", "濾", "清", "加", "drop", "remove", "filter", "trim", "dedup", "add"]
    )
    if is_inspect_only and cmd_pair is not None:
        return cmd_pair[0], pipeline, cmd_pair[1]

    added: list[str] = []
    if any(k in lower for k in ["空白", "前後空白", "trim", "whitespace"]):
        pipeline = _upsert_step(pipeline, {"op": "trim_whitespace"})
        added.append("trim_whitespace")

    if any(k in lower for k in ["重複", "去重", "duplicate", "dedup"]) and (
        not is_inspect_only
    ):
        pipeline = _upsert_step(pipeline, {"op": "drop_duplicates"})
        added.append("drop_duplicates")

    has_na_kw = (
        any(k in lower for k in ["缺失", "缺值", "空值", "遺漏", "漏值", "missing"])
        or bool(re.search(r"(?<![a-z0-9_])(?:na|nan|null)(?![a-z0-9_])", lower))
    )
    has_drop_kw = any(k in lower for k in ["濾", "刪", "移", "去", "drop", "filter", "remove"])
    is_prepend = any(k in lower for k in ["最一開始", "最前面", "第一步", "開頭", "之前", "前，加入", "前加入"])

    if has_na_kw and has_drop_kw and any(k in lower for k in ["變數", "欄位", "column", "col"]):
        cheng_m = re.search(r"(\d+(?:\.\d+)?)\s*成", message)
        pct_m = re.search(r"(\d+(?:\.\d+)?)\s*%", message)
        ratio_m = re.search(r"(0\.\d+)", message)
        if cheng_m:
            threshold = float(cheng_m.group(1)) / 10.0
            pct_label = f"{int(round(threshold * 100))}%"
        elif pct_m:
            threshold = float(pct_m.group(1)) / 100.0
            pct_label = f"{pct_m.group(1)}%"
        elif ratio_m:
            threshold = float(ratio_m.group(1))
            pct_label = f"{int(round(threshold * 100))}%"
        else:
            threshold = 0.8
            pct_label = "80%"
        threshold = max(0.0, min(1.0, threshold))
        col_step = {
            "op": "custom_code",
            "title": f"刪除缺失超過 {pct_label} 的變數",
            "description": f"移除缺失值比例高於 {pct_label} 的欄位，僅保留有效資訊足夠的變數。",
            "code": f"df = df.loc[:, df.isna().mean() <= {threshold:.2f}].copy()",
        }
        pipeline = [s for s in pipeline if s.get("title") != col_step["title"]]
        if is_prepend:
            pipeline.insert(0, col_step)
        else:
            pipeline.append(col_step)
        return (
            f"已於清理流程{'最前面' if is_prepend else ''}加入步驟「{col_step['title']}」。",
            pipeline,
            None,
        )

    if has_na_kw and has_drop_kw:
        cnt_m = re.search(r"(?:超過|大於|>)\s*(\d+)\s*[個筆欄]", message)
        if cnt_m:
            max_na = int(cnt_m.group(1))
            row_step = {
                "op": "custom_code",
                "title": f"刪除缺失超過 {max_na} 個欄位的樣本",
                "description": f"移除單一資料列中缺失欄位數超過 {max_na} 個的樣本，確保資料完整度。",
                "code": f"df = df.loc[df.isna().sum(axis=1) <= {max_na}].copy()",
            }
            pipeline = [s for s in pipeline if s.get("title") != row_step["title"]]
            if is_prepend:
                pipeline.insert(0, row_step)
            else:
                pipeline.append(row_step)
            added.append(row_step["title"])
        else:
            ratio = numbers[0] if numbers and 0.0 <= numbers[0] <= 1.0 else 0.5
            pipeline = _upsert_step(
                pipeline, {"op": "drop_missing_rows", "max_missing_ratio": ratio}
            )
            added.append(f"drop_missing_rows(max_missing_ratio={ratio})")

    if any(k in lower for k in ["負數", "負值", "小於0", "小於 0", "negative"]):
        step: dict[str, Any] = {"op": "drop_negative"}
        if target_col:
            step["target"] = target_col
        pipeline = _upsert_step(pipeline, step)
        added.append("drop_negative")

    if any(k in lower for k in ["異常", "離群", "極端", "iqr", "outlier"]):
        k_val = numbers[0] if numbers and numbers[0] > 0 else 1.5
        step = {"op": "filter_outliers_iqr", "iqr_multiplier": k_val}
        if target_col:
            step["target"] = target_col
        pipeline = _upsert_step(pipeline, step)
        added.append(f"filter_outliers_iqr(iqr_multiplier={k_val})")

    if any(k in lower for k in ["範圍", "區間", "上下界", "介於", "range", "bound"]):
        step = {"op": "filter_range"}
        if len(numbers) >= 2:
            step["min_value"] = min(numbers[0], numbers[1])
            step["max_value"] = max(numbers[0], numbers[1])
        elif len(numbers) == 1:
            if any(k in lower for k in ["最大", "上限", "小於", "max", "below"]):
                step["max_value"] = numbers[0]
            else:
                step["min_value"] = numbers[0]
        if target_col:
            step["target"] = target_col
        pipeline = _upsert_step(pipeline, step)
        added.append("filter_range")

    if added and cmd_pair is not None:
        return (
            "已更新清理流程（" + "、".join(added) + "），並執行資料指令。",
            pipeline,
            cmd_pair[1],
        )

    if added:
        return (
            "盲測 AI 已更新清理流程，包含：" + "、".join(added) + "。",
            pipeline,
            None,
        )

    if cmd_pair is not None:
        return cmd_pair[0], pipeline, cmd_pair[1]

    return (
        "我僅能看到欄位結構（0 筆原始資料）。請下達流程圖步驟指令（例如：清除前後空白、去除重複列、"
        "移除負數、IQR 1.5 離群值過濾）或資料執行指令（例如：查看前 10 筆、檢查缺失值、摘要統計）。",
        pipeline,
        None,
    )
