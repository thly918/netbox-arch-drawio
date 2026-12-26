# netbox-arch-drawio

基于 **NetBox 4.7+** 拓扑数据的自动化网络架构图生成插件。零新增第三方 Python 依赖（纯标准库实现），支持 NetBox Web 插件界面与独立 CLI 双模式输出。

## 功能特性

- **逻辑网络架构图**：自动识别二层扁平 / 三层分层架构，支持简洁直连（`straight`）与全图 90° 正交（`orthogonal`）双走线模式、轻圆角（`rounded`）与直角（`sharp`）拐角切换。
- **物理网络架构图**：多平面分色、拓扑自适应布局、动态服务器端口定位、LACP/Bond 聚合椭圆与编号块标注。
- **安全架构图**：纯数据驱动安全域边界、真实线缆链路与审计流向展示。
- **机柜立面图**：合并 `.drawio` 附机柜页，同时支持调用 NetBox 原生机柜立面 SVG 导出及 A3 横向矢量 PDF 归档。
- **主动避障与自检布局引擎**：内置面向节点、标签与分区边框的正向避障布线与 XML 几何自检器，消除贴边线、平行线粘连与标签重叠。
- **动态自闭环图例与图签**：按当前页面实际渲染元素自动生成图例，支持版本号、编制/审核信息与修改记录。
- **拓扑自动审查与配套附表**：输出连通性、冗余、带宽标注、机柜 U 位间距等检查结果及 Markdown 配套附表。

## 版本兼容

| NetBox 版本 | 插件版本 | Python 版本 | 第三方依赖 |
| --- | --- | --- | --- |
| 4.7.x | 1.0.x | >= 3.10 | 无（纯 Python 标准库） |

## 安装方式

1. 安装插件包（支持直接从 GitHub Release Wheel 安装，零第三方依赖）：

```bash
# 方式 A：直接安装 GitHub Release 构建好的 Wheel 包（推荐，无需编译环境）
pip install https://github.com/thly918/netbox-arch-drawio/releases/download/v1.0.0/netbox_arch_drawio-1.0.0-py3-none-any.whl

# 方式 B：从 GitHub 仓库源码安装
pip install git+https://github.com/thly918/netbox-arch-drawio.git@v1.0.0
```

（如果在 `netbox-docker` 中使用，直接将上述 `.whl` 下载链接写入 `plugin_requirements.txt` 并重新构建镜像即可。）

2. 在 NetBox 配置文件 `configuration/plugins.py` 中启用插件：

```python
PLUGINS = [
    "netbox_arch_drawio",
]

PLUGINS_CONFIG = {
    "netbox_arch_drawio": {},
}
```

3. 初始化插件所需的通用自定义字段与选项集（幂等操作，不修改 NetBox 核心表结构，不写入任何示例业务数据）：

```bash
python manage.py init_arch_drawio_fields
```

该命令会自动创建或对齐 6 个 `CustomFieldChoiceSet`（`架构_网络层级`、`架构_安全域分区`、`架构_标准图标`、`架构_设备层级标识`、`架构_链路平面`、`架构_主备标识`）和 16 个 `arch_*` `CustomField`（站点图签属性 5 个、设备/虚拟机属性 5 个、线缆属性 6 个）。

4. 收集静态资源并重启 NetBox 服务：

```bash
python manage.py collectstatic --no-input
```

## 使用方法

### Web 界面

登录 NetBox 后，从左侧导航菜单进入 **网络架构图导出 → 生成 Draw.io 架构图**（路径：`/plugins/arch-drawio/`）：

- 支持按单个站点或全部站点生成并预览审查报告与配套附表；
- 支持单图独立下载（逻辑 / 物理 / 安全 `.drawio`、原生机柜立面 `.svg`）；
- 支持多页合并导出 `.drawio`、配套附表 `.md` 及可选 A3 矢量 `.pdf`。

### CLI 命令行

配置环境变量 `NETBOX_URL` 与 `NETBOX_TOKEN` 后，直接调用 `netbox-drawio`：

```bash
# 导出指定站点的合并架构图、单图、原生机柜 SVG、PDF 与配套附表
netbox-drawio --site <site-slug> --split --with-rack-svg --pdf --with-appendix --out-dir ./output

# 切换全图 90° 正交走线与直角折线
netbox-drawio --site <site-slug> --routing orthogonal --corner-style sharp --out-dir ./output

# 仅执行拓扑与几何审查（不写文件）
netbox-drawio --site <site-slug> --check-only

# 查看全部参数
netbox-drawio --help
```

## 可选：内部 PDF 渲染服务

如需在 Web 页面点击「导出 PDF 归档版 (.pdf)」，可在宿主机或内部受控网络运行无第三方依赖的 `pdf_service`（需安装 Chromium/Chrome 并在 `netbox_arch_drawio/assets/` 下放置 Draw.io `viewer-static.min.js`）：

- 环境变量：
  - `ARCH_PDF_PORT`：监听端口（默认 `18089`）
  - `ARCH_PDF_BIND_HOSTS`：绑定地址列表（默认仅 `127.0.0.1` 与本地容器网桥地址，拒绝绑定公网通配地址）
  - `ARCH_PDF_SERVICE_URL`：NetBox 容器访问渲染服务的 URL（默认 `http://host.docker.internal:18089/render-pdf`）
- 启动命令：

```bash
python3 -m netbox_arch_drawio.pdf_service
```

> 说明：`viewer-static.min.js` 仅用于宿主机本地无头浏览器矢量 PDF 渲染，不随 PyPI `.whl` / `.tar.gz` 分发包打包。

## 开发与测试

运行离线合成拓扑矩阵测试与 XML 几何审查（无需启动 NetBox 实例）：

```bash
PYTHONPATH=. python3 tests/test_layout_and_export.py synthetic
```

## 开源协议

本项目采用 [Apache License 2.0](LICENSE) 开源协议。
