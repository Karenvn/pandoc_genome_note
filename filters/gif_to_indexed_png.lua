-- Convert GIFs to palette-preserving PNGs for LaTeX/PDF builds.
-- Requires Pillow in the selected Python interpreter.
-- Set PANDOC_IMAGE_PYTHON to select a Python environment; defaults to python3.
local python = os.getenv('PANDOC_IMAGE_PYTHON') or 'python3'
local convert = [[
import io, sys
from PIL import Image
with Image.open(io.BytesIO(sys.stdin.buffer.read())) as image:
    image.seek(0)
    if image.mode not in ('P', 'L'):
        raise ValueError('Expected a palette or grayscale GIF')
    image.save(sys.stdout.buffer, format='PNG', optimize=True, dpi=(96, 96))
]]
local converted = {}

function Image(img)
  if not FORMAT:match('latex') or not img.src:lower():match('%.gif$') then
    return nil
  end
  local mime, content = pandoc.mediabag.fetch(img.src)
  if not content then error('Cannot read GIF: ' .. img.src) end
  local hash = pandoc.sha1(content)
  local name = 'pandoc-indexed-' .. hash .. '.png'
  if not converted[hash] then
    local png = pandoc.pipe(python, {'-c', convert}, content)
    pandoc.mediabag.insert(name, 'image/png', png)
    converted[hash] = true
  end
  img.src = name
  return img
end
