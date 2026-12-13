"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");

const frontendRoot = path.resolve(__dirname, "..");
const i18nRoot = path.join(frontendRoot, "src", "libs", "i18n", "languages");
const LOCALES = ["en-US", "pt-BR", "es-ES"];

function collectKeys(obj, prefix = "") {
    const keys = [];
    for (const [k, v] of Object.entries(obj)) {
        const next = prefix ? `${prefix}.${k}` : k;
        if (v && typeof v === "object" && !Array.isArray(v)) {
            keys.push(...collectKeys(v, next));
        } else {
            keys.push(next);
        }
    }
    return keys.sort();
}

function readNested(obj, dottedPath) {
    return dottedPath.split(".").reduce((acc, part) => {
        if (acc && Object.prototype.hasOwnProperty.call(acc, part)) {
            return acc[part];
        }
        return undefined;
    }, obj);
}

test("api.ts forwards responseType & paramsSerializer and parses JSON-string errors", () => {
    const src = fs.readFileSync(path.join(frontendRoot, "src", "api", "api.ts"), "utf8");
    assert.match(src, /responseType/, "remakeRequest must forward responseType");
    assert.match(src, /paramsSerializer/, "remakeRequest must forward paramsSerializer");
    assert.match(src, /application\/json/, "error interceptor must parse JSON-string error payloads");
});

test("endpoints.ts defines ENDPOINT_DASHBOARD_V2 and services/dashboard.ts uses URLSearchParams", () => {
    const endpointsSrc = fs.readFileSync(
        path.join(frontendRoot, "src", "constants", "endpoints.ts"),
        "utf8"
    );
    assert.match(endpointsSrc, /export const ENDPOINT_DASHBOARD_V2\s*=\s*['"]dashboard['"]/);

    const svcPath = path.join(frontendRoot, "src", "services", "dashboard.ts");
    assert.ok(fs.existsSync(svcPath), "src/services/dashboard.ts must exist");
    const svcSrc = fs.readFileSync(svcPath, "utf8");
    assert.match(svcSrc, /buildDashboardQueryString/, "must export buildDashboardQueryString");
    assert.match(svcSrc, /URLSearchParams/, "must serialize repeated array params via URLSearchParams");
    assert.match(svcSrc, /responseType:\s*['"]text['"]/, "CSV export must use responseType: 'text'");
    assert.match(svcSrc, /new Blob\(/, "CSV export must construct client-side Blob");
    assert.match(svcSrc, /if\s*\(!response\?\.data\)/, "must guard against api.ts 404 -> undefined");
});

test("services/user.ts getExamsResultsByUserId guards against undefined 404 response", () => {
    const userSvc = fs.readFileSync(
        path.join(frontendRoot, "src", "services", "user.ts"),
        "utf8"
    );
    const fnMatch = userSvc.match(/export async function getExamsResultsByUserId[\s\S]*?^}/m);
    assert.ok(fnMatch, "getExamsResultsByUserId not found");
    assert.match(fnMatch[0], /if\s*\(!response\?\.data\)/, "must guard undefined response.data");
});

test("i18n-config.ts registers dashboard.json with 100% 3-locale key parity and concise sidebar label", () => {
    const cfgSrc = fs.readFileSync(
        path.join(frontendRoot, "src", "libs", "i18n", "i18n-config.ts"),
        "utf8"
    );
    assert.match(cfgSrc, /dashboard\.json/, "i18n-config.ts must import dashboard.json");

    const baseDash = require(path.join(i18nRoot, "en-US", "dashboard.json"));
    const baseKeys = collectKeys(baseDash);
    assert.ok(baseKeys.length > 40, "dashboard.json should define comprehensive dashboard keys");

    const toastKeys = [
        "toast.success.form.dashboard_settings_updated",
        "toast.success.form.dashboard_settings_reset",
        "toast.success.form.dashboard_sync_completed",
        "toast.errors.form.dashboard_settings_update_failed",
        "toast.errors.form.dashboard_settings_reset_failed",
        "toast.errors.form.dashboard_sync_failed",
        "toast.errors.form.dashboard_sync_in_progress",
        "toast.errors.form.dashboard_sync_cooldown",
        "toast.errors.form.dashboard_threshold_range",
        "toast.errors.form.dashboard_intervention_lt_target",
        "toast.errors.loading.error_loading_dashboard",
        "toast.errors.loading.error_exporting_dashboard",
    ];

    for (const locale of LOCALES) {
        const dash = require(path.join(i18nRoot, locale, "dashboard.json"));
        assert.deepEqual(
            collectKeys(dash),
            baseKeys,
            `${locale}/dashboard.json keys must exactly match en-US/dashboard.json`
        );

        const common = require(path.join(i18nRoot, locale, "common.json"));
        const label = readNested(common, "sidebar.options.dashboard_settings");
        assert.equal(typeof label, "string", `${locale}/common.json missing sidebar.options.dashboard_settings`);
        assert.ok(
            label.trim().length > 0 && label.length <= 24,
            `${locale} sidebar.options.dashboard_settings must be 1..24 chars (got ${label.length}: "${label}")`
        );

        const toastBundle = require(path.join(i18nRoot, locale, "toast.json"));
        for (const key of toastKeys) {
            const val = readNested(toastBundle, key);
            assert.equal(typeof val, "string", `${locale}/toast.json missing ${key}`);
            assert.ok(val.trim().length > 0, `${locale}/toast.json empty ${key}`);
            assert.doesNotMatch(val, /\{[^}]+\}/, `${locale}/toast.json ${key} must be parameterless`);
        }
    }
});

test("Menu.tsx grants SCOPE_USER on reports, adds dashboard_settings, and evaluates render dynamically", () => {
    const menuSrc = fs.readFileSync(
        path.join(frontendRoot, "src", "components", "menu", "Menu.tsx"),
        "utf8"
    );
    assert.match(menuSrc, /\/admin\/dashboard-settings/, "Menu must link /admin/dashboard-settings");
    assert.match(menuSrc, /dashboard_settings/, "Menu must include dashboard_settings item");
    assert.match(
        menuSrc,
        /reports[\s\S]{0,220}SCOPE_USER/,
        "Menu reports item must include SCOPE_USER"
    );
    assert.match(
        menuSrc,
        /requiredScopes/,
        "Menu must evaluate permissions dynamically instead of freezing render in useState"
    );
});

test("UserResults.tsx supports controlled exam_id query param, scoped cache key, and admin-only getUserById", () => {
    const src = fs.readFileSync(
        path.join(frontendRoot, "src", "components", "user-results", "UserResults.tsx"),
        "utf8"
    );
    assert.match(src, /useSearchParams/, "UserResults must read ?exam_id via useSearchParams");
    assert.match(src, /value=\{exam\?\.id\s*\|\|\s*['"]['"]\}/, "Select must be controlled");
    assert.match(
        src,
        /queryKey:\s*\[CATEGORY_USERS,\s*user_id\]/,
        "getUserById queryKey must include user_id"
    );
    assert.match(
        src,
        /hasScopePermission\(\[SCOPE_ADMIN\]\)/,
        "getUserById must be gated on SCOPE_ADMIN"
    );
});

test("Admin KPI settings route and component follow inline SCOPE_ADMIN and Tailwind 3 safety", () => {
    const pagePath = path.join(
        frontendRoot,
        "src",
        "app",
        "[locale]",
        "(signed)",
        "admin",
        "dashboard-settings",
        "page.tsx"
    );
    const compPath = path.join(
        frontendRoot,
        "src",
        "components",
        "dashboard",
        "DashboardSettings.tsx"
    );
    assert.ok(fs.existsSync(pagePath), "admin/dashboard-settings/page.tsx must exist");
    assert.ok(fs.existsSync(compPath), "DashboardSettings.tsx must exist");

    const pageSrc = fs.readFileSync(pagePath, "utf8");
    assert.doesNotMatch(pageSrc, /RBACWrapper/, "settings page must use inline isAdmin, not RBACWrapper");

    const compSrc = fs.readFileSync(compPath, "utf8");
    assert.match(compSrc, /hasScopePermission\(\[SCOPE_ADMIN\]\)/);
    assert.match(compSrc, /enabled:\s*isAdmin/);
    assert.match(compSrc, /retry:\s*false/);
    assert.match(compSrc, /refetchOnWindowFocus:\s*false/);
    assert.match(compSrc, /text-slate-900\s+dark:text-slate-100/);
    assert.doesNotMatch(compSrc, /slate-150|green-55|red-550|white-foreground/);
});

test("reports/dashboard page enables SCOPE_USER and Dashboard.tsx removes legacy DASHBOARD_LANG", () => {
    const pageSrc = fs.readFileSync(
        path.join(
            frontendRoot,
            "src",
            "app",
            "[locale]",
            "(signed)",
            "reports",
            "dashboard",
            "page.tsx"
        ),
        "utf8"
    );
    assert.match(pageSrc, /SCOPE_USER/, "reports/dashboard/page.tsx must include SCOPE_USER");

    const dashSrc = fs.readFileSync(
        path.join(frontendRoot, "src", "components", "dashboard", "Dashboard.tsx"),
        "utf8"
    );
    assert.match(dashSrc, /export default Dashboard/, "Dashboard.tsx must preserve default export");
    assert.match(dashSrc, /StudentDashboard/, "Dashboard.tsx must route student view");
    assert.match(dashSrc, /EducatorDashboard/, "Dashboard.tsx must route educator view");
    assert.doesNotMatch(dashSrc, /DASHBOARD_LANG/, "Inline DASHBOARD_LANG must be removed");
    assert.doesNotMatch(dashSrc, /getDashboardResults/, "Legacy getDashboardResults dump must be removed");
});

test("Modular Educator and Student dashboard components satisfy UX, Query v5, RBAC, and Tailwind 3 contracts", () => {
    const dashDir = path.join(frontendRoot, "src", "components", "dashboard");
    const requiredFiles = [
        "Dashboard.tsx",
        "DashboardFilterBar.tsx",
        "SkillProfileBars.tsx",
        "ReadingLevelLadder.tsx",
        "OverviewTab.tsx",
        "StudentsTab.tsx",
        "ExamsCohortsTab.tsx",
        "StudentDetailDrawer.tsx",
        "EducatorDashboard.tsx",
        "StudentDashboard.tsx",
    ];
    for (const file of requiredFiles) {
        const full = path.join(dashDir, file);
        assert.ok(fs.existsSync(full), `Missing component ${file}`);
        const src = fs.readFileSync(full, "utf8");
        assert.doesNotMatch(
            src,
            /slate-150|green-55|red-550|white-foreground|DASHBOARD_LANG/,
            `${file} must not use invalid Tailwind shades or inline DASHBOARD_LANG`
        );
    }

    const studentSrc = fs.readFileSync(path.join(dashDir, "StudentDashboard.tsx"), "utf8");
    assert.match(studentSrc, /user\?\.user_id/, "StudentDashboard must use user?.user_id");
    assert.doesNotMatch(studentSrc, /user\?\.id\b|user\?\.uid\b/, "StudentDashboard must never use session id/uid");
    assert.match(studentSrc, /retry:\s*false/);
    assert.match(studentSrc, /refetchOnWindowFocus:\s*false/);

    const educatorSrc = fs.readFileSync(path.join(dashDir, "EducatorDashboard.tsx"), "utf8");
    assert.match(educatorSrc, /keepPreviousData/);
    assert.match(educatorSrc, /retry:\s*false/);
    assert.match(educatorSrc, /refetchOnWindowFocus:\s*false/);
    assert.match(educatorSrc, /exportDashboardCsv/);

    const studentsTabSrc = fs.readFileSync(path.join(dashDir, "StudentsTab.tsx"), "utf8");
    assert.doesNotMatch(
        studentsTabSrc,
        /PaginationPrevious|PaginationNext/,
        "StudentsTab must not use hardcoded English PaginationPrevious/PaginationNext"
    );

    const drawerSrc = fs.readFileSync(path.join(dashDir, "StudentDetailDrawer.tsx"), "utf8");
    assert.match(drawerSrc, /sm:max-w-2xl/);
    assert.match(drawerSrc, /overflow-y-auto/);
    assert.match(drawerSrc, /exam_status\s*===\s*['"]finished['"]/);
    assert.match(drawerSrc, /can_drill_down_full_result/);
});

test("Frontend reading levels match exact Backend UserRating enum values including 'Leitor Fluente'", () => {
    const canonicalLevels = [
        "Pré-leitor 1",
        "Pré-leitor 2",
        "Pré-leitor 3",
        "Pré-leitor 4",
        "Leitor Iniciante",
        "Leitor Fluente",
        "Sem Classificação",
    ];
    const ifaceSrc = fs.readFileSync(
        path.join(frontendRoot, "src", "interfaces", "dashboard.ts"),
        "utf8"
    );
    for (const level of canonicalLevels) {
        assert.ok(
            ifaceSrc.includes(`'${level}'`),
            `interfaces/dashboard.ts missing canonical level '${level}'`
        );
    }
    for (const locale of LOCALES) {
        const dash = require(path.join(i18nRoot, locale, "dashboard.json"));
        for (const level of canonicalLevels) {
            const val = readNested(dash, `dashboard.reading_levels.${level}`);
            assert.equal(
                typeof val,
                "string",
                `${locale}/dashboard.json missing dashboard.reading_levels.${level}`
            );
            assert.ok(val.trim().length > 0);
        }
    }
    const ladderSrc = fs.readFileSync(
        path.join(frontendRoot, "src", "components", "dashboard", "ReadingLevelLadder.tsx"),
        "utf8"
    );
    assert.match(ladderSrc, /'Leitor Fluente'/, "ReadingLevelLadder must use 'Leitor Fluente'");
});

test("UserResultsEmptyState, UserExams, and StudentDetailDrawer prevent 401 on Admin /exams route and gate dead drill-downs", () => {
    const emptyStateSrc = fs.readFileSync(
        path.join(frontendRoot, "src", "components", "user-results", "UserResultsEmptyState.tsx"),
        "utf8"
    );
    assert.match(emptyStateSrc, /useRBAC/, "UserResultsEmptyState must inspect caller role");
    assert.match(
        emptyStateSrc,
        /\/reports\/dashboard/,
        "UserResultsEmptyState must not send Admins/Teachers to Student-only /exams"
    );

    const userExamsSrc = fs.readFileSync(
        path.join(frontendRoot, "src", "components", "user-exams", "UserExams.tsx"),
        "utf8"
    );
    assert.match(
        userExamsSrc,
        /SCOPE_USER_IMPERSONATE/,
        "UserExams must gate getExamsByUserId on authorized backend scopes to prevent Admin 401"
    );

    const drawerSrc = fs.readFileSync(
        path.join(frontendRoot, "src", "components", "dashboard", "StudentDetailDrawer.tsx"),
        "utf8"
    );
    assert.match(
        drawerSrc,
        /has_full_result/,
        "StudentDetailDrawer must check exam.has_full_result before rendering full result link"
    );

    const studentDashSrc = fs.readFileSync(
        path.join(frontendRoot, "src", "components", "dashboard", "StudentDashboard.tsx"),
        "utf8"
    );
    assert.match(
        studentDashSrc,
        /has_full_result/,
        "StudentDashboard must check exam.has_full_result before rendering full result link"
    );
});

test("Frontend dashboard hardening: UUID validation, URL encoding, search debounce, integer i18n, and tab error states", () => {
    const dashServiceSrc = fs.readFileSync(
        path.join(frontendRoot, "src", "services", "dashboard.ts"),
        "utf8"
    );
    assert.match(dashServiceSrc, /isValidUuid/, "services/dashboard.ts must export isValidUuid");
    assert.match(
        dashServiceSrc,
        /encodeURIComponent\(studentId\)/,
        "getDashboardStudentDetail must URL-encode studentId"
    );

    const filterBarSrc = fs.readFileSync(
        path.join(frontendRoot, "src", "components", "dashboard", "DashboardFilterBar.tsx"),
        "utf8"
    );
    assert.match(filterBarSrc, /maxLength=\{100\}/, "DashboardFilterBar search input must cap at 100 chars");
    assert.match(filterBarSrc, /setTimeout/, "DashboardFilterBar search input must debounce");

    const settingsSrc = fs.readFileSync(
        path.join(frontendRoot, "src", "components", "dashboard", "DashboardSettings.tsx"),
        "utf8"
    );
    assert.match(
        settingsSrc,
        /\.int\(['"]toast\.errors\.form\.dashboard_threshold_range['"]\)/,
        "DashboardSettings .int() must pass localized i18n key"
    );
    assert.match(settingsSrc, /step=\{1\}/, "DashboardSettings numeric inputs must use step={1}");

    const studentsTabSrc = fs.readFileSync(
        path.join(frontendRoot, "src", "components", "dashboard", "StudentsTab.tsx"),
        "utf8"
    );
    assert.match(studentsTabSrc, /if\s*\(isError\)/, "StudentsTab must render error state");

    const cohortsTabSrc = fs.readFileSync(
        path.join(frontendRoot, "src", "components", "dashboard", "ExamsCohortsTab.tsx"),
        "utf8"
    );
    assert.match(cohortsTabSrc, /if\s*\(isError\)/, "ExamsCohortsTab must render error state");

    const userResultsSrc = fs.readFileSync(
        path.join(frontendRoot, "src", "components", "user-results", "UserResults.tsx"),
        "utf8"
    );
    assert.match(userResultsSrc, /isValidUuid\(user_id\)/, "UserResults must validate user_id UUID");
});
