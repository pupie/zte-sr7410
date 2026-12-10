# 反馈与贡献

请先确认型号、完整固件版本与 README 的适用范围。其他固件需要独立验证，不能只修改型号字符串就声明支持。

Issue 只需要提供型号、固件版本、Python 版本、出错阶段和经过人工脱敏的错误文字。不要上传 config.bin、解码 XML、原始配置报告、完整网络截图、SSH 密钥、known_hosts、远程访问令牌、Wi-Fi 名称、序列号或 MAC。

提交前运行：

~~~bash
python -m unittest discover -s tests -v
python scripts/check_public_tree.py
git diff --check
~~~

配置格式相关测试只能使用合成数据。新增设备支持应提供公开型号参数、格式检查、失败保护、回退方法和设备验收结果，不能提交真实设备配置作为测试夹具。

第三方软件固定版本与哈希只根据可信上游原包更新，同时检查等长重定位的原始哈希、命中次数以及 PTY 兼容性；不得将哈希不一致改成警告后继续执行。

SSH 的固定包通过版本化 GitHub Release 保存，维护步骤与源码清单见 [third_party/ssh/README.md](third_party/ssh/README.md)。已有版本的附件不覆盖，新版本需同时提供相应源码与许可证。下载修复必须用空缓存实测构建，不能只凭已有 .cache/entware 或单元测试确认完成。

## 新增路由器端功能的命名约定

一键清理（router/purge/purge.sh）按命名约定自动发现本仓库的内容，新功能遵守以下约定即可被清理，无需修改清理脚本：

- 持久文件放在 /Plugin/sr7410-<名称>/；内存文件、日志与安装暂存放在 /var/sr7410-<名称>*。
- 网页或文件覆盖使用 bind mount，源文件位于 /var/sr7410-* 下。
- 常驻进程是上述目录中的程序，或由 sh 执行的上述目录中的脚本。
- /var 下的快捷链接指向上述目录。
- 开机自启：共享启动代码会启动所有带 /Plugin/sr7410-<名称>/autostart.enabled 标记的工具的 start.sh，名称只用小写字母与数字，无需修改 sr7410/boot.py。

确实无法遵守的内容（例如修改原厂文件之外的固定路径），在工具目录中提供 purge-hook.sh：清理时最先执行，DRY_RUN=1 表示只预览不修改。新增功能时请在 tests/test_purge.py 中确认它能被完整清理。

## 新增网页插件

在“应用”中增加页面时，新建 router/<名称>/，不要修改原厂文件或其他插件：

- plugin.conf：`NAME=<名称>`、升级时保留的数据文件 `KEEP`、是否依赖 SSH 运行库 `NEEDS_SSH_LIBC`、所需空闲空间 `MIN_FREE_KB`。
- web/page.js：调用 `window.SR7410_PLUGINS.push({name, title, order, create})`，create(req) 返回 Vue 组件；公共函数见 router/web/loader.js 的 `window.SR7410`。
- web/data.lua（可选）：`local web = dofile("/Plugin/sr7410-web/lib.lua")`，再 `web.serve("<名称>", handler)`；接口标签自动为 `sr7410_<名称>_data`，登录与 CSRF 由共享层处理。
- service.sh（可选）：`start` / `stop` 后台服务；purge-hook.sh（可选）：清理命名约定之外的内容（如防火墙链）。
- 电脑端用 sr7410/plugin.py 的 `plugin_files`、`upload_and_run`、`lifecycle_main` 实现 sr7410/<名称>.py 与 scripts/<名称>_tool.py，安装前调用 `web.ensure(ssh, NAME)`（发现其他组件覆盖原厂网页时拒绝安装）。

安装、启停、卸载、自启脚本统一来自 router/common/，用 `python scripts/web_preview.py` 可在本地预览全部插件页面。
