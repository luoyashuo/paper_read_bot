import re
import requests
from bs4 import BeautifulSoup
import tarfile
from pathlib import Path
import shutil

PROXIES = {
    "http": "http://proxy.msh.work:3128",
    "https": "http://proxy.msh.work:3128"
}


def get_arxiv_title(arxiv_url: str) -> str:
    arxiv_id_match = re.search(r'(\d{4}\.\d{4,5}(?:v\d+)?)', arxiv_url)

    arxiv_id = arxiv_id_match.group(1)

    abs_url = f"https://arxiv.org/abs/{arxiv_id}"

    response = requests.get(abs_url, proxies=PROXIES)

    soup = BeautifulSoup(response.text, 'html.parser')

    title_element = soup.find('h1', class_='title mathjax')
    title = title_element.get_text(strip=True)
    title = re.sub(r'^Title:\s*', '', title)
    return title


def download_arxiv_src(arxiv_url: str, output_dir: str = "./arxiv_papers") -> str:
    arxiv_id_match = re.search(r'(\d{4}\.\d{4,5}(?:v\d+)?)', arxiv_url)

    arxiv_id = arxiv_id_match.group(1)

    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)

    source_url = f"https://arxiv.org/src/{arxiv_id}"

    response = requests.get(source_url, stream=True, proxies=PROXIES)

    compressed_file = output_path / f"{arxiv_id}.tar.gz"

    if compressed_file.exists():
        compressed_file.unlink()

    with open(compressed_file, 'wb') as f:
        for chunk in response.iter_content(chunk_size=8192):
            f.write(chunk)

    extract_dir = output_path / f"{arxiv_id}"
    if extract_dir.exists():
        shutil.rmtree(extract_dir)
    extract_dir.mkdir(parents=True, exist_ok=True)

    with tarfile.open(compressed_file, 'r:gz') as tar:
        tar.extractall(path=extract_dir)

    if compressed_file.exists():
        compressed_file.unlink()

    return str(extract_dir)


def download_arxiv_pdf(arxiv_url: str, output_dir: str = "./arxiv_papers") -> str:
    arxiv_id_match = re.search(r'(\d{4}\.\d{4,5}(?:v\d+)?)', arxiv_url)

    arxiv_id = arxiv_id_match.group(1)

    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)

    pdf_url = f"https://arxiv.org/pdf/{arxiv_id}"
    response = requests.get(pdf_url, stream=True, proxies=PROXIES)

    pdf_file = output_path / f"{arxiv_id}" / f"{arxiv_id}.pdf"

    if pdf_file.exists():
        pdf_file.unlink()

    with open(pdf_file, 'wb') as f:
        for chunk in response.iter_content(chunk_size=8192):
            f.write(chunk)

    return str(pdf_file)

if __name__ == "__main__":
    test_url = """JustRL: Scaling a 1.5B LLM with a Simple RL Recipe
https://arxiv.org/abs/2512.16649
https://relieved-cafe-fe1.notion.site/JustRL-Scaling-a-1-5B-LLM-with-a-Simple-RL-Recipe-24f6198b0b6b80e48e74f519bfdaf0a8

一句话总结: 用最朴素的方法，只要能稳定训练，训足够久，就能好"""

    print(get_arxiv_title(test_url))


