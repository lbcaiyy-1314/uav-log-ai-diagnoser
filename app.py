# -*- coding: utf-8 -*-
"""UAV Log Doctor · 无人机/设备日志 AI 诊断助手 — Streamlit 单页前端。

数据声明：仅使用公开标准与合成模拟日志（SIM-DRONE X1 为虚构机型），
不包含任何公司代码、真实日志或客户数据。
"""

from __future__ import annotations

import html

import streamlit as st

from logdoctor.llm import LLMConfig
from logdoctor.pipeline import AnalysisOutcome, analyze_log, get_default_knowledge_base
from logdoctor.report import render_json, render_markdown

ROOT = __import__("pathlib").Path(__file__).resolve().parent
SAMPLES_DIR = ROOT / "samples"

SAMPLE_FILES = [
    ("01_gnss_loss.log", "01 · GNSS 定位丢失（合成）"),
    ("02_esc_timeout.log", "02 · ESC CAN 遥测超时（合成）"),
    ("03_uart_link_glitch.log", "03 · UART 链路误码 / NMEA 校验失败（合成）"),
    ("04_power_brownout.log", "04 · 供电欠压重启（合成）"),
    ("05_normal_flight.log", "05 · 正常飞行对照（合成）"),
]
LABEL_TO_FILE = {label: name for name, label in SAMPLE_FILES}
FILE_TO_LABEL = {name: label for name, label in SAMPLE_FILES}

PRESETS = {
    "DeepSeek": {"base_url": "https://api.deepseek.com/v1", "model": "deepseek-chat"},
    "OpenAI": {"base_url": "https://api.openai.com/v1", "model": "gpt-4o-mini"},
    "自定义（OpenAI 兼容）": {"base_url": "", "model": ""},
}

st.set_page_config(
    page_title="UAV Log Doctor · 无人机日志 AI 诊断助手",
    page_icon="🛩️",
    layout="wide",
    initial_sidebar_state="collapsed",
)

CSS = """
<style>
:root {
  --bg: #070d19;
  --panel: #0c1628;
  --panel-2: #10203a;
  --line: rgba(126, 164, 224, 0.16);
  --mint: #3ee6c4;
  --blue: #74a9ff;
  --amber: #ffc857;
  --red: #ff7388;
  --muted: #8ea3c2;
  --text: #e8eef9;
}
.stApp {
  background:
    radial-gradient(1100px 620px at 88% -10%, rgba(62, 230, 196, 0.12), transparent 62%),
    radial-gradient(900px 520px at -8% 12%, rgba(116, 169, 255, 0.13), transparent 60%),
    var(--bg);
  color: var(--text);
}
[data-testid="stHeader"] { background: transparent; }
[data-testid="stToolbar"], [data-testid="stStatusWidget"], [data-testid="stDecoration"] { display: none !important; }
[data-testid="stSidebar"] { display: none; }
.block-container { max-width: 1260px; padding-top: 1.4rem; padding-bottom: 2.2rem; }
h1, h2, h3, h4 { color: var(--text); letter-spacing: -0.01em; }
p, li, label, .stMarkdown { color: var(--text); }

.hero {
  border: 1px solid var(--line);
  border-radius: 22px;
  padding: 24px 28px 22px 28px;
  background: linear-gradient(135deg, rgba(15, 30, 54, 0.94), rgba(9, 20, 38, 0.92));
  box-shadow: 0 18px 48px rgba(0, 0, 0, 0.28);
  margin-bottom: 12px;
}
.eyebrow { color: var(--mint); font-size: 12px; font-weight: 700; letter-spacing: 0.16em; margin-bottom: 8px; }
.hero h1 { font-size: 38px; line-height: 1.2; margin: 0 0 8px 0; padding: 0; font-weight: 800; }
.hero h1 .grad { background: linear-gradient(90deg, #3ee6c4, #74a9ff); -webkit-background-clip: text; background-clip: text; color: transparent; }
.hero p.lead { color: #b6c5dc; font-size: 15px; line-height: 1.7; margin: 0 0 14px 0; max-width: 960px; }
.chips { display: flex; flex-wrap: wrap; gap: 8px; }
.chip { border: 1px solid rgba(62, 230, 196, 0.28); color: #a9f6e7; background: rgba(62, 230, 196, 0.08); border-radius: 999px; padding: 4px 12px; font-size: 12px; }
.chip.blue { border-color: rgba(116, 169, 255, 0.3); color: #b9d2ff; background: rgba(116, 169, 255, 0.08); }
.notice { border: 1px solid rgba(255, 200, 87, 0.22); background: rgba(255, 200, 87, 0.06); color: #ffe0a1; border-radius: 12px; padding: 9px 14px; font-size: 12.5px; margin: 0 0 18px 0; }

.panel-label { display: flex; align-items: baseline; gap: 10px; margin: 6px 0 8px 0; color: var(--text); font-weight: 700; font-size: 17px; }
.panel-label .sub { color: var(--muted); font-weight: 400; font-size: 12px; }
.panel-label .num { color: var(--mint); font-family: Consolas, monospace; }

.result-head { display: flex; align-items: center; gap: 14px; flex-wrap: wrap; margin: 22px 0 2px 0; }
.result-head h2 { margin: 0; padding: 0; font-size: 25px; }
.mode-pill { display: inline-flex; align-items: center; gap: 7px; border-radius: 999px; padding: 4px 12px; font-size: 12px; font-weight: 600; border: 1px solid; }
.pill-offline { color: #b6c9e5; border-color: rgba(142, 163, 194, 0.4); background: rgba(142, 163, 194, 0.1); }
.pill-llm { color: #9bf5e3; border-color: rgba(62, 230, 196, 0.45); background: rgba(62, 230, 196, 0.1); }
.pill-fallback { color: #ffdc94; border-color: rgba(255, 200, 87, 0.45); background: rgba(255, 200, 87, 0.1); }

.metric-grid { display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); gap: 10px; margin: 14px 0 16px 0; }
.metric-card { background: rgba(13, 26, 47, 0.85); border: 1px solid var(--line); border-radius: 14px; padding: 11px 14px; }
.metric-card .val { font-size: 24px; font-weight: 800; color: var(--text); font-family: Consolas, monospace; line-height: 1.2; }
.metric-card .lab { font-size: 11.5px; color: var(--muted); margin-top: 3px; letter-spacing: 0.03em; }
.metric-card .sub { font-size: 10.5px; color: #6f86a8; margin-top: 2px; }
.metric-card.warn .val { color: var(--amber); }
.metric-card.err .val { color: var(--red); }
.metric-card.mint .val { color: var(--mint); }

.summary-box { background: linear-gradient(120deg, rgba(62, 230, 196, 0.09), rgba(116, 169, 255, 0.07)); border: 1px solid rgba(62, 230, 196, 0.24); border-left: 4px solid var(--mint); border-radius: 14px; padding: 14px 18px; font-size: 15.5px; line-height: 1.7; margin: 4px 0 20px 0; }
.summary-box .tag { color: var(--mint); font-weight: 700; font-size: 12px; letter-spacing: 0.08em; display: block; margin-bottom: 3px; }

.section-head { display: flex; align-items: baseline; gap: 10px; margin: 20px 0 10px 0; }
.section-head .t { font-size: 19px; font-weight: 750; color: var(--text); }
.section-head .hint { font-size: 12px; color: var(--muted); }

.cause-card { display: flex; gap: 14px; background: rgba(13, 26, 47, 0.82); border: 1px solid var(--line); border-radius: 14px; padding: 13px 16px; margin-bottom: 9px; }
.cause-card.top { border-color: rgba(62, 230, 196, 0.3); background: linear-gradient(120deg, rgba(16, 42, 51, 0.85), rgba(13, 26, 47, 0.85)); }
.cause-rank { font-family: Consolas, monospace; font-weight: 800; font-size: 15px; color: var(--muted); min-width: 28px; padding-top: 2px; }
.cause-card.top .cause-rank { color: var(--mint); }
.cause-main { flex: 1; min-width: 0; }
.cause-topline { display: flex; justify-content: space-between; gap: 14px; align-items: baseline; }
.cause-title { font-size: 15px; font-weight: 700; line-height: 1.5; }
.cause-conf { font-family: Consolas, monospace; color: var(--mint); font-size: 15px; font-weight: 800; white-space: nowrap; }
.cause-bar { height: 4px; background: rgba(142, 163, 194, 0.16); border-radius: 2px; overflow: hidden; margin: 8px 0 6px 0; }
.cause-bar span { display: block; height: 100%; background: linear-gradient(90deg, #3ee6c4, #74a9ff); border-radius: 2px; }
.cause-why { color: #a9bbd5; font-size: 12.8px; line-height: 1.65; }

.evidence-card { display: flex; gap: 12px; background: rgba(9, 19, 36, 0.86); border: 1px solid var(--line); border-radius: 13px; padding: 11px 14px; margin-bottom: 8px; }
.line-badge { font-family: Consolas, monospace; font-weight: 800; color: #06131c; background: var(--mint); border-radius: 8px; padding: 3px 8px; height: fit-content; white-space: nowrap; font-size: 12.5px; min-width: 44px; text-align: center; }
.evidence-body { min-width: 0; flex: 1; }
pre.quote { margin: 0 0 5px 0; padding: 0; background: transparent; color: #d9e7fb; font-family: Consolas, "Cascadia Mono", monospace; font-size: 12.3px; line-height: 1.55; white-space: pre-wrap; word-break: break-all; }
.evidence-explain { color: #a8bdd9; font-size: 12.8px; line-height: 1.6; }

.steps { margin: 4px 0 0 0; padding-left: 22px; }
.steps li { color: #d2deee; font-size: 13.4px; line-height: 1.75; margin-bottom: 5px; padding-left: 2px; }
.steps li::marker { color: var(--mint); font-weight: 700; }
.step-col .section-head { margin-top: 0; }

.cite-card { background: rgba(13, 26, 47, 0.82); border: 1px solid var(--line); border-radius: 12px; padding: 10px 12px; margin-bottom: 8px; }
.cite-top { display: flex; align-items: center; gap: 8px; margin-bottom: 4px; }
.cite-id { font-family: Consolas, monospace; font-size: 11.5px; font-weight: 700; color: #08131f; background: var(--blue); border-radius: 6px; padding: 2px 6px; }
.cite-title { font-size: 13px; font-weight: 650; color: #dbe7f7; }
.cite-sec { font-size: 12px; color: var(--muted); margin-bottom: 4px; }
.cite-src a { color: var(--blue); text-decoration: none; font-size: 11.5px; }
.cite-meta { font-size: 10.5px; color: #6f86a8; margin-top: 3px; font-family: Consolas, monospace; }
.no-cite { color: var(--muted); font-size: 12.5px; border: 1px dashed var(--line); border-radius: 12px; padding: 12px; }

.limit-box { color: #8ea3c2; font-size: 12px; line-height: 1.7; border-top: 1px solid var(--line); margin-top: 16px; padding-top: 10px; }
.limit-box b { color: #b6c8e1; }
.footer { color: #6f86a8; font-size: 11.5px; text-align: center; border-top: 1px solid var(--line); padding-top: 14px; margin-top: 26px; line-height: 1.8; }
.footer a { color: #8fb8ff; text-decoration: none; }
.warn-banner { background: rgba(255, 200, 87, 0.08); border: 1px solid rgba(255, 200, 87, 0.3); color: #ffdc97; border-radius: 12px; padding: 10px 14px; font-size: 12.8px; margin: 8px 0 12px 0; }
.ok-box { background: rgba(62, 230, 196, 0.07); border: 1px solid rgba(62, 230, 196, 0.22); border-radius: 12px; padding: 12px 16px; color: #a9f6e7; font-size: 13.5px; }

div[data-baseweb="select"] > div, .stTextInput input, .stTextArea textarea {
  background-color: rgba(12, 24, 43, 0.88) !important;
  border-color: var(--line) !important;
  color: var(--text) !important;
}
.stButton button, .stDownloadButton button { border-radius: 10px; font-weight: 650; }
.stButton button[kind="primary"] { background: linear-gradient(90deg, #2bd6b6, #5b9bf5); color: #04111e; border: none; }
.stButton button[kind="primary"]:hover { filter: brightness(1.08); }
.stExpander { border-color: var(--line) !important; background: rgba(10, 20, 37, 0.5) !important; border-radius: 12px !important; }
.stFileUploader section { background: rgba(12, 24, 43, 0.55); border-color: var(--line); }
@media (max-width: 900px) { .metric-grid { grid-template-columns: repeat(3, 1fr); } .hero h1 { font-size: 29px; } }
</style>
"""
st.markdown(CSS, unsafe_allow_html=True)


def _read_sample(filename: str) -> str:
    path = SAMPLES_DIR / filename
    return path.read_text(encoding="utf-8") if path.exists() else ""


def _pick_initial_sample() -> str:
    raw = st.query_params.get("sample")
    if isinstance(raw, (list, tuple)):
        raw = raw[0] if raw else ""
    if raw:
        if raw in FILE_TO_LABEL:
            return raw
        if raw in LABEL_TO_FILE:
            return LABEL_TO_FILE[raw]
        for name, _label in SAMPLE_FILES:
            if raw == name.rsplit(".", 1)[0]:
                return name
    return SAMPLE_FILES[0][0]


def _init_state(initial_file: str) -> None:
    if "sample_pick" not in st.session_state:
        st.session_state.sample_pick = FILE_TO_LABEL[initial_file]
    if "log_text" not in st.session_state:
        st.session_state.log_text = _read_sample(initial_file)
    if "llm_provider" not in st.session_state:
        st.session_state.llm_provider = "DeepSeek"
        st.session_state["llm_base_url"] = PRESETS["DeepSeek"]["base_url"]
        st.session_state["llm_model"] = PRESETS["DeepSeek"]["model"]
    if "outcome" not in st.session_state:
        st.session_state.outcome = analyze_log(st.session_state.log_text)


def _on_sample_change() -> None:
    name = LABEL_TO_FILE.get(st.session_state.get("sample_pick", ""))
    if name:
        st.session_state.log_text = _read_sample(name)


def _on_provider_change() -> None:
    preset = PRESETS.get(st.session_state.get("llm_provider", ""))
    if preset is not None:
        st.session_state["llm_base_url"] = preset["base_url"]
        st.session_state["llm_model"] = preset["model"]


def _esc(text: object) -> str:
    return html.escape(str(text), quote=True)


def _hero_html() -> str:
    return (
        '<div class="hero">'
        '<div class="eyebrow">UAV LOG DOCTOR · LIVE DEMO · 2026</div>'
        '<h1>无人机 / 设备日志 <span class="grad">AI 诊断助手</span></h1>'
        '<p class="lead">把 UART / CAN 日志解析成结构化证据，用 RAG 检索公开规范与排障手册，'
        '再由 LLM 给出<strong>可能根因、证据行号与下一步排查步骤</strong>。'
        '没有 API Key 也能用离线规则引擎完成演示。</p>'
        '<div class="chips">'
        '<span class="chip">UART 文本解析</span>'
        '<span class="chip">candump / CAN 帧解码</span>'
        '<span class="chip">BM25 RAG + 引用</span>'
        '<span class="chip blue">证据行号回查</span>'
        '<span class="chip blue">LLM BYOK</span>'
        '<span class="chip blue">离线规则回退</span>'
        '</div>'
        '</div>'
        '<div class="notice">数据声明：本演示只使用公开标准与 100% 合成的模拟日志（SIM-DRONE X1 为虚构机型），'
        '不包含任何公司代码、真实日志或客户数据 · 请勿在公开演示中粘贴真实设备日志。</div>'
    )


st.markdown(_hero_html(), unsafe_allow_html=True)

_initial_file = _pick_initial_sample()
_init_state(_initial_file)

left, right = st.columns([1.16, 1.0], gap="large")

with left:
    st.markdown(
        '<div class="panel-label"><span class="num">01</span> 输入日志 <span class="sub">内置 5 个合成场景，也可直接粘贴 / 上传</span></div>',
        unsafe_allow_html=True,
    )
    st.selectbox(
        "载入合成示例",
        list(LABEL_TO_FILE.keys()),
        key="sample_pick",
        on_change=_on_sample_change,
        label_visibility="collapsed",
    )
    st.text_area(
        "日志内容（UART 文本 + candump CAN 帧混合）",
        key="log_text",
        height=330,
        label_visibility="collapsed",
    )
    uploaded = st.file_uploader(
        "也可以上传 .log / .txt / .can 文件（上传内容会优先于上方文本框）",
        type=["log", "txt", "can", "out"],
        accept_multiple_files=False,
    )
    run_clicked = st.button("🚀  开始诊断", type="primary", width="stretch")

with right:
    st.markdown(
        '<div class="panel-label"><span class="num">02</span> 诊断设置 <span class="sub">BYOK：用访问者自己的 Key</span></div>',
        unsafe_allow_html=True,
    )
    st.selectbox("模型服务（OpenAI 兼容）", list(PRESETS.keys()), key="llm_provider", on_change=_on_provider_change)
    st.text_input("Base URL", key="llm_base_url")
    st.text_input("模型名称", key="llm_model")
    st.text_input(
        "API Key（留空 = 离线规则模式）",
        key="llm_api_key",
        type="password",
        placeholder="sk-... 仅保存在当前会话内存",
    )
    has_key = bool((st.session_state.get("llm_api_key") or "").strip())
    mode_pill = (
        '<span class="mode-pill pill-llm">● 已填 Key：点击诊断将调用 LLM</span>'
        if has_key
        else '<span class="mode-pill pill-offline">● 未填 Key：离线规则引擎演示模式</span>'
    )
    st.markdown(
        mode_pill
        + '<div style="color:#8ea3c2;font-size:12px;line-height:1.7;margin-top:9px;">'
        "· Key 只用于本次浏览器会话中的模型请求，不写入磁盘、不提交 Git、不写日志。<br>"
        "· 支持 DeepSeek / OpenAI / 任意 OpenAI 兼容接口（自定义 Base URL + 模型名）。<br>"
        "· 在线调用失败会自动回退到离线规则引擎，并标明回退原因。</div>",
        unsafe_allow_html=True,
    )

uploaded_text = None
if uploaded is not None:
    try:
        uploaded_text = uploaded.getvalue().decode("utf-8", errors="replace")
        st.caption(f"已读取上传文件 {uploaded.name}（{len(uploaded_text)} 字符），本次将优先诊断该文件内容。")
    except Exception as exc:  # 不应该发生，但不要让页面崩溃
        st.warning(f"读取上传文件失败：{exc}")

if run_clicked:
    active_text = uploaded_text if uploaded_text is not None else st.session_state.get("log_text", "")
    if not active_text.strip():
        st.warning("请先粘贴日志、选择合成示例或上传日志文件。")
    else:
        api_key = (st.session_state.get("llm_api_key") or "").strip()
        base_url = (st.session_state.get("llm_base_url") or "").strip()
        model = (st.session_state.get("llm_model") or "").strip()
        llm_config: LLMConfig | None = None
        if api_key:
            if not base_url or not model:
                st.error("使用 LLM 模式需要填写 Base URL 与模型名称；留空 API Key 则使用离线规则模式。")
            else:
                llm_config = LLMConfig(api_key=api_key, base_url=base_url, model=model)
        if llm_config is not None or not api_key:
            spinner_text = "正在调用 LLM、校验证据行号并生成报告…" if llm_config else "正在解析日志、检索知识库并运行离线规则…"
            with st.spinner(spinner_text):
                st.session_state.outcome = analyze_log(
                    active_text,
                    kb=get_default_knowledge_base(),
                    llm_config=llm_config,
                )

outcome: AnalysisOutcome = st.session_state.outcome


def _render_metrics(outcome: AnalysisOutcome) -> str:
    s = outcome.parsed.stats()
    cards = [
        ("原始行数", s["total_lines"], "含注释与空行", ""),
        ("解析事件", s["events"], f"UART {s['uart_events']} · CAN {s['can_frames']}", "mint"),
        ("ERROR", s["errors"], "严重级别事件", "err" if s["errors"] else ""),
        ("WARN", s["warnings"], "警告级别事件", "warn" if s["warnings"] else ""),
        ("故障码", s["error_codes"], "唯一 E/W/I 代码", ""),
        ("解析问题", s["issues"], "未丢弃，单独标记", "warn" if s["issues"] else ""),
    ]
    inner = "".join(
        f'<div class="metric-card {cls}"><div class="val">{val}</div><div class="lab">{lab}</div><div class="sub">{sub}</div></div>'
        for lab, val, sub, cls in cards
    )
    return f'<div class="metric-grid">{inner}</div>'


def _render_causes(result: dict) -> str:
    causes = result.get("possible_causes") or []
    if not causes:
        return '<div class="ok-box">未命中明确故障规则；当前日志未发现错误码、异常信号或无法解析的行。</div>'
    html_parts: list[str] = []
    for i, c in enumerate(causes, start=1):
        try:
            conf = max(0.0, min(1.0, float(c.get("confidence", 0.0))))
        except (TypeError, ValueError):
            conf = 0.0
        pct = int(round(conf * 100))
        cls = "cause-card top" if i == 1 else "cause-card"
        html_parts.append(
            f'<div class="{cls}"><div class="cause-rank">#{i}</div><div class="cause-main">'
            f'<div class="cause-topline"><div class="cause-title">{_esc(c.get("title", ""))}</div>'
            f'<div class="cause-conf">{pct}%</div></div>'
            f'<div class="cause-bar"><span style="width:{pct}%"></span></div>'
            f'<div class="cause-why">{_esc(c.get("rationale", ""))}</div></div></div>'
        )
    return "".join(html_parts)


def _render_evidence(result: dict) -> str:
    items = result.get("evidence") or []
    if not items:
        return '<div class="no-cite">没有可展示的证据行（离线规则未命中或 LLM 未返回可通过校验的证据）。</div>'
    parts: list[str] = []
    for ev in items:
        parts.append(
            f'<div class="evidence-card"><div class="line-badge">L{_esc(ev.get("line", ""))}</div>'
            f'<div class="evidence-body"><pre class="quote">{_esc(ev.get("quote", ""))}</pre>'
            f'<div class="evidence-explain">{_esc(ev.get("explanation", ""))}</div></div></div>'
        )
    return "".join(parts)


def _render_steps(result: dict) -> str:
    steps = result.get("next_steps") or []
    if not steps:
        return '<div class="no-cite">暂无排查步骤。</div>'
    return '<ol class="steps">' + "".join(f"<li>{_esc(s)}</li>" for s in steps) + "</ol>"


def _render_citations(outcome: AnalysisOutcome) -> str:
    by_id = {h.chunk.chunk_id: h for h in outcome.hits}
    citations = list(outcome.result.get("citations") or [])
    if not citations:
        return '<div class="no-cite">本次未引用知识库片段。</div>'
    parts: list[str] = []
    for cid in citations:
        hit = by_id.get(cid)
        if hit is None:
            continue
        ch = hit.chunk
        if str(ch.source).startswith("http"):
            src = f'<a href="{_esc(ch.source)}" target="_blank" rel="noopener">{_esc(ch.source_label)} ↗</a>'
        else:
            src = f'<span style="color:#8ea3c2">{_esc(ch.source_label)}</span>'
        parts.append(
            f'<div class="cite-card"><div class="cite-top"><span class="cite-id">[{_esc(cid)}]</span>'
            f'<span class="cite-title">{_esc(ch.title)}</span></div>'
            f'<div class="cite-sec">§ {_esc(ch.section)}</div>'
            f'<div class="cite-src">{src}</div>'
            f'<div class="cite-meta">BM25 score {hit.score:.1f} · {_esc(ch.doc)}</div></div>'
        )
    return "".join(parts) or '<div class="no-cite">本次未引用知识库片段。</div>'


def _render_outcome(outcome: AnalysisOutcome) -> None:
    mode_cls = {"llm": "pill-llm", "llm_fallback": "pill-fallback", "offline": "pill-offline"}.get(outcome.mode, "pill-offline")
    st.markdown(
        f'<div class="result-head"><h2>诊断结果</h2>'
        f'<span class="mode-pill {mode_cls}">● {_esc(outcome.mode_label)}</span></div>',
        unsafe_allow_html=True,
    )
    if outcome.error:
        st.markdown(
            f'<div class="warn-banner">LLM 调用失败，已自动回退到离线规则引擎：{_esc(outcome.error)}</div>',
            unsafe_allow_html=True,
        )
    if outcome.warnings:
        with st.expander(f"证据校验提示（{len(outcome.warnings)} 条）"):
            for w in outcome.warnings:
                st.markdown(f"- {w}")

    st.markdown(_render_metrics(outcome), unsafe_allow_html=True)
    st.markdown(
        '<div class="summary-box"><span class="tag">DIAGNOSIS SUMMARY</span>' + _esc(outcome.result.get("summary", "")) + "</div>",
        unsafe_allow_html=True,
    )

    st.markdown(
        '<div class="section-head"><span class="t">可能根因</span><span class="hint">按置信度排序；离线规则为启发式分数，LLM 模式为模型判断</span></div>',
        unsafe_allow_html=True,
    )
    st.markdown(_render_causes(outcome.result), unsafe_allow_html=True)

    st.markdown(
        '<div class="section-head"><span class="t">证据链</span><span class="hint">左侧 L 编号 = 原始日志行号，可逐行回查</span></div>',
        unsafe_allow_html=True,
    )
    st.markdown(_render_evidence(outcome.result), unsafe_allow_html=True)

    step_col, cite_col = st.columns([1.05, 1.0], gap="large")
    with step_col:
        st.markdown(
            '<div class="section-head"><span class="t">下一步排查</span><span class="hint">可执行、按优先级</span></div>',
            unsafe_allow_html=True,
        )
        st.markdown(_render_steps(outcome.result), unsafe_allow_html=True)
    with cite_col:
        st.markdown(
            '<div class="section-head"><span class="t">RAG 引用来源</span><span class="hint">BM25 Top-K 知识片段</span></div>',
            unsafe_allow_html=True,
        )
        st.markdown(_render_citations(outcome), unsafe_allow_html=True)

    limitations = outcome.result.get("limitations") or []
    if limitations:
        st.markdown(
            '<div class="limit-box"><b>局限与声明</b><br>' + "<br>".join(f"· {_esc(x)}" for x in limitations) + "</div>",
            unsafe_allow_html=True,
        )

    md_report = render_markdown(outcome)
    json_report = render_json(outcome)
    dl1, dl2 = st.columns(2)
    with dl1:
        st.download_button(
            "⬇ 下载 Markdown 诊断报告",
            data=md_report,
            file_name="uav_log_diagnosis_report.md",
            mime="text/markdown",
            width="stretch",
        )
    with dl2:
        st.download_button(
            "⬇ 下载 JSON 结果",
            data=json_report,
            file_name="uav_log_diagnosis_result.json",
            mime="application/json",
            width="stretch",
        )

    with st.expander(f"解析明细：事件时间线（{len(outcome.parsed.events)} 条）"):
        rows = []
        for e in outcome.parsed.events:
            rows.append(
                {
                    "行号": e.line_no,
                    "时间": e.ts_text,
                    "通道": e.source,
                    "级别": e.level if e.source == "UART" else "—",
                    "模块": e.module,
                    "故障码": e.code or "",
                    "消息 / 解码": e.message,
                }
            )
        st.dataframe(rows, width="stretch", hide_index=True)
        if outcome.parsed.issues:
            st.markdown("**未解析 / 校验失败的行（保留行号，不静默丢弃）**")
            issue_rows = [
                {"行号": i.line_no, "类型": i.kind, "原因": i.reason, "原文": i.raw}
                for i in outcome.parsed.issues
            ]
            st.dataframe(issue_rows, width="stretch", hide_index=True)
        else:
            st.caption("所有非注释行均已解析，未发现无法解析的行。")

    with st.expander(f"知识库命中片段（Top {len(outcome.hits)}，共 {len(get_default_knowledge_base().chunks)} 个知识块）"):
        if not outcome.hits:
            st.caption("本次未检索到知识库片段（正常对照日志没有异常关键词）。")
        for h in outcome.hits:
            st.markdown(
                f"**[{h.chunk.chunk_id}] 《{h.chunk.title}》§ {h.chunk.section}**  ·  BM25 `{h.score}`  \n"
                f"`{h.chunk.doc}` — {h.chunk.source}"
            )
            snippet = h.chunk.text[:420] + ("…" if len(h.chunk.text) > 420 else "")
            st.caption(snippet.replace("\n", " "))
            st.divider()


_render_outcome(outcome)

st.markdown(
    '<div class="footer">UAV Log Doctor · 无人机/设备日志 AI 诊断助手 · 基于公开标准与模拟数据的开源 Demo<br>'
    '技术栈：Python · Streamlit · BM25 RAG · OpenAI-compatible BYOK · 证据行号校验 &nbsp;|&nbsp; '
    '<a href="https://github.com/lbcaiyy-1314/uav-log-ai-diagnoser" target="_blank" rel="noopener">GitHub 仓库 ↗</a></div>',
    unsafe_allow_html=True,
)
