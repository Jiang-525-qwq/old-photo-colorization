from __future__ import annotations

from pathlib import Path

import cv2
import matplotlib

matplotlib.use("Agg")
import matplotlib.font_manager as font_manager
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch
import numpy as np
from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from PIL import Image, ImageDraw, ImageFont


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "docs" / "老照片修复与上色技术原理详解.docx"
ASSETS = ROOT / "var" / "technical_assets"

INK = "18201F"
CORAL = "DF5B45"
GREEN = "1D6758"
MUTED = "6F6B64"
LINE = "D9D0C1"
PALE = "F7F3EC"
PALE_GREEN = "EEF5F1"


def rgb(value: str) -> RGBColor:
    return RGBColor.from_string(value)


def set_run(run, size=10.5, bold=False, color="30322F", font="Microsoft YaHei") -> None:
    run.font.name = font
    run._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), font)
    run.font.size = Pt(size)
    run.bold = bold
    run.font.color.rgb = rgb(color)


def set_cell_shading(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shading = tc_pr.find(qn("w:shd"))
    if shading is None:
        shading = OxmlElement("w:shd")
        tc_pr.append(shading)
    shading.set(qn("w:fill"), fill)


def set_cell_margins(cell, top=100, start=130, bottom=100, end=130) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    margins = tc_pr.first_child_found_in("w:tcMar")
    if margins is None:
        margins = OxmlElement("w:tcMar")
        tc_pr.append(margins)
    for name, value in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        node = margins.find(qn(f"w:{name}"))
        if node is None:
            node = OxmlElement(f"w:{name}")
            margins.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")


def set_table_header(row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    header = OxmlElement("w:tblHeader")
    header.set(qn("w:val"), "true")
    tr_pr.append(header)


def set_bottom_border(paragraph, color=LINE, size="8") -> None:
    p_pr = paragraph._p.get_or_add_pPr()
    borders = p_pr.find(qn("w:pBdr"))
    if borders is None:
        borders = OxmlElement("w:pBdr")
        p_pr.append(borders)
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), size)
    bottom.set(qn("w:space"), "6")
    bottom.set(qn("w:color"), color)
    borders.append(bottom)


def add_page_field(paragraph) -> None:
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = paragraph.add_run()
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instruction = OxmlElement("w:instrText")
    instruction.set(qn("xml:space"), "preserve")
    instruction.text = "PAGE"
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run._r.extend([begin, instruction, end])


def add_toc(paragraph) -> None:
    run = paragraph.add_run()
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instruction = OxmlElement("w:instrText")
    instruction.set(qn("xml:space"), "preserve")
    instruction.text = 'TOC \\o "1-3" \\h \\z \\u'
    separate = OxmlElement("w:fldChar")
    separate.set(qn("w:fldCharType"), "separate")
    fallback = OxmlElement("w:t")
    fallback.text = "打开文档后右键更新目录。"
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run._r.extend([begin, instruction, separate, fallback, end])


def configure_document(doc: Document) -> None:
    section = doc.sections[0]
    section.page_height = Cm(29.7)
    section.page_width = Cm(21)
    section.top_margin = Cm(2.2)
    section.bottom_margin = Cm(2.1)
    section.left_margin = Cm(2.55)
    section.right_margin = Cm(2.35)

    styles = doc.styles
    normal = styles["Normal"]
    normal.font.name = "Microsoft YaHei"
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    normal.font.size = Pt(10.5)
    normal.font.color.rgb = rgb("30322F")
    normal.paragraph_format.line_spacing = 1.55
    normal.paragraph_format.space_after = Pt(4)

    for name, size, color, before, after in (
        ("Title", 26, INK, 0, 10),
        ("Heading 1", 17, INK, 18, 9),
        ("Heading 2", 13.5, GREEN, 12, 6),
        ("Heading 3", 11.5, CORAL, 9, 5),
    ):
        style = styles[name]
        style.font.name = "Microsoft YaHei"
        style._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = rgb(color)
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
        style.paragraph_format.keep_with_next = True

    caption = styles["Caption"]
    caption.font.name = "Microsoft YaHei"
    caption._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    caption.font.size = Pt(8.5)
    caption.font.color.rgb = rgb(MUTED)
    caption.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER

    settings = doc.settings._element
    update = settings.find(qn("w:updateFields"))
    if update is None:
        update = OxmlElement("w:updateFields")
        settings.append(update)
    update.set(qn("w:val"), "true")

    for sect in doc.sections:
        sect.header.is_linked_to_previous = False
        header = sect.header.paragraphs[0]
        header.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        run = header.add_run("老照片智能上色项目  |  技术原理详解")
        set_run(run, 8, False, MUTED)
        set_bottom_border(header, "E7DFD4", "4")
        add_page_field(sect.footer.paragraphs[0])


def body(doc: Document, text: str, first_indent=True) -> None:
    paragraph = doc.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    paragraph.paragraph_format.line_spacing = 1.55
    paragraph.paragraph_format.space_after = Pt(5)
    if first_indent:
        paragraph.paragraph_format.first_line_indent = Pt(21)
    run = paragraph.add_run(text)
    set_run(run)


def bullet(doc: Document, text: str, level=0) -> None:
    paragraph = doc.add_paragraph(style="List Bullet")
    paragraph.paragraph_format.left_indent = Cm(0.65 + level * 0.6)
    paragraph.paragraph_format.first_line_indent = Cm(-0.3)
    paragraph.paragraph_format.space_after = Pt(3)
    run = paragraph.add_run(text)
    set_run(run, 10)


def formula(doc: Document, text: str) -> None:
    paragraph = doc.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    paragraph.paragraph_format.space_before = Pt(4)
    paragraph.paragraph_format.space_after = Pt(6)
    run = paragraph.add_run(text)
    set_run(run, 11, True, GREEN, "Cambria Math")


def callout(doc: Document, title: str, text: str, fill=PALE_GREEN, accent=GREEN) -> None:
    table = doc.add_table(rows=1, cols=1)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = True
    cell = table.cell(0, 0)
    set_cell_shading(cell, fill)
    set_cell_margins(cell, 150, 190, 150, 190)
    paragraph = cell.paragraphs[0]
    run = paragraph.add_run(f"{title}  ")
    set_run(run, 9.5, True, accent)
    run = paragraph.add_run(text)
    set_run(run, 9.5, False, "55544F")
    doc.add_paragraph().paragraph_format.space_after = Pt(0)


def table(doc: Document, headers: list[str], rows: list[list[str]], widths: list[float] | None = None) -> None:
    value = doc.add_table(rows=1, cols=len(headers))
    value.style = "Table Grid"
    value.alignment = WD_TABLE_ALIGNMENT.CENTER
    value.autofit = True
    header = value.rows[0]
    set_table_header(header)
    for index, text in enumerate(headers):
        cell = header.cells[index]
        cell.text = text
        cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        set_cell_shading(cell, INK)
        set_cell_margins(cell)
        if widths:
            cell.width = Cm(widths[index])
        for paragraph in cell.paragraphs:
            paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
            for run in paragraph.runs:
                set_run(run, 8.8, True, "FFFFFF")
    for row_index, values in enumerate(rows):
        row = value.add_row()
        for index, text in enumerate(values):
            cell = row.cells[index]
            cell.text = text
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            set_cell_margins(cell)
            if widths:
                cell.width = Cm(widths[index])
            if row_index % 2 == 1:
                set_cell_shading(cell, PALE)
            for paragraph in cell.paragraphs:
                paragraph.paragraph_format.space_after = Pt(0)
                for run in paragraph.runs:
                    set_run(run, 8.6)
    doc.add_paragraph().paragraph_format.space_after = Pt(0)


def picture(doc: Document, path: Path, caption: str, width=15.2) -> None:
    paragraph = doc.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    paragraph.paragraph_format.space_before = Pt(6)
    paragraph.paragraph_format.space_after = Pt(3)
    paragraph.add_run().add_picture(str(path), width=Cm(width))
    cap = doc.add_paragraph(style="Caption")
    run = cap.add_run(caption)
    set_run(run, 8.5, False, MUTED)


def make_flow_chart() -> Path:
    output = ASSETS / "technical-flow.png"
    fig, axis = plt.subplots(figsize=(13, 4.4), dpi=180)
    fig.patch.set_facecolor("#f4efe5")
    axis.set_facecolor("#f4efe5")
    axis.set_xlim(0, 1)
    axis.set_ylim(0, 1)
    axis.axis("off")
    steps = [
        ("输入", "老照片 / 扫描图\nJPG、PNG、WebP"),
        ("亮度处理", "灰度或 Lab-L\n自适应降噪 / CLAHE"),
        ("语义推理", "SIGGRAPH'17\n预测 a、b 通道"),
        ("结构保持", "原 L + 预测 a/b\nLab → RGB"),
        ("交互输出", "参数后处理\n对比 / 下载"),
    ]
    colors = ["#fffdf8", "#eef5f1", "#18201f", "#f8eee9", "#fffdf8"]
    for index, ((title, text), x0) in enumerate(zip(steps, np.linspace(0.03, 0.79, 5))):
        face = colors[index]
        dark = index == 2
        box = FancyBboxPatch(
            (x0, 0.2),
            0.17,
            0.58,
            boxstyle="round,pad=0.012,rounding_size=0.025",
            facecolor=face,
            edgecolor="#18201f" if dark else "#d8cfc1",
            linewidth=1.3,
        )
        axis.add_patch(box)
        axis.text(x0 + 0.018, 0.68, title, fontsize=15, weight="bold", color="white" if dark else "#18201f")
        axis.text(
            x0 + 0.018,
            0.54,
            text,
            fontsize=10,
            color="#c6cec9" if dark else "#64635d",
            va="top",
            linespacing=1.5,
        )
        if index < 4:
            axis.add_patch(
                FancyArrowPatch(
                    (x0 + 0.173, 0.49),
                    (x0 + 0.205, 0.49),
                    arrowstyle="-|>",
                    mutation_scale=13,
                    linewidth=1.3,
                    color="#c2baac",
                )
            )
    fig.tight_layout(pad=0.4)
    fig.savefig(output, dpi=180, facecolor=fig.get_facecolor(), bbox_inches="tight")
    plt.close(fig)
    return output


def make_lab_visual() -> Path:
    output = ASSETS / "lab-separation.jpg"
    image = cv2.imread(str(ROOT / "showcase" / "portrait-colorized.jpg"))
    image = cv2.resize(image, (420, 520), interpolation=cv2.INTER_AREA)
    lab = cv2.cvtColor(image, cv2.COLOR_BGR2LAB)
    l_channel = cv2.cvtColor(lab[:, :, 0], cv2.COLOR_GRAY2BGR)
    a_channel = cv2.normalize(lab[:, :, 1], None, 0, 255, cv2.NORM_MINMAX)
    b_channel = cv2.normalize(lab[:, :, 2], None, 0, 255, cv2.NORM_MINMAX)
    a_visual = cv2.applyColorMap(a_channel, cv2.COLORMAP_COOL)
    b_visual = cv2.applyColorMap(b_channel, cv2.COLORMAP_AUTUMN)
    panels = [image, l_channel, a_visual, b_visual]
    labels = ["彩色结果", "L 明度", "a 红绿倾向", "b 黄蓝倾向"]
    canvas = Image.new("RGB", (1680, 590), "#f4efe5")
    draw = ImageDraw.Draw(canvas)
    font = ImageFont.truetype(r"C:\Windows\Fonts\msyhbd.ttc", 23)
    small = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 16)
    draw.text((20, 15), "CIELAB 将亮度与颜色信息分离", font=font, fill="#18201f")
    draw.text((1450, 23), "L / A / B", font=small, fill="#df5b45")
    for index, (panel, label) in enumerate(zip(panels, labels)):
        x = 20 + index * 415
        canvas.paste(Image.fromarray(cv2.cvtColor(panel, cv2.COLOR_BGR2RGB)), (x, 60))
        draw.text((x, 590 - 28), label, font=small, fill="white")
    canvas.save(output, quality=94)
    return output


def add_cover(doc: Document) -> None:
    doc.add_paragraph().paragraph_format.space_after = Pt(40)
    paragraph = doc.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = paragraph.add_run("老照片智能上色项目")
    set_run(run, 18, True, GREEN)

    paragraph = doc.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = paragraph.add_run("照片修复与上色\n技术原理详解")
    set_run(run, 34, True, INK)
    paragraph.paragraph_format.space_after = Pt(24)

    banner = doc.add_table(rows=1, cols=1)
    banner.alignment = WD_TABLE_ALIGNMENT.CENTER
    cell = banner.cell(0, 0)
    set_cell_shading(cell, INK)
    set_cell_margins(cell, 360, 260, 360, 260)
    paragraph = cell.paragraphs[0]
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = paragraph.add_run("从颜色空间、图像退化、去噪与上色，到浏览器部署和性能优化")
    set_run(run, 14, False, "D5DDD8")

    doc.add_paragraph().paragraph_format.space_after = Pt(30)
    paragraph = doc.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = paragraph.add_run("课程：《智能媒体技术基础》\n小组：拾色小组\n组长：谭娜\n组员：李波溶、燕佳鑫")
    set_run(run, 11.5, False, MUTED)
    paragraph.paragraph_format.line_spacing = 1.8
    doc.add_page_break()


def add_intro(doc: Document) -> None:
    doc.add_heading("阅读说明", level=1)
    body(
        doc,
        "本文是一份面向课程答辩、项目维护和后续改进的技术说明，不仅介绍“使用了什么工具”，还说明每个步骤为什么这样做、"
        "算法解决什么问题、项目实际实现了哪些部分，以及还有哪些专业老照片修复技术尚未集成。",
    )
    callout(
        doc,
        "阅读边界",
        "本文区分“本项目已实现”和“相关但未实现”。深度学习上色不等于历史真实颜色恢复，也不等于自动修复所有划痕和缺失区域。",
    )
    doc.add_heading("目录", level=1)
    add_toc(doc.add_paragraph())
    doc.add_page_break()


def add_content(doc: Document, flow: Path, lab_visual: Path) -> None:
    doc.add_heading("1  项目目标与问题定义", level=1)
    doc.add_heading("1.1  老照片上色要解决什么", level=2)
    body(
        doc,
        "黑白老照片只包含亮度信息，颜色在拍摄或保存过程中已经缺失。自动上色需要根据人物、皮肤、衣物、天空、植物和建筑等语义，"
        "为每个像素推断合理的颜色。由于历史真实颜色不可知，算法输出通常是“合理颜色先验”，而不是唯一正确值。",
    )
    body(
        doc,
        "项目的核心约束是保持原图结构：不能改变人物五官、照片构图、文字位置和光影关系。因此系统采用 Lab 分离策略，只生成颜色，"
        "保留原始亮度。",
    )
    doc.add_heading("1.2  项目实际能力边界", level=2)
    table(
        doc,
        ["任务", "当前状态", "说明"],
        [
            ["深度学习上色", "已实现", "SIGGRAPH'17 模型预测 a/b"],
            ["亮度结构保持", "已实现", "最终 L 来自原图或降噪原图"],
            ["自适应降噪", "已实现", "本地 NLM，网页双边滤波"],
            ["对比增强与锐化", "已实现", "CLAHE、对比度、Unsharp Mask"],
            ["划痕/缺失修复", "未实现", "需要掩码与 Inpainting 模型"],
            ["人脸生成式修复", "未实现", "可扩展 GFPGAN/CodeFormer"],
            ["超分辨率", "未实现", "当前仅进行尺寸控制与高质量缩放"],
            ["历史真实颜色恢复", "无法保证", "模型只学习颜色先验"],
        ],
        widths=[4.0, 2.7, 8.1],
    )

    doc.add_heading("2  老照片的退化模型", level=1)
    body(
        doc,
        "可以把老照片的损坏看作多类退化叠加：清晰原图经过胶片颗粒、相机/扫描噪声、失焦、压缩、颜色缺失、划痕和物理破损后，"
        "形成最终看到的低质量图像。理想恢复模型可写成：",
    )
    formula(doc, "I_degraded = D_noise(D_blur(D_scratch(D_colorless(I_original))))")
    body(
        doc,
        "不同退化需要不同算法。去噪解决随机高频噪声，去模糊解决卷积退化，Inpainting 解决缺失像素，超分辨率解决采样不足，"
        "上色解决颜色通道缺失。单一模型很难同时高质量处理全部问题。",
    )

    doc.add_heading("2.1  噪声与颗粒", level=2)
    body(
        doc,
        "胶片颗粒和扫描噪声通常表现为局部像素随机抖动，没有固定纹理。去噪的目标是减少随机变化，同时保留眼睛、文字、衣纹、"
        "建筑边缘等真实高频信息。",
    )
    doc.add_heading("2.2  模糊、压缩与分辨率不足", level=2)
    body(
        doc,
        "失焦会让边缘扩散；JPEG 会在 8×8 块附近产生振铃和块效应；低分辨率会导致细节不可逆丢失。普通插值只能放大已有像素，"
        "不能创造真实细节，因此需要超分辨率模型才能进一步提升清晰度。",
    )
    doc.add_heading("2.3  划痕和缺损", level=2)
    body(
        doc,
        "划痕和纸张破损区域的原始像素已经不存在，无法通过邻域平滑恢复。系统必须先检测受损掩码，再利用周围结构和纹理进行"
        "修复。这部分属于 Inpainting，而不是普通去噪。",
    )

    doc.add_heading("3  颜色科学基础", level=1)
    doc.add_heading("3.1  sRGB 与伽马校正", level=2)
    body(
        doc,
        "显示器输入的 RGB 0～255 通常不是线性光强，而经过 sRGB 伽马编码。进行 Lab、XYZ 或光照计算时，需要先转为线性值：",
    )
    formula(doc, "C_linear = C / 12.92,  C ≤ 0.04045")
    formula(doc, "C_linear = ((C + 0.055) / 1.055)^2.4,  C > 0.04045")
    doc.add_heading("3.2  灰度亮度", level=2)
    body(
        doc,
        "黑白照片常使用加权灰度表示视觉亮度。绿色权重最大，蓝色最小：",
    )
    formula(doc, "Y = 0.299 R + 0.587 G + 0.114 B")
    body(
        doc,
        "该公式计算简单，但不等于完整 CIELAB 的 L 通道；本项目的模型输入会按 Lab 流程计算亮度，而网页快速预览部分使用 LUT "
        "将灰度值映射为近似 L。",
    )
    doc.add_heading("3.3  XYZ 与 Lab 转换", level=2)
    body(
        doc,
        "sRGB 线性值先转换到 XYZ，再归一化到 D65 白点。常用系数为：",
    )
    formula(doc, "X = 0.4124564R + 0.3575761G + 0.1804375B")
    formula(doc, "Y = 0.2126729R + 0.7151522G + 0.0721750B")
    formula(doc, "Z = 0.0193339R + 0.1191920G + 0.9503041B")
    body(
        doc,
        "随后使用分段函数 f 计算 L、a、b。L 描述明度，a 描述红绿方向，b 描述黄蓝方向。项目和 OpenCV 使用的实现保持这一转换关系。",
    )
    formula(doc, "L* = 116f(Y/Yn) − 16")
    formula(doc, "a* = 500[f(X/Xn) − f(Y/Yn)]")
    formula(doc, "b* = 200[f(Y/Yn) − f(Z/Zn)]")
    picture(doc, lab_visual, "图 3-1  CIELAB 的亮度、红绿倾向和黄蓝倾向分解", 15.8)
    doc.add_heading("3.4  为什么上色使用 Lab", level=2)
    body(
        doc,
        "如果网络直接输出 RGB，亮度与颜色会相互耦合，网络可能通过改变像素明暗来得到更小的训练误差，进而改变人物结构和照片质感。"
        "将 L 固定为原图后，模型只需要决定 a、b，内容结构受到硬约束。这是本项目保持照片真实性的关键。",
    )

    doc.add_heading("4  图像降噪原理", level=1)
    doc.add_heading("4.1  高斯滤波", level=2)
    body(
        doc,
        "高斯滤波对邻域按空间距离加权，距离中心越远权重越小。它能平滑随机噪声，但会把边缘一起平均，导致五官、文字和建筑边界变软。",
    )
    doc.add_heading("4.2  中值滤波", level=2)
    body(
        doc,
        "中值滤波取邻域像素的中位数，对孤立黑点、白点和椒盐噪声特别有效。缺点是可能破坏细小纹理，不适合直接作为主要降噪方法处理人物照片。",
    )
    doc.add_heading("4.3  双边滤波", level=2)
    body(
        doc,
        "双边滤波同时考虑空间距离和像素值差。其权重可表示为：",
    )
    formula(doc, "w(i,j) = exp(−||p_i−p_j||² / 2σ_s²) × exp(−(I_i−I_j)² / 2σ_r²)")
    body(
        doc,
        "第一个指数让近邻权重大，第二个指数让亮度相近的像素权重大。跨越强边缘的像素亮度差很大，权重接近 0，因此边缘得以保留。"
        "公网版使用 5×5 双边滤波，并预计算空间权重和亮度差查找表。",
    )
    doc.add_heading("4.4  非局部均值 NLM", level=2)
    body(
        doc,
        "非局部均值不仅比较单个像素，还比较以像素为中心的图像块。若两个图像块相似，即使位置相隔较远，也会参与加权平均。"
        "这比双边滤波更适合胶片颗粒，因为颗粒在空间上随机，而真实结构在许多位置重复出现。",
    )
    formula(doc, "NL[v](i) = Σ_j w(i,j)v(j) / Σ_j w(i,j)")
    formula(doc, "w(i,j) = exp(−||patch_i−patch_j||² / h²)")
    body(
        doc,
        "h 越大，降噪越强但细节越容易被抹平。本地版先使用 Laplacian 中位绝对偏差估计颗粒水平，再自适应选择 h=6～12。"
        "为控制时间，NLM 在长边不超过 1000 像素的图上运行，随后三次插值回原分辨率。",
    )
    doc.add_heading("4.5  降噪与锐化冲突", level=2)
    body(
        doc,
        "锐化增强高频细节，也会重新放大残余颗粒。因此高噪声照片应先开启降噪并降低锐化；清晰但略糊的照片可降低降噪并适当锐化。"
        "优化的实测结果是：本地版高频噪声下降约 19%～82%，公网版开关降噪的平均像素差约 3.7。",
    )
    picture(doc, ROOT / "showcase" / "denoise-comparison.jpg", "图 4-1  降噪关闭与开启的实际视觉对比", 15.5)

    doc.add_heading("5  对比度与细节增强", level=1)
    doc.add_heading("5.1  直方图均衡", level=2)
    body(
        doc,
        "直方图均衡重新分配亮度值，使灰度分布更均匀。它可改善整体发灰，但全局统计容易造成局部过曝并放大噪声。",
    )
    doc.add_heading("5.2  CLAHE", level=2)
    body(
        doc,
        "限制对比度自适应直方图均衡（CLAHE）把图像分成多个局部区域，分别均衡并限制最大增益。它能改善局部明暗不均，"
        "相比全局均衡更适合老照片。参数包括 tileGridSize 和 clipLimit，过大会引入光晕和纹理噪声。",
    )
    doc.add_heading("5.3  线性对比度", level=2)
    formula(doc, "I_out = (I_in − 128) × k + 128")
    body(doc, "k<1 降低对比，k>1 提高对比。k 过大时高光和阴影会截断，因此应适度调节。")
    doc.add_heading("5.4  Unsharp Mask 锐化", level=2)
    formula(doc, "detail = I − GaussianBlur(I, σ)")
    formula(doc, "I_sharp = I + amount × detail")
    body(
        doc,
        "Unsharp Mask 只增强高频部分。适当使用时能突出眼睛、发丝、衣料和建筑边缘；过强会在边缘产生白边，并把颗粒重新放大。",
    )

    doc.add_heading("6  深度学习上色原理", level=1)
    doc.add_heading("6.1  颜色概率先验", level=2)
    body(
        doc,
        "模型从大量彩色图中学习“语义—颜色”关系，例如皮肤、树叶、天空、木材和石材的常见颜色。黑白输入无法提供唯一答案，"
        "因此模型输出的是条件概率分布或连续颜色估计，而不是确定事实。",
    )
    doc.add_heading("6.2  卷积与语义特征", level=2)
    body(
        doc,
        "卷积核在图像上滑动，提取边缘、纹理和局部模式。浅层特征主要是线条和亮度变化，深层特征逐渐对应头发、脸部、衣服、"
        "树木和建筑等类别。感受野越大，模型越能理解当前区域的语境。",
    )
    doc.add_heading("6.3  空洞卷积与跳跃连接", level=2)
    body(
        doc,
        "空洞卷积在不增加参数量的情况下扩大感受野，使模型看到更大范围。跳跃连接把浅层空间细节传递到上采样阶段，"
        "帮助恢复眼睛、衣物边界和小物体轮廓。整体结构具有全卷积和编码器—解码器特征。",
    )
    doc.add_heading("6.4  本项目模型结构", level=2)
    table(
        doc,
        ["层级", "输入", "主要操作", "输出与作用"],
        [
            ["输入层", "L 亮度", "归一化到 0～100", "1×1×256×256"],
            ["编码阶段", "单通道亮度", "卷积、ReLU、下采样", "提取局部和语义特征"],
            ["深层上下文", "多通道特征", "空洞卷积、跳跃连接", "扩大感受野并保留细节"],
            ["解码阶段", "深层特征", "上采样、特征融合", "恢复空间位置"],
            ["颜色输出", "高维特征", "1×1 卷积", "1×2×256×256 的 a/b"],
        ],
        widths=[3.0, 3.3, 5.5, 4.2],
    )
    doc.add_heading("6.5  上采样与亮度重组", level=2)
    body(
        doc,
        "颜色结果在 256×256 上生成，通过双线性或 Cubic 插值恢复到原图尺寸。最终组合为：",
    )
    formula(doc, "Lab_output = [L_original, a_pred, b_pred]")
    formula(doc, "RGB_output = LabToRGB(Lab_output)")
    body(
        doc,
        "这使网络只负责颜色猜测，原始明暗结构继续决定人物形态。三组样例的输出亮度 MAE 约为 5.7～7.2，说明照片构图和明暗变化没有被明显改写。",
    )
    picture(doc, flow, "图 6-1  项目从输入到输出的完整处理链", 15.6)

    doc.add_heading("7  项目参数与数学含义", level=1)
    table(
        doc,
        ["参数", "实现方式", "主要影响", "建议"],
        [
            ["上色强度", "彩色图与灰度图线性混合", "决定彩色与黑白的比例", "人物 80%～95%"],
            ["饱和度", "保持亮度放大色差", "决定颜色鲜艳程度", "默认 100%～115%"],
            ["暖色倾向", "提高红黄、降低蓝", "历史照片色彩温度", "轻微暖色即可"],
            ["细节对比", "CLAHE/线性对比", "局部细节和明暗分离", "噪点高时降低"],
            ["锐化", "Unsharp Mask", "边缘与纹理清晰度", "降噪开启时降低"],
            ["智能降噪", "自适应 NLM/双边滤波", "颗粒、扫描噪声", "老照片默认开启"],
        ],
        widths=[2.8, 4.8, 4.6, 4.0],
    )
    body(
        doc,
        "参数后处理不需要再次运行神经网络。首次推理后缓存色彩底图，用户调整参数时只做矩阵混合、CSR/对比和锐化，"
        "因此本地版参数预览约 50～100 毫秒，浏览器版约 0.1 秒。",
    )

    doc.add_heading("8  工程实现与性能优化原理", level=1)
    doc.add_heading("8.1  本地 Flask 流程", level=2)
    body(
        doc,
        "本地服务由 Flask 接收 multipart 上传，Pillow 解码并纠正 EXIF 方向，OpenCV 完成 Lab 处理，ONNX Runtime 执行模型。"
        "Waitress 负责多线程 HTTP 服务，结果写入本地 var/outputs。",
    )
    doc.add_heading("8.2  浏览器 WebAssembly 流程", level=2)
    body(
        doc,
        "GitHub Pages 不能执行 Python/Flask，因此网页版把模型下载到浏览器，通过 ONNX Runtime Web 在 WebAssembly 中执行。"
        "照片只存在于内存和 Canvas 中，不会上传服务器。模型推理放入 Web Worker，主线程负责动画、进度和用户操作，避免页面冻结。",
    )
    doc.add_heading("8.3  FP16 与 INT8 压缩", level=2)
    body(
        doc,
        "FP32 模型约 129.9 MB，FP16 约 65.0 MB，INT8 约 40.8 MB。INT8 在当前 CPU 上推理约 8.8 秒，原因是动态量化算子没有获得足够"
        "加速，反而增加反量化开销。FP16 推理约 0.64 秒，与 FP32 的颜色通道平均误差约 0.49，因此最终选择 FP16。",
    )
    doc.add_heading("8.4  降噪与推理并行", level=2)
    body(
        doc,
        "本地版的降噪和神经网络推理互不依赖。系统把自适应降噪放入单独线程，同时执行 ONNX 推理，最后合并降噪 L 和预测 a/b。"
        "优化后本地常见照片处理时间约 0.5～1.2 秒。",
    )
    doc.add_heading("8.5  JPEG 输出", level=2)
    body(
        doc,
        "PNG 适合无损图像，但 200 万像素结果编码约需 258 毫秒，文件约 2.7 MB。JPEG 质量 94 编码约 81 毫秒，文件约 0.4 MB，"
        "对网页预览和课堂下载更合适。",
    )
    picture(
        doc,
        ROOT / "showcase" / "interface-live-preview.png",
        "图 8-1  本地与公网版本共享的交互界面",
        15.5,
    )

    doc.add_heading("9  图像修复、超分辨率与人脸恢复", level=1)
    doc.add_heading("9.1  传统 Inpainting", level=2)
    body(
        doc,
        "Telea 方法从缺损边界向内传播梯度；Navier–Stokes 方法利用等照度线连续性；PatchMatch 在图像内部寻找重复纹理块。"
        "OpenCV 的 cv2.inpaint 提供 Telea 和 NS 两种快速方法，适合小划痕，但大面积破损容易模糊。",
    )
    doc.add_heading("9.2  深度学习 Inpainting", level=2)
    body(
        doc,
        "深度修复网络输入损坏图和掩码，通过编码器理解上下文，再由解码器生成缺失内容。GAN、感知损失和扩散模型可用于增强纹理，"
        "但也会引入“生成内容是否真实”的不确定性。",
    )
    doc.add_heading("9.3  超分辨率", level=2)
    body(
        doc,
        "传统双三次插值只能放大已有像素；SRCNN、ESPCN、EDSR 学习低清到高清的映射；Real-ESRGAN 进一步针对真实退化。"
        "上色与超分可以串行，也可以联合训练，但计算量会明显增加。",
    )
    doc.add_heading("9.4  人脸恢复", level=2)
    body(
        doc,
        "人脸具有强结构先验，GFPGAN、CodeFormer 等模型可利用人脸关键点、身份特征和生成先验恢复眼睛、牙齿和皮肤。"
        "它们适合低清人像，但也可能改变人物身份特征，因此必须保留前后对比和人工审核。",
    )

    doc.add_heading("10  评价指标与结果分析", level=1)
    doc.add_heading("10.1  色彩丰富度", level=2)
    formula(doc, "rg = R − G")
    formula(doc, "yb = 0.5(R + G) − B")
    formula(doc, "colorfulness = sqrt(std(rg)² + std(yb)²) + 0.3sqrt(mean(rg)² + mean(yb)²)")
    body(
        doc,
        "该项目用色彩丰富度判断上色结果是否已经摆脱灰度。三张样例从 0 分别提升到约 23.5、30.8 和 17.5。"
        "但数值高不代表颜色正确，仍须人工检查肤色和背景。",
    )
    doc.add_heading("10.2  平均饱和度", level=2)
    body(
        doc,
        "转换到 HSV 后计算 S 的平均值。人物样例约 27%，多人物纪实约 29%，街景约 15%。数值过高通常意味着颜色过度鲜艳。",
    )
    doc.add_heading("10.3  亮度 MAE", level=2)
    formula(doc, "MAE_L = mean(|L_out − L_in|)")
    body(
        doc,
        "本项目三组样例的亮度 MAE 约 5.7～7.2，数值较小说明输出仍保持原图明暗结构。若 MAE 很大，可能意味着对比增强过强或图像内容被改写。",
    )
    doc.add_heading("10.4  人工检查重点", level=2)
    for text in (
        "肤色是否偏绿、偏红或出现色块；",
        "眼睛、牙齿和文字是否保持中性；",
        "衣物是否出现不合常理的高饱和颜色；",
        "人物轮廓和建筑直线是否被上色模型改变；",
        "降噪后皮肤、衣料和文字细节是否被抹掉；",
        "锐化后是否出现白边或再次放大的颗粒。",
    ):
        bullet(doc, text)

    doc.add_heading("11  工具、代码与职责映射", level=1)
    table(
        doc,
        ["工具/技术", "主要职责", "项目位置"],
        [
            ["PyTorch", "加载官方 SIGGRAPH'17 权重并导出 ONNX", "离线模型构建"],
            ["ONNX / ONNX Runtime", "本地跨平台 CPU 推理", "src/colorizer.py"],
            ["OpenCV", "Lab 转换、NLM、CLAHE、锐化、缩放", "src/colorizer.py"],
            ["Pillow", "图片解码、EXIF 方向、格式处理", "app.py"],
            ["NumPy", "矩阵混合、统计和指标", "src/colorizer.py"],
            ["Flask / Waitress", "上传 API、参数预览和文件服务", "app.py、run.py"],
            ["ONNX Runtime Web", "浏览器 WebAssembly 模型推理", "web/worker.js"],
            ["Web Worker", "避免推理阻塞 UI 主线程", "web/worker.js、web/app.js"],
            ["Canvas2D", "图像分辨率、像素合成和下载", "web/app.js"],
            ["GitHub Actions/Pages", "公网静态部署和自动发布", ".github/workflows/pages.yml"],
            ["pytest", "模型、API、降噪和输入校验测试", "tests/"],
        ],
        widths=[3.8, 6.6, 5.8],
    )

    doc.add_heading("12  结论", level=1)
    body(
        doc,
        "本项目的核心不是简单套用一个上色滤镜，而是围绕“颜色推断但结构不变”建立完整流程：Lab 分离保护亮度，深度模型预测语义颜色，"
        "自适应 NLM/双边滤波抑制老照片噪声，CLAHE 与 Unsharp Mask 改善细节，最后通过缓存、并行、ONNX 和 Web Worker 实现可交互部署。",
    )
    body(
        doc,
        "项目也明确了技术边界：上色不等于真实历史还原，去噪不等于划痕修复，锐化不等于超分辨率。后续若继续扩展，应依次接入掩码检测、"
        "Inpainting、人脸修复和超分辨率，并在每一步保持可对比、可回退和可人工审核。",
    )

    doc.add_heading("附录  术语表", level=1)
    table(
        doc,
        ["术语", "含义"],
        [
            ["L", "Lab 中的明度通道"],
            ["a/b", "红绿、黄蓝颜色倾向通道"],
            ["NLM", "非局部均值降噪，通过相似图像块加权"],
            ["CLAHE", "限制对比度的自适应直方图均衡"],
            ["Inpainting", "对缺失区域进行内容填充"],
            ["Super Resolution", "超分辨率，从低清推断高清细节"],
            ["WASM", "WebAssembly，浏览器中的高性能二进制运行时"],
            ["FP16", "16 位浮点权重，降低模型体积"],
            ["INT8", "8 位整数量化，体积更小但速度取决于算子支持"],
        ],
        widths=[4.0, 11.6],
    )


def build() -> None:
    ASSETS.mkdir(parents=True, exist_ok=True)
    font_manager.fontManager.addfont(r"C:\Windows\Fonts\msyh.ttc")
    plt.rcParams["font.family"] = "Microsoft YaHei"
    plt.rcParams["axes.unicode_minus"] = False

    flow = make_flow_chart()
    lab_visual = make_lab_visual()
    doc = Document()
    configure_document(doc)
    add_cover(doc)
    add_intro(doc)
    add_content(doc, flow, lab_visual)

    doc.core_properties.title = "老照片修复与上色技术原理详解"
    doc.core_properties.subject = "照片修复、深度学习上色、工程部署与性能优化"
    doc.core_properties.author = "谭娜、李波溶、燕佳鑫"
    doc.core_properties.keywords = "老照片上色, 图像修复, Lab, NLM, ONNX, WebAssembly"
    doc.save(OUTPUT)
    print(OUTPUT)


if __name__ == "__main__":
    build()
