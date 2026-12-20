# 渲染与交付

以下路径以工作目录为基准。`$S` 是技能根目录。默认 `output/` 保存结果，`.cityglow/cache/` 缓存数据，`--cache` 可指定其他目录。相同输出路径会覆盖旧图，比较版本时请改文件名。

| 预设 | 内容 | 长边公里数 | 建筑倾角 |
| --- | --- | --- | --- |
| tunxi | 屯溪城区横图 | 9.24 | 0° |
| tunxi-portrait | 屯溪竖图 | 8.04 | 0° |
| sanjiangkou | 三江口和屯溪老街 | 3.82 | 10° |
| swan | 合肥天鹅湖 | 7 | 16° |
| oldtown | 合肥老城 | 10.8 | 0° |
| hefei | 合肥全景 | 37.6 | 0° |
| hefei-wide | 合肥 8K 横幅，基础模式 | 42.7 | 0° |
| tianjin | 天津中心，基础模式 | 28 | 0° |

内置配置位于 [configs](../scripts/configs)。预设命令不再传城市名。换城市用 `--city` 或 WGS84 `--center 纬度 经度`，不要继承另一座城市的预设中心。试图与定稿保持相同比例、经纬度和角度。

```bash
python "$S/scripts/run.py" --preset sanjiangkou --tilt 0 --focus 0.51 0.41 --output output/oldstreet.png
python "$S/scripts/run.py" --city "Nanjing, Jiangsu, China" --radius 5 --resolution 3840x2400 --architecture --riverfront --draft --output output/nanjing.png
python "$S/scripts/run.py" --center 31.812 117.221 --radius 3.5 --angle 8 --resolution 2160x3840 --architecture --tilt 12 --seed 314159 --output output/lake.png
python "$S/scripts/run.py" --batch "$S/scripts/configs/examples.json" --draft
```

## 参数和边界

- `--radius` 为长边一半，单位 km。每像素地面米数为 2000 × radius ÷ 长边像素。20 米宽的楼要占至少 8 像素，地面间距应不大于 2.5 米。正俯视沿用 UTM 网格，`--angle` 正值顺时针转图。单个 UTM 区附近的城市最合适。
- `--resolution` 接受 1080p、4K、8K、4096 或 宽x高。`--draft` 限长边 1440 并追加文件名后缀。`--tile` 默认为 1280，内存紧张可降至 768。底图、建筑缓冲和结果仍占整幅内存。
- `--architecture` 需要可在 PATH 找到的 C++17 g++。首次运行在技能代码旁编译模块。`--samples` 为 2 至 5 的单轴采样数。`--tilt` 范围 0–28°，非零时地面保持正交，屋顶根据估计楼高移动以展示侧墙。`--basic` 取消建筑与滨江增强，适合无编译器的设备。
- `--riverfront` 按河岸、桥梁、街名标签和邻近建成区分配照明。需要建筑模式。`--infill` 允许通过建成区影像亮斑推测部分缺失屋面，无法证实每栋建筑，可能误判硬化场地。屯溪预设已启用。严格使用矢量轮廓时复制配置，把 infill 设为 false，用 `--config` 运行。检查 `architecture.satellite_hints` 和 `known_levels`。多边形数量含缓冲区及分片，不等同楼栋数。
- `--roads`、`--buildings`、`--exposure`、`--bloom` 默认 1。强光吞掉屋顶时先减辉光和相应光源，再调曝光。公园串灯太密时减少道路增益，先看建筑和路网数据是否齐全。缺失的桥梁可能源于 OSM 标签，不要凭空连线。`--grain` 控制颗粒。固定 `--seed`、范围、数据版本和尺寸进行比较。
- `--focus 0.5 0.4` 取画面宽 50%、高 40% 处为局部中心，左上角为原点。未指定时自动选择街区。局部图最大 1280×720，按原图像素裁切。需要白天地表和昼夜对照用 `--daylight`。
- `--prepare` 只准备地理数据，`--verify` 核对已缓存文件，`--strict` 缺图层即报错。`--rebuild` 重建中间栅格，不重新下载。换数据版本请另指定缓存路径。渲染缓存和 STAC 查询缓存相互独立。
- 预设首次使用会请求 Geofabrik 区域 PBF、Zenodo 的东亚建筑、Copernicus DSM、WorldCover 和卫星图。其他城市依赖 OSMnx 查询，覆盖随地区而变。公共查询太慢时可指定本地 `--pbf 区域.osm.pbf`，缩小范围再试。首次取景、下载依赖和无缓存的检索需要网络。
- 批处理用 JSON 的 defaults 和 jobs，条目使用下划线键名并设不同 output，命令行覆盖配置。避免并行写同一缓存。输出 JSON 中的影像 ID、源文件 SHA-256、种子和版本用于追溯。线上数据会更新。
