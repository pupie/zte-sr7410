-- Runs the stock heartbeat after making sure the WOL endpoint is registered.
-- httpd keeps one Lua state, so the srp table may predate the overlay mount.
pcall(dofile, "/Plugin/sr7410-wol/register.lua")
return dofile("/var/sr7410-wol/heartbeat_lua.stock")
