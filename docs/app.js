(() => {
  const state = {
    index: { issues: [], brands: [], tips: [] },
    currentDate: null,
    currentIssue: null,
    activeView: "issue", // 'issue' | 'brands' | 'tips'
    articleFilter: "ALL",
    brandsFilter: "ALL",
    brandsQuery: "",
    tipsFilter: "ALL",
    tipsQuery: "",
    issueCache: new Map(),
  };

  const els = {
    archiveStrip: document.getElementById("archiveStrip"),
    archiveSelect: document.getElementById("archiveSelect"),
    dateStripBar: document.getElementById("dateStripBar"),
    brandsCountBadge: document.getElementById("brandsCountBadge"),
    tipsCountBadge: document.getElementById("tipsCountBadge"),
    issueView: document.getElementById("issueView"),
    brandsView: document.getElementById("brandsView"),
    tipsView: document.getElementById("tipsView"),
    issueContainer: document.getElementById("issueContainer"),
    brandsGrid: document.getElementById("brandsGrid"),
    brandsSearchInput: document.getElementById("brandsSearchInput"),
    brandsFilterPills: document.getElementById("brandsFilterPills"),
    tipsList: document.getElementById("tipsList"),
    tipsSearchInput: document.getElementById("tipsSearchInput"),
    tipsFilterPills: document.getElementById("tipsFilterPills"),
    prevIssueBtn: document.getElementById("prevIssueBtn"),
    nextIssueBtn: document.getElementById("nextIssueBtn"),
    themeToggle: document.getElementById("themeToggle"),
    themeIcon: document.getElementById("themeIcon"),
    tabButtons: document.querySelectorAll(".seed-tab"),
    brandHomeLink: document.getElementById("brandHomeLink"),
  };

  const FALLBACK_HTML = `
    <div class="img-fallback">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6">
        <rect x="3" y="4" width="18" height="16" rx="2"/>
        <circle cx="8.5" cy="9.5" r="1.5"/>
        <path d="M21 16l-5-5-4 4-2-2-7 7" stroke-linecap="round" stroke-linejoin="round"/>
      </svg>
      <span>이미지 준비 중</span>
    </div>
  `;

  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function safeUrl(url) {
    if (!url || typeof url !== "string") return "";
    const trimmed = url.trim();
    return /^https?:\/\//i.test(trimmed) ? trimmed : "";
  }

  function formatShortDate(dateStr, dayKo) {
    const parts = String(dateStr || "").split("-");
    if (parts.length !== 3) return dateStr;
    const shortDay = dayKo ? dayKo.slice(0, 1) : "";
    return shortDay ? `${parts[1]}.${parts[2]} (${shortDay})` : `${parts[1]}.${parts[2]}`;
  }

  function formatFullKoDate(dateStr, dayKo) {
    const parts = String(dateStr || "").split("-");
    if (parts.length !== 3) return dateStr;
    return `${parts[0]}.${parts[1]}.${parts[2]} ${dayKo || ""}`.trim();
  }

  function renderReadableParagraphs(text, className = "") {
    const raw = String(text ?? "").trim();
    if (!raw) return "";
    const cls = className ? ` class="${className}"` : "";

    let blocks = raw
      .split(/\n{2,}/)
      .map((b) => b.trim())
      .filter(Boolean);

    if (blocks.length === 1 && blocks[0].length > 110) {
      const sentences = blocks[0]
        .split(/(?<=[.!?])\s+(?=[가-힣A-Za-z0-9'"(])/)
        .map((s) => s.trim())
        .filter(Boolean);
      if (sentences.length >= 3) {
        const grouped = [];
        for (let i = 0; i < sentences.length; i += 2) {
          grouped.push(sentences.slice(i, i + 2).join(" "));
        }
        blocks = grouped;
      }
    }

    return blocks.map((b) => `<p${cls}>${escapeHtml(b)}</p>`).join("");
  }

  function renderImage(imageUrl, alt) {
    const clean = safeUrl(imageUrl);
    if (!clean) return FALLBACK_HTML;
    return `<img src="${escapeHtml(clean)}" alt="${escapeHtml(alt)}" loading="lazy" referrerpolicy="no-referrer" data-sirius-img="1" />`;
  }

  function wireImageFallbacks(container) {
    if (!container) return;
    container.querySelectorAll("img[data-sirius-img]").forEach((img) => {
      img.addEventListener(
        "error",
        () => {
          const parent = img.parentElement;
          if (parent) parent.innerHTML = FALLBACK_HTML;
        },
        { once: true }
      );
    });
  }

  function initTheme() {
    const saved = localStorage.getItem("siriusDesignTheme");
    const prefersDark = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
    applyTheme(saved || (prefersDark ? "dark" : "light"));
  }

  function applyTheme(mode) {
    document.documentElement.setAttribute("data-seed-color-mode", mode);
    els.themeIcon.textContent = mode === "dark" ? "☀" : "☾";
    localStorage.setItem("siriusDesignTheme", mode);
  }

  function switchView(view, updateHash = true) {
    state.activeView = view;
    els.tabButtons.forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.view === view);
    });
    els.issueView.classList.toggle("hidden", view !== "issue");
    els.brandsView.classList.toggle("hidden", view !== "brands");
    els.tipsView.classList.toggle("hidden", view !== "tips");
    els.dateStripBar.classList.toggle("hidden", view !== "issue");

    if (view === "brands") {
      renderBrandsGrid();
      if (updateHash) history.replaceState(null, "", "#brands");
    } else if (view === "tips") {
      renderTipsArchive();
      if (updateHash) history.replaceState(null, "", "#tips");
    } else if (state.currentDate && updateHash) {
      history.replaceState(null, "", `#${state.currentDate}`);
    }
  }

  function renderDateStrip() {
    const issues = state.index.issues || [];
    const brands = state.index.brands || [];
    const tips = state.index.tips || [];

    els.brandsCountBadge.textContent = String(brands.length);
    els.tipsCountBadge.textContent = String(tips.length * 2);

    if (!issues.length) {
      els.archiveStrip.innerHTML = `<span class="strip-loading">발행된 호가 없습니다</span>`;
      return;
    }

    els.archiveStrip.innerHTML = issues
      .slice(0, 12)
      .map((item, idx) => {
        const active = item.date === state.currentDate;
        const sep = idx > 0 ? `<span class="strip-sep">|</span>` : "";
        return `
          ${sep}
          <button type="button" class="strip-item ${active ? "active" : ""}" data-date="${escapeHtml(item.date)}">
            ${active ? `<span class="strip-dot" aria-hidden="true"></span>` : ""}
            <span>${escapeHtml(formatShortDate(item.date, item.day_of_week_ko))} No.${item.edition_number || 1}</span>
            <span class="strip-item-label">— ${escapeHtml(item.brand_name || item.headline)}</span>
          </button>
        `;
      })
      .join("");

    els.archiveStrip.querySelectorAll(".strip-item").forEach((btn) => {
      btn.addEventListener("click", () => {
        switchView("issue", false);
        loadIssue(btn.dataset.date);
      });
    });

    els.archiveSelect.innerHTML = issues
      .map(
        (i) =>
          `<option value="${escapeHtml(i.date)}" ${i.date === state.currentDate ? "selected" : ""}>No.${i.edition_number || 1} · ${escapeHtml(i.date)}</option>`
      )
      .join("");

    const idx = issues.findIndex((i) => i.date === state.currentDate);
    els.prevIssueBtn.disabled = idx < 0 || idx >= issues.length - 1;
    els.nextIssueBtn.disabled = idx <= 0;
  }

  function navigateRelative(delta) {
    const issues = state.index.issues || [];
    const idx = issues.findIndex((i) => i.date === state.currentDate);
    if (idx < 0) return;
    const targetIdx = idx - delta;
    if (targetIdx >= 0 && targetIdx < issues.length) {
      switchView("issue", false);
      loadIssue(issues[targetIdx].date);
      window.scrollTo({ top: 0, behavior: "smooth" });
    }
  }

  async function loadIssue(dateStr) {
    if (!dateStr) return;
    state.currentDate = dateStr;
    state.articleFilter = "ALL";
    history.replaceState(null, "", `#${dateStr}`);
    renderDateStrip();

    if (state.issueCache.has(dateStr)) {
      state.currentIssue = state.issueCache.get(dateStr);
      renderCurrentIssue();
      return;
    }

    els.issueContainer.innerHTML = `<div class="state-box">브리핑을 불러오고 있습니다...</div>`;
    try {
      const resp = await fetch(`./data/issues/${encodeURIComponent(dateStr)}.json?t=${Date.now()}`);
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const issue = await resp.json();
      state.issueCache.set(dateStr, issue);
      state.currentIssue = issue;
      renderCurrentIssue();
    } catch {
      els.issueContainer.innerHTML = `<div class="state-box">${escapeHtml(dateStr)} 브리핑을 불러오지 못했습니다.</div>`;
    }
  }

  function renderCurrentIssue() {
    const issue = state.currentIssue;
    if (!issue) return;

    const brand = issue.brand_study || {};
    const tips = issue.daily_tips || {};
    const dTip = tips.directing_tip || {};
    const aiTip = tips.ai_tip || {};
    const allArticles = issue.articles || [];
    const filtered = allArticles.filter((a) =>
      state.articleFilter === "ALL" ? true : a.category === state.articleFilter
    );

    const catCounts = {};
    allArticles.forEach((a) => {
      catCounts[a.category] = (catCounts[a.category] || 0) + 1;
    });

    const sampleNotice = issue.is_sample
      ? `<div class="sample-notice">프리뷰 모드입니다. GitHub Actions 첫 실행이 완료되면 실시간 웹 리서치 기반 브랜드 스터디와 6대 분야 감도 브리핑으로 교체됩니다.</div>`
      : "";

    const iconicWorksHtml = (brand.iconic_works || []).map((w) => `<li>${escapeHtml(w)}</li>`).join("");
    const refsHtml = (brand.reference_urls || [])
      .map((r) => {
        const u = safeUrl(r.url);
        return u
          ? `<a class="ref-link" href="${escapeHtml(u)}" target="_blank" rel="noopener noreferrer">${escapeHtml(r.title || u)} ↗</a>`
          : "";
      })
      .filter(Boolean)
      .join("");

    const filterCategories = [
      "패키지·물성",
      "브랜딩·전략",
      "공간·로컬·전시",
      "컬러·아트·엔터",
      "제품·CMF",
      "AI·워크플로우",
    ];
    const filterButtonsHtml = [
      `<button type="button" class="filter-chip ${state.articleFilter === "ALL" ? "active" : ""}" data-afilter="ALL">전체 ${allArticles.length}</button>`,
      ...filterCategories
        .filter((c) => catCounts[c])
        .map(
          (c) =>
            `<button type="button" class="filter-chip ${state.articleFilter === c ? "active" : ""}" data-afilter="${escapeHtml(c)}">${escapeHtml(c)} ${catCounts[c]}</button>`
        ),
    ].join("");

    const articlesHtml = filtered.length
      ? filtered
          .map((item) => {
            const url = safeUrl(item.source_url);
            const tag = url ? "a" : "article";
            const attrs = url ? `href="${escapeHtml(url)}" target="_blank" rel="noopener noreferrer"` : "";
            return `
              <${tag} class="article-row" ${attrs}>
                <div class="article-thumb">
                  ${renderImage(item.image_url, item.title)}
                </div>
                <div class="article-info">
                  <div class="article-meta-line">
                    <span class="meta-brand">${escapeHtml(item.category || "")}</span>
                    <span>·</span>
                    <span>${escapeHtml(item.region || "")}</span>
                    ${item.key_lens ? `<span>·</span><span>${escapeHtml(item.key_lens)}</span>` : ""}
                    <span>·</span>
                    <span>${escapeHtml(item.source_name || "")}</span>
                  </div>
                  <h3 class="article-title">${escapeHtml(item.title || "")}</h3>
                  <p class="article-summary">${escapeHtml(item.summary_ko || "")}</p>
                  <div class="article-footer">
                    <span class="takeaway-text">${escapeHtml(item.takeaway_one_line || item.studio_or_creator || "")}</span>
                    ${url ? `<span class="inline-link">원문 보기 ↗</span>` : ""}
                  </div>
                </div>
              </${tag}>
            `;
          })
          .join("")
      : `<div class="state-box">선택한 카테고리에 해당하는 기사가 없습니다.</div>`;

    const hasBrandPhoto = !!safeUrl(brand.image_url);
    const galleryImages = (brand.gallery_images || []).filter((g) => g && safeUrl(g.url));
    const galleryBreakHtml = galleryImages.length
      ? `
        <div class="wide-gallery-break">
          <div class="brand-gallery count-${Math.min(galleryImages.length, 3)}">
            ${galleryImages
              .slice(0, 3)
              .map(
                (g) => `
                  <figure class="gallery-card">
                    <div class="gallery-photo">${renderImage(g.url, g.caption_ko || brand.brand_name)}</div>
                    ${g.caption_ko ? `<figcaption class="gallery-caption">${escapeHtml(g.caption_ko)}</figcaption>` : ""}
                  </figure>
                `
              )
              .join("")}
          </div>
        </div>
      `
      : "";

    els.issueContainer.innerHTML = `
      ${sampleNotice}

      <header class="issue-header">
        <p class="issue-meta">No.${issue.edition_number || 1} · ${escapeHtml(formatFullKoDate(issue.date, issue.day_of_week_ko))} · ${escapeHtml(issue.fetched_sources_count ?? 0)}개 매체 수집</p>
        <h1 class="issue-headline">${escapeHtml(issue.headline || "")}</h1>
        <p class="issue-note">${escapeHtml(issue.editorial_note || "")}</p>
      </header>

      ${
        hasBrandPhoto
          ? `
            <figure class="wide-hero-figure">
              <div class="brand-photo-wrap">${renderImage(brand.image_url, brand.brand_name)}</div>
              <figcaption class="hero-caption">${escapeHtml(brand.brand_name || "")}${brand.iconic_signature ? ` — ${escapeHtml(brand.iconic_signature)}` : ""}</figcaption>
            </figure>
          `
          : ""
      }

      <div class="prose-col">
        <div class="brand-header-frame">
          <div class="brand-header-top">
            <span class="mono-kicker">오늘의 브랜드 스터디</span>
            <div class="badge-line">
              <span class="seed-badge brand">${escapeHtml(brand.archetype || "브랜드 스터디")}</span>
              ${brand.industry ? `<span class="seed-badge neutral">${escapeHtml(brand.industry)}</span>` : ""}
            </div>
          </div>

          <h2 class="brand-study-title">${escapeHtml(brand.brand_name || "")}</h2>
          ${brand.iconic_signature ? `<p class="brand-signature">${escapeHtml(brand.iconic_signature)}</p>` : ""}

          <dl class="meta-strip">
            <div>
              <dt>설립 / 기원</dt>
              <dd>${escapeHtml(brand.founded_origin || "-")}</dd>
            </div>
            <div>
              <dt>창립자 / 핵심 인물</dt>
              <dd>${escapeHtml(brand.key_figure || "-")}</dd>
            </div>
            <div>
              <dt>분석 유형</dt>
              <dd>${escapeHtml(brand.archetype || "-")}</dd>
            </div>
          </dl>
        </div>

        ${
          brand.history_and_story
            ? `<article class="study-chapter"><h4>역사와 결정적 전환점</h4>${renderReadableParagraphs(brand.history_and_story)}</article>`
            : ""
        }
      </div>

      ${galleryBreakHtml}

      <div class="prose-col">
        ${
          brand.design_dna
            ? `<article class="study-chapter"><h4>디자인 DNA &amp; 아이콘</h4>${renderReadableParagraphs(brand.design_dna)}</article>`
            : ""
        }

        ${
          brand.current_status_or_lesson
            ? `<article class="study-chapter"><h4>현재 근황 &amp; 핵심 교훈</h4>${renderReadableParagraphs(brand.current_status_or_lesson)}</article>`
            : ""
        }

        ${
          brand.cd_takeaway
            ? `
              <aside class="cd-takeaway-box">
                <div class="cd-takeaway-label">패키지 · 브랜딩 총괄(CD) 적용 포인트</div>
                ${renderReadableParagraphs(brand.cd_takeaway, "cd-takeaway-text")}
              </aside>
            `
            : ""
        }

        ${
          iconicWorksHtml
            ? `<div class="iconic-works-block"><h4>대표 아이코닉 작업</h4><ul class="detail-list">${iconicWorksHtml}</ul></div>`
            : ""
        }

        ${refsHtml ? `<div class="ref-links-row"><span>참고 자료</span>${refsHtml}</div>` : ""}

        <section class="prose-section">
          <div class="section-top">
            <h2 class="section-title">오늘의 실무 팁 &amp; AI 한 스푼</h2>
          </div>
          <div class="tips-grid">
            <article class="tip-panel">
              <div class="tip-top">
                <span class="seed-badge brand">디렉팅 · 브랜딩 팁</span>
              </div>
              <h3 class="tip-title">${escapeHtml(dTip.title || "")}</h3>
              <p class="tip-body">${escapeHtml(dTip.body || "")}</p>
              ${dTip.action_item ? `<div class="tip-action"><strong>적용</strong>${escapeHtml(dTip.action_item)}</div>` : ""}
            </article>

            <article class="tip-panel">
              <div class="tip-top">
                <span class="seed-badge brand">AI × 디자인 팁</span>
                ${aiTip.tool_or_keyword ? `<span class="seed-badge neutral">${escapeHtml(aiTip.tool_or_keyword)}</span>` : ""}
              </div>
              <h3 class="tip-title">${escapeHtml(aiTip.title || "")}</h3>
              <p class="tip-body">${escapeHtml(aiTip.body || "")}</p>
              ${aiTip.action_item ? `<div class="tip-action"><strong>실전</strong>${escapeHtml(aiTip.action_item)}</div>` : ""}
            </article>
          </div>
        </section>

        <section class="prose-section">
          <div class="section-top">
            <h2 class="section-title">오늘의 감도 브리핑 <span class="count-muted">${allArticles.length}</span></h2>
          </div>
          <div class="chip-group" id="articleFilterPills">
            ${filterButtonsHtml}
          </div>
          <div class="article-feed">
            ${articlesHtml}
          </div>
        </section>
      </div>
    `;

    wireImageFallbacks(els.issueContainer);

    document.querySelectorAll("#articleFilterPills .filter-chip").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.articleFilter = btn.dataset.afilter;
        renderCurrentIssue();
      });
    });
  }

  function renderBrandsGrid() {
    const brands = state.index.brands || [];
    const q = state.brandsQuery.trim().toLowerCase();
    const f = state.brandsFilter;

    const filtered = brands.filter((b) => {
      if (f !== "ALL" && b.archetype !== f) return false;
      if (q) {
        const hay = `${b.date} ${b.brand_name} ${b.archetype} ${b.industry} ${b.iconic_signature} ${b.cd_takeaway}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });

    if (!filtered.length) {
      els.brandsGrid.innerHTML = `<div class="state-box" style="grid-column: 1 / -1;">조건에 맞는 브랜드 스터디가 없습니다.</div>`;
      return;
    }

    els.brandsGrid.innerHTML = filtered
      .map(
        (b) => `
          <article class="pick-tile">
            <div class="pick-tile-photo">
              ${renderImage(b.image_url, b.brand_name)}
            </div>
            <div>
              <div class="pick-tile-meta">
                <span class="mono-text">${escapeHtml(formatShortDate(b.date, b.day_of_week_ko))}</span>
                <span>·</span>
                <span class="meta-brand">${escapeHtml(b.archetype || "")}</span>
              </div>
              <h3 class="pick-tile-title">${escapeHtml(b.brand_name || "")}</h3>
            </div>
            <p class="pick-tile-why">${escapeHtml(b.iconic_signature || b.cd_takeaway || "")}</p>
            <div class="pick-tile-links">
              <button type="button" class="text-action jump-issue-btn" data-date="${escapeHtml(b.date)}">스터디 전문 보기 →</button>
            </div>
          </article>
        `
      )
      .join("");

    wireImageFallbacks(els.brandsGrid);

    els.brandsGrid.querySelectorAll(".jump-issue-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        switchView("issue", false);
        loadIssue(btn.dataset.date);
        window.scrollTo({ top: 0, behavior: "smooth" });
      });
    });
  }

  function renderTipsArchive() {
    const entries = state.index.tips || [];
    const q = state.tipsQuery.trim().toLowerCase();
    const f = state.tipsFilter;

    const flat = [];
    entries.forEach((entry) => {
      if (entry.directing_tip && entry.directing_tip.title) {
        flat.push({ type: "DIRECTING", date: entry.date, day: entry.day_of_week_ko, ...entry.directing_tip });
      }
      if (entry.ai_tip && entry.ai_tip.title) {
        flat.push({ type: "AI", date: entry.date, day: entry.day_of_week_ko, ...entry.ai_tip });
      }
    });

    const filtered = flat.filter((t) => {
      if (f !== "ALL" && t.type !== f) return false;
      if (q) {
        const hay = `${t.date} ${t.title} ${t.body} ${t.action_item} ${t.tool_or_keyword || ""}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });

    if (!filtered.length) {
      els.tipsList.innerHTML = `<div class="state-box">조건에 맞는 팁이 없습니다.</div>`;
      return;
    }

    els.tipsList.innerHTML = filtered
      .map(
        (t) => `
          <article class="tip-panel">
            <div class="tip-top">
              <div class="badge-line">
                <span class="seed-badge brand">${t.type === "AI" ? "AI × 디자인 팁" : "디렉팅 · 브랜딩 팁"}</span>
                ${t.tool_or_keyword ? `<span class="seed-badge neutral">${escapeHtml(t.tool_or_keyword)}</span>` : ""}
              </div>
              <button type="button" class="text-action muted mono-text jump-tip-date" data-date="${escapeHtml(t.date)}">
                ${escapeHtml(formatShortDate(t.date, t.day))}
              </button>
            </div>
            <h3 class="tip-title">${escapeHtml(t.title)}</h3>
            <p class="tip-body">${escapeHtml(t.body || "")}</p>
            ${
              t.action_item
                ? `<div class="tip-action"><strong>${t.type === "AI" ? "실전" : "적용"}</strong>${escapeHtml(t.action_item)}</div>`
                : ""
            }
          </article>
        `
      )
      .join("");

    els.tipsList.querySelectorAll(".jump-tip-date").forEach((btn) => {
      btn.addEventListener("click", () => {
        switchView("issue", false);
        loadIssue(btn.dataset.date);
        window.scrollTo({ top: 0, behavior: "smooth" });
      });
    });
  }

  function bindEvents() {
    els.themeToggle.addEventListener("click", () => {
      const cur = document.documentElement.getAttribute("data-seed-color-mode");
      applyTheme(cur === "dark" ? "light" : "dark");
    });

    els.tabButtons.forEach((btn) => {
      btn.addEventListener("click", () => switchView(btn.dataset.view));
    });

    els.brandHomeLink.addEventListener("click", (e) => {
      e.preventDefault();
      switchView("issue", false);
      const latest = (state.index.issues || [])[0];
      if (latest) loadIssue(latest.date);
    });

    els.archiveSelect.addEventListener("change", (e) => loadIssue(e.target.value));
    els.prevIssueBtn.addEventListener("click", () => navigateRelative(-1));
    els.nextIssueBtn.addEventListener("click", () => navigateRelative(1));

    els.brandsSearchInput.addEventListener("input", (e) => {
      state.brandsQuery = e.target.value;
      renderBrandsGrid();
    });

    els.brandsFilterPills.querySelectorAll(".filter-chip").forEach((btn) => {
      btn.addEventListener("click", () => {
        els.brandsFilterPills.querySelectorAll(".filter-chip").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        state.brandsFilter = btn.dataset.filter;
        renderBrandsGrid();
      });
    });

    els.tipsSearchInput.addEventListener("input", (e) => {
      state.tipsQuery = e.target.value;
      renderTipsArchive();
    });

    els.tipsFilterPills.querySelectorAll(".filter-chip").forEach((btn) => {
      btn.addEventListener("click", () => {
        els.tipsFilterPills.querySelectorAll(".filter-chip").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        state.tipsFilter = btn.dataset.tfilter;
        renderTipsArchive();
      });
    });

    document.addEventListener("keydown", (e) => {
      if (state.activeView !== "issue") return;
      if (["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement?.tagName)) return;
      if (e.key === "ArrowLeft") navigateRelative(-1);
      if (e.key === "ArrowRight") navigateRelative(1);
    });
  }

  async function init() {
    initTheme();
    bindEvents();

    try {
      const resp = await fetch(`./data/index.json?t=${Date.now()}`);
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      state.index = await resp.json();
    } catch {
      els.issueContainer.innerHTML = `<div class="state-box">아직 발행된 브리핑이 없습니다.</div>`;
      return;
    }

    const issues = state.index.issues || [];
    if (!issues.length) {
      renderDateStrip();
      els.issueContainer.innerHTML = `<div class="state-box">아직 발행된 호가 없습니다.</div>`;
      return;
    }

    const hash = window.location.hash.replace(/^#/, "");
    if (hash === "brands") {
      state.currentDate = issues[0].date;
      renderDateStrip();
      switchView("brands", false);
      return;
    }
    if (hash === "tips") {
      state.currentDate = issues[0].date;
      renderDateStrip();
      switchView("tips", false);
      return;
    }

    const matched = issues.find((i) => i.date === hash);
    await loadIssue(matched ? matched.date : issues[0].date);
  }

  init();
})();
