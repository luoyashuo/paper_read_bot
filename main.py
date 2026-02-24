import lark_oapi as lark
from lark_oapi.api.im.v1 import *
from lark_oapi.event.callback.model.p2_url_preview_get import P2URLPreviewGet, P2URLPreviewGetResponse
import json
from pdf2image import convert_from_path
import re
import os
from cc import cc, cc_translate
from chat import chat, get_thread_messages
from utils import create_feishu_document, send_text_message, get_all_docs, send_card_message, get_all_translations, compress_png, set_interactive_message, get_message_content, is_thread_first_message
from arxiv import get_arxiv_title, download_arxiv_src
from concurrent.futures import ThreadPoolExecutor, Future
import threading
import datetime
from pathlib import Path
import time

lock = threading.Lock()


lark.APP_ID = ""
lark.APP_SECRET = ""

permitted_groups = ["oc_cb5faa27b9ded621fe71b9f90df908f5", "oc_8d8e6d78cae3381ab81168722e84fe2d"]

processed_event_ids = set()

paper_reading_thread_pool = ThreadPoolExecutor(max_workers=1)
paper_translation_thread_pool = ThreadPoolExecutor(max_workers=1)
thread_pool = ThreadPoolExecutor(max_workers=20)

# 注册接收消息事件，处理接收到的消息。
# Register event handler to handle received messages.
# https://open.feishu.cn/document/uAjLw4CM/ukTMukTMukTM/reference/im-v1/message/events/receive
def do_p2_im_message_receive_v1(data: P2ImMessageReceiveV1) -> None:

    def react_with_emoji(emoji_type: str = "Get"):
        # 构造请求对象
        request: CreateMessageReactionRequest = CreateMessageReactionRequest.builder() \
            .message_id(message_id) \
            .request_body(CreateMessageReactionRequestBody.builder()
                .reaction_type(Emoji.builder()
                    .emoji_type(emoji_type)
                    .build())
                .build()) \
            .build()

        # 发起请求
        response: CreateMessageReactionResponse = client.im.v1.message_reaction.create(request)

        # 处理失败返回
        if not response.success():
            lark.logger.error(
                f"client.im.v1.message_reaction.create failed, code: {response.code}, msg: {response.msg}, log_id: {response.get_log_id()}, resp: \n{json.dumps(json.loads(response.raw.content), indent=4, ensure_ascii=False)}")
            return

        # 处理业务结果
        lark.logger.info(lark.JSON.marshal(response.data, indent=4))

    def submit_with_retry(executor: ThreadPoolExecutor, job_func: Callable, max_retries: int = 3) -> None:
        def retry_wrapper():
            for i in range(max_retries):
                try:
                    return job_func()
                except Exception as e:
                    if i >= max_retries - 1:
                        import traceback
                        lark.logger.error(traceback.format_exc())
                        if not silent_mode:
                            send_text_message(data.event.message.chat_type, data.event.message.message_id, f"哥 我炸了: {str(e)}", client)
                        else:
                            react_with_emoji("SKULL")
                    else:
                        import traceback
                        lark.logger.error(traceback.format_exc())
                        if not silent_mode:
                            send_text_message(data.event.message.chat_type, data.event.message.message_id, f"哥 我炸了 我会重试: {str(e)}", client)
                        time.sleep(1)

        return executor.submit(retry_wrapper)

    def process_markdown(markdown_content: str, base_dir: str) -> str:
        def increase_heading_level(match):
            current_level = len(match.group(1))
            level_to_add = min(3, 6 - current_level)
            return '#' * level_to_add + match.group(0)

        def replace_image(match):
            alt_text = match.group(1)
            image_path = os.path.join(base_dir, match.group(2))

            if image_path.endswith(".pdf"):
                images = convert_from_path(image_path, first_page=1, last_page=1, use_cropbox=True)
                image_path = image_path.replace(".pdf", ".png")
                images[0].save(image_path, format="PNG")
            if image_path.endswith(".png"):
                image_path = compress_png(image_path, target_mb=20)
            with open(image_path, 'rb') as f:
                # 构造请求对象
                request: CreateImageRequest = CreateImageRequest.builder() \
                    .request_body(CreateImageRequestBody.builder()
                        .image_type("message")
                        .image(f)
                        .build()) \
                    .build()

                # 发起请求
                response: CreateImageResponse = client.im.v1.image.create(request)

            # 处理失败返回
            if not response.success():
                lark.logger.error(
                    f"client.im.v1.image.create failed, code: {response.code}, msg: {response.msg}, log_id: {response.get_log_id()}, resp: \n{json.dumps(json.loads(response.raw.content), indent=4, ensure_ascii=False)}")
                return

            # 处理业务结果
            lark.logger.info(lark.JSON.marshal(response.data, indent=4))

            image_key = response.data.image_key

            return f'![{alt_text}]({image_key})'

        image_pattern = r'!\[([^\]]*)\]\(([^\)]+)\)'
        processed_content = re.sub(r'^(#{1,6})\s', increase_heading_level, markdown_content, flags=re.MULTILINE)
        processed_content = re.sub(image_pattern, replace_image, processed_content)
        return processed_content

    def paper_reading_job_wrapper():
        with lock:
            document_id = all_docs.get(arxiv_title)
        if document_id:
            send_text_message(chat_type, message_id, f"哥 这篇文章已经有了\nhttps://moonshot.feishu.cn/docx/{document_id}", client)
            return

        if not silent_mode:
            send_text_message(chat_type, message_id, "哥 我现在下论文", client)
        arxiv_src_dir = download_arxiv_src(query_content)

        if not silent_mode:
            send_text_message(chat_type, message_id, "哥 我现在看论文", client)

        res_content = cc(arxiv_src_dir)

        if not silent_mode:
            send_text_message(chat_type, message_id, "哥 我现在写文档", client)

        document_id = create_feishu_document(arxiv_title, res_content, client, arxiv_src_dir)

        summary_content = res_content[:500] + "\n\n...点击查看完整内容..."
        summary_content = process_markdown(summary_content, arxiv_src_dir)

        card_content = {
            "schema": "2.0",
            "card_link": {
                "url": f"https://moonshot.feishu.cn/docx/{document_id}",
            },
            "body": {
                "elements": [
                    {
                    "tag": "markdown",
                    "content": f"{summary_content}",
                    "text_size": "normal",
                    },
                ]
            },
            "header": {
                "title": {
                    "tag": "plain_text",
                    "content": arxiv_title
                },
                "subtitle": {
                    "tag": "plain_text",
                    "content": ""
                },
                "template": "blue",
                "padding": "12px 12px 12px 12px"
            }
        }
        response_message_id = send_card_message(chat_type, message_id, card_content, client)
        set_interactive_message(response_message_id, summary_content)

        with lock:
            all_docs[arxiv_title] = document_id

    def paper_translation_job_wrapper():
        with lock:
            document_id = all_translations.get(arxiv_title)
        if document_id:
            send_text_message(chat_type, message_id, f"哥 这篇翻译已经有了\nhttps://moonshot.feishu.cn/docx/{document_id}", client)
            return

        if not silent_mode:
            send_text_message(chat_type, message_id, "哥 我现在下论文", client)
        arxiv_src_dir = download_arxiv_src(query_content, output_dir="./arxiv_papers_translation")

        if not silent_mode:
            send_text_message(chat_type, message_id, "哥 我现在翻译", client)

        res_content = cc_translate(arxiv_src_dir)

        if not silent_mode:
            send_text_message(chat_type, message_id, "哥 我现在写文档", client)

        document_id = create_feishu_document(arxiv_title, res_content, client, arxiv_src_dir, parent_node="B7oewGKNTiSlALkxi4jcx54Hn4d")

        summary_content = res_content[:500] + "\n\n...点击查看完整内容..."
        summary_content = process_markdown(summary_content, arxiv_src_dir)

        card_content = {
            "schema": "2.0",
            "card_link": {
                "url": f"https://moonshot.feishu.cn/docx/{document_id}",
            },
            "body": {
                "elements": [
                    {
                    "tag": "markdown",
                    "content": f"{summary_content}",
                    "text_size": "normal",
                    },
                ]
            },
            "header": {
                "title": {
                    "tag": "plain_text",
                    "content": "Translation: " + arxiv_title
                },
                "subtitle": {
                    "tag": "plain_text",
                    "content": ""
                },
                "template": "blue",
                "padding": "12px 12px 12px 12px"
            }
        }

        response_message_id = send_card_message(chat_type, message_id, card_content, client)
        set_interactive_message(response_message_id, summary_content)

        with lock:
            all_translations[arxiv_title] = document_id

    def refresh_all_docs_job_wrapper():
        current_docs = get_all_docs(client)
        current_translations = get_all_translations(client)
        with lock:
            all_docs.clear()
            all_docs.update(current_docs)
            all_translations.clear()
            all_translations.update(current_translations)
        send_text_message(chat_type, message_id, f"哥 缓存刷新了, 现在有 {len(all_docs)} 篇文章和 {len(all_translations)} 篇翻译", client)

    def chat_job_wrapper():
        nonlocal query_content, arxiv_title
        
        messages = get_thread_messages(data.event.message.thread_id, chat_type, message_time, client)
        lark.logger.info(messages)
        assert messages[0][0] == "user"
        try:
            arxiv_id_match = re.search(r'(\d{4}\.\d{4,5}(?:v\d+)?)', messages[0][1])
            arxiv_id = arxiv_id_match.group(1)
        except:
            send_text_message(chat_type, message_id, "哥 我暂时只能回答arxiv论文相关话题下的问题", client)
            return

        query_content = messages[0][1]
        arxiv_title = get_arxiv_title(query_content)
        bot_replied = any([k == "assistant" for k, v in messages])
        with lock:
            document_id = all_docs.get(arxiv_title)
        if document_id:
            if not bot_replied:
                send_text_message(chat_type, message_id, f"https://moonshot.feishu.cn/docx/{document_id}", client)
        else:
            send_text_message(chat_type, message_id, "哥 找不到这篇论文的导读 我现在读", client)
            if not silent_mode:
                send_text_message(chat_type, message_id, "哥 排个队", client)
            submit_with_retry(paper_reading_thread_pool, paper_reading_job_wrapper, max_retries=3)
            return
            
        try:
            if "/translate" in messages[0][1]:
                working_dir = Path("./arxiv_papers_translation") / arxiv_id
                assert working_dir.exists()
            else:
                working_dir = Path("./arxiv_papers") / arxiv_id
                assert working_dir.exists()
        except:
            return


        chat_output = chat(messages, working_dir, client)
        chat_output = process_markdown(chat_output, working_dir)
        card_content = {
            "schema": "2.0",
            "body": {
                "elements": [
                    {
                    "tag": "markdown",
                    "content": f"{chat_output}",
                    "text_size": "normal",
                    },
                ]
            }
        }
        response_message_id = send_card_message(chat_type, message_id, card_content, client)
        set_interactive_message(response_message_id, chat_output)

    event_id = data.header.event_id
    if event_id in processed_event_ids:
        return

    event_create_time = float(data.header.create_time) / 1000
    event_create_time = datetime.datetime.fromtimestamp(event_create_time)
    diff_seconds = abs(datetime.datetime.now() - event_create_time).total_seconds()
    if diff_seconds > 5:
        return

    processed_event_ids.add(event_id)

    chat_type = data.event.message.chat_type
    message_id = data.event.message.message_id
    message_time = data.event.message.create_time

    thread_first_message = is_thread_first_message(message_id, data.event.message.thread_id, client)
    mentioned = chat_type == "p2p" or (data.event.message.mentions and data.event.message.mentions[0].id.open_id == "ou_8518802fc2ce32c3f12192971814c4be")
    silent_mode = data.event.message.chat_id in permitted_groups

    if chat_type == "group":
        if data.event.message.chat_id not in permitted_groups and not mentioned:
            return

    query_content = get_message_content(data.event.message)
    if query_content is None:
        return
    query_content = re.sub(r'@_user_\d+', '', query_content).strip()
    arxiv_title = ""  # 初始化 arxiv_title 以便在 chat_job_wrapper 中使用 nonlocal

    lark.logger.info(query_content)

    if query_content == "/refresh":
        react_with_emoji()
        submit_with_retry(thread_pool, refresh_all_docs_job_wrapper, max_retries=1)
    elif thread_first_message and query_content.startswith('/translate') and re.search(r'(\d{4}\.\d{4,5}(?:v\d+)?)', query_content):
        react_with_emoji()
        arxiv_title = get_arxiv_title(query_content.removeprefix("/translate").strip())
        
        with lock:
            document_id = all_translations.get(arxiv_title)
        if document_id:
            send_text_message(chat_type, message_id, f"哥 这篇翻译已经有了\nhttps://moonshot.feishu.cn/docx/{document_id}", client)
            return

        if not silent_mode:
            send_text_message(chat_type, message_id, "哥 排个队", client)

        submit_with_retry(paper_translation_thread_pool, paper_translation_job_wrapper, max_retries=3)
    elif thread_first_message and re.search(r'(\d{4}\.\d{4,5}(?:v\d+)?)', query_content):
        react_with_emoji()
        arxiv_title = get_arxiv_title(query_content)

        with lock:
            document_id = all_docs.get(arxiv_title)
        if document_id:
            send_text_message(chat_type, message_id, f"哥 这篇文章已经有了\nhttps://moonshot.feishu.cn/docx/{document_id}", client)
            return

        if not silent_mode:
            send_text_message(chat_type, message_id, "哥 排个队", client)

        submit_with_retry(paper_reading_thread_pool, paper_reading_job_wrapper, max_retries=3)

    elif not thread_first_message and mentioned and data.event.message.thread_id is not None:
        react_with_emoji()
        submit_with_retry(thread_pool, chat_job_wrapper, max_retries=3)

def paper_reading_error_wrapper(data: P2ImMessageReceiveV1) -> None:
    try:
        do_p2_im_message_receive_v1(data)
    except Exception as e:
        import traceback
        lark.logger.error(traceback.format_exc())
        send_text_message(data.event.message.chat_type, data.event.message.message_id, f"哥 我炸了: {str(e)}", client)
        raise e

def do_url_preview_get(data: P2URLPreviewGet) -> P2URLPreviewGetResponse:
    lark.logger.info(lark.JSON.marshal(data))
    resp = {
        "inline": {
            "title": data.event.context.url,
        }
    }
    return P2URLPreviewGetResponse(resp)

# 注册事件回调
# Register event handler.
event_handler = (
    lark.EventDispatcherHandler.builder("", "")
    .register_p2_im_message_receive_v1(paper_reading_error_wrapper)
    .register_p2_url_preview_get(do_url_preview_get)
    .build()
)


# 创建 LarkClient 对象，用于请求OpenAPI, 并创建 LarkWSClient 对象，用于使用长连接接收事件。
# Create LarkClient object for requesting OpenAPI, and create LarkWSClient object for receiving events using long connection.
client = lark.Client.builder().app_id(lark.APP_ID).app_secret(lark.APP_SECRET).build()
wsClient = lark.ws.Client(
    lark.APP_ID,
    lark.APP_SECRET,
    event_handler=event_handler,
    log_level=lark.LogLevel.INFO,
)

all_docs = get_all_docs(client)
all_translations = get_all_translations(client)

def main():
    #  启动长连接，并注册事件处理器。
    #  Start long connection and register event handler.
    wsClient.start()


if __name__ == "__main__":
    main()
