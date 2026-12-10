-- Syncs SR7410 plugin data endpoints into httpd's long-lived srp table from
-- /var/sr7410-web/endpoints (one "tag path" line per started plugin, written
-- by refresh.sh). Runs from the srp table modifier (first table load) and the
-- wrapped heartbeat (table loaded before the overlay, or plugins changed).
local mgr = require("page_mgr.srp_table_mgr")
local LIST = "/var/sr7410-web/endpoints"

local state = package.loaded.sr7410_web_state
if type(state) ~= "table" then
    state = { owned = {} }
    package.loaded.sr7410_web_state = state
end

local wanted = {}
local file = io.open(LIST, "r")
if file then
    for line in file:lines() do
        local tag, path = line:match("^(sr7410_[a-z0-9]+_data) (/Plugin/sr7410%-[a-z0-9]+/web/data%.lua)$")
        if tag then wanted[tag] = path end
    end
    file:close()
end

for tag, path in pairs(wanted) do
    local item = mgr:findItem(tag)
    -- Entries registered by an older layout point elsewhere: replace them.
    if item and item.fileName ~= path then
        mgr:removeItem(tag)
        item = nil
    end
    if not item then
        mgr:addItem({
            basicType = "data",
            resourceTag = tag,
            fileName = path,
            needLogin = true,
            needSessUpdate = true,
            isWizard = false,
        })
    end
    state.owned[tag] = true
end

for tag in pairs(state.owned) do
    if not wanted[tag] then
        if mgr:findItem(tag) then mgr:removeItem(tag) end
        state.owned[tag] = nil
    end
end
