#!/usr/bin/env python3
"""构建不含站外分发与付费引导的 OpenCoder Lite 安装包。"""

import argparse
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import zipfile

from build_lite_package import ARC_ROOT, ROOT, current_version, public_files


OPENCODER_BANNED_PHRASES = (
    "ClawHub", "clawhub", "SkillHub", "SkillPay", "腾讯 Skill", "支付宝",
    "付费版", "专业版", "付费订阅", "装付费", "购买付费",
    "hekouwang-writer-skill", "huiyonghkw.github.io",
    "github.com/huiyonghkw/hekouwang-writer-lite-skill",
)

OPENCODER_README = """# 会勇禾口王 · 写作技能（免费版）

把话说清楚的中文写作质控 Skill：文档写作、修订、只检查不改写与去 AI 味。包含 4 个纯 Python 标准库检查器和 8 份写作参考，许可是 MIT-0。

## 安装

在 OpenCoder 扩展中心安装本技能。运行检查器只需要 Python 3，不需要 API key 或第三方 Python 包。

## 快速开始

安装后直接对 Agent 说：

- 「根据这些素材写一份项目汇报。」
- 「修订这篇文章，保留数字、事实和我的原意，列出改动。」
- 「只检查，不要改写，也不要覆盖文件。」
- 「把这篇文章去 AI 味，保留信息密度。」

也可以直接运行检查器。把 `<skill>` 换成本技能的安装目录：

```bash
python3 <skill>/scripts/sawdust_scan.py 文档.md
python3 <skill>/scripts/sentence_load.py 文档.md
python3 <skill>/scripts/rhythm_scan.py 文档.md
python3 <skill>/scripts/doc_lint.py 文档.md
```

四个检查器都支持 stdin 和 `--json`，只报告，不修改文档：

```bash
cat 文档.md | python3 <skill>/scripts/doc_lint.py --json
```

`doc_lint` 发现硬错误时退出码为 1；其余三个检查器是 advisory，检查完成时退出码为 0。

## 三条铁律

1. **出处**：政策、数字、专名要有来源；查不到就标「暂无出处，建议核实」。
2. **模态**：「可能、约、待核实」原样保留，不把不确定改成确定。
3. **修订**：只调表达和结构，保留事实与意图；改动可列出、可回退。

完整路由和交付规则见 [`SKILL.md`](SKILL.md)，可跟跑案例见 [`examples/README.md`](examples/README.md)。

## 适用与边界

适合：方案、报告、说明、办事材料、家庭文档、邮件、汇报，以及有素材文章的结构化写作、修订和体检。

不适合：无素材营销文案、诗歌、小说、英文写作；不替代事实核查或合规审查。本包不附数字对账、出处卡和场景包，无法可靠处理的部分会明确说明限制，不硬凑结论。

本地脚本不联网、不上传正文，不读取或写入 Agent 配置。

## 变更与许可

- [`CHANGELOG.md`](CHANGELOG.md)：版本变更。
- [`LICENSE`](LICENSE)：MIT-0，可用、可改、可商用、可再分发。
"""


def replace_once(text, old, new, rel):
    count = text.count(old)
    if count != 1:
        raise ValueError(f"{rel} 的待替换内容出现 {count} 次，无法安全构建")
    return text.replace(old, new, 1)


def skill_content():
    text = (ROOT / "SKILL.md").read_text(encoding="utf-8")
    replacements = (
        (
            'description: "免费版中文写作质控：把话说清楚。文档写作、修订、体检与去 AI 味；出处/模态/修订三铁律；四个纯标准库检查器只报告不改写。何时用：要把素材写清楚、改稿，或说「去 AI 味」。写长文与进阶检查属付费版 hekouwang-writer-skill。不用于无素材的营销文案、诗歌、小说。"',
            'description: "中文写作质控：把话说清楚。文档写作、修订、体检与去 AI 味；出处/模态/修订三铁律；四个纯标准库检查器只报告不改写。适用于把素材写清楚、改稿或去除文章 AI 味。不用于无素材营销文案、诗歌、小说。"',
        ),
        (
            "  summary: 把话说清楚：结构、句子、去 AI 味；四检查器只报告不改写。写长文与进阶检查在付费版。",
            "  summary: 把话说清楚：结构、句子、去 AI 味；四检查器只报告不改写。",
        ),
        (
            "> **本版**：表达层（结构、句子、去 AI 味）；验算与证据等进阶能力见第七节。",
            "> **本版**：表达层（结构、句子、去 AI 味）与文档体检。",
        ),
        (
            "| 复杂（付费） | 表内数字 / 多来源冲突 / 重大决策 | — | 见下方「升版」；装付费版复杂档 |",
            "| 复杂 | 表内数字 / 多来源冲突 / 重大决策 | 按常规流程检查 | 无法可靠处理时说明限制，不硬凑结论 |",
        ),
        (
            "免费版不附场景包。迁移计划、表内数字、多来源、长文等任务按下方「升版」处理；普通文档仍走 WRITE 五步与四个检查器。",
            "本包不附场景包。迁移计划、表内数字、多来源、长文等任务仍须遵守出处、模态和修订铁律；无法可靠处理的部分明确标注限制。普通文档走 WRITE 五步与四个检查器。",
        ),
        ("## 七、边界与付费版", "## 七、边界"),
    )
    for old, new in replacements:
        text = replace_once(text, old, new, "SKILL.md")
    text, homepage_count = re.subn(
        r"(?m)^\s*homepage: https://huiyonghkw\.github\.io/hekouwang-writer-lite-skill/\n",
        "",
        text,
    )
    if homepage_count != 2:
        raise ValueError(f"SKILL.md 的主页声明数量为 {homepage_count}，预期 2")
    text, count = re.subn(
        r"\n<!-- lite-only -->\n.*?<!-- /lite-only -->\n",
        "\n",
        text,
        flags=re.DOTALL,
    )
    if count != 3:
        raise ValueError(f"SKILL.md 的 Lite 专属段落数量为 {count}，预期 3")
    return text


def meta_content():
    data = json.loads((ROOT / "_meta.json").read_text(encoding="utf-8"))
    data["description"] = "中文写作质控：文档写作、修订、只检查与去 AI 味；四个纯标准库检查器只报告不改写，本地运行，不上传正文。"
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def transformed_text(rel, text):
    if rel.startswith("scripts/"):
        text = replace_once(text, "hekouwang-writer-skill", "hekouwang-writer-lite-skill", rel)
    replacements = {
        "references/write-flow.md": (
            (
                "执行型方案（迁移、规范落地、开发计划）另见付费版 `pack-execution-plan.md`；免费版至少遵守上表「方案」行。",
                "执行型方案（迁移、规范落地、开发计划）至少遵守上表「方案」行；本包未附单独的执行计划参考。",
            ),
            (
                "；完整证据三分与出处卡见付费版 `evidence-and-delivery.md`。",
                "；素材没有依据时明确标注，不补造出处。",
            ),
            (
                "；付费版同见 `evidence-and-delivery.md` 一d 节，免费版按上句自检即可。",
                "；按上句逐项自检。",
            ),
            ("（调研体禁止，见付费版 `doc-research-report.md`）", "（调研体禁止）"),
        ),
        "references/blind-read.md": (
            ("；有付费版 `article-writing.md` 时按第一节", ""),
            ("；有 `article-writing.md` 时按第一b节", ""),
            ("；有 `article-writing.md` 时按第四b节", ""),
        ),
        "examples/article-from-research.md": (
            (
                "> **边界**：完整「从研究包写正文」能力与 `article-writing` 等参考在**付费版**。免费包本文仅作**流程示意**（核心判断、数字标签、盲读），不要求也不提供付费脚本／付费参考。",
                "> **边界**：本文仅作**流程示意**（核心判断、数字标签、盲读）。研究材料须先核实来源；本例不替代事实研究，也不附研究写作专用参考。",
            ),
        ),
        "examples/README.md": (
            ("流程示意；完整写正文见付费版", "流程示意；先核实研究材料"),
            ("| 脱敏调研报告（`research-report-sample-redacted.md`） | 多来源材料→七节骨架 + 证据对账表 | 文档写作 | 流程演示；付费示例，源在 `edition/examples/`，随付费包分发 |\n", ""),
            ("| PRD / 规格书（`prd-spec-sample.md`） | 必答问题→可判定验收口径 | 文档写作 | 流程演示；付费示例，源在 `edition/examples/`，随付费包分发 |\n", ""),
            ("| 会议纪要可信层（`meeting-notes-trust.md`） | 行动项 + 证据与模态标注 | 文档写作 | 流程演示；付费示例，源在 `edition/examples/`，随付费包分发 |\n", ""),
        ),
    }
    for old, new in replacements.get(rel, ()):
        text = replace_once(text, old, new, rel)
    return text


def content_for(rel):
    if rel == "SKILL.md":
        return skill_content().encode("utf-8")
    if rel == "README.md":
        return OPENCODER_README.encode("utf-8")
    if rel == "CHANGELOG.md":
        return (
            "# 版本记录\n\n"
            f"## v{current_version()}\n\n"
            "- 修复文档表格、软换行长句、波浪围栏与重复计数等检查边界。\n"
            "- 清理编造型示例，统一盲读与交付口径。\n"
            "- 本包只包含本地免费能力，不含站外分发或购买引导。\n"
        ).encode("utf-8")
    if rel == "_meta.json":
        return meta_content().encode("utf-8")
    text = (ROOT / rel).read_text(encoding="utf-8")
    return transformed_text(rel, text).encode("utf-8")


def verify_zip(path):
    files = public_files()
    expected = {f"{ARC_ROOT}/{rel}" for rel in files}
    with zipfile.ZipFile(path) as zf:
        actual = set(zf.namelist())
        if actual != expected:
            raise ValueError(f"包内清单不一致: extra={sorted(actual - expected)}, missing={sorted(expected - actual)}")
        if zf.testzip() is not None:
            raise ValueError("zip CRC 校验失败")
        meta = json.loads(zf.read(f"{ARC_ROOT}/_meta.json").decode("utf-8"))
        if str(meta.get("version")) != current_version():
            raise ValueError("包内版本不一致")
        for name in sorted(actual):
            if not name.endswith((".md", ".json", ".py")):
                continue
            text = zf.read(name).decode("utf-8")
            for phrase in OPENCODER_BANNED_PHRASES:
                if phrase in text:
                    raise ValueError(f"OpenCoder 禁用引导残留：{name}: {phrase}")
        skill = zf.read(f"{ARC_ROOT}/SKILL.md").decode("utf-8")
        if "## 七、边界" not in skill or "本包不附场景包" not in skill:
            raise ValueError("OpenCoder SKILL.md 的自包含边界缺失")


def build_zip(out):
    files = public_files()
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(prefix=out.name + ".", suffix=".tmp", dir=out.parent, delete=False) as fh:
        tmp = Path(fh.name)
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zf:
            for rel in files:
                info = zipfile.ZipInfo(f"{ARC_ROOT}/{rel}", (1980, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o100644 << 16
                zf.writestr(info, content_for(rel))
        verify_zip(tmp)
        os.replace(tmp, out)
    finally:
        if tmp.exists():
            tmp.unlink()
    return files


def selftest():
    dist = ROOT / "dist"
    dist.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="opencoder-selftest-", dir=dist) as tmp:
        out = Path(tmp) / "opencoder.zip"
        files = build_zip(out)
        assert len(files) == 28
        with zipfile.ZipFile(out) as zf:
            skill = zf.read(f"{ARC_ROOT}/SKILL.md").decode("utf-8")
            assert "复杂 | 表内数字" in skill
            assert "homepage:" not in skill
            assert len([rel for rel in files if rel.startswith("scripts/")]) == 4
            assert len([rel for rel in files if rel.startswith("references/")]) == 8
        second = Path(tmp) / "second.zip"
        build_zip(second)
        assert out.read_bytes() == second.read_bytes()
        race = Path(tmp) / "race.zip"
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(lambda _: build_zip(race), range(2)))
        verify_zip(race)
        assert not list(Path(tmp).glob("*.tmp"))
    print("selftest: 全部通过（28 文件、站外与付费引导清零、自包含边界、并发构建隔离）")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="构建 OpenCoder Lite 净化安装包")
    parser.add_argument("--out", help="输出 zip，默认 dist/opencoder/<name>-<version>-opencoder.zip")
    parser.add_argument("--force", action="store_true", help="允许覆盖未发布的同名候选包")
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args(argv)
    if args.selftest:
        return selftest()

    version = current_version()
    out = Path(args.out) if args.out else ROOT / "dist" / "opencoder" / f"hekouwang-writer-lite-skill-{version}-opencoder.zip"
    if not out.is_absolute():
        out = (Path.cwd() / out).resolve()
    if out.exists() and not args.force:
        print(f"输出已存在：{out}；确认未发布且确需覆盖时加 --force", file=sys.stderr)
        return 2
    try:
        files = build_zip(out)
    except (OSError, ValueError) as exc:
        print(f"构建失败：{exc}", file=sys.stderr)
        return 1
    digest = hashlib.sha256(out.read_bytes()).hexdigest()
    print(f"打包完成：{out}")
    print(f"包内 {len(files)} 个文件，版本 {version}；站外分发与付费引导检查通过")
    print(f"SHA256：{digest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
