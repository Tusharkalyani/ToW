const API_BASE = (import.meta.env.VITE_API_BASE || '').replace(/\/$/, '');

export function resolveApiUrl(path) {
  if (!path) return '';
  if (path.startsWith('http://') || path.startsWith('https://')) return path;
  return `${API_BASE}${path.startsWith('/') ? '' : '/'}${path}`;
}

async function handleJsonResponse(res) {
  const text = await res.text();
  let data = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = null;
  }
  if (!res.ok) {
    const detail = data?.detail || text || `Request failed with status ${res.status}`;
    throw new Error(detail);
  }
  return data;
}

export async function fetchHealth() {
  const res = await fetch(resolveApiUrl('/api/health'));
  return handleJsonResponse(res);
}

export async function fetchPresets() {
  const res = await fetch(resolveApiUrl('/api/presets'));
  return handleJsonResponse(res);
}

export async function fetchPaperTemplates() {
  const res = await fetch(resolveApiUrl('/api/paper-templates'));
  return handleJsonResponse(res);
}

export async function parseInputSource({ file = null, text = null, ocrProvider = 'auto' }) {
  const form = new FormData();
  if (file) form.append('file', file);
  if (text !== null && text !== undefined) form.append('text', text);
  form.append('ocr_provider', ocrProvider);

  const res = await fetch(resolveApiUrl('/api/parse'), {
    method: 'POST',
    body: form,
  });
  return handleJsonResponse(res);
}

export async function analyzeStyleReference({
  file = null,
  files = null,
  mode = 'auto',
  transcript = '',
  mergeStyleId = null,
}) {
  const form = new FormData();
  const list = Array.isArray(files) ? files.filter(Boolean) : file ? [file] : [];
  if (list.length === 1) {
    form.append('file', list[0]);
  } else {
    for (const item of list) {
      form.append('files', item);
    }
  }
  form.append('mode', mode);
  if (transcript && transcript.trim()) {
    form.append('transcript', transcript.trim());
  }
  if (mergeStyleId) {
    form.append('merge_style_id', mergeStyleId);
  }

  const res = await fetch(resolveApiUrl('/api/style/analyze'), {
    method: 'POST',
    body: form,
  });
  return handleJsonResponse(res);
}

export async function selectPresetStyle(preset = 'natural_cursive') {
  const res = await fetch(resolveApiUrl(`/api/style/preset?preset=${encodeURIComponent(preset)}`), {
    method: 'POST',
  });
  return handleJsonResponse(res);
}

export async function generateA4Notes(
  {
    markdown,
    styleId = null,
    presetStyle = 'natural_cursive',
    settings,
    headerConfig = null,
    filter = null,
    jobId = null,
    pageIndex = null,
    pageOverrides = null,
  },
  signal = undefined
) {
  const payload = {
    markdown,
    style_id: styleId,
    preset_style: presetStyle,
    settings,
  };
  if (headerConfig) {
    payload.header_config = {
      ...headerConfig,
      fields: {
        ...headerConfig.fields,
        custom_fields: (headerConfig.fields?.custom_fields || []).map(({ label, value }) => ({
          label: label || '',
          value: value || '',
        })),
      },
    };
  }
  if (filter) {
    payload.filter = filter;
  }
  if (jobId) {
    payload.job_id = jobId;
  }
  if (pageIndex !== null && pageIndex !== undefined) {
    payload.page_index = pageIndex;
  }
  if (pageOverrides && Object.keys(pageOverrides).length > 0) {
    payload.page_overrides = pageOverrides;
  }

  const res = await fetch(resolveApiUrl('/api/generate'), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
    signal,
  });
  return handleJsonResponse(res);
}

export function getCalibrationTemplateUrl(format = 'pdf', page = null) {
  const pageQuery = page === 1 || page === 2 ? `&page=${page}` : '';
  return resolveApiUrl(`/api/calibration/template?format=${encodeURIComponent(format)}${pageQuery}`);
}

export function getExportFontUrl(styleId) {
  return resolveApiUrl(`/api/style/${encodeURIComponent(styleId)}/export-font`);
}

export async function applyJobFilter(jobId, filterConfig) {
  const res = await fetch(resolveApiUrl(`/api/jobs/${encodeURIComponent(jobId)}/filter`), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(filterConfig),
  });
  return handleJsonResponse(res);
}

export async function previewScanFilter(payload, signal = undefined) {
  const res = await fetch(resolveApiUrl('/api/filter/preview'), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
    signal,
  });
  return handleJsonResponse(res);
}

export async function renderDeskPhoto(payload, signal = undefined) {
  const res = await fetch(resolveApiUrl('/api/desk-photo/render'), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
    signal,
  });
  return handleJsonResponse(res);
}

export async function exportJob(payload, signal = undefined) {
  const res = await fetch(resolveApiUrl('/api/export'), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
    signal,
  });
  if (!res.ok) {
    const text = await res.text();
    let detail = text;
    try {
      const parsed = JSON.parse(text);
      detail = parsed?.detail || text;
    } catch {
      // Keep raw text
    }
    throw new Error(detail || `Export failed with status ${res.status}`);
  }
  return res.blob();
}

export async function switchJobRealism(jobId, mode, filterPreset = 'original') {
  const res = await fetch(
    resolveApiUrl(
      `/api/jobs/${encodeURIComponent(jobId)}/realism?mode=${encodeURIComponent(mode)}&filter_preset=${encodeURIComponent(filterPreset)}`
    ),
    { method: 'POST' }
  );
  return handleJsonResponse(res);
}

export async function previewMathEquation(payload, signal = undefined) {
  const res = await fetch(resolveApiUrl('/api/math/preview'), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
    signal,
  });
  return handleJsonResponse(res);
}
