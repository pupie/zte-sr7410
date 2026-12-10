-- SR7410 Wake-on-LAN data endpoint (_type=vueData&_tag=sr7410_wol_data).
-- Login is enforced by the stock srp table entry (needLogin=true). Stock
-- modules get CSRF protection from cmapi write wrappers; this module does not
-- use cmapi, so every POST checks the session token explicitly.
local cgilua = require("cgilua.cgilua")
local secure = require("secure_lib.secure_common")

local BASE = "/Plugin/sr7410-wol"
local DB = BASE .. "/hosts.db"
local ETHERWAKE = BASE .. "/sbin/etherwake"
local IFACE = "br0"
local MAX_HOSTS = 64
local MAX_ALIAS_CHARS = 64

local function xml_escape(value)
    return (tostring(value):gsub("[&<>\"']", {
        ["&"] = "&amp;", ["<"] = "&lt;", [">"] = "&gt;", ['"'] = "&quot;", ["'"] = "&apos;",
    }))
end

local function respond(ok, hosts)
    local status = ok and "SUCC" or "FAIL"
    local out = {
        "<ajax_response_xml_root>",
        "<IF_ERRORSTR>", status, "</IF_ERRORSTR>",
        "<IF_ERRORPARAM>", status, "</IF_ERRORPARAM>",
        "<IF_ERRORTYPE>", status, "</IF_ERRORTYPE>",
        "<IF_ERRORID>", ok and "0" or "-1", "</IF_ERRORID>",
    }
    -- The stock jsonToArray cannot parse an object without instances, so an
    -- empty list omits OBJ_WOL_ID entirely (the page treats that as empty).
    if hosts and #hosts > 0 then
        out[#out + 1] = "<OBJ_WOL_ID>"
        for _, host in ipairs(hosts) do
            out[#out + 1] = "<Instance>"
            for _, pair in ipairs({ { "_InstID", host.id }, { "Alias", host.alias }, { "MACAddress", host.mac } }) do
                out[#out + 1] = "<ParaName>" .. pair[1] .. "</ParaName><ParaValue>" ..
                    xml_escape(pair[2]) .. "</ParaValue>"
            end
            out[#out + 1] = "</Instance>"
        end
        out[#out + 1] = "</OBJ_WOL_ID>"
    end
    out[#out + 1] = "</ajax_response_xml_root>"
    cgilua.put(table.concat(out))
end

-- Accepts six hex pairs separated consistently by ':' or '-', returns the
-- upper-case ':' form. Rejects all-zero, broadcast and multicast addresses.
local function normalize_mac(value)
    if type(value) ~= "string" then return nil end
    local a, sep, b, c, d, e, f = value:match(
        "^(%x%x)([:-])(%x%x)%2(%x%x)%2(%x%x)%2(%x%x)%2(%x%x)$")
    if not a then return nil end
    local joined = (a .. b .. c .. d .. e .. f):upper()
    if joined == string.rep("0", 12) or joined == string.rep("F", 12) then return nil end
    if tonumber(a, 16) % 2 == 1 then return nil end
    return table.concat({ a, b, c, d, e, f }, ":"):upper()
end

-- Well-formed UTF-8 without control characters, 1..MAX_ALIAS_CHARS characters.
local function valid_alias(value)
    if type(value) ~= "string" or value == "" or #value > MAX_ALIAS_CHARS * 4 then return false end
    local i, chars = 1, 0
    while i <= #value do
        local byte = value:byte(i)
        local extra
        if byte < 0x20 or byte == 0x7f then return false
        elseif byte < 0x80 then extra = 0
        elseif byte >= 0xc2 and byte <= 0xdf then extra = 1
        elseif byte >= 0xe0 and byte <= 0xef then extra = 2
        elseif byte >= 0xf0 and byte <= 0xf4 then extra = 3
        else return false end
        for j = i + 1, i + extra do
            local cont = value:byte(j)
            if not cont or cont < 0x80 or cont > 0xbf then return false end
        end
        i = i + extra + 1
        chars = chars + 1
    end
    return chars <= MAX_ALIAS_CHARS
end

local function to_hex(s)
    return (s:gsub(".", function(ch) return string.format("%02X", ch:byte()) end))
end

local function from_hex(s)
    if #s % 2 == 1 or not s:match("^%x*$") then return nil end
    return (s:gsub("%x%x", function(h) return string.char(tonumber(h, 16)) end))
end

-- One host per line: id<TAB>MAC<TAB>hex(alias). Hex keeps arbitrary names safe.
local function load_hosts()
    local hosts = {}
    local file = io.open(DB, "r")
    if not file then return hosts end
    for line in file:lines() do
        local id, mac, alias = line:match("^(%d+)\t(%x%x:%x%x:%x%x:%x%x:%x%x:%x%x)\t(%x+)$")
        alias = id and from_hex(alias)
        if alias and valid_alias(alias) then
            hosts[#hosts + 1] = { id = id, mac = mac, alias = alias }
        end
    end
    file:close()
    return hosts
end

local function save_hosts(hosts)
    local tmp = DB .. ".tmp"
    local file = io.open(tmp, "w")
    if not file then return false end
    local ok = true
    for _, host in ipairs(hosts) do
        ok = ok and file:write(host.id, "\t", host.mac, "\t", to_hex(host.alias), "\n") ~= nil
    end
    ok = file:close() and ok
    if not ok then
        os.remove(tmp)
        return false
    end
    return os.rename(tmp, DB) ~= nil
end

local function find(hosts, id)
    for index, host in ipairs(hosts) do
        if host.id == id then return index, host end
    end
end

local function apply(hosts, post)
    local mac = normalize_mac(post.MACAddress)
    local alias = post.Alias
    local id = post._InstID
    if not mac or not valid_alias(alias) or type(id) ~= "string" then return false end
    for _, host in ipairs(hosts) do
        if host.mac == mac and host.id ~= id then return false end
    end
    if id == "-1" then
        if #hosts >= MAX_HOSTS then return false end
        local next_id = 0
        for _, host in ipairs(hosts) do next_id = math.max(next_id, tonumber(host.id)) end
        hosts[#hosts + 1] = { id = tostring(next_id + 1), mac = mac, alias = alias }
    else
        local _, host = find(hosts, id)
        if not host then return false end
        host.mac, host.alias = mac, alias
    end
    return save_hosts(hosts)
end

local function remove(hosts, id)
    local index = find(hosts, id)
    if not index then return false end
    table.remove(hosts, index)
    return save_hosts(hosts)
end

local function wake(hosts, id)
    local _, host = find(hosts, id)
    -- Only a stored, re-validated MAC reaches the shell; the interface is fixed.
    if not host or normalize_mac(host.mac) ~= host.mac then return false end
    local status = os.execute(ETHERWAKE .. " -b -i " .. IFACE .. " " .. host.mac .. " >/dev/null 2>&1")
    return status == 0 or status == true
end

local function handle()
    -- Refuse requests once stop.sh removed the overlay; the runtime-registered
    -- table entry lives on in httpd's Lua state until httpd restarts.
    local active = io.open("/var/sr7410-wol/active", "r")
    if not active then return respond(false) end
    active:close()
    local hosts = load_hosts()
    if cgilua.servervariable("REQUEST_METHOD") ~= "POST" then
        return respond(true, hosts)
    end
    local post = cgilua.POST or {}
    local token = post._sessionTOKEN
    if type(token) ~= "string" or token == "" or secure.csrf_check(token) ~= true then
        return respond(false)
    end
    local action = post.IF_ACTION
    if action == "Apply" then
        return respond(apply(hosts, post))
    elseif action == "Delete" then
        return respond(remove(hosts, post._InstID))
    elseif action == "Wake" then
        return respond(wake(hosts, post._InstID))
    end
    return respond(false)
end

local ok = pcall(handle)
if not ok then respond(false) end
