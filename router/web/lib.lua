-- Shared helpers for SR7410 plugin data endpoints (/Plugin/sr7410-<name>/web/data.lua).
-- Usage:  local web = dofile("/Plugin/sr7410-web/lib.lua")
--         web.serve("<name>", function(post_or_nil) ... return ok, fields, objects end)
-- Login is enforced by the srp table entry (needLogin=true); every POST is
-- CSRF-checked here because these modules do not use the stock cmapi wrappers.
local cgilua = require("cgilua.cgilua")
local secure = require("secure_lib.secure_common")

local M = {}
local RUN = "/var/sr7410-web"

function M.xml_escape(value)
    return (tostring(value):gsub("[&<>\"']", {
        ["&"] = "&amp;", ["<"] = "&lt;", [">"] = "&gt;", ['"'] = "&quot;", ["'"] = "&apos;",
    }))
end

local function para(out, name, value)
    out[#out + 1] = "<ParaName>" .. name .. "</ParaName><ParaValue>" .. M.xml_escape(value) .. "</ParaValue>"
end

-- fields: ordered { {name, value}, ... } placed in the root.
-- objects: ordered { {name = "OBJ_X_ID", rows = { { {name, value}, ... }, ... }}, ... }.
-- An object without rows is omitted: the stock jsonToArray cannot parse it.
function M.respond(ok, fields, objects)
    local status = ok and "SUCC" or "FAIL"
    local out = {
        "<ajax_response_xml_root>",
        "<IF_ERRORSTR>", status, "</IF_ERRORSTR>",
        "<IF_ERRORPARAM>", status, "</IF_ERRORPARAM>",
        "<IF_ERRORTYPE>", status, "</IF_ERRORTYPE>",
        "<IF_ERRORID>", ok and "0" or "-1", "</IF_ERRORID>",
    }
    for _, field in ipairs(fields or {}) do
        out[#out + 1] = "<" .. field[1] .. ">" .. M.xml_escape(field[2]) .. "</" .. field[1] .. ">"
    end
    for _, object in ipairs(objects or {}) do
        if #object.rows > 0 then
            out[#out + 1] = "<" .. object.name .. ">"
            for _, row in ipairs(object.rows) do
                out[#out + 1] = "<Instance>"
                for _, pair in ipairs(row) do para(out, pair[1], pair[2]) end
                out[#out + 1] = "</Instance>"
            end
            out[#out + 1] = "</" .. object.name .. ">"
        end
    end
    out[#out + 1] = "</ajax_response_xml_root>"
    cgilua.put(table.concat(out))
end

-- Six hex pairs separated consistently by ':' or '-' -> upper-case ':' form.
-- Rejects all-zero, broadcast and multicast addresses.
function M.normalize_mac(value)
    if type(value) ~= "string" then return nil end
    local a, _, b, c, d, e, f = value:match(
        "^(%x%x)([:-])(%x%x)%2(%x%x)%2(%x%x)%2(%x%x)%2(%x%x)$")
    if not a then return nil end
    local joined = (a .. b .. c .. d .. e .. f):upper()
    if joined == string.rep("0", 12) or joined == string.rep("F", 12) then return nil end
    if tonumber(a, 16) % 2 == 1 then return nil end
    return table.concat({ a, b, c, d, e, f }, ":"):upper()
end

-- Well-formed UTF-8 without control characters, 1..max characters.
function M.valid_text(value, max)
    if type(value) ~= "string" or value == "" or #value > max * 4 then return false end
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
    return chars <= max
end

function M.to_hex(s)
    return (s:gsub(".", function(ch) return string.format("%02X", ch:byte()) end))
end

function M.from_hex(s)
    if #s % 2 == 1 or not s:match("^%x*$") then return nil end
    return (s:gsub("%x%x", function(h) return string.char(tonumber(h, 16)) end))
end

-- Replace a file through a temporary copy so readers never see half a file.
function M.write_lines(path, lines)
    local tmp = path .. ".tmp"
    local file = io.open(tmp, "w")
    if not file then return false end
    local ok = true
    for _, line in ipairs(lines) do
        ok = ok and file:write(line, "\n") ~= nil
    end
    ok = file:close() and ok
    if not ok then
        os.remove(tmp)
        return false
    end
    return os.rename(tmp, path) ~= nil
end

function M.exists(path)
    local file = io.open(path, "r")
    if file then file:close() end
    return file ~= nil
end

function M.next_id(rows)
    local id = 0
    for _, row in ipairs(rows) do id = math.max(id, tonumber(row.id) or 0) end
    return tostring(id + 1)
end

function M.find(rows, id)
    for index, row in ipairs(rows) do
        if row.id == id then return index, row end
    end
end

-- MAC of the browser making this request, from the IPv4 neighbour table.
-- nil when it is not a LAN neighbour (e.g. loopback through a tunnel).
function M.requester_mac()
    local ip = cgilua.servervariable("REMOTE_ADDR")
    if type(ip) ~= "string" then return nil end
    ip = ip:gsub("^::ffff:", "")
    if ip:find(":", 1, true) then
        if not ip:match("^[%x:]+$") then return nil end
        local pipe = io.popen("ip -6 neigh show " .. ip .. " 2>/dev/null")
        if not pipe then return nil end
        local out = pipe:read("*a") or ""
        pipe:close()
        return M.normalize_mac(out:match("lladdr (%S+)"))
    end
    local file = io.open("/proc/net/arp", "r")
    if not file then return nil end
    local found
    for line in file:lines() do
        local addr, flags, mac = line:match("^(%S+)%s+%S+%s+(%S+)%s+(%S+)")
        if addr == ip and flags ~= "0x0" then found = M.normalize_mac(mac) end
    end
    file:close()
    return found
end

-- Runs handler(post) where post is nil for GET and the CSRF-checked form for
-- POST. The handler returns ok, fields, objects for M.respond. Requests are
-- refused while the plugin is stopped: its runtime-registered endpoint lives
-- on in httpd's Lua state until httpd restarts.
function M.serve(name, handler)
    local ok = pcall(function()
        if not M.exists(RUN .. "/active") or not M.exists(RUN .. "/plugins/" .. name) then
            return M.respond(false)
        end
        local post
        if cgilua.servervariable("REQUEST_METHOD") == "POST" then
            post = cgilua.POST or {}
            local token = post._sessionTOKEN
            if type(token) ~= "string" or token == "" or secure.csrf_check(token) ~= true then
                return M.respond(false)
            end
        end
        return M.respond(handler(post))
    end)
    if not ok then M.respond(false) end
end

return M
