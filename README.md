# 中兴 BE7200 Pro+ / SR7410：Telnet、SSH、Larktun 与网页网络唤醒、上网控制

一套面向 **ZXSLC SR7410、原厂固件 V1.0.0.7B4.8000** 的配置备份法工具：离线修改 config.bin 开启局域网 Telnet，再安装独立运行的 Dropbear SSH，包含交互终端 PTY 修复、可选开机自启与卸载。

完成 SSH 后，还可以按[第 11 节](#11-安装-larktun通过私网远程访问路由器)安装 Larktun，通过同一工作空间远程访问路由器网页和原生 SSH。完整说明见 [Larktun 安装指南](docs/LARKTUN.md)。

所有功能都**不刷机**，原理见[不刷机增加功能的原理](#不刷机增加功能的原理)。功能一览：

| 功能 | 作用 | 章节 |
| --- | --- | --- |
| LAN Telnet | 离线修改配置备份，获得 root Shell | [第 2～5 节](#2-导出自己的-configbin) |
| SSH | 独立 Dropbear、公钥认证、交互终端、可选开机自启 | [第 6～10 节](#6-准备自己的-ssh-密钥) |
| Larktun | 通过私网远程访问路由器网页、SSH 与家庭 LAN | [第 11 节](#11-安装-larktun通过私网远程访问路由器) |
| 网页网络唤醒 | 后台“应用 → VPN”下新增“网络唤醒”，一键唤醒局域网电脑 | [第 12 节](#12-可选在后台应用中增加网络唤醒) |
| 一键清理 | 转让或彻底回退前删除本仓库在路由器上的全部内容 | [一键清理](#转让或出售前一键清理) |
| 使用最新上游版本 | 锁定版本下架时改用 Entware / Larktun 当前版本 | [--latest](#使用上游最新版本--latest) |

**每台路由器必须使用自己的配置备份和自己的 SSH 密钥。仓库不提供任何真实设备的 config.bin、密码、主机密钥、授权公钥或远程访问凭据。**

![SR7410 开启 Telnet 操作说明](docs/images/telnet-guide.png)

配图展示原理与手动步骤；本仓库已将解码、修改、编码、校验整合为一条命令。图片中的多行编码指令属于同一条命令，实际操作优先使用下面的脚本。

## 适用范围与验证情况

| 项目 | 范围 / 结果 |
| --- | --- |
| 实测产品 | 中兴 BE7200 Pro+，后台型号 ZXSLC SR7410 |
| 实测固件 | V1.0.0.7B4.8000 |
| 配置格式 | Type 4 / AES-256-CBC；无额外外层 header；65536 字节压缩分块 |
| 实测方法 | 导出配置，修改 TelnetCfg 两个值，恢复配置并重启 |
| Telnet | 重启后获得 UID 0 Shell |
| SSH | Ed25519 公钥认证、命令执行、交互终端均已实测成功 |
| 自启原理 | 原厂测速组件覆盖包入口；已验证重启后启动 SSH |
| Larktun | ARM64 静态程序、闪存压缩 / RAM 解压、用户态模式；端口使用 TCP Serve |
| 网页网络唤醒 | 应用 → VPN 下新增节点；RAM 叠加原厂网页，重启后自动恢复，已实测唤醒 |
| 一键清理 | 合成文件系统测试与本机预览（--dry-run）通过；尚未在设备上实际执行 |
| 本仓库的通用安装器 | 从实测步骤整理；见 [验证记录](docs/VALIDATION.md)，需按本文完成本机验收 |
| 电脑端验证 | macOS / Python 3.10、3.12、3.13；Linux 与 Windows 完整设备安装未实测 |
| 其他型号 / 固件 | 未验证；配置格式或原厂组件不符时脚本停止 |

这是用户配置修改与附加软件安装流程，**不会刷写固件**。SSH 使用专用运行库，不替换系统 libc，也不修改原厂 /etc/passwd。Larktun 安装器使用已配置的 SSH 连接；仓库不包含任何 Larktun 账号、Auth Key 或设备登录状态。

Telnet 明文传输，只在可信局域网操作，保持 Wan_Enable=0；SSH 也仅绑定本机 LAN 地址及 127.0.0.1，不创建端口转发或 WAN 放行规则。

## 不刷机增加功能的原理

固件分区只读、厂商没有开放安装第三方软件的入口，本仓库仍能加入 SSH、Larktun 和网页功能，靠的是下面四个原厂已有的机制。**固件分区从不写入，卸载或关闭自启后路由器即回到原厂行为。**

**1. 用配置备份打开管理入口。** 后台“备份 / 恢复用户配置”导出的 config.bin 是加密压缩的 XML 数据库。离线解码后只把 TelnetCfg 的两个开关改为 1，再编码恢复，重启即获得局域网 root Shell。这一步改的是用户配置，与恢复出厂设置时清除的内容相同，不涉及固件。

**2. 程序放进原厂的可写插件分区。** 闪存分为几块：

| 位置 | 性质 | 用途 |
| --- | --- | --- |
| /（含 /etc、/bin、网页 /home/httpd） | 只读 JFFS2，即固件本体 | 不改动 |
| /Plugin（约 42 MiB） | 可写 JFFS2，原厂插件分区 | 保存本仓库的程序、配置与少量数据 |
| /var、/tmp | 内存 tmpfs，重启清空 | 运行时文件、日志、网页覆盖 |

SSH、Larktun、网络唤醒、上网控制各自安装在 /Plugin 下的独立目录。系统 libc 太旧，SSH 自带一套专用运行库，只把程序里的库路径做等长替换指向它；etherwake 复用同一套库。Larktun 以压缩形式存放，启动时解压到内存运行。

**3. 借用原厂插件覆盖入口实现开机启动。** 原厂启动脚本 /etc/init.norm 在启动测速组件时，若 /Plugin/apps/dlspeed_rt.tar.gz 存在，就优先解压它，否则使用固件自带的版本。这是厂商留给插件在线更新的位置，而它在可写分区上。安装器读取原厂组件并校验其 SHA256，只在其中 dlspeed_monitor.sh 的开头加入几行启动代码，其余内容与权限不变，再放到这个位置。之后每次开机，原厂照常运行测速组件，同时执行这几行代码，先启动 SSH，再启动所有带开关标记（/Plugin/sr7410-<名称>/autostart.enabled）的工具；新增工具不需要修改这几行代码。启用前会核对覆盖包归属，绝不替换其他软件放置的包；关闭 SSH 自启即删除覆盖包，系统回到固件自带组件。

注意，/Plugin/apps 同时是原厂第三方插件容器（LXC）根文件系统的可写层，容器内的插件可以看到这个覆盖包。这是厂商更新位置本身的性质，原厂推送的组件更新同样如此；本仓库的程序、密钥与节点身份因此放在容器外的 /Plugin/sr7410-* 中。另外，监控脚本由原厂测速守护进程 dlspeedplugind 启动；在 App 或后台关闭测速功能后它是否仍会启动尚未验证，关闭测速后请重启一次确认 SSH 等仍能自启。

**4. 在内存中叠加网页，而不是修改网页文件。** Linux 的 bind mount 可以把一个文件或目录“盖”在另一个路径上。共享网页层每次启动时，把拼装好的网页脚本和接口登记文件放到 /var（内存），再盖到原厂只读路径上；网页服务读到的是新版本，固件里的原文件纹丝不动。重启后覆盖自然消失，由第 3 步的开机代码重新建立；叠加前会用 cmp 核对原厂文件与安装时一致，固件变化时拒绝叠加并保持原厂页面。网页前端以原厂 Vue 组件拼出新节点，后端借用原厂 Lua 框架预留的白名单扩展点，并沿用原厂登录与 CSRF 校验。

**5. 网页功能拆成“共享网页层 + 插件”。** 原厂网页只能被覆盖一次，如果每个功能各自覆盖同一批文件，装卸一个就会破坏另一个。因此分成三层，各管一件事：

| 组件 | 位置 | 负责 | 不负责 |
| --- | --- | --- | --- |
| 通用生命周期脚本 | router/common/ | 每个插件相同的安装 / 升级（保留数据）、启动、停止、卸载、自启开关 | 不认识任何具体插件 |
| 共享网页层 | /Plugin/sr7410-web（router/web/） | 唯一覆盖三个原厂文件：app.js、Lua 接口白名单目录、心跳接口；按“当前已启动的插件”拼装页面、登记接口；提供 Lua 公共库（登录后 CSRF 校验、MAC 校验、XML 输出） | 不含任何插件的页面或业务 |
| 插件 | /Plugin/sr7410-<名称>（router/<名称>/） | 自己的页面 web/page.js、接口 web/data.lua、可选后台服务 service.sh、数据文件 | 不修改原厂文件，也不引用其他插件 |

原厂 app.js 只打一个“核心补丁”：在“应用”菜单 VPN 之后预留一个插槽，补丁本身不含插件代码。插件启动时在 /var/sr7410-web/plugins/ 放一个标记，共享网页层据此把 `加载器 + 各插件页面 + 核心补丁版 app.js` 拼成一个内存文件；插件停止时去掉标记并重新拼装，没有任何插件时卸下全部覆盖。每个插件页面单独包在 try/catch 中，一个出错不影响原厂页面和其他插件。因此：

- 网络唤醒与上网控制可以只装其一、任意顺序安装、单独停止或卸载，互不影响；卸载最后一个网页插件时共享网页层随之删除。
- 安装任一插件时自动安装或升级共享网页层；再次运行 install 即原地升级，保留该插件的数据与自启标记。
- 新增功能只需新建 router/<名称>/（写法见 [CONTRIBUTING.md](CONTRIBUTING.md)），不改共享层、开机代码、清理脚本和其他插件。

闪存磨损方面：开机与日常运行时，本仓库只写内存。原厂本来每次开机就会把约 3.2 MB 的测速组件解压到 /Plugin，加入启动代码后数量基本不变；只有安装、启用自启、修改网络唤醒设备列表或上网控制名单等主动操作才写闪存。日志全部在内存中，Larktun 日志另有 1 MiB 上限的轮转。

**局限：** 恢复出厂设置会清空 /Plugin/apps/（含本仓库的开机覆盖包）并恢复 Telnet 开关，所有功能随之失效，但 /Plugin/sr7410-* 下的文件、密钥与节点身份会保留；转让前请先运行[一键清理](#转让或出售前一键清理)。厂商推送新的测速组件或固件时，改动也可能失效，升级前后的注意事项见[常见问题](#官方固件升级会失败吗升级后还能用吗)。各工具在检测到原厂文件变化时会拒绝覆盖，不会破坏后台，重新适配后再安装即可。

## 1. 准备电脑

需要：

- Python **3.10 或更新版本**、Git、OpenSSH 客户端（ssh 与 ssh-keygen）。
- 电脑能访问自己的路由器后台；建议使用网线，或保持连接该路由器的 Wi-Fi。
- 电脑能下载 GitHub 依赖及本项目 Releases 中的固定 SSH 软件包。
- 路由器 /Plugin 分区至少有 **8 MiB** 可用空间；启用自启时另检查至少 4 MiB 可用。

下载本仓库后，打开终端进入仓库根目录：

~~~bash
python3 --version
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
~~~

Windows PowerShell 的前两步可使用 py -3，激活命令为：

~~~powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
~~~

后续 Python 命令相同。Windows 下先确认已安装 Git 和 OpenSSH 客户端。不要为了激活虚拟环境全局放宽执行策略，也可直接用 .venv\Scripts\python.exe 执行。

下文以 **192.168.5.1 作为地址示例**。如果你的路由器地址不同，请替换所有 --host 和浏览器地址；SSH 安装器会从路由器 br0 自动识别需要绑定的 LAN 地址。

## 2. 导出自己的 config.bin

1. 登录 http://192.168.5.1 。
2. 确认后台型号和固件与上面的实测范围一致。
3. 进入 **系统 → 备份配置 → 备份用户配置 → 备份配置**。
4. 保留下载原件，另复制一份到仓库的 private/config.bin。

可以先创建私有工作目录：

~~~bash
mkdir -p private
chmod 700 private
~~~

Windows 用户可在文件管理器创建 private 文件夹。该目录已被 Git 忽略；配置文件仍包含 Wi-Fi、管理等私人信息，不要发到 Issue、网盘或聊天中。

## 3. 一条命令生成 LAN Telnet 配置

~~~bash
python scripts/config_tool.py private/config.bin --output-dir private/telnet
~~~

此命令**完全离线，不连接路由器**，依次完成：

1. 检查配置格式、AES 长度、压缩块长度与 CRC。
2. 解码 XML，再重新编码原文件，要求与原始二进制逐字节相同。
3. 只将 TelnetCfg / Row 0 的 TS_Enable 与 Lan_Enable 改为 1。
4. 要求 Wan_Enable 原值为 0，并保持 0；如果已开启 WAN Telnet，直接拒绝。
5. 保留原有 Telnet 用户名、密码、端口及其他内容。
6. 编码新文件，复解并与预期 XML 逐字节核对。

成功后生成：

~~~text
private/telnet/
├── config-original.bin            原始备份副本
├── config-original.xml            私有明文配置
├── config-telnet-lan-only.xml      只修改开关的 XML
├── config-telnet-lan-only.bin      待导入文件
└── report.json                    校验与变更记录，不输出密码
~~~

输出目录必须不存在，脚本不会覆盖先前备份。再次生成时请选择新的 --output-dir。

公开型号参数是 SR7410Key80748010 / SR7410Iv80748010，来自上游工具；**它们不是你的路由器密码**。脚本只接受本次实测格式，失败时请停止导入，不要删除校验步骤强行生成。

## 4. 导入并开启 Telnet

后台进入 **系统 → 备份配置 → 恢复用户配置**，选择：

~~~text
private/telnet/config-telnet-lan-only.bin
~~~

执行恢复并确认。设备会自动重启，网络短暂中断。重启后重新连接同一台路由器的 Wi-Fi 或网线，避免电脑自动切到其他网络。

如使用普通 Telnet 客户端，登录地址为：

~~~text
telnet 192.168.5.1
~~~

账号、密码和端口从你自己的 config-original.xml 内 TelnetCfg 的 TS_UName、TS_UPwd、TS_Port 查看。不要把它们贴到终端命令参数或 Issue 中。也可以直接进行下一步，由工具在本地读取它们，无需安装额外的 telnet 命令。

## 5. 只读检查路由器

~~~bash
python scripts/router.py doctor --host 192.168.5.1 --config private/telnet/config-original.xml
~~~

工具在本地读取 XML 中的 Telnet 登录信息，通过 Telnet 检查 UID 0、aarch64、br0、基础命令和 /Plugin 空间，不更改路由器。

不想自动读取 XML 时，可以省略 --config，按提示输入用户名和密码；密码输入不回显，工具不接受命令行密码参数。

## 6. 准备自己的 SSH 密钥

已有 Ed25519 密钥可直接使用其 .pub 公钥。没有时，在电脑上生成一对专用密钥：

~~~bash
ssh-keygen -t ed25519 -f ~/.ssh/sr7410_ed25519 -C sr7410
~~~

按提示设置私钥口令。只上传 .pub 公钥，**私钥始终留在电脑上**。安装器还会去掉公钥的注释，避免将电脑名或邮箱写入路由器。

## 7. 安装 SSH

~~~bash
python scripts/router.py install-ssh --host 192.168.5.1 --config private/telnet/config-original.xml --public-key ~/.ssh/sr7410_ed25519.pub
~~~

该命令会：

- 从本项目固定的 [ssh-deps-v1 Release](https://github.com/OwnDing/zte-sr7410/releases/tag/ssh-deps-v1) 下载 entware.lock.json 锁定的六个原始 Entware 包，对每个软件包验证既有 SHA256；已验证缓存可离线复用。
- 构建 aarch64 独立运行包，等长重定位专用二进制中的运行库、配置及 PTY 路径。
- 在电脑 LAN 地址临时提供**唯一随机 URL**，仅允许目标路由器读取本次安装包，不共享整个工作目录。
- 通过 wget 下载到 /var，并通过 hexdump 回读完整文件，电脑逐字节核对后才解包执行。无需原厂缺失的 sha256sum 或 base64 命令。
- 安装到 /Plugin/sr7410-ssh，为这台设备现场生成独立的 Ed25519 主机密钥。
- 挂载 /var/pts 并准备 PTMX，避免只有命令执行正常、交互登录失败的问题。
- 仅监听 br0 的 LAN 地址和 127.0.0.1，默认端口 22，关闭密码认证。
- 从本次 Telnet 会话读取 SSH 主机公钥并写入电脑私有 known_hosts，开启严格主机校验。

不会修改电脑的 ~/.ssh/config。自动生成独立配置：

~~~text
private/ssh/ssh_config
private/ssh/known_hosts
~~~

路由器系统中真正的 UID 0 用户名可能不同于 Telnet 配置中的用户名。安装器会自动识别，写入这份**本地私有**配置，README 不固定任何设备专有用户名。

安装后登录：

~~~bash
ssh -F private/ssh/ssh_config sr7410
~~~

常用选项：

| 选项 | 用途 |
| --- | --- |
| --ssh-port 2222 | 本机 22 端口已被其他服务占用时选择其他端口 |
| --identity 路径 | 公钥文件名无法推导匹配私钥路径时指定电脑私钥；不上传 |
| --client-dir private/ssh-new | 更改本地输出目录；已存在的目录不会覆盖 |
| --bind-address 电脑LAN地址 | 多网卡时手动选择供路由器下载的地址 |
| --cache-dir 路径 | 使用已下载且 SHA256 匹配的软件包 |
| --latest | 上游已更新、锁定版本无法下载时，忽略 entware.lock.json，改用 Entware 当前最新包（见下方说明） |

安装失败时不会开启自启，可能保留 /Plugin/sr7410-ssh 供排查。再次安装前先确认原因并按卸载章节清理，脚本不会覆盖已存在的目录或其他软件的运行库链接。

## 8. 验证 SSH，包括交互终端

如果私钥有口令，先在电脑解锁到 ssh-agent：

~~~bash
ssh-add ~/.ssh/sr7410_ed25519
python scripts/router.py verify-ssh
~~~

验证器分别检查公钥认证、UID 0 命令执行，以及强制分配 PTY 后的 /var/pts 终端。只有全部通过才提示成功。使用自定义 --client-dir 时，验证也传入同一目录。

Windows 用户可以先直接运行 ssh -F private/ssh/ssh_config sr7410，确认交互登录；自动验证需要私钥已能通过 ssh-agent 免交互解锁。

## 9. 可选：开启重启后自启

先完成上一步的 SSH 验证，再运行：

~~~bash
python scripts/router.py enable-autostart --host 192.168.5.1 --config private/telnet/config-original.xml
~~~

工具读取**本机** /etc/dlspeed_rt.tar.gz，在电脑验证实测版本的 SHA256；只在其中 dlspeed_monitor.sh 开头添加后台启动调用，保留其他成员内容与权限。再将经过回读校验的包写入原厂支持的 /Plugin/apps/dlspeed_rt.tar.gz 覆盖入口，保留原组件备份及本工具创建的包副本。

如果已有其他软件创建的覆盖包，或原厂组件版本不同，会停止，不覆盖。测速组件原有逻辑保留。原厂 /apps 是指向 /Plugin 的链接，启动脚本实际读取 /apps/apps/dlspeed_rt.tar.gz。

**启用命令不自动重启。** 请自行在后台重启，等待网络恢复后执行：

~~~bash
python scripts/router.py verify-ssh
python scripts/router.py status --host 192.168.5.1 --config private/telnet/config-original.xml
~~~

再次通过 SSH 命令与交互检查，才算完成本机重启验收。固件或测速组件升级后必须重新检查自启入口。

## 10. 停用与回退

如果已安装第 11 节的 Larktun、第 12 节的网络唤醒或第 13 节的上网控制，完整回退时先卸载它们，再卸载 SSH；它们共用 SSH 的自启入口，网络唤醒还复用 SSH 运行库（仍有其他 /Plugin/sr7410-* 工具时 uninstall-ssh 会拒绝执行并列出它们）。也可以直接运行[一键清理](#转让或出售前一键清理)一次性完成。

只关闭自启：

~~~bash
python scripts/router.py disable-autostart --host 192.168.5.1 --config private/telnet/config-original.xml
~~~

卸载本工具安装的 SSH：

~~~bash
python scripts/router.py uninstall-ssh --host 192.168.5.1 --config private/telnet/config-original.xml
~~~

卸载会先关闭自启，只删除与本工具保存副本逐字节相同的覆盖包，再停止本工具的进程并删除安装目录。若覆盖包后来被其他软件改动，会关闭本工具的自启标记并停止进一步删除，要求人工处理，避免误删。

RAM 中的 PTY 挂载保留到下一次重启；不会改变系统 /dev。上述命令不修改 Telnet 开关。

关闭 Telnet：在管理后台恢复**你自己的原始 config.bin** 并重启。恢复用户配置不会自动删除 /Plugin 中安装的软件或覆盖包；如需全部回退，应先卸载 SSH，再恢复原配置。

恢复出厂设置同样关闭 Telnet，并会删除 /Plugin/apps/ 中的开机覆盖包，但 /Plugin/sr7410-* 下的程序、密钥和节点身份会保留，详见[常见问题](#常见问题)。

## 11. 安装 Larktun，通过私网远程访问路由器

请先完成 SSH 登录、verify-ssh 和第 9 节的 SSH 自启配置。安装、停止和卸载期间使用局域网 SSH 连接。

这个原厂系统的 /usr、/etc 等路径只读，闪存容量有限。本项目使用专用安装器：公开 ARM64 程序以 gzip 保存到 /Plugin/sr7410-larktun，启动时解压到 /var/sr7410-larktun，并启用 userspace-networking。不要直接在路由器运行普通 Linux 的一键安装命令。

### 安装与授权

更新依赖后安装：

~~~bash
python -m pip install -r requirements.txt
python scripts/larktun_tool.py install
~~~

安装器下载并校验 larktun.lock.json 固定版本，通过加密 SSH 传输，不上传 Auth Key、账号或旧节点状态。官方下载站已更新、锁定版本校验失败时，加 `--latest` 使用当前版本（见[使用上游最新版本](#使用上游最新版本--latest)）。压缩程序约需 15～29 MiB 闪存空间（视版本，当前版本约 15 MiB），外加 4 MiB 余量，以及安装期间至少 128 MiB 可用 RAM。已有安装会被保留并停止操作。

在 [Larktun 控制台与官方说明](https://docs.larktun.com/docs/getting-started/linux-install-larktun)对应的工作空间中，为这台设备生成独立的一次性 Auth Key，然后在自己的交互终端执行：

~~~bash
python scripts/larktun_tool.py login
python scripts/larktun_tool.py status
~~~

按提示粘贴密钥，输入不回显；不要将真实密钥写进命令、README、Issue 或截图。默认控制服务器为 https://hs.larktun.com，可用 --login-server 指定自己的 HTTPS 控制服务器。工具通过 SSH stdin 发送密钥，路由器临时文件会在授权后删除；登录状态仅保存在设备的私有目录。

必须看到状态为 Running，并取得**自己设备**的私网 IP。默认关闭接管 DNS 和接受其他节点路由。

### 开放路由器网页与 SSH

用户态节点能 ping 通，不代表原厂网页和 SSH 自动可访问。显式创建两条私网 TCP 转发：

~~~bash
python scripts/larktun_tool.py expose-router
python scripts/larktun_tool.py configure-remote-ssh
~~~

第一条命令将本节点私网 TCP 80、22 转到本机 127.0.0.1 的对应端口，仅在 Larktun 网络内按 ACL 提供访问，不开启公网 Funnel 或 WAN 端口映射。SSH 使用其他端口时加 --ssh-port，例如 --ssh-port 2222。

第二条命令生成 private/ssh/ssh_config.larktun 与 known_hosts.larktun，沿用此前通过可信 LAN 会话固定的设备主机公钥，保留严格校验，不修改原有 LAN 配置。

另一台设备连接同一账号 / 工作空间的 Larktun 后，用 status 显示的本机 IP 打开 **http://你的设备私网IP/**；当前电脑连接 Larktun 后可使用：

~~~bash
ssh -F private/ssh/ssh_config.larktun sr7410-vpn
~~~

请在手机关闭 Wi-Fi、改用移动网络后验证网页；SSH 也需实际登录验证。SSH 仍使用本机原有密钥认证，网页仍使用自己的管理密码。其他电脑或手机的 SSH 客户端还需使用已被路由器授权的密钥，不要公开或随意复制私钥。

以上命令只配置路由器本身两个端口，不会自动打通整个家庭 LAN。**用户态也可以做子网转发**；如需访问 NAS 等设备，另行宣告 LAN 网段，再在控制台批准并放行 ACL。例如下面的示例要求 br0 实际连接 192.168.1.0/24：

~~~bash
python scripts/larktun_tool.py advertise-subnet --subnet 192.168.1.0/24
python scripts/larktun_tool.py subnet-status
~~~

请替换成自己的 LAN 网段。脚本保留其他已宣告路由、DNS、登录和 Serve 设置，不自动批准控制台路由或更改 ACL。批准后，让外部客户端接受子网路由，再通过 LAN 设备的原始 IP 验证 TCP 服务。用户态以连接代理方式支持 TCP、UDP，不能等同完整的三层 IP 转发。更多限制与回退见 [子网路由说明](docs/LARKTUN.md#6-可选宣告家庭-lan-子网)。

### 自启、检查和回退

~~~bash
python scripts/larktun_tool.py enable-autostart
~~~

工具在确认现有覆盖包属于本仓库后，将其更新为 SSH 与 Larktun 共用的启动入口；不覆盖其他软件的包，不自动重启。随后自行在后台重启，依次运行 verify-ssh、Larktun status，再完成移动网络访问验收。

**Larktun 自启依赖共享 SSH 自启入口。关闭 SSH 自启会同时停止 Larktun 开机启动；单独关闭 Larktun 自启不影响 SSH。**

~~~bash
python scripts/larktun_tool.py disable-autostart
python scripts/larktun_tool.py stop
~~~

重新运行 start 可使用设备保存的状态恢复连接。

运行时文件只在内存中：程序解压到 /var/sr7410-larktun；--statedir 也指向内存中的 /var/sr7410-larktun/state（保存网络锁、证书和 DERP 缓存，本方案不依赖其持久化），节点身份仍保存在闪存上的 larktund.state。daemon.log 超过 1 MiB 时自动转存为 daemon.log.1 并清空，最多占用约 2 MiB 内存。

如果电脑是通过 Larktun 的子网路由访问路由器（例如 192.168.x.1 的路由经过 Larktun 隧道），停止、启动或卸载 Larktun 会切断当前 SSH 会话，命令看起来会卡住；此时路由器端通常已完成操作。请改用直连局域网执行这些命令。清除该节点全部 Serve 转发用 reset-serve。彻底卸载 Larktun：

~~~bash
python scripts/larktun_tool.py uninstall
~~~

这会删除设备上的节点登录状态，但保留 SSH；在控制台清理对应节点。若要完全回退，顺序为 **Larktun → SSH → 恢复原始配置**。

更多端口、自启升级、证书、空间不足、只 ping 通和私网 SSH 主机校验问题，见 [完整指南](docs/LARKTUN.md)。

## 12. 可选：在后台“应用”中增加“网络唤醒”

在原厂网页 **应用 → VPN** 下方增加 **网络唤醒**：可添加设备名称与 MAC（也可从已关联设备中选择），表格中每行有 **唤醒** 按钮，支持编辑与删除。**不重刷固件、不修改只读分区**：网页改动在 RAM 中通过 bind mount 叠加，停止或卸载后原厂页面立即恢复。

网页类功能（本节的网络唤醒、第 13 节的上网控制）都以插件形式挂在同一个**共享网页层**（/Plugin/sr7410-web）上，设计见[不刷机增加功能的原理](#不刷机增加功能的原理)第 5 点：安装任一插件时自动安装或升级共享网页层，插件之间互不依赖，可以单独安装、停止或卸载，安装顺序不限；卸载最后一个网页插件时共享网页层随之删除。

以下命令如果用 ~/.ssh/config 里自己的主机别名登录（而不是 private/ssh/ssh_config），在每条命令后加 `--ssh-host 别名`，例如 `--ssh-host sr7410`。第 13 节相同。

### 前提

已完成第 7～9 节的 SSH 安装与 SSH 自启，并且固件网页与实测版本一致（工具会校验原厂 app.js 的 SHA256，不一致时拒绝安装）。唤醒程序 etherwake 来自 Entware（固定版本与 SHA256），复用 SSH 专用运行库。

### 安装与状态

~~~bash
python scripts/wol_tool.py install
python scripts/wol_tool.py status
~~~

安装后立即生效，无需重启：登录后台，打开 **应用 → 网络唤醒**（位于 VPN 下一项，不在顶部导航栏）。

**看不到该节点时，先清除浏览器缓存。** 补丁版前端脚本与原厂同名（app.6beff39.js），路由器只发 ETag、不发 Cache-Control，部分浏览器会直接沿用缓存中的原厂版本，普通刷新无效。此时 `status` 显示“已生效”，用无痕 / 隐私窗口登录即可看到节点。处理方法：

- Chrome / Edge：在后台页面按 F12，右键刷新按钮选择“清空缓存并硬性重新加载”；或在地址栏左侧图标 → 网站设置中清除数据，然后重新登录。
- iPhone Safari：设置 → Safari → 高级 → 网站数据，删除 192.168.x.1 的数据。

每台访问过后台的设备都需清理一次。安装、启停或卸载任一网页插件都会改变这个文件，之后可能需要再次清理。

### 开机自启

接入本仓库共享的 SSH 自启入口（与 Larktun 相同），不自动重启：

~~~bash
python scripts/wol_tool.py enable-autostart
~~~

随后自行重启路由器，登录后台确认节点与已保存设备仍在。关闭共享 SSH 自启也会停止网络唤醒的开机加载。

### 停止、关闭自启与卸载

~~~bash
python scripts/wol_tool.py stop                # 移除本页面（其他插件页面不受影响），保留已保存设备
python scripts/wol_tool.py start               # 重新加入页面
python scripts/wol_tool.py disable-autostart   # 关闭开机加载，SSH 自启入口保留
python scripts/wol_tool.py uninstall           # 删除程序与已保存设备，SSH 保留
~~~

卸载只删除网络唤醒自己的目录与开机标记，不影响 SSH 运行库、Larktun、其他插件和共享开机入口。完全回退顺序为 **网络唤醒 / 上网控制 / Larktun → SSH → 恢复原始配置**。

### 升级

再次运行 `install` 即原地升级，已保存设备与自启标记保留。**不要先 uninstall 再 install**：卸载会删除已保存设备。

**从旧版网络唤醒升级**（旧版自己覆盖原厂网页，路由器上没有 /Plugin/sr7410-web）：先升级网络唤醒，再安装上网控制。旧版仍在时安装上网控制会被拒绝（不做任何修改），并提示先升级网络唤醒。

~~~bash
python scripts/wol_tool.py install             # 卸下旧覆盖、接入共享网页层，保留已保存设备与自启标记
python scripts/wol_tool.py enable-autostart    # 原已开启自启时：把开机入口刷新为通用插件循环
python scripts/wol_tool.py status
~~~

旧版开机入口其实仍能启动新版网络唤醒，但 `status` 会显示自启“未启用”，运行一次 `enable-autostart` 即可；它只在入口确属本仓库时才替换。升级后在浏览器中强制刷新后台（见上文清除缓存）。

### 说明与限制

- 唤醒包由 etherwake 从 br0 以广播帧发出，不依赖 Perl 或其他额外包。
- 目标电脑需在 BIOS/UEFI 与网卡驱动中开启 Wake-on-LAN，并建议用网线连接 LAN 口；多数网卡在无线连接或完全断电时无法唤醒。
- 后台接口沿用原厂登录校验，所有修改与唤醒请求另外校验会话 CSRF Token；只有已保存且再次校验过格式的 MAC 才会传给 etherwake。
- `python scripts/web_tool.py status` 查看共享网页层与当前已加载的插件页面；`web_tool.py stop` 一次移除全部网页覆盖（插件仍安装，各自 `start` 可恢复）。

不连接路由器也可以先在本机预览全部插件页面（只读镜像原厂前端，使用模拟数据）：

~~~bash
python scripts/web_preview.py --fetch --host sr7410   # 首次：只读镜像前端到 private/
python scripts/web_preview.py                         # 打开 http://127.0.0.1:8410/#/app/application
~~~

## 13. 可选：按 MAC 控制上网（黑名单 / 白名单）

在 **应用 → 网络唤醒** 下方增加 **上网控制**，按 MAC 地址控制设备能否访问互联网，**有线与无线设备都生效**。原厂“在线设备”的黑名单只作用于无线（防蹭网，直接拒绝 Wi-Fi 关联），有线设备无法加入。

- **关闭**：不拦截任何设备（新安装的默认值）。
- **黑名单模式**：黑名单中的设备无法访问互联网，其他设备不受影响。
- **白名单模式**：只有白名单中的设备可以访问互联网，其他设备（包括以后新接入的设备）都无法上网。

黑名单与白名单分开保存，切换模式不会丢失另一份名单。只限制访问互联网（IPv4 与 IPv6）；局域网互访、路由器管理页面、SSH、DHCP 与 DNS 不受影响，被拦截的设备仍可登录后台。与网络唤醒同属共享网页层的插件，两者互不依赖。

### 前提

已完成第 7～9 节的 SSH 安装与 SSH 自启，并且固件网页与实测版本一致（同第 12 节）。**不需要下载任何 Entware 包**，只用固件自带的 iptables / ip6tables 及其 MAC 匹配模块（安装前会检查），也不依赖 SSH 运行库。已安装旧版网络唤醒时，先按第 12 节“升级”处理它。

### 安装与状态

~~~bash
python scripts/macacl_tool.py install
python scripts/macacl_tool.py status
~~~

安装后立即生效，无需重启：登录后台，打开 **应用 → 上网控制**（看不到时按第 12 节清除浏览器缓存）。新安装为“关闭”模式，不拦截任何设备。在页面中选择模式、在黑名单或白名单中添加设备（可从已关联设备中选择，当前这台设备会标注“本机”），保存即生效。首次启用请按下面的“安全的启用步骤”。

### 开机自启

测试满意后再开启，开机时按已保存的模式与名单自动恢复规则（接入共享 SSH 自启入口，不自动重启）：

~~~bash
python scripts/macacl_tool.py enable-autostart
~~~

随后自行重启路由器，用 `status` 确认规则已恢复。关闭共享 SSH 自启也会停止上网控制的开机恢复。

### 停止、关闭自启与卸载

~~~bash
python scripts/macacl_tool.py off                 # 紧急恢复：切换为“关闭”并清除规则，名单保留，页面保留
python scripts/macacl_tool.py stop                # 清除全部规则并移除本页面，模式与名单保留
python scripts/macacl_tool.py start               # 按保存的模式重建规则并加入页面
python scripts/macacl_tool.py disable-autostart   # 关闭开机恢复，SSH 自启入口保留
python scripts/macacl_tool.py uninstall           # 清除规则，删除程序、模式与名单，SSH 保留
~~~

卸载只删除上网控制自己的目录、防火墙链与开机标记，不影响网络唤醒、Larktun、SSH 和共享开机入口。完全回退顺序同第 12 节。

### 升级

再次运行 `install` 即原地升级，模式、名单与自启标记保留。升级过程中规则会先清除再重建，约有几秒不拦截。**不要先 uninstall 再 install**：卸载会删除名单。

### 安全的启用步骤

1. 在这台电脑上打开 **应用 → 上网控制**，确认页面显示的“当前这台设备的 MAC”就是本机。电脑经网线或 Wi-Fi 直连路由器时才会显示；经手机热点、Larktun 远程访问时不显示，此时没有自我保护，不要在这种连接下启用白名单。
2. 先试黑名单：把一台不重要的设备加入黑名单，切换为“黑名单模式”并保存，确认它无法上网、其他设备正常。
3. 需要白名单时：**先把本机和所有必须上网的设备（含其他电脑、手机、电视、摄像头、智能家居、Mesh 子路由等）加入白名单**，再切换为“白名单模式”。白名单模式下，未列出的设备（包括以后新接入的）都会立刻断网。
4. 测试满意后再运行 `enable-autostart`。

**防止把自己锁在外面**：会让当前浏览器所在设备断网的操作一律拒绝——黑名单模式下不能把本机加入黑名单；本机不在白名单时不能切换到白名单模式；白名单模式下不能删除或修改本机条目。即使设备被拦截，它仍能打开路由器后台和 SSH，可以在任何局域网设备上切回“关闭”，或运行 `macacl_tool.py off`。

### 实现原理

有线 LAN 口（eth1～4）与全部无线接口都桥接在 LAN 网桥 br0 上，设备访问互联网的数据包都要从 br0 经路由器转发到 WAN，也就是都经过防火墙的 FORWARD 链。因此在这里按源 MAC 过滤，有线与无线同样生效。原厂“在线设备”黑名单则是在无线驱动层拒绝 Wi-Fi 关联，所以只能管无线。

- **不改原厂的链。** 原厂的 acl_forward、macfilter、parent_control 等链内容不变；macfilter 虽为空，但由原厂 cspd 管理、随时可能被清空重建，因此不复用。
- **新增独立链 `sr7410_macacl`**（IPv4 与 IPv6 各一条）：黑名单模式为“名单内 MAC → 拒绝”；白名单模式为“名单内 MAC → 返回（继续走原厂规则）”，最后一条“其余全部拒绝”。
- **在 FORWARD 第一条插入一条跳转** `-i br0 ! -o br0 -j sr7410_macacl`，这是唯一一处改动原有链：只匹配“从局域网进来、转发到别处”的上网流量。访问路由器自身（后台、SSH、DHCP、DNS）走 INPUT 链，局域网互访不离开 br0，都不受影响。“关闭”模式下跳转与新链全部删除，防火墙与原厂完全一致。
- **更新无放行间隙**：先建好新链并插入跳转，再删除旧链并改名。
- **立即生效**：规则变化后清空中兴 NPU 硬件加速的转发表（`/proc/zte/sys/ffe/cmd`），否则已加速的连接会绕过防火墙。
- **守护**：固件在 WAN 重拨或修改防火墙设置时会重建 FORWARD，守护进程每 15 秒检查，跳转不在第一条就重新应用。
- **持久化**：防火墙规则只在内存中；闪存上只保存 /Plugin/sr7410-macacl/acl.conf（模式）与 rules.db（名单），开机时按它们重建规则。
- **网页接口**校验登录、CSRF 与 MAC 格式，并从路由器的 ARP / 邻居表查出浏览器所在设备的 MAC，用于自我保护。

### 说明与限制

- 手机、平板默认对每个 Wi-Fi 使用“私有 / 随机 MAC 地址”，更换后规则会失效。请在设备的该网络设置中关闭私有地址，或以设备当前显示的 MAC 为准。
- MAC 地址可被修改，本功能适合家庭管理，不是安全隔离手段。
- 每个名单最多 128 台设备。
- 官方固件升级后页面不再出现（网页校验不通过），但防火墙规则仍按已保存的模式生效；需要调整时用 `off` 或 `stop`。

## 转让或出售前：一键清理

原厂恢复出厂只清空 /Plugin/apps/，本仓库安装在 /Plugin/sr7410-* 的程序、SSH 主机密钥、授权公钥、Larktun 节点身份、网络唤醒设备列表和上网控制名单都会留在闪存上（详见[不刷机增加功能的原理](#不刷机增加功能的原理)）。转让、出售或彻底回退前，先运行：

~~~bash
python scripts/purge_all.py --dry-run     # 先预览将删除的内容，不做修改
python scripts/purge_all.py               # 输入 PURGE 确认后执行
~~~

使用 ~/.ssh/config 别名时加 `--ssh-host 别名`。一次完成：清除上网控制的防火墙规则；卸下共享网页层的网页覆盖；删除本仓库的开机覆盖包，并把已解压的测速监控脚本恢复为原厂版本；删除全部 /Plugin/sr7410-* 目录与 /var 中的运行文件、日志和链接；最后停止 Larktun 与 SSH 监听。

- 只删除本仓库的路径。开机覆盖包只有与 SSH 记录的副本一致，或包含本仓库启动代码时才删除；其他软件放置的包保留。
- 不依赖各工具自己的卸载脚本，因此恢复出厂后残留、安装失败的半成品也能清理。
- 按命名约定自动发现：所有 /Plugin/sr7410-* 与 /var/sr7410-* 内容、源自这些目录的网页覆盖、指向它们的链接及从中运行的进程。以后新增功能遵守[约定](CONTRIBUTING.md#新增路由器端功能的命名约定)即可被清理，无需修改清理命令。
- 脚本先上传到路由器内存再独立执行，忽略连接断开；会切断当前连接的服务最后才停止。建议在局域网而非 Larktun 连接下执行，以便看到完整输出。
- 完成后 SSH 不再可用；随后在后台恢复出厂设置，清除用户配置中的 Telnet 开关与内存残留。
- 电脑上的 private/ssh、~/.ssh/config 中的相关条目和 Larktun 控制台中的节点需另行删除。

## 使用上游最新版本（--latest）

Entware 和 Larktun 官方下载站都会更新：旧版本可能下架，同名包也可能被重新构建，导致锁定文件中的 SHA256 不再匹配，默认安装因此停止。确认接受未经本设备实测的新版本时，可加 `--latest`：

~~~bash
python scripts/build_ssh.py --latest                 # 只构建，不连接路由器
python scripts/router.py install-ssh ... --latest
python scripts/build_larktun.py --latest
python scripts/larktun_tool.py install --latest
python scripts/wol_tool.py install --latest
~~~

该参数只放开“与锁定版本一致”这一项：

- Entware 包从官方索引读取当前文件名与 SHA256，下载后仍按索引核对。
- Larktun 官方不提供校验文件，只检查大小上限、AArch64 ELF 和静态链接。
- 二进制路径替换次数、文件长度、原厂组件与 app.js 校验、覆盖包归属检查全部保留，检查不通过仍会停止。
- 最新文件缓存在各缓存目录的 latest/ 子目录，不与锁定版本混用；上游再次变化时自动重新下载。构建出的 VERSION 带 unpinned 标记，命令会打印实际文件的 SHA256，方便记录。

新版本可能与本固件不兼容。请先在可回退的状态下安装并完成 verify-ssh 等验收，必要时用 Telnet 卸载回退。

## 常见问题

**能执行 SSH 命令，却出现 PTY allocation request failed / shell request failed？**

原厂 /dev 只读，且没有可用的 /dev/pts。本项目仅修改 SSH 专用 libc 的路径，使用 /var/pts 独立 devpts 实例。通过仍然可用的 Telnet 检查 /var/sr7410-ssh/ssh.log，执行 /Plugin/sr7410-ssh/start.sh 后重新验证；不要替换固件 libc 或强行重挂根文件系统。

**install-ssh 下载卡住？**

电脑和路由器要能互访，关闭无线客户端隔离；允许 Python 进程接收可信 LAN 入站连接，多网卡时指定 --bind-address。安装器不更改系统防火墙。

**Entware 下载失败或 SHA256 不一致？**

先更新到本仓库最新版本。早期版本从 Entware 滚动源下载，旧 Dropbear 已被移走，其他同名包也可能被重建；这会导致 Download failed 或 SHA256 mismatch（[Issue #2](https://github.com/OwnDing/zte-sr7410/issues/2)）。修复版改为本项目固定的 HTTPS Release，保留原来通过设备验证的六个包和全部哈希，不自动升级依赖。

如果只在下载阶段失败，安装器尚未写入路由器的安装目录，可更新后重试。若曾手动修改锁文件或哈希、并已将新版运行库写入 /Plugin/sr7410-ssh，先按卸载章节清理本工具的失败安装，再使用未修改的修复版；不要直接覆盖目录、删除其他安装的链接或替换固件运行库。

下载失败时检查电脑是否能访问 GitHub Releases 及其附件下载域名。也可从 [ssh-deps-v1](https://github.com/OwnDing/zte-sr7410/releases/tag/ssh-deps-v1) 手动下载锁文件列出的六个 .ipk，放入 .cache/entware 或通过 --cache-dir 指定其他目录。已存在但不匹配的缓存会被拒绝；只删除对应的损坏缓存后从固定 Release 重新下载。无需在路由器上下载源码附件。

绝不能通过关闭哈希校验、把 SHA256 改成临时下载文件的值、或者仅换成新版 Dropbear 来绕过错误。完整来源、对应源码、许可和维护方法见 [SSH 固定依赖说明](third_party/ssh/README.md)。如确需使用 Entware 当前版本，使用 `--latest` 参数（见[使用上游最新版本](#使用上游最新版本--latest)），它仍按 Entware 索引校验，并保留其他全部检查。

**恢复出厂设置后会怎样？怎么重新启用或清理？**

原厂恢复出厂只执行 `rm -rf /apps/apps/*`（即清空 /Plugin/apps/），并恢复默认用户配置：开机覆盖包被删除、Telnet 关闭，SSH、Larktun、网络唤醒和上网控制都不再启动，后台恢复原厂页面。但 /Plugin/sr7410-* 不在该目录中，程序、SSH 主机密钥、授权公钥、Larktun 节点身份、网络唤醒设备列表和上网控制名单都会保留。

要清理残留：重新导入第 3 节生成的 Telnet 配置，通过 Telnet 执行 /Plugin/sr7410-ssh/start.sh 临时启动 SSH，再运行 `python scripts/purge_all.py`（恢复出厂流程依据原厂程序分析整理，尚未在设备上实测）。之后如需重新使用，按 README 从 SSH 开始重新安装。转让或出售路由器前，应先运行一键清理，再恢复出厂。

**官方固件升级会失败吗？升级后还能用吗？**

以下依据原厂程序分析整理，尚未实际升级验证。

不会与刷写本身冲突：闪存有 kernel1/kernel2、rootfs1/rootfs2 两套分区，升级由 fw_flashing 写入另一套；本仓库从不写固件分区，网页覆盖也只在内存中。

主要风险是内存空间。cspd 把升级包下载到 /var/tmp/fw.bin（网页本地上传使用 /var/tmp/upgradeTmpFile），都在约 85 MB 的 /var 内存盘上。Larktun 在 /var 中解压了约 40 MB 程序，网络唤醒约 2.5 MB，剩余约 44 MB；当前根文件系统约 56 MB，整包下载时可能空间不足。固件虽有分片升级逻辑，但无法确认在线升级一定使用。升级前建议释放内存：

~~~bash
python scripts/larktun_tool.py stop
ssh sr7410 'rm -f /var/sr7410-larktun/larktun /var/sr7410-larktun/larktund'   # stop 不删除已解压程序；下次 start 会重新解压
python scripts/web_tool.py stop        # 一次移除全部插件页面
~~~

（使用 ~/.ssh/config 别名时为各命令加 `--ssh-host`。）升级完成后路由器重启，各功能按下表恢复；如升级擦除了 /Plugin，或厂商通过 /Plugin/apps/ 推送了新测速组件，本仓库的功能会失效，但不会导致升级失败。最稳妥的做法是升级前运行[一键清理](#转让或出售前一键清理)，升级后再按新固件重新安装。

| 功能 | 升级成功后 | 原因 |
| --- | --- | --- |
| 开机入口 | 大概率仍有效 | 当前 init.norm 与 /etc/dlspeed_tar.sh 都优先使用 /Plugin/apps/dlspeed_rt.tar.gz，前提是新固件保留此规则且 /Plugin 未被擦除 |
| SSH | 大概率可用 | 使用自带运行库，只依赖内核接口；升级若重置用户配置，Telnet 会关闭，但不影响已安装的 SSH |
| Larktun | 大概率可用 | 静态链接程序，不依赖固件库 |
| 网络唤醒 | 自动停用，后台保持原厂页面 | 新固件的 app.js 哈希会变化，共享网页层比对不一致时拒绝叠加，不会损坏后台 |
| 上网控制 | 规则仍按已保存的模式生效，但页面不出现 | 防火墙规则不依赖网页；需要调整时用 `macacl_tool.py off` 或 `stop` |

升级后的副作用：只要本仓库的开机覆盖包还在，新固件仍会解压它，运行的是**旧固件的测速组件**，固件自带的新版测速组件不会被使用；安装器只接受实测版本的原厂组件哈希，因此在新固件上也无法重新生成覆盖包。升级后请：

1. 检查 SSH、Larktun 是否正常。
2. 如需使用新版测速组件，运行 `python scripts/router.py disable-autostart ...` 删除覆盖包（SSH 等将不再开机自启）。
3. 针对新固件重新适配后再启用：更新锁定的原厂组件与 app.js 哈希，确认网页插件依赖的 VPN 路由位置、前端模块编号与 Lua 扩展点未变。

**重启或卸载 Larktun 时 SSH 命令卡住？**

电脑可能是经由 Larktun 隧道访问路由器的。停止 larktund 会切断连接，客户端一直等待；路由器端操作通常已完成。改用直连局域网，再用 status 确认结果。

**提示 /var/zsl 被其他软件使用？**

该短路径是等长二进制重定位所需，可能与此前安装的同类运行包冲突。脚本会保留现有环境并退出。不要直接删除现有链接；先确认原软件的用途与回退方式。

**本机 IP 改了，SSH 连不上？**

监听地址保存在路由器 /Plugin/sr7410-ssh/settings.conf。通过 Telnet 核对 br0 的新地址后更新 SSH_LAN_IP，再停止并启动本工具 SSH；同时更新电脑私有 ssh_config 的 HostName。不要编辑其他未知配置。

**能否直接用 zteOnu 的 80 端口方法？**

本次固件测试未成功，所以使用配置备份法。这不代表所有型号或固件都无法使用该工具。本项目不要求修改网卡 MAC、降级或刷机。

## 文件结构与开发检查

~~~text
scripts/config_tool.py          配置修改入口
scripts/build_ssh.py            只构建 SSH 运行包，不连接路由器
scripts/prepare_ssh_release.py  为维护者准备固定公开依赖与源码附件
scripts/router.py               安装、验证、自启、状态和卸载入口
scripts/check_public_tree.py    待发布文件隐私检查
scripts/build_larktun.py        构建固定版本 Larktun 压缩包
scripts/larktun_tool.py         安装、授权、状态、私网访问、自启与卸载
scripts/wol_tool.py             网页网络唤醒：安装、状态、启停、自启与卸载
scripts/macacl_tool.py          按 MAC 上网控制：安装、状态、启停、自启、紧急关闭与卸载
scripts/web_tool.py             共享网页层状态与整体停止（插件安装时自动安装）
scripts/web_preview.py          不连接路由器的插件页面本地预览
scripts/purge_all.py            一键清理本仓库在路由器上的全部内容
router/purge/purge.sh           清理脚本（路由器端执行）
sr7410/                        电脑端实现
router/                        路由器端启动、停止、安装与回退脚本
entware.lock.json               固定 SSH Release 地址、原包版本和 SHA256
third_party/ssh/                对应源码锁文件、许可与发布说明
larktun.lock.json               固定 Larktun 版本、官方源和 SHA256
router/larktun/                 Larktun 设备端脚本
web.lock.json                   固定原厂 app.js 的 SHA256
wol.lock.json                   固定 etherwake 版本和 SHA256
router/web/                     共享网页层：加载器、Lua 公共库、接口登记与覆盖脚本
router/common/                  所有插件共用的安装、启停、卸载与自启脚本
router/wol/                     网络唤醒插件（plugin.conf、web/page.js、web/data.lua）
router/macacl/                  上网控制插件（防火墙服务、页面与接口、清理钩子）
docs/LARKTUN.md                 完整 Larktun 安装与远程访问指南
docs/ARCHITECTURE.md            各功能的实现与安全边界
docs/VALIDATION.md              设备验证记录与验收边界
CONTRIBUTING.md                 提交规范与新增功能的命名约定
docs/images/telnet-guide.png    操作说明图
tests/                         完全合成的测试数据与本地模拟 Telnet 服务
private/                       本机私有文件，Git 忽略
build/ 与 .cache/              构建产物与公开包缓存，Git 忽略
~~~

~~~bash
python -m unittest discover -s tests -v
python scripts/check_public_tree.py
git diff --check
~~~

本地传输模拟测试需要 hexdump；路由器的 wget 在模拟服务中实现，电脑不必额外安装 wget。GitHub Actions 会安装需要的工具并检查 Shell 脚本。测试不连接真实路由器，不包含真实配置。

发布前请检查 git status，确认 private、构建包和用户密钥未进入暂存区。隐私脚本检查明显敏感材料，不能替代对 Issue 附件、图片和后续新增内容的人工检查。

## 致谢与许可

- [mkst/zte-config-utility](https://github.com/mkst/zte-config-utility)：配置格式、编解码实现及 SR7410 公开型号参数。
- [Entware](https://github.com/Entware/Entware)：aarch64 软件包。
- [Dropbear](https://matt.ucc.asn.au/dropbear/dropbear.html)：SSH 服务。
- [Linux devpts 文档](https://docs.kernel.org/filesystems/devpts.html)：独立 PTY 实例。
- [telnetlib3](https://github.com/jquast/telnetlib3)：兼容现代 Python 的 Telnet 客户端。
- [Septrum101/zteOnu](https://github.com/Septrum101/zteOnu) 与 [原始论坛讨论](https://www.right.com.cn/forum/forum.php?mod=viewthread&tid=8390754)：前期方法参考。

本项目原创脚本采用 [MIT](LICENSE)。第三方软件与图片说明见 [NOTICE](NOTICE.md)；仓库不附带原厂固件组件或第三方运行二进制。
