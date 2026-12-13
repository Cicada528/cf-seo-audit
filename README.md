# cf-seo-audit

对指定站点执行 18 项与搜索引擎收录相关的检查，输出通过 / 警告 / 失败结果与 0–100 评分。仅使用 Python 标准库。

**English**: A zero-dependency CLI that audits whether a site can be indexed by search engines.

![screenshot](docs/screenshot.png)

## 概述

收录失败通常由以下几种配置问题导致：爬虫 UA 被 WAF 或人机验证拦截、`viewport` 设定为固定宽度、favicon 使用了爬虫不支持的格式、内页依赖客户端渲染而 HTML 中无正文、缺少 `sitemap.xml` 或 `meta description`。

本工具逐项检测上述配置，并给出对应的处理建议。

## 安装与运行

无需安装依赖，Python 3.8+ 环境直接运行：

```bash
curl -O https://raw.githubusercontent.com/Cicada528/cf-seo-audit/main/cf-seo-audit.py
python3 cf-seo-audit.py example.com
```

## 参数

```bash
python3 cf-seo-audit.py example.com              # 彩色报告
python3 cf-seo-audit.py https://example.com      # 支持完整 URL
python3 cf-seo-audit.py example.com --json       # JSON 输出，可接入 CI
python3 cf-seo-audit.py example.com --no-bots    # 跳过爬虫可达性测试
python3 cf-seo-audit.py example.com --no-color   # 关闭颜色
```

退出码：得分 ≥ 60 返回 `0`，否则返回 `1`，可用于 CI 门禁。

## 检查项

| 分类 | 检查内容 | 权重 |
|---|---|---|
| 可达性 | 首页状态码、TTFB、gzip/br/zstd 压缩、Cache-Control | 3 / 2 / 2 / 2 |
| 收录基础 | robots.txt 可访问性与 `Disallow: /` 误配、sitemap.xml 及 URL 数量 | 2 / 3 |
| 图标 | `/favicon.ico` 与 `<link rel="icon">` 声明及格式 | 2 / 1 |
| 页面元数据 | title 长度、meta description、canonical、Open Graph、JSON-LD | 2 / 3 / 2 / 1 / 2 |
| 移动端 | viewport 是否为 `device-width`、`html lang` 属性 | 3 / 1 |
| 结构 | 静态 HTML 中的 h1 | 1 |
| 爬虫可达性 | 分别以 Googlebot、Baiduspider、bingbot 的 UA 请求首页，校验状态码 | 3 |
| 服务端渲染 | 从 sitemap 抽取一条内页，检查 HTML 中是否存在独立标题与正文 | 3 |
| 一致性 | sitemap 抽样 3 条，校验状态码 | 2 |

评分方式：通过项计满分，警告项计一半，失败项计 0 分，按权重归一化到 100 分。

## 输出示例

```
站点体检  https://example.com
──────────────────────────────────────────────────────────────
[OK] 首页可访问        200 0.62s · text/html; charset=utf-8
[OK] 压缩            启用 br
[!!] 缓存头          缺失 Cache-Control
[OK] robots.txt     可访问，已声明 sitemap
[OK] sitemap.xml    511 条 URL
[OK] favicon        /favicon.ico image/png 6.8KB
[OK] title          示例站点（8 字）
[XX] meta description 缺失
[OK] canonical      https://example.com/
[OK] viewport       width=device-width, initial-scale=1
[OK] 内页 SSR        https://example.com/post/1 → h1=示例文章，正文 8123 字符
[XX] Baiduspider 抓取  403
──────────────────────────────────────────────────────────────
得分 78/100 通过 14 · 警告 1 · 失败 2
```

标记含义：`[OK]` 通过、`[!!]` 警告、`[XX]` 失败、`[--]` 跳过。

## 失败项处置

| 检测结果 | 处置方式 |
|---|---|
| `Googlebot/Baiduspider 抓取 403` | 关闭 Cloudflare Bot Fight Mode，或在 WAF 中为已验证爬虫添加 skip 规则 |
| `viewport 写死 width=N` | 改为 `width=device-width, initial-scale=1` |
| `内页 SSR 失败` | 页面正文依赖客户端渲染，需改为服务端渲染或预渲染 |
| `favicon` 格式不识别 | 提供 48 的整数倍 PNG，并在根路径部署 `/favicon.ico` |
| `sitemap.xml` 缺失 | 生成 sitemap，并在 robots.txt 中声明 |
| `meta description` 过短 | 补充至 60–160 字 |

## License

MIT
