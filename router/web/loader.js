/*
 * SR7410 shared web loader. Placed in front of every plugin page and the
 * core-patched stock app.js by /Plugin/sr7410-web/refresh.sh.
 *
 * The core patch appends window.SR7410_ROUTES(__webpack_require__) to the
 * 应用 sub-menu right after VPN. Plugins register themselves with
 *   window.SR7410_PLUGINS.push({name, title, order, create: function (req) { return vueComponent; }})
 * and never edit app.js or each other, so they can be added or removed alone.
 */
(function () {
    "use strict";

    var plugins = [];
    var MAC_RE = /^([0-9A-Fa-f]{2})([:-])([0-9A-Fa-f]{2})\2([0-9A-Fa-f]{2})\2([0-9A-Fa-f]{2})\2([0-9A-Fa-f]{2})\2([0-9A-Fa-f]{2})$/;

    window.SR7410_PLUGINS = plugins;

    window.SR7410_ROUTES = function (req) {
        return plugins.slice().sort(function (a, b) {
            return (a.order || 0) - (b.order || 0);
        }).map(function (plugin) {
            return {
                title: plugin.title,
                component: function () {
                    return req.e(0).then(function () { return plugin.create(req); });
                },
                name: plugin.name,
                showSubPage: !0
            };
        });
    };

    window.SR7410 = {
        // Upper-case ':' form; rejects all-zero, broadcast and multicast addresses.
        normalizeMac: function (value) {
            var m = MAC_RE.exec((value || "").trim());
            if (!m) return "";
            var bytes = [m[1], m[3], m[4], m[5], m[6], m[7]].map(function (b) { return b.toUpperCase(); });
            var joined = bytes.join("");
            if (joined === "000000000000" || joined === "FFFFFFFFFFFF") return "";
            if (parseInt(bytes[0], 16) & 1) return "";
            return bytes.join(":");
        },
        style: function (id, rules) {
            if (document.getElementById(id)) return;
            var style = document.createElement("style");
            style.id = id;
            style.textContent = rules.join("");
            document.head.appendChild(style);
        },
        // The stock jsonToArray throws on an object without instances.
        listOf: function (util, json, objName) {
            var root = json && json.ajax_response_xml_root;
            return root && root[objName] && root[objName].Instance ? util.jsonToArray(json, objName) : [];
        },
        // The wrapped stock heartbeat registers plugin endpoints in httpd's
        // long-lived Lua state, so call it before a plugin's first request.
        ready: function (api) {
            return api.adaptRequestFunc("getPageLua", "GET", { _: new Date().getTime() }, "heartbeat_lua")
                .catch(function () {});
        },
        // Wired and wireless devices known to the router, for "pick a device" lists.
        lanDevices: function (api, util, x2js) {
            var self = this;
            return api.adaptRequestFunc("getPageLua", "GET", { _: new Date().getTime() }, "localnet_lan_access_lua")
                .then(function (xml) {
                    return self.listOf(util, x2js.xml2js(xml), "OBJ_LAN_ACCESS_ID").map(function (dev) {
                        return {
                            mac: self.normalizeMac(dev._LuQUID_MACAddress),
                            name: util.checkDevicesNameIsOrNotEmpty(dev._LuQUID_HostName, dev._LuQUID_MACAddress)
                        };
                    }).filter(function (dev) { return dev.mac; });
                });
        }
    };
})();
