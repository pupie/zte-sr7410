/*
 * SR7410 "上网控制" plugin page: 应用 → after 网络唤醒.
 * Internet access by MAC for wired and wireless devices, in blacklist or
 * whitelist mode. Only access to the internet is controlled; LAN traffic and
 * the router's pages are never blocked.
 *
 * Backend contract (_tag=sr7410_macacl_data, router/macacl/web/data.lua):
 *   GET                     -> Mode, Applied, SelfMAC; OBJ_MACACL_ID: _InstID, List, Alias, MACAddress
 *   POST IF_ACTION=SetMode  -> Mode
 *   POST IF_ACTION=Apply    -> _InstID (-1 = add), List, Alias, MACAddress
 *   POST IF_ACTION=Delete   -> _InstID
 *   failures carry ErrCode: self | dup | full | invalid | apply
 */
(function () {
    "use strict";

    var TAG = "sr7410_macacl_data";
    var S = window.SR7410;

    var T = {
        mode: "控制模式",
        modes: { off: "关闭", black: "黑名单模式", white: "白名单模式" },
        save: "保存模式",
        hint: {
            off: "未启用：所有设备都可以访问互联网。",
            black: "黑名单模式：黑名单中的设备无法访问互联网，其他设备不受影响。",
            white: "白名单模式：只有白名单中的设备可以访问互联网，其余设备（包括以后新接入的设备）都无法上网。"
        },
        lists: { black: "黑名单", white: "白名单" },
        active: "（当前生效）",
        name: "设备名称",
        mac: "MAC 地址",
        self: "本机",
        selfLine: "当前这台设备的 MAC：{0}（受保护，不会被本页规则断网）",
        addTitle: "添加到{0}",
        editTitle: "编辑{0}设备",
        macPlaceholder: "例如 AA-BB-CC-DD-EE-FF",
        saved: "已保存并生效",
        stopped: "规则未运行：请在路由器上启动上网控制",
        tip1: "只限制访问互联网（IPv4 与 IPv6），局域网互访、路由器管理页面、DHCP 与 DNS 不受影响。",
        tip2: "手机等设备开启“私有/随机 MAC 地址”时，请在设备上对本网络固定该地址，否则规则会失效。",
        err: {
            self: "此操作会让当前这台设备无法上网，已拒绝。白名单模式请先把本机加入白名单。",
            dup: "该 MAC 地址已在此名单中",
            full: "名单已满（每个名单最多 128 台设备）",
            invalid: "参数无效",
            apply: "防火墙规则更新失败"
        }
    };

    function create(req) {
        S.style("sr7410-macacl-style", [
            ".sr7410-macacl .acl-section{margin:24px 0 8px;font-size:16px;font-weight:600}",
            ".sr7410-macacl .acl-active{color:#1b8fff;font-weight:400;font-size:14px}",
            ".sr7410-macacl .acl-mode .el-radio{margin:6px 24px 6px 0}",
            ".sr7410-macacl .acl-self{color:#909399;font-size:13px;margin-top:6px}",
            ".sr7410-macacl .add-btn .el-button>span{display:inline-flex;align-items:center;justify-content:center}",
            ".sr7410-macacl .add-btn img.additem{margin:0 4px 0 0;vertical-align:middle}"
        ]);

        var CustomTable = req("Uqc4").a;
        var itemaddBtn = req("jk+h").a;
        var commonMixin = req("njmX").a;
        var submitMixin = req("d/Hg").a;
        var img = req("fS5J").a;
        var api = req("39a/").a;
        var util = req("y9Wk").a;
        var lang = req("qCpq").a;
        var L = lang.default;
        var V = lang.validator;

        function emptyItem(list) {
            return { _InstID: "-1", List: list, Alias: "", MACAddress: "", isShowMacRadio: false, macAddrRadio: 0 };
        }

        return {
            name: "MacAccessControl",
            mixins: [commonMixin, submitMixin],
            components: { CustomTable: CustomTable, itemaddBtn: itemaddBtn },
            data: function () {
                var actions = {
                    name: L.public_256,
                    type: "A",
                    actions: [
                        { type: "edit", name: L.ipfilter_020, event: this.editItem },
                        { type: "delete", name: L.ipfilter_021, event: this.removeItem }
                    ]
                };
                return {
                    rules: [],
                    mode: "off",
                    modeDraft: "off",
                    applied: "",
                    selfMac: "",
                    busy: false,
                    structureData: [
                        { name: T.name, prop: "Alias" },
                        { name: T.mac, prop: "MACAddress" },
                        actions
                    ],
                    dialogVisible: false,
                    dataFormType: "add",
                    itemArr: emptyItem("black"),
                    itemRules: {},
                    macAddrArr: [],
                    devicelisturl: img.devicelist_002,
                    nameTooltip: util.formatString(lang.tooltip_length, [1, 64])
                };
            },
            computed: {
                blackList: function () { return this.rules.filter(function (r) { return r.List === "black"; }); },
                whiteList: function () { return this.rules.filter(function (r) { return r.List === "white"; }); }
            },
            methods: {
                getData: function () {
                    this.setRules();
                    this.getItemInfo();
                },
                setRules: function () {
                    var self = this;
                    this.itemRules = {
                        Alias: [
                            { required: true },
                            { validator: this.$validator.checkGuestWifiSSID, params: [1, 64], trigger: ["blur", "change"] }
                        ],
                        MACAddress: [{
                            trigger: ["blur", "change"],
                            validator: function (rule, value, cb) {
                                if (!value) return cb(new Error(V.validator_001));
                                var mac = S.normalizeMac(value);
                                if (!mac) return cb(new Error(V.validator_028.trim()));
                                var used = self.rules.some(function (row) {
                                    return row.List === self.itemArr.List && row.MACAddress === mac &&
                                        row._InstID !== self.itemArr._InstID;
                                });
                                return used ? cb(new Error(V.validator_039.trim())) : cb();
                            }
                        }]
                    };
                },
                request: function (method, params) {
                    return api.adaptRequestFunc("getPageLua", method, params, TAG);
                },
                parseRoot: function (xml) {
                    return Object.assign({}, this.$x2js.xml2js(xml).ajax_response_xml_root);
                },
                getItemInfo: function () {
                    var self = this;
                    S.ready(api)
                        .then(function () { return self.request("GET", { _: new Date().getTime() }); })
                        .then(function (xml) {
                            var json = self.$x2js.xml2js(xml);
                            var root = (json && json.ajax_response_xml_root) || {};
                            self.rules = S.listOf(util, json, "OBJ_MACACL_ID");
                            self.mode = root.Mode || "off";
                            self.modeDraft = self.mode;
                            self.applied = root.Applied || "";
                            self.selfMac = root.SelfMAC || "";
                        }).catch(function (e) { util.ioDebug(e, "macacl getItemInfo catch"); });
                },
                // Shows the outcome; resolves true on success.
                post: function (params) {
                    var self = this;
                    this.busy = true;
                    return this.request("POST", params).then(function (xml) {
                        var root = self.parseRoot(xml);
                        if (root.IF_ERRORSTR === "SUCC") {
                            self.$message.success(T.saved);
                            return true;
                        }
                        self.$message.error(T.err[root.ErrCode] || T.err.apply);
                        return false;
                    }).catch(function (e) {
                        util.ioDebug(e, "macacl post catch");
                        self.$message.error(T.err.apply);
                        return false;
                    }).then(function (ok) {
                        self.busy = false;
                        self.getItemInfo();
                        return ok;
                    });
                },
                saveMode: function () {
                    if (this.busy || this.modeDraft === this.mode) return;
                    this.post({ IF_ACTION: "SetMode", Mode: this.modeDraft });
                },
                openDialog: function (type, values) {
                    this.dataFormType = type;
                    this.itemArr = Object.assign(emptyItem(values.List), values);
                    this.devicelisturl = img.devicelist_002;
                    this.dialogVisible = true;
                    var self = this;
                    this.$nextTick(function () { self.$refs.aclForm && self.$refs.aclForm.clearValidate(); });
                },
                addTo: function (list) {
                    this.openDialog("add", { List: list });
                },
                editItem: function (scope) {
                    var row = scope.row;
                    this.openDialog("edit", { _InstID: row._InstID, List: row.List, Alias: row.Alias, MACAddress: row.MACAddress });
                },
                closeDialog: function () {
                    this.dialogVisible = false;
                },
                submitForm: function () {
                    var self = this;
                    this.$refs.aclForm.validate(function (ok) {
                        if (!ok || self.busy) return false;
                        self.post({
                            IF_ACTION: "Apply",
                            _InstID: self.itemArr._InstID,
                            List: self.itemArr.List,
                            Alias: self.itemArr.Alias,
                            MACAddress: S.normalizeMac(self.itemArr.MACAddress)
                        }).then(function (saved) {
                            if (saved) self.dialogVisible = false;
                        });
                    });
                },
                removeItem: function (scope) {
                    if (this.busy) return;
                    this.post({ IF_ACTION: "Delete", _InstID: scope.row._InstID });
                },
                toggleLanDevices: function () {
                    var self = this;
                    if (this.itemArr.isShowMacRadio) {
                        this.itemArr.isShowMacRadio = false;
                        this.itemArr.macAddrRadio = 0;
                        this.devicelisturl = img.devicelist_002;
                        return;
                    }
                    this.devicelisturl = img.devicelist_001;
                    S.lanDevices(api, util, this.$x2js).then(function (list) {
                        var used = self.rules.filter(function (row) { return row.List === self.itemArr.List; })
                            .map(function (row) { return row.MACAddress; });
                        self.macAddrArr = [];
                        list.forEach(function (dev) {
                            if (used.indexOf(dev.mac) > -1) return;
                            self.macAddrArr.push({
                                id: self.macAddrArr.length + 1,
                                host_name: dev.mac === self.selfMac ? dev.name + "（" + T.self + "）" : dev.name,
                                name: dev.name,
                                mac_addr: dev.mac
                            });
                        });
                        self.itemArr.isShowMacRadio = true;
                    }).catch(function (e) {
                        util.ioDebug(e, "macacl lan devices catch");
                        self.devicelisturl = img.devicelist_002;
                    });
                },
                pickDevice: function () {
                    var dev = this.macAddrArr[this.itemArr.macAddrRadio - 1];
                    if (!dev) return;
                    if (!this.itemArr.Alias) this.itemArr.Alias = dev.name;
                    this.itemArr.MACAddress = dev.mac_addr;
                    this.$refs.aclForm.validateField("MACAddress");
                }
            },
            render: function () {
                var t = this;
                var h = t.$createElement;
                var item = t.itemArr;

                function bind(target, key, expression) {
                    return {
                        value: target[key],
                        callback: function (v) { t.$set(target, key, v); },
                        expression: expression
                    };
                }

                function section(list, rows) {
                    var title = [T.lists[list]];
                    if (t.mode === list) title.push(h("span", { staticClass: "acl-active" }, [T.active]));
                    return [
                        h("div", { staticClass: "acl-section" }, title),
                        h("CustomTable", { attrs: { data: rows, ctitle: "Alias", structure: t.structureData } }),
                        h("itemaddBtn", { attrs: { addclickevent: function () { t.addTo(list); } } })
                    ];
                }

                var modeForm = h("el-form", {
                    staticClass: "acl-mode",
                    attrs: { "label-width": "18%", "label-position": t.formLabelPosition }
                }, [
                    h("el-form-item", { attrs: { label: T.mode } }, [
                        h("el-radio-group", { model: bind(t, "modeDraft", "modeDraft") },
                            ["off", "black", "white"].map(function (m) {
                                return h("el-radio", { key: m, attrs: { label: m } }, [T.modes[m]]);
                            })),
                        h("div", { staticClass: "acl-self" }, [T.hint[t.modeDraft]]),
                        t.selfMac ? h("div", { staticClass: "acl-self" }, [util.formatString(T.selfLine, [t.selfMac])]) : null,
                        t.mode !== "off" && t.applied === "stopped"
                            ? h("div", { staticClass: "acl-self" }, [T.stopped]) : null
                    ]),
                    h("el-form-item", [
                        h("el-button", {
                            attrs: { type: "primary", disabled: t.modeDraft === t.mode, loading: t.busy },
                            on: { click: t.saveMode }
                        }, [T.save])
                    ]),
                    h("el-form-item", [
                        h("el-alert", { attrs: { type: "warning", "show-icon": "", closable: false } }, [
                            h("div", [T.tip1]),
                            h("div", [T.tip2])
                        ])
                    ])
                ]);

                var deviceRadios = t.macAddrArr.length > 0
                    ? h("el-radio-group", { on: { change: t.pickDevice }, model: bind(item, "macAddrRadio", "itemArr.macAddrRadio") },
                        t.macAddrArr.map(function (dev) {
                            return h("div", { key: dev.id, staticClass: "mac-radios" }, [
                                h("el-radio", { attrs: { label: dev.id } }, [
                                    L.qos_021 + dev.host_name + L.qos_022 + dev.mac_addr + L.qos_023
                                ]),
                                h("el-divider")
                            ]);
                        }))
                    : h("div", [L.public_250]);

                var form = h("el-form", {
                    ref: "aclForm",
                    attrs: {
                        model: item,
                        rules: t.itemRules,
                        "label-width": "18%",
                        "label-position": t.formLabelPosition,
                        "hide-required-asterisk": t.hideRequiredAsterisk
                    }
                }, [
                    h("el-form-item", { staticClass: "el-form-alert", attrs: { label: T.name, prop: "Alias" } }, [
                        h("el-tooltip", { attrs: { "popper-class": "monitor-tooltip", content: t.nameTooltip, placement: "top-end" } }, [
                            h("el-input", {
                                on: { input: function (v) { item.Alias = t.$common.inputLengthLimit(v, 64); } },
                                model: bind(item, "Alias", "itemArr.Alias")
                            })
                        ])
                    ]),
                    h("el-form-item", { staticClass: "el-form-alert", attrs: { label: T.mac, prop: "MACAddress" } }, [
                        h("el-input", { attrs: { placeholder: T.macPlaceholder, maxlength: 17 }, model: bind(item, "MACAddress", "itemArr.MACAddress") })
                    ]),
                    h("el-form-item", { staticClass: "el-form-alert" }, [
                        h("el-link", {
                            staticClass: "el-link_main",
                            attrs: { type: "primary", underline: false },
                            on: { click: t.toggleLanDevices }
                        }, [L.qos_020 + " ", h("img", { staticClass: "device-list-direction", attrs: { src: t.devicelisturl } })])
                    ]),
                    h("el-form-item", {
                        directives: [{ name: "show", rawName: "v-show", value: item.isShowMacRadio, expression: "itemArr.isShowMacRadio" }],
                        staticClass: "el-form-alert pageScroll"
                    }, [deviceRadios])
                ]);

                var listName = T.lists[item.List] || "";
                var dialog = h("el-dialog", {
                    attrs: {
                        visible: t.dialogVisible,
                        "close-on-click-modal": false,
                        "before-close": t.closeDialog,
                        "custom-class": "dialogClass"
                    },
                    on: { "update:visible": function (v) { t.dialogVisible = v; } }
                }, [
                    h("div", { staticClass: "header-title", attrs: { slot: "title" }, slot: "title" }, [
                        h("span", { staticClass: "add-title" }, [
                            util.formatString(t.dataFormType === "add" ? T.addTitle : T.editTitle, [listName])
                        ])
                    ]),
                    h("div", { staticClass: "divder-div" }, [h("el-divider")]),
                    form,
                    h("div", { staticClass: "dialog-footer", attrs: { slot: "footer" }, slot: "footer" }, [
                        h("el-button", { staticClass: "plain mdialogbtn", attrs: { plain: true }, on: { click: t.closeDialog } }, [L.public_065]),
                        h("el-button", { staticClass: "mdialogbtn", attrs: { type: "primary", plain: false, loading: t.busy }, on: { click: t.submitForm } }, [L.public_147])
                    ])
                ]);

                return h("div", { staticClass: "subPage sr7410-macacl" }, [
                    h("div", [modeForm].concat(section("black", t.blackList), section("white", t.whiteList), [dialog]))
                ]);
            }
        };
    }

    window.SR7410_PLUGINS.push({ name: "macacl", title: "上网控制", order: 20, create: create });
})();
