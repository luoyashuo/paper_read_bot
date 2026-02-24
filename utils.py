import lark_oapi as lark
from lark_oapi.api.docx.v1 import *
from lark_oapi.api.wiki.v2 import *
from lark_oapi.api.drive.v1 import *
from lark_oapi.api.im.v1 import *
from pdf2image import convert_from_path
import json
import os
import time
from PIL import Image
from pymongo import MongoClient


db_client = MongoClient('mongodb://admin:password@localhost:27017/')
db = db_client['paper_reading']
collection = db['interactive_messages']


def set_interactive_message(message_id, content):
    doc = {
        "_id": message_id,
        "content": content
    }
    collection.replace_one({"_id": message_id}, doc, upsert=True)

def get_interactive_message(message_id):
    doc = collection.find_one({"_id": message_id})
    return doc['content']

def compress_png(file_path, target_mb=20):
    target_size = target_mb * 1024 * 1024
    file_size = os.path.getsize(file_path)
    if file_size < target_size:
        return file_path
    
    output_path = file_path.replace(".png", ".jpeg")

    with Image.open(file_path) as img:
        img = img.convert('RGB')

        quality = 100 
        step = 5
        
        while True:
            img.save(output_path, 'JPEG', quality=quality)
            file_size = os.path.getsize(output_path)
            
            if file_size < target_size:
                break
            quality -= step

    return output_path


def create_feishu_document(title: str, content: str, client: lark.Client, base_dir: str, parent_node: str="") -> str:
    # 构造请求对象
    request: CreateSpaceNodeRequest = CreateSpaceNodeRequest.builder() \
        .space_id("7577316567516581070") \
        .request_body(Node.builder()
            .obj_type("docx")
            .parent_node_token(parent_node)
            .node_type("origin")
            .title(title)
            .build()) \
        .build()

    # 发起请求
    response: CreateSpaceNodeResponse = client.wiki.v2.space_node.create(request)

    # 处理失败返回
    if not response.success():
        lark.logger.error(
            f"client.wiki.v2.space_node.create failed, code: {response.code}, msg: {response.msg}, log_id: {response.get_log_id()}, resp: \n{json.dumps(json.loads(response.raw.content), indent=4, ensure_ascii=False)}")
        return

    # 处理业务结果
    lark.logger.info(lark.JSON.marshal(response.data, indent=4))

    document_id = response.data.node.obj_token
    node_token = response.data.node.node_token

    try:

        # 构造请求对象
        request: ConvertDocumentRequest = ConvertDocumentRequest.builder() \
            .request_body(ConvertDocumentRequestBody.builder()
                .content_type("markdown")
                .content(content)
                .build()) \
            .build()

        # 发起请求
        response: ConvertDocumentResponse = client.docx.v1.document.convert(request)

        # 处理失败返回
        if not response.success():
            lark.logger.error(
                f"client.docx.v1.document.convert failed, code: {response.code}, msg: {response.msg}, log_id: {response.get_log_id()}, resp: \n{json.dumps(json.loads(response.raw.content), indent=4, ensure_ascii=False)}")
            return

        # 处理业务结果
        lark.logger.info(lark.JSON.marshal(response.data, indent=4))

        blocks = response.data.blocks
        first_level_block_ids = response.data.first_level_block_ids
        block_id_to_image_urls = response.data.block_id_to_image_urls

        for block in blocks:
            if block.table is not None:
                del block.table.property.merge_info

        block_id_to_block_dict = {block.block_id: block for block in blocks}

        def get_all_children(block_id: str) -> list[str]:
            block = block_id_to_block_dict[block_id]
            children = block.children if block.children is not None else []
            return [child for child in children] + sum([get_all_children(child) for child in children], start=[])

        block_splits = [get_all_children(block_id) + [block_id] for block_id in first_level_block_ids]

        block_id_relations_dict = dict()
        i = 0
        while i < len(block_splits):
            blocks_to_create = block_splits[i]
            children_id = [first_level_block_ids[i]]
            while i + 1 < len(block_splits) and len(blocks_to_create) + len(block_splits[i + 1]) < 200:
                blocks_to_create.extend(block_splits[i + 1])
                children_id.append(first_level_block_ids[i + 1])
                i += 1
            blocks_to_create = [block_id_to_block_dict[block_id] for block_id in blocks_to_create]
            # 构造请求对象
            request: CreateDocumentBlockDescendantRequest = CreateDocumentBlockDescendantRequest.builder() \
                .document_id(document_id) \
                .block_id(document_id) \
                .document_revision_id(-1) \
                .request_body(CreateDocumentBlockDescendantRequestBody.builder()
                    .children_id(children_id)
                    .descendants(blocks_to_create)
                    .build()) \
                .build()

            # 发起请求
            response: CreateDocumentBlockDescendantResponse = client.docx.v1.document_block_descendant.create(request)

            # 处理失败返回
            if not response.success():
                lark.logger.error(
                    f"client.docx.v1.document_block_descendant.create failed, code: {response.code}, msg: {response.msg}, log_id: {response.get_log_id()}, resp: \n{json.dumps(json.loads(response.raw.content), indent=4, ensure_ascii=False)}")
                return

            # 处理业务结果
            lark.logger.info(lark.JSON.marshal(response.data, indent=4))

            block_id_relations = response.data.block_id_relations
            block_id_relations_dict.update({block_id_relation.temporary_block_id: block_id_relation.block_id for block_id_relation in block_id_relations})

            i += 1
            time.sleep(0.5)


        replace_images = []
        for block_id_to_image_url in block_id_to_image_urls:
            block_id = block_id_to_image_url.block_id
            parent_id = block_id_relations_dict[block_id]
            image_url = block_id_to_image_url.image_url
            image_url = os.path.join(base_dir, image_url)
            if image_url.endswith(".pdf"):
                images = convert_from_path(image_url, first_page=1, last_page=1, use_cropbox=True)
                image_url = image_url.replace(".pdf", ".png")
                images[0].save(image_url, format="PNG")
            if image_url.endswith(".png"):
                image_url = compress_png(image_url, target_mb=20)
            with open(image_url, "rb") as f:
                # 上传图片
                request: UploadAllMediaRequest = UploadAllMediaRequest.builder() \
                    .request_body(UploadAllMediaRequestBody.builder()
                        .file_name(os.path.basename(image_url))
                        .parent_type("docx_image")
                        .parent_node(parent_id)
                        .size(os.path.getsize(image_url))
                        .file(f)
                        .build()) \
                    .build()

                # 发起请求
                response: UploadAllMediaResponse = client.drive.v1.media.upload_all(request)

            # 处理失败返回
            if not response.success():
                lark.logger.error(
                    f"client.drive.v1.media.upload_all failed, code: {response.code}, msg: {response.msg}, log_id: {response.get_log_id()}, resp: \n{json.dumps(json.loads(response.raw.content), indent=4, ensure_ascii=False)}")
                return

            # 处理业务结果
            lark.logger.info(lark.JSON.marshal(response.data, indent=4))

            replace_images.append(UpdateBlockRequest.builder()
                .replace_image(ReplaceImageRequest.builder()
                    .token(response.data.file_token)
                    .build())
                .block_id(parent_id)
                .build()
            )

        replace_images_splits = [replace_images[i : i + 20] for i in range(0, len(replace_images), 20)]
        for replace_images in replace_images_splits:
            # 构造请求对象
            request: BatchUpdateDocumentBlockRequest = BatchUpdateDocumentBlockRequest.builder() \
                .document_id(document_id) \
                .document_revision_id(-1) \
                .request_body(BatchUpdateDocumentBlockRequestBody.builder()
                    .requests(replace_images)
                    .build()) \
                .build()

            # 发起请求
            response: BatchUpdateDocumentBlockResponse = client.docx.v1.document_block.batch_update(request)

            # 处理失败返回
            if not response.success():
                lark.logger.error(
                    f"client.docx.v1.document_block.batch_update failed, code: {response.code}, msg: {response.msg}, log_id: {response.get_log_id()}, resp: \n{json.dumps(json.loads(response.raw.content), indent=4, ensure_ascii=False)}")
                return

            # 处理业务结果
            lark.logger.info(lark.JSON.marshal(response.data, indent=4))

            time.sleep(0.5)
    except Exception:
        # 构造请求对象
        request: MoveSpaceNodeRequest = MoveSpaceNodeRequest.builder() \
            .space_id("7577316567516581070") \
            .node_token(node_token) \
            .request_body(MoveSpaceNodeRequestBody.builder()
                .target_parent_token("KR1Pwq7laiW8UukrT8qcK1yFn4u")
                .target_space_id("7577316567516581070")
                .build()) \
            .build()

        # 发起请求
        response: MoveSpaceNodeResponse = client.wiki.v2.space_node.move(request)

        # 处理失败返回
        if not response.success():
            lark.logger.error(
                f"client.wiki.v2.space_node.move failed, code: {response.code}, msg: {response.msg}, log_id: {response.get_log_id()}, resp: \n{json.dumps(json.loads(response.raw.content), indent=4, ensure_ascii=False)}")
            raise

        # 处理业务结果
        lark.logger.info(lark.JSON.marshal(response.data, indent=4))
        
        raise

    return document_id



def send_text_message(type: str, message_id: str, content: str, client: lark.Client) -> None:
    content = json.dumps(
        {
            "text": content
        }
    )

    request: ReplyMessageRequest = (
        ReplyMessageRequest.builder()
        .message_id(message_id)
        .request_body(
            ReplyMessageRequestBody.builder()
            .content(content)
            .msg_type("text")
            .reply_in_thread(True)
            .build()
        )
        .build()
    )
    # 使用OpenAPI回复消息
    # Reply to messages using send OpenAPI
    # https://open.feishu.cn/document/uAjLw4CM/ukTMukTMukTM/reference/im-v1/message/reply
    response: ReplyMessageResponse = client.im.v1.message.reply(request)
    if not response.success():
        raise Exception(
            f"client.im.v1.message.reply failed, code: {response.code}, msg: {response.msg}, log_id: {response.get_log_id()}"
        )

    return response.data.message_id


def send_card_message(type: str, message_id: str, card_content: dict, client: lark.Client) -> None:
    card_content = json.dumps(card_content)

    request: ReplyMessageRequest = (
        ReplyMessageRequest.builder()
        .message_id(message_id)
        .request_body(
            ReplyMessageRequestBody.builder()
            .content(card_content)
            .msg_type("interactive")
            .reply_in_thread(True)
            .build()
        )
        .build()
    )
    # 使用OpenAPI回复消息
    # Reply to messages using send OpenAPI
    # https://open.feishu.cn/document/uAjLw4CM/ukTMukTMukTM/reference/im-v1/message/reply
    response: ReplyMessageResponse = client.im.v1.message.reply(request)
    if not response.success():
        raise Exception(
            f"client.im.v1.message.reply failed, code: {response.code}, msg: {response.msg}, log_id: {response.get_log_id()}"
        )

    return response.data.message_id


def get_all_docs(client: lark.Client) -> dict[str, str]:
    all_docs = dict()
    page_token = ""
    has_more = True
    while has_more:
        # 构造请求对象
        request: ListSpaceNodeRequest = ListSpaceNodeRequest.builder() \
            .space_id("7577316567516581070") \
            .page_size(50) \
            .page_token(page_token) \
            .build()

        # 发起请求
        response: ListSpaceNodeResponse = client.wiki.v2.space_node.list(request)

        # 处理失败返回
        if not response.success():
            lark.logger.error(
                f"client.wiki.v2.space_node.list failed, code: {response.code}, msg: {response.msg}, log_id: {response.get_log_id()}, resp: \n{json.dumps(json.loads(response.raw.content), indent=4, ensure_ascii=False)}")
            return

        # 处理业务结果
        lark.logger.info(lark.JSON.marshal(response.data, indent=4))

        has_more = response.data.has_more
        page_token = response.data.page_token

        all_docs.update({node.title: node.obj_token for node in response.data.items})

    return all_docs

def get_all_translations(client: lark.Client) -> dict[str, str]:
    all_translations = dict()
    page_token = ""
    has_more = True
    while has_more:
        # 构造请求对象
        request: ListSpaceNodeRequest = ListSpaceNodeRequest.builder() \
            .space_id("7577316567516581070") \
            .page_size(50) \
            .page_token(page_token) \
            .parent_node_token("B7oewGKNTiSlALkxi4jcx54Hn4d") \
            .build()

        # 发起请求
        response: ListSpaceNodeResponse = client.wiki.v2.space_node.list(request)

        # 处理失败返回
        if not response.success():
            lark.logger.error(
                f"client.wiki.v2.space_node.list failed, code: {response.code}, msg: {response.msg}, log_id: {response.get_log_id()}, resp: \n{json.dumps(json.loads(response.raw.content), indent=4, ensure_ascii=False)}")
            return

        # 处理业务结果
        lark.logger.info(lark.JSON.marshal(response.data, indent=4))

        has_more = response.data.has_more
        page_token = response.data.page_token

        all_translations.update({node.title: node.obj_token for node in response.data.items})

    return all_translations

def get_message_content(message) -> str:
    try:
        message_type = message.message_type
        content = message.content
    except:
        message_type = message.msg_type
        content = message.body.content
    if message_type == "text":
        return json.loads(content)["text"]
    elif message_type == "interactive":
        return get_interactive_message(message.message_id)
    elif message_type == "post":
        final_res = []
        for content in json.loads(content)["content"]: 
            for item in content:
                if item["tag"] == "text":
                    final_res.append(item["text"])
                if item["tag"] == "a":
                    final_res.append(item["text"])
            final_res.append("\n")

        return "".join(final_res)
    else:
        return None


def is_thread_first_message(message_id, thread_id, client: lark.Client) -> bool:
    if thread_id is None:
        return True
    request: ListMessageRequest = ListMessageRequest.builder() \
        .container_id_type("thread") \
        .container_id(thread_id) \
        .sort_type("ByCreateTimeAsc") \
        .page_size(1) \
        .page_token("") \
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

    return response.data.items[0].message_id == message_id

if __name__ == "__main__":
    lark.APP_ID = "cli_a9ab5eaa7e38dbdb"
    lark.APP_SECRET = "4JfzznM74W7JRVLIYEEbGdwMviCpoasN"
    client = lark.Client.builder().app_id(lark.APP_ID).app_secret(lark.APP_SECRET).build()
    # with open("论文介绍.md", "r") as f:
    #     content = f.read()
    # create_feishu_document("test", content, client)

    translations = get_all_translations(client)
    print(translations)