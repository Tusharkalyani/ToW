export const DEFAULT_DESK_PHOTO = {
  surface: 'study_desk_wood',
  posture: 'natural_wave',
  lighting: 'study_lamp',
  waviness: 0.55,
  camera_angle: 0.45,
  shadow_strength: 0.65,
  phone_shadow: false,
  camera_realism: 0.6,
  backside_ghosting: 0.35,
  seed: 42,
  apply_to_all_pages: true,
  unique_shot_per_page: true,
  ambient_details: 'none',
};

export const DEFAULT_PAPER_SETTINGS = {
  paper_type: 'three_hole_ruled',
  line_opacity: 1.0,
  show_paper_lines: true,
  line_spacing: 1.0,
  margin_left_mm: 27.5,
  margin_right_mm: 16.0,
  margin_top_mm: 24.0,
  margin_bottom_mm: 18.0,
  realism_mode: 'scanned',
  show_page_numbers: true,
};

export const DEFAULT_STYLE_SETTINGS = {
  ink_mode: 'sampled',
  ink_color: '#1a3a8a',
  font_size: 54,
  slant_override: null,
  stroke_thickness: 1.0,
  baseline_jitter: 0.45,
  line_drift: 0.38,
  kerning_jitter: 0.4,
  pressure_variance: 0.45,
  cursive_connect: 0.28,
  margin_realism: 0.5,
  seed: 42,
  engine: 'hybrid',
  use_dataset_variants: true,
  hebrew_rtl_auto: true,
};

export const DEFAULT_SCAN_FILTER = {
  preset: 'original',
  intensity: 1.0,
  contrast: 0.0,
  brightness: 0.0,
  sharpness: 0.0,
  shadow_cleanup: 0.0,
};

export const DEFAULT_HEADER_CONFIG = {
  enabled: false,
  scope: 'first_page_only',
  layout: 'academic_top_margin',
  fields: {
    title: '',
    student_name: '',
    registration_no: '',
    subject: '',
    date: '',
    custom_fields: [],
  },
  underline_title: true,
  page_number_style: 'bottom_right',
  page_number_format: 'page_n',
};

export const DEFAULT_GLOBAL_SETTINGS = {
  paper: DEFAULT_PAPER_SETTINGS,
  header: DEFAULT_HEADER_CONFIG,
  style: DEFAULT_STYLE_SETTINGS,
  filter: DEFAULT_SCAN_FILTER,
  desk_photo: DEFAULT_DESK_PHOTO,
};

export function isPlainObject(val) {
  return Boolean(val) && typeof val === 'object' && !Array.isArray(val);
}

export function cloneValue(val) {
  if (Array.isArray(val)) return val.map(cloneValue);
  if (isPlainObject(val)) {
    const out = {};
    for (const [k, v] of Object.entries(val)) {
      out[k] = cloneValue(v);
    }
    return out;
  }
  return val;
}

export function deepEqual(a, b) {
  if (Object.is(a, b)) return true;
  if (Array.isArray(a) && Array.isArray(b)) {
    if (a.length !== b.length) return false;
    for (let i = 0; i < a.length; i += 1) {
      if (!deepEqual(a[i], b[i])) return false;
    }
    return true;
  }
  if (isPlainObject(a) && isPlainObject(b)) {
    const ka = Object.keys(a);
    const kb = Object.keys(b);
    if (ka.length !== kb.length) return false;
    return ka.every((k) => Object.hasOwn(b, k) && deepEqual(a[k], b[k]));
  }
  return false;
}

export function deepMerge(base, override) {
  if (!isPlainObject(base)) {
    return override === undefined ? cloneValue(base) : cloneValue(override);
  }
  const out = cloneValue(base);
  if (!isPlainObject(override)) {
    return out;
  }
  for (const [key, val] of Object.entries(override)) {
    if (val === undefined) continue;
    if (isPlainObject(val) && isPlainObject(out[key])) {
      out[key] = deepMerge(out[key], val);
    } else {
      out[key] = cloneValue(val);
    }
  }
  return out;
}

export function effectivePageConfig(globalSettings, pageOverrides, pageIndex) {
  const ov = pageOverrides?.[pageIndex] || pageOverrides?.[String(pageIndex)];
  return deepMerge(globalSettings, ov);
}

export function diffObjectAgainstBase(base, next) {
  if (!isPlainObject(base) || !isPlainObject(next)) {
    return deepEqual(base, next) ? undefined : cloneValue(next);
  }
  const diff = {};
  const keys = new Set([...Object.keys(base), ...Object.keys(next)]);
  for (const key of keys) {
    const baseVal = base[key];
    const nextVal = next[key];
    if (nextVal === undefined) continue;
    if (isPlainObject(baseVal) && isPlainObject(nextVal)) {
      const subDiff = diffObjectAgainstBase(baseVal, nextVal);
      if (subDiff !== undefined && Object.keys(subDiff).length > 0) {
        diff[key] = subDiff;
      }
    } else if (!deepEqual(baseVal, nextVal)) {
      diff[key] = cloneValue(nextVal);
    }
  }
  return Object.keys(diff).length > 0 ? diff : undefined;
}

export function pruneOverridesAgainstGlobal(globalSettings, pageOverrides) {
  const nextMap = {};
  for (const [rawIdx, pageOv] of Object.entries(pageOverrides || {})) {
    if (!isPlainObject(pageOv)) continue;
    const prunedPage = {};
    for (const section of ['paper', 'header', 'style', 'filter', 'desk_photo']) {
      if (!isPlainObject(pageOv[section])) continue;
      const mergedSection = deepMerge(globalSettings[section], pageOv[section]);
      const diff = diffObjectAgainstBase(globalSettings[section], mergedSection);
      if (diff && Object.keys(diff).length > 0) {
        prunedPage[section] = diff;
      }
    }
    if (Object.keys(prunedPage).length > 0) {
      nextMap[Number(rawIdx)] = prunedPage;
    }
  }
  return nextMap;
}

export function updatePageSectionOverride(
  globalSettings,
  pageOverrides,
  pageIndex,
  section,
  nextSectionValue
) {
  const baseSection = globalSettings[section];
  const diff = diffObjectAgainstBase(baseSection, nextSectionValue);
  const nextOverrides = { ...pageOverrides };
  const currentPageOv = isPlainObject(nextOverrides[pageIndex])
    ? { ...nextOverrides[pageIndex] }
    : {};

  if (diff && Object.keys(diff).length > 0) {
    currentPageOv[section] = diff;
  } else {
    delete currentPageOv[section];
  }

  if (Object.keys(currentPageOv).length > 0) {
    nextOverrides[pageIndex] = currentPageOv;
  } else {
    delete nextOverrides[pageIndex];
  }
  return nextOverrides;
}

export function resetPageOverride(pageOverrides, pageIndex) {
  if (!pageOverrides?.[pageIndex]) return pageOverrides;
  const next = { ...pageOverrides };
  delete next[pageIndex];
  return next;
}

export function duplicatePageOverrideToNext(
  globalSettings,
  pageOverrides,
  fromPageIndex,
  pageCount
) {
  const targetIndex = fromPageIndex + 1;
  if (targetIndex < 0 || targetIndex >= pageCount) {
    return pageOverrides;
  }
  const sourceEffective = effectivePageConfig(globalSettings, pageOverrides, fromPageIndex);
  const diff = diffObjectAgainstBase(globalSettings, sourceEffective);
  const next = { ...pageOverrides };
  if (diff && Object.keys(diff).length > 0) {
    next[targetIndex] = diff;
  } else {
    delete next[targetIndex];
  }
  return next;
}

export function applyPageToGlobal(globalSettings, pageOverrides, pageIndex) {
  const nextGlobal = effectivePageConfig(globalSettings, pageOverrides, pageIndex);
  return {
    nextGlobal,
    nextOverrides: {},
  };
}

export function hasPageOverrides(pageOverrides, pageIndex) {
  const ov = pageOverrides?.[pageIndex];
  return Boolean(ov && Object.keys(ov).length > 0);
}

const SECTION_LABELS = {
  paper: 'Paper',
  header: 'Header',
  style: 'Style',
  filter: 'Filter',
  desk_photo: 'Desk',
};

export function getPageOverrideTags(pageOverrides, pageIndex) {
  const ov = pageOverrides?.[pageIndex];
  if (!ov) return [];
  return Object.keys(SECTION_LABELS)
    .filter((key) => isPlainObject(ov[key]) && Object.keys(ov[key]).length > 0)
    .map((key) => SECTION_LABELS[key]);
}

export function isFilterModified(flt) {
  if (!flt) return false;
  return (
    flt.preset !== 'original' ||
    Math.abs(flt.contrast ?? 0) > 0.01 ||
    Math.abs(flt.brightness ?? 0) > 0.01 ||
    (flt.sharpness ?? 0) > 0.01 ||
    (flt.shadow_cleanup ?? 0) > 0.01
  );
}

export function sanitizeHeaderForApi(headerCfg) {
  if (!headerCfg) return null;
  return {
    ...headerCfg,
    fields: {
      ...(headerCfg.fields || {}),
      custom_fields: (headerCfg.fields?.custom_fields || []).map(({ label, value }) => ({
        label: label || '',
        value: value || '',
      })),
    },
  };
}

export function serializeGlobalForApi(globalSettings) {
  const settings = {
    ...(globalSettings.paper || DEFAULT_PAPER_SETTINGS),
    ...(globalSettings.style || DEFAULT_STYLE_SETTINGS),
    desk_photo: globalSettings.desk_photo || DEFAULT_DESK_PHOTO,
  };
  return {
    settings,
    headerConfig: sanitizeHeaderForApi(globalSettings.header || DEFAULT_HEADER_CONFIG),
    filter: globalSettings.filter || DEFAULT_SCAN_FILTER,
  };
}

export function serializePageOverridesForApi(pageOverrides) {
  const out = {};
  for (const [rawIdx, pageOv] of Object.entries(pageOverrides || {})) {
    const idx = Number(rawIdx);
    if (!Number.isInteger(idx) || idx < 0 || !isPlainObject(pageOv)) continue;
    const entry = {};
    if (isPlainObject(pageOv.paper)) {
      Object.assign(entry, pageOv.paper);
    }
    if (isPlainObject(pageOv.style)) {
      Object.assign(entry, pageOv.style);
    }
    if (isPlainObject(pageOv.desk_photo) && Object.keys(pageOv.desk_photo).length > 0) {
      entry.desk_photo = cloneValue(pageOv.desk_photo);
    }
    if (isPlainObject(pageOv.filter) && Object.keys(pageOv.filter).length > 0) {
      entry.filter = cloneValue(pageOv.filter);
    }
    if (isPlainObject(pageOv.header) && Object.keys(pageOv.header).length > 0) {
      const hdr = cloneValue(pageOv.header);
      if (isPlainObject(hdr.fields) && Array.isArray(hdr.fields.custom_fields)) {
        hdr.fields.custom_fields = hdr.fields.custom_fields.map(({ label, value }) => ({
          label: label || '',
          value: value || '',
        }));
      }
      entry.header_config = hdr;
    }
    if (Object.keys(entry).length > 0) {
      out[idx] = entry;
    }
  }
  return Object.keys(out).length > 0 ? out : null;
}
