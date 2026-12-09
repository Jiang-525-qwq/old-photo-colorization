# 拾色 · 老照片智能上色

《智能媒体技术基础》课程实践大作业，选题 03：老照片上色。

项目使用 Richard Zhang 等人的 SIGGRAPH'17 深度学习上色模型，通过 Web 界面上传黑白或泛黄老照片，自动预测 Lab 色彩空间中的 `a/b` 色彩通道，并保留原图亮度结构，生成可下载的彩色照片。

## 功能

- 拖放上传 JPG、PNG、WebP、BMP、TIFF 图片。
- 基于深度学习的自动上色，而不是固定滤镜或全图染色。
- 上色强度、鲜艳度、暖色倾向、自适应降噪、局部对比和锐化可调。
- 首次上色后，拖动参数会快速刷新结果图；模型结果被缓存，无需重复运行神经网络。
- 拖动分割线进行上色前后对比，可移动到画面的最左端和最右端。
- 显示处理耗时、模型推理耗时、色彩丰富度、饱和度和输出分辨率。
- 三张公有领域历史照片作为内置演示样例。
- 图片只在本机处理，模型可离线运行。
- 提供 Flask API、命令行批处理入口和自动化测试。

## 快速启动

Windows 下双击 `start.bat`。首次启动若没有虚拟环境，脚本会自动安装依赖。

也可以手动执行：

```powershell
cd old_photo_colorization
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python run.py
```

浏览器打开 <http://127.0.0.1:5000>。

环境要求：Python 3.10 及以上。服务启动时会加载并预热模型；普通 CPU 上一张约 200 万像素照片的本地处理时间通常为 0.5–1.2 秒，首次请求可能略慢。

## GitHub Pages 浏览器版

仓库包含一个无需 Python 后端的静态版本。GitHub Actions 会把页面、ONNX Runtime Web、示例图片和 FP16 模型打包到 GitHub Pages，模型推理直接在浏览器 WebAssembly 中完成，上传照片不会发送到任何服务器。

公开地址：

<https://jiang-525-qwq.github.io/old-photo-colorization/>

详细技术原理 Word 文档：

- [老照片修复与上色技术原理详解.docx](docs/老照片修复与上色技术原理详解.docx)
- [Markdown 版本](docs/照片修复与上色技术原理.md)

本地构建和检查：

```powershell
npm ci
python scripts/build_pages.py
python scripts/serve_pages.py --port 8010
```

浏览器首次需要下载约 65 MB 模型并初始化 WebAssembly；第一次上色通常需要约 10–15 秒，之后调节参数约 0.1 秒更新。为保证浏览器性能，网页版输出长边上限为 1200 像素。

模型加载和推理在 Web Worker 中执行，主线程会持续显示渲染动画、阶段说明、进度和计时；渲染按钮在处理期间自动禁用，避免重复发送请求。

## 使用方法

1. 拖入自己的照片，或选择内置示例。
2. 调整上色强度与色彩倾向；不确定时可先使用默认参数。
3. 点击“开始智能上色”。
4. 左右拖动对比线查看细节，满意后点击“下载彩色照片”。

默认参数适合多数人物和风景照片。若肤色过重，可降低“色彩鲜艳度”；若旧照片噪点明显，请开启“智能降噪”并适当降低锐化；若希望更接近历史照片质感，可适当增加暖色倾向。本地版会根据照片噪声估计自动选择非局部均值强度，网页版使用 5×5 双边滤波并切换完整的降噪彩色底图。

## 算法流程

1. 将图片统一解码，并用 Lab 色彩空间提取 `L` 亮度通道。
2. 可选快速非局部均值去噪，并通过 CLAHE 改善局部对比。
3. 将亮度缩放到 `256 × 256`，输入 SIGGRAPH'17 全卷积网络。
4. 网络预测与灰度结构对应的 `a/b` 色彩通道，使用双线性插值恢复原图尺寸。
5. 将色彩通道与原图亮度重新组合，并应用可调强度、饱和度、暖色、锐化等后处理。
6. 返回 PNG 结果及可量化指标。

模型只生成色彩，原图亮度作为最终输出的一部分被保留，因此不会重绘人物五官或改变照片构图。

## 项目结构

```text
old_photo_colorization/
├─ app.py                  Flask Web 服务与 API
├─ run.py                  Waitress 生产启动入口
├─ start.bat               Windows 一键启动
├─ src/
│  └─ colorizer.py         ONNX 模型加载、推理、增强和指标
├─ templates/index.html    Web 工作台
├─ static/                 样式与交互脚本
├─ models/siggraph17-fp16.onnx  已导出的离线上色模型
├─ samples/                公有领域演示照片
├─ showcase/               默认参数下的示例上色结果
├─ scripts/                命令行工具
├─ tests/                  pytest 自动化测试
└─ var/outputs/            运行时生成的上色结果
```

## API

`GET /api/health` 检查服务和模型状态。

`POST /api/colorize` 接收 `multipart/form-data`：

| 字段 | 范围 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `image` | 图片文件 | 必填 | 最大 20 MB |
| `strength` | 0–100 | 92 | 上色强度 |
| `saturation` | 50–180 | 105 | 色彩鲜艳度 |
| `warmth` | -30–30 | 0 | 向暖色或冷色偏移 |
| `contrast` | 0–100 | 25 | 局部对比增强 |
| `sharpen` | 0–100 | 30 | 锐化程度 |
| `denoise` | true/false | true | 是否降噪 |

示例：

```powershell
curl.exe -X POST http://127.0.0.1:5000/api/colorize `
  -F "image=@samples/portrait.jpg" `
  -F "strength=92" `
  -F "saturation=105"
```

`POST /api/adjust` 接收 JSON，用于基于第一次上色缓存快速刷新参数预览：

```json
{
  "result_id": "第一次上色接口返回的 result_id",
  "strength": 92,
  "saturation": 120,
  "warmth": 5,
  "contrast": 25,
  "sharpen": 30,
  "denoise": true
}
```

## 测试

```powershell
pip install -r requirements-dev.txt
pytest -q
```

测试覆盖模型加载、输出尺寸、上色效果、降噪效果、全灰度模式、参数边界、首页、健康检查、非法图片和完整 API 上传下载流程。

## 命令行

```powershell
python scripts/colorize_file.py samples/portrait.jpg output.jpg --strength 0.92
```

## 限制与改进方向

- 模型会根据训练数据推断颜色，无法得知历史照片中衣物的真实颜色。
- 人脸很小、遮挡较多或画面严重破损时，色彩判断可能有偏差。
- 当前使用全图级语义上色；后续可加入人脸分割、交互点提示、划痕修复和批量处理。
- 输出上限为 4096 像素长边，以控制普通电脑的内存与处理时间。

## 团队

- 组长：谭娜
- 组员：李波溶、燕佳鑫

模型、照片和开源代码的出处见 [models/README.md](models/README.md)、[samples/README.md](samples/README.md) 与 [ATTRIBUTIONS.md](ATTRIBUTIONS.md)。
