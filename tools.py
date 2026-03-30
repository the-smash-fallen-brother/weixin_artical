from PIL import Image, ImageDraw, ImageFont
import random,time,re,json
import math,os,requests
from bs4 import BeautifulSoup
from urllib.parse import quote

class PremiumCoverGenerator:
    def __init__(self, width=900, height=500):
        self.width = width
        self.height = height

    def draw_rounded_rect(self, draw, x1, y1, x2, y2, radius, fill):
        """画圆角矩形（高级卡片）"""
        draw.ellipse([x1, y1, x1+radius*2, y1+radius*2], fill=fill)
        draw.ellipse([x2-radius*2, y1, x2, y1+radius*2], fill=fill)
        draw.ellipse([x1, y2-radius*2, x1+radius*2, y2], fill=fill)
        draw.ellipse([x2-radius*2, y2-radius*2, x2, y2], fill=fill)
        draw.rectangle([x1+radius, y1, x2-radius, y2], fill=fill)
        draw.rectangle([x1, y1+radius, x2, y2-radius], fill=fill)

    def create_cover(
        self,
        title,
        subtitle="",
        bg_color=(245, 247, 250),
        card_color=(255, 255, 255),
        text_color=(30, 30, 30),
        radius=30,
        save_path="cover.png"
    ):
        # 创建底图
        img = Image.new("RGB", (self.width, self.height), bg_color)
        draw = ImageDraw.Draw(img)

        # 画圆角卡片
        pad = 40
        self.draw_rounded_rect(
            draw,
            pad, pad,
            self.width-pad, self.height-pad,
            radius, card_color
        )

        # 自动加载中文字体
        fonts = [
            "msyh.ttc", "simhei.ttf", "simsun.ttc",
            "Microsoft YaHei", "SimHei", "Arial Unicode MS"
        ]
        font_title, font_sub = None, None
        for f in fonts:
            try:
                font_title = ImageFont.truetype(f, 64)
                font_sub = ImageFont.truetype(f, 32)
                break
            except:
                continue

        if not font_title:
            font_title = ImageFont.load_default(size=64)
            font_sub = ImageFont.load_default(size=32)

        # 标题居中
        bbox = draw.textbbox((0,0), title, font=font_title)
        tw = bbox[2]-bbox[0]
        th = bbox[3]-bbox[1]
        tx = (self.width - tw) // 2
        ty = (self.height // 2) - th - 10

        draw.text((tx, ty), title, fill=text_color, font=font_title, align="center")

        # 副标题
        if subtitle:
            bbox2 = draw.textbbox((0,0), subtitle, font=font_sub)
            sw = bbox2[2]-bbox2[0]
            sx = (self.width - sw) // 2
            sy = ty + th + 30
            draw.text((sx, sy), subtitle, fill=text_color, font=font_sub, align="center")

        img.save(save_path)
        print(f"✅ 高级封面已生成：{save_path}")
        return img


# ------------------- 运行生成

class ContentImageGenerator:
    def __init__(self, width=900, height=500):
        self.width = width
        self.height = height

    # 渐变背景（高级感核心）
    def draw_gradient_background(self, img, color_start, color_end):
        draw = ImageDraw.Draw(img)
        for y in range(self.height):
            r = int(color_start[0] + (color_end[0] - color_start[0]) * (y / self.height))
            g = int(color_start[1] + (color_end[1] - color_start[1]) * (y / self.height))
            b = int(color_start[2] + (color_end[2] - color_start[2]) * (y / self.height))
            draw.line([(0, y), (self.width, y)], fill=(r, g, b))
        return img

    # 圆角矩形
    def draw_rounded_rect(self, draw, x1, y1, x2, y2, radius, fill, outline=None, width=1):
        draw.ellipse([x1, y1, x1+radius*2, y1+radius*2], fill=fill, outline=outline, width=width)
        draw.ellipse([x2-radius*2, y1, x2, y1+radius*2], fill=fill, outline=outline, width=width)
        draw.ellipse([x1, y2-radius*2, x1+radius*2, y2], fill=fill, outline=outline, width=width)
        draw.ellipse([x2-radius*2, y2-radius*2, x2, y2], fill=fill, outline=outline, width=width)
        draw.rectangle([x1+radius, y1, x2-radius, y2], fill=fill, outline=outline, width=width)
        draw.rectangle([x1, y1+radius, x2, y2-radius], fill=fill, outline=outline, width=width)

    # 装饰线条（提升精致感）
    def draw_decor_line(self, draw, cx, cy, w=120, h=2, color=(180,180,180)):
        draw.rectangle([cx-w//2, cy-h//2, cx+w//2, cy+h//2], fill=color)

    # 生成文章配图
    def generate_content_image(
        self,
        title="主题标题",
        subtitle="副标题说明",
        tag="热门推荐",
        # 背景
        gradient_start=(240,245,255),
        gradient_end=(220,235,255),
        # 卡片
        card_color=(255,255,255),
        card_radius=35,
        card_alpha=255,
        # 文字
        title_color=(30,30,30),
        subtitle_color=(110,110,110),
        tag_color=(255,255,255),
        tag_bg=(66,135,245),
        # 装饰
        show_decor_line=True,
        show_border=True,
        border_color=(220,220,220),
        # 输出
        save_path="content_image.png"
    ):
        # 画布
        img = Image.new("RGBA", (self.width, self.height), (255,255,255,255))
        self.draw_gradient_background(img, gradient_start, gradient_end)
        draw = ImageDraw.Draw(img)

        # 主卡片
        pad = 50
        self.draw_rounded_rect(
            draw,
            pad, pad,
            self.width-pad, self.height-pad,
            card_radius,
            card_color + (card_alpha,) if card_alpha < 255 else card_color
        )

        # 边框
        if show_border:
            self.draw_rounded_rect(
                draw, pad+4, pad+4, self.width-pad-4, self.height-pad-4,
                card_radius-4, outline=border_color, width=2, fill=None
            )

        # 自动加载字体
        fonts = ["msyh.ttc", "simhei.ttf", "simsun.ttc", "Microsoft YaHei", "SimHei"]
        font_title, font_sub, font_tag = None, None, None
        for f in fonts:
            try:
                font_title = ImageFont.truetype(f, 52)
                font_sub = ImageFont.truetype(f, 30)
                font_tag = ImageFont.truetype(f, 24)
                break
            except:
                continue

        # 兜底字体
        if not font_title:
            font_title = ImageFont.load_default(size=52)
            font_sub = ImageFont.load_default(size=30)
            font_tag = ImageFont.load_default(size=24)

        # 顶部标签
        if tag:
            t_bbox = draw.textbbox((0,0), tag, font=font_tag)
            tw, th = t_bbox[2]-t_bbox[0], t_bbox[3]-t_bbox[1]
            tx, ty = self.width//2, 110
            bg_w, bg_h = tw + 30, th + 12
            self.draw_rounded_rect(draw, tx-bg_w//2, ty-bg_h//2, tx+bg_w//2, ty+bg_h//2, 16, tag_bg)
            draw.text((tx - tw//2, ty - th//2), tag, fill=tag_color, font=font_tag)

        # 装饰线
        if show_decor_line:
            self.draw_decor_line(draw, self.width//2, 180, w=100, h=2, color=(200,200,200))

        # 标题
        t_bbox = draw.textbbox((0,0), title, font=font_title)
        tw, th = t_bbox[2]-t_bbox[0], t_bbox[3]-t_bbox[1]
        tx = self.width//2 - tw//2
        ty = 220
        draw.text((tx, ty), title, fill=title_color, font=font_title)

        # 副标题
        if subtitle:
            s_bbox = draw.textbbox((0,0), subtitle, font=font_sub)
            sw, sh = s_bbox[2]-s_bbox[0], s_bbox[3]-s_bbox[1]
            sx = self.width//2 - sw//2
            sy = ty + th + 30
            draw.text((sx, sy), subtitle, fill=subtitle_color, font=font_sub)

        # 保存
        img = img.convert("RGB")
        img.save(save_path)
        print(f"✅ 文章配图已生成：{save_path}")
        return img

        """
        按关键词搜索公开美图，返回本地路径
        keyword: 风景/山河/星空/海洋/城市/科技/森林等
        count: 下载几张
        """
        # 公开免费大图源（无版权、可商用）
        base_url = "https://source.unsplash.com/random/900x500/?"
        paths = []

        for i in range(count):
            try:
                url = f"{base_url}{keyword}&{random.randint(1000,9999)}"
                resp = requests.get(url, timeout=10)
                fname = f"theme_{keyword}_{i+1}.jpg"
                fpath = os.path.join(self.save_dir, fname)

                with open(fpath, "wb") as f:
                    f.write(resp.content)

                paths.append(fpath)
                print(f"✅ 已获取：{fpath}")

            except Exception as e:
                print(f"❌ 获取失败：{e}")

        return paths
class BaiduImageCrawler:

    def __init__(self, save_root="./images"):
        """
        初始化爬虫

        :param save_root: 默认图片保存根目录
        """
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
        """
        修复百度非法JSON
        """
        return re.sub(
            r'\\(?!["\\/bfnrtu])',
            r'\\\\',
            text
        )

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

        response = requests.get(
            self.base_url,
            headers=self.headers,
            params=params,
            timeout=10
        )

        text = self._fix_json(response.text)

        return json.loads(text).get("data", [])

    def search(self, keyword, num=20):
        """
        搜索图片URL

        :return 图片URL列表
        """

        result_urls = []
        pn = 0

        print(f"开始搜索关键词：{keyword}")

        while len(result_urls) < num:

            try:

                data = self._request_page(keyword, pn)

                for item in data:

                    # 高清优先策略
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

    def download(self, keyword, urls):

        save_path = os.path.join(self.save_root, keyword)

        os.makedirs(save_path, exist_ok=True)

        print(f"保存目录：{save_path}")

        for i, img_url in enumerate(urls):

            try:

                img = requests.get(
                    img_url,
                    headers=self.headers,
                    timeout=10
                ).content

                file_path = os.path.join(
                    save_path,
                    f"{keyword}_{i}.jpg"
                )

                with open(file_path, "wb") as f:
                    f.write(img)

                print(f"下载成功: {i}")

            except:

                print(f"下载失败: {img_url}")

    def crawl(self, keyword, num=20, download=True):
        """
        一步完成搜索+下载

        :return 图片URL列表
        """

        urls = self.search(keyword, num)

        if download:
            self.download(keyword, urls)

        return urls
if __name__ == "__main__":
    gen = PremiumCoverGenerator(900, 500)

    gen.create_cover(
        title="2026必听热歌合集",
        subtitle="沉浸式听歌｜华语金曲",
        bg_color=(230, 240, 255),   # 背景色
        card_color=(255, 255, 255), # 卡片色
        text_color=(34, 40, 56),    # 文字色
        radius=40,                 # 圆角大小
        save_path="./images/cover.png"
    )