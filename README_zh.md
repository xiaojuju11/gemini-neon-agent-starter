# gemini-neon-agent-starter

[English README](./README.md)

一个轻量、可运行的 **生产级 AI 智能体工程脚手架（Python）**，将《Building Reliable AI Agents with Gemini Neon 4》实战手册中的核心工程模式落地为模块化、可测试、与具体框架解耦的参考实现。

> **默认零依赖离线可跑**：内置确定性 Mock 模型与沙盒存储，无需任何 API Key 即可跑通全部单测与评估门禁（`uv run pytest`、`uv run python -m evals.runner`）；同时也提供可选的 `google-genai` 适配器用于接入真实 Gemini 模型。

## 核心架构一览

```text
User / Event
    │
    ▼
输入校验 ──► 确定性路由（Deterministic Router）
                 │
                 ├──► 并发扇出只读工具（订单 / 支付 / 历史）
                 ├──► 有界推理循环（步数 / 时长 / 成本预算 + 连续失败熔断）
                 ├──► 确定性策略与风险检查（代码执行，不靠 Prompt）
                 ├──► 人机协同持久化挂起 / 恢复（WAITING_FOR_APPROVAL -> resume）
                 ├──► 窄接口幂等写工具（idempotency_key 防重）
                 └──► 独立上下文 Reviewer 验收
    │
    ▼
12 类标准脱敏 Trace 日志 ──► 发布门禁评估（Outcome + Trajectory）
```

## 已实现的工程模块

| 工程模式 | 模块路径 | 核心特性 |
| :--- | :--- | :--- |
| **严格数据契约** | `app/models/contracts.py` | 基于 Pydantic `extra="forbid"` 的模型输出、Handoff、评审与预算契约 |
| **窄工具设计** | `app/tools/` | 读写分离、输入校验、超时控制、白名单与 `idempotency_key` 幂等防重 |
| **图工作流与人机审批** | `app/workflows/refund_graph.py` | Fan-out/Fan-in 并发读取、状态持久化挂起（`WAITING_FOR_APPROVAL`）与 `resume()` |
| **有界循环保护** | `app/workflows/loop.py` | 强制校验 `max_iterations`、`max_duration_seconds`、`max_cost` 与连续失败熔断 |
| **4 层智能体记忆** | `app/memory/` | Session 状态 + SQLite 精确事实 + 异步语义记忆（来源/置信度/TTL/可删改）+ 产物引用 |
| **结构化团队交接** | `app/agents/coordinator.py` | 专家智能体间传递结构化 JSON Handoff，而非整段聊天记录 |
| **独立审查者** | `app/reviewers/independent_reviewer.py` | 独立干净上下文逐条核对验收标准与 Tool Trace |
| **可观测性** | `app/observability/tracer.py` | 输出完整 12 个标准生命周期事件，自动脱敏密钥与敏感参数 |
| **评估与 CI 门禁** | `evals/` 与 `.github/workflows/ci.yml` | 同时评估结果与工具调用轨迹，内置发布门禁阈值校验 |
| **Antigravity 集成** | `GEMINI.md` 与 `.agents/skills/` | 精简常驻规则 + 渐进式披露 Skill |

## 快速开始

```bash
# 1. 使用 uv 安装依赖
uv sync --extra dev

# 2. 运行单元测试与集成测试
uv run pytest -v

# 3. 运行 22 个智能体评估用例与发布门禁检查
uv run python -m evals.runner

# 4. 代码静态检查
uv run ruff check .
```

## 来源与开源许可说明

本仓库的架构方法论整理自公开课程配套文档 *Building Reliable AI Agents with Gemini Neon 4*（[原始文档](https://docs.google.com/document/d/1hf0lKt1NqZoJ8pdXcOgArjJULEgaFw5a)）。仓库内所有 Python 代码、测试集、评估器与 Antigravity 配置均采用 [MIT License](./LICENSE) 开源。
