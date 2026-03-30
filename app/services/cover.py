from PIL import Image, ImageDraw, ImageFont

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
            font_title = ImageFont.load_default()
            font_sub = ImageFont.load_default()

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