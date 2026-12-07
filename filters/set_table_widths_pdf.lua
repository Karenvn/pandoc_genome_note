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

local function header_text(tbl, index)
  local rows = tbl.head and tbl.head.rows
  local cells = rows and rows[1] and rows[1].cells
  local cell = cells and cells[index]
  if not cell then
    return ""
  end
  return pandoc.utils.stringify(cell.contents):lower():gsub("%s+", " ")
end

function Table(tbl)
  if not (FORMAT and FORMAT:match("latex")) then
    return tbl
  end

  local id = (tbl.attr and tbl.attr.identifier) or ""
  local ncols = #tbl.colspecs

  if id == "tbl:metagenome-bins" and ncols == 9 then
    return apply_widths(tbl, {
      0.22, -- NCBI taxon
      0.19, -- GTDB taxonomy
      0.07, -- Quality
      0.10, -- Size (bp)
      0.05, -- Contigs
      0.06, -- Circular
      0.09, -- Mean coverage
      0.11, -- Completeness (%)
      0.11, -- Contamination (%)
    })
  end

  if id == "tbl:metagenome-bins" and ncols == 7
      and header_text(tbl, 1) == "public accession / bin"
      and header_text(tbl, 2) == "public taxon"
      and header_text(tbl, 3) == "record category" then
    -- The public-record report table has different fields from the legacy
    -- seven-column bin summary. Keep its manuscript scriptsize readable.
    return apply_widths(tbl, {
      0.22, -- Public accession / bin
      0.25, -- Public taxon
      0.15, -- Record category
      0.09, -- Length (Mb)
      0.06, -- Contigs
      0.115, -- Completeness (%)
      0.115, -- Contamination (%)
    })
  end

  if id == "tbl:metagenome-bins" and ncols == 7 then
    apply_widths(tbl, {
      0.30, -- NCBI taxon
      0.12, -- Size (bp)
      0.07, -- Contigs
      0.08, -- Circular
      0.12, -- Mean coverage
      0.155, -- Completeness (%)
      0.155, -- Contamination (%)
    })
    return compact_table(tbl)
  end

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
