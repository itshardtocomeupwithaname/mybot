"""Anthropic 客户端构造。"""

from __future__ import annotations

import os

from anthropic import Anthropic

from mybot.config import Settings


def create_client(settings: Settings) -> Anthropic:
    base_url = settings.anthropic_base_url
    # 这里删除 ANTHROPIC_AUTH_TOKEN 的目的是，因为如果指定了 base_url（即自定义代理或私有部署），
    # SDK 启动时会优先读取环境变量 ANTHROPIC_AUTH_TOKEN。但我们其实希望始终传递 settings.anthropic_api_key，
    # 并避免不小心读到系统环境变量的 KEY（可能不匹配 agent 指定的 base_url 或部署）。
    # 所以，手动删除这个环境变量，确保后续 SDK 只能用我们传的 api_key 实例化客户端。
    if base_url:
        os.environ.pop("ANTHROPIC_AUTH_TOKEN", None)
    # 参数 kwargs 是一个字典，用于传递给 Anthropic 客户端的初始化参数
    # 这里设置 api_key 为 settings.anthropic_api_key，即从配置文件中读取的 API 密钥
    kwargs: dict = {"api_key": settings.anthropic_api_key}
    if base_url:
        # 如果 base_url 不为空，则设置 base_url 为 base_url
        kwargs["base_url"] = base_url
    # 使用 Anthropic 类初始化客户端，并返回客户端实例
    # **kwargs 表示将 kwargs 字典中的所有键值对作为关键字参数传递给 Anthropic 类
    # 这样就创建了一个 Anthropic 客户端实例，并返回该实例
    # 返回的实例可以用于调用 Anthropic 的 API 方法，如 messages.create 等
    return Anthropic(**kwargs)
