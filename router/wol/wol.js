/*
 * SR7410 "网络唤醒" (Wake-on-LAN) sub-page for 应用 → after VPN.
 *
 * Loaded by prepending this file to the stock app.js. The patched route entry
 * calls window.SR7410_WOL(__webpack_require__) after chunk 0 is loaded, so the
 * page reuses the stock CustomTable / add button / submit result components,
 * mixins, request helper and language pack instead of copying them.
 *
 * Backend contract (_tag=sr7410_wol_data, router/wol/wol_data.lua):
 *   GET                         -> OBJ_WOL_ID instances: _InstID, Alias, MACAddress
 *   POST IF_ACTION=Apply        -> add (_InstID=-1) or edit; Alias, MACAddress
 *   POST IF_ACTION=Delete       -> _InstID
 *   POST IF_ACTION=Wake         -> _InstID (server looks up the stored MAC)
 */
(function () {
    "use strict";

    var TAG = "sr7410_wol_data";
    var MAC_RE = /^([0-9A-Fa-f]{2})([:-])([0-9A-Fa-f]{2})\2([0-9A-Fa-f]{2})\2([0-9A-Fa-f]{2})\2([0-9A-Fa-f]{2})\2([0-9A-Fa-f]{2})$/;

    function normalizeMac(value) {
        var m = MAC_RE.exec((value || "").trim());
        if (!m) return "";
        var bytes = [m[1], m[3], m[4], m[5], m[6], m[7]].map(function (b) { return b.toUpperCase(); });
        // Reject all-zero, broadcast and multicast addresses; none can be a NIC.
        var joined = bytes.join("");
        if (joined === "000000000000" || joined === "FFFFFFFFFFFF") return "";
        if (parseInt(bytes[0], 16) & 1) return "";
        return bytes.join(":");
    }

    window.SR7410_WOL = function (req) {
        if (!document.getElementById("sr7410-wol-style")) {
            // The stock theme sizes .el-button for forms; keep the in-table button compact.
            // Styles are scoped to .sr7410-wol so stock pages are untouched.
            var style = document.createElement("style");
            style.id = "sr7410-wol-style";
            style.textContent = [
                ".el-button.wol-wake-btn{min-width:72px;width:auto;height:28px;line-height:1;padding:0 18px;font-size:13px}",
                // Mobile card rows are 24px high; a taller button overlaps the divider below.
                ".sr7410-wol .el-card .el-button.wol-wake-btn{height:22px;padding:0 14px;font-size:12px}",
                // Stock add button aligns its icon to the text baseline, leaving "+" too high.
                ".sr7410-wol .add-btn .el-button>span{display:inline-flex;align-items:center;justify-content:center}",
                ".sr7410-wol .add-btn img.additem{margin:0 4px 0 0;vertical-align:middle}"
            ].join("");
            document.head.appendChild(style);
        }

        var CustomTable = req("Uqc4").a;
        var itemaddBtn = req("jk+h").a;
        var submitRes = req("ZMD3").a;
        var commonMixin = req("njmX").a;
        var submitMixin = req("d/Hg").a;
        var img = req("fS5J").a;
        var api = req("39a/").a;
        var util = req("y9Wk").a;
        var lang = req("qCpq").a;
        var L = lang.default;
        var V = lang.validator;

        var T = {
            name: "设备名称",
            mac: "MAC 地址",
            wake: "唤醒",
            addTitle: "添加网络唤醒设备",
            editTitle: "编辑网络唤醒设备",
            macPlaceholder: "例如 AA-BB-CC-DD-EE-FF",
            wakeSent: "已向 {0} 发送唤醒数据包",
            wakeFail: "唤醒数据包发送失败",
            tip1: "目标设备需在 BIOS/UEFI 与网卡驱动中开启 Wake-on-LAN（网络唤醒）。",
            tip2: "建议目标设备通过网线连接路由器 LAN 口；大多数设备在无线连接或完全断电时无法被唤醒。"
        };

        function emptyItem() {
            return { _InstID: "-1", Alias: "", MACAddress: "", isShowMacRadio: false, macAddrRadio: 0 };
        }

        return {
            name: "WakeOnLan",
            mixins: [commonMixin, submitMixin],
            components: { CustomTable: CustomTable, itemaddBtn: itemaddBtn, submitRes: submitRes },
            data: function () {
                return {
                    defaultLangcn: L,
                    wolList: [],
                    structureData: [
                        { name: T.name, prop: "Alias" },
                        { name: T.mac, prop: "MACAddress" },
                        // Rendered through CustomTable's suffixIcon scoped slot as a real button.
                        { name: T.wake, prop: "_wake", suffixIcon: "wol-wake" },
                        {
                            name: L.public_256,
                            type: "A",
                            actions: [
                                { type: "edit", name: L.ipfilter_020, event: this.editItem },
                                { type: "delete", name: L.ipfilter_021, event: this.removeItem }
                            ]
                        }
                    ],
                    wakingId: "",
                    dialogVisible: false,
                    dataFormType: "add",
                    itemArr: emptyItem(),
                    itemRules: {},
                    macAddrArr: [],
                    devicelisturl: img.devicelist_002,
                    nameTooltip: util.formatString(lang.tooltip_length, [1, 64])
                };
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
                                var mac = normalizeMac(value);
                                if (!mac) return cb(new Error(V.validator_028.trim()));
                                var used = self.wolList.some(function (row) {
                                    return row.MACAddress === mac && row._InstID !== self.itemArr._InstID;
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
                    // The wrapped stock heartbeat registers the endpoint in httpd's
                    // long-lived Lua state; call it first so the very first load works.
                    api.adaptRequestFunc("getPageLua", "GET", { _: new Date().getTime() }, "heartbeat_lua")
                        .catch(function () {})
                        .then(function () { return self.request("GET", { _: new Date().getTime() }); })
                        .then(function (xml) {
                            var json = self.$x2js.xml2js(xml);
                            var root = json && json.ajax_response_xml_root;
                            // jsonToArray throws when the object has no instances (empty list).
                            self.wolList = root && root.OBJ_WOL_ID && root.OBJ_WOL_ID.Instance
                                ? util.jsonToArray(json, "OBJ_WOL_ID")
                                : [];
                        }).catch(function (e) { util.ioDebug(e, "wol getItemInfo catch"); });
                },
                openDialog: function (type, values) {
                    this.dataFormType = type;
                    this.itemArr = Object.assign(emptyItem(), values || {});
                    this.devicelisturl = img.devicelist_002;
                    this.isShowSubmitState = false;
                    this.dialogVisible = true;
                    var self = this;
                    this.$nextTick(function () { self.$refs.wolForm && self.$refs.wolForm.clearValidate(); });
                },
                addItem: function () {
                    this.openDialog("add");
                },
                editItem: function (scope) {
                    var row = scope.row;
                    this.openDialog("edit", { _InstID: row._InstID, Alias: row.Alias, MACAddress: row.MACAddress });
                },
                closeDialog: function () {
                    this.dialogVisible = false;
                },
                submitForm: function () {
                    var self = this;
                    this.$refs.wolForm.validate(function (ok) {
                        if (!ok) return false;
                        var params = {
                            IF_ACTION: "Apply",
                            _InstID: self.itemArr._InstID,
                            Alias: self.itemArr.Alias,
                            MACAddress: normalizeMac(self.itemArr.MACAddress)
                        };
                        self.request("POST", params).then(function (xml) {
                            self.submitState(xml);
                            if (self.parseRoot(xml).IF_ERRORSTR === "SUCC") {
                                self.dialogVisible = false;
                                self.getItemInfo();
                            }
                        }).catch(function (e) { util.ioDebug(e, "wol submit catch"); });
                    });
                },
                removeItem: function (scope) {
                    var self = this;
                    this.request("POST", { IF_ACTION: "Delete", _InstID: scope.row._InstID }).then(function () {
                        self.getItemInfo();
                    }).catch(function (e) { util.ioDebug(e, "wol remove catch"); });
                },
                wakeItem: function (row) {
                    var self = this;
                    if (this.wakingId) return;
                    this.wakingId = row._InstID;
                    this.request("POST", { IF_ACTION: "Wake", _InstID: row._InstID }).then(function (xml) {
                        if (self.parseRoot(xml).IF_ERRORSTR === "SUCC") {
                            self.$message.success(util.formatString(T.wakeSent, [row.Alias || row.MACAddress]));
                        } else {
                            self.$message.error(T.wakeFail);
                        }
                    }).catch(function (e) {
                        util.ioDebug(e, "wol wake catch");
                        self.$message.error(T.wakeFail);
                    }).then(function () {
                        self.wakingId = "";
                    });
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
                    api.adaptRequestFunc("getPageLua", "GET", { _: new Date().getTime() }, "localnet_lan_access_lua").then(function (xml) {
                        var used = self.wolList.map(function (row) { return row.MACAddress; });
                        var json = self.$x2js.xml2js(xml);
                        var root = json && json.ajax_response_xml_root;
                        var list = root && root.OBJ_LAN_ACCESS_ID && root.OBJ_LAN_ACCESS_ID.Instance
                            ? util.jsonToArray(json, "OBJ_LAN_ACCESS_ID")
                            : [];
                        self.macAddrArr = [];
                        list.forEach(function (dev) {
                            var mac = normalizeMac(dev._LuQUID_MACAddress);
                            if (!mac || used.indexOf(mac) > -1) return;
                            self.macAddrArr.push({
                                id: self.macAddrArr.length + 1,
                                host_name: util.checkDevicesNameIsOrNotEmpty(dev._LuQUID_HostName, dev._LuQUID_MACAddress),
                                mac_addr: mac
                            });
                        });
                        self.itemArr.isShowMacRadio = true;
                    }).catch(function (e) {
                        util.ioDebug(e, "wol lan devices catch");
                        self.devicelisturl = img.devicelist_002;
                    });
                },
                pickDevice: function () {
                    var dev = this.macAddrArr[this.itemArr.macAddrRadio - 1];
                    if (!dev) return;
                    if (!this.itemArr.Alias) this.itemArr.Alias = dev.host_name;
                    this.itemArr.MACAddress = dev.mac_addr;
                    this.$refs.wolForm.validateField("MACAddress");
                }
            },
            render: function () {
                var t = this;
                // $createElement normalizes plain-string children; the compiled-template `_c` does not.
                var h = t.$createElement;
                var item = t.itemArr;

                function bind(key) {
                    return {
                        value: item[key],
                        callback: function (v) { t.$set(item, key, v); },
                        expression: "itemArr." + key
                    };
                }

                var deviceRadios = t.macAddrArr.length > 0
                    ? h("el-radio-group", { on: { change: t.pickDevice }, model: bind("macAddrRadio") },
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
                    ref: "wolForm",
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
                                model: bind("Alias")
                            })
                        ])
                    ]),
                    h("el-form-item", { staticClass: "el-form-alert", attrs: { label: T.mac, prop: "MACAddress" } }, [
                        h("el-input", { attrs: { placeholder: T.macPlaceholder, maxlength: 17 }, model: bind("MACAddress") })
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
                    }, [deviceRadios]),
                    h("el-form-item", [
                        h("el-alert", { attrs: { type: "warning", "show-icon": "", closable: false } }, [
                            h("div", [T.tip1]),
                            h("div", [T.tip2])
                        ])
                    ])
                ]);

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
                        h("span", { staticClass: "add-title" }, [t.dataFormType === "add" ? T.addTitle : T.editTitle])
                    ]),
                    h("div", { staticClass: "divder-div" }, [h("el-divider")]),
                    form,
                    h("submitRes", {
                        directives: [{ name: "show", rawName: "v-show", value: t.isShowSubmitState, expression: "isShowSubmitState" }],
                        attrs: { isPostSucc: t.isPostSucc, postResult: t.postResult }
                    }),
                    h("div", { staticClass: "dialog-footer", attrs: { slot: "footer" }, slot: "footer" }, [
                        h("el-button", { staticClass: "plain mdialogbtn", attrs: { plain: true }, on: { click: t.closeDialog } }, [L.public_065]),
                        h("el-button", { staticClass: "mdialogbtn", attrs: { type: "primary", plain: false }, on: { click: t.submitForm } }, [L.public_147])
                    ])
                ]);

                return h("div", { staticClass: "subPage sr7410-wol" }, [
                    h("div", [
                        h("CustomTable", {
                            attrs: { data: t.wolList, ctitle: "Alias", structure: t.structureData },
                            scopedSlots: {
                                suffixIcon: function (p) {
                                    return h("el-button", {
                                        staticClass: "wol-wake-btn",
                                        attrs: { type: "primary", size: "mini", round: true, loading: t.wakingId === p.row._InstID },
                                        on: { click: function (ev) { ev.stopPropagation(); t.wakeItem(p.row); } }
                                    }, [T.wake]);
                                }
                            }
                        }),
                        h("itemaddBtn", { attrs: { addclickevent: t.addItem } }),
                        dialog
                    ])
                ]);
            }
        };
    };

    window.SR7410_WOL.normalizeMac = normalizeMac;
})();
