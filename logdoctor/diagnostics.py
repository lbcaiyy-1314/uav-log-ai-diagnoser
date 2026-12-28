"""离线规则诊断引擎：证据链 + 可能根因 + 下一步排查。

这是无 API Key / LLM 调用失败时的确定性回退；输出结构与 LLM 诊断保持一致。
置信度为启发式分数，不是真实故障概率。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from .models import LogEvent, ParsedLog, ParseIssue
from .rag import RetrievalHit

THRESHOLD = 4.0

CODE_MEANINGS: dict[str, str] = {
    "E-GNSS-NOFIX": "飞控记录 GNSS 无有效定位（fix=0、satellites=0）",
    "W-GNSS-HDOP": "GNSS 的水平精度因子 HDOP 偏高，定位精度下降",
    "W-EKF-YAW-VAR": "EKF 偏航估计方差升高，航向估计不确定",
    "E-EKF-FUSE-DEGRADED": "EKF 融合降级/不可用",
    "E-UART-FRAMING": "UART 检测到帧错误/奇偶错误计数上升，提示串口链路误码",
    "W-UART-OVERRUN": "UART 接收溢出（rx_overrun 上升），数据未及时被读走或链路异常",
    "W-GNSS-NMEA-CRC": "GNSS 的 NMEA 语句校验失败计数升高，数据在传输或生成中被破坏",
    "E-ESC-TIMEOUT": "飞控未在超时时间内收到指定 ESC 的遥测",
    "W-CAN-BUS-WARN": "CAN 控制器错误计数（tx_err/rx_err）升高",
    "W-MOTOR-OUTPUT-LIMIT": "电机输出被置零/限幅",
    "W-FS-GNSS-LOSS": "GNSS 丢失触发 failsafe 保护动作（这是响应，不一定是根因）",
    "W-FS-ESC-LOSS": "ESC 遥测丢失触发 failsafe 保护动作（这是响应，不一定是根因）",
    "W-PWR-LOW": "供电电压低于告警阈值",
    "E-PWR-BROWNOUT": "供电电压跌破欠压阈值（brownout）",
    "E-SYS-WATCHDOG": "系统看门狗/复位记录",
}


def explain_event(event: LogEvent) -> str:
    """给出一条证据的中文解释。"""

    if event.source == "CAN":
        if event.can_id == 0x201 and event.signals:
            s = event.signals
            if s.get("fix") == "NO_FIX" or s.get("satellites") == 0:
                return (
                    f"CAN 0x201 GNSS_STATUS 解码为 fix={s.get('fix')}、"
                    f"satellites={s.get('satellites')}、hdop={s.get('hdop')}："
                    "飞控侧也看到无有效定位，与 UART 异常相互印证"
                )
            return f"CAN 0x201 GNSS_STATUS：{event.message}"
        if event.can_id == 0x302 and event.signals:
            s = event.signals
            flags = "|".join(s.get("flags_set") or []) or "none"
            return (
                f"CAN 0x302 POWER_BUS 实测 {s.get('voltage_v')} V、{s.get('current_a')} A，"
                f"flags={flags}：供电状态证据"
            )
        if event.can_id == 0x301 and event.signals:
            s = event.signals
            return (
                f"CAN 0x301 ESC_TELEMETRY：esc_id={s.get('esc_id')} 的遥测仍在更新"
                f"（rpm={s.get('rpm')}，current={s.get('current_a')} A）"
            )
        if event.can_id == 0x101 and event.signals:
            s = event.signals
            return (
                f"CAN 0x101 FC_HEARTBEAT：mode={s.get('mode')}、armed={int(bool(s.get('armed')))}、"
                f"uptime={s.get('uptime_s')} s"
            )
        return f"CAN 帧 {event.module}：{event.message}"

    if event.code and event.code in CODE_MEANINGS:
        return CODE_MEANINGS[event.code]
    if "reset_reason=brownout" in event.message.lower():
        return "飞控启动日志显示上次复位原因为 BROWNOUT（欠压复位）"
    return f"{event.module}：{event.message}"


def explain_issue(issue: ParseIssue) -> str:
    if issue.kind == "nmea_checksum":
        return f"{issue.reason}；提示 NMEA 语句在传输或生成过程中被破坏，重点排查 UART 链路与噪声"
    if issue.kind == "malformed_can":
        return f"{issue.reason}；该 CAN 行不计入解码结果，建议检查抓包工具输出"
    return f"无法解析的乱码/不完整行：{issue.reason}；提示串口链路质量或波特率配置可能有问题"


@dataclass
class RuleDef:
    rule_id: str
    title: str
    summary: str
    code_weights: dict[str, float]
    evidence_codes: tuple[str, ...]
    causes: tuple[tuple[str, str], ...]  # (标题, 依据)；第一条为主因
    next_steps: tuple[str, ...]
    keyword_weights: dict[str, float] = field(default_factory=dict)


RULES: tuple[RuleDef, ...] = (
    RuleDef(
        rule_id="gnss_loss",
        title="GNSS 定位丢失 / 卫星信号链路异常",
        summary=(
            "日志显示 GNSS 重复报告无有效定位（fix=0、satellites=0），随后飞控触发 GNSS 丢失 failsafe；"
            "最可能是 GNSS 天线/卫星信号受阻或受干扰，供电是否正常可结合 CAN 0x302 进一步排除。"
        ),
        code_weights={
            "E-GNSS-NOFIX": 3.0,
            "W-FS-GNSS-LOSS": 3.0,
            "E-EKF-FUSE-DEGRADED": 1.5,
            "W-EKF-YAW-VAR": 0.8,
            "W-GNSS-HDOP": 0.6,
        },
        evidence_codes=(
            "E-GNSS-NOFIX",
            "W-FS-GNSS-LOSS",
            "E-EKF-FUSE-DEGRADED",
            "W-EKF-YAW-VAR",
            "W-GNSS-HDOP",
        ),
        causes=(
            (
                "GNSS 天线/卫星信号受阻或受干扰（遮挡、多路径、射频干扰、天线接触不良）",
                "GNSS 多次报告 NO_FIX 且卫星数为 0，CAN 0x201 状态一致；failsafe 是随后触发的保护动作。",
            ),
            (
                "GNSS 模块供电异常或模块/连接器接触不良",
                "也可能是模块没有正常工作，需要测模块供电与 UART 连接、更换天线或模块做 A/B 验证。",
            ),
            (
                "飞控 GNSS 配置/协议不匹配或模块初始化异常",
                "核对波特率与协议；若原始 NMEA 正常但飞控仍无定位，再检查飞控侧配置。",
            ),
            (
                "卫星几何/遮挡环境或冷启动搜星未完成",
                "若只是短暂出现且随后恢复，可结合 HDOP 与搜星时间进一步判断。",
            ),
        ),
        next_steps=(
            "先确保现场安全：按 failsafe/降落逻辑处置，本文仅做日志分析，不替代飞行操作。",
            "检查 GNSS 天线安装位置、朝向与连接器；排查遮挡、多路径和电机/图传干扰，必要时更换天线做 A/B 对比。",
            "查看 GNSS 原始 NMEA 输出（$GNGGA 的 quality、卫星数、HDOP）并与 CAN 0x201 状态对比。",
            "测量 GNSS 模块供电电压与纹波，检查 UART 连接、波特率和协议配置。",
            "复核飞控 failsafe 设置（GNSS 丢失后的动作与超时），确认日志中的下降/降落是正常保护响应。",
            "修复后记录修复前后的 fix_type / satellites / HDOP 对比。",
        ),
    ),
    RuleDef(
        rule_id="esc_timeout",
        title="ESC CAN 遥测超时 / 单节点或线束异常",
        summary=(
            "飞控多次报 ESC 遥测超时并触发 failsafe，但其它 ESC 的 0x301 遥测帧仍在更新；"
            "更像某个 ESC 节点的 CAN 分支线束/接插件接触不良或该节点供电异常，而不是整条总线瘫痪。"
        ),
        code_weights={
            "E-ESC-TIMEOUT": 3.5,
            "W-FS-ESC-LOSS": 3.0,
            "W-MOTOR-OUTPUT-LIMIT": 1.5,
            "W-CAN-BUS-WARN": 1.5,
        },
        evidence_codes=(
            "E-ESC-TIMEOUT",
            "W-CAN-BUS-WARN",
            "W-MOTOR-OUTPUT-LIMIT",
            "W-FS-ESC-LOSS",
        ),
        causes=(
            (
                "单个 ESC 的 CAN 分支线束/接插件接触不良（节点局部掉线）",
                "仅某个 esc_id 的遥测超时而其它 ESC 仍上报，提示局部线束或接插件问题，而不是整条总线失效。",
            ),
            (
                "该 ESC 供电异常（BEC/电源线压降、过流保护）导致停止上报",
                "测该 ESC 的供电与负载下电压，检查是否触发过流/过温保护。",
            ),
            (
                "ESC 本体故障、过温/过流或堵转保护",
                "观察 ESC 温度、故障灯/提示音，并与其它通道对调做 A/B 验证。",
            ),
            (
                "飞控 CAN 接口问题或共地/终端电阻异常",
                "W-CAN-BUS-WARN 提示错误计数升高；检查 60Ω 终端与 CAN_H/CAN_L 波形。",
            ),
        ),
        next_steps=(
            "先断电、拆桨，在地面排查，禁止带故障起飞。",
            "检查遥测超时对应的 ESC（示例 esc_id=2）的 CAN 分支线束、接插件与共地，重新插拔并确认针脚。",
            "断电测 CAN_H–CAN_L 间电阻（正常约 60Ω，两端各 120Ω），检查有无短路/开路/虚焊。",
            "检查该 ESC 的 BEC 供电、电源线和负载下电压，确认是否触发过流/过温保护。",
            "与其它 ESC 对调或换通道做 A/B 验证，区分 ESC 本体、线束与飞控接口问题。",
            "查看 CAN 错误计数（W-CAN-BUS-WARN）与示波器波形，必要时核对各节点波特率。",
        ),
    ),
    RuleDef(
        rule_id="uart_link",
        title="UART 串口链路异常（帧错误 / 溢出 / NMEA 校验失败）",
        summary=(
            "日志同时出现 UART 帧错误、接收溢出、NMEA 校验失败和乱码行；"
            "最可能是串口链路质量/波特率配置或接线问题，后续 GNSS NO_FIX 更可能是下游结果，应先修 UART 链路。"
        ),
        code_weights={
            "E-UART-FRAMING": 4.0,
            "W-UART-OVERRUN": 3.0,
            "W-GNSS-NMEA-CRC": 3.0,
        },
        evidence_codes=(
            "E-UART-FRAMING",
            "W-UART-OVERRUN",
            "W-GNSS-NMEA-CRC",
        ),
        causes=(
            (
                "UART 波特率/数据格式不匹配或 TX/RX 接线、共地不良",
                "帧错误、溢出与 NMEA 校验失败同时出现，且存在无法解析的乱码行，是串口物理链路/配置问题的典型组合。",
            ),
            (
                "线缆过长/未屏蔽或受电机、图传干扰",
                "若误码随振动、加油门或特定时刻出现，更像干扰或接触不良。",
            ),
            (
                "供电噪声或地线压降导致串口误码",
                "检查模块供电纹波与共地质量；地弹会让逻辑电平越过判决阈值。",
            ),
            (
                "GNSS 模块输出本身异常或模块故障",
                "在修复 UART 链路后仍持续大量 NMEA 校验失败时，再考虑更换模块。",
            ),
        ),
        next_steps=(
            "核对两端串口参数（例如 115200 8N1）、电平（3.3V/5V TTL）和协议配置是否一致。",
            "确认 TX/RX 交叉正确且共地良好；重新插拔或更换杜邦线、接插件。",
            "观察 framing_errors、rx_overrun 与 NMEA 校验失败是否随时间、振动或加油门出现，缩小干扰源。",
            "用示波器/逻辑分析仪看 TX 波形与波特率误差，检查线长、屏蔽与走线（远离电机线和图传天线）。",
            "临时降低波特率或换短屏蔽线做 A/B 对照。",
            "若 UART 链路恢复后仍报 E-GNSS-NOFIX，再按 GNSS 天线/供电/模块继续排查。",
        ),
    ),
    RuleDef(
        rule_id="power_brownout",
        title="供电瞬态跌落（Brownout）导致飞控重启",
        summary=(
            "日志显示供电电压跌破欠压阈值、飞控看门狗复位，且重启日志记录 reset_reason=BROWNOUT；"
            "最可能是电池/BEC 在大电流瞬态下电压跌落导致欠压重启。"
        ),
        code_weights={
            "E-PWR-BROWNOUT": 4.0,
            "W-PWR-LOW": 3.0,
            "E-SYS-WATCHDOG": 2.0,
        },
        evidence_codes=(
            "E-PWR-BROWNOUT",
            "W-PWR-LOW",
            "E-SYS-WATCHDOG",
        ),
        keyword_weights={"reset_reason=brownout": 3.0},
        causes=(
            (
                "电池电量低/老化内阻大，大电流负载下瞬态压降",
                "供电电压随时间下降，低电压告警与 brownout 连续出现，并伴随复位原因 BROWNOUT。",
            ),
            (
                "BEC/电源模块功率余量不足或过热保护",
                "若电机大电流时电压跌得更多，应核对 BEC 额定输出与负载余量。",
            ),
            (
                "电源线/接插件压降大、接触电阻大或焊点虚焊",
                "检查电池到电源、电源到飞控/ESC 的线径、XT60 与焊点。",
            ),
            (
                "飞控或外设负载异常导致过流",
                "对比电流与电压曲线，排查短路、卡转或外设异常。",
            ),
        ),
        next_steps=(
            "先停飞检查：电池单节电压、内阻、插头是否有接触不良。",
            "查看大电流时刻的电压跌落（CAN 0x302 的 voltage_mv），对照电池与 BEC 规格确认余量。",
            "检查电池→电源模块→飞控/ESC 的线径、焊点、XT60 接插件压降。",
            "检查 BEC 是否过热/过载，必要时更换更高余量的 BEC 或增加储能电容。",
            "复现时用示波器抓取电压瞬态，核对飞控欠压阈值与复位原因；修复后做地面长时测试。",
            "检查 0x101 心跳的 uptime_s 是否复位，与 boot 日志的 reset_reason 相互印证。",
        ),
    ),
)


@dataclass
class _Extra:
    score: float = 0.0
    events: list[tuple[LogEvent, str]] = field(default_factory=list)
    issues: list[tuple[ParseIssue, str]] = field(default_factory=list)


def _extra_gnss(parsed: ParsedLog) -> _Extra:
    extra = _Extra()
    gnss_can = [e for e in parsed.can_events if e.can_id == 0x201 and e.signals]
    zero_fix = [e for e in gnss_can if e.signals.get("fix_type") == 0 or e.signals.get("satellites") == 0]
    if zero_fix:
        extra.score += 2.0
        e = zero_fix[0]
        extra.events.append(
            (
                e,
                f"CAN 0x201 GNSS_STATUS 解码为 fix={e.signals.get('fix')}、"
                f"satellites={e.signals.get('satellites')}、hdop={e.signals.get('hdop')}：与 UART 的无定位告警一致",
            )
        )
    uart_err_codes = {e.code for e in parsed.uart_events if e.code}
    if "E-UART-FRAMING" in uart_err_codes or "W-GNSS-NMEA-CRC" in uart_err_codes:
        extra.score -= 5.0
    return extra


_ESC_ID_RE = re.compile(r"esc_id=(\d+)")


def _extra_esc(parsed: ParsedLog) -> _Extra:
    extra = _Extra()
    timeouts = [e for e in parsed.uart_events if e.code == "E-ESC-TIMEOUT"]
    if not timeouts:
        return extra
    timed_out_ids = set()
    for e in timeouts:
        m = _ESC_ID_RE.search(e.message)
        if m:
            timed_out_ids.add(int(m.group(1)))
    telemetry = [e for e in parsed.can_events if e.can_id == 0x301 and e.signals]
    after = [e for e in telemetry if e.line_no > timeouts[0].line_no]
    present_after = {e.signals.get("esc_id") for e in after}
    missing = timed_out_ids - present_after if present_after else set()
    if missing:
        extra.score += 2.5
        pool = after or telemetry
        alive = [e for e in pool if e.signals.get("esc_id") not in missing]
        if alive:
            e = alive[0]
            extra.events.append(
                (
                    e,
                    f"CAN 0x301 中其它 ESC（如 esc_id={e.signals.get('esc_id')}）的遥测仍在更新，"
                    f"而 esc_id={','.join(map(str, sorted(missing)))} 在超时后没有遥测帧："
                    "更像局部节点/分支线束问题，而非整条 CAN 总线瘫痪",
                )
            )
    return extra


def _extra_uart(parsed: ParsedLog) -> _Extra:
    extra = _Extra()
    unparsed = [i for i in parsed.issues if i.kind == "unparsed"]
    nmea = [i for i in parsed.issues if i.kind == "nmea_checksum"]
    extra.score += min(3.0, 0.8 * len(unparsed)) + min(2.0, 1.0 * len(nmea))
    for i in (unparsed + nmea)[:3]:
        extra.issues.append((i, explain_issue(i)))
    return extra


def _extra_power(parsed: ParsedLog) -> _Extra:
    extra = _Extra()
    power = [e for e in parsed.can_events if e.can_id == 0x302 and e.signals]
    low = [e for e in power if e.signals.get("voltage_mv", 99999) < 11000]
    if low:
        extra.score += 2.0
        e = low[0]
        extra.events.append(
            (
                e,
                f"CAN 0x302 POWER_BUS 实测 {e.signals.get('voltage_v')} V、{e.signals.get('current_a')} A，"
                f"flags={'|'.join(e.signals.get('flags_set') or []) or 'none'}：供电已跌入低压区间",
            )
        )
    brownout_frames = [e for e in power if "BROWNOUT" in (e.signals.get("flags_set") or [])]
    if brownout_frames:
        extra.score += 1.5
        e = brownout_frames[0]
        extra.events.append(
            (
                e,
                f"CAN 0x302 POWER_BUS 的 flags 明确包含 BROWNOUT（{e.signals.get('voltage_v')} V）："
                "硬件层已经检测到欠压事件",
            )
        )
    heartbeats = [e for e in parsed.can_events if e.can_id == 0x101 and "uptime_s" in e.signals]
    max_uptime = -1
    for e in heartbeats:
        up = e.signals["uptime_s"]
        if max_uptime >= 0 and up < max_uptime - 5:
            extra.score += 1.5
            extra.events.append(
                (
                    e,
                    f"CAN 0x101 心跳 uptime_s 从 {max_uptime} s 变为 {up} s：说明期间飞控发生了重启",
                )
            )
            break
        max_uptime = max(max_uptime, up)
    return extra


_EXTRA_BUILDERS = {
    "gnss_loss": _extra_gnss,
    "esc_timeout": _extra_esc,
    "uart_link": _extra_uart,
    "power_brownout": _extra_power,
}


@dataclass
class RuleMatch:
    rule: RuleDef
    score: float
    extra: _Extra


def score_rules(parsed: ParsedLog) -> list[RuleMatch]:
    matches: list[RuleMatch] = []
    for rule in RULES:
        score = 0.0
        for code, weight in rule.code_weights.items():
            hits = [e for e in parsed.uart_events if e.code == code]
            if hits:
                score += weight + 0.25 * min(4, len(hits) - 1)
        if rule.keyword_weights:
            msgs = [e.message.lower() for e in parsed.uart_events]
            for keyword, weight in rule.keyword_weights.items():
                if any(keyword in msg for msg in msgs):
                    score += weight
        extra = _EXTRA_BUILDERS[rule.rule_id](parsed)
        score += extra.score
        matches.append(RuleMatch(rule=rule, score=round(score, 2), extra=extra))
    matches.sort(key=lambda m: (-m.score, m.rule.rule_id))
    return matches


def _boot_brownout_event(parsed: ParsedLog) -> LogEvent | None:
    candidates = [
        e for e in parsed.uart_events if "reset_reason=brownout" in e.message.lower()
    ]
    for e in candidates:
        if e.module.strip().upper() == "BOOT":
            return e
    return candidates[0] if candidates else None


def _collect_evidence(match: RuleMatch, parsed: ParsedLog) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    seen_lines: set[int] = set()

    def add_event(e: LogEvent, explanation: str) -> None:
        if e.line_no in seen_lines:
            return
        seen_lines.add(e.line_no)
        items.append({"line": e.line_no, "quote": e.raw, "explanation": explanation})

    # 先按优先级加入每种故障码的第一条
    for code in match.rule.evidence_codes:
        e = next((x for x in parsed.uart_events if x.code == code), None)
        if e is not None:
            add_event(e, explain_event(e))
    # 额外的信号/解析证据
    for e, explanation in match.extra.events:
        add_event(e, explanation)
    for issue, explanation in match.extra.issues:
        if issue.line_no in seen_lines:
            continue
        seen_lines.add(issue.line_no)
        items.append({"line": issue.line_no, "quote": issue.raw, "explanation": explanation})
    if match.rule.rule_id == "power_brownout":
        boot = _boot_brownout_event(parsed)
        if boot is not None:
            add_event(boot, explain_event(boot))
    items.sort(key=lambda x: x["line"])
    return items


def _confidence(score: float) -> float:
    return round(min(0.95, max(0.0, 0.58 + 0.04 * score)), 2)


def diagnose_offline(
    parsed: ParsedLog,
    hits: list[RetrievalHit] | None = None,
) -> dict[str, Any]:
    """输出与 LLM 诊断同构的 dict；不调用任何网络/大模型。"""

    matches = score_rules(parsed)
    hits = hits or []
    citations = [h.chunk.chunk_id for h in hits]
    limitations = [
        "本结论来自离线规则引擎（未调用大模型）；置信度为启发式分数，仅供排障参考，不等于真实故障概率。",
        "演示日志为合成模拟数据（SIM-DRONE X1 为虚构协议），不能直接套用于真实机型。",
        "涉及飞行安全时，请遵循现场安全规程并由工程人员复核。",
    ]

    if not matches or matches[0].score < THRESHOLD:
        return {
            "summary": "未发现明确故障特征：未命中内置故障规则，也未发现错误码或无法解析的异常行，日志解析正常。",
            "possible_causes": [],
            "evidence": [],
            "next_steps": [
                "当前日志无需处置，继续观察并保留原始日志。",
                "若现场仍有异常，请提供更长日志、对应时间段的 CAN 抓包或故障复现步骤。",
            ],
            "citations": [],
            "limitations": limitations,
        }

    top = matches[0]
    strength = _confidence(top.score)
    causes: list[dict[str, Any]] = []
    for i, (title, rationale) in enumerate(top.rule.causes):
        if i == 0:
            conf = strength
        else:
            conf = round(min(0.30, strength * 0.34 / (i ** 0.7)), 2)
        causes.append(
            {
                "title": title,
                "confidence": conf,
                "rationale": rationale,
            }
        )

    evidence = _collect_evidence(top, parsed)
    if not citations:
        limitations = limitations + ["本次未检索到知识库片段（可能日志缺少可检索的异常关键词）。"]

    return {
        "summary": top.rule.summary,
        "possible_causes": causes,
        "evidence": evidence,
        "next_steps": list(top.rule.next_steps),
        "citations": citations,
        "limitations": limitations,
    }


def rule_id_for(parsed: ParsedLog) -> str:
    """测试/评估辅助：返回离线引擎选中的规则 id（无命中返回 no_fault）。"""

    matches = score_rules(parsed)
    if not matches or matches[0].score < THRESHOLD:
        return "no_fault"
    return matches[0].rule.rule_id
