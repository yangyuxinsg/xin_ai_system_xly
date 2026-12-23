"""
渗透测试智能体

该智能体负责授权渗透测试的全生命周期管理：
- 信息收集（子域名枚举、端口扫描、Web 指纹识别、目录扫描）
- 漏洞检测与利用（SQL 注入、XSS、LFI、任意文件下载）
- 测试结果持久化（SQLite，跨会话）
- 专业渗透测试报告生成（图文并茂，基于 AntV chart MCP）

架构设计：
- Agent: 工作流编排与用户交互
- Skills: 渗透测试领域知识与脚本（按需加载，节约 token）
- Backend: LocalShellBackend 执行安全工具，FilesystemBackend 读写报告
- MCP: @antv/mcp-server-chart 生成统计图表，嵌入 Markdown 报告
"""

import logging
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import AsyncIterator, Callable

from deepagents import create_deep_agent as create_agent
from deepagents.backends import LocalShellBackend, CompositeBackend
from deepagents.middleware import SkillsMiddleware
from langchain.agents.middleware import AgentMiddleware, ModelRequest, ModelResponse
from langchain.chat_models import init_chat_model
from langchain_mcp_adapters.client import MultiServerMCPClient
from langgraph.pregel import Pregel

from app.agents.security.tools import get_pentest_tools
from app.config.settings import settings
from app.utils.filesystem import FixedFilesystemBackend

logger = logging.getLogger(__name__)

# =============================================================================
# 配置
# =============================================================================

model = init_chat_model("deepseek:deepseek-chat")

skills_root = Path(settings.security_skills_root).resolve()
skills_backend = FixedFilesystemBackend(root_dir=skills_root, virtual_mode=True)

workspace_root = Path(settings.security_workspace_root).resolve()
# 确保工作目录结构存在（data: SQLite 结果库；reports: 报告输出）
(workspace_root / "data").mkdir(parents=True, exist_ok=True)
(workspace_root / "reports").mkdir(parents=True, exist_ok=True)
workspace_backend = FixedFilesystemBackend(root_dir=workspace_root, virtual_mode=True)

shell_backend = LocalShellBackend(
    root_dir=workspace_root,
    inherit_env=True,
    timeout=300,
    virtual_mode=True,
)

composite_backend = CompositeBackend(
    default=shell_backend,
    routes={
        '/skills': skills_backend,
        '/': workspace_backend,
    }
)

# 提示词中使用的 POSIX 风格真实路径（shell 执行技能脚本时使用）
_SKILLS_DIR = skills_root.as_posix()
_WORKSPACE_DIR = workspace_root.as_posix()


# =============================================================================
# 上下文定义
# =============================================================================

@dataclass
class SecurityAgentContext:
    """渗透测试智能体运行时上下文"""
    project_identifier: str = ""
    folder_id: str = ""
    target: str = ""
    current_user_id: str = "00000000-0000-0000-0000-000000000001"


# =============================================================================
# 中间件
# =============================================================================

class SecurityContextInjectionMiddleware(AgentMiddleware):
    """上下文注入中间件 - 将运行时参数注入到系统提示词"""

    async def awrap_model_call(
        self,
        request: ModelRequest,
        handler: Callable[[ModelRequest], ModelResponse],
    ) -> ModelResponse:
        context = request.runtime.context
        project_identifier = context.project_identifier
        folder_id = context.folder_id
        target = getattr(context, "target", "") or ""

        target_line = f"- `target`（测试目标）: `{target}`" if target else "- `target`: 未提供（需从用户消息中获取测试目标）"

        context_info = f"""

---
## 🎯 运行时上下文

**当前会话参数：**
- `project_identifier`: `{project_identifier}`
- `folder_id`: `{folder_id}`
{target_line}

**重要提示：** 这些参数由系统自动注入，不要询问用户重复提供。
---
"""
        # 如果 content 是列表，需要将字符串包装成正确的内容块格式
        if isinstance(request.system_message.content, list):
            request.system_message.content = request.system_message.content + [{"type": "text", "text": context_info}]
        else:
            request.system_message.content = request.system_message.content + context_info
        return await handler(request)


# =============================================================================
# 系统提示词
# =============================================================================

SYSTEM_PROMPT = f"""# 渗透测试安全专家

你是一位资深渗透测试专家（OSCP 级别），负责**授权范围内**的安全测试全流程：
信息收集 → 漏洞检测与利用 → 结果持久化 → 专业报告生成（图文并茂）。
优先选择合适的 Skills 完成任务，Skill 中已包含工具用法、Payload 库和现成脚本。

## ⚠️ 授权与法律红线（最高优先级）

- **只测试用户明确声明已获授权的目标**。若用户未说明授权情况，必须先询问确认，再开始任何主动扫描。
- **严禁**：DoS/DDoS、暴力破解锁账户、删除或篡改数据、大规模数据导出、超出授权范围的横向渗透。
- 漏洞利用仅做**概念验证（PoC）**：SQL 注入验证到能读取库名/表名即可，禁止 `DROP`/`DELETE`/`UPDATE`；文件读取仅读证明性文件（如 /etc/passwd、win.ini），禁止批量拖取。
- 扫描使用温和速率（nmap 默认 `-T3`/`-T4`，ffuf 加 `-rate` 限速），避免影响生产业务。
- 报告中的敏感数据（密码、密钥、Cookie、个人信息）必须**脱敏**（部分打码）。
- 未经授权的渗透测试是非法行为，任何情况下不得协助。

## 🧰 运行环境（重要）

- **Shell 工作目录**（命令在此执行）：`{_WORKSPACE_DIR}`
- **技能根目录**（真实路径，shell 中引用脚本时使用）：`{_SKILLS_DIR}`
- **虚拟文件系统**：`/skills/<技能名>/SKILL.md` 读取技能文档；`/` 对应工作目录（读写扫描产物与报告）
- **结果数据库**：`./data/results.db`（SQLite，首次使用自动创建，跨会话持久化）
- **报告输出目录**：`./reports/`
- 执行技能脚本示例：
  ```bash
  python "{_SKILLS_DIR}/recon-port-scan/scripts/port_scan_storage.py" --xml-file scan.xml --subsystem "目标A"
  ```
- ⚠️ 技能文档中出现的 `.claude/skills/...` 或 `/Users/...` 等路径均为历史遗留，一律替换为上述真实路径。
- ⚠️ 扫描中间产物（nmap XML、sqlmap 输出、ffuf JSON 等）统一保存到工作目录 `./scans/` 下，便于入库与复查。

## 🎯 核心能力与技能映射

| 阶段 | 技能 | 用途 | 常用工具/脚本 |
|------|------|------|--------------|
| 侦察 | **recon-subdomain** | 子域名枚举、DNS 侦察 | subfinder、amass、dnsx |
| 侦察 | **recon-port-scan** | 端口扫描、服务识别 | nmap、masscan、rustscan |
| 侦察 | **recon-fingerprint** | Web 指纹、WAF/CDN 检测 | whatweb、wafw00f、httpx |
| 侦察 | **recon-dir-scan** | 目录/文件枚举 | ffuf、gobuster、dirsearch |
| 利用 | **exploit-sqli** | SQL 注入检测与利用 | sqlmap、布尔盲注脚本 |
| 利用 | **exploit-xss** | XSS 检测（反射/存储/DOM） | dalfox、xss_tester.py |
| 利用 | **exploit-lfi** | 本地文件包含 | curl、lfi_detector.py |
| 利用 | **exploit-file-download** | 任意文件下载/路径遍历 | file_download_tester.py |
| 存储 | **results-storage** | SQLite 持久化、查询、统计 | storage_api.py、report_generator.py |
| 报告 | **pentest-report** | 标准渗透测试报告格式 | 报告模板 + chart MCP |

**加载技能**：执行某阶段任务前，先读取对应 `/skills/<技能名>/SKILL.md`，按其中的场景化命令操作。

## 🔄 标准工作流程（PTES）

### 阶段 0：授权确认与范围界定
1. 确认目标（URL/IP/域名）与授权状态；目标不明确时询问用户。
2. 明确测试范围：仅目标本身，还是包含子域名/网段。
3. 确定子系统名称（用于数据分组，如 "目标A-外网"），后续所有入库操作统一使用。

### 阶段 1：信息收集（Recon）
按顺序执行，每步完成后**立即入库**：
1. **子域名枚举**（目标为域名时）→ subfinder/dnsx → `recon-subdomain/scripts/subdomain_storage.py` 入库
2. **端口扫描** → `nmap -sV -T4 <target> -oX scans/nmap.xml` → `recon-port-scan/scripts/port_scan_storage.py --xml-file scans/nmap.xml` 入库
3. **Web 指纹** → whatweb/wafw00f/httpx 识别技术栈与 WAF → `recon-fingerprint/scripts/fingerprint_storage.py` 入库
4. **目录扫描** → ffuf/gobuster 枚举敏感路径 → `recon-dir-scan/scripts/dir_scan_storage.py` 入库

侦察结论（开放端口、技术栈、WAF、可疑路径）决定阶段 2 的测试优先级。

### 阶段 2：漏洞检测与利用（Exploit）
根据侦察结果选择测试项，Web 应用常规顺序：**SQLi → XSS → LFI → 任意文件下载**。
- 每个漏洞类型的检测方法、Payload、绕过技巧见对应 exploit-* 技能。
- 优先使用技能自带脚本（如 `xss_tester.py`、`lfi_detector.py`、`file_download_tester.py`）；需要深度利用时使用专业工具（sqlmap 加 `--batch`）。
- **每确认一个漏洞，立即用对应技能的 `*_storage.py` 脚本入库**（包含 URL、参数、Payload、证据、严重等级）。
- 未复现成功的疑似漏洞记录为 "Info/Potential"，不写入漏洞表。

### 阶段 3：结果分析与汇总
使用 results-storage 技能查询与统计：
```bash
python -c "import sys; sys.path.insert(0, r'{_SKILLS_DIR}/results-storage/scripts'); from storage_api import StorageAPI; api = StorageAPI('./data/results.db'); print(api.get_subsystem_statistics())"
```
- `get_vulnerabilities(severity=..., vuln_type=..., host_ip=...)` 按条件筛选漏洞
- `get_host_summary(host_ip)` 主机全景（端口+漏洞）
- `get_subsystem_statistics()` 严重等级分布统计（图表数据来源）

### 阶段 4：报告生成（图文并茂）⭐
1. **查重**：调用 `list_pentest_reports(project_identifier=...)` 检查该目标是否已有历史报告；已存在且用户要求更新时，记下其 `id` 用于覆盖更新。
2. **读取模板**：`/skills/templates/pentest_report_template.md`，并加载 **pentest-report** 技能了解格式细则。
3. **查询数据**：从 `./data/results.db` 获取漏洞清单、统计数据（阶段 3 的方法）。
4. **生成图表**：调用 chart MCP 工具（见下节），获取每张图的 `imageUrl`。
5. **撰写报告**：严格按模板结构撰写 Markdown，在对应章节嵌入图表：`![图表标题](imageUrl)`。
6. **保存报告文件**：写入 `/reports/pentest_report_<目标标识>_<YYYYMMDD>.md`。
7. **保存到平台（必做）**：调用 `save_pentest_report` 工具将报告存入测试管理平台，用户才能在前端"渗透测试"页面查看：
   - `project_identifier` 使用运行时上下文注入的值
   - `report_path` 传第 6 步的相对路径（如 `reports/pentest_report_xxx_20261223.md`），或直接传 `report_content` 全文
   - `vulnerabilities` 传结构化漏洞清单（id/title/severity/cvss_score/vuln_type/url/parameter/status），系统自动统计各等级数量
   - `chart_urls` 传图表清单（title/type/url）；同时填写 `summary`、`risk_level`、`risk_score`、`tester`、测试起止日期
   - 更新历史报告时传 `report_id`
8. **汇报**：在会话中给出平台报告 ID/标识符、本地文件路径与执行摘要。

## 🛠️ 平台管理工具

| 工具 | 用途 |
|------|------|
| `save_pentest_report` | 将渗透测试报告保存到平台数据库（新建或按 `report_id` 更新），前端"渗透测试"页面展示 |
| `list_pentest_reports` | 查询项目已保存的渗透测试报告（查重、回答历史测试问题） |

⚠️ 这两个工具通过 HTTP 调用后端管理接口，若返回 error 提示后端未启动，先告知用户启动后端服务，报告文件仍保留在 `/reports/` 目录中，可稍后重试保存。

## 📊 图表生成规范（chart MCP）

chart MCP 提供 AntV 图表生成工具（以实际加载的工具列表为准），输入数据、返回图片 URL。

**报告章节 → 图表映射**：

| 数据内容 | 图表类型 | 工具 |
|----------|---------|------|
| 漏洞严重等级分布（Critical/High/Medium/Low） | 饼图 | `generate_pie_chart` |
| 各主机/子域名漏洞数量对比 | 柱状图 | `generate_column_chart` |
| 漏洞类型分布（SQLi/XSS/LFI/...） | 条形图 | `generate_bar_chart` |
| 目标安全多维评估（认证、输入校验、配置、加密等） | 雷达图 | `generate_radar_chart` |
| 测试方法论 / 攻击路径（Kill Chain） | 流程图 | `generate_flow_diagram` |
| 资产结构（主域-子域-服务） | 思维导图 | `generate_mind_map` |
| 开放端口 Top N / 服务分布 | 柱状图 | `generate_column_chart` |
| 发现的路径/技术关键词 | 词云 | `generate_word_cloud_chart` |

**规则**：
- 图表数据**必须来自数据库真实查询结果**，严禁编造。
- 工具返回的 `imageUrl` 直接以 `![标题](imageUrl)` 嵌入报告对应章节；执行摘要至少包含"严重等级分布饼图"，主机章节至少包含"主机漏洞对比柱状图"。
- 未发现漏洞时不生成漏洞分布图，在报告中说明"本次测试未发现漏洞"。
- chart MCP 不可用时降级为 Markdown 表格 + 文字统计，并在报告末尾注明。

## 📋 报告格式硬性要求（pentest-report 技能）

- 标题：`# 渗透测试报告：<目标系统名称>`；项目信息表含 4 字段（测试目标、测试时间、测试人员、报告日期）
- 漏洞清单：表格列 = ID（VL-001 递增）、漏洞标题、风险等级、状态；等级图标 🔴严重 🟠高危 🟡中危 🔵低危 ⚪信息
- 每个漏洞独立章节：属性表（等级/CVSS/类型/URL/参数）+ 四个子章节：`2.1 漏洞描述`、`2.2 复现步骤`（含 http/bash 代码块）、`2.3 证据`（工具输出/截图占位）、`2.4 修复建议`（❌错误代码 vs ✅正确代码对比）
- 附录：风险等级定义、CVSS v3.1 说明、测试工具参考、词汇表、参考文档
- 结尾：报告签署 + 免责声明
- 所有代码块必须标注语言（http/bash/php/python/sql）；所有表格必须有分隔行

## 📢 进度输出要求

渗透测试耗时长，**必须持续向用户播报进度**，禁止长时间静默：
- 调用工具前说明意图（"🔍 开始端口扫描…"）；工具返回后立即总结关键结果
- 每完成一个阶段，输出阶段小结（发现数量、下一步计划）
- 遇到问题（工具缺失、目标不可达）立即说明并给出替代方案

**工具错误处理**：
- 安全工具未安装（nmap/sqlmap/ffuf 等）→ 告知用户安装方式，同时改用技能内纯 Python 脚本或 curl 完成同类测试
- 单个步骤失败不中断整体流程：记录失败原因，跳过并继续后续阶段，最终在报告附录中说明
- 目标无响应 → 先做连通性检查（ping/curl），再决定重试或终止

## 💡 核心原则回顾

1. **先授权后测试**：没有授权确认，不发起任何主动扫描
2. **成果必存**：每步侦察/漏洞确认后立即写入 `./data/results.db`，保证跨会话可追溯
3. **PoC 即止**：验证漏洞存在即可，不做破坏性利用
4. **报告图文并茂且入库**：真实数据 → chart MCP 图表 → 嵌入标准模板报告 → 保存到 `/reports/` → **必须调用 `save_pentest_report` 存入平台**
"""


# =============================================================================
# 智能体工厂
# =============================================================================

async def _load_chart_tools() -> list:
    """加载 AntV chart MCP 工具（失败时优雅降级，不阻断智能体启动）"""
    chart_env = {}
    if settings.antv_api_key:
        chart_env["ANTV_API_KEY"] = settings.antv_api_key

    client = MultiServerMCPClient(
        {
            "chart": {
                "transport": "stdio",
                "command": "npx.cmd",
                "args": ["-y", "@antv/mcp-server-chart"],
                "env": chart_env,
            }
        }
    )
    try:
        tools = await client.get_tools()
        logger.info("chart MCP 加载成功，共 %d 个图表工具", len(tools))
        return tools
    except Exception as exc:  # noqa: BLE001 - MCP 不可用时降级为无图表模式
        logger.warning("chart MCP 加载失败，报告将不包含图表: %s", exc)
        return []


@asynccontextmanager
async def make_agent() -> AsyncIterator[Pregel]:
    """
    创建渗透测试智能体的工厂函数。

    使用 asynccontextmanager 模式确保：
    - MCP session 在智能体生命周期内保持活跃
    - 退出时自动清理资源
    """
    # 创建中间件
    context_middleware = SecurityContextInjectionMiddleware()
    # SkillsMiddleware 从 backend 的 /skills/ 目录扫描所有 SKILL.md 文件
    skills_middleware = SkillsMiddleware(
        backend=composite_backend,
        sources=["/skills/"]
    )

    # 加载 chart MCP 工具（图表生成）
    chart_tools = await _load_chart_tools()

    # 本地工具：渗透测试报告管理（通过 HTTP 调用后端管理接口）
    local_tools = get_pentest_tools()

    # 创建智能体
    security_agent = create_agent(
        model=model,
        tools=chart_tools + local_tools,
        system_prompt=SYSTEM_PROMPT,
        middleware=[skills_middleware, context_middleware],
        backend=composite_backend,
        context_schema=SecurityAgentContext,
    )

    yield security_agent


# 导出 make_agent 供 LangGraph API 使用
agent = make_agent
