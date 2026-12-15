# Cloudflare 远程访问

浏览器访问 https://pfm.tomijiro.fyi 。在 Windows 主机上打开 %LOCALAPPDATA%\PFM-Access\device-code.txt，将访问码输入设备验证页，然后使用本机系统的用户名和密码。访问码只在本人设备间安全传递，不要贴入聊天、网址、Git 或截图。退出后需重新验证设备。浏览器设备 Cookie 最多保留 7 天，登录会话独立过期。设备码与会话都应视作敏感信息。

## 范围

- Worker 只部署 frontend/dist 静态资源和网关代码。通过 Workers VPC 的 pfm-local-api 和 Cloudflare Tunnel 连接主机 127.0.0.1:8000。数据库、备份与本机源文件没有随站点发布。远程访问的请求、响应和上传内容会经 Cloudflare 处理，TLS 在边缘终止。远程写操作直接更新同一个本机数据库。
- API 请求走固定路径和方法白名单，写请求检查 Origin，业务层继续验证会话及 CSRF。远程 Cookie 只限当前 HTTPS 主机。登录频率在 Durable Object 中计数，成功后清除计数。应用不记录设备码、密码或财务请求体。禁用 Worker 预览与 workers.dev 入口，未修改主域名站点。
- 主机、网络、cloudflared、Docker Desktop、db 和 api 都应保持运行。设备验证页能加载不代表本机已在线。不要把 8000、5173 或 PostgreSQL 映射到公网。电脑离线时恢复供电和联网，启动本机服务后再刷新页面。
- 定时任务仍在 Windows 上执行。没有连接第三方行情或真实交易。若退出遇到网络异常，清理该站点的 Cookie，检查服务状态。

## 更新和停用

先验收本机部署。使用本机已登录且有相应 Worker 和 VPC 权限的 Wrangler 账户。在仓库根目录运行：

~~~powershell
node --test cloudflare/gateway.test.mjs
./scripts/deploy-cloudflare.ps1
~~~

发布脚本重建前端，只向 Worker 注入设备凭据的二次摘要。仓库不保存明文访问码。若访问码或设备丢失，先在 Cloudflare 控制台禁用该 Worker 的自定义域名入口，勿停用其他服务共用的隧道。在受限文件夹内以密码学安全随机数重新生成 16 字节、32 个小写十六进制字符的访问码，重新发布并验证旧设备已被拒绝。仅删除本机文件不会撤销已签发的设备 Cookie。不要回滚到包含旧摘要的部署。
