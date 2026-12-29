components = {
  ["metadata"] = { "libwireplumber-module-metadata", type = "module" },
  ["access"] = { "access/access-default.lua", type = "script/lua", args = { rules = {} } },
  ["si-node"] = { "libwireplumber-module-si-node", type = "module" },
  ["si-audio-adapter"] = { "libwireplumber-module-si-audio-adapter", type = "module" },
  ["si-standard-link"] = { "libwireplumber-module-si-standard-link", type = "module" },
  ["si-audio-endpoint"] = { "libwireplumber-module-si-audio-endpoint", type = "module" },          -- unused, but policy-node.lua insists on it
  ["default-nodes-api"] = { "libwireplumber-module-default-nodes-api", type = "module" },
  ["create-item"] = { "create-item.lua", type = "script/lua", args = {} },
  ["policy-node"] = { "policy-node.lua", type = "script/lua", args = { ["move"] = false, ["follow"] = false } },
}
