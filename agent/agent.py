"""Agent orchestrator.

Two modes:
  1) USE_LLM=True with DEEPSEEK_API_KEY  -> standard OpenAI-style tool-calling
     loop against DeepSeek (deepseek.com is OpenAI-compatible).
  2) Otherwise -> a deterministic keyword router so the demo never silently
     breaks when the key is missing.

Both modes return the same contract: {"text": str, "charts": [...]}
"""
from __future__ import annotations

import json
from collections import defaultdict
from typing import Any

import config
from agent.tools import TOOL_SCHEMAS, build_tool_registry
from allocation_engine.adapters.decision_log_file import FileDecisionLog
from allocation_engine.settings import Settings


# 写入决策日志时只保留这些紧凑字段，避免把整段明细落盘。
_LOG_KEYS = ("status", "objective_profit", "count", "threshold", "horizon")


def _summarise_for_log(result: dict) -> dict:
    if not isinstance(result, dict):
        return {}
    out = {k: result[k] for k in _LOG_KEYS if k in result}
    if isinstance(result.get("summary"), dict):
        out["summary"] = result["summary"]
    if "error" in result:
        out["error"] = result["error"]
    return out


def _record_decision(decision_log, question: str, name: str, args: dict, result: dict) -> None:
    """尽力而为地记录一次工具决策；任何异常都吞掉，绝不影响主流程。"""
    if decision_log is None:
        return
    try:
        decision_log.record(
            {
                "tool": name,
                "question": question,
                "args": args,
                "ok": isinstance(result, dict) and "error" not in result,
                "result": _summarise_for_log(result),
            }
        )
    except Exception:  # noqa: BLE001
        pass


SYSTEM_PROMPT = (
    "你是一名零售库存运营智能助手。你掌握的工具可以查询销售、预测需求、"
    "推荐门店调拨、识别滞销清仓 SKU。回答时请：\n"
    "1) 必要时调用工具，绝不编造数字；\n"
    "2) 在工具结果基础上用简洁中文总结要点，给出可执行建议；\n"
    "3) 数字保留 2 位小数；门店与 SKU 以名称（非裸 ID）呈现。"
)


def _charts_from_tool(name: str, payload: dict) -> list[dict]:
    """Convert a tool result into one or more chart specs for the UI."""
    charts: list[dict] = []

    if name == "recommend_clearance":
        rows = payload.get("clearance", [])[:15]
        if rows:
            charts.append(
                {
                    "type": "bar",
                    "title": "清仓候选 SKU · 售罄率（升序）",
                    "data": [
                        {"label": f"{r['store_name']}/{r['sku_name']}", "value": r["sell_through"]}
                        for r in rows
                    ],
                }
            )

    elif name == "recommend_transfer":
        transfers = payload.get("transfers", [])
        if transfers:
            agg: dict[tuple[str, str], int] = defaultdict(int)
            for tr in transfers:
                agg[(tr["from_store_name"], tr["to_store_name"])] += tr["qty"]
            charts.append(
                {
                    "type": "bar",
                    "title": "门店间调拨总量",
                    "data": [
                        {"label": f"{a} → {b}", "value": v}
                        for (a, b), v in sorted(agg.items(), key=lambda x: -x[1])
                    ],
                }
            )
            by_sku = defaultdict(int)
            for tr in transfers:
                by_sku[tr["sku_name"]] += tr["qty"]
            top_skus = sorted(by_sku.items(), key=lambda x: -x[1])[:10]
            if top_skus:
                charts.append(
                    {
                        "type": "bar",
                        "title": "调拨量 Top SKU",
                        "data": [{"label": k, "value": v} for k, v in top_skus],
                    }
                )

    elif name == "forecast_demand":
        rows = payload.get("predictions", [])
        if rows:
            agg = defaultdict(float)
            for r in rows:
                agg[r["date"]] += r["pred_qty"]
            charts.append(
                {
                    "type": "line",
                    "title": "未来日销量预测（合计）",
                    "data": [{"label": d, "value": round(v, 2)} for d, v in sorted(agg.items())],
                }
            )

    elif name == "query_sales":
        rows = payload.get("rows", [])
        if rows:
            agg = defaultdict(int)
            for r in rows:
                agg[r["dt"]] += int(r["qty"])
            charts.append(
                {
                    "type": "line",
                    "title": "历史日销量（合计）",
                    "data": [{"label": d, "value": v} for d, v in sorted(agg.items())],
                }
            )

    return charts


def _summarise_rule_based(tool_name: str, result: dict) -> str:
    if tool_name == "recommend_clearance":
        count = result.get("count", 0)
        threshold = result.get("threshold", 0.2)
        if count == 0:
            return f"按售罄率 < {threshold:.0%} 的阈值筛选，目前没有需要清仓的 SKU。"
        top = result["clearance"][:5]
        lines = [
            f"识别出 {count} 个滞销 SKU 候选（售罄率 < {threshold:.0%}）。Top 5："
        ]
        for r in top:
            lines.append(
                f"- {r['store_name']} · {r['sku_name']}：在手 {r['on_hand']} 件 / 7日预估销 "
                f"{r['predicted_demand']} 件，售罄率 {r['sell_through']:.1%}。"
            )
        lines.append("建议：对售罄率最低的几款做集中清仓或转介促销。")
        return "\n".join(lines)

    if tool_name == "recommend_transfer":
        s = result.get("summary", {})
        status = result.get("status")
        if status != "Optimal":
            return f"优化器返回状态：{status}。请检查容量或库存数据。"
        if s.get("num_transfers", 0) == 0:
            return f"当前库存与预测需求基本匹配，最优解为不调拨。目标毛利 {result.get('objective_profit'):.2f}。"
        lines = [
            f"优化完成（目标毛利 {result.get('objective_profit'):.2f}）：共 {s['num_transfers']} 笔调拨，"
            f"涉及 {s['stores_involved']} 个门店，合计调拨 {s['total_moved']} 件。Top 5："
        ]
        for tr in result["transfers"][:5]:
            lines.append(
                f"- {tr['from_store_name']} → {tr['to_store_name']}：{tr['sku_name']} × {tr['qty']}"
            )
        return "\n".join(lines)

    if tool_name == "forecast_demand":
        s = result.get("summary", {})
        horizon = result.get("horizon")
        return (
            f"未来 {horizon} 天预测合计销量 {s.get('total_pred_qty', 0)} 件 "
            f"（{s.get('rows', 0)} 条门店×SKU×日预测）。"
        )

    if tool_name == "query_sales":
        s = result.get("summary", {})
        return (
            f"近 {s.get('days', 0)} 天共销 {s.get('total_qty', 0)} 件，"
            f"日均 {s.get('avg_daily_qty', 0)} 件。"
        )

    return "已完成。"


def _route_rule_based(user_message: str) -> tuple[str, dict]:
    """Pick a tool by keyword. Fallback when LLM is unavailable."""
    msg = user_message.lower()
    msg_zh = user_message

    if any(k in msg_zh for k in ("滞销", "清仓", "卖不掉", "积压", "处理")):
        return "recommend_clearance", {}

    if any(k in msg_zh for k in ("调货", "调拨", "调配", "转货", "store transfer")):
        return "recommend_transfer", {}

    if any(k in msg_zh for k in ("预测", "卖多少", "销量", "下周", "未来", "forecast")):
        kwargs: dict[str, Any] = {}
        for city in ("天津", "北京", "上海", "成都", "武汉"):
            if city in msg_zh:
                kwargs["city"] = city
                break
        for cat in ("外套", "上衣", "裤装", "鞋", "配件"):
            if cat in msg_zh:
                kwargs["category"] = cat
                break
        return "forecast_demand", kwargs

    if any(k in msg_zh for k in ("历史", "过去", "销售", "卖了")):
        return "query_sales", {}

    return "recommend_transfer", {}


def _execute_tool(
    name: str,
    raw_args: str | dict,
    registry: dict,
    decision_log=None,
    question: str = "",
) -> dict:
    if isinstance(raw_args, str):
        try:
            args = json.loads(raw_args) if raw_args else {}
        except json.JSONDecodeError:
            args = {}
    else:
        args = raw_args or {}
    fn = registry.get(name)
    if fn is None:
        result: dict = {"error": f"unknown tool {name}"}
    else:
        try:
            result = fn(**args)
        except TypeError as e:
            result = {"error": f"bad args for {name}: {e}"}
        except Exception as e:  # noqa: BLE001
            result = {"error": f"{name} raised {e.__class__.__name__}: {e}"}
    _record_decision(decision_log, question, name, args, result)
    return result


def _run_llm(
    user_message: str,
    history: list,
    registry: dict,
    decision_log,
    settings: Settings,
) -> dict:
    from openai import OpenAI

    client = OpenAI(api_key=settings.deepseek_api_key, base_url=settings.deepseek_base_url)

    messages: list[dict] = [{"role": "system", "content": SYSTEM_PROMPT}]
    for h in history:
        if h.get("role") in ("user", "assistant") and h.get("content"):
            messages.append({"role": h["role"], "content": h["content"]})
    messages.append({"role": "user", "content": user_message})

    charts: list[dict] = []
    final_text: str = ""

    for _ in range(4):  # at most 4 tool-call rounds
        resp = client.chat.completions.create(
            model=settings.deepseek_model,
            messages=messages,
            tools=TOOL_SCHEMAS,
            tool_choice="auto",
            temperature=0.2,
        )
        msg = resp.choices[0].message
        tool_calls = getattr(msg, "tool_calls", None)
        if not tool_calls:
            final_text = msg.content or ""
            break

        messages.append(
            {
                "role": "assistant",
                "content": msg.content or "",
                "tool_calls": [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {"name": tc.function.name, "arguments": tc.function.arguments},
                    }
                    for tc in tool_calls
                ],
            }
        )

        for tc in tool_calls:
            name = tc.function.name
            result = _execute_tool(name, tc.function.arguments, registry, decision_log, user_message)
            charts.extend(_charts_from_tool(name, result))
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "name": name,
                    "content": json.dumps(result, ensure_ascii=False, default=str)[:8000],
                }
            )

    if not final_text:
        final_text = "（LLM 未返回总结文本，请参考右侧图表。）"

    return {"text": final_text, "charts": charts}


def _run_rule_based(user_message: str, registry: dict, decision_log) -> dict:
    name, kwargs = _route_rule_based(user_message)
    result = _execute_tool(name, kwargs, registry, decision_log, user_message)
    text = _summarise_rule_based(name, result)
    charts = _charts_from_tool(name, result)
    return {"text": text, "charts": charts}


def dispatch(
    user_message: str,
    history: list,
    *,
    registry: dict,
    decision_log,
    settings: Settings,
) -> dict:
    """核心调度：在「已装配好」的 registry / decision_log / settings 上运行一轮对话。

    门面是唯一装配者，这里只消费装配结果，自身不读全局状态——LLM 模式优先，
    任何异常都自动降级到规则模式（保证无 key / 网络故障时 demo 仍端到端可用）。
    """
    if settings.use_llm and settings.deepseek_api_key:
        try:
            return _run_llm(user_message, history, registry, decision_log, settings)
        except Exception as e:  # noqa: BLE001
            fallback = _run_rule_based(user_message, registry, decision_log)
            fallback["text"] = (
                f"[LLM 调用失败，已切换规则模式：{e.__class__.__name__}]\n\n" + fallback["text"]
            )
            return fallback
    return _run_rule_based(user_message, registry, decision_log)


def run_agent(user_message: str, history: list | None = None, cfg=config) -> dict:
    """向后兼容入口：用全局 config 装配一套默认依赖后委托给 dispatch。

    新代码应优先使用 allocation_engine.facade.AllocationEngine。本函数保留是为了
    让旧调用方与 `__main__` 烟测零改动。
    """
    settings = Settings.from_config(cfg)
    registry = build_tool_registry()
    decision_log = FileDecisionLog(settings.decision_log_path)
    return dispatch(
        user_message,
        history or [],
        registry=registry,
        decision_log=decision_log,
        settings=settings,
    )


if __name__ == "__main__":
    print(run_agent("下周哪些 SKU 可能滞销？", []))
