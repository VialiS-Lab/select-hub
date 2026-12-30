/*
 * VialiS Select — 데이터 분리형 큐레이션 사이트
 * - data/config.json : 브랜드·문구·카테고리·제휴사·공정위 문구·배너 설정
 * - data/products.json : 상품 목록 (여기에만 추가하면 카드가 늘어남)
 */
(function () {
  'use strict';

  var IN_APP_STORAGE_KEY = 'vialis-select.inapp-dismissed';
  var FALLBACK_PAGE_SIZE = 12;

  var state = {
    config: null,
    products: [],
    meta: {},
    tab: null,
    group: 'all',
    partner: 'all',
    query: '',
    sort: 'latest',
    view: 'list',
    shown: FALLBACK_PAGE_SIZE
  };

  var el = {};
  var searchTimer = null;

  document.addEventListener('DOMContentLoaded', init);

  function init() {
    cacheElements();
    el.loading.hidden = false;

    Promise.all([fetchJson('data/config.json'), fetchJson('data/products.json')])
      .then(function (results) {
        var rawConfig = results[0];
        var rawProducts = results[1];

        state.config = normalizeConfig(rawConfig);

        var list = Array.isArray(rawProducts) ? rawProducts : (rawProducts && rawProducts.products) || [];
        state.products = list
          .filter(function (item) { return item && typeof item === 'object'; })
          .map(function (item, index) {
            var copy = {};
            Object.keys(item).forEach(function (k) { copy[k] = item[k]; });
            copy.price = normalizePrice(item.price);
            normalizePriceTracking(copy, item);
            copy._order = index;
            return copy;
          });
        state.meta = Array.isArray(rawProducts) ? {} : (rawProducts || {});

        // URL 파라미터(?tab=travel&q=어댑터&partner=coupang&sort=price_asc)로 진입 상태 복원
        var params = readParams();
        var categoryIds = state.config.categories.map(function (c) { return c.id; });
        var partnerIds = state.config.partners.map(function (p) { return p.id; });
        var sortIds = state.config.sort.options.map(function (s) { return s.id; });

        state.tab = categoryIds.indexOf(params.get('tab')) >= 0 ? params.get('tab') : categoryIds[0];
        var subIds = subcategoriesOf(state.tab).map(function (s) { return s.id; });
        state.group = subIds.indexOf(params.get('group')) >= 0 ? params.get('group') : 'all';
        state.partner = partnerIds.indexOf(params.get('partner')) >= 0 ? params.get('partner') : 'all';
        state.query = (params.get('q') || '').slice(0, 80);
        state.sort = sortIds.indexOf(params.get('sort')) >= 0 ? params.get('sort') : (state.config.sort.default || 'latest');
        // 기본 보기 = 컴팩트 리스트(list). ?view=grid 로만 카드형 시작.
        state.view = params.get('view') === 'grid' ? 'grid' : 'list';
        state.shown = pageSize();

        applyConfig();
        renderTabs();
        renderGroupChips();
        renderChips();
        syncViewState();
        bindEvents();
        render();
        el.loading.hidden = true;
      })
      .catch(function (err) {
        el.loading.hidden = true;
        el.errorBox.hidden = false;
        el.errorDesc.textContent =
          '데이터 파일(data/config.json, data/products.json)을 읽지 못했습니다. ' +
          '파일을 직접 열었다면 python3 -m http.server 같은 로컬 서버로 열어 주세요. (' +
          (err && err.message ? err.message : 'unknown error') + ')';
      });
  }

  function fetchJson(path) {
    return fetch(path, { cache: 'no-store' }).then(function (res) {
      if (!res.ok) throw new Error(path + ' ' + res.status);
      return res.json();
    });
  }

  function cacheElements() {
    el.priceNotice = document.getElementById('price-notice');
    el.inapp = document.getElementById('inapp-banner');
    el.inappText = document.getElementById('inapp-text');
    el.inappClose = document.getElementById('inapp-close');
    el.brandName = document.getElementById('brand-name');
    el.brandSubtitle = document.getElementById('brand-subtitle');
    el.brandTagline = document.getElementById('brand-tagline');
    el.mailTop = document.getElementById('mail-top');
    el.mailTopLabel = document.getElementById('mail-top-label');
    el.disclosureTop = document.getElementById('disclosure-top');
    el.disclosureShort = document.getElementById('disclosure-short');
    el.disclosure = document.getElementById('disclosure');
    el.disclosureTitle = document.getElementById('disclosure-title');
    el.disclosureIntro = document.getElementById('disclosure-intro');
    el.disclosureList = document.getElementById('disclosure-list');
    el.banner = document.getElementById('banner');
    el.tabsWrap = document.getElementById('tabs-wrap');
    el.tabs = document.getElementById('tabs');
    el.subtabs = document.getElementById('subtabs');
    el.toolbar = document.getElementById('toolbar');
    el.searchInput = document.getElementById('search');
    el.searchClear = document.getElementById('search-clear');
    el.chips = document.getElementById('partner-chips');
    el.viewToggle = document.getElementById('view-toggle');
    el.resultCount = document.getElementById('result-count');
    el.sortSelect = document.getElementById('sort');
    el.previewNote = document.getElementById('preview-note');
    el.grid = document.getElementById('grid');
    el.loading = document.getElementById('loading');
    el.errorBox = document.getElementById('error-box');
    el.errorDesc = document.getElementById('error-desc');
    el.emptyBox = document.getElementById('empty-box');
    el.resetFilters = document.getElementById('reset-filters');
    el.moreBtn = document.getElementById('more-btn');
    el.footerBrand = document.getElementById('footer-brand');
    el.footerNote = document.getElementById('footer-note');
    el.footerCopy = document.getElementById('footer-copy');
    el.mailBottom = document.getElementById('mail-bottom');
  }

  function normalizeConfig(raw) {
    var c = raw && typeof raw === 'object' ? raw : {};
    var site = c.site || {};
    var brand = c.brand || {};
    var contact = c.contact || {};
    var disclosure = c.disclosure || {};
    var banner = c.banner || {};
    var footer = c.footer || {};
    var sort = c.sort || {};
    var pagination = c.pagination || {};

    var categories = Array.isArray(c.categories) && c.categories.length
      ? c.categories
      : [{ id: 'essentials', label: '생필품', default_icon: 'roll', tint: 'sage', subcategories: [] }];
    var partners = Array.isArray(c.partners) ? c.partners : [];
    var sortOptions = Array.isArray(sort.options) && sort.options.length
      ? sort.options
      : [
          { id: 'latest', label: '최신순' },
          { id: 'price_asc', label: '낮은 가격순' },
          { id: 'price_desc', label: '높은 가격순' }
        ];

    return {
      site: {
        lang: site.lang || 'ko',
        title: site.title || brand.name || 'Select Hub',
        description: site.description || brand.tagline || ''
      },
      brand: {
        name: brand.name || 'VialiS Select',
        subtitle: brand.subtitle || '',
        tagline: brand.tagline || '',
        preview_note: brand.preview_note || ''
      },
      contact: {
        email: contact.email || '',
        button_label: contact.button_label || '협업 문의',
        mail_subject: contact.mail_subject || ''
      },
      inapp_banner: {
        enabled: c.inapp_banner ? c.inapp_banner.enabled !== false : false,
        text: (c.inapp_banner && c.inapp_banner.text) || '',
        close_label: (c.inapp_banner && c.inapp_banner.close_label) || '안내 닫기'
      },
      disclosure: {
        enabled: disclosure.enabled !== false,
        short_text: disclosure.short_text || '',
        title: disclosure.title || '제휴 링크 안내',
        intro: disclosure.intro || '',
        items: Array.isArray(disclosure.items) ? disclosure.items : []
      },
      banner: {
        enabled: banner.enabled !== false,
        mode: banner.mode || 'empty',
        label: banner.label || '',
        headline: banner.headline || '',
        description: banner.description || '',
        cta_label: banner.cta_label || '문의',
        mail_subject: banner.mail_subject || contact.mail_subject || '',
        image: banner.image || null,
        url: banner.url || null,
        alt: banner.alt || null
      },
      price_notice: {
        text: (c.price_notice && c.price_notice.text) || ''
      },
      price_labels: normalizePriceLabels(c.price_labels),
      categories: categories.map(function (cat) {
        var subs = Array.isArray(cat.subcategories) ? cat.subcategories : [];
        return {
          id: String(cat.id || ''),
          label: cat.label || String(cat.id || ''),
          default_icon: sanitizeIcon(cat.default_icon) || 'box',
          tint: /^[a-z0-9_-]+$/i.test(String(cat.tint || '')) ? cat.tint : 'sage',
          subcategories: subs.filter(function (s) { return s && typeof s === 'object' && s.id; }).map(function (s) {
            return {
              id: String(s.id || ''),
              label: s.label || String(s.id || '')
            };
          })
        };
      }),
      partners: partners.map(function (p) {
        return {
          id: String(p.id || ''),
          label: p.label || String(p.id || ''),
          tone: /^[a-z0-9_-]+$/i.test(String(p.tone || '')) ? p.tone : String(p.id || '')
        };
      }),
      status_labels: c.status_labels || { draft: '준비중', active: '판매중' },
      sort: {
        default: sort.default || sortOptions[0].id,
        options: sortOptions
      },
      pagination: {
        page_size: Math.max(1, Math.min(60, Number(pagination.page_size) || FALLBACK_PAGE_SIZE))
      },
      footer: {
        note: footer.note || '',
        copyright: footer.copyright || ''
      }
    };
  }

  function normalizePrice(value) {
    if (typeof value === 'number' && isFinite(value) && value >= 0) return Math.round(value);
    if (typeof value === 'string' && /^\d+$/.test(value.trim())) return Number(value.trim());
    return null;
  }

  function normalizePriceLabels(raw) {
    var src = raw && typeof raw === 'object' ? raw : {};
    return {
      sample: src.sample || '예시·제휴 승인 전',
      sample_active: src.sample_active || '예시 가격·미확인',
      sample_note: src.sample_note || '기준일 미확인',
      pending: src.pending || '추적 준비',
      down: src.down || '▼ 하락',
      up: src.up || '▲ 상승',
      flat: src.flat || '유지',
      checked_prefix: src.checked_prefix || '기준일',
      unchecked: src.unchecked || '기준일 미확인',
      history: src.history || '가격 이력'
    };
  }

  var DATE_RE = /^\d{4}-\d{2}-\d{2}$/;

  function validDate(value) {
    if (typeof value !== 'string') return null;
    var s = value.trim();
    if (!DATE_RE.test(s)) return null;
    var d = new Date(s + 'T00:00:00Z');
    if (isNaN(d.getTime())) return null;
    // 2026-02-31 처럼 존재하지 않는 날짜는 Date가 다음 달로 넘기므로 역변환으로 걸러낸다.
    return d.toISOString().slice(0, 10) === s ? s : null;
  }

  /* ---------- 가격 추적(미니 폴센트 1단계) ---------- */

  function normalizePriceHistory(value) {
    if (!Array.isArray(value)) return [];
    var byDate = {};
    for (var i = 0; i < value.length; i++) {
      var entry = value[i];
      if (!entry || typeof entry !== 'object') continue;
      var date = validDate(entry.date);
      var price = normalizePrice(entry.price);
      if (date && price !== null) byDate[date] = price;
    }
    return Object.keys(byDate).sort().map(function (date) {
      return { date: date, price: byDate[date] };
    });
  }

  function computeTrend(history) {
    if (!history || history.length < 2) return { trend: 'none', pct: null };
    var prev = history[history.length - 2].price;
    var last = history[history.length - 1].price;
    if (last < prev) return { trend: 'down', pct: prev > 0 ? ((prev - last) / prev) * 100 : null };
    if (last > prev) return { trend: 'up', pct: prev > 0 ? ((last - prev) / prev) * 100 : null };
    return { trend: 'flat', pct: 0 };
  }

  function normalizePriceTracking(product, raw) {
    var history = normalizePriceHistory(raw.price_history);
    product.price_history = history;
    product.price_status = raw.price_status === 'verified' ? 'verified' : (raw.price_status === 'sample' ? 'sample' : null);
    product.checked_at = validDate(raw.checked_at);
    product.price_note = typeof raw.price_note === 'string' && raw.price_note.trim() ? raw.price_note.trim() : null;
    var computed = computeTrend(history);
    // price_history가 2건 이상이면 저장값과 무관하게 이력에서 자동 계산한 값을 쓴다.
    product.price_trend = computed.trend;
    product.price_pct = computed.pct;
  }

  function priceStateFor(product) {
    var history = product.price_history || [];
    var isSample = product.status !== 'active' || product.price_status === 'sample';
    var tracked = !isSample && history.length >= 2;
    return { history: history, isSample: isSample, tracked: tracked };
  }

  function sanitizeIcon(name) {
    var s = String(name || '').trim();
    return /^[a-z0-9_-]+$/i.test(s) ? s : '';
  }

  function pageSize() {
    return state.config.pagination.page_size;
  }

  function categoryFor(id) {
    var list = state.config.categories;
    for (var i = 0; i < list.length; i++) if (list[i].id === id) return list[i];
    return list[0];
  }

  function partnerFor(id) {
    var list = state.config.partners;
    for (var i = 0; i < list.length; i++) if (list[i].id === id) return list[i];
    return null;
  }

  function subcategoriesOf(categoryId) {
    var cat = categoryFor(categoryId);
    return cat && Array.isArray(cat.subcategories) ? cat.subcategories : [];
  }

  function subcategoryFor(categoryId, groupId) {
    var list = subcategoriesOf(categoryId);
    for (var i = 0; i < list.length; i++) if (list[i].id === groupId) return list[i];
    return null;
  }

  function mailLink(subject) {
    var email = state.config.contact.email || '';
    var q = subject ? '?subject=' + encodeURIComponent(subject) : '';
    return 'mailto:' + email + q;
  }

  function isOpenable(product) {
    return product.status === 'active' && typeof product.url === 'string' && /^https?:\/\//i.test(product.url);
  }

  /* ---------- 설정 반영 ---------- */

  function applyConfig() {
    var cfg = state.config;

    document.documentElement.lang = cfg.site.lang;
    document.title = cfg.site.title;

    var metaDesc = document.querySelector('meta[name="description"]');
    if (metaDesc) metaDesc.setAttribute('content', cfg.site.description);

    el.brandName.textContent = cfg.brand.name;
    el.brandSubtitle.textContent = cfg.brand.subtitle;
    el.brandTagline.textContent = cfg.brand.tagline;

    el.mailTopLabel.textContent = cfg.contact.button_label;
    el.mailTop.href = mailLink(cfg.contact.mail_subject);
    el.mailBottom.textContent = cfg.contact.email;
    el.mailBottom.href = mailLink(cfg.contact.mail_subject);

    // 인앱 브라우저 우회 안내
    if (cfg.inapp_banner.enabled && cfg.inapp_banner.text && !isInAppDismissed()) {
      el.inappText.textContent = cfg.inapp_banner.text;
      el.inappClose.setAttribute('aria-label', cfg.inapp_banner.close_label);
      el.inapp.hidden = false;
    } else {
      el.inapp.hidden = true;
    }

    // 공정위 대가성 문구 — 상단 슬림 띠(짧은 고지) + 하단 상세(3사 전문)
    if (cfg.disclosure.enabled && cfg.disclosure.short_text) {
      el.disclosureShort.textContent = cfg.disclosure.short_text;
      el.disclosureTop.hidden = false;
    } else {
      el.disclosureTop.hidden = true;
    }

    if (cfg.disclosure.enabled && (cfg.disclosure.intro || cfg.disclosure.items.length)) {
      el.disclosure.hidden = false;
      el.disclosureTitle.textContent = cfg.disclosure.title;
      el.disclosureIntro.textContent = cfg.disclosure.intro;
      el.disclosureList.innerHTML = cfg.disclosure.items.map(function (item) {
        return '<li><span class="disclosure-partner">' + escapeHtml(item.label || '') + '</span>' +
          '<span class="disclosure-text">' + escapeHtml(item.text || '') + '</span></li>';
      }).join('');
    } else {
      el.disclosure.hidden = true;
    }

    renderBanner();

    // 가격·재고 기준 안내
    if (el.priceNotice) {
      if (cfg.price_notice.text) {
        el.priceNotice.hidden = false;
        el.priceNotice.textContent = cfg.price_notice.text;
      } else {
        el.priceNotice.hidden = true;
      }
    }

    // 미리보기 안내
    if (cfg.brand.preview_note) {
      el.previewNote.hidden = false;
      el.previewNote.textContent = cfg.brand.preview_note;
    } else {
      el.previewNote.hidden = true;
    }

    // 정렬 옵션
    el.sortSelect.innerHTML = cfg.sort.options.map(function (opt) {
      return '<option value="' + escapeHtml(opt.id) + '">' + escapeHtml(opt.label) + '</option>';
    }).join('');
    el.sortSelect.value = state.sort;

    // 검색어 복원
    el.searchInput.value = state.query;
    el.searchClear.hidden = state.query === '';

    el.footerBrand.textContent = cfg.brand.name;
    el.footerNote.textContent = cfg.footer.note;
    el.footerCopy.textContent = cfg.footer.copyright;
  }

  function renderBanner() {
    var banner = state.config.banner;
    var isActive = banner.enabled && banner.mode === 'active' && banner.image &&
      typeof banner.url === 'string' && /^https?:\/\//i.test(banner.url);

    // 빈 슬롯(mode: "empty")은 자리도 만들지 않고 완전히 숨긴다.
    if (!isActive) {
      el.banner.hidden = true;
      el.banner.classList.remove('is-active');
      el.banner.innerHTML = '';
      return;
    }

    el.banner.hidden = false;
    el.banner.classList.add('is-active');
    el.banner.innerHTML =
      '<a class="banner-link" href="' + escapeHtml(banner.url) + '" target="_blank" rel="noopener noreferrer sponsored">' +
      '<img src="' + escapeHtml(banner.image) + '" alt="' + escapeHtml(banner.alt || banner.headline || '배너') + '" loading="lazy">' +
      '</a>';
  }

  /* ---------- 탭·칩 ---------- */

  function renderTabs() {
    el.tabs.innerHTML = state.config.categories.map(function (cat) {
      var count = state.products.filter(function (p) { return p.category === cat.id; }).length;
      return '<button type="button" class="tab" role="tab" id="tab-' + escapeHtml(cat.id) + '"' +
        ' data-category="' + escapeHtml(cat.id) + '" aria-controls="grid" aria-selected="false" tabindex="-1">' +
        '<span class="tab-label">' + escapeHtml(cat.label) + '</span>' +
        '<span class="tab-count">' + count + '</span>' +
        '</button>';
    }).join('');
  }

  function renderGroupChips() {
    if (!el.subtabs) return;
    var subs = subcategoriesOf(state.tab);
    if (!subs.length) {
      el.subtabs.innerHTML = '';
      el.subtabs.hidden = true;
      return;
    }
    var tabProducts = state.products.filter(function (p) { return p.category === state.tab; });
    var html = '<button type="button" class="subchip" data-group="all" aria-pressed="' + (state.group === 'all' ? 'true' : 'false') + '">' +
      '전체 <span class="subchip-count">' + tabProducts.length + '</span></button>';
    html += subs.map(function (sub) {
      var n = tabProducts.filter(function (p) { return p.group === sub.id; }).length;
      return '<button type="button" class="subchip" data-group="' + escapeHtml(sub.id) + '" aria-pressed="' + (state.group === sub.id ? 'true' : 'false') + '">' +
        escapeHtml(sub.label) + ' <span class="subchip-count">' + n + '</span></button>';
    }).join('');
    el.subtabs.hidden = false;
    el.subtabs.innerHTML = html;
  }

  function syncGroupState() {
    if (!el.subtabs) return;
    var btns = el.subtabs.querySelectorAll('.subchip');
    for (var i = 0; i < btns.length; i++) {
      btns[i].setAttribute('aria-pressed', btns[i].dataset.group === state.group ? 'true' : 'false');
    }
  }

  function renderChips() {
    var chips = [{ id: 'all', label: '전체', tone: '' }].concat(state.config.partners);
    el.chips.innerHTML = chips.map(function (p) {
      var dot = p.tone ? '<span class="dot dot--' + escapeHtml(p.tone) + '" aria-hidden="true"></span>' : '';
      return '<button type="button" class="chip" data-partner="' + escapeHtml(p.id) + '" aria-pressed="false">' +
        dot + escapeHtml(p.label) + '</button>';
    }).join('');
  }

  /* ---------- 필터·정렬 ---------- */

  function getFilteredSorted() {
    var tokens = state.query.trim().toLowerCase().split(/\s+/).filter(Boolean);
    var list = state.products.filter(function (p) { return p.category === state.tab; });

    if (state.group !== 'all') {
      list = list.filter(function (p) { return p.group === state.group; });
    }

    if (state.partner !== 'all') {
      list = list.filter(function (p) { return p.partner === state.partner; });
    }

    if (tokens.length) {
      list = list.filter(function (p) {
        var partner = partnerFor(p.partner);
        var sub = subcategoryFor(p.category, p.group);
        var haystack = [
          p.name || '',
          p.reason || '',
          Array.isArray(p.tags) ? p.tags.join(' ') : '',
          partner ? partner.label : '',
          sub ? sub.label : ''
        ].join(' ').toLowerCase();
        return tokens.every(function (t) { return haystack.indexOf(t) >= 0; });
      });
    }

    return list.slice().sort(function (a, b) { return compareProducts(a, b, state.sort); });
  }

  function compareProducts(a, b, dir) {
    if (dir === 'price_asc' || dir === 'price_desc') {
      var pa = a.price;
      var pb = b.price;
      if (pa === null && pb !== null) return 1;
      if (pa !== null && pb === null) return -1;
      if (pa !== null && pb !== null && pa !== pb) {
        return dir === 'price_asc' ? pa - pb : pb - pa;
      }
      return compareLatest(a, b);
    }
    return compareLatest(a, b);
  }

  function compareLatest(a, b) {
    var da = String(a.added_at || '');
    var db = String(b.added_at || '');
    if (da !== db) return da < db ? 1 : -1;
    return (a._order || 0) - (b._order || 0);
  }

  /* ---------- 렌더 ---------- */

  function render() {
    var items = getFilteredSorted();

    syncTabState();
    syncGroupState();
    syncChipState();
    syncViewState();
    el.sortSelect.value = state.sort;

    el.resultCount.innerHTML = '총 <strong>' + items.length + '</strong>개 상품';

    var visible = items.slice(0, state.shown);
    var grouped = state.sort === 'latest' && subcategoriesOf(state.tab).length > 0;
    el.grid.classList.toggle('is-grouped', grouped);
    el.grid.innerHTML = grouped ? groupedHtml(visible) : visible.map(cardHtml).join('');

    var isEmpty = items.length === 0;
    el.grid.hidden = isEmpty;
    el.emptyBox.hidden = !isEmpty;

    var remaining = items.length - visible.length;
    if (remaining > 0) {
      el.moreBtn.hidden = false;
      el.moreBtn.innerHTML = '더 보기 <span>' + remaining + '개 남음</span>';
    } else {
      el.moreBtn.hidden = true;
    }
  }

  // 기본(최신순) 보기: 현재 탭의 상품을 소분류(group) 섹션 헤더 아래로 묶어 표시한다.
  // 검색·제휴사 필터·소분류 칩으로 결과가 줄면 매칭되는 섹션만 남고 빈 섹션은 그리지 않는다.
  function groupedHtml(items) {
    var subs = subcategoriesOf(state.tab);
    var byGroup = {};
    items.forEach(function (p) {
      var key = p.group || '';
      if (!byGroup[key]) byGroup[key] = [];
      byGroup[key].push(p);
    });
    var html = '';
    subs.forEach(function (sub) {
      var list = byGroup[sub.id];
      if (!list || !list.length) return;
      html += '<section class="group" data-group="' + escapeHtml(sub.id) + '">' +
        '<header class="group-head"><h2 class="group-title">' + escapeHtml(sub.label) + '</h2>' +
        '<span class="group-count">' + list.length + '</span></header>' +
        list.map(cardHtml).join('') +
      '</section>';
      delete byGroup[sub.id];
    });
    // 설정에 없는 소분류가 들어온 경우에도 상품을 숨기지 않고 마지막에 모아 보여준다.
    Object.keys(byGroup).forEach(function (key) {
      var list = byGroup[key];
      if (!list || !list.length) return;
      html += '<section class="group" data-group="' + escapeHtml(key) + '">' +
        '<header class="group-head"><h2 class="group-title">' + escapeHtml(key || '기타') + '</h2>' +
        '<span class="group-count">' + list.length + '</span></header>' +
        list.map(cardHtml).join('') +
      '</section>';
    });
    return html;
  }

  function syncTabState() {
    var tabs = el.tabs.querySelectorAll('.tab');
    for (var i = 0; i < tabs.length; i++) {
      var active = tabs[i].dataset.category === state.tab;
      tabs[i].setAttribute('aria-selected', active ? 'true' : 'false');
      tabs[i].tabIndex = active ? 0 : -1;
    }
  }

  function syncChipState() {
    var chips = el.chips.querySelectorAll('.chip');
    for (var i = 0; i < chips.length; i++) {
      chips[i].setAttribute('aria-pressed', chips[i].dataset.partner === state.partner ? 'true' : 'false');
    }
  }

  function syncViewState() {
    if (el.grid) {
      el.grid.classList.toggle('is-list', state.view === 'list');
      el.grid.setAttribute('data-view', state.view);
    }
    if (!el.viewToggle) return;
    var buttons = el.viewToggle.querySelectorAll('.view-btn');
    for (var i = 0; i < buttons.length; i++) {
      buttons[i].setAttribute('aria-pressed', buttons[i].dataset.view === state.view ? 'true' : 'false');
    }
  }

  function cardHtml(product) {
    var cat = categoryFor(product.category);
    var partner = partnerFor(product.partner);
    var openable = isOpenable(product);
    var icon = sanitizeIcon(product.icon) || cat.default_icon;
    var fallbackIcon = cat.default_icon;
    var statusLabel = (state.config.status_labels && state.config.status_labels[product.status]) || (openable ? '판매중' : '준비중');
    var partnerLabel = partner ? partner.label : String(product.partner || '');
    var tone = partner ? partner.tone : 'plain';

    var thumb =
      '<div class="thumb">' +
        '<img class="thumb-icon" src="assets/icons/' + icon + '.svg" alt="" loading="lazy" ' +
          'onerror="this.onerror=null;this.src=\'assets/icons/' + fallbackIcon + '.svg\'">' +
        '<span class="badge badge--' + escapeHtml(tone) + '"><span class="dot dot--' + escapeHtml(tone) + '" aria-hidden="true"></span>' + escapeHtml(partnerLabel) + '</span>' +
        (openable ? '' : '<span class="chip-status">' + escapeHtml(statusLabel) + '</span>') +
      '</div>';

    var tracking = priceStateFor(product);
    var shownPrice = tracking.tracked ? tracking.history[tracking.history.length - 1].price : product.price;
    var priceHtml;
    if (typeof shownPrice === 'number') {
      priceHtml = '<p class="price"><strong class="price-value">' + formatPrice(shownPrice) + '</strong>' + trendBadgeHtml(product, tracking) + '</p>';
    } else {
      priceHtml = '<p class="price"><strong class="price-value price-tbd">가격 확인 중</strong>' + trendBadgeHtml(product, tracking) + '</p>';
    }

    var trackHtml = priceTrackHtml(product, tracking);

    var reasonHtml = product.reason
      ? '<p class="card-reason">' + escapeHtml(product.reason) + '</p>'
      : '';

    var detailsHtml = priceDetailsHtml(product, tracking);

    var actionHtml = openable
      ? '<div class="card-foot"><a class="card-btn" href="' + escapeHtml(product.url) + '" target="_blank" rel="noopener noreferrer sponsored" aria-label="상품 보기"><span class="btn-label">상품 보기</span> <span class="btn-arrow" aria-hidden="true">↗</span></a></div>'
      : '';

    var rowStatusHtml = openable ? '' : '<span class="row-status">' + escapeHtml(statusLabel) + '</span>';

    return '<article class="card' + (openable ? '' : ' is-draft') + '" data-id="' + escapeHtml(product.id || '') + '">' +
      thumb +
      '<div class="card-body">' +
        rowStatusHtml +
        '<p class="card-kicker">' + escapeHtml(cat.label) + '</p>' +
        '<h3 class="card-name">' + escapeHtml(product.name || '') + '</h3>' +
        priceHtml +
        reasonHtml +
        trackHtml +
        detailsHtml +
        actionHtml +
      '</div>' +
    '</article>';
  }

  function trendBadgeHtml(product, tracking) {
    var labels = state.config.price_labels;
    if (tracking.tracked) {
      var trend = product.price_trend;
      if (trend === 'down' || trend === 'up') {
        var pct = product.price_pct === null || product.price_pct === undefined ? '' : ' ' + formatPct(product.price_pct);
        return '<span class="trend trend--' + trend + '">' + escapeHtml(labels[trend] + pct) + '</span>';
      }
      return '<span class="trend trend--flat">' + escapeHtml(labels.flat) + '</span>';
    }
    if (tracking.isSample) {
      var sampleLabel = product.status === 'active' ? labels.sample_active : labels.sample;
      return '<span class="trend trend--sample">' + escapeHtml(sampleLabel) + '</span>';
    }
    return '<span class="trend trend--pending">' + escapeHtml(labels.pending) + '</span>';
  }

  function priceTrackHtml(product, tracking) {
    var labels = state.config.price_labels;
    var stateName, spark, caption;
    if (tracking.tracked) {
      stateName = 'tracked';
      spark = sparklineSvg(tracking.history, product.price_trend);
      caption = labels.checked_prefix + ' ' + (product.checked_at || tracking.history[tracking.history.length - 1].date);
    } else if (tracking.isSample) {
      stateName = 'sample';
      spark = emptySparkSvg();
      caption = labels.sample_note;
    } else {
      stateName = 'pending';
      spark = emptySparkSvg();
      caption = product.checked_at ? (labels.checked_prefix + ' ' + product.checked_at) : labels.unchecked;
    }
    return '<div class="price-track price-track--' + stateName + '" data-price-state="' + stateName + '">' +
      spark +
      '<p class="price-caption">' + escapeHtml(caption) + '</p>' +
    '</div>';
  }

  /* ---------- 요일 계산 (UTC 밀림 방지: 로컬 자정 기준) ---------- */

  var WEEKDAY_KO = ['일', '월', '화', '수', '목', '금', '토'];

  function weekdayKo(dateStr) {
    var s = String(dateStr || '');
    if (!DATE_RE.test(s)) return '';
    // 'T00:00:00'(Z 없음) = 로컬 자정. UTC로 해석하면 시간대에 따라 하루가 밀린다.
    var d = new Date(s + 'T00:00:00');
    if (isNaN(d.getTime())) return '';
    return WEEKDAY_KO[d.getDay()] || '';
  }

  function shortDate(dateStr) {
    var m = /^\d{4}-(\d{2})-(\d{2})$/.exec(String(dateStr || ''));
    return m ? m[1] + '/' + m[2] : String(dateStr || '');
  }

  function dateWithWeekday(dateStr) {
    var w = weekdayKo(dateStr);
    return w ? dateStr + '(' + w + ')' : String(dateStr);
  }

  /* ---------- 가격 그래프 (점+선+면적, 하단 날짜·요일 축) ---------- */

  function chartGeometry(history, width, padX, top, bottom) {
    var prices = history.map(function (h) { return h.price; });
    var min = Math.min.apply(null, prices);
    var max = Math.max.apply(null, prices);
    var flat = max === min;
    var span = max - min;
    var n = history.length;
    var step = n > 1 ? (width - padX * 2) / (n - 1) : 0;
    return history.map(function (h, i) {
      var x = n > 1 ? padX + i * step : width / 2;
      var y = flat ? (top + bottom) / 2 : bottom - ((h.price - min) / span) * (bottom - top);
      return { x: Math.round(x * 100) / 100, y: Math.round(y * 100) / 100 };
    });
  }

  function chartDotsSvg(points) {
    return points.map(function (p, i) {
      var last = i === points.length - 1;
      return '<circle class="spark-dot' + (last ? ' spark-dot--last' : '') + '" cx="' + p.x + '" cy="' + p.y + '" r="' +
        (last ? 3.6 : 2.6) + '"></circle>';
    }).join('');
  }

  // 카드 인라인 그래프: 지점이 5개 이하면 전부, 6개 이상은 시작·중간·끝만 라벨 표시(겹침 방지)
  function axisLabelIndexes(n) {
    if (n <= 5) {
      var all = [];
      for (var i = 0; i < n; i++) all.push(i);
      return all;
    }
    var mid = Math.round((n - 1) / 2);
    var picked = [0];
    if (mid > 0 && mid < n - 1) picked.push(mid);
    picked.push(n - 1);
    return picked;
  }

  function sparklineSvg(history, trend) {
    var W = 160, H = 60, PAD_X = 14, TOP = 6, BOTTOM = 32, BASE = 34;
    var pts = chartGeometry(history, W, PAD_X, TOP, BOTTOM);
    var line = pts.map(function (p) { return p.x + ',' + p.y; }).join(' ');
    var area = pts[0].x + ',' + BASE + ' ' + line + ' ' + pts[pts.length - 1].x + ',' + BASE;
    var label = '가격 추이 ' + history.length + '건: ' + history.map(function (h) {
      return dateWithWeekday(h.date) + ' ' + formatPrice(h.price);
    }).join(' → ');
    var picked = axisLabelIndexes(history.length);
    var labels = history.map(function (h, i) {
      if (picked.indexOf(i) < 0) return '';
      var p = pts[i];
      return '<text class="spark-label spark-label--date" x="' + p.x + '" y="46" text-anchor="middle">' + escapeHtml(shortDate(h.date)) + '</text>' +
        '<text class="spark-label spark-label--dow" x="' + p.x + '" y="56.5" text-anchor="middle">' + escapeHtml('(' + weekdayKo(h.date) + ')') + '</text>';
    }).join('');
    return '<svg class="spark spark--data spark--' + escapeHtml(trend) + '" viewBox="0 0 ' + W + ' ' + H + '" ' +
      'role="img" aria-label="' + escapeHtml(label) + '" data-points="' + history.length + '">' +
      '<line class="spark-base" x1="' + PAD_X + '" y1="' + BASE + '" x2="' + (W - PAD_X) + '" y2="' + BASE + '" vector-effect="non-scaling-stroke"></line>' +
      '<polygon class="spark-area" points="' + area + '"></polygon>' +
      '<polyline class="spark-line" points="' + line + '" vector-effect="non-scaling-stroke"></polyline>' +
      chartDotsSvg(pts) + labels +
    '</svg>';
  }

  function estimateTextWidth(text, fontSize) {
    var w = 0;
    for (var i = 0; i < text.length; i++) {
      w += (text.charCodeAt(i) >= 0x1100 ? 1.0 : 0.62) * fontSize;
    }
    return w;
  }

  // 펼침(details) 안 확장 그래프: 모든 지점에 전체 날짜+요일 라벨을 겹치지 않게 여러 줄(R행 번갈아)로 배치
  function expandedChartSvg(history, trend) {
    var W = 160, PAD_X = 34, TOP = 6, BOTTOM = 30, BASE = 32.5, FONT = 7.4, ROW_H = 10, GAP = 5;
    var n = history.length;
    var pts = chartGeometry(history, W, PAD_X, TOP, BOTTOM);
    var line = pts.map(function (p) { return p.x + ',' + p.y; }).join(' ');
    var area = pts[0].x + ',' + BASE + ' ' + line + ' ' + pts[n - 1].x + ',' + BASE;
    var widest = 0;
    history.forEach(function (h) {
      widest = Math.max(widest, estimateTextWidth(dateWithWeekday(h.date), FONT) + GAP);
    });
    var step = n > 1 ? (W - PAD_X * 2) / (n - 1) : W;
    var rows = 1;
    while (rows < n && step * rows < widest) rows++;
    var H = Math.ceil(BASE + 11 + (rows - 1) * ROW_H + 5);
    var label = '가격 이력 그래프 ' + n + '건: ' + history.map(function (h) {
      return dateWithWeekday(h.date) + ' ' + formatPrice(h.price);
    }).join(' → ');
    var labels = history.map(function (h, i) {
      var row = i % rows;
      return '<text class="spark-label spark-label--full" x="' + pts[i].x + '" y="' + (BASE + 11 + row * ROW_H) + '" text-anchor="middle">' +
        escapeHtml(dateWithWeekday(h.date)) + '</text>';
    }).join('');
    return '<svg class="spark spark--data spark--expanded spark--' + escapeHtml(trend) + '" viewBox="0 0 ' + W + ' ' + H + '" ' +
      'role="img" aria-label="' + escapeHtml(label) + '" data-points="' + n + '" data-rows="' + rows + '">' +
      '<line class="spark-base" x1="' + PAD_X + '" y1="' + BASE + '" x2="' + (W - PAD_X) + '" y2="' + BASE + '" vector-effect="non-scaling-stroke"></line>' +
      '<polygon class="spark-area" points="' + area + '"></polygon>' +
      '<polyline class="spark-line" points="' + line + '" vector-effect="non-scaling-stroke"></polyline>' +
      chartDotsSvg(pts) + labels +
    '</svg>';
  }

  function emptySparkSvg() {
    return '<svg class="spark spark--empty" viewBox="0 0 120 28" preserveAspectRatio="none" aria-hidden="true">' +
      '<line x1="2" y1="14" x2="118" y2="14"></line>' +
    '</svg>';
  }

  function priceDetailsHtml(product, tracking) {
    var history = tracking.history;
    if (!history.length) return '';
    var labels = state.config.price_labels;
    var rows = history.slice().reverse().map(function (h) {
      return '<li><span class="ph-date">' + escapeHtml(dateWithWeekday(h.date)) + '</span>' +
        '<span class="ph-price">' + formatPrice(h.price) + '</span></li>';
    }).join('');
    var graph = tracking.tracked ? '<div class="ph-chart">' + expandedChartSvg(history, product.price_trend) + '</div>' : '';
    var note = product.price_note ? '<p class="ph-note">' + escapeHtml(product.price_note) + '</p>' : '';
    return '<details class="price-history">' +
      '<summary>' + escapeHtml(labels.history) + ' <span class="ph-count">' + history.length + '건</span></summary>' +
      graph + '<ul>' + rows + '</ul>' + note +
    '</details>';
  }

  function formatPct(pct) {
    return (Math.round(pct * 10) / 10).toFixed(1) + '%';
  }

  function formatPrice(value) {
    return value.toLocaleString('ko-KR') + '원';
  }

  /* ---------- 이벤트 ---------- */

  function bindEvents() {
    el.inappClose.addEventListener('click', function () {
      el.inapp.hidden = true;
      try { localStorage.setItem(IN_APP_STORAGE_KEY, '1'); } catch (_) { /* noop */ }
    });

    el.tabs.addEventListener('click', function (event) {
      var btn = event.target.closest('.tab');
      if (!btn || !btn.dataset.category) return;
      setTab(btn.dataset.category);
    });

    el.tabs.addEventListener('keydown', function (event) {
      if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return;
      var tabs = Array.prototype.slice.call(el.tabs.querySelectorAll('.tab'));
      var current = tabs.indexOf(document.activeElement);
      if (current < 0) return;
      event.preventDefault();
      var next = (current + (event.key === 'ArrowRight' ? 1 : tabs.length - 1)) % tabs.length;
      tabs[next].focus();
      setTab(tabs[next].dataset.category);
    });

    if (el.subtabs) {
      el.subtabs.addEventListener('click', function (event) {
        var btn = event.target.closest('.subchip');
        if (!btn || !btn.dataset.group) return;
        setGroup(btn.dataset.group);
      });
    }

    el.chips.addEventListener('click', function (event) {
      var chip = event.target.closest('.chip');
      if (!chip || !chip.dataset.partner) return;
      if (state.partner === chip.dataset.partner) return;
      state.partner = chip.dataset.partner;
      state.shown = pageSize();
      updateUrl();
      render();
      scrollToResults();
    });

    el.searchInput.addEventListener('input', function () {
      el.searchClear.hidden = el.searchInput.value === '';
      window.clearTimeout(searchTimer);
      searchTimer = window.setTimeout(function () {
        setQuery(el.searchInput.value);
      }, 140);
    });

    el.searchInput.addEventListener('keydown', function (event) {
      if (event.key === 'Escape' && el.searchInput.value) {
        event.preventDefault();
        clearSearch();
      }
    });

    el.searchClear.addEventListener('click', clearSearch);

    el.sortSelect.addEventListener('change', function () {
      state.sort = el.sortSelect.value;
      state.shown = pageSize();
      updateUrl();
      render();
    });

    if (el.viewToggle) {
      el.viewToggle.addEventListener('click', function (event) {
        var btn = event.target.closest('.view-btn');
        if (!btn || !btn.dataset.view) return;
        if (state.view === btn.dataset.view) return;
        state.view = btn.dataset.view === 'grid' ? 'grid' : 'list';
        updateUrl();
        render();
      });
    }

    el.moreBtn.addEventListener('click', function () {
      state.shown += pageSize();
      render();
    });

    el.resetFilters.addEventListener('click', function () {
      state.query = '';
      state.partner = 'all';
      state.group = 'all';
      state.shown = pageSize();
      el.searchInput.value = '';
      el.searchClear.hidden = true;
      updateUrl();
      render();
    });
  }

  function setTab(categoryId) {
    if (!categoryId || categoryId === state.tab) return;
    state.tab = categoryId;
    state.group = 'all';
    state.shown = pageSize();
    renderGroupChips();
    updateUrl();
    render();
    scrollToResults();
  }

  function setGroup(groupId) {
    if (!groupId || groupId === state.group) return;
    if (groupId !== 'all' && !subcategoryFor(state.tab, groupId)) return;
    state.group = groupId;
    state.shown = pageSize();
    updateUrl();
    render();
    scrollToResults();
  }

  function setQuery(value) {
    var next = value.slice(0, 80);
    if (next.trim() === state.query.trim()) return;
    state.query = next;
    state.shown = pageSize();
    updateUrl();
    render();
  }

  function clearSearch() {
    window.clearTimeout(searchTimer);
    el.searchInput.value = '';
    el.searchClear.hidden = true;
    state.query = '';
    state.shown = pageSize();
    updateUrl();
    render();
    el.searchInput.focus();
  }

  function scrollToResults() {
    var stickyHeight = el.tabsWrap ? el.tabsWrap.offsetHeight : 0;
    var targetTop = el.toolbar.getBoundingClientRect().top + window.pageYOffset - stickyHeight - 8;
    if (window.pageYOffset > targetTop + 4) {
      window.scrollTo({ top: Math.max(0, targetTop), behavior: 'smooth' });
    }
  }

  /* ---------- URL 동기화 ---------- */

  function readParams() {
    try {
      return new URLSearchParams(window.location.search);
    } catch (_) {
      return new URLSearchParams();
    }
  }

  function updateUrl() {
    try {
      var params = new URLSearchParams();
      var firstCategory = state.config.categories[0] ? state.config.categories[0].id : '';
      if (state.tab !== firstCategory) params.set('tab', state.tab);
      if (state.group !== 'all') params.set('group', state.group);
      if (state.partner !== 'all') params.set('partner', state.partner);
      if (state.query.trim()) params.set('q', state.query.trim());
      if (state.sort !== (state.config.sort.default || 'latest')) params.set('sort', state.sort);
      if (state.view === 'grid') params.set('view', 'grid');
      var qs = params.toString();
      var next = window.location.pathname + (qs ? '?' + qs : '');
      window.history.replaceState(null, '', next);
    } catch (_) {
      /* file:// 등에서 히스토리 API가 막히면 무시 */
    }
  }

  function isInAppDismissed() {
    try { return localStorage.getItem(IN_APP_STORAGE_KEY) === '1'; } catch (_) { return false; }
  }

  function escapeHtml(value) {
    return String(value == null ? '' : value)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }
})();
