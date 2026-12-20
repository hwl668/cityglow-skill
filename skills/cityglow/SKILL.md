---
name: cityglow
description: 基于真实地理数据搜索、筛选和下载 Sentinel-2 白天卫星底图，或用城市路网、水系、建筑轮廓渲染暖金道路与冷色楼群的俯瞰夜景。用于指定城市或坐标的卫星图检索、城市夜景壁纸、街区特写、昼夜对照、批量出图与复现。实际夜光观测或光污染测量需另用观测数据。
license: MIT
---

# CityGlow

以用户的工作目录为输出位置。下文 `$S` 指本技能所在目录的绝对路径，命令中的路径带空格时保留引号。不要把技能的安装目录当作项目缓存。

## 选择任务

- 要找白天卫星图、筛选日期、核实底图来源或下载原始地理影像时，先读[检索与选片](references/basemaps.md)。只找图就执行 `search`，交付影像和清单后结束。若只是追溯旧图，先查看同名 JSON 的 `sources.rasters` 与 `sources.files`，保留原日期和影像 ID。
- 要夜景时，先确认城市或地标。城市不明确时利用上下文或已有地理数据消歧。已有预设可直接使用。新地点或指定时间、季节时先按上述检索流程查找候选影像。根据用户选择或覆盖率与目视检查选定影像。
- 细节控制、批量和故障排查见[渲染说明](references/rendering.md)。署名见[来源](references/data.md)。

## 运行

```bash
python "$S/scripts/run.py" --doctor
python "$S/scripts/run.py" search --preset tunxi --dates 2026-01-01 2026-01-31 --max-cloud 8 --inspect 2
python "$S/scripts/run.py" --preset tunxi --scene-id S2C_50RPT_20260115_0_L2A --draft --output output/tunxi.png
python "$S/scripts/run.py" --preset tunxi --scene-id S2C_50RPT_20260115_0_L2A --daylight --verify --output output/tunxi.png
```

优先用现成的 Python 3.12 环境，缺依赖时入口可用 uv 隔离运行。默认缓存为工作目录的 `.cityglow/cache`。已有 CityGlow 项目时检查其 `cache/<城市>/sources.json`，可用 `--cache` 直接复用。离线请求遵守 `--offline`，检索需已有相同条件的清单，渲染需已准备相应地理场景。留意首次联网会向服务发送搜索地名或取景范围。

## 取景与验收

1. 在正俯视下保留地理结构。关注楼体时，优先以目标街区为中心把长边收至约 3–8 公里，使用 `--architecture`。要求严格正俯视时设置 `--tilt 0`。需展示侧墙时才选择倾斜。缺编译器可用 `--basic` 并告知细节差异。
2. 用同一中心、比例、朝向、影像 ID 和种子试渲染。查看 `-draft.png`，检查城市辨识度、桥和河岸位置、是否被云层遮挡。若建筑密集成点，另取小范围进行真实重渲染。改变比例后重新确认影像能覆盖新画面。
3. 去掉 `--draft` 输出目标尺寸，检查 `-preview.jpg` 和 `-detail.png`，读 JSON 的 `review.notes` 和 `sources.warnings`。若发现跨江道路断裂、屋顶过曝或地理错位，按渲染说明调整并复检。批处理先检查代表性构图。
4. 交付可打开的图片、原尺寸局部和参数文件。按需给出命令或昼夜对照。说明夜景为模拟，标明影像日期及来源，区分已知建筑、按亮斑补估的屋面、模拟灯光与楼高。不要将输出像素间距报成卫星原生分辨率。
