# 模型说明

本项目使用的部署模型为 `siggraph17-fp16.onnx`，约 65 MB。

- 论文：Richard Zhang, Phillip Isola, Alexei A. Efros. *Colorful Image Colorization*. ECCV 2016.
- 项目：Richard Zhang. *Deep Learning Based Image Colorization* (SIGGRAPH 2017 版本).
- 官方项目：<https://github.com/richzhang/colorization>
- 官方结构：`colorizers/siggraph17.py`
- 官方权重：`siggraph17-df00044c.pth`
- 权重镜像：<https://storage.openvinotoolkit.org/repositories/open_model_zoo/public/2022.1/colorization-siggraph/siggraph17-df00044c.pth>
- 部署格式：FP16 ONNX opset 17，输入 `1 × 1 × 256 × 256` 亮度，输出 `1 × 2 × 256 × 256` 的 `a/b` 色彩通道。
- SHA-256：`911D007D0B2A701E90FE1C8D5E8EA21FBEBC5EC07E75F88A4D0378CFBA4A935E`

FP16 ONNX 文件由官方 PyTorch 权重离线导出并压缩。运行项目时只需要 ONNX Runtime，不需要安装 PyTorch；与 FP32 模型相比，色彩通道平均误差约 0.49。

原作者代码采用 BSD 2-Clause 许可证，完整文本见项目根目录 [LICENSE](../LICENSE)。
