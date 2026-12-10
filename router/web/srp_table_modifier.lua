-- Registers SR7410 plugin endpoints through the stock, otherwise unused
-- page_mgr.srp_table_modifier extension point (loaded with pcall(require)).
-- Errors must never break loading of the stock table, hence the pcall.
local srpTableMgr = require("page_mgr.srp_table_mgr")

srpTableMgr:addModifier(function()
    pcall(dofile, "/Plugin/sr7410-web/register.lua")
end)
