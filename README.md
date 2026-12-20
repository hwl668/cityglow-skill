# CityGlow · 城市夜景 Skill

让 Codex 查找白天卫星影像，核对城市范围，再叠加真实路网、河流和建筑轮廓，渲染暖金道路与冷色楼群。可以只找底图，也可以完成选景、试渲染、高清输出和局部检查。

<a href="https://raw.githubusercontent.com/hwl668/cityglow-skill/main/examples/CityGlow-Tunxi.mp4">
  <picture>
    <source type="image/avif" srcset="examples/CityGlow-Tunxi.avif">
    <img src="examples/CityGlow-Tunxi.webp" width="1920" alt="屯溪入夜。卫星图过渡到地形与水系，路网和建筑依次亮起，镜头推向镇海桥与屯溪老街。">
  </picture>
</a>

**《屯溪入夜》** · 18 秒 · [原尺寸动图 · 1080p 30 fps](https://raw.githubusercontent.com/hwl668/cityglow-skill/main/examples/CityGlow-Tunxi.avif) · [下载配乐版 · 1080p 60 fps](https://raw.githubusercontent.com/hwl668/cityglow-skill/main/examples/CityGlow-Tunxi.mp4)

从一张白天的卫星图出发，看横江与率水勾出三江口。金色的灯光从镇海桥沿路网铺开，镜头沿新安江推进，停在屯溪老街上空。夜间照明与车灯是程序模拟，使用下方同一地区的地理数据。

<details>
<summary>查看同一范围的白天卫星图与夜景成片</summary>

![安徽黄山市屯溪区，左为白天卫星影像，右为程序模拟夜景](examples/Tunxi-day-night.jpg)

</details>

底图为 2026 年 1 月 15 日的 Sentinel‑2 真彩色影像。© OpenStreetMap contributors · Qian Shi 等 · Contains modified Copernicus Sentinel data (2026) · ESA WorldCover · Copernicus WorldDEM-30。[数据说明和完整署名](skills/cityglow/references/data.md)

## 安装

在 Codex 中粘贴这条指令即可从 GitHub 安装。

```text
$skill-installer 请安装 https://github.com/hwl668/cityglow-skill/tree/main/skills/cityglow
```

也可以[下载源码 ZIP](https://github.com/hwl668/cityglow-skill/archive/refs/heads/main.zip)，解压后把仓库中的 [skills/cityglow](skills/cityglow) 放到 `$CODEX_HOME/skills/cityglow`。未设置 CODEX_HOME 时放入用户主目录下的 `.codex/skills/cityglow`。目标层级应为 `skills/cityglow/SKILL.md`。如果已有同名安装，先确认需要保留的本地修改。

重启 Codex 后，可以这样使用。

> $cityglow 帮我找黄山市屯溪 2026 年 1 月云量低于 8% 的卫星底图，比较两张完整覆盖城区的原生预览，列出拍摄日期和下载链接。

> $cityglow 用选中的底图做屯溪横版夜景，保留正俯视，再给我老街的建筑局部和昼夜对照。

也能直接运行 CLI。入口可由 Python 3.10 及以上启动，渲染环境使用 Python 3.12。安装了 uv 时，入口会在当前环境不合适时调用 uv 解析并隔离安装 [依赖](skills/cityglow/scripts/requirements.txt)。也可以在独立的 Python 3.12 环境执行 `python -m pip install -r skills/cityglow/scripts/requirements.txt`。建筑模式另需支持 C++17 的 g++。本机验证环境为 Windows 与 MinGW-w64，无需 GPU。无编译器时在渲染命令加 `--basic`。

## 从仓库根目录运行

```bash
python skills/cityglow/scripts/run.py --doctor
python skills/cityglow/scripts/run.py search --preset tunxi --dates 2026-01-01 2026-01-31 --max-cloud 8 --inspect 2 --output basemaps/tunxi
python skills/cityglow/scripts/run.py --preset tunxi --scene-id S2C_50RPT_20260115_0_L2A --draft --output output/tunxi.png
python skills/cityglow/scripts/run.py --preset tunxi --scene-id S2C_50RPT_20260115_0_L2A --verify --daylight --output output/tunxi.png
```

- **检索** 读 [底图工作流](skills/cityglow/references/basemaps.md)，了解地名、经纬度、时间窗、云量、覆盖率、STAC 查询和 Copernicus Browser 手工选片。[实际查询清单](examples/tunxi-search.json)保留日期、坐标范围和资源 URL。清单中的本地裁切文件可由上述搜索命令生成。
- **出图** 读 [取景和渲染参数](skills/cityglow/references/rendering.md)。预设包括屯溪、三江口、合肥天鹅湖、合肥老城和天津。其他城市可用 `--city` 或 `--center`，建筑覆盖取决于当地数据。夜景和楼高包含模拟，不能据此估计能耗或判断夜间实况。
- **缓存** 首次联网查询会发送地名或空间范围。源码与 Skill 安装包均不含地图数据库。首次在线预备后可用 `--offline`。另有屯溪数据包时解压到工作目录，确认 `cache/tunxi/sources.json` 存在，依赖准备好后执行下一条命令。数据包用于复现预设，STAC 检索属于另一套缓存。

```bash
python skills/cityglow/scripts/run.py --preset tunxi --cache cache --offline --verify --daylight
```

## 查看建筑细节

![合肥天鹅湖，左为基础模式，右为带倾角的建筑模式](examples/Hefei-Comparison.jpg)

两张均以北纬 31.812、东经 117.221 为中心，范围 7 × 5.25 公里，原图 3840 × 2880，种子 314159。取左上角像素 (1844, 811) 开始的 790 × 630 区域并列。右侧使用天鹅湖预设的建筑光照、调色与 16° 倾角。左侧为原基础渲染默认增益。地图和图像来源见[署名](skills/cityglow/references/data.md)。

## 重现短片

短片使用两个图幅和同一份屯溪缓存。生成全景、近景时请保留预设尺寸、角度和同名 JSON 文件。下例在已安装渲染依赖的 Python 3.12 环境运行。若使用离线数据包，请在两条渲染命令上追加 `--cache cache --offline`，并在 `demo.py` 命令上追加 `--cache cache`。

```bash
python -m pip install -r tools/requirements-video.txt
python skills/cityglow/scripts/run.py --preset tunxi --verify
python skills/cityglow/scripts/run.py --preset sanjiangkou --verify
python tools/demo.py
python tools/preview.py
```

[地图动画](tools/demo.py)按地理坐标对齐两幅夜景和白天底图，从路网计算亮灯顺序，按弧长移动模拟车灯。[着色器](tools/reveal.frag)逐帧合成水岸、等高线、楼顶和灯光。[原创配乐](tools/soundtrack.py)用振荡器、滤波噪声和混响合成。MP4 包含音轨。[预览脚本](tools/preview.py)从原片直接导出 1080p、30 fps 的静音循环 AVIF，另存一份 WebP 供不支持 AVIF 的浏览器使用。三个文件均写入 `examples/`。

本机验证环境为 Windows、OpenGL 3.3、MinGW-w64 和系统字体。短片额外需要支持独立上下文的 OpenGL 3.3 驱动。中文标题优先用 Noto Serif SC，正文用微软雅黑，缺省文件名与替代字体见 [demo_type.py](tools/demo_type.py)。可用 `CITYGLOW_FONTS` 指向本机字体目录。若只制作静态夜景，无需安装视频依赖。

## 开发与打包

在安装依赖的 Python 3.12 环境执行。单元测试使用本地几何和模拟目录，不访问远程数据。

```bash
python tools/test.py
python tools/package.py
```

输出为 `dist/cityglow.zip` 和 `dist/CityGlow-Skill-source.zip`。安装包只含技能与渲染引擎。源码包额外带短片、动图、测试和制作脚本，不纳入编译结果、虚拟环境和工作缓存。程序和说明使用 [MIT](LICENSE)。地理数据与相关示例另见[来源](skills/cityglow/references/data.md)。
