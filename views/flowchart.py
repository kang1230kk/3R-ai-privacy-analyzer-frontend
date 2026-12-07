"""Interactive AI-described cleaning flowchart component with expandable source code."""

from __future__ import annotations

from typing import Any

import streamlit as st

FLOWCHART_HTML = """
<div class="fc-root">
  <div id="fc-toolbar" class="fc-toolbar">
    <div id="fc-summary" class="fc-summary"></div>
    <button id="btn-full-script" class="fc-script-btn" type="button">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <polyline points="16 18 22 12 16 6"/>
        <polyline points="8 6 2 12 8 18"/>
      </svg>
      <span>完整程式碼</span>
    </button>
  </div>

  <div id="fc-full-script-panel" class="fc-full-panel hidden">
    <div class="fc-code-head">
      <span class="fc-code-label">端到端清理腳本 clean_data(df)</span>
      <button id="btn-copy-full" class="fc-copy-btn" type="button">複製</button>
    </div>
    <pre class="fc-pre"><code id="fc-full-code"></code></pre>
  </div>

  <div id="fc-canvas" class="fc-canvas"></div>
</div>
"""

FLOWCHART_CSS = """
* {
  box-sizing: border-box;
}
:host {
  display: block;
  width: 100%;
  font-family: var(--st-font, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Noto Sans TC", sans-serif);
  color: var(--st-text-color, #0f172a);
}
.fc-root {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.fc-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
}
.fc-summary {
  font-size: 12.5px;
  opacity: 0.72;
}
.fc-script-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 5px 10px;
  border-radius: 8px;
  border: 1px solid var(--st-border-color, rgba(148, 163, 184, 0.35));
  background: var(--st-secondary-background-color, #f8fafc);
  color: var(--st-text-color, #1e293b);
  font: inherit;
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  transition: background 0.15s ease, border-color 0.15s ease;
}
.fc-script-btn:hover {
  border-color: var(--st-primary-color, #6366f1);
  background: color-mix(in srgb, var(--st-primary-color, #6366f1) 10%, transparent);
}
.fc-script-btn.active {
  border-color: var(--st-primary-color, #6366f1);
  color: var(--st-primary-color, #4f46e5);
  background: color-mix(in srgb, var(--st-primary-color, #6366f1) 12%, transparent);
}
.fc-script-btn svg {
  width: 13px;
  height: 13px;
}
.fc-full-panel {
  border: 1px solid var(--st-border-color, rgba(148, 163, 184, 0.3));
  border-radius: 12px;
  background: var(--st-secondary-background-color, #f8fafc);
  overflow: hidden;
}
.fc-full-panel.hidden {
  display: none;
}
.fc-code-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 7px 12px;
  border-bottom: 1px solid var(--st-border-color, rgba(148, 163, 184, 0.22));
}
.fc-code-label {
  font-size: 12px;
  font-weight: 600;
  opacity: 0.8;
}
.fc-copy-btn {
  border: 1px solid var(--st-border-color, rgba(148, 163, 184, 0.35));
  background: var(--st-background-color, #ffffff);
  color: var(--st-text-color, #334155);
  font: inherit;
  font-size: 11.5px;
  padding: 2px 8px;
  border-radius: 6px;
  cursor: pointer;
  transition: opacity 0.15s ease;
}
.fc-copy-btn:hover {
  opacity: 0.85;
}
.fc-pre {
  margin: 0;
  padding: 10px 12px;
  overflow-x: auto;
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-size: 12px;
  line-height: 1.55;
  white-space: pre;
}
.fc-canvas {
  display: flex;
  flex-direction: column;
  align-items: stretch;
  gap: 0;
  max-height: 540px;
  overflow-y: auto;
  padding: 2px 2px 4px 2px;
}
.fc-node {
  border-radius: 12px;
  padding: 12px 14px;
  border: 1px solid var(--st-border-color, rgba(148, 163, 184, 0.32));
  background: var(--st-background-color, #ffffff);
  transition: border-color 0.15s ease;
}
.fc-node.input-node {
  border-color: color-mix(in srgb, #4f46e5 42%, var(--st-border-color, rgba(148, 163, 184, 0.3)));
  background: color-mix(in srgb, #4f46e5 6%, var(--st-background-color, #ffffff));
}
.fc-node.step-node {
  border-left: 3.5px solid #10b981;
}
.fc-node.empty-node {
  border: 1.5px dashed var(--st-border-color, rgba(148, 163, 184, 0.5));
  background: var(--st-secondary-background-color, #f8fafc);
  text-align: center;
  padding: 18px 14px;
}
.fc-node-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
}
.fc-node-title {
  font-size: 14px;
  font-weight: 650;
  line-height: 1.35;
}
.fc-badges {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}
.fc-badge {
  font-size: 11.5px;
  font-weight: 550;
  padding: 2px 8px;
  border-radius: 999px;
  background: var(--st-secondary-background-color, rgba(148, 163, 184, 0.16));
  color: var(--st-text-color, #334155);
  white-space: nowrap;
}
.fc-badge.changed {
  background: color-mix(in srgb, #10b981 14%, transparent);
  color: #059669;
}
.fc-node-desc {
  margin-top: 6px;
  font-size: 13px;
  line-height: 1.55;
  opacity: 0.84;
  white-space: pre-wrap;
  word-break: break-word;
}
.fc-empty-title {
  font-size: 13.5px;
  font-weight: 600;
  opacity: 0.8;
}
.fc-empty-sub {
  margin-top: 4px;
  font-size: 12.5px;
  opacity: 0.62;
}
.fc-arrow {
  display: flex;
  justify-content: center;
  align-items: center;
  height: 24px;
  color: var(--st-text-color, #64748b);
  opacity: 0.45;
  flex-shrink: 0;
}
.fc-arrow svg {
  width: 16px;
  height: 22px;
}
.fc-code-details {
  margin-top: 8px;
}
.fc-code-summary {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  list-style: none;
  cursor: pointer;
  user-select: none;
  font-size: 12px;
  font-weight: 500;
  padding: 3px 8px;
  border-radius: 7px;
  color: var(--st-text-color, #475569);
  opacity: 0.78;
  background: var(--st-secondary-background-color, rgba(148, 163, 184, 0.12));
  transition: opacity 0.15s ease, background 0.15s ease;
}
.fc-code-summary::-webkit-details-marker {
  display: none;
}
.fc-code-summary:hover {
  opacity: 1;
}
.fc-code-summary svg {
  width: 12px;
  height: 12px;
}
.fc-chevron {
  transition: transform 0.15s ease;
}
.fc-code-details[open] .fc-chevron {
  transform: rotate(90deg);
}
.fc-step-code-box {
  margin-top: 6px;
  border-radius: 8px;
  border: 1px solid var(--st-border-color, rgba(148, 163, 184, 0.25));
  background: var(--st-secondary-background-color, #f8fafc);
  overflow: hidden;
}
"""

FLOWCHART_JS = """
const ARROW_SVG = '<svg viewBox="0 0 16 22" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><line x1="8" y1="1" x2="8" y2="18"/><polyline points="4 14 8 19 12 14"/></svg>';
const CODE_SVG = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="16 18 22 12 16 6"/><polyline points="8 6 2 12 8 18"/></svg>';
const CHEV_SVG = '<svg class="fc-chevron" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><polyline points="9 18 15 12 9 6"/></svg>';

function copyText(text, btn) {
  if (!navigator.clipboard) return;
  navigator.clipboard.writeText(text).then(() => {
    const prev = btn.textContent;
    btn.textContent = "已複製";
    setTimeout(() => {
      btn.textContent = prev;
    }, 1200);
  });
}

function makeBadge(text, changed) {
  const span = document.createElement("span");
  span.className = "fc-badge" + (changed ? " changed" : "");
  span.textContent = text;
  return span;
}

export default function(component) {
  const { data, parentElement } = component;
  const payload = data || {};
  const steps = Array.isArray(payload.steps) ? payload.steps : [];
  const fullScript = String(payload.full_script || "");

  const summaryEl = parentElement.querySelector("#fc-summary");
  const canvasEl = parentElement.querySelector("#fc-canvas");
  const btnFull = parentElement.querySelector("#btn-full-script");
  const fullPanel = parentElement.querySelector("#fc-full-script-panel");
  const fullCodeEl = parentElement.querySelector("#fc-full-code");
  const btnCopyFull = parentElement.querySelector("#btn-copy-full");

  if (!canvasEl || !summaryEl || !btnFull || !fullPanel || !fullCodeEl) return;

  fullCodeEl.textContent = fullScript;
  if (parentElement._fullScriptOpen) {
    fullPanel.classList.remove("hidden");
    btnFull.classList.add("active");
  } else {
    fullPanel.classList.add("hidden");
    btnFull.classList.remove("active");
  }

  btnFull.onclick = () => {
    parentElement._fullScriptOpen = !parentElement._fullScriptOpen;
    fullPanel.classList.toggle("hidden", !parentElement._fullScriptOpen);
    btnFull.classList.toggle("active", parentElement._fullScriptOpen);
  };

  btnCopyFull.onclick = () => copyText(fullScript, btnCopyFull);

  // Summary text
  if (steps.length > 0) {
    const first = steps[0];
    const last = steps[steps.length - 1];
    const nSteps = Math.max(0, steps.length - 1);
    const r0 = first.rows_after ?? first.rows_before;
    const r1 = last.rows_after ?? r0;
    const c0 = first.cols_after ?? first.cols_before;
    const c1 = last.cols_after ?? c0;
    let summary = "共 " + nSteps + " 個清理步驟";
    if (r0 != null && r1 != null) {
      summary += " · 資料列 " + r0 + " → " + r1;
    }
    if (c0 != null && c1 != null) {
      summary += " · 欄位 " + c0 + " → " + c1;
    }
    summaryEl.textContent = summary;
  } else {
    summaryEl.textContent = "尚無清理步驟";
  }

  // Render flowchart nodes
  canvasEl.innerHTML = "";
  steps.forEach((step, idx) => {
    if (idx > 0) {
      const arrow = document.createElement("div");
      arrow.className = "fc-arrow";
      arrow.innerHTML = ARROW_SVG;
      canvasEl.appendChild(arrow);
    }

    const node = document.createElement("div");
    const isInput = idx === 0;
    node.className = "fc-node " + (isInput ? "input-node" : "step-node");

    const head = document.createElement("div");
    head.className = "fc-node-head";

    const title = document.createElement("div");
    title.className = "fc-node-title";
    const rawTitle = step.title || step.step || step.op || ("步驟 " + (idx + 1));
    title.textContent = (idx + 1) + ". " + rawTitle;
    head.appendChild(title);

    const badges = document.createElement("div");
    badges.className = "fc-badges";
    const rBefore = step.rows_before;
    const rAfter = step.rows_after;
    const rRem = step.rows_removed || 0;
    const cBefore = step.cols_before;
    const cAfter = step.cols_after;
    const cRem = step.cols_removed || 0;

    if (rAfter == null) {
      // A planned step before any upload: no counts to show yet.
    } else if (isInput) {
      const shapeText =
        cAfter != null ? rAfter + " 列 × " + cAfter + " 欄" : rAfter + " 列";
      badges.appendChild(makeBadge(shapeText, false));
    } else {
      if (rRem !== 0) {
        const sign = rRem > 0 ? "-" + rRem : "+" + Math.abs(rRem);
        badges.appendChild(
          makeBadge(rBefore + " → " + rAfter + " 列 (" + sign + ")", true)
        );
      } else {
        badges.appendChild(makeBadge(rAfter + " 列", false));
      }
      if (cBefore != null && cAfter != null && cRem !== 0) {
        const cSign = cRem > 0 ? "-" + cRem : "+" + Math.abs(cRem);
        badges.appendChild(
          makeBadge(cBefore + " → " + cAfter + " 欄 (" + cSign + ")", true)
        );
      } else if (cAfter != null && cBefore != null) {
        badges.appendChild(makeBadge(cAfter + " 欄", false));
      }
    }
    head.appendChild(badges);
    node.appendChild(head);

    const descText = String(step.description || "").trim();
    const fallbackParams = String(step.params || "").trim();
    if (isInput) {
      const desc = document.createElement("div");
      desc.className = "fc-node-desc";
      desc.textContent =
        descText || "原始上傳資料集（AI 僅讀取欄位結構與程式碼，0 筆原始資料暴露）。";
      node.appendChild(desc);
    } else if (descText || fallbackParams) {
      const desc = document.createElement("div");
      desc.className = "fc-node-desc";
      desc.textContent = descText || fallbackParams;
      node.appendChild(desc);
    }

    const codeText = String(step.code || "").trim();
    if (!isInput && codeText) {
      const details = document.createElement("details");
      details.className = "fc-code-details";

      const summary = document.createElement("summary");
      summary.className = "fc-code-summary";
      summary.innerHTML = CHEV_SVG + CODE_SVG + "<span>原始程式碼</span>";
      details.appendChild(summary);

      const box = document.createElement("div");
      box.className = "fc-step-code-box";

      const bar = document.createElement("div");
      bar.className = "fc-code-head";
      const lbl = document.createElement("span");
      lbl.className = "fc-code-label";
      lbl.textContent = "Python (pandas)";
      const cBtn = document.createElement("button");
      cBtn.className = "fc-copy-btn";
      cBtn.type = "button";
      cBtn.textContent = "複製";
      cBtn.onclick = () => copyText(codeText, cBtn);
      bar.appendChild(lbl);
      bar.appendChild(cBtn);
      box.appendChild(bar);

      const pre = document.createElement("pre");
      pre.className = "fc-pre";
      const codeEl = document.createElement("code");
      codeEl.textContent = codeText;
      pre.appendChild(codeEl);
      box.appendChild(pre);

      details.appendChild(box);
      node.appendChild(details);
    }

    canvasEl.appendChild(node);
  });

  if (steps.length === 1) {
    const arrow = document.createElement("div");
    arrow.className = "fc-arrow";
    arrow.innerHTML = ARROW_SVG;
    canvasEl.appendChild(arrow);

    const empty = document.createElement("div");
    empty.className = "fc-node empty-node";
    const t = document.createElement("div");
    t.className = "fc-empty-title";
    t.textContent = "尚未建立清理步驟";
    const sub = document.createElement("div");
    sub.className = "fc-empty-sub";
    sub.textContent = "於右側 AI 助理輸入指令，即可自由撰寫端到端資料清理流程與說明";
    empty.appendChild(t);
    empty.appendChild(sub);
    canvasEl.appendChild(empty);
  }
}
"""

_FLOWCHART_COMPONENT = st.components.v2.component(
    "interactive_cleaning_flowchart",
    html=FLOWCHART_HTML,
    css=FLOWCHART_CSS,
    js=FLOWCHART_JS,
    isolate_styles=True,
)


# 畫出可以點開看程式碼的互動式流程圖。
def render_interactive_flowchart(
    steps: list[dict[str, Any]],
    full_script: str,
) -> None:
    """Render the interactive AI-described flowchart with click-to-expand code."""
    _FLOWCHART_COMPONENT(
        key="interactive_cleaning_flowchart_widget",
        data={
            "steps": steps,
            "full_script": full_script,
        },
    )
