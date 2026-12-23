"""
渗透测试报告管理工具

供 security_agent 调用，通过 HTTP 请求后端的渗透测试管理接口
(/api/v2/projects/{project_identifier}/pentests) 完成报告的保存与查询，
使报告在前端"渗透测试"页面可见。
"""

import logging
import os
from pathlib import Path
from typing import Optional

import httpx
from langchain_core.tools import tool

from app.config.settings import settings

logger = logging.getLogger(__name__)

# 管理接口超时（秒）
_API_TIMEOUT = 30.0


def _api_base() -> str:
    """获取管理接口基础 URL"""
    return f"{settings.backend_api_url.rstrip('/')}{settings.api_prefix}"


def _resolve_report_path(report_path: str) -> Path:
    """
    解析报告文件路径，支持智能体工作目录中的相对路径与虚拟路径

    Args:
        report_path: 报告路径（绝对路径、相对路径或 /reports/xx.md 虚拟路径）

    Returns:
        Path: 解析后的绝对路径
    """
    workspace_root = Path(settings.security_workspace_root).resolve()

    # Windows 上以 / 开头的路径不是真正的绝对路径，按工作目录相对路径处理
    if os.name == "nt" and report_path.startswith(("/", "\\")):
        return workspace_root / report_path.lstrip("/\\")

    path = Path(report_path)
    if path.is_absolute():
        return path
    return workspace_root / path


def _extract_error(response: httpx.Response) -> str:
    """从响应中提取错误信息"""
    try:
        data = response.json()
        return str(data.get("message") or data.get("detail") or data)
    except Exception:  # noqa: BLE001
        return response.text[:500]


@tool
async def save_pentest_report(
    project_identifier: str,
    title: str,
    target: str,
    report_content: Optional[str] = None,
    report_path: Optional[str] = None,
    report_id: Optional[str] = None,
    summary: Optional[str] = None,
    risk_level: Optional[str] = None,
    risk_score: Optional[float] = None,
    vulnerabilities: Optional[list] = None,
    chart_urls: Optional[list] = None,
    scope: Optional[str] = None,
    status: str = "completed",
    tester: Optional[str] = None,
    test_start_date: Optional[str] = None,
    test_end_date: Optional[str] = None,
    thread_id: Optional[str] = None,
    tags: Optional[list] = None,
) -> dict:
    """
    保存渗透测试报告到测试管理平台（调用渗透测试管理接口）。

    渗透测试完成并生成 Markdown 报告后必须调用此工具，报告才会出现在
    前端"渗透测试"页面。report_content 与 report_path 至少提供一个：
    - report_content: 报告 Markdown 全文（优先使用）
    - report_path: 报告文件路径（相对于智能体工作目录，如 reports/pentest_report_xxx.md）

    Args:
        project_identifier: 项目标识符（从运行时上下文获取）
        title: 报告标题，如 "渗透测试报告：xxx 系统"
        target: 测试目标（URL/IP/域名）
        report_content: 报告 Markdown 全文（内嵌图表 URL）
        report_path: 报告文件路径（当未提供 report_content 时读取该文件）
        report_id: 已有报告 ID（提供时执行更新而非新建）
        summary: 执行摘要（1-2 段文字）
        risk_level: 整体风险等级: critical/high/medium/low/info/safe
        risk_score: 整体风险评分 (0.0-10.0)
        vulnerabilities: 结构化漏洞清单，每项格式：
            {"id": "VL-001", "title": "...", "severity": "critical|high|medium|low|info",
             "cvss_score": 9.8, "vuln_type": "sqli", "url": "...", "parameter": "...",
             "status": "未修复"}
            提供后自动统计各等级数量。
        chart_urls: 图表清单，每项格式：{"title": "...", "type": "pie", "url": "https://..."}
        scope: 测试范围说明
        status: 测试状态: in_progress/completed/archived，默认 completed
        tester: 测试人员
        test_start_date: 测试开始日期 (YYYY-MM-DD)
        test_end_date: 测试结束日期 (YYYY-MM-DD)
        thread_id: 关联的对话线程 ID
        tags: 标签列表

    Returns:
        dict: 成功时包含报告的 id/identifier 等信息；失败时包含 error 字段
    """
    # 获取报告内容
    content = report_content
    resolved_path = None
    if not content and report_path:
        resolved_path = _resolve_report_path(report_path)
        if not resolved_path.exists():
            return {"error": f"报告文件不存在: {resolved_path}"}
        try:
            content = resolved_path.read_text(encoding="utf-8")
        except OSError as exc:
            return {"error": f"读取报告文件失败: {exc}"}

    if not content:
        return {"error": "必须提供 report_content 或 report_path 之一"}

    payload = {
        "title": title,
        "target": target,
        "scope": scope,
        "status": status,
        "risk_level": risk_level,
        "risk_score": risk_score,
        "summary": summary,
        "vulnerabilities": vulnerabilities,
        "report_content": content,
        "report_format": "markdown",
        "report_path": report_path,
        "chart_urls": chart_urls,
        "tester": tester,
        "test_start_date": test_start_date,
        "test_end_date": test_end_date,
        "thread_id": thread_id,
        "tags": tags,
    }
    # 移除未提供的可选字段
    payload = {k: v for k, v in payload.items() if v is not None}

    url = f"{_api_base()}/projects/{project_identifier}/pentests"
    try:
        async with httpx.AsyncClient(timeout=_API_TIMEOUT) as client:
            if report_id:
                response = await client.patch(f"{url}/{report_id}", json=payload)
            else:
                response = await client.post(url, json=payload)
    except httpx.HTTPError as exc:
        logger.error("调用渗透测试管理接口失败: %s", exc)
        return {"error": f"调用管理接口失败（后端服务是否已启动？{settings.backend_api_url}）: {exc}"}

    if response.status_code >= 400:
        return {
            "error": f"管理接口返回错误 HTTP {response.status_code}: {_extract_error(response)}"
        }

    data = response.json().get("data", {})
    return {
        "success": True,
        "message": "渗透测试报告已保存到平台，可在前端'渗透测试'页面查看",
        "id": data.get("id"),
        "identifier": data.get("identifier"),
        "title": data.get("title"),
        "total_vulnerabilities": data.get("total_vulnerabilities"),
    }


@tool
async def list_pentest_reports(
    project_identifier: str,
    search: Optional[str] = None,
    status: Optional[str] = None,
    page: int = 1,
    page_size: int = 20,
) -> dict:
    """
    查询项目中已保存的渗透测试报告列表（调用渗透测试管理接口）。

    用于在生成新报告前检查目标是否已有历史报告（决定新建还是更新），
    或回答用户关于历史测试情况的问题。

    Args:
        project_identifier: 项目标识符（从运行时上下文获取）
        search: 搜索关键词（标题/目标/标识符）
        status: 状态过滤: in_progress/completed/archived
        page: 页码，从 1 开始
        page_size: 每页数量

    Returns:
        dict: {items: [{id, identifier, title, target, risk_level, status,
               total_vulnerabilities, created_at, ...}], total}；失败时包含 error 字段
    """
    url = f"{_api_base()}/projects/{project_identifier}/pentests"
    params = {"p": page, "page_size": page_size}
    if search:
        params["search"] = search
    if status:
        params["status"] = status

    try:
        async with httpx.AsyncClient(timeout=_API_TIMEOUT) as client:
            response = await client.get(url, params=params)
    except httpx.HTTPError as exc:
        logger.error("查询渗透测试报告列表失败: %s", exc)
        return {"error": f"调用管理接口失败（后端服务是否已启动？{settings.backend_api_url}）: {exc}"}

    if response.status_code >= 400:
        return {
            "error": f"管理接口返回错误 HTTP {response.status_code}: {_extract_error(response)}"
        }

    return response.json().get("data", {"items": [], "total": 0})


def get_pentest_tools() -> list:
    """获取渗透测试报告管理工具列表"""
    return [save_pentest_report, list_pentest_reports]
