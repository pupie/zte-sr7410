-- Idempotently registers the WOL data endpoint in httpd's long-lived Lua state.
-- Called from the srp table modifier (first table load) and from the wrapped
-- heartbeat (when the table was loaded before the overlay was mounted).
local srpTableMgr = require("page_mgr.srp_table_mgr")

if not srpTableMgr:findItem("sr7410_wol_data") then
    srpTableMgr:addItem({
        basicType = "data",
        resourceTag = "sr7410_wol_data",
        fileName = "/Plugin/sr7410-wol/wol_data.lua",
        needLogin = true,
        needSessUpdate = true,
        isWizard = false,
    })
end
