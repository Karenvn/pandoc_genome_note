-- PDF-only table sizing for native Pandoc tables.
-- This keeps Markdown, DOCX, and JATS/XML output unchanged.

local function apply_widths(tbl, widths)
  if #tbl.colspecs ~= #widths then
    return tbl
  end
  for i, width in ipairs(widths) do
    tbl.colspecs[i][2] = width
  end
  return tbl
end

local function compact_table(tbl)
  return {
    pandoc.RawBlock(
      "latex",
      "\\begingroup\n" ..
      "\\setlength{\\tabcolsep}{2pt}\n" ..
      "\\renewcommand{\\arraystretch}{1.08}\n" ..
      "\\fontsize{6.8pt}{8.1pt}\\selectfont"
    ),
    tbl,
    pandoc.RawBlock("latex", "\\endgroup"),
  }
end

function Table(tbl)
  if not (FORMAT and FORMAT:match("latex")) then
    return tbl
  end

  local id = (tbl.attr and tbl.attr.identifier) or ""
  local ncols = #tbl.colspecs

  if (id == "tbl:metagenome-bins" or id == "tbl:table5" or (id == "" and ncols == 10)) and ncols == 10 then
    apply_widths(tbl, {
      0.22, -- Taxon
      0.06, -- Taxid
      0.18, -- GTDB taxonomy
      0.07, -- Quality
      0.07, -- Size (bp)
      0.06, -- Contigs
      0.09, -- Circular
      0.09, -- Mean coverage
      0.08, -- Completeness (%)
      0.08, -- Contamination (%)
    })
    return compact_table(tbl)
  end

  return tbl
end
