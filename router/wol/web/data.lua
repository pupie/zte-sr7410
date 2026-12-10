-- SR7410 Wake-on-LAN data endpoint (_type=vueData&_tag=sr7410_wol_data).
--   GET                    -> OBJ_WOL_ID: _InstID, Alias, MACAddress
--   POST IF_ACTION=Apply   -> add (_InstID=-1) or edit; Alias, MACAddress
--   POST IF_ACTION=Delete  -> _InstID
--   POST IF_ACTION=Wake    -> _InstID (the stored MAC is used, never the input)
local web = dofile("/Plugin/sr7410-web/lib.lua")

local BASE = "/Plugin/sr7410-wol"
local DB = BASE .. "/hosts.db"
local ETHERWAKE = BASE .. "/sbin/etherwake"
local IFACE = "br0"
local MAX_HOSTS = 64
local MAX_ALIAS_CHARS = 64

-- One host per line: id<TAB>MAC<TAB>hex(alias). Hex keeps arbitrary names safe.
local function load_hosts()
    local hosts = {}
    local file = io.open(DB, "r")
    if not file then return hosts end
    for line in file:lines() do
        local id, mac, alias = line:match("^(%d+)\t(%x%x:%x%x:%x%x:%x%x:%x%x:%x%x)\t(%x+)$")
        alias = id and web.from_hex(alias)
        if alias and web.valid_text(alias, MAX_ALIAS_CHARS) then
            hosts[#hosts + 1] = { id = id, mac = mac, alias = alias }
        end
    end
    file:close()
    return hosts
end

local function save_hosts(hosts)
    local lines = {}
    for _, host in ipairs(hosts) do
        lines[#lines + 1] = host.id .. "\t" .. host.mac .. "\t" .. web.to_hex(host.alias)
    end
    return web.write_lines(DB, lines)
end

local function apply(hosts, post)
    local mac = web.normalize_mac(post.MACAddress)
    local alias, id = post.Alias, post._InstID
    if not mac or not web.valid_text(alias, MAX_ALIAS_CHARS) or type(id) ~= "string" then return false end
    for _, host in ipairs(hosts) do
        if host.mac == mac and host.id ~= id then return false end
    end
    if id == "-1" then
        if #hosts >= MAX_HOSTS then return false end
        hosts[#hosts + 1] = { id = web.next_id(hosts), mac = mac, alias = alias }
    else
        local _, host = web.find(hosts, id)
        if not host then return false end
        host.mac, host.alias = mac, alias
    end
    return save_hosts(hosts)
end

local function remove(hosts, id)
    local index = web.find(hosts, id)
    if not index then return false end
    table.remove(hosts, index)
    return save_hosts(hosts)
end

local function wake(hosts, id)
    local _, host = web.find(hosts, id)
    -- Only a stored, re-validated MAC reaches the shell; the interface is fixed.
    if not host or web.normalize_mac(host.mac) ~= host.mac then return false end
    local status = os.execute(ETHERWAKE .. " -b -i " .. IFACE .. " " .. host.mac .. " >/dev/null 2>&1")
    return status == 0 or status == true
end

local function rows(hosts)
    local out = {}
    for _, host in ipairs(hosts) do
        out[#out + 1] = { { "_InstID", host.id }, { "Alias", host.alias }, { "MACAddress", host.mac } }
    end
    return { { name = "OBJ_WOL_ID", rows = out } }
end

web.serve("wol", function(post)
    local hosts = load_hosts()
    if not post then return true, nil, rows(hosts) end
    local action = post.IF_ACTION
    if action == "Apply" then return apply(hosts, post) end
    if action == "Delete" then return remove(hosts, post._InstID) end
    if action == "Wake" then return wake(hosts, post._InstID) end
    return false
end)
