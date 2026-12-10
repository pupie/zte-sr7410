-- SR7410 MAC internet access control endpoint (_tag=sr7410_macacl_data).
--   GET                     -> Mode, Applied, SelfMAC; OBJ_MACACL_ID: _InstID, List, Alias, MACAddress
--   POST IF_ACTION=SetMode  -> Mode = off | black | white
--   POST IF_ACTION=Apply    -> add (_InstID=-1) or edit; List = black | white, Alias, MACAddress
--   POST IF_ACTION=Delete   -> _InstID
-- Failures return ErrCode: self (would cut off the device making the
-- request), dup, full, invalid, apply (firewall update failed).
local web = dofile("/Plugin/sr7410-web/lib.lua")

local BASE = "/Plugin/sr7410-macacl"
local CONF = BASE .. "/acl.conf"
local DB = BASE .. "/rules.db"
local SERVICE = "sh " .. BASE .. "/service.sh apply >/dev/null 2>&1"
local APPLIED = "/var/sr7410-macacl/applied"
local MAX_PER_LIST = 128
local MAX_ALIAS_CHARS = 64
local MODES = { off = true, black = true, white = true }
local LISTS = { black = true, white = true }

local function read_first(path)
    local file = io.open(path, "r")
    if not file then return nil end
    local line = file:read("*l")
    file:close()
    return line
end

local function load_mode()
    local mode = (read_first(CONF) or ""):match("^mode=(%a+)$")
    return MODES[mode] and mode or "off"
end

-- One rule per line: id<TAB>list<TAB>MAC<TAB>hex(alias); service.sh reads the same file.
local function load_rules()
    local rules = {}
    local file = io.open(DB, "r")
    if not file then return rules end
    for line in file:lines() do
        local id, list, mac, alias = line:match("^(%d+)\t(%a+)\t(%x%x:%x%x:%x%x:%x%x:%x%x:%x%x)\t(%x+)$")
        alias = id and web.from_hex(alias)
        if alias and LISTS[list] and web.valid_text(alias, MAX_ALIAS_CHARS) then
            rules[#rules + 1] = { id = id, list = list, mac = mac, alias = alias }
        end
    end
    file:close()
    return rules
end

local function save_rules(rules)
    local lines = {}
    for _, rule in ipairs(rules) do
        lines[#lines + 1] = table.concat({ rule.id, rule.list, rule.mac, web.to_hex(rule.alias) }, "\t")
    end
    return web.write_lines(DB, lines)
end

local function listed(rules, list, mac)
    for _, rule in ipairs(rules) do
        if rule.list == list and rule.mac == mac then return true end
    end
    return false
end

-- Never let a change cut off the browser that makes it. Requests from
-- outside the LAN (e.g. through a tunnel on loopback) have no MAC to protect.
local function locks_out(mode, rules, self)
    if not self then return false end
    if mode == "black" then return listed(rules, "black", self) end
    if mode == "white" then return not listed(rules, "white", self) end
    return false
end

local function apply_firewall()
    local status = os.execute(SERVICE)
    return status == 0 or status == true
end

local function fail(code)
    return false, { { "ErrCode", code } }
end

local function commit(mode, rules, self, write_rules, write_mode)
    if locks_out(mode, rules, self) then return fail("self") end
    if write_rules and not save_rules(rules) then return fail("apply") end
    if write_mode and not web.write_lines(CONF, { "mode=" .. mode }) then return fail("apply") end
    if not apply_firewall() then return fail("apply") end
    return true
end

local function upsert(mode, rules, self, post)
    local mac = web.normalize_mac(post.MACAddress)
    local list, alias, id = post.List, post.Alias, post._InstID
    if not mac or not LISTS[list] or not web.valid_text(alias, MAX_ALIAS_CHARS) or type(id) ~= "string" then
        return fail("invalid")
    end
    local count = 0
    for _, rule in ipairs(rules) do
        if rule.list == list then
            count = count + 1
            if rule.mac == mac and rule.id ~= id then return fail("dup") end
        end
    end
    if id == "-1" then
        if count >= MAX_PER_LIST then return fail("full") end
        rules[#rules + 1] = { id = web.next_id(rules), list = list, mac = mac, alias = alias }
    else
        local _, rule = web.find(rules, id)
        if not rule then return fail("invalid") end
        rule.list, rule.mac, rule.alias = list, mac, alias
    end
    return commit(mode, rules, self, true, false)
end

local function remove(mode, rules, self, id)
    local index = web.find(rules, id)
    if not index then return fail("invalid") end
    table.remove(rules, index)
    return commit(mode, rules, self, true, false)
end

web.serve("macacl", function(post)
    local mode, rules, self = load_mode(), load_rules(), web.requester_mac()
    if not post then
        local rows = {}
        for _, rule in ipairs(rules) do
            rows[#rows + 1] = {
                { "_InstID", rule.id }, { "List", rule.list }, { "Alias", rule.alias }, { "MACAddress", rule.mac },
            }
        end
        return true, {
            { "Mode", mode }, { "Applied", read_first(APPLIED) or "stopped" }, { "SelfMAC", self or "" },
        }, { { name = "OBJ_MACACL_ID", rows = rows } }
    end
    local action = post.IF_ACTION
    if action == "SetMode" then
        if not MODES[post.Mode] then return fail("invalid") end
        return commit(post.Mode, rules, self, false, true)
    elseif action == "Apply" then
        return upsert(mode, rules, self, post)
    elseif action == "Delete" then
        return remove(mode, rules, self, post._InstID)
    end
    return fail("invalid")
end)
