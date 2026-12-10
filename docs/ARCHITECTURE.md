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

共享启动钩子在 SSH 自启标记存在时启动 SSH，并在 Larktun 标记也存在时后台启动 Larktun。刷新入口前后均检查包归属与组件内容，只更新本仓库持有的快照与覆盖包，避免与原有 SSH 回退逻辑冲突。单独禁用 Larktun只移除自己的标记；禁用 SSH 自启会禁用整个共享入口。

larktund 以 --state 指向闪存上的身份文件，并显式以 --statedir 指向 /var/sr7410-larktun/state。未指定时该版本无法推导状态目录，会持续输出 network-lock 提示；该目录只存放网络锁、证书、DERP 地图缓存与 Taildrop 临时文件，本方案均不依赖其持久化，放在内存中可避免闪存写入。

Larktun 卸载删除自己的程序、RAM 文件及节点状态，保留 SSH，控制台节点由用户另行清理。完整卸载应先处理 Larktun，再处理共享入口的 SSH。

## 网页网络唤醒

原厂网页由只读根分区上的 Vue 编译包（app.js）、Lua 字节码框架（thinklua）与数据模块（webmodules）组成；“应用”页的子项写死在 app.js 的路由表中，后端 `_type=vueData` 请求按 `page_mgr/srp_table_conf.lua` 白名单把 `_tag` 映射到数据文件，并由白名单项决定是否要求登录。

前端：电脑端校验原厂 app.js 的 SHA256，将页面组件（router/wol/wol.js）前置到文件开头，并仅在“VPN”路由项之后插入一项“网络唤醒”。组件通过 webpack 运行时复用原厂表格、新建按钮、提交结果组件、混入、请求函数与语言包，因此样式与交互和原厂子页一致。未修改 index.html；替换后 ETag 会改变，但服务器不发 Cache-Control，部分浏览器不重新验证而沿用缓存中的原厂文件，需要清除缓存（见 README 第 12 节）。

后端：原厂 srp 白名单管理器在首次加载时以 `pcall(require)` 尝试读取 `page_mgr.srp_table_modifier`，该文件固件中不存在。工具在 RAM 中复制 page_mgr 目录并加入此修改器，以 bind mount 覆盖原目录，原厂文件本身不变。修改器调用幂等的 register.lua 登记 `sr7410_wol_data`（needLogin=true），数据文件为 /Plugin/sr7410-wol/wol_data.lua。

httpd 只有一个常驻进程并保留 Lua 状态，白名单只在首次请求时加载一次；开机时 httpd 先于共享启动入口约 6 秒启动，安装时也早已加载。为此同时以单文件 bind mount 包装原厂 heartbeat_lua.lua（已登录页面每 10 秒请求一次，数据模块每次请求都会重新 dofile）：包装器先在 pcall 中调用 register.lua，再执行 RAM 中原厂心跳的副本，原有输出与返回值不变。页面首次读取数据前也会先请求一次心跳，因此安装后无需重启 httpd 或整机即可生效，开机时序不影响结果。不结束或重启 httpd：其父进程 pc 对异常退出的进程可能触发整机重启。

接口安全：原厂模块的 CSRF 校验依赖 cmapi 写数据库函数的包装，本模块不写原厂数据库，因此每个 POST 都显式调用原厂 `secure_common.csrf_check` 校验会话 Token（原厂在每次 POST 后轮换 Token）。MAC 只接受一致分隔的六组十六进制并规范化，拒绝全零、广播与组播地址；名称要求 1～64 个字符的合法 UTF-8 且不含控制字符，输出统一 XML 转义。设备列表保存在 /Plugin/sr7410-wol/hosts.db（名称以十六进制编码，原子替换写入，最多 64 条）。唤醒只按记录 ID 查找已保存的 MAC，再次校验后与固定接口 br0 一起传给 etherwake。stop 删除 /var/sr7410-wol/active 后接口立即拒绝请求，即使登记项仍留在 httpd 内存中。

发包：使用 Entware etherwake 1.09-5，锁定 IPK 与 ELF 的 SHA256；其仅依赖 libc 与 libgcc_s，与 SSH 运行库相同，因此只把 `/opt/lib` 等长替换为 `/var/zsl`（解释器与 RPATH 两处，长度不变）。以 `-b -i br0` 发送 EtherType 0x0842 的广播魔术包。Debian 版 etherwake 将以太网源地址设为目标 MAC，这与 OpenWrt luci-app-wol 所用程序相同；目标主机醒来后发出的首帧会让交换机重新学习。

开机：共享启动入口新增受 /Plugin/sr7410-wol/autostart.enabled 控制的启动块，刷新方式与 Larktun 相同（核对覆盖包归属与原厂组件后替换）。start.sh 每次挂载前用 cmp 确认原厂 app.js 与安装时保存的副本一致，并确认固件未自带同名修改器，否则拒绝叠加。
