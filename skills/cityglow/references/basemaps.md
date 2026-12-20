# 寻找卫星底图

## 已有图从何而来

优先读取成片同名 JSON。`sources.rasters` 记录云端资源，`rgb_*.tif` 对应白天真彩色影像，`dem_*` 是高程，`cover_*` 是土地覆盖。`sources.files` 记录本地裁切文件的 SHA-256。旧图用原下载缓存复现最可靠。重新搜索可能返回更新的影像。卫星拍摄日取自影像 ID 或 STAC 的 datetime，和下载、渲染日期各自独立。

## 用命令搜索

下文 `$S` 是技能目录。按目标选择一条命令。仅检索不需要编译器，不下载路网。默认只返回元数据，`--inspect N` 读取排名靠前的 N 景中与范围相交的原生数据块，生成 GeoTIFF 和可直接查看的 RGB PNG。

```bash
python "$S/scripts/run.py" search --preset tunxi --dates 2026-01-01 2026-01-31 --max-cloud 8 --top 5 --inspect 2 --output basemaps/tunxi
python "$S/scripts/run.py" search --city "Nanjing, Jiangsu, China" --radius 6 --resolution 3840x2400 --max-cloud 10 --inspect 2 --output basemaps/nanjing
python "$S/scripts/run.py" search --center 29.709 118.3008 --radius 1.91 --resolution 3840x2560 --angle 0 --dates 2026-01-01 2026-01-31 --max-cloud 8 --output basemaps/oldtown
```

1. 用用户提供的 WGS84 坐标优先，命令的顺序是纬度、经度。地名尽量包含省和国家。对照地标、河口或车站判断同名城市。输出目录可按城市和月份区分，避免覆盖旧的 `candidates.json`。
2. 长边一半为 `--radius`，单位 km。按成片的横竖比和旋转角计算外包框，预留 150 米。检索范围比成片略大。STAC 的 bbox 顺序为西经度、南纬度、东经度、北纬度。
3. 在 [Earth Search](https://earth-search.aws.element84.com/v1) 搜索 `sentinel-2-l2a`，日期包含 UTC 首尾两天。默认整景云量上限为 8%。每次取一页，最多检查 80 项，默认列出前 6 项。若 `has_more` 为真，分月或分周缩短区间再比较。没有候选时可换月份或把上限放宽到 15–25%。用户已限定的时间和云量保持不变，若没有符合的结果就说明原因。
4. 查看 `candidates.json`。记录含可重复的查询 URL、取景范围、候选 ID、日期、整景云量、覆盖率、STAC 元数据、缩略图和真彩色 TIFF 地址。优先 `full_frame=true`，再比较整景云量与日期。覆盖率按影像足迹与取景外包框的经纬度面积比估算。它不能保证每个像素都有效。非黑像素占比也不能代替云检测。
5. 打开候选的本地 PNG，先看目标街区，再看四角。排除云、薄雾、云影、雪、缺行、过暗山谷或异常水位。路网与屋顶错位时复核坐标系和采集年份。若只需底图，在这里交付 GeoTIFF、PNG、影像 ID 和查询清单。原生 PNG 保留 RGB 数值，坐标信息保存在 GeoTIFF。
6. 若继续渲染，使用相同的取景和选中的 `--scene-id`。首次准备新场景时需要获取 OSM 等其余图层。指定影像有较大空洞会报错。没有单景覆盖时，优先缩小范围或更换候选。普通非预设区域不指定 ID 时支持自动拼接，可能存在日期或色差；若用户严格指定拍摄日期，避免退回自动跨日拼接。

```bash
python "$S/scripts/run.py" --preset tunxi --scene-id S2C_50RPT_20260115_0_L2A --daylight --output output/tunxi.png
```

`--daylight` 额外产生缓存影像原生 RGB 副本、重投影到成片范围的白天图和左昼右夜的对照图。原生副本有时包含预设缓存的更大范围。切换候选时使用不同输出文件名。`--offline` 搜索复用相同检索条件，若同时加 `--inspect`，还需要原输出目录中已有对应的 TIFF。

## 手工搜索与交叉核对

- 在 [Copernicus Browser](https://browser.dataspace.copernicus.eu/) 定位地名或坐标，缩放到目标区域，筛选 Sentinel-2、L2A、日期与云量，选 True Color 查看。可按日期和 MGRS 瓦片号与候选清单核对。网页上显示的产品长名称与 Earth Search 的 ID 格式可能不同。
- [直接查看屯溪 2026 年 1 月的目录查询](https://earth-search.aws.element84.com/v1/search?collections=sentinel-2-l2a&bbox=118.25734,29.67996,118.35669,29.73922&datetime=2026-01-01T00:00:00Z%2F2026-01-31T23:59:59Z&limit=80) 后，在每条记录找 `properties.eo:cloud_cover`、`geometry` 和 `assets.visual.href`。这个链接保留所有云量，便于比较。手动查询可替换 bbox 和日期。若目录不可用，可用关键词 `Sentinel-2 L2A 50RPT 2026-01-15 Earth Search` 查索引，并回到源站验证日期与授权。
- [AWS 公开影像说明](https://registry.opendata.aws/sentinel-2-l2a-cogs/)和[屯溪示例元数据](https://earth-search.aws.element84.com/v1/collections/sentinel-2-l2a/items/S2C_50RPT_20260115_0_L2A)。真彩色 TCI 使用红、绿、蓝波段。直接下载整景的体积通常远高于按范围读取。其他平台需分别核对可下载范围、署名和再分发条件。

## 屯溪实测

2026 年 1 月，云量上限 8%，屯溪横版预设共检出 4 景。50RPU 两景只覆盖约 5.44%，尽管云量很低也不适合单独使用。50RPT 的 1 月 10 日和 15 日均覆盖全框，10 日东侧山坡有薄雾，15 日更清晰。采用 `S2C_50RPT_20260115_0_L2A`，原生像元 10 米。成片的建筑边缘和窗灯细节来自矢量数据与程序化渲染。
