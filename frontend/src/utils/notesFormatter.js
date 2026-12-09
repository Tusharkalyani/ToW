/**
 * Deterministic Smart Notes Clean / Auto-Format utility:
 * tidies pasted notes, PDF extracts, bullets, headings, and TSV/spaced tables into clean Markdown.
 */

const SEP_ROW_RE = /^\s*\|?(?:\s*:?-{1,}:?\s*\|)+\s*(?:\s*:?-{1,}:?\s*\|?)?\s*$/;
const BULLET_LINE_RE = /^(\s*)([•●○◦▪‣∙·▸➢➤–—*]|-(?!-))\s*(.+)$/;
const NUM_PAREN_RE = /^(\s*)(\d{1,3}|[a-zA-Z])\)\s+(.+)$/;
const HEADING_NO_SPACE_RE = /^(#{1,3})([^\s#].+)$/;

function splitPipeRow(line) {
  let s = line.trim();
  if (s.startsWith('|')) s = s.slice(1);
  if (s.endsWith('|') && !s.endsWith('\\|')) s = s.slice(0, -1);
  return s.split(/(?<!\\)\|/).map((c) => c.replace(/\\\|/g, '|').trim());
}

function normalizeRow(cells, ncols) {
  const out = cells.slice(0, ncols);
  while (out.length < ncols) out.push('');
  return out.map((c) => c.replace(/\|/g, '\\|').trim());
}

function formatMarkdownTable(headers, rows, sepCells = null) {
  const ncols = Math.max(headers.length, ...(rows.map((r) => r.length)), sepCells ? sepCells.length : 0);
  if (ncols < 1) return '';
  const normH = normalizeRow(headers, ncols);
  const sep = [];
  for (let i = 0; i < ncols; i += 1) {
    const rawSep = (sepCells?.[i] || '').replace(/\s+/g, '');
    if (/^:-+:$/.test(rawSep)) sep.push(':---:');
    else if (/^-+:$/.test(rawSep)) sep.push('---:');
    else sep.push('---');
  }
  const lines = [
    `| ${normH.join(' | ')} |`,
    `| ${sep.join(' | ')} |`,
  ];
  for (const r of rows) {
    lines.push(`| ${normalizeRow(r, ncols).join(' | ')} |`);
  }
  return lines.join('\n');
}

function splitTabularPaste(line) {
  const trimmed = line.trim();
  if (!trimmed) return null;
  if (trimmed.includes('\t')) {
    const parts = trimmed.split('\t').map((c) => c.trim());
    if (parts.length >= 2 && parts.filter(Boolean).length >= 2) return parts;
  }
  // 2+ consecutive spaces separating >=2 columns (avoid prose lines with bullets)
  if (!BULLET_LINE_RE.test(line) && !NUM_PAREN_RE.test(line) && /\s{3,}/.test(trimmed)) {
    const parts = trimmed.split(/\s{3,}/).map((c) => c.trim()).filter(Boolean);
    if (parts.length >= 2) return parts;
  }
  return null;
}

export function cleanAndFormatNotes(rawMarkdown = '') {
  const original = rawMarkdown;
  if (!original.trim()) {
    return { formatted: '', changed: false, summary: 'Nothing to format.' };
  }

  const lines = original
    .replace(/\r\n/g, '\n')
    .replace(/\r/g, '\n')
    .replace(/[“”]/g, '"')
    .replace(/[‘’]/g, "'")
    .split('\n');

  const out = [];
  let inCode = false;
  let inMath = false;
  let i = 0;
  let tablesFormatted = 0;
  let listsNormalized = 0;

  while (i < lines.length) {
    const raw = lines[i].replace(/[ \t]+$/g, '');
    const trimmed = raw.trim();

    if (trimmed.startsWith('```') && !inMath) {
      inCode = !inCode;
      out.push(raw);
      i += 1;
      continue;
    }
    if (inCode) {
      out.push(raw);
      i += 1;
      continue;
    }

    if (trimmed.startsWith('$$')) {
      const rest = trimmed.slice(2);
      if (rest.includes('$$') && !inMath) {
        out.push(trimmed);
      } else {
        inMath = !inMath;
        out.push(trimmed);
      }
      i += 1;
      continue;
    }
    if (inMath) {
      out.push(raw);
      i += 1;
      continue;
    }

    if (!trimmed) {
      if (out.length > 0 && out[out.length - 1] !== '') {
        out.push('');
      }
      i += 1;
      continue;
    }

    // 1. Tidy existing Markdown pipe tables
    if (trimmed.includes('|') && i + 1 < lines.length && SEP_ROW_RE.test(lines[i + 1])) {
      const headers = splitPipeRow(trimmed);
      const sepCells = splitPipeRow(lines[i + 1]);
      const rows = [];
      let j = i + 2;
      while (j < lines.length) {
        const rTrim = lines[j].trim();
        if (!rTrim || rTrim.startsWith('```') || rTrim.startsWith('$$') || !rTrim.includes('|')) break;
        rows.push(splitPipeRow(rTrim));
        j += 1;
      }
      out.push(formatMarkdownTable(headers, rows, sepCells));
      tablesFormatted += 1;
      i = j;
      continue;
    }

    // 2. Convert pasted TSV / multi-space tabular blocks into clean Markdown tables
    const tab0 = splitTabularPaste(raw);
    if (tab0 && i + 1 < lines.length) {
      const tab1 = splitTabularPaste(lines[i + 1]);
      if (tab1 && Math.abs(tab0.length - tab1.length) <= 1) {
        const parsedRows = [tab0, tab1];
        let j = i + 2;
        while (j < lines.length) {
          const tabk = splitTabularPaste(lines[j]);
          if (!tabk || Math.abs(tabk.length - tab0.length) > 1) break;
          parsedRows.push(tabk);
          j += 1;
        }
        out.push(formatMarkdownTable(parsedRows[0], parsedRows.slice(1)));
        tablesFormatted += 1;
        i = j;
        continue;
      }
    }

    // 3. Ensure '#Heading' has a space after hashes
    const hMatch = trimmed.match(HEADING_NO_SPACE_RE);
    if (hMatch) {
      out.push(`${hMatch[1]} ${hMatch[2].trim()}`);
      i += 1;
      continue;
    }

    // 4. Normalize bullet characters (*, •, ●, etc.) -> '- ' with clean 2-space indent
    const bMatch = raw.match(BULLET_LINE_RE);
    if (bMatch && !trimmed.startsWith('---')) {
      const indentSpaces = bMatch[1].replace(/\t/g, '  ').length;
      const lvl = Math.min(3, Math.floor(indentSpaces / 2));
      out.push(`${'  '.repeat(lvl)}- ${bMatch[3].trim()}`);
      if (bMatch[2] !== '-') listsNormalized += 1;
      i += 1;
      continue;
    }

    // 5. Normalize '1) step' -> '1. step'
    const nMatch = raw.match(NUM_PAREN_RE);
    if (nMatch) {
      const indentSpaces = nMatch[1].replace(/\t/g, '  ').length;
      const lvl = Math.min(3, Math.floor(indentSpaces / 2));
      out.push(`${'  '.repeat(lvl)}${nMatch[2]}. ${nMatch[3].trim()}`);
      listsNormalized += 1;
      i += 1;
      continue;
    }

    // Collapse accidental multi-spaces inside normal prose lines (while preserving single spaces)
    out.push(trimmed.replace(/\s{2,}/g, ' '));
    i += 1;
  }

  while (out.length > 0 && out[out.length - 1] === '') {
    out.pop();
  }

  const formatted = out.join('\n');
  const changed = formatted !== original;
  const notes = [];
  if (tablesFormatted > 0) notes.push(`${tablesFormatted} ${tablesFormatted === 1 ? 'table' : 'tables'} formatted`);
  if (listsNormalized > 0) notes.push(`${listsNormalized} list items tidied`);
  const summary = !changed
    ? 'Notes are already cleanly formatted.'
    : notes.length > 0
    ? `Cleaned notes (${notes.join(', ')}).`
    : 'Tidied spacing and Markdown structure.';

  return { formatted, changed, summary };
}
