-- Keep source-record detail in Markdown only, before any publication filters.
local heading = "^%s*Additional sample and collection information"

local function strip_sample_comment(raw)
  if raw.format ~= "html" then return nil end
  local text = raw.text:gsub("<!%-%-(.-)%-%->", function(body)
    if body:match(heading) then return "" end
    return "<!--" .. body .. "-->"
  end)
  if text:match("<!%-%-%s*Additional sample and collection information") then
    error("Unclosed Additional sample and collection information comment")
  end
  if text:match("^%s*$") then return {} end
  raw.text = text
  return raw
end

RawBlock = strip_sample_comment
RawInline = strip_sample_comment
