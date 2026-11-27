# Agentes de Vagas — Design System & UX Architecture Specification (v1.0)

> **Status**: Finalized v1.0 (QA-reviewed & WCAG 2.2 AA mathematically verified)  
> **Owner**: `ux-stitch` (UX/UI Product Design Lead & Google Stitch MCP Specialist)  
> **Consumers**: `apps/web/` (Svelte 5 + SvelteKit + TypeScript strict + Tailwind CSS v4) & Google Stitch MCP  
> **Privacy & LGPD Guarantee**: All visual mockups and Stitch prompts use **100% synthetic placeholder data only** (e.g., *Alex Rivera — Principal Technical Program Manager*). Zero real user PII, names, phones, emails, or real CV contents are ever sent to Stitch MCP or embedded in design mockups.

---

## 1. Google Stitch MCP Status & Project Record

### 1.1 Environment Verification
- Local MCP tool schemas are present under `C:\Users\Sdrda\.gemini\antigravity\mcp\{StitchMCP,stitch}` (18 tools including `list_projects`, `create_project`, `upload_design_md`, `create_design_system_from_design_md`, `generate_screen_from_text`, `edit_screens`, `list_screens`, `get_screen`).
- Worker sandboxes do not directly bind Stitch MCP (`server StitchMCP is not allowed in this context`); live Stitch MCP operations are executed from the main coordinator session.

### 1.2 Active Stitch Project
- **Stitch Project Resource ID**: `projects/6981576460282094015`
- **Project Title**: `Agentes de Vagas — Career Intelligence SaaS`
- **Visibility**: Private (owned by workspace account)
- **Privacy Rule**: Only hex tokens, layout specs, and synthetic placeholder personas (*Alex Rivera*, *NovaGrid Systems*, *Helios Cloud*, *Meridian FinTech*) are permitted in Stitch prompts.

---

## 2. Design Philosophy & Product Principles

**Agentes de Vagas** is a desktop-first **Executive Career Intelligence SaaS** engineered for high-density, calm precision (inspired by Linear, Stripe Dashboard, and financial intelligence terminals).

1. **Executive Clarity Over Consumer Noise**: Crisp `1px` borders, tabular numerals, scannable hierarchy, zero gamification, zero fake live activity, zero fabricated metrics.
2. **Desktop-First, Zero Global Horizontal Scroll**: Optimized for `1280px–1920px` viewports with controlled internal scrolling inside tables, split panes, and Kanban boards. `html, body { overflow-x: hidden; }` is strictly enforced; `< 1024px` viewports gracefully collapse the sidebar into a drawer and stack split panes.
3. **Truthfulness, Evidence Traceability & Honest Empty States**:
   - Every fit score and adapted CV bullet links to verifiable evidence (`[EV-014]`) and separates **Fit Score** from **Confidence**.
   - Missing data is rendered explicitly (`Not disclosed` / `Não informada`, `Status unknown` / `Status desconhecido`) — never coerced to `$0` or invented.
   - Production screens bind to real API/ledger data and render honest empty/disconnected states when no runs exist — never hardcoded mock numbers.
4. **Manual-Only Application Invariant**: Job application submission is **exclusively manual**. The UI never offers auto-apply or automated form filling.
5. **WCAG 2.2 AA & Bilingual Parity (`PT-BR` / `EN`)**: Mathematically verified contrast ratios, keyboard parity for all interactions (including Kanban), `prefers-reduced-motion`, Light & Dark modes, and +25% text-expansion headroom for `PT-BR`.

---

## 3. Color Palette & Semantic Tokens (WCAG 2.2 AA Verified)

Every contrast ratio below was **mathematically computed** using the W3C WCAG 2.2 relative luminance formula (not estimated). All text pairings meet **>= 4.5:1** (normal text) and all interactive UI borders/focus rings meet **>= 3.0:1** (WCAG 1.4.11).

### 3.1 Core Surface, Text, Border & Accent Tokens

| Semantic Token | Light Mode Hex | Dark Mode Hex | Verified Contrast Ratio (WCAG 2.2 AA) | Usage |
| :--- | :--- | :--- | :--- | :--- |
| `--bg-canvas` | `#F8FAFC` | `#0B0F17` | Base page backdrop | App shell canvas |
| `--bg-surface` | `#FFFFFF` | `#111827` | Primary card/table surface | Cards, tables, drawers, modals |
| `--bg-elevated` | `#F1F5F9` | `#1A2234` | Secondary surface / hover rows | Table headers, hover states, nested panels |
| `--bg-subtle` | `#E2E8F0` | `#243047` | Muted fills / active pills | Selected nav item, chip fills |
| `--text-primary` | `#0F172A` | `#F8FAFC` | Light: `17.85:1` on surface (`17.06:1` canvas) · Dark: `16.96:1` on surface (`18.33:1` canvas) | Headings, primary data, body copy |
| `--text-secondary` | `#334155` | `#CBD5E1` | Light: `10.35:1` on surface (`8.40:1` subtle) · Dark: `11.95:1` on surface (`8.90:1` subtle) | Descriptions, metadata, table subtext |
| `--text-muted` | `#475569` | `#94A3B8` | Light: `7.58:1` surface / `7.24:1` canvas / `6.15:1` subtle · Dark: `6.92:1` surface / `7.48:1` canvas / `5.16:1` subtle | Timestamps, secondary labels, placeholders |
| `--border-subtle` | `#E2E8F0` | `#1F2937` | Decorative hairline dividers (non-interactive) | Card edges, table row dividers |
| `--border-strong` | `#64748B` | `#73849A` | Light: `4.76:1` on surface (`4.55:1` canvas) · Dark: `4.64:1` on surface (`4.16:1` elevated) — **Passes WCAG 1.4.11 >= 3:1** | Form inputs, selects, checkboxes, interactive control borders |
| `--accent-primary` | `#1D4ED8` | `#3B82F6` | Light fill w/ white text: `6.70:1` · Dark fill w/ `#0B0F17` text: `5.21:1` | Primary CTA buttons, active toggles |
| `--accent-hover` | `#1E40AF` | `#60A5FA` | Light fill w/ white text: `8.72:1` · Dark fill w/ `#0B0F17` text: `7.54:1` | Primary button hover state |
| `--accent-text-on-fill` | `#FFFFFF` | `#0B0F17` | Light: `6.70:1` / Dark: `5.21:1` | Label text inside solid primary buttons |
| `--accent-link` | `#1D4ED8` | `#60A5FA` | Light on surface: `6.70:1` · Dark on surface: `6.98:1` | Inline text links, active nav icons |
| `--accent-soft` | `#EFF6FF` | `#172554` | Tinted container fill | Active nav background, selected row tint |
| `--focus-ring` | `#1D4ED8` | `#60A5FA` | Light on surface: `6.70:1` · Dark on surface: `6.98:1` — **Passes WCAG 1.4.11 >= 3:1** | `2px solid` outline + `2px` offset on `:focus-visible` |

### 3.2 Semantic Status, Verification & Diff Tokens

All status/diff badges MUST pair color with an icon and explicit text label (WCAG 1.4.1 — never rely on color alone).

| Semantic Token | Light (BG / Text / Border) | Light CR | Dark (BG / Text / Border) | Dark CR | Usage |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `--status-active` | `#ECFDF5` / `#065F46` / `#A7F3D0` | `7.29:1` | `#064E3B` / `#6EE7B7` / `#047857` | `6.38:1` | Verified Active job, QA Passed, Run Succeeded |
| `--status-closed` | `#FEF2F2` / `#991B1B` / `#FECACA` | `7.60:1` | `#450A0A` / `#FCA5A5` / `#991B1B` | `8.51:1` | Closed/Expired job, QA Failed, Run Error |
| `--status-unknown` | `#F1F5F9` / `#334155` / `#CBD5E1` | `9.45:1` | `#1E293B` / `#CBD5E1` / `#475569` | `9.85:1` | Verification Unknown, Salary Not Disclosed |
| `--status-warning` | `#FFFBEB` / `#92400E` / `#FDE68A` | `6.84:1` | `#451A03` / `#FCD34D` / `#B45309` | `10.39:1` | Skill gap, Rate-limit warning, Quota >= 80% |
| `--status-running` | `#EFF6FF` / `#1E40AF` / `#BFDBFE` | `8.01:1` | `#172554` / `#93C5FD` / `#1D4ED8` | `8.15:1` | LangGraph node running, PDF rendering |
| `--diff-added` | `#DCFCE7` / `#14532D` / `#86EFAC` | `8.30:1` | `#052E16` / `#86EFAC` / `#166534` | `10.62:1` | CV Studio added text (`<ins>` + `+` marker) |
| `--diff-removed` | `#FEE2E2` / `#7F1D1D` / `#FCA5A5` | `8.20:1` | `#450A0A` / `#FCA5A5` / `#991B1B` | `8.51:1` | CV Studio removed text (`<del>` + `-` + strikethrough) |
| `--evidence-chip` | `#EEF2FF` / `#3730A3` / `#C7D2FE` | `8.88:1` | `#1E1B4B` / `#A5B4FC` / `#4338CA` | `8.02:1` | Clickable `[EV-###]` evidence citation tag |

### 3.3 Colorblind-Safe Data Visualization Palette
- `--chart-1`: `#2563EB` (Royal Blue) · `--chart-2`: `#0D9488` (Teal) · `--chart-3`: `#D97706` (Amber) · `--chart-4`: `#7C3AED` (Violet) · `--chart-5`: `#E11D48` (Rose) · `--chart-6`: `#64748B` (Slate). Always accompany chart series with direct labels or an accessible tabular view toggle.

### 3.4 CSS Custom Properties Reference (Drop-in for `apps/web/src/app.css`)
```css
:root {
  --bg-canvas: #F8FAFC;
  --bg-surface: #FFFFFF;
  --bg-elevated: #F1F5F9;
  --bg-subtle: #E2E8F0;
  --text-primary: #0F172A;
  --text-secondary: #334155;
  --text-muted: #475569;
  --border-subtle: #E2E8F0;
  --border-strong: #64748B;
  --accent-primary: #1D4ED8;
  --accent-hover: #1E40AF;
  --accent-text-on-fill: #FFFFFF;
  --accent-link: #1D4ED8;
  --accent-soft: #EFF6FF;
  --focus-ring: #1D4ED8;
}

:root[data-theme="dark"], .dark {
  --bg-canvas: #0B0F17;
  --bg-surface: #111827;
  --bg-elevated: #1A2234;
  --bg-subtle: #243047;
  --text-primary: #F8FAFC;
  --text-secondary: #CBD5E1;
  --text-muted: #94A3B8;
  --border-subtle: #1F2937;
  --border-strong: #73849A;
  --accent-primary: #3B82F6;
  --accent-hover: #60A5FA;
  --accent-text-on-fill: #0B0F17;
  --accent-link: #60A5FA;
  --accent-soft: #172554;
  --focus-ring: #60A5FA;
}
```

---

## 4. Typography & Visual Hierarchy

- **UI Sans**: `'Inter', system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif` (`font-feature-settings: "cv02", "cv03", "cv04", "cv11";`)
- **Monospace**: `'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, Consolas, monospace`
- **Tabular Numerals**: `font-variant-numeric: tabular-nums;` mandatory on KPIs, fit scores, confidence values, salaries, dates, token counts, and costs.

| Role | Size / Line-Height | Weight | Tracking | Usage |
| :--- | :--- | :--- | :--- | :--- |
| `page-title` | `24px / 32px` | `600` | `-0.02em` | Top-level module heading |
| `section-title` | `16px / 24px` | `600` | `-0.01em` | Section / pane heading |
| `card-title` | `14px / 20px` | `600` | `0` | Card header, drawer/modal title |
| `body-default` | `14px / 20px` | `400` | `0` | Standard copy, job descriptions, forms |
| `body-dense` | `13px / 18px` | `400` | `0` | Data table cells, Kanban cards, filters |
| `kpi-value` | `28px / 34px` | `700` | `-0.02em` | Executive KPI numbers (tabular) |
| `label-micro` | `11px / 16px` | `600` | `+0.04em` | Table headers, status pills, overlines |
| `mono-code` | `12px / 18px` | `500` | `0` | Run IDs, `[EV-###]`, SHA-256 prefixes, costs |

---

## 5. Layout, Grid, Spacing, Icons, Scrolling & WCAG 2.2 AA Rules

### 5.1 App Shell & Controlled Internal Scrolling
- **Shell Grid**: `grid-template-columns: var(--sidebar-w) minmax(0, 1fr); height: 100dvh; overflow: hidden;`
  - `--sidebar-w`: `240px` expanded (`>= 1280px`), `64px` collapsed (`1024px–1279px`), slide-over drawer on `< 1024px`.
  - **Sticky Topbar**: `56px` fixed height (`border-bottom: 1px solid var(--border-subtle)`). Houses breadcrumb/title, `Ctrl+K` quick search, live run indicator (real state only), Language switcher (`PT-BR` / `EN`), Theme toggle (`Light` / `Dark`), and User menu.
  - **No Global Horizontal Scroll**: `html, body { overflow-x: hidden; }`. Wide tables use an inner `<div class="overflow-x-auto">` wrapper; multi-pane views (CV Studio, Job Detail, Agent Command Center) scroll each pane independently.
- **Spacing & Grid**: 4px base scale (`4, 8, 12, 16, 20, 24, 32, 40, 48px`). 12-column fluid grid (`gap: 16px`), max content width `1600px`.
- **Border Radius**: `4px` badges/chips/diff highlights · `6px` buttons/inputs · `8px` cards/panels · `12px` modals/drawers.
- **Icons**: `Lucide` (`stroke-width="1.5"`), `14px` badges, `16px` inline/table/buttons, `18px` sidebar nav, `20px` topbar/empty states.

### 5.2 Mandatory WCAG 2.2 AA Interaction Invariants
1. **2.4.11 Focus Not Obscured (Minimum)**: Apply `scroll-padding-top: 72px; scroll-padding-bottom: 72px;` on all scrollable containers so keyboard-focused elements are never hidden behind sticky headers, filter bars, or action footers.
2. **2.5.7 Dragging Movements**: Every draggable control (specifically **Application Kanban** cards) MUST have a single-pointer & keyboard alternative (e.g., an accessible `"Move to stage"` button/menu on every card). Drag-only movement is forbidden.
3. **2.5.8 Target Size (Minimum)**: All interactive controls (buttons, icon buttons, filter chips, checkboxes, table action triggers, Kanban controls) MUST have a minimum clickable/tappable area of **`24x24px`** (recommended `32x32px` or `36x36px`).
4. **1.4.1 Use of Color**: Fit score bands, verification statuses, QA pass/fail gates, and CV diff highlights MUST combine color with icons, text labels, and semantic HTML (`<ins>`, `<del>`, `aria-label`).
5. **Reduced Motion**: Wrap all transitions, skeleton shimmers, and active-run pulse animations in `@media (prefers-reduced-motion: reduce) { animation: none !important; transition: none !important; }`.
6. **Skip Navigation & Focus Management**: Include a visually-hidden `"Skip to main content"` link as the first focusable element; trap focus inside modals/drawers and restore focus to the trigger on close.

---

## 6. Component Specifications & Mandatory System States

- **Data Tables**: Sticky `36px` header (`--bg-elevated`), sortable columns with `aria-sort`, `44px–52px` rows, keyboard `↑/↓` + `Enter`, internal horizontal scroll wrapper only.
- **KPI Cards**: Label + icon, `28px` tabular value + optional trend pill, factual footnote (e.g., `"Verified < 24h"`). Clickable cards deep-link with filters applied.
- **Filter Bars**: Debounced search (`250ms`), multi-select facets (Authorized ATS Source: `Greenhouse`, `Lever`, `Workable`, `Gupy`, `Manual Import` — **never LinkedIn as an automated source**), Verification Status (`Active`, `Closed`, `Unknown`), Fit Score range, Work Mode, `"Has Salary Only"` toggle, `"Clear all"`.
- **Modals & Slide-Over Drawers**: `role="dialog"`, `aria-modal="true"`, `Esc` to close, focus trap, sticky header/footer.
- **Five Mandatory System States**:
  - **Skeleton Loading**: Exact geometry match (CLS = 0), animation disabled under `prefers-reduced-motion`.
  - **Empty State**: Icon + clear title + factual explanation + single primary CTA.
  - **Error State**: Inline `--status-closed` banner (`role="alert"`) with human-readable message (PT-BR/EN), **Retry** button, and copyable `correlation_id` / `run_id` — zero stack traces or secrets.
  - **Success State**: Non-blocking toast (`aria-live="polite"`, 5s auto-dismiss with pause-on-hover).
  - **Processing Feedback**: Real stage stepper (`Discovery -> Verify -> Fit -> CV Architect -> Fact QA -> Render PDF -> Visual QA`), elapsed timer, and safe **Cancel** button.

---

## 7. Architecture of All 12 Application Modules

| # | Route & Module | Layout & Core Components | Critical UX, Security & Product Invariants |
| :--- | :--- | :--- | :--- |
| **1** | `/onboarding` **Onboarding & Auth** | Centered split card: Firebase Auth / Identity Platform login + consent + PT/EN base CV upload/bootstrap verification + target preferences. | Validates immutable base PDFs (SHA-256 fingerprint), confirms originals are never overwritten, initializes isolated tenant workspace. |
| **2** | `/` **Executive Dashboard** | 4-column KPI strip + Priority Action Queue + Top Matched Opportunities + Active Runs & Pipeline Funnel. | Binds strictly to real API data; renders honest empty/disconnected states before first run — **never hardcoded fake metrics in production**. |
| **3** | `/opportunities` **Opportunities** | Sticky Filter Bar + High-density Data Table + Manual URL/JD Import modal + Quick Preview drawer. | Authorized ATS filters (`Greenhouse`, `Lever`, `Workable`, `Gupy`, `Manual Import` only — no LinkedIn scraping). Displays Verification Status (`Active`/`Closed`/`Unknown`), deduplication badge, explicit `"Not disclosed"` when salary is null, and separate **Fit Score** + **Confidence** columns. |
| **4** | `/opportunities/[id]` **Job Detail** | 2-column split pane (`60% / 40%`, independent scroll). Left: Sanitized JD, metadata, verification audit trail, external link. Right: Fit Score + Confidence, Mandatory/Desirable requirements with clickable `[EV-###]` evidence links, Honest Skill Gaps, `"Generate Tailored CV (PT / EN)"` CTA. | Untrusted external JD rendered as strictly sanitized text/markdown (XSS-safe); displays prompt-injection warning badge if suspicious instructions were stripped. |
| **5** | `/profile` **Profile & Evidence** | Sub-nav (Summary, Experience, Education, Certifications, Skills, Languages, Base CVs) + structured evidence records with `[EV-###]` source doc/page/excerpt. | Read-only lock on immutable base PT/EN PDFs; explicit review/approval toggle for extracted evidence items. |
| **6** | `/cv-studio` **CV Studio** | 3-pane workbench (`30% / 40% / 30%`, independent scroll; tabbed on `< 1280px`). **Left**: Immutable Base CV. **Center**: Tailored Draft with `<ins>`/`<del>` inline diff + clickable `[EV-###]` tags. **Right**: Language (`PT`/`EN`), **Fact QA Gate**, **Visual & Selectable-Text QA Gate**, PDF Preview, Human Approval & Download. | Displays official output filename **read-only** (`CV_Candidate_2026_PT.pdf` / `CV_Candidate_2026_EN.pdf` at runtime); versions/jobId/company live in metadata, never in the filename. **Fact QA and Visual QA are explicit Pass/Fail blocking gates — NEVER provide an "approve anyway" bypass when Fact QA fails.** |
| **7** | `/resumes` **Resume Library** | Filterable version table grouped by Opportunity (`jobId`, company, role, language, version timestamp) + QA badges + Preview / Diff / Approve / Download actions. | Collision-free storage keys in GCS paired with exact official download filename via `Content-Disposition`, allowing multiple CVs with identical filenames without overwriting. |
| **8** | `/kanban` **Application Kanban** | 9-column horizontally scrollable board container (internal scroll only) for manual application tracking. | **Manual-only submission invariant**: persistent compliance notice; moving to `"Candidatura enviada manualmente"` / `"Applied manually"` opens an explicit confirmation modal (external URL, timestamp, CV version). Every card has a keyboard/menu `"Move to stage"` control (WCAG 2.5.7 — no drag-only). |
| **9** | `/agents` **Agent Command Center** | Summary strip + Interactive LangGraph StateGraph DAG + Runs Table + Checkpoint Inspector + Sanitized Logs + Cancel/Retry controls. | Displays real run state, model routing, tokens, estimated cost, and provider failures honestly (never fake live activity or masked errors). |
| **10** | `/market` **Market Intelligence** | 2-column analytics grid: Skill Demand vs Evidence Coverage, Work Mode & Seniority, Salary Disclosure Rate & Verified Ranges, ATS Source Health. | Every chart includes sample size (`n`), date period, sources, limitations footnote, and an accessible data-table toggle. |
| **11** | `/ai-usage` **AI Usage & FinOps** | App-enforced quota progress bar, Token & Estimated Cost breakdown by model/agent/workflow, Daily Usage chart, `AI_KILL_SWITCH` status indicator. | **Production displays real ledger values only** (any mockup numbers are clearly marked synthetic). Displays explicit disclaimer distinguishing *estimated ledger cost* vs *GCP billed cost*, and clarifies that hard stops are **application-enforced quotas** (GCP billing budgets are alerts only). |
| **12** | `/settings` **Settings** | Vertical tabs: General (`PT-BR`/`EN`, `Light`/`Dark`/`System`), Search Preferences (roles, BR/Remote/Hybrid defaults, Mon–Fri `09:00 America/Sao_Paulo`, min fit `80%`, opt-in auto-draft), Base CVs, Privacy & LGPD (retention, export, full deletion). | Language & theme persist across logout and redeploy; LGPD deletion requires explicit typed confirmation. |

---

## 8. Google Stitch MCP Ready-to-Execute Prompts (100% Synthetic Data)

Target Project: `projects/6981576460282094015` (`Agentes de Vagas — Career Intelligence SaaS`).  
All prompts below use **strictly synthetic data** (zero PII, zero LinkedIn automated source).

1. **Executive Dashboard** (`DESKTOP`, `GEMINI_3_8_FLASH`):
   > "Desktop executive SaaS dashboard for 'Agentes de Vagas' Career Intelligence platform. Minimal high-density precision aesthetic (Linear/Stripe style), light mode (#F8FAFC canvas, #FFFFFF cards, #1D4ED8 primary accent, #64748B strong input borders, Inter + JetBrains Mono tabular numbers). Fixed 240px left sidebar with Dashboard, Opportunities, Kanban, Profile & Evidence, CV Studio, Resume Library, Agent Command Center, Market Intelligence, AI Usage, Settings. Sticky 56px topbar with Ctrl+K search, PT-BR/EN toggle, Light/Dark toggle, synthetic user 'Alex Rivera'. Main grid: 4 KPI cards (Active Verified Jobs: 128, High-Fit >=80%: 19, CVs Awaiting Review: 4, Manual Applications: 7), Priority Action Queue for synthetic roles at NovaGrid Systems and Helios Cloud, and right-side Recent LangGraph Runs + Pipeline Funnel."

2. **Opportunities Table** (`DESKTOP`, `GEMINI_3_8_FLASH`):
   > "Desktop SaaS high-density Opportunities Table for 'Agentes de Vagas' (#F8FAFC canvas, #FFFFFF surface, #1D4ED8 accent, #E2E8F0 hairline borders, #64748B control borders). Sticky filter bar with search input, authorized ATS Source filter (Greenhouse, Lever, Workable, Gupy, Manual Import), Verification Status pills (Active green with check icon, Closed red with x icon, Unknown slate with question icon), Fit Score range, and 'Has Salary' toggle. High-density data table with columns: Role & Company, ATS Source badge, Verified Status + timestamp, Location/Work Mode, Salary (verified range or explicit 'Not disclosed' badge), Fit Score + Confidence columns, and Actions ('Preview', 'Adapt CV'). Synthetic data only: Principal TPM at NovaGrid Systems, Staff AI Program Lead at Meridian FinTech, Director of Platform at Helios Cloud."

3. **CV Studio Side-by-Side Diff** (`DESKTOP`, `GEMINI_3_8_FLASH`):
   > "Desktop SaaS 3-pane CV Studio workbench for 'Agentes de Vagas' with independent internal scrolling. Top bar shows target role 'Principal Technical Program Manager — NovaGrid Systems', language toggle (PT / EN), read-only official output filename badge 'CV_Alex_Rivera_2026_EN.pdf' (with metadata 'v3 · NovaGrid'), non-bypassable QA status pills (Fact QA: Passed with check icon, Visual QA: Passed, Selectable Text: Verified), and primary buttons 'Approve Version' and 'Download PDF'. Left pane (30%): Immutable Base CV section view for synthetic candidate 'Alex Rivera'. Center pane (40%): Adapted CV draft with inline green (+) and red (-) diff highlights and clickable indigo evidence citation chips [EV-012], [EV-019]. Right pane (30%): Fact QA Gate checklist, Evidence Inspector showing matched base CV excerpt, and Visual QA metrics (2 pages, 0 overflow, layout preserved)."

4. **Agent Command Center** (`DESKTOP`, `GEMINI_3_8_FLASH`):
   > "Desktop SaaS Agent Command Center for 'Agentes de Vagas' showing a LangGraph multi-agent workflow. Top KPI strip: Active Runs (1), Success Rate (96.4%), Avg Latency (14.2s), Vertex AI Status (Healthy). Upper panel: Interactive horizontal DAG StateGraph showing nodes (Discovery -> Verification & Dedup -> Job Intelligence -> Matching & Gap -> CV Architect -> ATS Optimizer -> Fact QA -> PDF Renderer -> Visual QA) with green completed icons, blue active state on 'Fact QA', and latency/model badges. Lower split panel: Left Recent Runs table with Run ID, Trigger, Model Tier, Tokens/Estimated Cost ($0.0184), Status, Cancel/Retry buttons; Right Checkpoint State Inspector with structured JSON/timeline view and sanitized logs."
