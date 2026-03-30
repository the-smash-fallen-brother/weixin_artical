import requests
import json
import os
import random
import re
import time

class BaiduImageCrawler:
    def __init__(self, save_root="./images"):
        self.base_url = "https://image.baidu.com/search/acjson"
        self.save_root = save_root

        self.headers = {
            "User-Agent": random.choice([
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)",
                "Mozilla/5.0 (X11; Linux x86_64)"
            ])
        }

    def _fix_json(self, text):
        return re.sub(r'\\(?!["\\/bfnrtu])', r'\\\\', text)

    def _request_page(self, keyword, pn):
        params = {
            "tn": "resultjson_com",
            "ipn": "rj",
            "ct": "201326592",
            "fp": "result",
            "queryWord": keyword,
            "word": keyword,
            "pn": pn,
            "rn": 30
        }
        response = requests.get(self.base_url, headers=self.headers, params=params, timeout=10)
        text = self._fix_json(response.text)
        return json.loads(text).get("data", [])

    def search(self, keyword, num=20):
        result_urls = []
        pn = 0
        print(f"开始搜索关键词：{keyword}")

        while len(result_urls) < num:
            try:
                data = self._request_page(keyword, pn)
                for item in data:
                    if "middleURL" in item:
                        result_urls.append(item["middleURL"])
                    elif "thumbURL" in item:
                        result_urls.append(item["thumbURL"])
                    if len(result_urls) >= num:
                        break
            except Exception as e:
                print("解析失败:", e)

            pn += 30
            time.sleep(random.uniform(0.3, 1.2))

        result_urls = list(set(result_urls))[:num]
        print(f"获取图片数量：{len(result_urls)}")
        return result_urls