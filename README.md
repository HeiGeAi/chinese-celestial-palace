# Chinese Celestial Palace

当前版本：[v1.1.0](https://github.com/HeiGeAi/chinese-celestial-palace/releases/tag/v1.1.0)

把任意主题转译为电影级「中式天宫」构图、提示词与成图。

它不靠龙凤、灯笼、巨月和祥云堆砌东方感，而是用可信的中国木构、云海空间、尺度锚点、单一神迹与电影光线建立完整视觉语言。

默认采用无栏杆的开放边界，让高空平台、天阶、云桥与回廊保持开阔、危险而神圣；只有用户明确要求或严格考据需要时才加入时代可信的栏杆。画面以高明度中性色为基底，保留克制的朱砂、石青、石绿、深木或暖金材质色，避免脏灰雾罩，也避免满屏红金和霓虹艳色。

## 效果展示

<table>
  <tr>
    <td align="center"><img src="assets/showcase/spring.png" alt="春季中式天宫" width="100%"><br><b>春｜云上花树</b></td>
    <td align="center"><img src="assets/showcase/summer.png" alt="夏季中式天宫" width="100%"><br><b>夏｜雨后悬廊</b></td>
  </tr>
  <tr>
    <td align="center"><img src="assets/showcase/autumn.png" alt="秋季中式天宫" width="100%"><br><b>秋｜金红宫阙</b></td>
    <td align="center"><img src="assets/showcase/winter.png" alt="冬季中式天宫" width="100%"><br><b>冬｜风雪天阶</b></td>
  </tr>
</table>

## 一句话完成系列视觉

![脱敏后的中式天宫四季壁纸工作流](assets/showcase/workflow-sanitized.png)

上图为脱敏整理后的工作流示意，不包含账号、工作区、模型栏或个人昵称。

## 能做什么

- 从一句主题生成完整中式天宫视觉方案。
- 改写已有提示词，同时保留主体和硬约束。
- 诊断泛东亚建筑、塑料 CG、平面云贴图、人物漂浮和奇观过载。
- 设计无栏杆开放边界、可验证巨物尺度和明亮但克制的矿物色彩。
- 区分单体天宫地标与有人居住的天界聚落，并匹配机位、距离、倾角和焦段。
- 设计 2 至 9 张同源但不重复的封面、壁纸或分镜。
- 直接调用宿主内置生图能力。
- 在用户明确指定时，调用用户自己配置的 OpenAI 兼容 Images API。

## 安装

第三方 API 生图脚本要求 Python 3.11+，使用 Pillow 校验完整图片；提示词工作流和宿主内置生图无需安装脚本依赖。

```bash
git clone https://github.com/HeiGeAi/chinese-celestial-palace.git \
  ~/.codex/skills/chinese-celestial-palace
python3 -m pip install -r ~/.codex/skills/chinese-celestial-palace/requirements.txt
```

也可以在仓库页面点 Code → Download ZIP 下载完整源码包，或从 [Releases](https://github.com/HeiGeAi/chinese-celestial-palace/releases) 获取发行包，把目录放进当前 Agent 的 Skills 目录。

## 使用示例

```text
使用 $chinese-celestial-palace，把“失忆少年在天宫门外等天亮”做成 16:9 电影概念图。
```

```text
使用 $chinese-celestial-palace，直接生成四张春夏秋冬中式天宫壁纸，保持统一世界观。
```

默认直接生图走宿主内置图像工具，不会自动产生第三方 API 费用。

## OpenAI 兼容 API

只有在用户明确要求第三方 API 或 OpenAI Images 兼容接口时才启用。脚本不内置任何服务地址，接口地址、Key 和模型都由用户自己配置。

### 获取并安全配置 API Key

1. 选择一家你信任、提供 OpenAI Images 兼容接口（`/v1/images/generations`）的服务，在其控制台创建自己的 API Key，并确认该 Key 可调用所需的图像模型（默认 `gpt-image-2`）。
2. 不要把真实 Key 发进 AI 对话，也不要让 AI 把它写进 `AGENTS.md`、项目记忆或版本库。在运行 Agent 或脚本的同一终端中静默设置 Key，并设置服务根地址：

```bash
read -s "IMAGE_API_KEY?粘贴 API Key：" && export IMAGE_API_KEY && echo
export IMAGE_API_BASE_URL="https://你的服务地址/v1"
```

设置完成后，只需告诉 Agent：「已设置，请用兼容接口生图。」Key 只保留在当前终端会话中，关闭终端后需要重新设置。

如果使用的 Agent 产品提供 Secrets 或 Environment Variables 设置页，也可以在那里设置 `IMAGE_API_KEY` 与 `IMAGE_API_BASE_URL`，不需要把 Key 发给 Agent。

### 运行生图

```bash
python3 scripts/generate_image.py \
  --prompt-file /absolute/path/prompt.txt \
  --size 2048x1152 \
  --output /absolute/path/result.png
```

配置项：

- Base URL：必填，读取 `IMAGE_API_BASE_URL` 或 `--base-url`，没有默认地址；未配置时脚本直接报错，不发请求
- Endpoint：`/images/generations`
- Model：`gpt-image-2`
- Response：优先读取 `data[0].b64_json`，同时兼容 HTTPS 图片 URL

可用 `IMAGE_API_MODEL` 或 `--model` 指定模型。脚本固定每次生成一张，不自动重试，也不会把图像请求降级到 `/v1/chat/completions`。

## 安全边界

- API Key 只从环境变量读取，不写入 Skill、README、AGENTS.md、日志或版本库。
- 内置工具失败时，不会静默切换到收费的第三方服务。
- 第三方路径当前只支持文生图；参考图、蒙版和图片编辑继续使用宿主内置工具。
- 图片文件落盘前会检查响应结构、base64、文件签名和大小上限。
- 结果图 URL 信任假设：下载请求不携带任何凭证，且重定向后会复核最终地址仍为 HTTPS。`IMAGE_API_BASE_URL` 由用户自行配置，视为用户已信任该服务返回的下载地址。

## 视觉方法

核心公式：

> 建筑负责秩序，云海负责留白，光线负责神性，自然负责诗意，人物负责尺度与叙事。

Skill 内含视觉 DNA、八种构图原型、天界聚落拓扑、镜头与画幅路由、提示词编译器、动态负面约束和 100 分质量门，可用于自然语言图像模型、Midjourney、FLUX、SDXL 与中文图像工作流。

### Image validation dependency

Use Python 3.11 or newer for the generator or tests. Before running them, install `python -m pip install -r requirements.txt`.
PNG, JPEG and WebP responses are fully decoded before atomic replacement, with a 64 MiB encoded-file limit and a 32-million-pixel limit.

## License

本项目的原创部分采用 [MIT + NO CLAUDE (MITNC-1.0)](LICENSE)。该许可不向 Anthropic 及第 2 条列明的其他主体授权。此前按 MIT 发布的版本仍适用 MIT，第三方内容保留原许可。

Original work is available under [MIT + NO CLAUDE (MITNC-1.0)](LICENSE). Section 2 excludes Anthropic and the other parties defined there. Earlier MIT versions and third-party materials retain their original licenses.
