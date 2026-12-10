# 实现与边界

## 配置修改

电脑端复用固定 revision 的 zte-config-utility 进行编码与 AES 解码。额外检查外层 60 字节 Type 4 头、单个 AES 块的长度、内层压缩头与块偏移、两类 CRC、解压大小上限和 XML 结构。

脚本先要求原始文件编码往返逐字节一致，再进行局部字节替换，不使用 XML 序列化器重写整份配置。因此除 TelnetCfg / Row 0 的 TS_Enable、Lan_Enable 值外，配置字节保持原样；账号、密码、Wi-Fi 与其他数据库内容全部沿用用户自己的值。

所有内容检查在创建输出目录前完成。输出目录必须不存在，输出文件以排他创建方式写入，Unix 权限为目录 0700、文件 0600。Windows 文件权限还应由操作系统 ACL 保护。

## 独立 SSH 运行库

原厂用户空间不能直接运行所选 Entware Dropbear，且根文件系统只读。本项目仅对下载并验证的 SSH 专用二进制做等长替换：

| 原路径 | 新路径 | 作用 |
| --- | --- | --- |
| /opt/lib | /var/zsl | 指向 /Plugin/sr7410-ssh/lib |
| /opt/etc | /var/zse | 指向系统 /etc，只读取账户等配置 |
| /dev/ptmx | /var/ptmx | SSH 专用 libc 的 PTMX 路径 |
| /dev/pts | /var/pts | SSH 专用 libc 的终端路径 |

每个文件先核对已验证的上游二进制 SHA256，再核对替换次数，最后要求文件长度不变。它不是通用 ELF 修改器，只接受锁定版本。

原始包从本项目固定 `ssh-deps-v1` Release 下载，原包 SHA256 不变；Entware 滚动源仅记录为来源，不作为自动回退地址。同名包被重建时也不能接受新内容。源码、Entware 配方/补丁/配置和第三方许可随 Release 同时提供，详见 [对应资料](../third_party/ssh/README.md)。已验证的缓存可离线构建；CI 另用空缓存检查公网下载，避免本机旧缓存掩盖上游文件失效。

启动脚本使用 newinstance 挂载独立 devpts。系统 /dev、系统运行库与原厂账户文件均不修改。已存在但指向其他运行环境的短路径会导致停止安装，避免接管其他软件。

## 安装与认证

安装包通过电脑 LAN 地址临时提供，端点使用随机路径，并限制连接源为指定路由器。HTTP 服务不共享目录或其他文件，传输完成即关闭。Telnet 本身没有加密，初次认证与主机公钥固定依赖当前可信 LAN 会话。

原厂没有 sha256sum 或 base64，因此通过 hexdump 回读下载文件，电脑比较完整字节。只在一致后解包执行。公网 Entware 包另与仓库锁定的 SHA256 比较。

只传输用户自己的 Ed25519 公钥，移除其注释；私钥不读取上传、不放入安装包。SSH 主机私钥在设备上生成并持久保存。设备主机公钥通过 Telnet 获取到本地 known_hosts，而非跳过主机身份检查。

SSH 使用系统原生 UID 0 账号，关闭密码认证，监听 LAN IPv4 与回环地址，不添加 WAN 监听或防火墙规则。本地客户端配置写入 Git 忽略的 private 目录。

## 自启与回退

原厂 /etc/init.norm 优先从 /apps/apps/dlspeed_rt.tar.gz 解压组件，其中 /apps 指向 /Plugin；否则使用 /etc/dlspeed_rt.tar.gz。

电脑首先确认原厂组件 SHA256 与实测版本相同，保留归档全部成员，只修改 dlspeed_rt/dlspeed_monitor.sh，添加受 autostart.enabled 标记控制的后台启动语句。SSH 初装通过 Telnet 完整回读核对，后续 Larktun 通过严格主机校验的 SSH 更新共享入口。原厂只读组件始终保留。

启用时拒绝其他软件已经存在的覆盖包。保存本工具创建包的完整副本，禁用时使用 cmp 逐字节核对归属，避免删除后来被其他软件改动的包。禁用标记后，即使之前解压出的 monitor 仍存在，也不会再次触发 SSH 自启。

卸载只停止 PID 文件对应且命令行属于本工具的进程，不使用 killall dropbear。RAM 中可能被其他进程使用的 PTY 挂载不强制卸载，下一次重启自然释放。

## Larktun

Larktun 安装器依赖已经配置的 SSH。构建器从官方 HTTPS 下载锁定的静态 ARM64 二进制，检查大小、SHA256、架构及不存在动态 ELF 解释器；压缩副本与独立 CA 证书写入可写闪存，运行程序在 RAM 中解压。每台设备自行生成状态，构建包不含身份材料。

安装包和 Auth Key 都通过已有严格主机校验的 SSH 通道发送，不重新开启文件共享或关闭 SSH 主机校验。Key 从隐藏终端输入直接进入 SSH stdin，仅在路由器 RAM 文件中短暂存在，以 file: 参数读取；正常退出和常见中断信号会清理文件。授权结果的原始错误输出不直接回显，避免泄漏 Key 或登录链接。

用户态模式不依赖原厂 TUN，也不会自动接管家庭 LAN。显式 TCP Serve 将私网端口转给回环地址的原厂 HTTP / Dropbear，保留原认证方式。独立私网 SSH 配置从已固定的 LAN 主机公钥派生，新增文件保持私有，不改变 LAN 连接配置。

共享启动钩子在 SSH 自启标记存在时启动 SSH，并启动所有带 autostart.enabled 标记的 /Plugin/sr7410-* 工具（含 Larktun）。刷新入口前后均检查包归属与组件内容，只更新本仓库持有的快照与覆盖包，避免与原有 SSH 回退逻辑冲突。单独禁用 Larktun只移除自己的标记；禁用 SSH 自启会禁用整个共享入口。

larktund 以 --state 指向闪存上的身份文件，并显式以 --statedir 指向 /var/sr7410-larktun/state。未指定时该版本无法推导状态目录，会持续输出 network-lock 提示；该目录只存放网络锁、证书、DERP 地图缓存与 Taildrop 临时文件，本方案均不依赖其持久化，放在内存中可避免闪存写入。

Larktun 卸载删除自己的程序、RAM 文件及节点状态，保留 SSH，控制台节点由用户另行清理。完整卸载应先处理 Larktun，再处理共享入口的 SSH。

## 共享网页层与插件

原厂网页由只读根分区上的 Vue 编译包（app.js）、Lua 字节码框架（thinklua）与数据模块（webmodules）组成；“应用”页的子项写死在 app.js 的路由表中，后端 `_type=vueData` 请求按 `page_mgr/srp_table_conf.lua` 白名单把 `_tag` 映射到数据文件，并由白名单项决定是否要求登录。

所有网页功能共用一个共享网页层（/Plugin/sr7410-web，源码 router/web），它是三处原厂文件覆盖的唯一持有者，各插件只提供自己的页面与接口，互不修改：

- 前端核心补丁：电脑端校验原厂 app.js 的 SHA256，只把“VPN”路由所在数组的结尾 `]` 改为 `].concat(window.SR7410_ROUTES?window.SR7410_ROUTES(a):[])`，不含任何插件代码。路由器端 refresh.sh 用 cat 拼出 `loader.js + 各插件 web/page.js（各自 try/catch 包裹）+ 核心补丁版 app.js`，作为 RAM 文件 bind mount 到原厂路径；插件页面通过 `window.SR7410_PLUGINS.push({name,title,order,create})` 登记，create 收到 webpack require，复用原厂表格、新建按钮、提交结果组件、混入、请求函数与语言包。单个插件脚本出错不会影响原厂页面和其他插件。插件变化时原地重写该 RAM 文件（bind mount 跟随 inode），无需重新挂载。未修改 index.html；服务器不发 Cache-Control，部分浏览器需清除缓存（见 README 第 12 节）。
- 后端登记：原厂 srp 白名单管理器首次加载时以 `pcall(require)` 尝试读取固件中不存在的 `page_mgr.srp_table_modifier`。网页层在 RAM 中复制 page_mgr 并加入此修改器，以 bind mount 覆盖原目录。修改器调用幂等的 register.lua：按 refresh.sh 生成的 /var/sr7410-web/endpoints（每行 `sr7410_<名称>_data /Plugin/sr7410-<名称>/web/data.lua`，格式严格校验）登记接口（needLogin=true），指向旧路径的同名项先移除再登记，已停止插件的项从表中移除（记录在 `package.loaded` 中，只删除本层登记过的项）。
- httpd 只有一个常驻进程并保留 Lua 状态，白名单只在首次请求时加载一次；开机时 httpd 先于共享启动入口启动，安装时也早已加载。因此同时以单文件 bind mount 包装原厂 heartbeat_lua.lua（已登录页面每 10 秒请求一次）：包装器先在 pcall 中调用 register.lua，再执行 RAM 中原厂心跳的副本，原有输出不变。插件页面首次读取数据前也先请求一次心跳，安装或启停插件后无需重启 httpd。不结束或重启 httpd：其父进程 pc 对异常退出的进程可能触发整机重启。
- 接口公共库 lib.lua：XML 输出与转义、MAC 规范化（拒绝全零、广播、组播）、UTF-8 名称校验、原子写文件、请求方 MAC（IPv4 查 /proc/net/arp 中已完成的表项，IPv6 查 `ip -6 neigh`）。`serve()` 在共享层或该插件停止后拒绝请求（登记项仍可能留在 httpd 内存中），并对每个 POST 显式调用原厂 `secure_common.csrf_check`：原厂模块的 CSRF 校验依赖 cmapi 写数据库函数的包装，插件不写原厂数据库。

插件生命周期脚本（router/common：install、start、stop、uninstall、autostart）对所有插件完全相同，从自身所在目录推导插件名；插件差异只在 plugin.conf（名称、升级保留的数据文件、是否依赖 SSH 运行库）、可选的 service.sh（后台服务）、purge-hook.sh 与 web/。install 可原地升级：先运行旧版 stop.sh，保留 KEEP 中的数据与自启标记后替换目录。start 先启动服务，再在 /var/sr7410-web/plugins 中放置标记并调用 refresh.sh；refresh 以目录锁串行化，开机时多个插件并行启动也安全；没有插件运行时卸下全部覆盖。卸载最后一个带页面的插件时共享网页层一起删除。

开机：共享启动入口（sr7410/boot.py）在 SSH 自启标记存在时，遍历 /Plugin/sr7410-*/autostart.enabled 启动对应工具（名称只允许小写字母与数字），新增工具无需修改启动代码。插件的 enable-autostart 只在入口仍是旧版时刷新一次覆盖包（核对归属与原厂组件），否则只写自己的标记。refresh.sh 每次首次挂载前用 cmp 确认原厂 app.js 与保存的副本一致，并确认固件未自带同名修改器，否则拒绝叠加。

## 网络唤醒插件

接口 `sr7410_wol_data`（router/wol/web/data.lua）。名称 1～64 个字符，设备列表保存在 /Plugin/sr7410-wol/hosts.db（名称十六进制编码，原子替换写入，最多 64 条）。唤醒只按记录 ID 查找已保存的 MAC，再次校验后与固定接口 br0 一起传给 etherwake。

发包：使用 Entware etherwake 1.09-5，锁定 IPK 与 ELF 的 SHA256；其仅依赖 libc 与 libgcc_s，与 SSH 运行库相同，因此只把 `/opt/lib` 等长替换为 `/var/zsl`（解释器与 RPATH 两处，长度不变）。以 `-b -i br0` 发送 EtherType 0x0842 的广播魔术包。Debian 版 etherwake 将以太网源地址设为目标 MAC，这与 OpenWrt luci-app-wol 所用程序相同；目标主机醒来后发出的首帧会让交换机重新学习。

## 上网控制插件

原厂“在线设备”黑名单是防蹭网功能：cspd 对 wlan0/2/4/6 执行 `cfg80211tool maccmd/addmac/kickmac`，在无线驱动层拒绝关联，有线口不经过此路径。原厂 FORWARD 中的 macfilter 链为空，相关语言串与 localnet_lan_access_lua 的 InternetAccess 字段也没有任何页面使用，不复用它们以免与 cspd 重建规则冲突。

有线 eth1～4 与全部无线接口都桥接在 br0 上，上网流量都从 br0 转发到 WAN。service.sh 在 iptables 与 ip6tables 中各建一条独立链 `sr7410_macacl`，以 `-i br0 ! -o br0` 插入 FORWARD 第一条：黑名单为“名单 MAC → REJECT”，白名单为“名单 MAC → RETURN，其余 REJECT”。只过滤转发，路由器自身的 INPUT（管理页面、SSH、DHCP、DNS）与桥内互访不受影响。更新时先建 `sr7410_macacl_new` 并插入跳转，再删旧链并改名，白名单模式不出现放行间隙。规则变化后向 /proc/zte/sys/ffe/cmd 写入 `del flows`，清空 NPU 硬件转发表，否则已加速的连接绕过 netfilter。固件在 WAN 或防火墙设置变化时会重建 FORWARD，守护进程每 15 秒检查跳转是否仍在首位，否则重新应用。

数据：/Plugin/sr7410-macacl/acl.conf（`mode=off|black|white`）与 rules.db（`id<TAB>black|white<TAB>MAC<TAB>hex(名称)`，每个名单最多 128 条）。service.sh 只接受格式正确的大写 MAC 行。接口在写入前计算结果：若会让请求方 MAC 断网（黑名单含本机，或白名单模式下白名单不含本机）则拒绝并返回 ErrCode=self；请求方不是局域网邻居（如经 Larktun 走回环）时无法判断，不做此保护。紧急恢复：`macacl_tool.py off`。一键清理通过 purge-hook.sh 删除两条链并停止守护。
