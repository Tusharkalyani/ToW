/**
 * Client-side Markdown structural analyzer for live Smart Notes Editor stats,
 * estimated A4 page count, detected table/equation badges, and syntax highlight ranges.
 */

const SEP_ROW_RE = /^\s*\|?(?:\s*:?-{1,}:?\s*\|)+\s*(?:\s*:?-{1,}:?\s*\|?)?\s*$/;
const HEADING_RE = /^(#{1,3})\s+(.+)$/;
const MATH_OP_RE = /[\\^_=+*/<>|(){}[\]αβγδεζηθικλμνξπρστυφχψωΔΣΩ∞≤≥≠→←±×·≈∂∇]/;

function splitPipeCells(line) {
  let s = line.trim();
  if (s.startsWith('|')) s = s.slice(1);
  if (s.endsWith('|') && !s.endsWith('\\|')) s = s.slice(0, -1);
  return s.split(/(?<!\\)\|/).map((c) => c.trim());
}

function isCurrencyGap(inner) {
  const s = inner.trim();
  if (!s || s.includes('\n')) return true;
  const hasOp = MATH_OP_RE.test(s);
  if (/^\d+(?:[.,]\d+)?(?:\s+[a-zA-Z]{2,}|\s*$)/.test(s) && !hasOp) {
    return true;
  }
  const words = s.split(/\s+/);
  if (words.length >= 4 && !hasOp && words.every((w) => /^[a-zA-Z]+$/.test(w))) {
    return true;
  }
  return false;
}

function findInlineMathInSegment(text, baseOffset) {
  const matches = [];
  let i = 0;
  const n = text.length;
  while (i < n) {
    const ch = text[i];
    if (ch === '\\' && i + 1 < n && text[i + 1] === '$') {
      i += 2;
      continue;
    }
    if (ch === '`') {
      const endTick = text.indexOf('`', i + 1);
      if (endTick !== -1) {
        i = endTick + 1;
        continue;
      }
    }
    if (ch === '$' && text[i + 1] !== '$') {
      let j = i + 1;
      let foundEnd = -1;
      while (j < n) {
        if (text[j] === '\\' && j + 1 < n) {
          j += 2;
          continue;
        }
        if (text[j] === '$') {
          if (text[j + 1] === '$') {
            j += 2;
            continue;
          }
          foundEnd = j;
          break;
        }
        j += 1;
      }
      if (foundEnd !== -1) {
        const inner = text.slice(i + 1, foundEnd);
        if (!isCurrencyGap(inner)) {
          matches.push({
            start: baseOffset + i,
            end: baseOffset + foundEnd + 1,
            latex: inner.trim(),
          });
          i = foundEnd + 1;
          continue;
        }
      }
    }
    i += 1;
  }
  return matches;
}

/**
 * Analyze Markdown source into live counts, page estimate, detected structures, and highlight segments.
 */
export function analyzeNotesMarkdown(markdown = '', globalSettings = null) {
  const text = markdown || '';
  const lines = text.split(/\r?\n/);

  // Compute exact character offsets of each line
  const lineInfos = [];
  let offset = 0;
  const rawLinesWithBreaks = text.match(/[^\r\n]*(?:\r?\n|$)/g) || [];
  for (let idx = 0; idx < lines.length; idx += 1) {
    const raw = lines[idx];
    const segLen = rawLinesWithBreaks[idx]?.length ?? raw.length;
    lineInfos.push({ text: raw, start: offset, end: offset + raw.length });
    offset += segLen;
  }

  const tables = [];
  const blockEquations = [];
  const inlineEquations = [];
  const highlightRanges = [];

  let i = 0;
  let inCode = false;
  let inMathBlock = false;
  let mathStartOffset = 0;
  let mathLines = [];

  while (i < lineInfos.length) {
    const info = lineInfos[i];
    const trimmed = info.text.trim();

    if (trimmed.startsWith('```') && !inMathBlock) {
      inCode = !inCode;
      i += 1;
      continue;
    }
    if (inCode) {
      i += 1;
      continue;
    }

    if (inMathBlock) {
      const closeIdx = trimmed.indexOf('$$');
      if (closeIdx !== -1) {
        const before = trimmed.slice(0, closeIdx).trim();
        if (before) mathLines.push(before);
        const endPos = info.start + info.text.indexOf('$$') + 2;
        const latex = mathLines.join('\n').trim();
        if (latex) {
          blockEquations.push({ start: mathStartOffset, end: endPos, latex });
          highlightRanges.push({ start: mathStartOffset, end: endPos, kind: 'equation_block' });
        }
        inMathBlock = false;
        mathLines = [];
      } else {
        mathLines.push(info.text);
      }
      i += 1;
      continue;
    }

    if (trimmed.startsWith('$$')) {
      const openRel = info.text.indexOf('$$');
      const rest = info.text.slice(openRel + 2);
      const closeRel = rest.indexOf('$$');
      if (closeRel !== -1) {
        const latex = rest.slice(0, closeRel).trim();
        const endPos = info.start + openRel + 2 + closeRel + 2;
        if (latex) {
          blockEquations.push({ start: info.start + openRel, end: endPos, latex });
          highlightRanges.push({ start: info.start + openRel, end: endPos, kind: 'equation_block' });
        }
      } else {
        inMathBlock = true;
        mathStartOffset = info.start + openRel;
        mathLines = rest.trim() ? [rest.trim()] : [];
      }
      i += 1;
      continue;
    }

    // Markdown pipe table detection
    if (trimmed.includes('|') && i + 1 < lineInfos.length && SEP_ROW_RE.test(lineInfos[i + 1].text)) {
      const cols = Math.max(splitPipeCells(info.text).length, splitPipeCells(lineInfos[i + 1].text).length);
      const startPos = info.start;
      let j = i + 2;
      let rowCount = 0;
      while (j < lineInfos.length) {
        const rTrim = lineInfos[j].text.trim();
        if (!rTrim || rTrim.startsWith('```') || rTrim.startsWith('$$') || !rTrim.includes('|')) break;
        rowCount += 1;
        j += 1;
      }
      const lastInfo = lineInfos[j - 1];
      tables.push({
        start: startPos,
        end: lastInfo.end,
        cols,
        rows: rowCount,
      });
      highlightRanges.push({ start: startPos, end: lastInfo.end, kind: 'table' });
      // Also detect inline math inside table rows
      for (let tLine = i; tLine < j; tLine += 1) {
        if (tLine === i + 1) continue;
        const eqs = findInlineMathInSegment(lineInfos[tLine].text, lineInfos[tLine].start);
        inlineEquations.push(...eqs);
      }
      i = j;
      continue;
    }

    // TSV table detection (2+ consecutive tab-separated rows)
    const tsv0 = info.text.includes('\t') ? info.text.trim().split('\t') : null;
    if (
      tsv0 &&
      tsv0.length >= 2 &&
      tsv0.filter((c) => c.trim()).length >= 2 &&
      i + 1 < lineInfos.length
    ) {
      const tsv1 = lineInfos[i + 1].text.includes('\t')
        ? lineInfos[i + 1].text.trim().split('\t')
        : null;
      if (tsv1 && tsv1.length >= 2 && Math.abs(tsv0.length - tsv1.length) <= 1) {
        let j = i + 2;
        while (j < lineInfos.length) {
          const tsvk = lineInfos[j].text.includes('\t')
            ? lineInfos[j].text.trim().split('\t')
            : null;
          if (!tsvk || tsvk.length < 2) break;
          j += 1;
        }
        const lastInfo = lineInfos[j - 1];
        tables.push({
          start: info.start,
          end: lastInfo.end,
          cols: Math.max(tsv0.length, tsv1.length),
          rows: j - i - 1,
        });
        highlightRanges.push({ start: info.start, end: lastInfo.end, kind: 'table' });
        i = j;
        continue;
      }
    }

    if (HEADING_RE.test(trimmed)) {
      highlightRanges.push({ start: info.start, end: info.end, kind: 'heading' });
    }

    const lineMath = findInlineMathInSegment(info.text, info.start);
    for (const eq of lineMath) {
      inlineEquations.push(eq);
      highlightRanges.push({ start: eq.start, end: eq.end, kind: 'equation_inline' });
    }

    i += 1;
  }

  // Build ordered non-overlapping highlight segments covering the full string
  highlightRanges.sort((a, b) => a.start - b.start || b.end - a.end);
  const syntaxTokens = [];
  let cursor = 0;
  for (const hr of highlightRanges) {
    if (hr.start < cursor) continue;
    if (hr.start > cursor) {
      syntaxTokens.push({ text: text.slice(cursor, hr.start), kind: 'plain' });
    }
    syntaxTokens.push({ text: text.slice(hr.start, hr.end), kind: hr.kind });
    cursor = hr.end;
  }
  if (cursor < text.length) {
    syntaxTokens.push({ text: text.slice(cursor), kind: 'plain' });
  }

  // Word count excluding pure Markdown table separator lines & fence tokens
  const cleanWordsText = lines
    .filter((ln) => !SEP_ROW_RE.test(ln) && !ln.trim().startsWith('```'))
    .join(' ')
    .replace(/[#>*`|]/g, ' ')
    .replace(/\$\$?/g, ' ')
    .trim();
  const wordCount = cleanWordsText ? cleanWordsText.split(/\s+/).length : 0;

  // Estimate A4 pages factoring font_size, line_spacing, margins, header, tables & equations
  const paper = globalSettings?.paper || {};
  const style = globalSettings?.style || {};
  const headerEnabled = Boolean(globalSettings?.header?.enabled);
  const fontSize = Number(style.font_size || 54);
  const lineSpacing = Number(paper.line_spacing || 1.0);
  const marginTop = Number(paper.margin_top_mm || 24);
  const marginBottom = Number(paper.margin_bottom_mm || 18);
  const marginLeft = Number(paper.margin_left_mm || 27.5);
  const marginRight = Number(paper.margin_right_mm || 16);

  const usableH = Math.max(120, 297 - marginTop - marginBottom - (headerEnabled ? 20 : 0));
  const usableW = Math.max(80, 210 - marginLeft - marginRight);
  const mmPerLine = Math.max(5.5, (fontSize / 54) * 8.1 * lineSpacing);
  const linesPerPage = Math.max(10, Math.floor(usableH / mmPerLine));
  const charsPerLine = Math.max(24, Math.floor((usableW / 166) * (54 / fontSize) * 46));

  let estLines = 0;
  for (const ln of lines) {
    const tr = ln.trim();
    if (!tr) {
      estLines += 0.7;
    } else if (SEP_ROW_RE.test(tr) || tr.startsWith('```') || tr === '$$') {
      continue;
    } else if (tr.startsWith('# ')) {
      estLines += 2.2;
    } else if (tr.startsWith('## ')) {
      estLines += 1.6;
    } else {
      estLines += Math.max(1, Math.ceil(tr.length / charsPerLine));
    }
  }
  for (const tbl of tables) {
    estLines += Math.max(2, (tbl.rows + 1) * 0.65);
  }
  estLines += blockEquations.length * 1.6;

  const estimatedPages = text.trim() ? Math.max(1, Math.ceil(estLines / linesPerPage)) : 0;

  return {
    wordCount,
    lineCount: text ? lines.length : 0,
    estimatedPages,
    tables,
    blockEquations,
    inlineEquations,
    syntaxTokens,
  };
}
