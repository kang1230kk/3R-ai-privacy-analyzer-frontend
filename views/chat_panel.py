"""Modern right-hand AI chat room component with @column mention autocomplete."""

from __future__ import annotations

import time
from typing import Any

import streamlit as st

from client import ai_bridge_url, backend_url, execute
from planner import (
    DEFAULT_STEP_CATALOG,
    MODEL_OPTIONS,
    build_blind_ai_context,
    build_end_to_end_script,
    build_offline_thinking,
    plan_offline,
    plan_with_bridge_full,
)

MODEL_BY_LABEL = {item["label"]: item for item in MODEL_OPTIONS}
MODEL_LABELS = [item["label"] for item in MODEL_OPTIONS]

STUDIO_CSS = """
<style>
div[data-testid="stStatusWidget"],
[data-testid="stStatusWidget"],
.stStatusWidget,
div[data-testid="stAppDeployButton"],
.stAppDeployButton,
#MainMenu,
[data-testid="stMainMenu"] {
    display: none !important;
    visibility: hidden !important;
    opacity: 0 !important;
}
div[data-testid="stMainBlockContainer"] {
    padding-top: 4.5rem !important;
    padding-bottom: 1rem !important;
    padding-left: 1.5rem !important;
    padding-right: 1.25rem !important;
    max-width: 100%;
}
div[data-testid="stHorizontalBlock"]:has(.st-key-ai_chat_dock) {
    align-items: flex-start;
    overflow: visible !important;
}
div[data-testid="stColumn"]:has(.st-key-ai_chat_dock) {
    position: sticky;
    top: 4.5rem;
    align-self: flex-start;
    overflow: visible !important;
}
.st-key-ai_chat_dock {
    padding: 0;
}
</style>
"""

CHAT_HTML = """
<div class="chat-shell">
  <div class="chat-header">
    <div class="chat-title">
      <svg class="spark-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <path d="M12 3l1.9 5.8a2 2 0 0 0 1.3 1.3L21 12l-5.8 1.9a2 2 0 0 0-1.3 1.3L12 21l-1.9-5.8a2 2 0 0 0-1.3-1.3L3 12l5.8-1.9a2 2 0 0 0 1.3-1.3L12 3z"/>
      </svg>
      <span>AI 助理</span>
    </div>
    <div class="header-actions">
      <button id="btn-clear" class="icon-btn" type="button" title="清除對話">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
          <polyline points="3 6 5 6 21 6"/>
          <path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/>
          <path d="M10 11v6"/>
          <path d="M14 11v6"/>
          <path d="M9 6V4a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2"/>
        </svg>
      </button>
      <button id="btn-close" class="icon-btn" type="button" title="收合對話視窗">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
          <line x1="18" y1="6" x2="6" y2="18"/>
          <line x1="6" y1="6" x2="18" y2="18"/>
        </svg>
      </button>
    </div>
  </div>

  <div id="chat-feed" class="chat-messages"></div>

  <div class="composer-wrap">
    <div id="mention-menu" class="mention-menu hidden"></div>
    <div class="composer-card">
      <textarea id="chat-input" rows="1" placeholder="輸入指令，輸入 @ 可標記欄位..."></textarea>
      <div class="composer-bar">
        <div class="composer-left">
          <button id="btn-at" class="pill-btn" type="button" title="標記欄位 (@)">@</button>
          <select id="model-select" class="model-select" aria-label="選擇 AI 模型"></select>
        </div>
        <button id="btn-send" class="send-btn" type="button" title="送出 (Enter)">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round">
            <line x1="12" y1="19" x2="12" y2="5"/>
            <polyline points="5 12 12 5 19 12"/>
          </svg>
        </button>
      </div>
    </div>
  </div>
</div>
"""

CHAT_CSS = """
* {
  box-sizing: border-box;
}
:host {
  display: block;
  width: 100%;
  font-family: var(--st-font, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Noto Sans TC", sans-serif);
}
.chat-shell {
  display: flex;
  flex-direction: column;
  height: calc(100vh - 6.2rem);
  min-height: 460px;
  max-height: 860px;
  background: var(--st-background-color, #ffffff);
  color: var(--st-text-color, #0f172a);
  border: 1px solid var(--st-border-color, rgba(148, 163, 184, 0.28));
  border-radius: 16px;
  box-shadow: 0 4px 20px rgba(15, 23, 42, 0.05);
  overflow: hidden;
}
.chat-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 10px 14px;
  border-bottom: 1px solid var(--st-border-color, rgba(148, 163, 184, 0.22));
  flex-shrink: 0;
}
.chat-title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 14px;
  font-weight: 600;
  letter-spacing: 0.01em;
}
.spark-icon {
  width: 16px;
  height: 16px;
  color: var(--st-primary-color, #6366f1);
}
.header-actions {
  display: flex;
  align-items: center;
  gap: 4px;
}
.icon-btn {
  width: 30px;
  height: 30px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border: none;
  background: transparent;
  color: var(--st-text-color, #475569);
  opacity: 0.7;
  border-radius: 8px;
  cursor: pointer;
  transition: background 0.15s ease, opacity 0.15s ease;
}
.icon-btn:hover {
  opacity: 1;
  background: var(--st-secondary-background-color, rgba(148, 163, 184, 0.14));
}
.icon-btn svg {
  width: 15px;
  height: 15px;
}
.chat-messages {
  flex: 1;
  overflow-y: auto;
  padding: 16px 14px;
  display: flex;
  flex-direction: column;
  gap: 14px;
  scroll-behavior: smooth;
}
.msg-row {
  display: flex;
  width: 100%;
}
.msg-row.user {
  justify-content: flex-end;
}
.msg-row.assistant {
  justify-content: flex-start;
  align-items: flex-start;
  gap: 9px;
}
.bot-avatar {
  width: 24px;
  height: 24px;
  border-radius: 50%;
  flex-shrink: 0;
  margin-top: 2px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  background: color-mix(in srgb, var(--st-primary-color, #6366f1) 14%, transparent);
  color: var(--st-primary-color, #6366f1);
}
.bot-avatar svg {
  width: 13px;
  height: 13px;
}
.msg-bubble {
  font-size: 13.75px;
  line-height: 1.6;
  white-space: pre-wrap;
  word-break: break-word;
}
.msg-row.user .msg-bubble {
  max-width: 86%;
  padding: 9px 13px;
  border-radius: 16px 16px 4px 16px;
  background: var(--st-secondary-background-color, #f1f5f9);
  border: 1px solid var(--st-border-color, rgba(148, 163, 184, 0.2));
}
.msg-row.assistant .msg-bubble {
  max-width: calc(100% - 34px);
  padding: 2px 2px;
}
.assistant-col {
  display: flex;
  flex-direction: column;
  gap: 6px;
  max-width: calc(100% - 34px);
  min-width: 0;
  flex: 1;
}
.assistant-col .msg-bubble {
  max-width: 100%;
}
.thinking-box {
  border-radius: 10px;
  font-size: 12.5px;
  color: var(--st-text-color, #475569);
}
.thinking-summary {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  list-style: none;
  cursor: pointer;
  user-select: none;
  padding: 3px 8px 3px 6px;
  border-radius: 8px;
  font-size: 12px;
  font-weight: 500;
  opacity: 0.72;
  transition: opacity 0.15s ease, background 0.15s ease;
}
.thinking-summary::-webkit-details-marker {
  display: none;
}
.thinking-summary:hover {
  opacity: 1;
  background: var(--st-secondary-background-color, rgba(148, 163, 184, 0.14));
}
.thinking-summary svg {
  width: 13px;
  height: 13px;
  flex-shrink: 0;
}
.thinking-chevron {
  transition: transform 0.16s ease;
}
.thinking-box[open] .thinking-chevron {
  transform: rotate(90deg);
}
.thinking-body {
  margin: 4px 0 2px 8px;
  padding: 4px 0 4px 11px;
  border-left: 2px solid color-mix(in srgb, var(--st-text-color, #64748b) 22%, transparent);
  font-size: 12.5px;
  line-height: 1.55;
  opacity: 0.74;
  white-space: pre-wrap;
  word-break: break-word;
}
@keyframes thinkingPulse {
  0%, 100% { opacity: 0.45; transform: scale(0.95); }
  50% { opacity: 1; transform: scale(1.04); }
}
@keyframes shimmerText {
  0% { background-position: 100% 0; }
  100% { background-position: -100% 0; }
}
.bot-avatar.thinking-active {
  animation: thinkingPulse 1.4s ease-in-out infinite;
}
.thinking-live {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 2px;
  font-size: 13px;
  font-weight: 500;
}
.thinking-shimmer {
  background: linear-gradient(
    90deg,
    color-mix(in srgb, var(--st-text-color, #334155) 45%, transparent) 0%,
    var(--st-text-color, #0f172a) 50%,
    color-mix(in srgb, var(--st-text-color, #334155) 45%, transparent) 100%
  );
  background-size: 200% 100%;
  -webkit-background-clip: text;
  background-clip: text;
  color: transparent;
  animation: shimmerText 1.6s linear infinite;
}
.mention-chip {
  display: inline-block;
  padding: 0px 6px;
  margin: 0 1px;
  border-radius: 6px;
  font-size: 12.5px;
  font-weight: 600;
  background: color-mix(in srgb, var(--st-primary-color, #6366f1) 15%, transparent);
  color: var(--st-primary-color, #4f46e5);
}
.inline-code {
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-size: 12.25px;
  padding: 1px 5px;
  border-radius: 5px;
  background: var(--st-secondary-background-color, rgba(148, 163, 184, 0.16));
}
.composer-wrap {
  position: relative;
  padding: 8px 12px 12px 12px;
  flex-shrink: 0;
}
.mention-menu {
  position: absolute;
  left: 12px;
  right: 12px;
  bottom: calc(100% - 2px);
  z-index: 40;
  max-height: 224px;
  overflow-y: auto;
  padding: 6px;
  border-radius: 12px;
  background: var(--st-background-color, #ffffff);
  border: 1px solid var(--st-border-color, rgba(148, 163, 184, 0.35));
  box-shadow: 0 10px 30px rgba(15, 23, 42, 0.16);
}
.mention-menu.hidden {
  display: none;
}
.mention-header {
  font-size: 11px;
  opacity: 0.6;
  padding: 3px 8px 5px 8px;
}
.mention-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 7px 9px;
  border-radius: 8px;
  cursor: pointer;
  font-size: 13px;
}
.mention-item:hover,
.mention-item.active {
  background: color-mix(in srgb, var(--st-primary-color, #6366f1) 13%, transparent);
}
.mention-name {
  font-weight: 500;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.mention-name mark {
  background: transparent;
  color: var(--st-primary-color, #4f46e5);
  font-weight: 700;
}
.mention-role {
  font-size: 11px;
  padding: 1px 6px;
  border-radius: 999px;
  flex-shrink: 0;
  background: var(--st-secondary-background-color, rgba(148, 163, 184, 0.16));
  opacity: 0.8;
}
.mention-empty {
  font-size: 12.5px;
  opacity: 0.6;
  padding: 8px 10px;
}
.composer-card {
  background: var(--st-secondary-background-color, #f8fafc);
  border: 1px solid var(--st-border-color, rgba(148, 163, 184, 0.32));
  border-radius: 16px;
  padding: 10px 10px 8px 12px;
  transition: border-color 0.15s ease, box-shadow 0.15s ease;
}
.composer-card:focus-within {
  border-color: var(--st-primary-color, #6366f1);
  box-shadow: 0 0 0 2px color-mix(in srgb, var(--st-primary-color, #6366f1) 16%, transparent);
}
#chat-input {
  width: 100%;
  min-height: 24px;
  max-height: 120px;
  resize: none;
  border: none;
  outline: none;
  background: transparent;
  color: var(--st-text-color, #0f172a);
  font: inherit;
  font-size: 13.75px;
  line-height: 1.5;
  padding: 0;
  margin: 0 0 8px 0;
  overflow-y: auto;
}
#chat-input::placeholder {
  color: var(--st-text-color, #64748b);
  opacity: 0.5;
}
#chat-input:disabled {
  cursor: not-allowed;
  opacity: 0.55;
}
.composer-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.composer-left {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
  flex: 1;
}
.pill-btn {
  height: 26px;
  min-width: 26px;
  padding: 0 7px;
  border-radius: 8px;
  border: 1px solid var(--st-border-color, rgba(148, 163, 184, 0.3));
  background: transparent;
  color: var(--st-text-color, #334155);
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
  opacity: 0.8;
  transition: background 0.15s ease, opacity 0.15s ease;
}
.pill-btn:hover:not(:disabled) {
  opacity: 1;
  background: color-mix(in srgb, var(--st-text-color, #0f172a) 7%, transparent);
}
.pill-btn:disabled {
  opacity: 0.35;
  cursor: not-allowed;
}
.model-select {
  height: 26px;
  max-width: 195px;
  border: none;
  outline: none;
  border-radius: 8px;
  padding: 0 6px;
  background: transparent;
  color: var(--st-text-color, #334155);
  font: inherit;
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  opacity: 0.85;
}
.model-select:hover {
  opacity: 1;
  background: color-mix(in srgb, var(--st-text-color, #0f172a) 6%, transparent);
}
.model-select option {
  background: var(--st-background-color, #ffffff);
  color: var(--st-text-color, #0f172a);
}
.send-btn {
  width: 30px;
  height: 30px;
  border-radius: 50%;
  border: none;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  background: var(--st-primary-color, #6366f1);
  color: #ffffff;
  cursor: pointer;
  flex-shrink: 0;
  transition: opacity 0.15s ease, transform 0.1s ease;
}
.send-btn:hover:not(:disabled) {
  opacity: 0.9;
}
.send-btn:active:not(:disabled) {
  transform: scale(0.95);
}
.send-btn:disabled {
  opacity: 0.3;
  cursor: not-allowed;
}
.send-btn svg {
  width: 15px;
  height: 15px;
}
"""

CHAT_JS = """
const MENTION_REGEX = /(?:^|[\\s\\u4e00-\\u9fff\\u3000-\\u303f，。！？、：；（）()「」【】])@([a-zA-Z0-9_\\u4e00-\\u9fff-]*)$/;

function escapeHtml(text) {
  return String(text)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function formatMessageHtml(text, colSet) {
  let html = escapeHtml(text);
  html = html.replace(/`([^`]+)`/g, '<code class="inline-code">$1</code>');
  html = html.replace(/\\*\\*([^*]+)\\*\\*/g, '<strong>$1</strong>');
  html = html.replace(/@([a-zA-Z0-9_\\u4e00-\\u9fff-]+)/g, (full, name) => {
    if (colSet.size === 0 || colSet.has(name.toLowerCase())) {
      return '<span class="mention-chip">@' + name + '</span>';
    }
    return full;
  });
  return html;
}

function highlightMatch(name, query) {
  const safe = escapeHtml(name);
  if (!query) return safe;
  const idx = name.toLowerCase().indexOf(query.toLowerCase());
  if (idx < 0) return safe;
  return (
    escapeHtml(name.slice(0, idx)) +
    "<mark>" +
    escapeHtml(name.slice(idx, idx + query.length)) +
    "</mark>" +
    escapeHtml(name.slice(idx + query.length))
  );
}

export default function(component) {
  const { data, parentElement, setTriggerValue } = component;
  const payload = data || {};
  const messages = Array.isArray(payload.messages) ? payload.messages : [];
  const columns = Array.isArray(payload.columns) ? payload.columns : [];
  const models = Array.isArray(payload.models) ? payload.models : [];
  const selectedModel = payload.selected_model || (models[0] || "");
  const hasData = Boolean(payload.has_data);
  const lastNonce = payload.last_nonce || 0;

  const feed = parentElement.querySelector("#chat-feed");
  const input = parentElement.querySelector("#chat-input");
  const menu = parentElement.querySelector("#mention-menu");
  const modelSelect = parentElement.querySelector("#model-select");
  const btnSend = parentElement.querySelector("#btn-send");
  const btnAt = parentElement.querySelector("#btn-at");
  const btnClear = parentElement.querySelector("#btn-clear");
  const btnClose = parentElement.querySelector("#btn-close");

  if (!feed || !input || !menu || !modelSelect || !btnSend) {
    return;
  }

  const colSet = new Set(columns.map((c) => String(c.name || "").toLowerCase()));

  // Populate model dropdown
  modelSelect.innerHTML = "";
  models.forEach((label) => {
    const opt = document.createElement("option");
    opt.value = label;
    opt.textContent = label;
    if (label === selectedModel) opt.selected = true;
    modelSelect.appendChild(opt);
  });

  const BOT_SVG = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3l1.9 5.8a2 2 0 0 0 1.3 1.3L21 12l-5.8 1.9a2 2 0 0 0-1.3 1.3L12 21l-1.9-5.8a2 2 0 0 0-1.3-1.3L3 12l5.8-1.9a2 2 0 0 0 1.3-1.3L12 3z"/></svg>';
  const CHEVRON_SVG = '<svg class="thinking-chevron" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><polyline points="9 18 15 12 9 6"/></svg>';

  // Persist pending optimistic state across intermediate Streamlit reruns
  const pending = parentElement._pendingSend || null;
  if (pending && Number(lastNonce) >= Number(pending.nonce)) {
    parentElement._pendingSend = null;
  }
  const activePending = parentElement._pendingSend || null;
  const isPending = Boolean(activePending);

  function appendLivePending(text) {
    const userRow = document.createElement("div");
    userRow.className = "msg-row user";
    const userBubble = document.createElement("div");
    userBubble.className = "msg-bubble";
    userBubble.innerHTML = formatMessageHtml(text, colSet);
    userRow.appendChild(userBubble);
    feed.appendChild(userRow);

    const thinkRow = document.createElement("div");
    thinkRow.className = "msg-row assistant";
    const av = document.createElement("div");
    av.className = "bot-avatar thinking-active";
    av.innerHTML = BOT_SVG;
    const liveWrap = document.createElement("div");
    liveWrap.className = "thinking-live";
    liveWrap.innerHTML = '<span class="thinking-shimmer">正在思考...</span>';
    thinkRow.appendChild(av);
    thinkRow.appendChild(liveWrap);
    feed.appendChild(thinkRow);
  }

  // Render messages (empty when chat_history is empty)
  feed.innerHTML = "";
  let lastAssistantIdx = -1;
  messages.forEach((m, i) => {
    if (m.role !== "user") lastAssistantIdx = i;
  });

  messages.forEach((msg, idx) => {
    const role = msg.role === "user" ? "user" : "assistant";
    const row = document.createElement("div");
    row.className = "msg-row " + role;
    if (role === "user") {
      const bubble = document.createElement("div");
      bubble.className = "msg-bubble";
      bubble.innerHTML = formatMessageHtml(msg.content || "", colSet);
      row.appendChild(bubble);
    } else {
      const av = document.createElement("div");
      av.className = "bot-avatar";
      av.innerHTML = BOT_SVG;
      row.appendChild(av);

      const colWrap = document.createElement("div");
      colWrap.className = "assistant-col";

      const thinkingText = String(msg.thinking || "").trim();
      if (thinkingText) {
        const details = document.createElement("details");
        details.className = "thinking-box";
        if (idx === lastAssistantIdx) details.open = true;

        const summary = document.createElement("summary");
        summary.className = "thinking-summary";
        const dur = msg.duration_s != null ? " · " + msg.duration_s + "s" : "";
        summary.innerHTML = CHEVRON_SVG + "<span>思考過程" + escapeHtml(dur) + "</span>";
        details.appendChild(summary);

        const body = document.createElement("div");
        body.className = "thinking-body";
        body.innerHTML = formatMessageHtml(thinkingText, colSet);
        details.appendChild(body);
        colWrap.appendChild(details);
      }

      const bubble = document.createElement("div");
      bubble.className = "msg-bubble";
      bubble.innerHTML = formatMessageHtml(msg.content || "", colSet);
      colWrap.appendChild(bubble);
      row.appendChild(colWrap);
    }
    feed.appendChild(row);
  });
  if (isPending) {
    appendLivePending(activePending.text);
  }
  feed.scrollTop = feed.scrollHeight;

  // Reset input only when a sent message was just processed
  const prevProcessed = Number(input.dataset.lastNonce || "0");
  if (lastNonce && lastNonce !== prevProcessed) {
    input.value = "";
    input.dataset.lastNonce = String(lastNonce);
  }

  input.disabled = !hasData || isPending;
  btnAt.disabled = !hasData || isPending || columns.length === 0;
  modelSelect.disabled = isPending;
  input.placeholder = !hasData
    ? "請先至「資料檢視」匯入資料..."
    : isPending
    ? "AI 正在思考並執行..."
    : "輸入指令，輸入 @ 可標記欄位...";

  let mentionState = { open: false, atStart: -1, query: "", filtered: [], activeIdx: 0 };
  let suppressNewline = false;

  function autoResize() {
    input.style.height = "auto";
    input.style.height = Math.min(input.scrollHeight, 120) + "px";
  }

  function updateSendState() {
    btnSend.disabled = !hasData || Boolean(parentElement._pendingSend) || !input.value.trim();
  }

  function hideMention() {
    mentionState.open = false;
    menu.classList.add("hidden");
  }

  function insertMention(col) {
    if (!col) return;
    const pos = input.selectionStart || 0;
    const start = mentionState.atStart >= 0 ? mentionState.atStart : pos;
    const before = input.value.slice(0, start);
    const after = input.value.slice(pos);
    const inserted = "@" + col.name + " ";
    input.value = before + inserted + after;
    const nextPos = start + inserted.length;
    input.setSelectionRange(nextPos, nextPos);
    input.focus();
    hideMention();
    autoResize();
    updateSendState();
  }

  function renderMentionMenu() {
    if (!mentionState.open) {
      menu.classList.add("hidden");
      return;
    }
    menu.classList.remove("hidden");
    menu.innerHTML = "";

    const hdr = document.createElement("div");
    hdr.className = "mention-header";
    hdr.textContent = "選擇變數欄位（↑↓ 移動 · Enter 插入）";
    menu.appendChild(hdr);

    if (mentionState.filtered.length === 0) {
      const empty = document.createElement("div");
      empty.className = "mention-empty";
      empty.textContent = columns.length === 0 ? "尚未載入欄位" : "無符合的變數名稱";
      menu.appendChild(empty);
      return;
    }

    mentionState.filtered.forEach((col, idx) => {
      const item = document.createElement("div");
      item.className = "mention-item" + (idx === mentionState.activeIdx ? " active" : "");
      const nameSpan = document.createElement("span");
      nameSpan.className = "mention-name";
      nameSpan.innerHTML = "@" + highlightMatch(col.name, mentionState.query);
      const roleSpan = document.createElement("span");
      roleSpan.className = "mention-role";
      roleSpan.textContent = col.role === "numeric" ? "數值" : "文字";
      item.appendChild(nameSpan);
      item.appendChild(roleSpan);

      item.onmousedown = (e) => {
        e.preventDefault();
        insertMention(col);
      };
      menu.appendChild(item);
      if (idx === mentionState.activeIdx) {
        item.scrollIntoView({ block: "nearest" });
      }
    });
  }

  function refreshMention() {
    if (!hasData) {
      hideMention();
      return;
    }
    const pos = input.selectionStart || 0;
    const before = input.value.slice(0, pos);
    const match = before.match(MENTION_REGEX);
    if (!match) {
      hideMention();
      return;
    }
    const query = match[1] || "";
    const qLower = query.toLowerCase();
    const atStart = pos - query.length - 1;
    const matched = columns
      .filter((c) => !qLower || String(c.name).toLowerCase().includes(qLower))
      .sort((a, b) => {
        const aStarts = String(a.name).toLowerCase().startsWith(qLower) ? 0 : 1;
        const bStarts = String(b.name).toLowerCase().startsWith(qLower) ? 0 : 1;
        return aStarts - bStarts;
      });
    mentionState = {
      open: true,
      atStart,
      query,
      filtered: matched,
      activeIdx: 0,
    };
    renderMentionMenu();
  }

  function submitMessage() {
    const text = input.value.trim();
    if (!hasData || !text || parentElement._pendingSend) return;
    hideMention();
    const nonce = Date.now();
    parentElement._pendingSend = { nonce, text };
    input.value = "";
    input.dataset.lastNonce = String(nonce);
    input.disabled = true;
    btnAt.disabled = true;
    modelSelect.disabled = true;
    autoResize();
    updateSendState();

    // Optimistically show user message + live AI thinking indicator
    appendLivePending(text);
    feed.scrollTop = feed.scrollHeight;

    setTriggerValue("action", {
      type: "send",
      text,
      model_label: modelSelect.value,
      nonce,
    });
  }

  input.oninput = () => {
    autoResize();
    updateSendState();
    refreshMention();
  };

  input.onclick = () => {
    refreshMention();
  };

  input.onbeforeinput = (e) => {
    if (suppressNewline && e.inputType === "insertLineBreak") {
      e.preventDefault();
      suppressNewline = false;
    }
  };

  input.onkeyup = (e) => {
    if (e.key === "Enter") {
      suppressNewline = false;
    }
  };

  input.onkeydown = (e) => {
    if (e.isComposing || e.keyCode === 229) return;
    if (mentionState.open && mentionState.filtered.length > 0) {
      if (e.key === "ArrowDown") {
        e.preventDefault();
        e.stopPropagation();
        mentionState.activeIdx = (mentionState.activeIdx + 1) % mentionState.filtered.length;
        renderMentionMenu();
        return;
      }
      if (e.key === "ArrowUp") {
        e.preventDefault();
        e.stopPropagation();
        mentionState.activeIdx =
          (mentionState.activeIdx - 1 + mentionState.filtered.length) % mentionState.filtered.length;
        renderMentionMenu();
        return;
      }
      if (e.key === "Enter" || e.key === "Tab") {
        e.preventDefault();
        e.stopPropagation();
        suppressNewline = true;
        insertMention(mentionState.filtered[mentionState.activeIdx]);
        return;
      }
      if (e.key === "Escape") {
        e.preventDefault();
        e.stopPropagation();
        hideMention();
        return;
      }
    }
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      e.stopPropagation();
      suppressNewline = true;
      submitMessage();
    }
  };

  btnSend.onclick = () => submitMessage();

  btnAt.onclick = () => {
    if (!hasData || columns.length === 0) return;
    const pos = input.selectionStart || input.value.length;
    const before = input.value.slice(0, pos);
    const after = input.value.slice(pos);
    const needSpace = before.length > 0 && /[a-zA-Z0-9_]$/.test(before);
    const prefix = needSpace ? " @" : "@";
    input.value = before + prefix + after;
    const nextPos = pos + prefix.length;
    input.setSelectionRange(nextPos, nextPos);
    input.focus();
    autoResize();
    updateSendState();
    refreshMention();
  };

  modelSelect.onchange = () => {
    setTriggerValue("action", {
      type: "model",
      model_label: modelSelect.value,
      nonce: Date.now(),
    });
  };

  btnClear.onclick = () => {
    parentElement._pendingSend = null;
    setTriggerValue("action", { type: "clear", nonce: Date.now() });
  };

  btnClose.onclick = () => {
    setTriggerValue("action", { type: "close", nonce: Date.now() });
  };

  autoResize();
  updateSendState();
}
"""

_CHAT_COMPONENT = st.components.v2.component(
    "blind_ai_chat_room",
    html=CHAT_HTML,
    css=CHAT_CSS,
    js=CHAT_JS,
    isolate_styles=True,
)


# 加入讓右側 AI 對話框固定位置的 CSS。
def inject_studio_css() -> None:
    """Inject layout CSS so the right AI chat dock remains sticky and properly padded."""
    st.markdown(STUDIO_CSS, unsafe_allow_html=True)


# 把工作室頁面分成左邊主畫面和右邊 AI 對話框。
def studio_columns() -> tuple[Any, Any | None]:
    """Initialize state and split page into minimalist main canvas + right AI chat room."""
    inject_studio_css()
    st.session_state.setdefault("ai_panel_open", True)
    st.session_state.setdefault("selected_model_label", MODEL_LABELS[0])
    if st.session_state["selected_model_label"] not in MODEL_BY_LABEL:
        st.session_state["selected_model_label"] = MODEL_LABELS[0]
    st.session_state.setdefault("chat_history", [])
    st.session_state.setdefault("last_ai_context", None)
    st.session_state.setdefault("last_ai_exec_meta", None)
    st.session_state.setdefault("last_output", None)
    st.session_state.setdefault("last_chat_nonce", 0)

    if st.session_state["ai_panel_open"]:
        return st.columns([1.85, 1.0], gap="medium")
    return st.container(), None


# 對話框收起時，顯示重新打開的按鈕。
def render_reopen_chat_button() -> None:
    """Render a minimal reopen button when the right AI chat dock is collapsed."""
    if not st.session_state.get("ai_panel_open", True):
        if st.button("💬 AI", key="reopen_ai_chat_btn", use_container_width=True):
            st.session_state["ai_panel_open"] = True
            st.rerun()


# 處理一則訊息：建立去識別 context、問 AI、在後端執行，結果只顯示給人看。
def handle_ai_prompt(user_prompt: str) -> None:
    """Run AI planner (end-to-end script +/or data command) with zero raw data exposure."""
    result = st.session_state["result"]
    metadata = result.get("metadata") or {}
    pipeline = st.session_state.get("pipeline") or []
    step_catalog = st.session_state.get("step_catalog") or DEFAULT_STEP_CATALOG
    model_spec = MODEL_BY_LABEL[
        st.session_state.get("selected_model_label", MODEL_LABELS[0])
    ]

    prior_history = list(st.session_state.get("chat_history") or [])
    current_script = build_end_to_end_script(result.get("flowchart_steps"), pipeline)
    blind_context = build_blind_ai_context(
        metadata,
        pipeline,
        step_catalog,
        user_prompt,
        conversation_history=prior_history,
        last_execution=st.session_state.get("last_ai_exec_meta"),
        current_script=current_script,
    )
    st.session_state["last_ai_context"] = blind_context
    st.session_state.setdefault("chat_history", []).append(
        {"role": "user", "content": user_prompt}
    )

    t0 = time.perf_counter()
    prev_pipeline = [dict(s) for s in pipeline]

    if model_spec["provider"] == "claude":
        ok, reply, new_pipeline, command, thinking = plan_with_bridge_full(
            ai_bridge_url(),
            blind_context,
            model=model_spec["model"],
        )
        duration_s = round(time.perf_counter() - t0, 1)
        if not ok or new_pipeline is None:
            st.session_state["chat_history"].append(
                {
                    "role": "assistant",
                    "content": reply,
                    "thinking": thinking,
                    "duration_s": duration_s,
                }
            )
            return
    else:
        reply, new_pipeline, command = plan_offline(blind_context)
        thinking = build_offline_thinking(
            blind_context, prev_pipeline, new_pipeline, command
        )

    ok_exec, body = execute(
        backend_url(),
        st.session_state.get("file_name", "uploaded.csv"),
        st.session_state["csv_bytes"],
        pipeline=new_pipeline,
        code=command["code"] if command else None,
        max_rows=200,
    )
    duration_s = round(time.perf_counter() - t0, 1)
    if not ok_exec or not isinstance(body, dict):
        st.session_state["last_ai_exec_meta"] = {
            "kind": "execute_error",
            "code": (
                command["code"]
                if command
                else build_end_to_end_script(None, new_pipeline)
            ),
            "error": str(body),
        }
        st.session_state["chat_history"].append(
            {
                "role": "assistant",
                "content": f"執行失敗：{body}",
                "thinking": thinking,
                "duration_s": duration_s,
            }
        )
        return

    st.session_state["pipeline"] = new_pipeline
    st.session_state["result"] = body["analysis"]
    st.session_state["cleaned_preview"] = body.get("cleaned_preview")

    step_error = body.get("step_error")
    execution = body.get("execution")
    final_reply = reply

    if isinstance(step_error, dict):
        st.session_state["last_ai_exec_meta"] = {
            "kind": "pipeline_step",
            "step_title": step_error.get("title"),
            "code": step_error.get("code"),
            "error": step_error.get("error"),
        }
        st.session_state["last_output"] = {
            "kind": "step_error",
            "label": f"步驟執行錯誤：{step_error.get('title') or '清理步驟'}",
            "step_error": step_error,
        }
        err_msg = step_error.get("error") or "未知錯誤"
        final_reply = (
            f"{reply}\n\n⚠️ 步驟「{step_error.get('title') or '清理步驟'}」"
            f"執行錯誤：`{err_msg}`（你可以直接請我修正）。"
        )
    elif command is not None and execution is not None:
        st.session_state["last_ai_exec_meta"] = {
            "kind": "command",
            "code": execution.get("code") or command.get("code"),
            "error": None if execution.get("ok") else execution.get("error"),
        }
        st.session_state["last_output"] = {
            "kind": "command",
            "label": command["label"],
            "execution": execution,
        }
        if not execution.get("ok"):
            err_msg = execution.get("error") or "未知錯誤"
            final_reply = (
                f"{reply}\n\n⚠️ 指令執行錯誤：`{err_msg}`（你可以直接請我修正）。"
            )
    else:
        st.session_state["last_ai_exec_meta"] = None
        st.session_state["last_output"] = {
            "kind": "pipeline",
            "label": "清理後資料輸出",
        }

    st.session_state["chat_history"].append(
        {
            "role": "assistant",
            "content": final_reply,
            "thinking": thinking,
            "duration_s": duration_s,
        }
    )


# 畫出 AI 對話框（含 @欄位 自動完成和模型選擇）。
def render_blind_ai_panel(chat_col: Any, *, has_data: bool) -> None:
    """Mount the modern AI chat room with @mention autocomplete inside chat_col."""
    result = st.session_state.get("result") or {}
    metadata = result.get("metadata") or {}
    columns = [
        {"name": str(col.get("name", "")), "role": str(col.get("role", "categorical"))}
        for col in (metadata.get("columns") or [])
        if col.get("name")
    ]
    payload = {
        "messages": list(st.session_state.get("chat_history") or []),
        "columns": columns,
        "models": MODEL_LABELS,
        "selected_model": st.session_state.get("selected_model_label", MODEL_LABELS[0]),
        "has_data": has_data,
        "last_nonce": st.session_state.get("last_chat_nonce", 0),
    }

    with chat_col:
        with st.container(key="ai_chat_dock", border=False):
            comp_res = _CHAT_COMPONENT(
                key="blind_ai_chat_room_widget",
                data=payload,
                on_action_change=lambda: None,
            )

    action = getattr(comp_res, "action", None) if comp_res is not None else None
    if not isinstance(action, dict):
        return

    nonce = action.get("nonce")
    if nonce is None or nonce == st.session_state.get("last_chat_nonce"):
        return
    st.session_state["last_chat_nonce"] = nonce

    act_type = action.get("type")
    if act_type == "model":
        chosen = action.get("model_label")
        if chosen in MODEL_BY_LABEL:
            st.session_state["selected_model_label"] = chosen
        return

    if act_type == "clear":
        st.session_state["chat_history"] = []
        st.session_state["last_ai_exec_meta"] = None
        st.rerun()
        return

    if act_type == "close":
        st.session_state["ai_panel_open"] = False
        st.rerun()
        return

    if act_type == "send" and has_data:
        chosen = action.get("model_label")
        if chosen in MODEL_BY_LABEL:
            st.session_state["selected_model_label"] = chosen
        text = str(action.get("text") or "").strip()
        if text:
            handle_ai_prompt(text)
            st.rerun()
