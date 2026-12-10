-- Runs the stock heartbeat after syncing SR7410 plugin endpoints.
-- httpd keeps one Lua state, so the srp table may predate the overlay mount.
pcall(dofile, "/Plugin/sr7410-web/register.lua")
return dofile("/var/sr7410-web/heartbeat_lua.stock")
