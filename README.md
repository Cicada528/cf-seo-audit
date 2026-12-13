# cf-seo-audit

一条命令检查网站能不能被搜索引擎正常收录。不依赖第三方库，只用 Python 标准库。

**English**: A zero-dependency CLI that audits whether a site can be indexed by search engines.

![screenshot](docs/screenshot.png)

## 为什么需要它

网站建好却搜不到，通常不是“没提交 sitemap”这么简单。真正常见的原因是：

- Cloudflare 的 **Bot Fight Mode** 把人机验证怼到了 Googlebot / Baiduspider 脸上，爬虫拿到的全是 403
- `viewport` 写死成 `width=1200`，手机端被缩放，媒体查询全部失效
- favicon 用的是 WebP，搜索爬虫不认
- 页面是 SPA，HTML 里只有一个空的 `<div id="root">`，正文全靠 JS 渲染
- 缺 `sitemap.xml`、缺 `meta description`、没有 canonical

这个工具把这些一次性全查出来，并给出得分。

## 安装

不需要安装。复制文件即可：

```bash
curl -O https://raw.githubusercontent.com/Cicada528/cf-seo-audit/main/cf-seo-audit.py
python3 cf-seo-audit.py example.com
```

要求 Python 3.8+，零依赖。

## 用法

```bash
python3 cf-seo-audit.py example.com              # 彩色报告
python3 cf-seo-audit.py https://example.com      # 支持完整 URL
python3 cf-seo-audit.py example.com --json       # JSON 输出，便于接入 CI
python3 cf-seo-audit.py example.com --no-bots    # 跳过爬虫可达性测试（更快）
python3 cf-seo-audit.py example.com --no-color   # 关闭颜色
```

退出码：`0` 得分 ≥ 60，`1` 低于 60 —— 可以直接挂进 CI 当门禁。

## 检查项

| 分类 | 检查 |
|---|---|
| 可达性 | 首页状态码、TTFB、gzip/br 压缩、Cache-Control |
| 收录基础 | robots.txt（含 `Disallow: /` 误配检测）、sitemap.xml、favicon |
| 页面元数据 | title、meta description、canonical、Open Graph、JSON-LD、viewport、html lang、h1 |
| 服务端渲染 | 从 sitemap 抽一条内页，检查 HTML 里是否有独立标题与正文 |
| 爬虫可达性 | 分别以 Googlebot / Baiduspider / bingbot 的 UA 抓取首页 |
| 一致性 | sitemap 抽样 3 条，确认全部返回 200 |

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
[XX] meta description 缺失，搜索结果无摘要可用
[OK] canonical      https://example.com/
[OK] viewport       width=device-width, initial-scale=1
[OK] 内页 SSR        https://example.com/post/1 → h1=示例文章，正文 8123 字符
[XX] Baiduspider 抓取  403（被拦截：多数收录失败都出在这里）
──────────────────────────────────────────────────────────────
得分 78/100 通过 14 · 警告 1 · 失败 2
```

`[OK]` 通过、`[!!]` 警告、`[XX]` 失败、`[--]` 跳过。

## 常见失败项与处理

| 现象 | 处理 |
|---|---|
| `Baiduspider 抓取 403` | Cloudflare 后台关闭 Bot Fight Mode，或在 WAF 加一条放行已验证爬虫的规则 |
| `viewport 写死 width=1200` | 改成 `width=device-width, initial-scale=1` |
| `内页 SSR 失败` | 页面只在浏览器执行 JS 后才有内容，需做服务端渲染或预渲染 |
| `favicon` 不识别 | 提供 48 的整数倍 PNG，并在根目录放 `/favicon.ico` |
| `sitemap.xml` 缺失 | 生成 sitemap 并在 robots.txt 里声明 |

## License

MIT
