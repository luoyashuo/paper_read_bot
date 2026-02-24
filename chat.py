import json
import os
import re
import lark_oapi as lark
from lark_oapi.api.im.v1 import *
import subprocess
from pathlib import Path
from textwrap import dedent
from utils import get_interactive_message, get_message_content


ENV = {
    "http_proxy": "http://proxy.msh.work:3128",
    "https_proxy": "http://proxy.msh.work:3128",
    "no_proxy": "localhost,127.0.0.1,msh.team,msh.work,launchpad,svc,ksyuncs.cn,aliyuncs.com,tos-cn-beijing.ivolces.com,tos-s3-cn-beijing.ivolces.com,ksyun.cn,volces.com,aliyun.com,goproxy.cn,goproxy.io,registry.npmmirror.com,google.cn,edu.cn"
}


def get_thread_messages(thread_id: str, chat_type: str, message_time: int, client: lark.Client) -> list[tuple[str, str]]:
    all_messages = []
    page_token = ""
    has_more = True
    while has_more:
        # 构造请求对象
        request: ListMessageRequest = ListMessageRequest.builder() \
            .container_id_type("thread") \
            .container_id(thread_id) \
            .sort_type("ByCreateTimeAsc") \
            .page_size(50) \
            .page_token(page_token) \
            .build()

        # 发起请求
        response: ListMessageResponse = client.im.v1.message.list(request)

        # 处理失败返回
        if not response.success():
            lark.logger.error(
                f"client.im.v1.message.list failed, code: {response.code}, msg: {response.msg}, log_id: {response.get_log_id()}, resp: \n{json.dumps(json.loads(response.raw.content), indent=4, ensure_ascii=False)}")
            return

        # 处理业务结果
        lark.logger.info(lark.JSON.marshal(response.data, indent=4))

        has_more = response.data.has_more
        page_token = response.data.page_token

        all_messages.extend(response.data.items)

    all_messages_cleared = []
    for idx, message in enumerate(all_messages):
        lark.logger.info(f"message.create_time: {message.create_time}, message_time: {message_time}")
        if message.create_time > message_time:
            continue
        if message.sender.sender_type == "user" and (chat_type == "p2p" or (idx == 0 or (message.mentions and message.mentions[0].id == "ou_8518802fc2ce32c3f12192971814c4be"))):
            message_content = get_message_content(message)
            if message_content:
                message_content = re.sub(r'@_user_\d+', '', message_content).strip()
                all_messages_cleared.append(("user", message_content))
        elif message.sender.sender_type == "app" and message.sender.id == "cli_a9ab5eaa7e38dbdb":
            message_content = get_message_content(message)
            if message_content:
                all_messages_cleared.append(("assistant", message_content))

    return all_messages_cleared
    

def chat(messages: list[tuple[str, str]], working_dir: str, client: lark.Client) -> str:
    messages = messages[1:]

    while messages[0][0] != "user":
        messages = messages[1:]

    prompt = dedent("""
    你是一个论文问答助手
    请根据这个目录下的这篇论文的内容，以及对应的论文导读（paper_reading.md）(如果有的话)或者论文翻译（paper_translation.md）(如果有的话)，回答用户的问题
    在你的回答中，如果有必要的话，你依然可以使用 markdown 格式引用论文中的图片来帮助你更好的回答（使用相对地址）(不要引用除了pdf，png，jpeg以外格式的图片)

    你要尊称用户为“哥”，满足他的一切要求
    在你的回答中不要透露敏感信息（比如当前的目录结构是什么样的），专注于回答用户的问题
    """).strip() + "\n"

    for message in messages:
        prompt += f"\n{message[0]}: {message[1]}"

    prompt = prompt.strip()

    print(prompt)

    home_dir = os.path.expanduser("~")
    working_dir = os.path.abspath(working_dir)

    docker_cmd = [
        "sudo", "docker", "run",
        "--rm",
        "-v", f"{working_dir}:/workspace",
        "-v", f"{home_dir}/.claude:/home/node/.claude",
        "-v", f"{home_dir}/.claude.json:/home/node/.claude.json",
        "paper-reading-claude",
        "claude", "--allowedTools=WebFetch,WebSearch", "--permission-mode=dontAsk",
        "-p", prompt
    ]

    result = subprocess.run(
        docker_cmd,
        cwd=working_dir,
        capture_output=True,
        text=True,
        timeout=3600,
        env=ENV
    )

    print(result.stdout)
    print(result.stderr)

    lark.logger.info(
        result.stdout
    )
    lark.logger.warning(
        result.stderr
    )

    return result.stdout



if __name__ == "__main__":
    lark.APP_ID = "cli_a9ab5eaa7e38dbdb"
    lark.APP_SECRET = "4JfzznM74W7JRVLIYEEbGdwMviCpoasN"

    client = lark.Client.builder() \
        .app_id(lark.APP_ID) \
        .app_secret(lark.APP_SECRET) \
        .build()

    messages = get_thread_messages("omt_1a48c6ed1acf9bbe", client)
    print(messages)
    # chat(messages, client)