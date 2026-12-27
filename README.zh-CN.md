# netbox-drawio

[English](README.md) | [简体中文](README.zh-CN.md)

基于 **NetBox 4.7+** 拓扑数据的自动化**中英双语（ZH/EN）**网络架构图生成插件。

- **零第三方 Python 依赖**（`dependencies = []`，纯标准库实现）
- **跨平台支持**（Linux / macOS / Windows）
- **双模式运行**：NetBox Web 插件界面（`/plugins/drawio/`）+ 独立 CLI（`netbox-drawio`）

## 功能特性

- **逻辑网络架构图**：自动识别二层扁平 / 三层分层架构，支持简洁直连（`straight`）与全图 90° 正交（`orthogonal`）双走线模式、轻圆角（`rounded`）与直角（`sharp`）拐角切换。
- **物理网络架构图**：多平面分色、拓扑自适应布局、动态服务器端口定位、LACP/Bond 聚合椭圆与编号块标注。
- **安全架构图**：纯数据驱动安全域边界、真实线缆链路与审计流向展示。
- **机柜立面图**：合并 `.drawio` 附机柜页，同时支持调用 NetBox 原生机柜立面 SVG 导出及 A3 横向矢量 PDF 归档。
- **主动避障与自检布局引擎**：内置面向节点、标签与分区边框的正向避障布线与 XML 几何自检器，消除贴边线、平行线粘连与标签重叠。
- **动态自闭环图例与图签**：按当前页面实际渲染元素自动生成图例，支持版本号、编制/审核信息与修改记录。
- **拓扑自动审查与配套附表**：输出连通性、冗余、带宽标注、机柜 U 位间距等检查结果及 Markdown 配套附表。
- **中英双语切换（`zh` / `en`）**：Web 界面右上角一键切换，CLI 支持 `--lang {zh,en}`。

## 兼容性矩阵

完整兼容说明见 [COMPATIBILITY.md](COMPATIBILITY.md)：

| 操作系统 | NetBox 版本 | 插件版本 | Python 版本 | 第三方依赖 |
| --- | --- | --- | --- | --- |
| Linux / macOS / Windows | 4.7.x | 1.1.x | 3.10 – 3.12 | 无（纯标准库） |

## 安装方式

### 方式 A：直接安装 GitHub Release Wheel（推荐）

```bash
pip install https://github.com/thly918/netbox-drawio/releases/download/v1.1.0/netbox_drawio-1.1.0-py3-none-any.whl
```

### 方式 B：从源码安装

```bash
pip install git+https://github.com/thly918/netbox-drawio.git@v1.1.0
```

在 `netbox-docker` 中可将上述 `.whl` 链接写入 `plugin_requirements.txt` 并重新构建镜像。

### 启用插件

1. 在 `configuration/plugins.py` 中启用：

```python
PLUGINS = [
    "netbox_drawio",
]

PLUGINS_CONFIG = {
    "netbox_drawio": {},
}
```

2. 初始化自定义字段与选项集（幂等操作，保留现有 `arch_*` 字段名以无缝兼容存量数据）：

```bash
python manage.py init_drawio_fields
```

*（旧命令 `python manage.py init_arch_drawio_fields` 作为兼容别名继续保留。）*

3. 收集静态资源并重启 NetBox：

```bash
python manage.py collectstatic --no-input
```

## 使用方法

### Web 界面

登录 NetBox 后进入 **NetBox Draw.io → Generate Architecture Diagrams**（路径：`/plugins/drawio/`）：

- 页面右上角可切换 **中文** / **English**（支持 `?lang=zh` / `?lang=en`，未指定时自动按 `LANGUAGE_CODE` / `Accept-Language` 检测）；
- 支持单图独立下载（逻辑 / 物理 / 安全 `.drawio`、原生机柜立面 `.svg`）；
- 支持多页合并导出 `.drawio`、配套附表 `.md` 及可选 A3 矢量 `.pdf`。

### CLI 命令行

配置 `NETBOX_URL` 与 `NETBOX_TOKEN` 后调用 `netbox-drawio`：

```bash
# 中文导出合并图、单图、原生机柜 SVG、PDF 与附表
netbox-drawio --lang zh --site <site-slug> --split --with-rack-svg --pdf --with-appendix --out-dir ./output

# 英文输出 + 全图 90° 正交走线与直角拐角
netbox-drawio --lang en --site <site-slug> --routing orthogonal --corner-style sharp --out-dir ./output

# 仅执行拓扑与几何审查（不写文件）
netbox-drawio --lang zh --site <site-slug> --check-only
```

可通过环境变量 `NETBOX_DRAWIO_LANG` 设置默认语言（`zh` 或 `en`）。

## 可选：内部矢量 PDF 渲染服务

如需在 Web 页面导出 A3 矢量 PDF，可在安装了 Chromium / Google Chrome / Microsoft Edge 且放置了本地 `netbox_drawio/assets/viewer-static.min.js` 的宿主机上运行：

```bash
python3 -m netbox_drawio.pdf_service
```

环境变量：

- `NETBOX_DRAWIO_PDF_PORT`（兼容 `ARCH_PDF_PORT`）：监听端口（默认 `18089`）。
- `NETBOX_DRAWIO_PDF_BIND_HOSTS`（兼容 `ARCH_PDF_BIND_HOSTS`）：绑定地址列表；未设置时默认仅绑定 `127.0.0.1`（Linux 下若 `172.17.0.1` 可绑定则自动加入），拒绝绑定 `0.0.0.0` / `::` / `*`。
- `NETBOX_DRAWIO_PDF_SERVICE_URL`（兼容 `ARCH_PDF_SERVICE_URL`）：NetBox 容器访问渲染服务的 URL（默认 `http://host.docker.internal:18089/render-pdf`）。
- `NETBOX_DRAWIO_CHROMIUM`（兼容 `ARCH_PDF_CHROMIUM`）：手动指定浏览器可执行文件路径。
- `NETBOX_DRAWIO_VIEWER_JS`：手动指定 `viewer-static.min.js` 路径。

> `viewer-static.min.js` 仅用于本地无头浏览器渲染，不随 `.whl` / `.tar.gz` 分发包打包。

## 开发与测试

运行跨平台离线合成拓扑矩阵测试（同时覆盖 `zh` 与 `en`，无需启动 NetBox）：

```bash
PYTHONPATH=. python3 tests/test_layout_and_export.py synthetic
```

## 开源协议

本项目采用 [Apache License 2.0](LICENSE) 开源协议。
