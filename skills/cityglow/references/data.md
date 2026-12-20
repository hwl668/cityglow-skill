# CityGlow 数据与署名

图片经过投影、裁切和程序化夜景调色。各图的精确来源、图层校验值和参数保存在同名 JSON 中。以下署名和授权适用于相应输入数据。公开使用图片时请在可见的相邻说明中保留相应来源。图片内嵌元数据可能被社交平台移除。

## 路网、水域、建筑、铁路、绿地和用地

© [OpenStreetMap contributors](https://www.openstreetmap.org/copyright)，数据库按 [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/) 提供。提取自 Geofabrik [安徽](https://download.geofabrik.de/asia/china/anhui.html) 和 [天津](https://download.geofabrik.de/asia/china/tianjin.html)。原始数据库经范围和标签筛选、几何修复与重投影。技能源码包不含地图数据库。单独提供的屯溪示例缓存中，OSM 派生数据库 `cache/tunxi/osm.parquet` 同样按 ODbL 1.0 提供。

## 补充建筑轮廓

Qian Shi, Jiajun Zhu, Zhengyu Liu, Haonan Guo, Mengxi Liu, Zihong Liu, Xiaoping Liu (2023). [A first high-quality vector data of buildings in East Asian countries based on a comprehensive large-scale mapping framework](https://doi.org/10.5281/zenodo.8174931). Zenodo, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。取合肥、黄山和天津图层，按范围选择、修复和转换坐标后在地面平面栅格化。

## 白天地表反射与水岸

Contains modified Copernicus Sentinel data (2026). [Sentinel‑2 L2A COGs](https://registry.opendata.aws/sentinel-2-l2a-cogs/) via Element 84 Earth Search, accessed 2026-12-18 and 2026-12-20. 屯溪为 S2C_50RPT_20260115_0_L2A，合肥为 S2B_50SNA_20261007_0_L2A，天津为 S2A_50SNJ_20261007_0_L2A。使用 10 m 真彩色波段估计地面和屋顶纹理。

## 土地覆盖

© ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021) processed by ESA WorldCover consortium.

Zanaga, D. et al. (2022). [ESA WorldCover 10 m 2021 v200](https://doi.org/10.5281/zenodo.7254221). [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) · [ESA 产品说明与署名](https://esa-worldcover.org/en/data-access)。裁切、重投影后将地类转为发光限制和密度权重。

## 高程与地表起伏

[Copernicus DEM GLO‑30](https://registry.opendata.aws/copernicus-dem/), accessed 2026-12-18 and 2026-12-20. 高程用于估计地表明暗。[数据说明和署名](https://dataspace.copernicus.eu/explore-data/data-collections/copernicus-contributing-missions/collections-description/COP-DEM)。

> produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved.

## 屯溪选景

参考黄山学院[三江口与屯溪老大桥](https://txhz.hsu.edu.cn/b2/82/c1953a45698/page.htm)核对镇海桥、黎阳与老街的位置关系。桥梁坐标与步行街线条来自 OSM。滨江灯光、未标注的楼高和部分屋面均为程序推测。

## 软件

Python、[OSMnx](https://osmnx.readthedocs.io/)、[GeoPandas](https://geopandas.org/)、[Pyosmium](https://docs.osmcode.org/pyosmium/latest/)、Shapely、PyProj、NumPy、OpenCV、Rasterio、GDAL、Pillow 和 PyArrow 等的使用版本见 [requirements.txt](../scripts/requirements.txt)。

GeoPandas 数据检查参考 Timothy Kassis, Vinayak Agarwal, Yuhuan He, Darshil Patel, Aubrey M. Brueckner (2026). [Scientific Agent Skills: A Library of Procedural Knowledge for Research Agents](https://doi.org/10.48550/arXiv.2609.00065)。
