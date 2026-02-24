from textwrap import dedent
import subprocess
import os
from pathlib import Path
import lark_oapi as lark


def cc(working_dir: str) -> str:
    prompt = dedent("""
    请根据目录下这篇文章的内容，帮我写一个 markdown 文档介绍一下这篇文章

    要求：
    - 要求图文并茂，你应该使用论文中的图片来更好的向我介绍（使用相对地址）(不要引用pdf，png，jpeg以外格式的图片)
    - 使用中文（除了专业术语）
    - 对于论文中的公式，你应该保证公式能够在飞书文档中正确显示（KaTeX 公式引擎）**特别注意：为了避免解析错误，公式中严禁直接使用 `<` 符号，必须全部替换为 `\lt`（例如将 `_{<t}` 写为 `_{\lt t}`）。**
    - 你对文章的讲解应该是详实的
    - 我的智商有点低，所以请用通俗易懂的语言讲解
    - 如果可以的话，在最后给出伪代码实现
    - 保证你输出的文档是typora格式兼容的（比如粗体标记的前后需要添加一个空格）
    - 保证文档的完整性和渲染质量

    一定要将 markdown 文档保存到当前目录下，文件名称为 "paper_reading.md"
    """).strip()

    home_dir = os.path.expanduser("~")
    working_dir = os.path.abspath(working_dir)

    docker_cmd = [
        "sudo", "docker", "run",
        "--rm",
        "-v", f"{working_dir}:/workspace",
        "-v", f"{home_dir}/.claude:/home/node/.claude",
        "-v", f"{home_dir}/.claude.json:/home/node/.claude.json",
        "paper-reading-claude",
        "claude", "--dangerously-skip-permissions",
        "-p", prompt
    ]

    result = subprocess.run(
        docker_cmd,
        cwd=working_dir,
        capture_output=True,
        text=True,
        timeout=3600,
    )

    print(result.stdout)
    print(result.stderr)

    lark.logger.info(
        result.stdout
    )
    lark.logger.warning(
        result.stderr
    )

    markdown_file = Path(working_dir) / "paper_reading.md"

    with open(markdown_file, 'r', encoding='utf-8') as f:
        content = f.read()

    return content


def cc_translate(working_dir: str) -> str:
    prompt = dedent("""
    请将目录下的这篇文章全文翻译成中文，写成一个 markdown 文档

    要求：
    - 要求图文并茂，翻译的时候应该保留论文中的图片（使用相对地址）(不要引用除了pdf，png，jpeg以外格式的图片)
    - 使用中文（除了专业术语）
    - 对于论文中的公式，你应该保证公式能够在飞书文档中正确显示（KaTeX 公式引擎） **特别注意：为了避免解析错误，公式中严禁直接使用 `<` 符号，必须全部替换为 `\lt`（例如将 `_{<t}` 写为 `_{\lt t}`）。**
    - 不要改变原文的结构和内容，不要添加任何解释和评论，忠于原文，你的任务只是全文翻译
    - 对于附录部分，你可以节选一些重要的内容翻译，不需要全部翻译
    - 保证你输出的文档是typora格式兼容的（比如粗体标记的前后需要添加一个空格）
    - 如果你在写入 markdown 的时候没法一次性写完，你可以分多次写完，但是一定要保证文档的完整性和渲染质量

    一定要将 markdown 文档保存到当前目录下，文件名称为 "paper_translation.md"
    """).strip()

    home_dir = os.path.expanduser("~")
    working_dir = os.path.abspath(working_dir)

    docker_cmd = [
        "sudo", "docker", "run",
        "--rm",
        "-v", f"{working_dir}:/workspace",
        "-v", f"{home_dir}/.claude:/home/node/.claude",
        "-v", f"{home_dir}/.claude.json:/home/node/.claude.json",
        "paper-reading-claude",
        "claude", "--dangerously-skip-permissions",
        "-p", prompt
    ]

    result = subprocess.run(
        docker_cmd,
        cwd=working_dir,
        capture_output=True,
        text=True,
        timeout=3600,
    )

    print(result.stdout)
    print(result.stderr)

    lark.logger.info(
        result.stdout
    )
    lark.logger.warning(
        result.stderr
    )

    markdown_file = Path(working_dir) / "paper_translation.md"

    with open(markdown_file, 'r', encoding='utf-8') as f:
        content = f.read()

    return content


if __name__ == "__main__":
    # 测试
    test_dir = "/mnt/moonfs/dulingxiao-m4/read_papers/arxiv_papers/2507.18576"
    result = cc(test_dir)
    print(f"生成的内容预览:\n{result[:500]}...")
