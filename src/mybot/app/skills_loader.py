"""Discover bundled and workspace skills; XML summary for system prompt; sync bundled into workdir."""

from __future__ import annotations

import re
import shutil
from pathlib import Path

SKILL_FILENAME = "SKILL.md"
BUNDLED_SKILLS_DIR = Path(__file__).resolve().parent.parent / "bundled_skills"


def _escape_xml(s: str) -> str:
    """
    将字符串中的特殊字符转义为 XML 安全格式。
    - & 替换为 &amp;
    - < 替换为 &lt;
    - > 替换为 &gt;
    用于防止 XML 注入或格式问题。
    """
    return (
        s.replace("&", "&amp;")   # 先替换 &，避免后续 <、> 转义时重复转义
        .replace("<", "&lt;")     # 替换左尖括号
        .replace(">", "&gt;")     # 替换右尖括号
    )


def _parse_frontmatter(raw: str) -> tuple[dict[str, str], str]:
    """
    拆分（可选的）YAML 风格 frontmatter（第一个 --- 块）和正文内容。
    返回 (frontmatter 字典, 正文字符串)。
    """
    if not raw.startswith("---"):  # 如果不是以 --- 开头，则没有 frontmatter
        return {}, raw
    # 用正则查找第一个 --- ... --- 块，捕获其中内容
    m = re.match(r"^---\n(.*?)\n---\n", raw, re.DOTALL)
    if not m:
        return {}, raw  # 未匹配上 frontmatter，就直接返回原始内容
    fm = m.group(1)  # frontmatter 部分内容
    body = raw[m.end() :]  # 正文内容，从 frontmatter 结尾的下标开始向后
    meta: dict[str, str] = {}
    for line in fm.split("\n"):  # 逐行解析 frontmatter
        if ":" in line:
            k, v = line.split(":", 1)  # 只分割第一个冒号，避免 value 里还有冒号
            meta[k.strip()] = v.strip().strip('"\'')  # 去除空白和头尾的引号
    return meta, body  # 返回元信息字典和正文


def _description_from_skill(raw: str) -> str:
    """
    从原始 SKILL.md 内容中提取描述信息（优先 frontmatter 的 description 字段，否则用正文首行）。
    优先顺序：
    1. 若 frontmatter (YAML 格式头部) 中有 description 字段，则直接返回其内容。
    2. 否则，查找正文部分第一个非空行，并返回前 500 个字符作为描述。
    3. 若未找到描述，返回空字符串。
    """
    meta, body = _parse_frontmatter(raw)
    if meta.get("description"):
        return meta["description"]
    for line in body.strip().splitlines():
        t = line.strip()
        if t:
            return t[:500]
    return ""


def _requires_bins_satisfied(meta: dict[str, str]) -> bool:
    """
    检查 SKILL frontmatter 的 requires_bins 字段要求的所有二进制工具是否都已在系统 PATH 可用。
    - 若 requires_bins 未设置或为空，认为没有依赖，直接返回 True。
    - 否则，将其按逗号、空格等分隔，逐个二进制用 shutil.which 检查是否存在，全部找到才返回 True。
    """
    req = (meta.get("requires_bins") or "").strip()
    if not req:
        return True
    bins = [p for p in re.split(r"[\s,]+", req) if p.strip()]
    return all(shutil.which(b) for b in bins)


def _scan_skill_dirs(root: Path) -> dict[str, Path]:
    """
    name -> directory containing SKILL.md
    遍历 root 目录下的所有子目录，查找包含 SKILL.md 文件的目录，
    返回 {技能目录名: 技能目录路径} 的字典。
    """
    out: dict[str, Path] = {}
    if not root.is_dir():
        return out  # 如果根目录不存在，直接返回空字典
    for d in sorted(root.iterdir(), key=lambda x: x.name.lower()):
        # 遍历根目录下所有子项，按名称排序（忽略大小写）
        if d.is_dir() and (d / SKILL_FILENAME).is_file():
            # 仅当 d 是目录且包含 SKILL.md 文件时，才加入结果字典
            out[d.name] = d
    return out  # 返回技能名到路径的映射


def list_skill_entries(workdir: Path) -> list[tuple[str, Path]]:
    """
    Merged skill name -> skill directory.
    Workspace ``workdir/skills/<name>`` overrides bundled with the same name.
    合并技能名称到技能目录的映射。
    工作区 ``workdir/skills/<name>`` 会覆盖同名的内置技能。
    """
    ws_root = workdir / "skills"  # 工作区技能根目录
    bundled = _scan_skill_dirs(BUNDLED_SKILLS_DIR)  # 扫描内置（捆绑）技能目录，返回 {技能名: 路径}
    local = _scan_skill_dirs(ws_root)  # 扫描工作区本地技能目录，返回 {技能名: 路径}
    names = sorted(set(bundled) | set(local), key=str.lower)  # 合并所有技能名称，去重并按名称排序（忽略大小写）
    result: list[tuple[str, Path]] = []
    for name in names:
        if name in local:
            # 如果本地(workdir)有该技能名，则优先使用本地技能
            result.append((name, local[name]))
        elif name in bundled:
            # 否则使用内置捆绑的技能
            result.append((name, bundled[name]))
    return result  # 返回 [(技能名, 路径)] 的列表


def build_skills_summary(workdir: Path) -> str:
    """
    生成拼进 system prompt 的「技能索引」XML 字符串。

    作用：
      - 让模型在上下文中看到有哪些技能、一句摘要、是否可用，以及用 read_file 读哪个路径。
      - 不写整份 SKILL 正文，避免撑爆 token；正文由模型按需 read_file。

    每个 <skill> 含义：
      - ``<name>``：技能目录名（与 ``workdir/skills/<name>`` 对应）。
      - ``<description>``：来自 SKILL.md 的 frontmatter ``description:`` 或正文首行（已 XML 转义）。
      - ``<location>``：**固定**为相对工作区的 ``skills/<name>/SKILL.md``（与 bash/read_file 沙箱一致）。
      - ``available``：frontmatter 中 ``requires_bins`` 所列 CLI 是否均在 PATH 中；否则为 false，
        配合提示词里 apt/brew 的说明。

    返回：多行 XML；若无任何有效技能（或全部读盘失败）则返回空串。
    """
    # 已合并工作区 + 内置来源，同名以工作区为准；每项是 (技能名, 实际磁盘上的技能目录)
    entries = list_skill_entries(workdir)
    if not entries:
        return ""

    lines = ["<skills>"]
    for name, skill_dir in entries:
        path = skill_dir / SKILL_FILENAME
        try:
            raw = path.read_text(encoding="utf-8")
        except OSError:
            # 目录在列表中但文件不可读时跳过，避免整段索引失败
            continue
        meta, _ = _parse_frontmatter(raw)
        # 描述与 requires_bins 均来自 frontmatter + 正文；再放入 XML 需转义 & < >
        desc = _escape_xml(_description_from_skill(raw))
        available = _requires_bins_satisfied(meta)
        # 统一写沙箱相对路径，便于模型直接传给 read_file（与工作区根一致）
        loc = f"skills/{name}/SKILL.md"

        lines.append(f'  <skill available="{str(available).lower()}">')
        lines.append(f"    <name>{_escape_xml(name)}</name>")
        lines.append(f"    <description>{desc}</description>")
        lines.append(f"    <location>{_escape_xml(loc)}</location>")
        lines.append("  </skill>")
    lines.append("</skills>")

    # 仅有 <skills></skills> 无子节点时表示没有可展示项，视为空摘要
    if len(lines) <= 2:
        return ""
    return "\n".join(lines)


def sync_bundled_into_workspace(workdir: Path) -> None:
    """
    将包内 bundled_skills 下的技能目录复制到工作区 workdir/skills。

    仅当 workdir 下尚不存在同名目录时才复制，**从不覆盖**用户已有技能。
    这样模型始终可用 read_file 读取 skills/<name>/SKILL.md（路径落在沙箱内）。
    """
    # 未随包带上 bundled_skills 时直接返回，无副作用
    if not BUNDLED_SKILLS_DIR.is_dir():
        return
    dest_root = workdir / "skills"
    dest_root.mkdir(parents=True, exist_ok=True)
    # 按目录名排序，顺序稳定、输出可预期
    for src in sorted(BUNDLED_SKILLS_DIR.iterdir(), key=lambda x: x.name.lower()):
        # 只处理「目录 + 内含 SKILL.md」的合法技能包
        if not src.is_dir() or not (src / SKILL_FILENAME).is_file():
            continue
        dest = dest_root / src.name
        # 用户已在工作区自建过同名技能时跳过，避免冲掉对方内容
        if dest.exists():
            continue
        shutil.copytree(src, dest)
